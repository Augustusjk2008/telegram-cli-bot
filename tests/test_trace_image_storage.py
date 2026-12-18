from __future__ import annotations

import base64
import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from bot.web import trace_previews
from bot.web.chat_store import ChatStore, externalize_trace_images, inline_trace_images
from bot.web.trace_compaction import compact_trace_event


def _image(seed: int, size: int = 6000) -> bytes:
    body = bytes((seed * 31 + index * 7) % 251 for index in range(size))
    return b"\x89PNG\r\n\x1a\n" + body


def _claude_result(call_id: str, image: bytes) -> dict:
    return {
        "kind": "tool_result",
        "call_id": call_id,
        "raw_type": "tool_result",
        "summary": "[image]",
        "payload": {"content": [{"type": "image", "source": {
            "type": "base64", "media_type": "image/png", "data": base64.b64encode(image).decode("ascii"),
        }}], "is_error": False},
    }


def _codex_result(call_id: str, image: bytes) -> dict:
    output = [
        {"type": "input_text", "text": "Script completed"},
        {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(image).decode("ascii")},
    ]
    text = json.dumps(output)
    # Codex reports the same JSON text as the summary and as the payload.
    return {"kind": "tool_result", "call_id": call_id, "raw_type": "custom_tool_call_output", "summary": text, "payload": output}


def _store_turn(tmp_path: Path, events: list[dict]):
    store = ChatStore(tmp_path / f"workspace-{uuid.uuid4().hex}")
    handle = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="claude",
        working_dir=str(store.workspace_dir), session_epoch=0, user_text="take screenshots",
        native_provider="claude",
    )
    store.append_trace_events(handle.turn_id, events)
    store.complete_turn(handle, content="done", completion_state="completed")
    return store, handle


def _db(store: ChatStore):
    conn = sqlite3.connect(store.db_path)
    conn.row_factory = sqlite3.Row
    return closing(conn)


def test_images_are_stored_once_and_reads_return_the_original_events(tmp_path: Path) -> None:
    shared = _image(1)
    events = [_claude_result("call_1", shared), _codex_result("call_2", shared), _claude_result("call_3", _image(2))]
    store, handle = _store_turn(tmp_path, [dict(event) for event in events])

    with _db(store) as conn:
        rows = conn.execute("SELECT summary, payload_json FROM trace_events ORDER BY ordinal").fetchall()
        blobs = conn.execute("SELECT sha256, media_type, length(data) FROM trace_blobs").fetchall()
    stored_text = "".join(str(row["summary"]) + str(row["payload_json"]) for row in rows)
    assert trace_previews.BLOB_MARKER_PREFIX in stored_text
    assert base64.b64encode(shared).decode("ascii")[:200] not in stored_text
    assert sorted((row[1], row[2]) for row in blobs) == [("image/png", len(shared)), ("image/png", len(_image(2)))]

    full = store.get_message_trace(handle.assistant_message_id)["trace"]
    by_call = {event["call_id"]: event for event in full}
    for original in events:
        restored = by_call[original["call_id"]]
        assert restored["payload"] == original["payload"]
        assert restored["summary"] == original["summary"]
        detail = store.get_message_trace_event(handle.assistant_message_id, kind="tool_result", call_id=original["call_id"])
        assert detail["event"]["payload"] == original["payload"]
        assert detail["event"]["summary"] == original["summary"]

    compact = {event["call_id"]: event for event in store.get_message_trace(handle.assistant_message_id, compact=True)["trace"]}
    for original in events:
        expected = compact_trace_event({**original, "id": compact[original["call_id"]]["id"]})
        assert compact[original["call_id"]]["summary"] == expected["summary"]
        assert compact[original["call_id"]]["payload"] == expected["payload"]


