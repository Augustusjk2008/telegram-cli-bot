from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot.web import codex_file_changes
from bot.web.codex_file_changes import CodexFileChanges


def _record(changes: dict, *, seconds: float = 1.0, item_id: str = "exec-1", **item) -> str:
    moment = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return json.dumps({
        "timestamp": moment.isoformat().replace("+00:00", "Z"),
        "type": "event_msg",
        "payload": {"type": "item_completed", "item": {
            "type": "FileChange", "id": item_id, "status": "completed", "stdout": "Success.", "stderr": "", "changes": changes, **item,
        }},
    }) + "\n"


def _reported(*paths: str) -> dict:
    return {"type": "item.completed", "item": {
        "id": "item_3", "type": "file_change", "status": "completed",
        "changes": [{"path": path, "kind": "update"} for path in paths],
    }}


@pytest.fixture
def session_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "rollout.jsonl"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr(codex_file_changes, "locate_codex_transcript", lambda _thread: SimpleNamespace(path=path))
    monkeypatch.setattr(codex_file_changes, "LOOKUP_SECONDS", 0.1)
    return path


@pytest.mark.asyncio
async def test_reported_change_gets_the_text_codex_recorded_for_it(session_file: Path) -> None:
    update = {"type": "update", "unified_diff": "@@ -1 +1 @@\n-a\n+b\n", "move_path": None}
    session_file.write_text(
        # The same file was changed by an earlier turn of this session.
        _record({"/w/a.py": {**update, "unified_diff": "@@ -9 +9 @@\n-old\n+older\n"}}, seconds=-60)
        + '{"type": "event_msg", "payload": {"type": "FileChange", "broken": \n'
        + _record({"/w/a.py": update}, item_id="exec-1")
        + _record({"/w/new.py": {"type": "add", "content": "x\n"}, "/w/b.py": {**update, "move_path": "/w/c.py"}}, item_id="exec-2")
        + _record({"/w/a.py": {**update, "unified_diff": "@@ -2 +2 @@\n-c\n+d\n"}}, item_id="exec-3")[:-20],
        encoding="utf-8",
    )
    changes = CodexFileChanges()

    call, result = await changes.trace_events(_reported("/w/a.py"), "thread")
    assert (call["kind"], call["tool_name"], call["call_id"]) == ("tool_call", "apply_patch", "exec-1")
    assert call["payload"] == {"changes": [{"path": "/w/a.py", "kind": "update", "diff": "@@ -1 +1 @@\n-a\n+b\n"}]}
    assert (result["kind"], result["call_id"]) == ("tool_result", "exec-1")
    assert result["payload"] == {"output": "Success.", "status": "completed"}

    call, _result = await changes.trace_events(_reported("/w/b.py", "/w/new.py"), "thread")
    assert call["payload"]["changes"] == [
        {"path": "/w/new.py", "kind": "add", "diff": "x\n"},
        {"path": "/w/b.py", "kind": "update", "diff": "@@ -1 +1 @@\n-a\n+b\n", "move_path": "/w/c.py"},
    ]

    # The last line is only half written; its change is found once Codex finishes it.
    assert await changes.trace_events(_reported("/w/a.py"), "thread") == []
    with session_file.open("a", encoding="utf-8") as handle:
        handle.write(_record({"/w/a.py": {**update, "unified_diff": "@@ -2 +2 @@\n-c\n+d\n"}}, item_id="exec-3")[-20:])
    call, _result = await changes.trace_events(_reported("/w/a.py"), "thread")
    assert call["call_id"] == "exec-3"


@pytest.mark.asyncio
async def test_missing_records_delay_a_run_only_once(session_file: Path) -> None:
    changes = CodexFileChanges()
    started = time.monotonic()
    for _ in range(20):
        assert await changes.trace_events(_reported("/w/a.py"), "thread") == []
    assert time.monotonic() - started < 1.0
    # Other events never touch the file.
    session_file.unlink()
    assert await changes.trace_events({"type": "item.completed", "item": {"type": "agent_message"}}, "thread") == []
    assert await changes.trace_events(_reported("/w/a.py"), None) == []


@pytest.mark.asyncio
async def test_only_the_end_of_a_long_session_file_is_read(session_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(codex_file_changes, "_TAIL_BYTES", 2_000)
    session_file.write_text(
        _record({"/w/a.py": {"type": "add", "content": "far away"}}) + "x" * 10_000 + "\n"
        + _record({"/w/a.py": {"type": "add", "content": "near"}}),
        encoding="utf-8",
    )
    call, _result = await CodexFileChanges().trace_events(_reported("/w/a.py"), "thread")
    assert call["payload"]["changes"][0]["diff"] == "near"
