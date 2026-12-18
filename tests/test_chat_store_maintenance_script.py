from __future__ import annotations

import base64
import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from bot.web.chat_store import ChatStore
from scripts import chat_store_maintenance as tool


def test_compact_reports_progress_and_continues_past_a_broken_database(tmp_path: Path, monkeypatch, capsys) -> None:
    store = ChatStore(tmp_path / f"workspace-{uuid.uuid4().hex}")
    handle = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="claude",
        working_dir=str(store.workspace_dir), session_epoch=0, user_text="look", native_provider="claude",
    )
    image = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 24).decode("ascii")
    # A row written the way an older version stored images: inline base64.
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute(
            """INSERT INTO trace_events (id, turn_id, ordinal, kind, raw_type, title, tool_name, call_id, summary,
               payload_json, created_at) VALUES ('trace_1', ?, 1, 'tool_result', 'tool_result', '', '', 'call_1',
               '[image]', ?, 'now')""",
            (handle.turn_id, json.dumps({"content": [{"type": "image", "source": {"type": "base64", "data": image}}]})),
        )
    broken = tmp_path / "broken" / "chat.sqlite"
    broken.parent.mkdir()
    broken.write_bytes(b"not a database" * 100)
    monkeypatch.setattr(tool, "_databases", lambda _root, _workspace: [broken, store.db_path])

    code = tool.main(["compact"])

    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert code == 1
    assert report[0]["database"] == str(broken) and "error" in report[0]
    assert report[1]["database"] == str(store.db_path) and report[1]["trace_rows_with_images_moved"] == 1
    assert "[1/2]" in captured.err and "[2/2]" in captured.err and "failed:" in captured.err
    assert "images: 1 rows moved" in captured.err

    # A finished pass leaves nothing to scan, also for plain rows after the last image.
    store.append_trace_event(handle.turn_id, kind="event", summary="plain row written later")
    monkeypatch.setattr(tool, "_databases", lambda _root, _workspace: [store.db_path])
    assert tool.main(["compact"]) == 0
    capsys.readouterr()
    tool.main(["status"])
    assert json.loads(capsys.readouterr().out)[0]["trace_rows_pending_image_scan"] == 0