def test_deleting_events_releases_images_no_other_event_uses(tmp_path: Path) -> None:
    shared = _image(3)
    store, handle = _store_turn(tmp_path, [_claude_result("call_1", shared)])
    second = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="claude",
        working_dir=str(store.workspace_dir), session_epoch=0, user_text="again", native_provider="claude",
        conversation_id=handle.conversation_id,
    )
    store.append_trace_events(second.turn_id, [_claude_result("call_2", shared), _claude_result("call_3", _image(4))])

    store.replace_trace_events(second.turn_id, [])
    with _db(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM trace_blobs").fetchone()[0] == 1

    store.replace_trace_events(handle.turn_id, [])
    with _db(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM trace_blobs").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM trace_blob_refs").fetchone()[0] == 0


def test_a_long_base64_run_that_is_not_an_image_stays_in_the_row(tmp_path: Path) -> None:
    text = base64.b64encode(bytes(range(256)) * 30).decode("ascii")
    event = {"kind": "tool_result", "call_id": "call_1", "summary": "data", "payload": {"output": "base64 " + text}}
    store, handle = _store_turn(tmp_path, [event])

    with _db(store) as conn:
        payload = conn.execute("SELECT payload_json FROM trace_events").fetchone()[0]
        assert conn.execute("SELECT COUNT(*) FROM trace_blobs").fetchone()[0] == 0
    assert text in payload


def test_rows_written_before_image_storage_move_out_and_back_losslessly(tmp_path: Path) -> None:
    events = [_claude_result("call_1", _image(5)), _codex_result("call_2", _image(5)), _codex_result("call_3", _image(6))]
    store, handle = _store_turn(tmp_path, [])
    # Write the rows the way an older version did: images inline, previews from the same body.
    with _db(store) as conn, conn:
        for ordinal, event in enumerate(events, start=1):
            payload_json = json.dumps(event["payload"], ensure_ascii=False)
            event_id = f"trace_{ordinal}"
            conn.execute(
                """INSERT INTO trace_events (id, turn_id, ordinal, kind, raw_type, title, tool_name, call_id, summary,
                   payload_json, created_at) VALUES (?, ?, ?, ?, ?, '', '', ?, ?, ?, '2026-01-01T00:00:00Z')""",
                (event_id, handle.turn_id, ordinal, event["kind"], event["raw_type"], event["call_id"],
                 event["summary"], payload_json),
            )
            trace_previews.save(conn, {**event, "id": event_id, "title": "", "tool_name": ""}, payload_json=payload_json)
        original_rows = conn.execute("SELECT id, summary, payload_json FROM trace_events ORDER BY ordinal").fetchall()
        original_previews = conn.execute("SELECT * FROM trace_event_previews ORDER BY event_id").fetchall()
    original_rows = [tuple(row) for row in original_rows]
    original_previews = [tuple(row) for row in original_previews]
    before = store.get_message_trace(handle.assistant_message_id)["trace"]

    moved = externalize_trace_images(store.db_path, pause_seconds=0)

    assert moved["rows"] == 3 and moved["bytes"] > 0
    with _db(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM trace_blobs").fetchone()[0] == 2
        rows = [tuple(row) for row in conn.execute("SELECT id, summary, payload_json FROM trace_events ORDER BY ordinal")]
        previews = [tuple(row) for row in conn.execute("SELECT * FROM trace_event_previews ORDER BY event_id")]
    assert all(trace_previews.BLOB_MARKER_PREFIX in (summary + payload) for _id, summary, payload in rows)
    assert previews == original_previews
    assert store.get_message_trace(handle.assistant_message_id)["trace"] == before
    assert externalize_trace_images(store.db_path, pause_seconds=0) == {"rows": 0, "bytes": 0, "done": True}

    assert inline_trace_images(store.db_path) == 3
    with _db(store) as conn:
        assert [tuple(row) for row in conn.execute("SELECT id, summary, payload_json FROM trace_events ORDER BY ordinal")] == original_rows
        assert conn.execute("SELECT COUNT(*) FROM trace_blobs").fetchone()[0] == 0


def test_consolidating_endless_attempts_keeps_their_images(tmp_path: Path) -> None:
    from bot.web.chat_store import clear_chat_store_prepare_cache

    store = ChatStore(tmp_path)
    first = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="claude",
        working_dir=str(store.workspace_dir), session_epoch=0, user_text="draw", native_provider="claude",
    )
    store.complete_turn(first, content="first failure", completion_state="error")
    retry = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="claude",
        working_dir=str(store.workspace_dir), session_epoch=0, user_text="Continue", native_provider="claude",
        conversation_id=first.conversation_id,
    )
    image_event = _claude_result("call_1", _image(7))
    store.append_trace_events(retry.turn_id, [image_event])
    store.complete_turn(retry, content="second failure", completion_state="error")
    with store._connect_for_write() as conn:
        for handle, events in ((first, [{"kind": "error", "attempt": 0, "text": "first failure"}]),
                               (retry, [{"kind": "error", "attempt": 1, "text": "second failure"}])):
            conn.execute(
                "UPDATE turns SET endless_group_id = 'legacy_group', endless_events_json = ? WHERE id = ?",
                (json.dumps(events), handle.turn_id),
            )

    clear_chat_store_prepare_cache()
    merged = ChatStore(tmp_path).get_message_trace(first.assistant_message_id)["trace"]

    assert [event["payload"] for event in merged if event["call_id"] == "call_1"] == [image_event["payload"]]


def test_a_stopped_image_migration_resumes_where_it_ended(tmp_path: Path) -> None:
    store, handle = _store_turn(tmp_path, [])
    with _db(store) as conn, conn:
        for ordinal in range(1, 4):
            event = _claude_result(f"call_{ordinal}", _image(10 + ordinal))
            payload_json = json.dumps(event["payload"])
            conn.execute(
                """INSERT INTO trace_events (id, turn_id, ordinal, kind, raw_type, title, tool_name, call_id, summary,
                   payload_json, created_at) VALUES (?, ?, ?, 'tool_result', 'tool_result', '', '', ?, '[image]', ?, 'now')""",
                (f"trace_{ordinal}", handle.turn_id, ordinal, event["call_id"], payload_json),
            )

    first = externalize_trace_images(store.db_path, max_rows=1, pause_seconds=0, should_stop=lambda: True)
    rest = externalize_trace_images(store.db_path, max_rows=1, pause_seconds=0)

    assert first == {"rows": 1, "bytes": first["bytes"], "done": False}
    assert rest["rows"] == 2 and rest["done"] is True
