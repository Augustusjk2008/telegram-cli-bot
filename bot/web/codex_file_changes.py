"""What changed in the files that Codex exec reports as changed.

``codex exec --json`` names the files of a patch but leaves out the change itself. Codex writes the
complete record, with a diff per file, to its session file at the same moment.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.codex_usage.rollout import _timestamp
from bot.web.native_history_adapter import _trace_event
from bot.web.native_history_locator import locate_codex_transcript

LOOKUP_SECONDS = 0.5
_POLL_SECONDS = 0.02
# The session file of a long conversation reaches hundreds of megabytes. A record that was just
# written sits at its end, so the first read starts there.
_TAIL_BYTES = 8 * 1024 * 1024


class CodexFileChanges:
    """Follows the session file of one Codex exec run."""

    def __init__(self) -> None:
        self._started_at = datetime.now(timezone.utc)
        self._path: Path | None = None
        self._offset = 0
        self._records: list[dict[str, Any]] = []
        self._wait_seconds = LOOKUP_SECONDS

    async def trace_events(self, event: dict[str, Any], thread_id: str | None) -> list[dict[str, Any]]:
        """Call and result of a finished file change; empty when its text cannot be found."""

        item = event.get("item") if event.get("type") == "item.completed" else None
        if not thread_id or not isinstance(item, dict) or item.get("type") != "file_change":
            return []
        paths = {str(change.get("path")) for change in item.get("changes") or [] if isinstance(change, dict)}
        record = await asyncio.to_thread(self._find, thread_id, paths) if paths else None
        return _trace_events(record) if record else []

    def _find(self, thread_id: str, paths: set[str]) -> dict[str, Any] | None:
        deadline = time.monotonic() + self._wait_seconds
        while True:
            self._read_new_records(thread_id)
            for index, record in enumerate(self._records):
                if set(record["changes"]) == paths:
                    self._wait_seconds = LOOKUP_SECONDS
                    return self._records.pop(index)
            if time.monotonic() >= deadline:
                # A Codex version that writes no such records must not delay every later change.
                self._wait_seconds = 0.0
                return None
            time.sleep(_POLL_SECONDS)

    def _read_new_records(self, thread_id: str) -> None:
        try:
            if self._path is None:
                located = locate_codex_transcript(thread_id)
                if located is None:
                    return
                self._offset = max(0, located.path.stat().st_size - _TAIL_BYTES)
                self._path = located.path
            with self._path.open("rb") as handle:
                handle.seek(self._offset)
                for line in handle:
                    if not line.endswith(b"\n"):
                        break  # Still being written.
                    self._offset += len(line)
                    if b'"FileChange"' in line and (record := self._parse(line)) is not None:
                        self._records.append(record)
        except OSError:
            return

    def _parse(self, line: bytes) -> dict[str, Any] | None:
        """The changed files of a record written during this run."""

        try:
            entry = json.loads(line)
            item = entry["payload"]["item"]
            written_at = _timestamp(entry.get("timestamp"))
            if item["type"] != "FileChange" or written_at is None or written_at < self._started_at:
                return None
            return item if all(isinstance(change, dict) for change in item["changes"].values()) else None
        except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
            return None


def _trace_events(record: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for path, change in record["changes"].items():
        kind = str(change.get("type") or "")
        changes.append({
            "path": path,
            "kind": kind,
            "diff": str(change.get("unified_diff" if kind == "update" else "content") or ""),
            **({"move_path": str(change["move_path"])} if change.get("move_path") else {}),
        })
    call_id = str(record.get("id") or "")
    status = str(record.get("status") or "")
    output = "\n".join(text for text in (record.get("stdout"), record.get("stderr")) if text)
    return [
        _trace_event(
            "tool_call",
            raw_type="file_change",
            title="apply_patch",
            tool_name="apply_patch",
            call_id=call_id,
            summary=", ".join(change["path"] for change in changes),
            payload={"changes": changes},
        ),
        _trace_event(
            "tool_result",
            raw_type="file_change",
            call_id=call_id,
            summary=output or status or "工具调用已返回",
            payload={"output": output, "status": status},
        ),
    ]
