from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import sqlite3
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
import threading

from bot.agent_providers.failures import failure_of_turn
from bot.atomic_files import write_json_atomic
from bot.cluster.team import ClusterTeamChangedError, ConversationTeam
from bot.runtime_paths import (
    get_chat_history_db_path,
    get_chat_workspace_key,
    get_chat_workspace_metadata_path,
    get_legacy_project_chat_db_path,
    normalize_workspace_dir,
)
from bot.web import trace_body_policy, trace_previews
from bot.web.diagnostics import diag_log_slow

LOCAL_HISTORY_BACKEND = "local_v1"
CLI_HISTORY_PROVIDERS = ("", "codex", "codex_server", "claude", "antigravity", "deepseek", "opencode")
PROCESS_TRACE_RAW_TYPES = {"file.edited", "file.watcher.updated"}
_CHAT_ATTACHMENT_LINE_RE = re.compile(r"^(?:Attachment path:|附件路径为[:：])\s*(.+?)\s*$")
_PLAN_WRAPPER_TAG_RE = re.compile(r"</?proposed_plan>", re.IGNORECASE)
_MAX_SEARCH_TOKENS = 8
_STORE_PREPARE_LOCK = Lock()
_PREPARED_STORES: set[Path] = set()
_SCHEMA_READY_STORES: set[Path] = set()
_MIGRATION_MARKER_LOCK = threading.RLock()
_MIGRATION_MARKERS: set[str] = set()
_HELD_CONNECTIONS_LOCK = Lock()
_HELD_CONNECTIONS: OrderedDict[Path, tuple[sqlite3.Connection, tuple[int, int]]] = OrderedDict()
_MAX_HELD_CONNECTIONS = 64
_JOURNAL_SIZE_LIMIT_BYTES = 64 * 1024 * 1024
_HISTORY_CHANGE_SLACK_ROWS = 1000
_MAINTENANCE_START_DELAY_SECONDS = 10.0
_MAINTENANCE_LOCK = Lock()
_MAINTENANCE_SCHEDULED: set[Path] = set()
_MAINTENANCE_QUEUE: "queue.SimpleQueue[Path]" = queue.SimpleQueue()
_MAINTENANCE_THREAD: threading.Thread | None = None
_MAINTENANCE_PAUSED = threading.Event()
# Held while one maintenance step runs, so a pause can wait for the batch in flight.
_MAINTENANCE_RUN_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def is_cli_history_provider(value: Any) -> bool:
    return str(value or "").strip().lower() in CLI_HISTORY_PROVIDERS


@dataclass(frozen=True)
class ChatTurnHandle:
    conversation_id: str
    turn_id: str
    user_message_id: str
    assistant_message_id: str
    reused: bool = field(default=False, compare=False)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json(value: str | None) -> Any:
    if not value:
        return None
    return json.loads(value)


def _parse_json_dict(value: str | None) -> dict[str, Any]:
    try:
        parsed = _parse_json(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _row_text(row: sqlite3.Row, key: str) -> str:
    return str(row[key] or "")


def _escape_like_pattern(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_search_query(query: Any) -> tuple[str, list[str]]:
    normalized = " ".join(str(query or "").strip().split())
    if not normalized:
        return "", []
    tokens = [token for token in normalized.split(" ") if token][:_MAX_SEARCH_TOKENS]
    return normalized, tokens


def _tokens_need_unicode_casefold(tokens: list[str]) -> bool:
    return any(
        any(not ch.isascii() and ch.lower() != ch.upper() for ch in token)
        for token in tokens
    )


def _sqlite_icontains(haystack: Any, needle: Any) -> int:
    folded_needle = str(needle or "")
    if not folded_needle:
        return 1
    return 1 if folded_needle in str(haystack or "").casefold() else 0


def _register_search_functions(conn: sqlite3.Connection) -> None:
    conn.create_function("tcb_icontains", 2, _sqlite_icontains, deterministic=True)


def _sql_text_contains(expr: str, token: str, *, unicode_casefold: bool) -> tuple[str, list[Any]]:
    if unicode_casefold:
        return f"tcb_icontains(COALESCE({expr}, ''), ?)", [token.casefold()]
    return f"COALESCE({expr}, '') LIKE ? ESCAPE '\\'", [f"%{_escape_like_pattern(token)}%"]


def _sql_completed_translation_contains(
    expr: str,
    token: str,
    *,
    unicode_casefold: bool,
) -> tuple[str, list[Any]]:
    if unicode_casefold:
        return (
            f"({expr} IS NOT NULL AND json_valid({expr})"
            f" AND json_extract({expr}, '$.status') = 'completed'"
            f" AND tcb_icontains(COALESCE(json_extract({expr}, '$.text'), ''), ?))",
            [token.casefold()],
        )
    pattern = f"%{_escape_like_pattern(token)}%"
    return (
        f"({expr} IS NOT NULL AND {expr} LIKE ? ESCAPE '\\'"
        f" AND json_valid({expr})"
        f" AND json_extract({expr}, '$.status') = 'completed'"
        f" AND COALESCE(json_extract({expr}, '$.text'), '') LIKE ? ESCAPE '\\')",
        [pattern, pattern],
    )


def _is_likely_absolute_attachment_path(path_value: str) -> bool:
    trimmed = path_value.strip()
    if not trimmed:
        return False
    return bool(
        trimmed.startswith("/")
        or trimmed.startswith("\\\\")
        or (len(trimmed) >= 3 and trimmed[0].isalpha() and trimmed[1] == ":" and trimmed[2] in ("/", "\\"))
    )


def _clean_searchable_message_text(role: str, content: str) -> str:
    raw = str(content or "")
    if not raw:
        return ""
    if role == "user":
        kept_lines: list[str] = []
        for line in raw.splitlines():
            matched = _CHAT_ATTACHMENT_LINE_RE.match(line)
            if matched and _is_likely_absolute_attachment_path(matched.group(1)):
                continue
            kept_lines.append(line)
        return "\n".join(kept_lines).strip()
    return _PLAN_WRAPPER_TAG_RE.sub("", raw).strip()


def _extract_completed_translation_text(translation_json: str | None) -> str:
    if not translation_json:
        return ""
    parsed = _parse_json_dict(translation_json)
    if parsed.get("status") != "completed":
        return ""
    text = parsed.get("text")
    return text.strip() if isinstance(text, str) else ""


def _build_match_snippet(
    text: str,
    normalized_query: str,
    tokens: list[str],
    *,
    context_before: int = 38,
    max_length: int = 160,
) -> str:
    collapsed = " ".join(str(text or "").split())
    if not collapsed:
        return ""
    folded = collapsed.casefold()
    match_pos = -1
    if normalized_query:
        match_pos = folded.find(normalized_query.casefold())
    if match_pos < 0:
        positions = [folded.find(token.casefold()) for token in tokens if token]
        valid = [pos for pos in positions if pos >= 0]
        match_pos = min(valid) if valid else 0
    if len(collapsed) <= max_length:
        return collapsed
    start = max(0, match_pos - context_before)
    end = min(len(collapsed), start + max_length)
    if end == len(collapsed):
        start = max(0, end - max_length)
    snippet = collapsed[start:end].strip()
    if start > 0:
        snippet = f"…{snippet}"
    if end < len(collapsed):
        snippet = f"{snippet}…"
    return snippet


def _duration_ms(started_at: str, completed_at: str | None) -> int | None:
    if not started_at or not completed_at:
        return None
    try:
        started = datetime.fromisoformat(started_at)
        completed = datetime.fromisoformat(completed_at)
    except ValueError:
        return None
    return max(0, int(round((completed - started).total_seconds() * 1000)))


def _trace_summary_key(trace: dict[str, Any]) -> str:
    return "".join(str(trace.get("summary") or "").split())


def _final_trace_summary_key(value: Any) -> str:
    return "".join(str(value or "").split())


def _is_redundant_final_trace(event: dict[str, Any], final_text: str) -> bool:
    kind = str(event.get("kind") or "").strip()
    if kind not in {"commentary", "reasoning"}:
        return False
    normalized_final = _final_trace_summary_key(final_text)
    normalized_trace = _final_trace_summary_key(event.get("summary"))
    if not normalized_final or not normalized_trace:
        return False
    return normalized_final == normalized_trace or (
        normalized_final.startswith(normalized_trace)
        and len(normalized_final) > len(normalized_trace)
    )


def _prune_redundant_final_trace(trace: list[dict[str, Any]], final_text: str) -> list[dict[str, Any]]:
    if not trace or not str(final_text or "").strip():
        return trace
    pruned = [dict(item) for item in trace]
    while pruned and _is_redundant_final_trace(pruned[-1], final_text):
        pruned.pop()
    return pruned


def _trace_counts(trace: list[dict]) -> dict[str, int]:
    return {
        "trace_count": len(trace),
        "tool_call_count": sum(1 for item in trace if item["kind"] == "tool_call"),
        "process_count": sum(1 for item in trace if item["kind"] not in {"tool_call", "tool_result"}),
    }


def _normalize_trace_events(
    trace: list[dict[str, Any]], scores: dict[str, trace_previews.Selection] | None = None,
) -> list[dict[str, Any]]:
    if not trace:
        return []

    def score(event):
        return scores[event["id"]] if scores is not None else trace_previews.selection(event)

    def commentary_rank(event):
        facts = score(event)
        return (bool(str(event.get("call_id") or "").strip()), facts.priority, not facts.message_id.startswith("msg_"))

    def result_rank(event):
        facts = score(event)
        return (facts.priority, facts.weight, event["ordinal"])

    kept: list[dict[str, Any]] = []
    result_positions: dict[str, tuple[int, str, str]] = {}
    commentary_signatures: set[tuple[str, str]] = set()
    commentary_indexes_by_summary: dict[str, int] = {}
    for item in trace:
        event = dict(item)
        kind = str(event.get("kind") or "").strip()
        call_id = str(event.get("call_id") or "").strip()
        raw_type = str(event.get("raw_type") or "")
        if kind == "tool_call" and raw_type in PROCESS_TRACE_RAW_TYPES:
            event["kind"] = "event"
            kind = "event"
        if kind == "commentary" and raw_type == "message.text.reclassified":
            summary_key = _trace_summary_key(event)
            signature = (score(event).message_id, summary_key)
            if summary_key and signature in commentary_signatures:
                continue
            existing_index = commentary_indexes_by_summary.get(summary_key)
            if summary_key and existing_index is not None:
                if commentary_rank(event) > commentary_rank(kept[existing_index]):
                    kept[existing_index] = event
                continue
            commentary_signatures.add(signature)
            if summary_key:
                commentary_indexes_by_summary[summary_key] = len(kept)
        if kind == "tool_result" and call_id:
            position = result_positions.get(call_id)
            if position is None:
                result_positions[call_id] = (len(kept), event["id"], event["created_at"])
                kept.append(event)
            elif result_rank(event) >= result_rank(kept[position[0]]):
                event["ordinal"] = kept[position[0]]["ordinal"]
                kept[position[0]] = event
            continue
        kept.append(event)

    seen_tool_call_ids: set[str] = set()
    late_commentary_by_call_id: dict[str, list[dict[str, Any]]] = {}
    late_commentary_indexes: set[int] = set()
    reclassified_commentary_summaries: set[str] = set()
    for index, item in enumerate(kept):
        kind = str(item.get("kind") or "").strip()
        call_id = str(item.get("call_id") or "").strip()
        if kind == "tool_call" and call_id:
            seen_tool_call_ids.add(call_id)
            continue
        if (
            kind == "commentary"
            and call_id
            and call_id in seen_tool_call_ids
            and str(item.get("raw_type") or "") == "message.text.reclassified"
        ):
            summary_key = _trace_summary_key(item)
            if summary_key in reclassified_commentary_summaries:
                late_commentary_indexes.add(index)
                continue
            reclassified_commentary_summaries.add(summary_key)
            late_commentary_by_call_id.setdefault(call_id, []).append(item)
            late_commentary_indexes.add(index)

    if late_commentary_indexes:
        adjusted: list[dict[str, Any]] = []
        inserted_call_ids: set[str] = set()
        for index, item in enumerate(kept):
            if index in late_commentary_indexes:
                continue
            kind = str(item.get("kind") or "").strip()
            call_id = str(item.get("call_id") or "").strip()
            if kind == "tool_call" and call_id and call_id not in inserted_call_ids:
                adjusted.extend(late_commentary_by_call_id.get(call_id, []))
                inserted_call_ids.add(call_id)
            adjusted.append(item)
        kept = adjusted

    normalized: list[dict[str, Any]] = []
    for ordinal, item in enumerate(kept, start=1):
        normalized_item = dict(item)
        if str(item.get("kind") or "").strip() == "tool_result":
            position = result_positions.get(str(item.get("call_id") or "").strip())
            if position is not None:
                # Keep the first display identity after ranking physical rows by their own content.
                normalized_item["id"], normalized_item["created_at"] = position[1:]
        normalized_item["ordinal"] = ordinal
        normalized.append(normalized_item)
    return normalized


def _configure_connection(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys=ON")
    # WAL with NORMAL syncs at checkpoints instead of on every commit; a power loss can drop
    # the last commits but never corrupts the database.
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(f"PRAGMA journal_size_limit={_JOURNAL_SIZE_LIMIT_BYTES}")


def _hold_store_open(db_path: Path) -> None:
    """Keep one idle connection per database for the life of the process.

    Each store call opens and closes its own connection. When the last connection to a
    WAL database closes, SQLite checkpoints, syncs and deletes the WAL, which made every
    write cost about five syncs. The idle connection holds no transaction, so it never
    blocks writers or checkpoints.
    """
    try:
        stat_result = os.stat(db_path)
    except OSError:
        return
    identity = (stat_result.st_dev, stat_result.st_ino)
    stale: list[sqlite3.Connection] = []
    with _HELD_CONNECTIONS_LOCK:
        held = _HELD_CONNECTIONS.get(db_path)
        if held is not None and held[1] == identity:
            _HELD_CONNECTIONS.move_to_end(db_path)
            return
        if held is not None:
            # The file was replaced; holding the old one would keep its space allocated.
            stale.append(_HELD_CONNECTIONS.pop(db_path)[0])
        try:
            conn = sqlite3.connect(db_path, check_same_thread=False)
            # Reading once opens the WAL index; the connection then keeps the WAL in use.
            conn.execute("PRAGMA schema_version").fetchone()
        except sqlite3.Error as exc:
            logger.warning("Could not keep chat store %s open: %s", db_path, exc)
        else:
            _HELD_CONNECTIONS[db_path] = (conn, identity)
            while len(_HELD_CONNECTIONS) > _MAX_HELD_CONNECTIONS:
                stale.append(_HELD_CONNECTIONS.popitem(last=False)[1][0])
    _close_quietly(stale)


def _close_quietly(connections: Iterable[sqlite3.Connection]) -> None:
    for conn in connections:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def close_chat_store_connections() -> None:
    """Close the idle connections that keep chat databases open (storage moves, tests)."""
    with _HELD_CONNECTIONS_LOCK:
        held = [conn for conn, _identity in _HELD_CONNECTIONS.values()]
        _HELD_CONNECTIONS.clear()
    _close_quietly(held)


def _history_change_compaction_needed(conn: sqlite3.Connection) -> bool:
    changes = int(conn.execute("SELECT COUNT(*) FROM history_changes").fetchone()[0] or 0)
    messages = int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] or 0)
    return changes > 2 * messages + _HISTORY_CHANGE_SLACK_ROWS


def compact_history_changes(
    db_path: Path | str,
    *,
    batch_size: int = 2000,
    pause_seconds: float = 0.005,
    force: bool = False,
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """Delete change rows that a later change of the same message supersedes.

    Stores written before changes replaced older rows kept every status tick of a
    streaming answer (millions of rows). Deletes run in short batches so streaming
    writers in the same database only wait milliseconds. Rows created after the
    snapshot of a conversation are never touched. `should_stop` is checked between
    batches; a later call finishes the work.
    """
    removed = 0
    with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
        _configure_connection(conn)
        if not force and not _history_change_compaction_needed(conn):
            return 0
        conversation_ids = [
            str(row[0])
            for row in conn.execute(
                """
                SELECT conversation_id FROM history_changes
                GROUP BY conversation_id
                HAVING COUNT(*) > COUNT(DISTINCT message_id)
                """
            )
        ]
        for conversation_id in conversation_ids:
            if should_stop is not None and should_stop():
                break
            keep_ids = [
                int(row[0])
                for row in conn.execute(
                    "SELECT MAX(id) FROM history_changes WHERE conversation_id = ? GROUP BY message_id",
                    (conversation_id,),
                )
            ]
            if not keep_ids:
                continue
            snapshot_max = max(keep_ids)
            keep_json = json.dumps(keep_ids)
            while True:
                with conn:
                    deleted = conn.execute(
                        """
                        DELETE FROM history_changes WHERE id IN (
                            SELECT id FROM history_changes
                            WHERE conversation_id = ? AND id <= ?
                              AND id NOT IN (SELECT value FROM json_each(?))
                            LIMIT ?
                        )
                        """,
                        (conversation_id, snapshot_max, keep_json, batch_size),
                    ).rowcount
                removed += max(0, int(deleted or 0))
                if not deleted or deleted < batch_size or (should_stop is not None and should_stop()):
                    break
                if pause_seconds > 0:
                    time.sleep(pause_seconds)
    return removed


def _store_maintenance_enabled() -> bool:
    return str(os.environ.get("TCB_CHAT_STORE_MAINTENANCE", "1")).strip().lower() not in {"0", "false", "no", "off"}


def _schedule_store_maintenance(db_path: Path) -> None:
    global _MAINTENANCE_THREAD
    if not _store_maintenance_enabled() or _MAINTENANCE_PAUSED.is_set():
        return
    with _MAINTENANCE_LOCK:
        if db_path in _MAINTENANCE_SCHEDULED:
            return
        _MAINTENANCE_SCHEDULED.add(db_path)
        _MAINTENANCE_QUEUE.put(db_path)
        if _MAINTENANCE_THREAD is None or not _MAINTENANCE_THREAD.is_alive():
            _MAINTENANCE_THREAD = threading.Thread(
                target=_run_store_maintenance, name="chat-store-maintenance", daemon=True,
            )
            _MAINTENANCE_THREAD.start()


def pause_chat_store_maintenance(wait_seconds: float = 10.0) -> None:
    """Stop background maintenance writes before storage is moved.

    Waits for the batch in flight; the host restarts after a storage migration, which
    schedules the remaining work again.
    """
    _MAINTENANCE_PAUSED.set()
    if _MAINTENANCE_RUN_LOCK.acquire(timeout=max(0.0, wait_seconds)):
        _MAINTENANCE_RUN_LOCK.release()


def _maintenance_paused() -> bool:
    return _MAINTENANCE_PAUSED.is_set()


def _run_store_maintenance() -> None:
    # Let startup traffic finish first; this is a one-time cleanup of older stores.
    time.sleep(_MAINTENANCE_START_DELAY_SECONDS)
    images_pending: list[Path] = []
    while not _maintenance_paused():
        try:
            # Trimming change logs is quick and makes every later write cheaper, so every
            # queued store is trimmed before the slower image migration continues.
            db_path = _MAINTENANCE_QUEUE.get(block=not images_pending)
        except queue.Empty:
            db_path = None
        with _MAINTENANCE_RUN_LOCK:
            if _maintenance_paused():
                return
            if db_path is not None:
                started_at = time.perf_counter()
                try:
                    if Path(db_path).is_file():
                        removed = compact_history_changes(db_path, should_stop=_maintenance_paused)
                        if removed:
                            logger.info(
                                "Compacted %s superseded history change rows in %s (%.1f s)",
                                removed, db_path, time.perf_counter() - started_at,
                            )
                        images_pending.append(db_path)
                except Exception as exc:
                    logger.warning("Chat store maintenance failed for %s: %s", db_path, exc)
                continue
            db_path = images_pending[0]
            started_at = time.perf_counter()
            try:
                result = externalize_trace_images(
                    db_path,
                    should_stop=lambda: _maintenance_paused() or not _MAINTENANCE_QUEUE.empty(),
                ) if Path(db_path).is_file() else {"rows": 0, "bytes": 0, "done": True}
            except Exception as exc:
                logger.warning("Trace image storage migration failed for %s: %s", db_path, exc)
                result = {"rows": 0, "bytes": 0, "done": True}
            if result["rows"]:
                logger.info(
                    "Moved images of %s trace rows into shared storage in %s (%.1f MB, %.1f s)",
                    result["rows"], db_path, result["bytes"] / 1e6, time.perf_counter() - started_at,
                )
            if result["done"]:
                images_pending.pop(0)


_MAINTENANCE_STATE_SQL = """
CREATE TABLE IF NOT EXISTS chat_store_maintenance (key TEXT PRIMARY KEY, value TEXT NOT NULL)
"""
_TRACE_IMAGES_PROGRESS_KEY = "trace_images_rowid"


def _maintenance_value(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute("SELECT value FROM chat_store_maintenance WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else ""


def _set_maintenance_value(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO chat_store_maintenance (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def externalize_trace_images(
    db_path: Path | str,
    *,
    max_rows: int = 16,
    pause_seconds: float = 0.02,
    should_stop: Callable[[], bool] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Move images in rows written before image storage existed into `trace_blobs`.

    Each batch reads and rewrites its rows in one short write transaction, so a
    streaming writer never loses an update. Progress is kept in the database, so a
    finished pass is never scanned again and a stopped one resumes where it ended.
    `done` is False when `should_stop` ended the pass early. `progress` receives the last
    rowid examined and the largest rowid after each batch.
    """
    rows = saved = 0
    with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
        conn.row_factory = sqlite3.Row
        _configure_connection(conn)
        tables = {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"trace_events", "trace_blobs", "trace_blob_refs"} <= tables:
            return {"rows": 0, "bytes": 0, "done": True}
        with conn:
            conn.execute(_MAINTENANCE_STATE_SQL)
            after = int(_maintenance_value(conn, _TRACE_IMAGES_PROGRESS_KEY) or 0)
        last_rowid = int(conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM trace_events").fetchone()[0]) if progress else 0
        while True:
            with conn:
                trace_previews.begin_write(conn)
                last, changed, removed = trace_previews.externalize_stored_images(
                    conn, after_rowid=after, max_rows=max_rows,
                )
                if last is None:
                    # Nothing left: later rows are stored with image storage when written.
                    end = int(conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM trace_events").fetchone()[0])
                    if end > after:
                        _set_maintenance_value(conn, _TRACE_IMAGES_PROGRESS_KEY, str(end))
                    break
                _set_maintenance_value(conn, _TRACE_IMAGES_PROGRESS_KEY, str(last))
            after = last
            rows += changed
            saved += removed
            if progress is not None:
                progress(after, max(last_rowid, after))
            if should_stop is not None and should_stop():
                return {"rows": rows, "bytes": saved, "done": False}
            if pause_seconds > 0:
                time.sleep(pause_seconds)
    return {"rows": rows, "bytes": saved, "done": True}


def inline_trace_images(db_path: Path | str, *, max_rows: int = 16) -> int:
    """Write image data back into trace rows, for a program version without image storage."""
    restored = 0
    after = 0
    with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
        conn.row_factory = sqlite3.Row
        _configure_connection(conn)
        tables = {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "trace_blob_refs" not in tables:
            return 0
        while True:
            with conn:
                trace_previews.begin_write(conn)
                last, changed = trace_previews.inline_stored_images(conn, after_rowid=after, max_rows=max_rows)
                if last is None:
                    if "chat_store_maintenance" in tables:
                        # A later program with image storage scans every row again.
                        conn.execute("DELETE FROM chat_store_maintenance WHERE key = ?", (_TRACE_IMAGES_PROGRESS_KEY,))
                    break
            after = last
            restored += changed
    return restored


def clear_chat_store_prepare_cache() -> None:
    close_chat_store_connections()
    with _MAINTENANCE_LOCK:
        _MAINTENANCE_SCHEDULED.clear()
    _MAINTENANCE_PAUSED.clear()
    with _STORE_PREPARE_LOCK:
        _PREPARED_STORES.clear()
        _SCHEMA_READY_STORES.clear()
    with _MIGRATION_MARKER_LOCK:
        _MIGRATION_MARKERS.clear()


class ChatStore:
    def __init__(self, workspace_dir: Path | str) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.workspace_key = get_chat_workspace_key(self.workspace_dir)
        self.db_path = get_chat_history_db_path(self.workspace_dir)
        self.metadata_path = get_chat_workspace_metadata_path(self.workspace_dir)
        self.legacy_db_path = get_legacy_project_chat_db_path(self.workspace_dir)

    def _shared_user_migration_marker_key(self, bot_id: int, shared_user_id: int) -> str:
        return f"{self.db_path.resolve()}::{int(bot_id)}::{int(shared_user_id)}"

    def _db_exists(self) -> bool:
        return self.db_path.is_file()

    def _write_workspace_metadata(
        self,
        *,
        migrated_from_legacy_project_store: bool,
        legacy_project_db_path: Path | None = None,
    ) -> None:
        now = _utc_now()
        existing = self._read_workspace_metadata()
        payload = {
            **existing,
            "workspace_key": self.workspace_key,
            "working_dir": str(self.workspace_dir),
            "normalized_working_dir": normalize_workspace_dir(self.workspace_dir),
            "created_at": existing.get("created_at") or now,
            "last_accessed_at": now,
            "store_backend": LOCAL_HISTORY_BACKEND,
            "migrated_from_legacy_project_store": bool(
                existing.get("migrated_from_legacy_project_store")
            )
            or migrated_from_legacy_project_store,
            "legacy_project_db_path": str(legacy_project_db_path or existing.get("legacy_project_db_path") or ""),
            "migration_completed_at": (
                now if migrated_from_legacy_project_store else existing.get("migration_completed_at")
            ),
        }
        write_json_atomic(self.metadata_path, payload)

    def _read_workspace_metadata(self) -> dict[str, Any]:
        if not self.metadata_path.is_file():
            return {}
        try:
            payload = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def has_shared_user_migration_marker(self, bot_id: int, shared_user_id: int) -> bool:
        marker_key = self._shared_user_migration_marker_key(bot_id, shared_user_id)
        with _MIGRATION_MARKER_LOCK:
            if marker_key in _MIGRATION_MARKERS:
                return True
            payload = self._read_workspace_metadata()
            marker_map = payload.get("shared_user_migration_completed")
            if isinstance(marker_map, dict) and marker_key in marker_map:
                _MIGRATION_MARKERS.add(marker_key)
                return True
        return False

    def _write_migration_marker(self, bot_id: int, shared_user_id: int, *, completed: bool) -> None:
        marker_key = self._shared_user_migration_marker_key(bot_id, shared_user_id)
        with _STORE_PREPARE_LOCK:
            payload = self._read_workspace_metadata()
            marker_map = payload.get("shared_user_migration_completed")
            if not isinstance(marker_map, dict):
                marker_map = {}
            if completed:
                marker_map[marker_key] = _utc_now()
            else:
                marker_map.pop(marker_key, None)
            payload["shared_user_migration_completed"] = marker_map
            write_json_atomic(self.metadata_path, payload)
        with _MIGRATION_MARKER_LOCK:
            if completed:
                _MIGRATION_MARKERS.add(marker_key)
            else:
                _MIGRATION_MARKERS.discard(marker_key)

    def _migrate_legacy_store(self) -> None:
        if self._db_exists() or not self.legacy_db_path.is_file():
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.legacy_db_path)) as source, closing(sqlite3.connect(self.db_path)) as target:
            source.backup(target)
        self._write_workspace_metadata(
            migrated_from_legacy_project_store=True,
            legacy_project_db_path=self.legacy_db_path,
        )

    def _prepare_store(self, *, create: bool) -> bool:
        with _STORE_PREPARE_LOCK:
            if self.db_path in _PREPARED_STORES and self._db_exists():
                return True
            if self._db_exists():
                self._write_workspace_metadata(migrated_from_legacy_project_store=False)
                _PREPARED_STORES.add(self.db_path)
                return True
            if self.legacy_db_path.is_file():
                self._migrate_legacy_store()
                _PREPARED_STORES.add(self.db_path)
                return True
            if not create:
                return False
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._write_workspace_metadata(migrated_from_legacy_project_store=False)
            _PREPARED_STORES.add(self.db_path)
            return True

    def _connect(self, *, create: bool) -> sqlite3.Connection | None:
        started_at = time.perf_counter()
        try:
            if not self._prepare_store(create=create):
                return None
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            _configure_connection(conn)
            self._ensure_schema_once(conn)
            _hold_store_open(self.db_path)
            return conn
        finally:
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
            diag_log_slow(
                logger,
                "chat_store",
                elapsed_ms,
                op="_connect",
                create=create,
                workspace_key=self.workspace_key,
            )

    @contextmanager
    def _connect_for_write(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect(create=True)
        assert conn is not None
        with closing(conn):
            with conn:
                yield conn

    def _ensure_schema_once(self, conn: sqlite3.Connection) -> None:
        with _STORE_PREPARE_LOCK:
            if self.db_path in _SCHEMA_READY_STORES:
                return
            conn.execute("PRAGMA journal_mode=WAL")
            self._ensure_schema(conn)
            self._fail_interrupted_translations(conn)
            conn.commit()
            _SCHEMA_READY_STORES.add(self.db_path)
        _schedule_store_maintenance(self.db_path)

    def _table_columns(self, conn: sqlite3.Connection, table: str) -> set[str]:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {str(row["name"]) for row in rows}

    def _ensure_column(
        self,
        conn: sqlite3.Connection,
        table: str,
        column_name: str,
        column_type: str,
    ) -> None:
        if column_name in self._table_columns(conn, table):
            return
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column_name} {column_type}")

    def _drop_column(self, conn: sqlite3.Connection, table: str, column_name: str) -> None:
        if column_name not in self._table_columns(conn, table):
            return
        conn.execute(f'ALTER TABLE "{table}" DROP COLUMN "{column_name}"')

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                bot_id INTEGER NOT NULL,
                bot_alias TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                agent_id TEXT NOT NULL DEFAULT 'main',
                cli_type TEXT NOT NULL,
                working_dir TEXT NOT NULL,
                session_epoch INTEGER NOT NULL,
                status TEXT NOT NULL,
                native_provider TEXT,
                native_session_id TEXT,
                native_session_meta_json TEXT,
                agent_prompt_hash TEXT,
                title TEXT,
                last_message_preview TEXT,
                message_count INTEGER NOT NULL DEFAULT 0,
                pinned INTEGER NOT NULL DEFAULT 0,
                archived_at TEXT,
                revision INTEGER NOT NULL DEFAULT 0,
                cluster_team_json TEXT,
                cluster_team_revision INTEGER NOT NULL DEFAULT 0,
                cluster_parent_conversation_id TEXT,
                cluster_assignment_revision INTEGER,
                cluster_model_tier TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS turns (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                user_message_id TEXT NOT NULL,
                assistant_message_id TEXT NOT NULL,
                assistant_state TEXT NOT NULL,
                completion_state TEXT NOT NULL,
                native_provider TEXT,
                native_session_id TEXT,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                error_code TEXT,
                error_message TEXT,
                trace_recovery_attempted_at TEXT,
                trace_recovery_status TEXT,
                context_usage_json TEXT,
                endless_group_id TEXT,
                endless_events_json TEXT,
                workspace_history_discarded_at TEXT,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_conversation_seq
            ON turns(conversation_id, seq);

            CREATE INDEX IF NOT EXISTS idx_turns_native_session
            ON turns(native_provider, native_session_id, completed_at DESC);

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                translation_json TEXT,
                agent_input_text TEXT,
                request_id TEXT,
                content_format TEXT NOT NULL,
                state TEXT NOT NULL,
                updated_revision INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY(turn_id) REFERENCES turns(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id);

            -- Deleting a turn cascades to its messages; without this every deleted turn
            -- scanned the whole messages table.
            CREATE INDEX IF NOT EXISTS idx_messages_turn
            ON messages(turn_id);

            CREATE TABLE IF NOT EXISTS history_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                message_id TEXT NOT NULL,
                operation TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_history_changes_conversation_revision
            ON history_changes(conversation_id, revision, id);

            CREATE TABLE IF NOT EXISTS trace_events (
                id TEXT PRIMARY KEY,
                turn_id TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                kind TEXT NOT NULL,
                raw_type TEXT,
                title TEXT,
                tool_name TEXT,
                call_id TEXT,
                summary TEXT NOT NULL,
                payload_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(turn_id) REFERENCES turns(id) ON DELETE CASCADE
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_trace_events_turn_ordinal
            ON trace_events(turn_id, ordinal);

            CREATE INDEX IF NOT EXISTS idx_trace_events_turn_kind_call
            ON trace_events(turn_id, kind, call_id, ordinal, created_at, id);

            CREATE TABLE IF NOT EXISTS trace_stats (
                turn_id TEXT PRIMARY KEY,
                trace_count INTEGER NOT NULL,
                tool_call_count INTEGER NOT NULL,
                process_count INTEGER NOT NULL,
                content_digest TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                FOREIGN KEY(turn_id) REFERENCES turns(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS voice_turns (
                turn_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                task_submission_key TEXT NOT NULL,
                codex_turn_id TEXT,
                realtime_session_id TEXT,
                user_item_id TEXT,
                assistant_item_id TEXT,
                state TEXT NOT NULL DEFAULT 'active',
                user_transcript_final INTEGER NOT NULL DEFAULT 0,
                assistant_transcript_final INTEGER NOT NULL DEFAULT 0,
                last_seq INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(turn_id) REFERENCES turns(id) ON DELETE CASCADE,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_voice_turns_conversation_submission
            ON voice_turns(conversation_id, task_submission_key);

            CREATE INDEX IF NOT EXISTS idx_voice_turns_submission
            ON voice_turns(task_submission_key);

            CREATE TABLE IF NOT EXISTS voice_events (
                id TEXT PRIMARY KEY,
                turn_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                seq INTEGER,
                event_name TEXT,
                codex_turn_id TEXT,
                realtime_session_id TEXT,
                item_id TEXT,
                role TEXT,
                transcript TEXT,
                is_final INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY(turn_id) REFERENCES turns(id) ON DELETE CASCADE
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_voice_events_turn_event
            ON voice_events(turn_id, event_id);

            CREATE INDEX IF NOT EXISTS idx_voice_events_turn_seq
            ON voice_events(turn_id, seq);
            """
        )
        conn.executescript(trace_previews.SCHEMA)
        conn.execute("DROP INDEX IF EXISTS idx_conversations_identity")
        conversation_columns = {
            "bot_id": "INTEGER NOT NULL DEFAULT 0",
            "bot_alias": "TEXT NOT NULL DEFAULT ''",
            "user_id": "INTEGER NOT NULL DEFAULT 0",
            "agent_id": "TEXT NOT NULL DEFAULT 'main'",
            "cli_type": "TEXT NOT NULL DEFAULT ''",
            "working_dir": "TEXT NOT NULL DEFAULT ''",
            "session_epoch": "INTEGER NOT NULL DEFAULT 0",
            "status": "TEXT NOT NULL DEFAULT 'active'",
            "native_provider": "TEXT",
            "native_session_id": "TEXT",
            "native_session_meta_json": "TEXT",
            "agent_prompt_hash": "TEXT",
            "title": "TEXT",
            "last_message_preview": "TEXT",
            "message_count": "INTEGER NOT NULL DEFAULT 0",
            "pinned": "INTEGER NOT NULL DEFAULT 0",
            "archived_at": "TEXT",
            "revision": "INTEGER NOT NULL DEFAULT 0",
            "cluster_team_json": "TEXT",
            "cluster_team_revision": "INTEGER NOT NULL DEFAULT 0",
            "cluster_parent_conversation_id": "TEXT",
            "cluster_assignment_revision": "INTEGER",
            "cluster_model_tier": "TEXT",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        }
        tiers_missing = "cluster_model_tier" not in self._table_columns(conn, "conversations")
        for column_name, column_type in conversation_columns.items():
            self._ensure_column(conn, "conversations", column_name, column_type)
        if tiers_missing:
            self._recover_cluster_model_tiers(conn)
        conn.execute(
            """
            UPDATE conversations
            SET cluster_team_json = ?
            WHERE agent_id = 'main'
              AND COALESCE(cluster_parent_conversation_id, '') = ''
              AND COALESCE(TRIM(cluster_team_json), '') = ''
            """,
            (ConversationTeam().to_json(),),
        )
        self._ensure_column(conn, "turns", "trace_recovery_attempted_at", "TEXT")
        self._ensure_column(conn, "turns", "trace_recovery_status", "TEXT")
        self._ensure_column(conn, "turns", "context_usage_json", "TEXT")
        self._ensure_column(conn, "turns", "endless_group_id", "TEXT")
        self._ensure_column(conn, "turns", "endless_events_json", "TEXT")
        # Keep persisted tombstones so discarded messages remain hidden.
        self._ensure_column(conn, "turns", "workspace_history_discarded_at", "TEXT")
        self._ensure_column(conn, "messages", "author_user_id", "INTEGER")
        self._ensure_column(conn, "messages", "author_account_id", "TEXT")
        self._ensure_column(conn, "messages", "author_username", "TEXT")
        self._ensure_column(conn, "messages", "updated_revision", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column(conn, "messages", "translation_json", "TEXT")
        self._ensure_column(conn, "messages", "agent_input_text", "TEXT")
        self._ensure_column(conn, "messages", "request_id", "TEXT")
        for column_name, column_type in {
            "conversation_id": "TEXT NOT NULL DEFAULT ''",
            "task_submission_key": "TEXT NOT NULL DEFAULT ''",
            "codex_turn_id": "TEXT",
            "realtime_session_id": "TEXT",
            "user_item_id": "TEXT",
            "assistant_item_id": "TEXT",
            "state": "TEXT NOT NULL DEFAULT 'active'",
            "user_transcript_final": "INTEGER NOT NULL DEFAULT 0",
            "assistant_transcript_final": "INTEGER NOT NULL DEFAULT 0",
            "last_seq": "INTEGER",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        }.items():
            self._ensure_column(conn, "voice_turns", column_name, column_type)
        for column_name, column_type in {
            "turn_id": "TEXT NOT NULL DEFAULT ''",
            "event_id": "TEXT NOT NULL DEFAULT ''",
            "seq": "INTEGER",
            "event_name": "TEXT",
            "codex_turn_id": "TEXT",
            "realtime_session_id": "TEXT",
            "item_id": "TEXT",
            "role": "TEXT",
            "transcript": "TEXT",
            "is_final": "INTEGER",
            "created_at": "TEXT NOT NULL DEFAULT ''",
        }.items():
            self._ensure_column(conn, "voice_events", column_name, column_type)
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_turn_request
            ON messages(turn_id, request_id)
            WHERE request_id IS NOT NULL AND request_id <> ''
            """
        )
        for column_name in ("bot_mode", "assistant_home", "managed_prompt_hash", "prompt_surface_version"):
            self._drop_column(conn, "conversations", column_name)
        self._drop_column(conn, "turns", "managed_prompt_hash")
        conn.execute("DROP INDEX IF EXISTS idx_conversations_scope_updated")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_conversations_agent_scope_updated
            ON conversations(bot_id, user_id, agent_id, working_dir, archived_at, pinned, updated_at)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_conversations_cluster_parent
            ON conversations(cluster_parent_conversation_id, agent_id, cluster_assignment_revision, archived_at)
            """
        )
        self._consolidate_all_endless_groups(conn)

    @staticmethod
    def _recover_cluster_model_tiers(conn: sqlite3.Connection) -> None:
        """Read the tier of child conversations older than its column from the calls that delegated to them."""
        parents = conn.execute(
            """
            SELECT id
            FROM conversations
            WHERE archived_at IS NULL AND id IN (SELECT cluster_parent_conversation_id FROM conversations)
            """
        ).fetchall()
        for (parent_id,) in parents:
            calls = conn.execute(
                """
                SELECT e.payload_json
                FROM turns AS t
                JOIN trace_events AS e ON e.turn_id = t.id
                WHERE t.conversation_id = ? AND e.kind = 'tool_call' AND e.tool_name LIKE '%ask_agent'
                ORDER BY t.seq, e.ordinal
                """,
                (parent_id,),
            )
            tiers: dict[str, str] = {}
            for (payload_json,) in calls:
                payload = _parse_json_dict(payload_json)
                nested = (payload.get("arguments"), payload.get("input"))
                arguments = next((value for value in nested if isinstance(value, dict)), payload)
                tiers[str(arguments.get("agent_id") or "")] = str(arguments.get("model_tier") or "medium")
            conn.executemany(
                """
                UPDATE conversations
                SET cluster_model_tier = ?
                WHERE id = (
                    SELECT id
                    FROM conversations
                    WHERE cluster_parent_conversation_id = ? AND agent_id = ?
                    ORDER BY updated_at DESC, created_at DESC, id DESC
                    LIMIT 1
                )
                """,
                [(tier, parent_id, agent_id) for agent_id, tier in tiers.items()],
            )

    @staticmethod
    def _normalize_endless_event(event: Any, sequence: int) -> dict[str, Any] | None:
        if not isinstance(event, dict):
            return None
        kind = str(event.get("kind") or "").strip().lower()
        text = str(event.get("text") or "").strip()
        if kind not in {"error", "continue"} or not text:
            return None
        try:
            attempt = max(0, int(event.get("attempt") or 0))
        except (TypeError, ValueError):
            attempt = 0
        normalized: dict[str, Any] = {
            "kind": kind,
            "sequence": max(1, int(sequence)),
            "attempt": attempt,
            "text": text,
        }
        code = str(event.get("code") or "").strip()
        if code:
            normalized["code"] = code
        created_at = str(event.get("created_at") or event.get("createdAt") or "").strip()
        if created_at:
            normalized["created_at"] = created_at
        return normalized

    @classmethod
    def _merge_endless_events(cls, *event_lists: Any) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[tuple[str, int, str, str]] = set()
        for event_list in event_lists:
            if not isinstance(event_list, list):
                continue
            for raw_event in event_list:
                event = cls._normalize_endless_event(raw_event, len(merged) + 1)
                if event is None:
                    continue
                key = (
                    str(event["kind"]),
                    int(event["attempt"]),
                    str(event.get("code") or ""),
                    str(event["text"]),
                )
                if key in seen:
                    continue
                seen.add(key)
                event["sequence"] = len(merged) + 1
                merged.append(event)
        if merged and all(str(event.get("created_at") or "").strip() for event in merged):
            merged = sorted(
                enumerate(merged),
                key=lambda item: (
                    str(item[1].get("created_at") or "") or "\uffff",
                    item[0],
                ),
            )
            merged = [event for _, event in merged]
            for sequence, event in enumerate(merged, start=1):
                event["sequence"] = sequence
        return merged

    def _consolidate_endless_group_conn(
        self,
        conn: sqlite3.Connection,
        conversation_id: str,
        group_id: str,
    ) -> bool:
        normalized_conversation_id = str(conversation_id or "").strip()
        normalized_group_id = str(group_id or "").strip()
        if not normalized_conversation_id or not normalized_group_id:
            return False
        rows = conn.execute(
            """
            SELECT
                t.id,
                t.seq,
                t.user_message_id,
                t.assistant_message_id,
                t.assistant_state,
                t.completion_state,
                t.native_provider,
                t.native_session_id,
                t.started_at,
                t.updated_at,
                t.completed_at,
                t.error_code,
                t.error_message,
                t.context_usage_json,
                t.endless_events_json,
                a.content AS assistant_content,
                a.translation_json AS assistant_translation_json,
                a.agent_input_text AS assistant_agent_input_text,
                a.state AS assistant_message_state,
                a.updated_at AS assistant_updated_at
            FROM turns AS t
            JOIN messages AS a ON a.id = t.assistant_message_id
            WHERE t.conversation_id = ?
              AND t.endless_group_id = ?
              AND t.workspace_history_discarded_at IS NULL
            ORDER BY t.seq ASC, t.id ASC
            """,
            (normalized_conversation_id, normalized_group_id),
        ).fetchall()
        if len(rows) <= 1:
            return False

        root = rows[0]
        children = rows[1:]
        now = _utc_now()

        event_lists: list[Any] = []
        try:
            root_events = _parse_json(root["endless_events_json"])
        except (TypeError, json.JSONDecodeError):
            root_events = None
        if isinstance(root_events, list) and root_events:
            event_lists.append(root_events)
        if not event_lists and str(root["assistant_message_state"] or "") == "error":
            event_lists.append([{
                "kind": "error",
                "attempt": 0,
                "text": str(root["assistant_content"] or "").strip(),
            }])
        for child in children:
            try:
                child_events = _parse_json(child["endless_events_json"])
            except (TypeError, json.JSONDecodeError):
                child_events = None
            if isinstance(child_events, list) and child_events:
                event_lists.append(child_events)
            elif str(child["assistant_message_state"] or "") == "error":
                event_lists.append([{
                    "kind": "error",
                    "attempt": max(0, int(child["seq"] or 0) - int(root["seq"] or 0)),
                    "text": str(child["assistant_content"] or "").strip(),
                }])
        merged_events = self._merge_endless_events(*event_lists)

        latest = rows[-1]
        latest_content = ""
        latest_translation_json = None
        latest_agent_input_text = None
        for item in reversed(rows):
            if str(item["assistant_content"] or "").strip():
                latest_content = str(item["assistant_content"] or "")
                latest_translation_json = item["assistant_translation_json"]
                latest_agent_input_text = item["assistant_agent_input_text"]
                break
        if not latest_content:
            latest_content = str(root["assistant_content"] or "")
            latest_translation_json = root["assistant_translation_json"]
            latest_agent_input_text = root["assistant_agent_input_text"]

        latest_message_state = str(latest["assistant_message_state"] or latest["assistant_state"] or "streaming")
        latest_completion_state = str(latest["completion_state"] or "streaming")
        native_provider = str(latest["native_provider"] or root["native_provider"] or "").strip() or None
        native_session_id = str(latest["native_session_id"] or root["native_session_id"] or "").strip() or None
        context_usage_json = latest["context_usage_json"] or root["context_usage_json"]
        completed_at = latest["completed_at"]
        if not completed_at and latest_completion_state == "completed":
            completed_at = latest["updated_at"]

        conn.execute(
            """
            UPDATE turns
            SET assistant_state = ?,
                completion_state = ?,
                native_provider = ?,
                native_session_id = ?,
                updated_at = ?,
                completed_at = ?,
                error_code = ?,
                error_message = ?,
                context_usage_json = ?,
                endless_events_json = ?
            WHERE id = ?
            """,
            (
                latest_message_state,
                latest_completion_state,
                native_provider,
                native_session_id,
                str(latest["updated_at"] or now),
                completed_at,
                latest["error_code"],
                latest["error_message"],
                context_usage_json,
                json.dumps(merged_events, ensure_ascii=False) if merged_events else None,
                str(root["id"]),
            ),
        )
        conn.execute(
            """
            UPDATE messages
            SET translation_json = ?,
                agent_input_text = ?,
                content = ?,
                state = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                latest_translation_json,
                latest_agent_input_text,
                latest_content,
                latest_message_state,
                str(latest["assistant_updated_at"] or latest["updated_at"] or now),
                str(root["assistant_message_id"]),
            ),
        )

        next_ordinal_row = conn.execute(
            "SELECT COALESCE(MAX(ordinal), 0) + 1 AS next_ordinal FROM trace_events WHERE turn_id = ?",
            (str(root["id"]),),
        ).fetchone()
        next_ordinal = int(next_ordinal_row["next_ordinal"] or 1)
        for child in children:
            trace_rows = conn.execute(
                """
                SELECT id, kind, raw_type, title, tool_name, call_id, summary, payload_json, created_at
                FROM trace_events
                WHERE turn_id = ?
                ORDER BY ordinal ASC, created_at ASC, id ASC
                """,
                (str(child["id"]),),
            ).fetchall()
            for trace_row in trace_rows:
                copied_event_id = f"trace_{uuid.uuid4().hex}"
                conn.execute(
                    """
                    INSERT INTO trace_events (
                        id, turn_id, ordinal, kind, raw_type, title, tool_name,
                        call_id, summary, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        copied_event_id,
                        str(root["id"]),
                        next_ordinal,
                        trace_row["kind"],
                        trace_row["raw_type"],
                        trace_row["title"],
                        trace_row["tool_name"],
                        trace_row["call_id"],
                        trace_row["summary"],
                        trace_row["payload_json"],
                        trace_row["created_at"],
                    ),
                )
                trace_previews.copy_image_refs(conn, str(trace_row["id"]), copied_event_id)
                next_ordinal += 1

        child_message_ids = [
            str(message_id)
            for child in children
            for message_id in (child["user_message_id"], child["assistant_message_id"])
            if str(message_id or "").strip()
        ]
        child_turn_ids = [str(child["id"]) for child in children]
        trace_turn_ids = [str(root["id"]), *child_turn_ids]
        conn.execute(
            f"DELETE FROM trace_stats WHERE turn_id IN ({', '.join('?' for _ in trace_turn_ids)})",
            trace_turn_ids,
        )
        placeholders = ", ".join("?" for _ in child_turn_ids)
        conn.execute(f"DELETE FROM turns WHERE id IN ({placeholders})", child_turn_ids)

        self._record_message_changes(
            conn,
            normalized_conversation_id,
            [str(root["assistant_message_id"])],
            operation="upsert",
            now=now,
        )
        self._record_message_changes(
            conn,
            normalized_conversation_id,
            child_message_ids,
            operation="delete",
            now=now,
        )
        conn.execute(
            """
            UPDATE conversations
            SET last_message_preview = ?,
                message_count = (SELECT COUNT(*) FROM messages WHERE conversation_id = ?),
                updated_at = ?
            WHERE id = ?
            """,
            (
                self._summarize_preview(latest_content),
                normalized_conversation_id,
                now,
                normalized_conversation_id,
            ),
        )
        return True

    def _consolidate_all_endless_groups(self, conn: sqlite3.Connection) -> None:
        groups = conn.execute(
            """
            SELECT conversation_id, endless_group_id
            FROM turns
            WHERE COALESCE(TRIM(endless_group_id), '') != ''
              AND workspace_history_discarded_at IS NULL
            GROUP BY conversation_id, endless_group_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        for row in groups:
            self._consolidate_endless_group_conn(
                conn,
                str(row["conversation_id"]),
                str(row["endless_group_id"]),
            )

    def _fail_interrupted_translations(self, conn: sqlite3.Connection) -> None:
        # Runs once per database per process, before any new translation can be saved.
        rows = conn.execute(
            """
            SELECT m.id, m.conversation_id, m.translation_json
            FROM messages AS m
            JOIN turns AS t ON t.id = m.turn_id
            WHERE t.workspace_history_discarded_at IS NULL
              AND json_valid(m.translation_json)
              AND (
                json_extract(m.translation_json, '$.status') = 'pending'
                OR json_extract(m.translation_json, '$.awaiting_decision') IS NOT NULL
              )
            """
        ).fetchall()
        for row in rows:
            translation = _parse_json_dict(row["translation_json"])
            # A turn waiting for the user's decision ended with the process; keep its failure reason.
            translation.pop("awaiting_decision", None)
            if translation.get("status") == "pending":
                translation.update(status="failed", error="interrupted")
            conn.execute(
                "UPDATE messages SET translation_json = ? WHERE id = ?",
                (json.dumps(translation, ensure_ascii=False), row["id"]),
            )
            self._record_message_changes(
                conn, row["conversation_id"], [row["id"]], operation="upsert",
            )

    def _next_conversation_revision(self, conn: sqlite3.Connection, conversation_id: str) -> int:
        result = conn.execute(
            "UPDATE conversations SET revision = revision + 1 WHERE id = ?",
            (conversation_id,),
        )
        if result.rowcount == 0:
            raise KeyError(conversation_id)
        row = conn.execute(
            "SELECT revision FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        return int(row["revision"] if row is not None else 0)

    def _record_message_changes(
        self,
        conn: sqlite3.Connection,
        conversation_id: str,
        message_ids: list[str] | tuple[str, ...],
        *,
        operation: str,
        revision: int | None = None,
        now: str | None = None,
    ) -> int:
        normalized_ids = list(dict.fromkeys(str(message_id or "").strip() for message_id in message_ids))
        normalized_ids = [message_id for message_id in normalized_ids if message_id]
        if not normalized_ids:
            return self.get_conversation_revision(conversation_id, conn=conn)
        current_revision = revision or self._next_conversation_revision(conn, conversation_id)
        timestamp = now or _utc_now()
        placeholders = ", ".join("?" for _ in normalized_ids)
        # A delta reply only uses each message's latest change, so a new change makes the
        # older rows of that message dead weight; a streaming answer used to add one per second.
        conn.execute(
            f"DELETE FROM history_changes WHERE conversation_id = ? AND message_id IN ({placeholders})",
            (conversation_id, *normalized_ids),
        )
        if operation == "upsert":
            conn.execute(
                f"UPDATE messages SET updated_revision = ? WHERE id IN ({placeholders})",
                (current_revision, *normalized_ids),
            )
        conn.executemany(
            """
            INSERT INTO history_changes (
                conversation_id, revision, message_id, operation, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (conversation_id, current_revision, message_id, operation, timestamp)
                for message_id in normalized_ids
            ],
        )
        return current_revision

    def get_conversation_revision(
        self,
        conversation_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> int:
        normalized = str(conversation_id or "").strip()
        if conn is not None:
            row = conn.execute(
                "SELECT revision FROM conversations WHERE id = ?",
                (normalized,),
            ).fetchone()
            if row is None:
                raise KeyError(normalized)
            return int(row["revision"] or 0)
        read_conn = self._connect(create=False)
        if read_conn is None:
            raise KeyError(normalized)
        with closing(read_conn):
            return self.get_conversation_revision(normalized, conn=read_conn)

    @staticmethod
    def _normalize_voice_state(value: Any, *, default: str = "active") -> str:
        state = str(value or "").strip().lower()
        return state if state in {"active", "completed", "failed", "interrupted", "unknown"} else default

    @staticmethod
    def _voice_bool(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() in {"1", "true", "yes", "on", "final", "completed"}

    @staticmethod
    def _voice_event_id(event: dict[str, Any]) -> str:
        event_id = str(event.get("event_id") or event.get("id") or "").strip()
        if event_id:
            return event_id
        seq = event.get("seq")
        try:
            if seq is not None and str(seq).strip() != "":
                return f"seq:{int(seq)}"
        except (TypeError, ValueError):
            pass
        stable = {
            key: event.get(key)
            for key in (
                "event_name", "type", "codex_turn_id", "realtime_session_id",
                "item_id", "role", "transcript", "is_final", "task_state",
            )
        }
        return "hash:" + hashlib.sha256(
            json.dumps(stable, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()

    def _voice_row(self, conn: sqlite3.Connection, turn_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM voice_turns WHERE turn_id = ?",
            (str(turn_id or "").strip(),),
        ).fetchone()
        if row is None:
            raise KeyError(turn_id)
        return row

    def _voice_meta_from_row(
        self,
        conn: sqlite3.Connection,
        voice_row: sqlite3.Row,
        *,
        assistant_message_id: str,
        trace_count: int = 0,
    ) -> dict[str, Any]:
        user_final = bool(int(voice_row["user_transcript_final"] or 0))
        assistant_final = bool(int(voice_row["assistant_transcript_final"] or 0))
        task_row = conn.execute(
            """
            SELECT
                (SELECT content FROM messages WHERE id = t.user_message_id) AS user_content,
                (SELECT content FROM messages WHERE id = t.assistant_message_id) AS assistant_content,
                (SELECT COUNT(*) FROM voice_events WHERE turn_id = t.id) AS event_count
            FROM turns AS t
            WHERE t.id = ?
            """,
            (str(voice_row["turn_id"] or ""),),
        ).fetchone()
        user_persisted = bool(task_row and str(task_row["user_content"] or ""))
        assistant_persisted = bool(task_row and str(task_row["assistant_content"] or ""))
        return {
            "tcb_turn_id": str(voice_row["turn_id"] or ""),
            "assistant_message_id": assistant_message_id,
            "codex_turn_id": str(voice_row["codex_turn_id"] or ""),
            "realtime_session_id": str(voice_row["realtime_session_id"] or ""),
            "state": self._normalize_voice_state(voice_row["state"]),
            "conversation_id": str(voice_row["conversation_id"] or ""),
            "transcript_state": {
                "user": {
                    "item_id": str(voice_row["user_item_id"] or ""),
                    "is_final": user_final,
                    "persisted": user_persisted,
                },
                "assistant": {
                    "item_id": str(voice_row["assistant_item_id"] or ""),
                    "is_final": assistant_final,
                    "persisted": assistant_persisted,
                },
                "user_final": user_final,
                "assistant_final": assistant_final,
            },
            "persistence": {
                "user_transcript": user_persisted,
                "assistant_transcript": assistant_persisted,
                "trace": bool(trace_count),
                "voice_events": int(task_row["event_count"] or 0) if task_row else 0,
                "last_seq": voice_row["last_seq"],
            },
            "task_submission_key": str(voice_row["task_submission_key"] or ""),
            "user_item_id": str(voice_row["user_item_id"] or ""),
            "assistant_item_id": str(voice_row["assistant_item_id"] or ""),
            "last_seq": voice_row["last_seq"],
        }

    def _voice_rows_for_turn_ids(
        self,
        conn: sqlite3.Connection,
        turn_ids: list[str],
    ) -> dict[str, sqlite3.Row]:
        normalized_turn_ids = list(dict.fromkeys(str(turn_id or "").strip() for turn_id in turn_ids))
        normalized_turn_ids = [turn_id for turn_id in normalized_turn_ids if turn_id]
        if not normalized_turn_ids:
            return {}
        rows_by_turn: dict[str, sqlite3.Row] = {}
        # Keep room below SQLite's default host-parameter limit for legacy
        # callers that request an unbounded conversation history.
        for offset in range(0, len(normalized_turn_ids), 900):
            batch = normalized_turn_ids[offset : offset + 900]
            placeholders = ", ".join("?" for _ in batch)
            rows = conn.execute(
                f"SELECT * FROM voice_turns WHERE turn_id IN ({placeholders})",
                batch,
            ).fetchall()
            rows_by_turn.update({str(row["turn_id"] or ""): row for row in rows})
        return rows_by_turn

    def _update_voice_message_conn(
        self,
        conn: sqlite3.Connection,
        message_id: str,
        content: str,
        *,
        state: str,
        now: str,
        changed_message_ids: list[str],
    ) -> bool:
        row = conn.execute(
            "SELECT content, state FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if row is None:
            raise KeyError(message_id)
        if str(row["content"] or "") == content and str(row["state"] or "") == state:
            return False
        conn.execute(
            """
            UPDATE messages
            SET translation_json = CASE WHEN content = ? THEN translation_json END,
                agent_input_text = CASE WHEN content = ? THEN agent_input_text END,
                content = ?, state = ?, updated_at = ?
            WHERE id = ?
            """,
            (content, content, content, state, now, message_id),
        )
        if message_id not in changed_message_ids:
            changed_message_ids.append(message_id)
        return True

    def _append_trace_events_conn(
        self,
        conn: sqlite3.Connection,
        turn_id: str,
        events: list[dict[str, Any]],
        *,
        now: str,
    ) -> bool:
        normalized_events = [dict(event) for event in events if isinstance(event, dict)]
        if not normalized_events:
            return False
        trace_previews.begin_write(conn)
        pilot = any(event.get("kind") == "tool_result" for event in normalized_events) and trace_body_policy.for_append(
            conn, self.workspace_key, self.db_path
        )
        row = conn.execute(
            "SELECT COALESCE(MAX(ordinal), 0) + 1 AS next_ordinal FROM trace_events WHERE turn_id = ?",
            (turn_id,),
        ).fetchone()
        next_ordinal = int(row["next_ordinal"])
        for event in normalized_events:
            kind = str(event.get("kind") or "unknown")
            call_id = str(event.get("call_id") or "")
            if kind == "tool_result" and call_id:
                existing = conn.execute(
                    """
                    SELECT id FROM trace_events INDEXED BY idx_trace_events_turn_kind_call
                    WHERE turn_id = ? AND kind = ? AND call_id = ?
                    ORDER BY ordinal ASC, created_at ASC, id ASC LIMIT 1
                    """, (turn_id, kind, call_id),
                ).fetchone()
                if existing is not None:
                    trace_previews.write_event(conn, turn_id, next_ordinal, existing["id"], event, now, update=True, pilot=pilot)
                    continue
            trace_previews.write_event(conn, turn_id, next_ordinal, f"trace_{uuid.uuid4().hex}", event, now, pilot=pilot)
            next_ordinal += 1
        conn.execute("UPDATE turns SET updated_at = ? WHERE id = ?", (now, turn_id))
        return True

    def _next_turn_seq(self, conn: sqlite3.Connection, conversation_id: str) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM turns WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        return int(row["next_seq"])

    def _provider_scope_clause(
        self,
        *,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
        column: str = "native_provider",
    ) -> tuple[str, list[Any]]:
        placeholders = ", ".join("?" for _ in CLI_HISTORY_PROVIDERS)
        clauses = [f"AND LOWER(TRIM(COALESCE({column}, ''))) IN ({placeholders})"]
        params: list[Any] = list(CLI_HISTORY_PROVIDERS)
        provider = str(native_provider or "").strip()
        exclude = str(native_provider_exclude or "").strip()
        if provider:
            clauses.append(f"AND {column} = ?")
            params.append(provider)
        if exclude:
            clauses.append(f"AND COALESCE({column}, '') != ?")
            params.append(exclude)
        return ("\n".join(clauses), params)

    def _get_active_conversation_id(
        self,
        conn: sqlite3.Connection,
        *,
        bot_id: int,
        user_id: int,
        agent_id: str = "main",
        working_dir: str,
        session_epoch: int,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> str | None:
        params: list[Any] = [bot_id, user_id, str(agent_id or "main"), working_dir, session_epoch]
        provider_clause, provider_params = self._provider_scope_clause(
            native_provider=native_provider,
            native_provider_exclude=native_provider_exclude,
        )
        params.extend(provider_params)
        row = conn.execute(
            f"""
            SELECT id
            FROM conversations
            WHERE bot_id = ? AND user_id = ? AND agent_id = ? AND working_dir = ? AND session_epoch = ? AND archived_at IS NULL
            {provider_clause}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT 1
            """,
            params,
        ).fetchone()
        if row is None:
            return None
        return str(row["id"])

    def _get_scoped_conversation_id(
        self,
        conn: sqlite3.Connection,
        *,
        conversation_id: str | None,
        bot_id: int,
        user_id: int,
        agent_id: str = "main",
        working_dir: str,
        session_epoch: int,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> str | None:
        normalized_id = str(conversation_id or "").strip()
        if not normalized_id:
            return self._get_active_conversation_id(
                conn,
                bot_id=bot_id,
                user_id=user_id,
                agent_id=agent_id,
                working_dir=working_dir,
                session_epoch=session_epoch,
                native_provider=native_provider,
                native_provider_exclude=native_provider_exclude,
            )

        provider_clause, provider_params = self._provider_scope_clause(
            native_provider=native_provider,
            native_provider_exclude=native_provider_exclude,
        )
        row = conn.execute(
            f"""
            SELECT id
            FROM conversations
            WHERE id = ? AND bot_id = ? AND user_id = ? AND agent_id = ? AND working_dir = ? AND archived_at IS NULL
            {provider_clause}
            """,
            [normalized_id, bot_id, user_id, str(agent_id or "main"), working_dir, *provider_params],
        ).fetchone()
        if row is None:
            return None
        return str(row["id"])

    def _get_or_create_conversation(
        self,
        conn: sqlite3.Connection,
        *,
        bot_id: int,
        bot_alias: str,
        user_id: int,
        agent_id: str = "main",
        cli_type: str,
        working_dir: str,
        session_epoch: int,
        native_provider: str,
        agent_prompt_hash: str | None = None,
    ) -> tuple[str, int]:
        now = _utc_now()
        row = conn.execute(
            """
            SELECT id
            FROM conversations
            WHERE bot_id = ? AND user_id = ? AND agent_id = ? AND cli_type = ? AND working_dir = ? AND session_epoch = ? AND native_provider = ? AND archived_at IS NULL
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT 1
            """,
            (bot_id, user_id, str(agent_id or "main"), cli_type, working_dir, session_epoch, native_provider),
        ).fetchone()

        if row is not None:
            conversation_id = str(row["id"])
            conn.execute(
                """
                UPDATE conversations
                SET bot_alias = ?,
                    cli_type = ?,
                    status = ?,
                    native_provider = ?,
                    agent_prompt_hash = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    bot_alias,
                    cli_type,
                    "active",
                    native_provider,
                    agent_prompt_hash,
                    now,
                    conversation_id,
                ),
            )
            return conversation_id, self._next_turn_seq(conn, conversation_id)

        conversation_id = f"conv_{uuid.uuid4().hex}"
        conn.execute(
            """
            INSERT INTO conversations (
                id,
                bot_id,
                bot_alias,
                user_id,
                agent_id,
                cli_type,
                working_dir,
                session_epoch,
                status,
                native_provider,
                native_session_id,
                native_session_meta_json,
                agent_prompt_hash,
                title,
                last_message_preview,
                message_count,
                pinned,
                archived_at,
                cluster_team_json,
                cluster_team_revision,
                cluster_parent_conversation_id,
                cluster_assignment_revision,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                bot_id,
                bot_alias,
                user_id,
                str(agent_id or "main"),
                cli_type,
                working_dir,
                session_epoch,
                "active",
                native_provider,
                None,
                None,
                agent_prompt_hash,
                "",
                "",
                0,
                0,
                None,
                ConversationTeam().to_json(),
                0,
                None,
                None,
                now,
                now,
            ),
        )
        return conversation_id, 1

    def _conversation_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        native_session_meta = _parse_json_dict(row["native_session_meta_json"])
        cluster_team = ConversationTeam.from_json(row["cluster_team_json"])
        assignment_revision = row["cluster_assignment_revision"]
        return {
            "id": str(row["id"]),
            "bot_id": int(row["bot_id"]),
            "bot_alias": str(row["bot_alias"] or ""),
            "user_id": int(row["user_id"]),
            "agent_id": str(row["agent_id"] or "main"),
            "cli_type": str(row["cli_type"] or ""),
            "working_dir": str(row["working_dir"] or ""),
            "session_epoch": int(row["session_epoch"] or 0),
            "status": str(row["status"] or "active"),
            "native_provider": str(row["native_provider"] or ""),
            "native_session_id": str(row["native_session_id"] or ""),
            "native_session_meta": native_session_meta,
            "agent_prompt_hash": str(row["agent_prompt_hash"] or ""),
            "title": str(row["title"] or ""),
            "last_message_preview": str(row["last_message_preview"] or ""),
            "message_count": int(row["message_count"] or 0),
            "pinned": bool(row["pinned"]),
            "archived_at": str(row["archived_at"] or ""),
            "cluster_team": cluster_team.to_dict(),
            "cluster_team_revision": int(row["cluster_team_revision"] or 0),
            "cluster_parent_conversation_id": str(row["cluster_parent_conversation_id"] or ""),
            "cluster_assignment_revision": (
                int(assignment_revision) if assignment_revision is not None else None
            ),
            "created_at": str(row["created_at"] or ""),
            "updated_at": str(row["updated_at"] or ""),
        }

    def create_conversation(
        self,
        *,
        bot_id: int,
        bot_alias: str,
        user_id: int,
        agent_id: str = "main",
        cli_type: str,
        working_dir: str,
        session_epoch: int,
        native_provider: str,
        title: str = "",
        agent_prompt_hash: str | None = None,
        cluster_parent_conversation_id: str | None = None,
        cluster_assignment_revision: int | None = None,
    ) -> str:
        now = _utc_now()
        conversation_id = f"conv_{uuid.uuid4().hex}"
        normalized_title = str(title or "").strip()
        normalized_parent_id = str(cluster_parent_conversation_id or "").strip() or None
        normalized_assignment_revision: int | None = None
        if cluster_assignment_revision is not None:
            normalized_assignment_revision = int(cluster_assignment_revision)
            if normalized_assignment_revision < 1:
                raise ValueError("cluster_assignment_revision 必须是正整数")
        cluster_team_json = None if normalized_parent_id else ConversationTeam().to_json()
        with self._connect_for_write() as conn:
            conn.execute(
                """
                INSERT INTO conversations (
                    id,
                    bot_id,
                    bot_alias,
                    user_id,
                    agent_id,
                    cli_type,
                    working_dir,
                    session_epoch,
                    status,
                    native_provider,
                    native_session_id,
                    native_session_meta_json,
                    agent_prompt_hash,
                    title,
                    last_message_preview,
                    message_count,
                    pinned,
                    archived_at,
                    cluster_team_json,
                    cluster_team_revision,
                    cluster_parent_conversation_id,
                    cluster_assignment_revision,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    bot_id,
                    bot_alias,
                    user_id,
                    str(agent_id or "main"),
                    cli_type,
                    working_dir,
                    session_epoch,
                    "active",
                    native_provider,
                    None,
                    None,
                    agent_prompt_hash,
                    normalized_title,
                    "",
                    0,
                    0,
                    None,
                    cluster_team_json,
                    0,
                    normalized_parent_id,
                    normalized_assignment_revision,
                    now,
                    now,
                ),
            )
        return conversation_id

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(conversation_id)
        with closing(conn):
            with conn:
                row = conn.execute(
                    "SELECT * FROM conversations WHERE id = ?",
                    (conversation_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(conversation_id)
                return self._add_last_cluster_settings(conn, [self._conversation_from_row(row)])[0]

    @staticmethod
    def _add_last_cluster_settings(
        conn: sqlite3.Connection,
        conversations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Add to every role of the conversations' teams the tier and CLI that its latest task ran on."""
        roles = {
            (conversation["id"], assignment["agent_id"], assignment["assignment_revision"]): assignment
            for conversation in conversations
            for assignment in conversation["cluster_team"]["assignments"]
        }
        if not roles:
            return conversations
        parent_ids = sorted({conversation_id for conversation_id, _agent_id, _revision in roles})
        rows = conn.execute(
            f"""
            SELECT cluster_parent_conversation_id, agent_id, cluster_assignment_revision,
                   cluster_model_tier, cli_type, MAX(updated_at)
            FROM conversations
            WHERE cluster_parent_conversation_id IN ({", ".join("?" * len(parent_ids))})
              AND cluster_model_tier <> ''
            GROUP BY cluster_parent_conversation_id, agent_id, cluster_assignment_revision
            """,
            parent_ids,
        )
        for parent_id, agent_id, revision, model_tier, cli_type, _updated_at in rows:
            assignment = roles.get((parent_id, agent_id, revision))
            if assignment is not None:
                assignment.update(last_model_tier=model_tier, last_cli_type=cli_type)
        return conversations

    def record_cluster_model_tier(self, conversation_id: str, model_tier: str) -> None:
        """Keep the tier of the task a child conversation is running; its CLI is the conversation's own."""
        with self._connect_for_write() as conn:
            conn.execute(
                "UPDATE conversations SET cluster_model_tier = ? WHERE id = ?",
                (model_tier, conversation_id),
            )

    @staticmethod
    def _cluster_team_state(conversation: dict[str, Any]) -> dict[str, Any]:
        return {
            "cluster_team": conversation["cluster_team"],
            "cluster_team_revision": conversation["cluster_team_revision"],
        }

    def get_conversation_team(self, conversation_id: str) -> dict[str, Any]:
        return self._cluster_team_state(self.get_conversation(conversation_id))

    def update_conversation_team(
        self,
        conversation_id: str,
        team: ConversationTeam | dict[str, Any] | None,
        *,
        expected_revision: int,
    ) -> dict[str, Any]:
        normalized_id = str(conversation_id or "").strip()
        normalized_expected_revision = int(expected_revision)
        if normalized_expected_revision < 0:
            raise ValueError("expected_revision 不能为负数")
        normalized_team = ConversationTeam.from_value(team)
        now = _utc_now()
        with self._connect_for_write() as conn:
            result = conn.execute(
                """
                UPDATE conversations
                SET cluster_team_json = ?,
                    cluster_team_revision = cluster_team_revision + 1,
                    updated_at = ?
                WHERE id = ?
                  AND COALESCE(cluster_parent_conversation_id, '') = ''
                  AND cluster_team_revision = ?
                """,
                (
                    normalized_team.to_json(),
                    now,
                    normalized_id,
                    normalized_expected_revision,
                ),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (normalized_id,),
            ).fetchone()
            if row is None:
                raise KeyError(normalized_id)
            [conversation] = self._add_last_cluster_settings(conn, [self._conversation_from_row(row)])
            if result.rowcount == 0:
                if conversation["cluster_parent_conversation_id"]:
                    raise ValueError("子会话不能保存主会话编组")
                current_state = self._cluster_team_state(conversation)
                raise ClusterTeamChangedError(
                    normalized_id,
                    normalized_expected_revision,
                    current_state,
                )
            return self._cluster_team_state(conversation)

    def find_active_cluster_child_conversation(
        self,
        *,
        parent_conversation_id: str,
        agent_id: str,
        assignment_revision: int,
        execution_mode: str,
        cli_type: str = "",
    ) -> dict[str, Any] | None:
        conn = self._connect(create=False)
        if conn is None:
            return None
        normalized_parent_id = str(parent_conversation_id or "").strip()
        normalized_agent_id = str(agent_id or "").strip()
        normalized_assignment_revision = int(assignment_revision)
        normalized_cli_type = str(cli_type or "").strip().lower()
        if normalized_assignment_revision < 1:
            raise ValueError("assignment_revision 必须是正整数")
        provider_clause, provider_params = self._provider_scope_clause()
        cli_clause = "AND cli_type = ?" if normalized_cli_type else ""
        with closing(conn):
            with conn:
                row = conn.execute(
                    f"""
                    SELECT *
                    FROM conversations
                    WHERE cluster_parent_conversation_id = ?
                      AND agent_id = ?
                      AND cluster_assignment_revision = ?
                      AND archived_at IS NULL
                      AND status = 'active'
                      {provider_clause}
                      {cli_clause}
                    ORDER BY updated_at DESC, created_at DESC, id DESC
                    LIMIT 1
                    """,
                    [
                        normalized_parent_id,
                        normalized_agent_id,
                        normalized_assignment_revision,
                        *provider_params,
                        *([normalized_cli_type] if normalized_cli_type else []),
                    ],
                ).fetchone()
        return self._conversation_from_row(row) if row is not None else None

    def deactivate_cluster_child_conversations(self, parent_conversation_id: str) -> int:
        normalized_parent_id = str(parent_conversation_id or "").strip()
        if not normalized_parent_id:
            return 0
        now = _utc_now()
        with self._connect_for_write() as conn:
            result = conn.execute(
                """
                UPDATE conversations
                SET status = 'inactive',
                    native_session_id = NULL,
                    native_session_meta_json = NULL,
                    updated_at = ?
                WHERE cluster_parent_conversation_id = ?
                  AND archived_at IS NULL
                  AND status = 'active'
                """,
                (now, normalized_parent_id),
            )
        return max(0, int(result.rowcount or 0))

    def deactivate_cluster_children_of_scope(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        agent_id: str,
    ) -> list[str]:
        """Deactivate the child conversations of every main conversation in one chat scope.

        Returns the IDs of the child conversations it deactivated.
        """
        conn = self._connect(create=False)
        if conn is None:
            return []
        now = _utc_now()
        with closing(conn):
            with conn:
                child_ids = [
                    str(row[0])
                    for row in conn.execute(
                        """
                        SELECT id
                        FROM conversations
                        WHERE archived_at IS NULL
                          AND status = 'active'
                          AND cluster_parent_conversation_id IN (
                              SELECT id
                              FROM conversations
                              WHERE bot_id = ? AND user_id = ? AND working_dir = ? AND agent_id = ?
                          )
                        """,
                        (bot_id, user_id, working_dir, agent_id),
                    ).fetchall()
                ]
                conn.executemany(
                    """
                    UPDATE conversations
                    SET status = 'inactive',
                        native_session_id = NULL,
                        native_session_meta_json = NULL,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    [(now, child_id) for child_id in child_ids],
                )
        return child_ids

    def list_cluster_resize_blockers(
        self,
        *,
        bot_id: int,
        slot_agent_ids: list[str] | tuple[str, ...],
        target_size: int,
    ) -> list[dict[str, Any]]:
        conn = self._connect(create=False)
        if conn is None:
            return []
        normalized_slot_ids = list(
            dict.fromkeys(
                agent_id
                for agent_id in (str(value or "").strip() for value in slot_agent_ids)
                if agent_id
            )
        )
        normalized_target_size = max(0, min(int(target_size), len(normalized_slot_ids)))
        active_agent_ids = set(normalized_slot_ids[:normalized_target_size])
        slot_positions = {
            agent_id: ordinal
            for ordinal, agent_id in enumerate(normalized_slot_ids, start=1)
        }
        provider_clause, provider_params = self._provider_scope_clause()
        with closing(conn):
            with conn:
                rows = conn.execute(
                    f"""
                    SELECT *
                    FROM conversations
                    WHERE bot_id = ?
                      AND (agent_id = 'main' OR substr(agent_id, 1, 1) = '@')
                      AND COALESCE(cluster_parent_conversation_id, '') = ''
                      AND archived_at IS NULL
                      {provider_clause}
                    ORDER BY updated_at DESC, created_at DESC, id DESC
                    """,
                    [int(bot_id), *provider_params],
                ).fetchall()

        blockers: list[dict[str, Any]] = []
        for row in rows:
            conversation = self._conversation_from_row(row)
            assignments = conversation["cluster_team"]["assignments"]
            outside_agent_ids = [
                str(assignment["agent_id"])
                for assignment in assignments
                if str(assignment["agent_id"]) not in active_agent_ids
            ]
            if not outside_agent_ids:
                continue
            minimum_size = max(
                slot_positions.get(agent_id, len(normalized_slot_ids) + 1)
                for agent_id in outside_agent_ids
            )
            blockers.append(
                {
                    "conversation_id": conversation["id"],
                    "title": conversation["title"],
                    "execution_mode": "cli",
                    "role_count": len(assignments),
                    "outside_agent_ids": outside_agent_ids,
                    "minimum_size": minimum_size,
                }
            )
        return blockers

    def get_conversation_native_provider(self, conversation_id: str) -> str:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(conversation_id)
        with closing(conn):
            with conn:
                row = conn.execute(
                    "SELECT native_provider FROM conversations WHERE id = ? AND archived_at IS NULL",
                    (conversation_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(conversation_id)
                return str(row["native_provider"] or "")

    def get_conversation_native_session(self, conversation_id: str) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(conversation_id)
        with closing(conn):
            with conn:
                row = conn.execute(
                    """
                    SELECT native_session_id, native_session_meta_json
                    FROM conversations
                    WHERE id = ? AND archived_at IS NULL
                    """,
                    (conversation_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(conversation_id)
                return {
                    "session_id": str(row["native_session_id"] or ""),
                    "meta": _parse_json_dict(row["native_session_meta_json"]),
                }

    def set_conversation_native_session(
        self,
        conversation_id: str,
        session_id: str | None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        normalized_session_id = str(session_id or "").strip()
        normalized_meta = dict(meta) if isinstance(meta, dict) else {}
        meta_json = json.dumps(normalized_meta, ensure_ascii=False) if normalized_session_id else None
        now = _utc_now()
        with self._connect_for_write() as conn:
            conn.execute(
                """
                UPDATE conversations
                SET native_session_id = ?,
                    native_session_meta_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (normalized_session_id or None, meta_json, now, conversation_id),
            )

    def list_conversations(
        self,
        *,
        bot_id: int,
        user_id: int,
        agent_id: str = "main",
        working_dir: str,
        limit: int = 50,
        query: str = "",
        include_archived: bool = False,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> list[dict[str, Any]]:
        conn = self._connect(create=False)
        if conn is None:
            return []

        safe_limit = max(1, min(int(limit), 100))
        normalized_query, tokens = _normalize_search_query(query)
        unicode_casefold = _tokens_need_unicode_casefold(tokens)
        archived_clause = "" if include_archived else "AND archived_at IS NULL"
        query_clause = ""
        params: list[Any] = [bot_id, user_id, str(agent_id or "main"), working_dir]
        provider_clause, provider_params = self._provider_scope_clause(
            native_provider=native_provider,
            native_provider_exclude=native_provider_exclude,
        )
        params.extend(provider_params)
        if tokens:
            token_clauses: list[str] = []
            for token in tokens:
                title_sql, title_params = _sql_text_contains("conversations.title", token, unicode_casefold=unicode_casefold)
                preview_sql, preview_params = _sql_text_contains(
                    "conversations.last_message_preview",
                    token,
                    unicode_casefold=unicode_casefold,
                )
                content_sql, content_params = _sql_text_contains("m.content", token, unicode_casefold=unicode_casefold)
                trans_sql, trans_params = _sql_completed_translation_contains(
                    "m.translation_json",
                    token,
                    unicode_casefold=unicode_casefold,
                )
                token_clauses.append(
                    f"({title_sql} OR {preview_sql} OR EXISTS ("
                    "SELECT 1 FROM messages AS m JOIN turns AS t ON t.id = m.turn_id "
                    "WHERE m.conversation_id = conversations.id "
                    "AND t.workspace_history_discarded_at IS NULL "
                    "AND m.role IN ('user', 'assistant') "
                    f"AND ({content_sql} OR {trans_sql})"
                    "))"
                )
                params.extend(title_params)
                params.extend(preview_params)
                params.extend(content_params)
                params.extend(trans_params)
            query_clause = "AND " + " AND ".join(token_clauses)
        fetch_limit = safe_limit * 3 if tokens else safe_limit
        params.append(fetch_limit)

        with closing(conn):
            if unicode_casefold:
                _register_search_functions(conn)
            with conn:
                rows = conn.execute(
                    f"""
                    SELECT *
                    FROM conversations
                    WHERE bot_id = ? AND user_id = ? AND agent_id = ? AND working_dir = ?
                    {archived_clause}
                    {provider_clause}
                    {query_clause}
                    ORDER BY pinned DESC, updated_at DESC, created_at DESC, id DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()
                if not tokens:
                    return self._add_last_cluster_settings(conn, [self._conversation_from_row(row) for row in rows])

                folded_tokens = [token.casefold() for token in tokens]
                matched: list[dict[str, Any]] = []
                for row in rows:
                    if self._conversation_matches_folded_tokens(conn, row, folded_tokens):
                        matched.append(self._conversation_from_row(row))
                        if len(matched) >= safe_limit:
                            break
                return self._add_last_cluster_settings(conn, matched)

    def _conversation_matches_folded_tokens(
        self,
        conn: sqlite3.Connection,
        conversation_row: sqlite3.Row,
        folded_tokens: list[str],
    ) -> bool:
        title_folded = str(conversation_row["title"] or "").casefold()
        remaining = {token for token in folded_tokens if token not in title_folded}
        if not remaining:
            return True
        msg_rows = conn.execute(
            """
            SELECT m.role, m.content, m.translation_json
            FROM messages AS m
            JOIN turns AS t ON t.id = m.turn_id
            WHERE m.conversation_id = ?
              AND t.workspace_history_discarded_at IS NULL
              AND m.role IN ('user', 'assistant')
            """,
            (str(conversation_row["id"]),),
        ).fetchall()
        for msg in msg_rows:
            cleaned = _clean_searchable_message_text(str(msg["role"] or ""), str(msg["content"] or "")).casefold()
            if cleaned:
                remaining.difference_update({token for token in list(remaining) if token in cleaned})
                if not remaining:
                    return True
            translated = _extract_completed_translation_text(msg["translation_json"]).casefold()
            if translated:
                remaining.difference_update({token for token in list(remaining) if token in translated})
                if not remaining:
                    return True
        return not remaining

    def search_conversations(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        query: str,
        agent_ids: list[str] | tuple[str, ...] | None = None,
        limit: int = 50,
        max_hits_per_conversation: int = 3,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        normalized_query, tokens = _normalize_search_query(query)
        if not tokens:
            return []
        if agent_ids is not None and len(agent_ids) == 0:
            return []

        conn = self._connect(create=False)
        if conn is None:
            return []

        safe_limit = max(1, min(int(limit), 100))
        safe_per_conv = max(1, min(int(max_hits_per_conversation), 10))
        unicode_casefold = _tokens_need_unicode_casefold(tokens)
        archived_clause = "" if include_archived else "AND c.archived_at IS NULL"
        base_params: list[Any] = [bot_id, user_id, working_dir]
        if agent_ids is not None:
            cleaned_agents = [str(item or "main").strip() or "main" for item in agent_ids]
            placeholders = ", ".join("?" for _ in cleaned_agents)
            agent_clause = f"AND c.agent_id IN ({placeholders})"
            base_params.extend(cleaned_agents)
        else:
            agent_clause = "AND (c.agent_id = 'main' OR c.agent_id GLOB '@ses_*')"

        msg_token_clauses: list[str] = []
        msg_token_params: list[Any] = []
        title_token_clauses: list[str] = []
        title_token_params: list[Any] = []
        for token in tokens:
            title_sql, title_p = _sql_text_contains("c.title", token, unicode_casefold=unicode_casefold)
            content_sql, content_p = _sql_text_contains("m.content", token, unicode_casefold=unicode_casefold)
            trans_sql, trans_p = _sql_completed_translation_contains(
                "m.translation_json",
                token,
                unicode_casefold=unicode_casefold,
            )
            msg_token_clauses.append(f"({title_sql} OR {content_sql} OR {trans_sql})")
            msg_token_params.extend(title_p)
            msg_token_params.extend(content_p)
            msg_token_params.extend(trans_p)
            title_token_clauses.append(title_sql)
            title_token_params.extend(title_p)

        msg_Candidate_limit = max(300, safe_limit * 12)
        with closing(conn):
            if unicode_casefold:
                _register_search_functions(conn)
            with conn:
                message_rows = conn.execute(
                    f"""
                    SELECT
                        m.id AS message_id,
                        m.turn_id AS turn_id,
                        m.conversation_id AS conversation_id,
                        m.role AS role,
                        m.content AS content,
                        m.translation_json AS translation_json,
                        m.created_at AS message_created_at,
                        t.seq AS turn_seq,
                        c.agent_id AS agent_id,
                        c.title AS conversation_title,
                        c.last_message_preview AS last_message_preview,
                        c.pinned AS pinned,
                        c.updated_at AS conversation_updated_at,
                        c.created_at AS conversation_created_at
                    FROM messages AS m
                    JOIN turns AS t ON t.id = m.turn_id
                    JOIN conversations AS c ON c.id = m.conversation_id
                    WHERE c.bot_id = ? AND c.user_id = ? AND c.working_dir = ?
                      AND COALESCE(c.cluster_parent_conversation_id, '') = ''
                      {archived_clause}
                      {agent_clause}
                      AND t.workspace_history_discarded_at IS NULL
                      AND m.role IN ('user', 'assistant')
                      AND {" AND ".join(msg_token_clauses)}
                    ORDER BY
                      c.pinned DESC,
                      c.updated_at DESC,
                      c.id DESC,
                      t.seq DESC,
                      CASE m.role WHEN 'assistant' THEN 0 ELSE 1 END ASC,
                      m.rowid DESC
                    LIMIT ?
                    """,
                    [*base_params, *msg_token_params, msg_Candidate_limit],
                ).fetchall()

                title_rows = conn.execute(
                    f"""
                    SELECT
                        c.id AS conversation_id,
                        c.agent_id AS agent_id,
                        c.title AS conversation_title,
                        c.last_message_preview AS last_message_preview,
                        c.pinned AS pinned,
                        c.updated_at AS conversation_updated_at,
                        c.created_at AS conversation_created_at
                    FROM conversations AS c
                    WHERE c.bot_id = ? AND c.user_id = ? AND c.working_dir = ?
                      AND COALESCE(c.cluster_parent_conversation_id, '') = ''
                      {archived_clause}
                      {agent_clause}
                      AND {" AND ".join(title_token_clauses)}
                    ORDER BY c.pinned DESC, c.updated_at DESC, c.created_at DESC, c.id DESC
                    LIMIT ?
                    """,
                    [*base_params, *title_token_params, safe_limit * 2],
                ).fetchall()

        folded_phrase = normalized_query.casefold()
        folded_tokens = [token.casefold() for token in tokens]
        conv_buckets: dict[str, dict[str, Any]] = {}

        for row in message_rows:
            conv_id = str(row["conversation_id"] or "")
            role = str(row["role"] or "")
            title_text = str(row["conversation_title"] or "").strip()
            title_folded = title_text.casefold()
            title_all = bool(title_folded) and all(tok in title_folded for tok in folded_tokens)

            cleaned_content = _clean_searchable_message_text(role, str(row["content"] or ""))
            content_folded = cleaned_content.casefold()
            translation_text = _extract_completed_translation_text(row["translation_json"])
            trans_folded = translation_text.casefold()

            content_all = bool(content_folded) and all(tok in content_folded for tok in folded_tokens)
            trans_all = bool(trans_folded) and all(tok in trans_folded for tok in folded_tokens)
            content_phrase = bool(content_folded) and folded_phrase in content_folded
            trans_phrase = bool(trans_folded) and folded_phrase in trans_folded

            combined_content = (
                not content_all
                and bool(title_folded and content_folded)
                and any(tok in content_folded for tok in folded_tokens)
                and all(tok in title_folded or tok in content_folded for tok in folded_tokens)
            )
            combined_trans = (
                not trans_all
                and bool(title_folded and trans_folded)
                and any(tok in trans_folded for tok in folded_tokens)
                and all(tok in title_folded or tok in trans_folded for tok in folded_tokens)
            )

            if content_phrase or (content_all and not trans_phrase):
                match_source = "content"
                matched_body = cleaned_content
                direct_match = True
                exact_phrase = content_phrase
            elif trans_phrase or trans_all:
                match_source = "translation"
                matched_body = translation_text
                direct_match = True
                exact_phrase = trans_phrase
            elif combined_content:
                match_source = "content"
                matched_body = cleaned_content
                direct_match = False
                exact_phrase = False
            elif combined_trans:
                match_source = "translation"
                matched_body = translation_text
                direct_match = False
                exact_phrase = False
            else:
                continue

            snippet = _build_match_snippet(matched_body, normalized_query, tokens)
            pinned = bool(int(row["pinned"] or 0))
            conv_updated_at = str(row["conversation_updated_at"] or row["conversation_created_at"] or "")
            bucket = conv_buckets.setdefault(
                conv_id,
                {
                    "conversation_id": conv_id,
                    "pinned": pinned,
                    "updated_at": conv_updated_at,
                    "has_exact_phrase": False,
                    "hits": [],
                },
            )
            if exact_phrase or (title_folded and folded_phrase in title_folded):
                bucket["has_exact_phrase"] = True
            bucket["hits"].append(
                {
                    "_rank": (
                        1 if exact_phrase else 0,
                        1 if direct_match else 0,
                        int(row["turn_seq"] or 0),
                        1 if role == "assistant" else 0,
                    ),
                    "agent_id": str(row["agent_id"] or "main"),
                    "conversation_id": conv_id,
                    "conversation_title": title_text,
                    "pinned": pinned,
                    "message_id": str(row["message_id"] or ""),
                    "turn_id": str(row["turn_id"] or ""),
                    "role": role,
                    "match_source": match_source,
                    "title_matched": title_all,
                    "snippet": snippet,
                    "created_at": str(row["message_created_at"] or conv_updated_at),
                    "updated_at": conv_updated_at,
                }
            )

        for row in title_rows:
            conv_id = str(row["conversation_id"] or "")
            if conv_id in conv_buckets:
                continue
            title_text = str(row["conversation_title"] or "").strip()
            preview_text = str(row["last_message_preview"] or "").strip()
            pinned = bool(int(row["pinned"] or 0))
            conv_updated_at = str(row["conversation_updated_at"] or row["conversation_created_at"] or "")
            exact_title_phrase = bool(title_text) and folded_phrase in title_text.casefold()
            conv_buckets[conv_id] = {
                "conversation_id": conv_id,
                "pinned": pinned,
                "updated_at": conv_updated_at,
                "has_exact_phrase": exact_title_phrase,
                "hits": [
                    {
                        "_rank": (1 if exact_title_phrase else 0, 1, 0, 0),
                        "agent_id": str(row["agent_id"] or "main"),
                        "conversation_id": conv_id,
                        "conversation_title": title_text,
                        "pinned": pinned,
                        "message_id": "",
                        "turn_id": "",
                        "role": "",
                        "match_source": "title",
                        "title_matched": True,
                        "snippet": _build_match_snippet(preview_text or title_text, normalized_query, tokens),
                        "created_at": conv_updated_at,
                        "updated_at": conv_updated_at,
                    }
                ],
            }

        ordered_buckets = sorted(
            conv_buckets.values(),
            key=lambda item: (
                1 if item["pinned"] else 0,
                1 if item["has_exact_phrase"] else 0,
                item["updated_at"],
                item["conversation_id"],
            ),
            reverse=True,
        )

        results: list[dict[str, Any]] = []
        for bucket in ordered_buckets:
            hits = sorted(bucket["hits"], key=lambda hit: hit["_rank"], reverse=True)
            total_in_conv = len(hits)
            for hit in hits[:safe_per_conv]:
                entry = {key: value for key, value in hit.items() if key != "_rank"}
                entry["conversation_match_count"] = total_in_conv
                results.append(entry)
                if len(results) >= safe_limit:
                    return results
        return results

    def list_conversation_records(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str | None = None,
        agent_id: str | None = "main",
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        conn = self._connect(create=False)
        if conn is None:
            return []

        archived_clause = "" if include_archived else "AND archived_at IS NULL"
        working_dir_clause = ""
        agent_clause = ""
        params: list[Any] = [bot_id, user_id]
        normalized_working_dir = str(working_dir or "").strip()
        if normalized_working_dir:
            working_dir_clause = "AND working_dir = ?"
            params.append(normalized_working_dir)
        normalized_agent_id = str(agent_id or "").strip()
        if normalized_agent_id:
            agent_clause = "AND agent_id = ?"
            params.append(normalized_agent_id)

        with closing(conn):
            with conn:
                rows = conn.execute(
                    f"""
                    SELECT id, agent_id, native_provider, working_dir
                    FROM conversations
                    WHERE bot_id = ? AND user_id = ?
                    {working_dir_clause}
                    {agent_clause}
                    {archived_clause}
                    ORDER BY updated_at DESC, created_at DESC, id DESC
                    """,
                    params,
                ).fetchall()
        return [
            {
                "id": str(row["id"] or ""),
                "agent_id": str(row["agent_id"] or "main"),
                "native_provider": str(row["native_provider"] or ""),
                "working_dir": str(row["working_dir"] or ""),
            }
            for row in rows
            if str(row["id"] or "").strip()
        ]

    def get_latest_answer_times(
        self, *, bot_id: int, user_id: int | None = None, exclude_endless_group_ids: Iterable[str] = (),
    ) -> tuple[str, str]:
        """Return the latest successful and non-cancelled terminal answer times of the
        Bot's user-facing chats: the default chat and every named chat (`@<session_id>`),
        never cluster child agents."""
        conn = self._connect(create=False)
        if conn is None:
            return "", ""

        clauses = [
            "conversations.bot_id = ?",
            "(conversations.agent_id = 'main' OR conversations.agent_id LIKE '@%')",
            "turns.completed_at IS NOT NULL",
            "turns.workspace_history_discarded_at IS NULL",
        ]
        params: list[Any] = [bot_id]
        if user_id is not None:
            clauses.append("conversations.user_id = ?")
            params.append(user_id)

        endless_group_ids = sorted({str(value).strip() for value in exclude_endless_group_ids if str(value).strip()})
        if endless_group_ids:
            clauses.append(
                f"COALESCE(turns.endless_group_id, '') NOT IN ({','.join('?' for _ in endless_group_ids)})"
            )
            params.extend(endless_group_ids)

        with closing(conn):
            row = conn.execute(
                f"""
                SELECT
                    MAX(CASE WHEN turns.completion_state = 'completed' THEN turns.completed_at END) AS completed_at,
                    MAX(
                        CASE
                            WHEN turns.completion_state NOT IN ('streaming', 'cancelled') THEN turns.completed_at
                        END
                    ) AS terminal_at
                FROM turns
                JOIN conversations ON conversations.id = turns.conversation_id
                WHERE {' AND '.join(clauses)}
                """,
                params,
            ).fetchone()
        if row is None:
            return "", ""
        return str(row["completed_at"] or ""), str(row["terminal_at"] or "")

    def get_latest_answer_summary(
        self, *, bot_id: int, user_id: int | None = None, exclude_endless_group_ids: Iterable[str] = (),
    ) -> tuple[str, str, str]:
        """Return user-facing answer times and one short preview in a single read."""
        conn = self._connect(create=False)
        if conn is None:
            return "", "", ""

        clauses = [
            "conversations.bot_id = ?",
            "(conversations.agent_id = 'main' OR conversations.agent_id LIKE '@%')",
            "turns.completed_at IS NOT NULL",
            "turns.workspace_history_discarded_at IS NULL",
        ]
        params: list[Any] = [bot_id]
        if user_id is not None:
            clauses.append("conversations.user_id = ?")
            params.append(user_id)

        # A running endless run is not an answer yet, in whichever chat it runs.
        endless_group_ids = sorted({str(value).strip() for value in exclude_endless_group_ids if str(value).strip()})
        if endless_group_ids:
            clauses.append(
                f"COALESCE(turns.endless_group_id, '') NOT IN ({','.join('?' for _ in endless_group_ids)})"
            )
            params.extend(endless_group_ids)

        with closing(conn):
            row = conn.execute(
                f"""
                WITH scoped AS (
                    SELECT
                        turns.completed_at,
                        turns.completion_state,
                        turns.seq,
                        turns.workspace_history_discarded_at,
                        messages.content AS preview
                    FROM turns
                    JOIN conversations ON conversations.id = turns.conversation_id
                    LEFT JOIN messages
                        ON messages.id = turns.assistant_message_id
                       AND messages.role = 'assistant'
                    WHERE {' AND '.join(clauses)}
                )
                SELECT
                    MAX(CASE WHEN completion_state = 'completed' THEN completed_at END) AS completed_at,
                    MAX(
                        CASE
                            WHEN completion_state NOT IN ('streaming', 'cancelled') THEN completed_at
                        END
                    ) AS terminal_at,
                    (
                        SELECT preview
                        FROM scoped
                        WHERE completion_state = 'completed'
                          AND preview IS NOT NULL
                        ORDER BY completed_at DESC, seq DESC
                        LIMIT 1
                    ) AS preview
                FROM scoped
                """,
                params,
            ).fetchone()
        if row is None:
            return "", "", ""
        return (
            str(row["completed_at"] or ""),
            str(row["terminal_at"] or ""),
            self._summarize_preview(_clean_searchable_message_text("assistant", str(row["preview"] or "")))
            if row["preview"] is not None else "",
        )

    def get_latest_answer_preview(
        self, *, bot_id: int, user_id: int | None = None, exclude_endless_group_ids: Iterable[str] = (),
    ) -> str:
        """Return a short preview of the latest completed user-facing answer."""
        return self.get_latest_answer_summary(
            bot_id=bot_id,
            user_id=user_id,
            exclude_endless_group_ids=exclude_endless_group_ids,
        )[2]

    def get_latest_completed_turn_at(self, *, bot_id: int, user_id: int | None = None) -> str:
        """Return the latest completed answer time for a bot in this workspace."""
        return self.get_latest_answer_times(bot_id=bot_id, user_id=user_id)[0]

    def get_latest_notifiable_turn_at(self, *, bot_id: int, user_id: int | None = None) -> str:
        """Return the latest non-cancelled terminal answer time for unread recovery."""
        return self.get_latest_answer_times(bot_id=bot_id, user_id=user_id)[1]

    def delete_conversations_by_ids(self, conversation_ids: list[str] | set[str] | tuple[str, ...]) -> int:
        normalized_ids = [str(conversation_id or "").strip() for conversation_id in conversation_ids]
        normalized_ids = [conversation_id for conversation_id in normalized_ids if conversation_id]
        if not normalized_ids:
            return 0
        conn = self._connect(create=False)
        if conn is None:
            return 0
        placeholders = ",".join("?" for _ in normalized_ids)
        with closing(conn):
            with conn:
                result = conn.execute(
                    f"DELETE FROM conversations WHERE id IN ({placeholders})",
                    normalized_ids,
                )
                return int(result.rowcount or 0)

    def delete_conversations_for_workspace(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        agent_id: str | None = "main",
        include_archived: bool = True,
    ) -> int:
        conn = self._connect(create=False)
        if conn is None:
            return 0
        archived_clause = "" if include_archived else "AND archived_at IS NULL"
        agent_clause = ""
        params: list[Any] = [bot_id, user_id, working_dir]
        normalized_agent_id = str(agent_id or "").strip()
        if normalized_agent_id:
            agent_clause = "AND agent_id = ?"
            params.append(normalized_agent_id)
        with closing(conn):
            with conn:
                result = conn.execute(
                    f"""
                    DELETE FROM conversations
                    WHERE bot_id = ? AND user_id = ? AND working_dir = ?
                    {agent_clause}
                    {archived_clause}
                    """,
                    params,
                )
                return int(result.rowcount or 0)

    def migrate_conversations_to_shared(self, bot_id: int, shared_user_id: int) -> int:
        marker_key = self._shared_user_migration_marker_key(bot_id, shared_user_id)
        with _MIGRATION_MARKER_LOCK:
            if marker_key in _MIGRATION_MARKERS:
                return 0
            payload = self._read_workspace_metadata()
            marker_map = payload.get("shared_user_migration_completed")
            if isinstance(marker_map, dict) and marker_key in marker_map:
                _MIGRATION_MARKERS.add(marker_key)
                return 0

            conn = self._connect(create=False)
            if conn is None:
                return 0

            moved = 0
            with closing(conn):
                with conn:
                    rows = conn.execute(
                        """
                        SELECT *
                        FROM conversations
                        WHERE bot_id = ? AND user_id != ?
                        ORDER BY created_at ASC, id ASC
                        """,
                        (bot_id, shared_user_id),
                    ).fetchall()
                    for source in rows:
                        target = conn.execute(
                            """
                            SELECT *
                            FROM conversations
                            WHERE bot_id = ? AND user_id = ? AND agent_id = ? AND working_dir = ? AND session_epoch = ?
                            ORDER BY updated_at DESC, created_at DESC, id DESC
                            LIMIT 1
                            """,
                            (
                                bot_id,
                                shared_user_id,
                                source["agent_id"],
                                source["working_dir"],
                                source["session_epoch"],
                            ),
                        ).fetchone()
                        if target is None:
                            conn.execute(
                                "UPDATE conversations SET user_id = ?, updated_at = ? WHERE id = ?",
                                (shared_user_id, _utc_now(), str(source["id"])),
                            )
                        else:
                            self._merge_conversation_into_target(
                                conn,
                                source=source,
                                target=target,
                                new_alias=_row_text(target, "bot_alias") or _row_text(source, "bot_alias"),
                            )
                        moved += 1
            if moved > 0:
                verify_conn = self._connect(create=False)
                if verify_conn is not None:
                    with closing(verify_conn):
                        with verify_conn:
                            remaining = verify_conn.execute(
                                "SELECT COUNT(*) AS count FROM conversations WHERE bot_id = ? AND user_id != ?",
                                (bot_id, shared_user_id),
                            ).fetchone()
                            if int((remaining["count"] if remaining is not None else 0) or 0) <= 0:
                                self._write_migration_marker(bot_id, shared_user_id, completed=True)
            return moved

    def ensure_voice_turn(
        self,
        *,
        bot_id: int,
        bot_alias: str,
        user_id: int,
        agent_id: str = "main",
        working_dir: str,
        session_epoch: int,
        task_submission_key: str,
        codex_turn_id: str,
        realtime_session_id: str = "",
        actor: dict[str, Any] | None = None,
        conversation_id: str | None = None,
    ) -> ChatTurnHandle:
        normalized_key = str(task_submission_key or "").strip()
        if not normalized_key:
            raise ValueError("task_submission_key is required")
        normalized_agent_id = str(agent_id or "main").strip() or "main"
        normalized_conversation_id = str(conversation_id or "").strip()
        normalized_codex_turn_id = str(codex_turn_id or "").strip()
        normalized_realtime_session_id = str(realtime_session_id or "").strip()
        now = _utc_now()
        actor_data = dict(actor or {})
        try:
            normalized_author_user_id = int(actor_data["user_id"]) if actor_data.get("user_id") is not None else None
        except (TypeError, ValueError):
            normalized_author_user_id = None
        author_account_id = str(actor_data.get("account_id") or "").strip() or None
        author_username = str(actor_data.get("username") or "").strip() or None
        with self._connect_for_write() as conn:
            existing = conn.execute(
                """
                SELECT
                    vt.turn_id, vt.conversation_id, t.user_message_id, t.assistant_message_id
                FROM voice_turns AS vt
                JOIN turns AS t ON t.id = vt.turn_id
                JOIN conversations AS c ON c.id = vt.conversation_id
                WHERE vt.task_submission_key = ?
                  AND c.bot_id = ? AND c.user_id = ? AND c.agent_id = ?
                  AND c.working_dir = ? AND c.session_epoch = ?
                  AND c.native_provider = 'codex'
                  AND c.archived_at IS NULL
                  AND (? = '' OR vt.conversation_id = ?)
                ORDER BY vt.created_at ASC, vt.turn_id ASC
                LIMIT 1
                """,
                (
                    normalized_key,
                    bot_id,
                    user_id,
                    normalized_agent_id,
                    working_dir,
                    session_epoch,
                    normalized_conversation_id,
                    normalized_conversation_id,
                ),
            ).fetchone()
            if existing is not None:
                conn.execute(
                    """
                    UPDATE voice_turns
                    SET codex_turn_id = CASE WHEN ? <> '' THEN ? ELSE codex_turn_id END,
                        realtime_session_id = CASE WHEN ? <> '' THEN ? ELSE realtime_session_id END,
                        updated_at = ?
                    WHERE turn_id = ?
                    """,
                    (
                        normalized_codex_turn_id,
                        normalized_codex_turn_id,
                        normalized_realtime_session_id,
                        normalized_realtime_session_id,
                        now,
                        str(existing["turn_id"]),
                    ),
                )
                return ChatTurnHandle(
                    conversation_id=str(existing["conversation_id"]),
                    turn_id=str(existing["turn_id"]),
                    user_message_id=str(existing["user_message_id"]),
                    assistant_message_id=str(existing["assistant_message_id"]),
                )

            if normalized_conversation_id:
                row = conn.execute(
                    """
                    SELECT id
                    FROM conversations
                    WHERE id = ? AND bot_id = ? AND user_id = ? AND agent_id = ?
                      AND working_dir = ? AND session_epoch = ? AND native_provider = 'codex'
                      AND archived_at IS NULL
                    """,
                    (
                        normalized_conversation_id,
                        bot_id,
                        user_id,
                        normalized_agent_id,
                        working_dir,
                        session_epoch,
                    ),
                ).fetchone()
                if row is None:
                    raise KeyError(normalized_conversation_id)
                resolved_conversation_id = str(row["id"])
                next_seq = self._next_turn_seq(conn, resolved_conversation_id)
            else:
                resolved_conversation_id, next_seq = self._get_or_create_conversation(
                    conn,
                    bot_id=bot_id,
                    bot_alias=bot_alias,
                    user_id=user_id,
                    agent_id=normalized_agent_id,
                    cli_type="codex",
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider="codex",
                )

            turn_id = f"turn_{uuid.uuid4().hex}"
            user_message_id = f"msg_{uuid.uuid4().hex}"
            assistant_message_id = f"msg_{uuid.uuid4().hex}"
            revision = self._next_conversation_revision(conn, resolved_conversation_id)
            conn.execute(
                """
                INSERT INTO turns (
                    id, conversation_id, seq, user_message_id, assistant_message_id,
                    assistant_state, completion_state, native_provider, native_session_id,
                    started_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'streaming', 'streaming', 'codex', NULL, ?, ?)
                """,
                (
                    turn_id,
                    resolved_conversation_id,
                    next_seq,
                    user_message_id,
                    assistant_message_id,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, turn_id, role, content, content_format, state,
                    updated_revision, author_user_id, author_account_id, author_username,
                    created_at, updated_at
                ) VALUES (?, ?, ?, 'user', '', 'markdown', 'done', ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_message_id,
                    resolved_conversation_id,
                    turn_id,
                    revision,
                    normalized_author_user_id,
                    author_account_id,
                    author_username,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, turn_id, role, content, content_format, state,
                    updated_revision, created_at, updated_at
                ) VALUES (?, ?, ?, 'assistant', '', 'markdown', 'streaming', ?, ?, ?)
                """,
                (assistant_message_id, resolved_conversation_id, turn_id, revision, now, now),
            )
            conn.execute(
                """
                INSERT INTO voice_turns (
                    turn_id, conversation_id, task_submission_key, codex_turn_id,
                    realtime_session_id, state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    turn_id,
                    resolved_conversation_id,
                    normalized_key,
                    normalized_codex_turn_id,
                    normalized_realtime_session_id,
                    now,
                    now,
                ),
            )
            self._record_message_changes(
                conn,
                resolved_conversation_id,
                [user_message_id, assistant_message_id],
                operation="upsert",
                revision=revision,
                now=now,
            )
        return ChatTurnHandle(
            conversation_id=resolved_conversation_id,
            turn_id=turn_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
        )

    def begin_turn(
        self,
        *,
        bot_id: int,
        bot_alias: str,
        user_id: int,
        agent_id: str = "main",
        cli_type: str,
        working_dir: str,
        session_epoch: int,
        user_text: str,
        native_provider: str,
        conversation_id: str | None = None,
        agent_prompt_hash: str | None = None,
        endless_group_id: str | None = None,
        actor: dict[str, Any] | None = None,
    ) -> ChatTurnHandle:
        started_at = time.perf_counter()
        now = _utc_now()
        turn_id = f"turn_{uuid.uuid4().hex}"
        user_message_id = f"msg_{uuid.uuid4().hex}"
        assistant_message_id = f"msg_{uuid.uuid4().hex}"
        actor_data = dict(actor or {})
        author_user_id = actor_data.get("user_id")
        try:
            normalized_author_user_id = int(author_user_id) if author_user_id is not None else None
        except (TypeError, ValueError):
            normalized_author_user_id = None
        author_account_id = str(actor_data.get("account_id") or "").strip() or None
        author_username = str(actor_data.get("username") or "").strip() or None
        normalized_endless_group_id = str(endless_group_id or "").strip() or None
        with self._connect_for_write() as conn:
            normalized_conversation_id = str(conversation_id or "").strip()
            if normalized_conversation_id:
                row = conn.execute(
                    """
                    SELECT id
                    FROM conversations
                    WHERE id = ? AND bot_id = ? AND user_id = ? AND agent_id = ? AND cli_type = ? AND working_dir = ? AND archived_at IS NULL
                    """,
                    (normalized_conversation_id, bot_id, user_id, str(agent_id or "main"), cli_type, working_dir),
                ).fetchone()
                if row is None:
                    raise KeyError(normalized_conversation_id)
                resolved_conversation_id = str(row["id"])
                next_seq = self._next_turn_seq(conn, resolved_conversation_id)
            else:
                resolved_conversation_id, next_seq = self._get_or_create_conversation(
                    conn,
                    bot_id=bot_id,
                    bot_alias=bot_alias,
                    user_id=user_id,
                    agent_id=agent_id,
                    cli_type=cli_type,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    agent_prompt_hash=agent_prompt_hash,
                )

            if normalized_endless_group_id:
                self._consolidate_endless_group_conn(
                    conn,
                    resolved_conversation_id,
                    normalized_endless_group_id,
                )
                existing_endless_turn = conn.execute(
                    """
                    SELECT id, user_message_id, assistant_message_id
                    FROM turns
                    WHERE conversation_id = ?
                      AND endless_group_id = ?
                      AND workspace_history_discarded_at IS NULL
                    ORDER BY seq ASC, id ASC
                    LIMIT 1
                    """,
                    (resolved_conversation_id, normalized_endless_group_id),
                ).fetchone()
                if existing_endless_turn is not None:
                    reused_turn_id = str(existing_endless_turn["id"])
                    reused_assistant_message_id = str(existing_endless_turn["assistant_message_id"])
                    revision = self._next_conversation_revision(conn, resolved_conversation_id)
                    conn.execute(
                        """
                        UPDATE turns
                        SET assistant_state = 'streaming',
                            completion_state = 'streaming',
                            native_session_id = NULL,
                            updated_at = ?,
                            completed_at = NULL,
                            error_code = NULL,
                            error_message = NULL,
                            context_usage_json = NULL
                        WHERE id = ?
                        """,
                        (now, reused_turn_id),
                    )
                    conn.execute(
                        """
                        UPDATE messages
                        SET translation_json = NULL,
                            agent_input_text = NULL,
                            content = '',
                            state = 'streaming',
                            updated_revision = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (revision, now, reused_assistant_message_id),
                    )
                    self._record_message_changes(
                        conn,
                        resolved_conversation_id,
                        [reused_assistant_message_id],
                        operation="upsert",
                        revision=revision,
                        now=now,
                    )
                    conn.execute(
                        "UPDATE conversations SET updated_at = ? WHERE id = ?",
                        (now, resolved_conversation_id),
                    )
                    handle = ChatTurnHandle(
                        conversation_id=resolved_conversation_id,
                        turn_id=reused_turn_id,
                        user_message_id=str(existing_endless_turn["user_message_id"]),
                        assistant_message_id=reused_assistant_message_id,
                        reused=True,
                    )
                    elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
                    diag_log_slow(
                        logger,
                        "chat_store",
                        elapsed_ms,
                        op="begin_endless_turn",
                        bot_id=bot_id,
                        alias=bot_alias,
                        agent=agent_id,
                        turn_id=reused_turn_id,
                        conversation_id=resolved_conversation_id,
                    )
                    return handle

            revision = self._next_conversation_revision(conn, resolved_conversation_id)
            conn.execute(
                """
                INSERT INTO turns (
                    id,
                    conversation_id,
                    seq,
                    user_message_id,
                    assistant_message_id,
                    assistant_state,
                    completion_state,
                    native_provider,
                    native_session_id,
                    endless_group_id,
                    started_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn_id,
                    resolved_conversation_id,
                    next_seq,
                    user_message_id,
                    assistant_message_id,
                    "streaming",
                    "streaming",
                    native_provider,
                    None,
                    normalized_endless_group_id,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id,
                    conversation_id,
                    turn_id,
                    role,
                    content,
                    content_format,
                    state,
                    updated_revision,
                    author_user_id,
                    author_account_id,
                    author_username,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_message_id,
                    resolved_conversation_id,
                    turn_id,
                    "user",
                    user_text,
                    "markdown",
                    "done",
                    revision,
                    normalized_author_user_id,
                    author_account_id,
                    author_username,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id,
                    conversation_id,
                    turn_id,
                    role,
                    content,
                    content_format,
                    state,
                    updated_revision,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assistant_message_id,
                    resolved_conversation_id,
                    turn_id,
                    "assistant",
                    "",
                    "markdown",
                    "streaming",
                    revision,
                    now,
                    now,
                ),
            )
            self._record_message_changes(
                conn,
                resolved_conversation_id,
                [user_message_id, assistant_message_id],
                operation="upsert",
                revision=revision,
                now=now,
            )
        handle = ChatTurnHandle(
            conversation_id=resolved_conversation_id,
            turn_id=turn_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
        )
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="begin_turn",
            bot_id=bot_id,
            alias=bot_alias,
            agent=agent_id,
            turn_id=turn_id,
            conversation_id=resolved_conversation_id,
        )
        return handle

    def replace_assistant_content(self, handle: ChatTurnHandle, content: str, *, state: str = "streaming") -> None:
        started_at = time.perf_counter()
        now = _utc_now()
        try:
            with self._connect_for_write() as conn:
                conn.execute(
                    """
                    UPDATE messages
                    SET translation_json = CASE WHEN content = ? THEN translation_json END,
                        agent_input_text = CASE WHEN content = ? THEN agent_input_text END,
                        content = ?, state = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (content, content, content, state, now, handle.assistant_message_id),
                )
                conn.execute(
                    "UPDATE turns SET assistant_state = ?, updated_at = ? WHERE id = ?",
                    (state, now, handle.turn_id),
                )
                self._record_message_changes(
                    conn,
                    handle.conversation_id,
                    [handle.assistant_message_id],
                    operation="upsert",
                    now=now,
                )
        finally:
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
            diag_log_slow(
                logger,
                "chat_store",
                elapsed_ms,
                op="replace_assistant_content",
                turn_id=handle.turn_id,
                state=state,
                content_chars=len(str(content or "")),
            )

    def replace_message_content(self, message_id: str, content: str, *, state: str = "done") -> dict[str, Any]:
        started_at = time.perf_counter()
        now = _utc_now()
        try:
            with self._connect_for_write() as conn:
                row = conn.execute(
                    """
                    SELECT id, turn_id, conversation_id, role
                    FROM messages
                    WHERE id = ?
                    """,
                    (message_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(message_id)

                conn.execute(
                    """
                    UPDATE messages
                    SET translation_json = CASE WHEN content = ? THEN translation_json END,
                        agent_input_text = CASE WHEN content = ? THEN agent_input_text END,
                        content = ?, state = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (content, content, content, state, now, message_id),
                )
                if str(row["role"] or "") == "assistant":
                    conn.execute(
                        "UPDATE turns SET assistant_state = ?, updated_at = ? WHERE id = ?",
                        (state, now, str(row["turn_id"])),
                    )

                latest_row = conn.execute(
                    """
                    SELECT m.content
                    FROM messages AS m
                    JOIN turns AS t ON t.id = m.turn_id
                    WHERE m.conversation_id = ?
                    ORDER BY
                        t.seq DESC,
                        CASE m.role WHEN 'user' THEN 0 ELSE 1 END DESC,
                        m.created_at DESC,
                        m.id DESC
                    LIMIT 1
                    """,
                    (str(row["conversation_id"]),),
                ).fetchone()
                conn.execute(
                    """
                    UPDATE conversations
                    SET last_message_preview = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        self._summarize_preview(str(latest_row["content"] or "")) if latest_row is not None else "",
                        now,
                        str(row["conversation_id"]),
                    ),
                )
                self._record_message_changes(
                    conn,
                    str(row["conversation_id"]),
                    [message_id],
                    operation="upsert",
                    now=now,
                )
            return self.get_message(message_id)
        finally:
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
            diag_log_slow(
                logger,
                "chat_store",
                elapsed_ms,
                op="replace_message_content",
                message_id=message_id,
                state=state,
                content_chars=len(str(content or "")),
            )

    def update_message_translation(
        self,
        message_id: str,
        *,
        source_digest: str,
        translation: dict[str, Any] | None,
        agent_input_text: str | None = None,
        retry_failed_answer: bool = False,
    ) -> bool:
        if translation is not None:
            if (
                translation.get("status") not in {"pending", "completed", "failed"}
                or translation.get("source_digest") != source_digest
                or not str(translation.get("target_language") or "").strip()
            ):
                return False
            if translation["status"] == "completed" and not str(translation.get("text") or "").strip():
                return False
            translation = {
                key: translation[key]
                for key in (
                    "status", "text", "target_language", "source_digest", "completed_at", "error", "awaiting_decision",
                )
                if key in translation
            }
        conn = self._connect(create=False)
        if conn is None:
            return False
        with closing(conn), conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT m.conversation_id, m.role, m.content, m.translation_json, m.agent_input_text
                FROM messages AS m
                JOIN turns AS t ON t.id = m.turn_id
                WHERE m.id = ? AND t.workspace_history_discarded_at IS NULL
                """,
                (message_id,),
            ).fetchone()
            if row is None or hashlib.sha256(row["content"].encode("utf-8")).hexdigest() != source_digest:
                return False
            previous = _parse_json_dict(row["translation_json"])
            if translation is None:
                translation = previous or None
            if previous.get("status") == "completed" and (translation or {}).get("status") != "completed":
                return False
            if previous.get("status") == "failed" and (translation or {}).get("status") == "pending" and not (
                (retry_failed_answer and row["role"] == "assistant")
                # A question whose turn waits after a failed translation may be translated again.
                or (previous.get("awaiting_decision") and row["role"] == "user")
            ):
                return False
            input_text = row["agent_input_text"] if agent_input_text is None else agent_input_text
            if (previous or None) == translation and input_text == row["agent_input_text"]:
                return False
            conn.execute(
                "UPDATE messages SET translation_json = ?, agent_input_text = ? WHERE id = ?",
                (
                    json.dumps(translation, ensure_ascii=False) if translation is not None else None,
                    input_text,
                    message_id,
                ),
            )
            self._record_message_changes(conn, row["conversation_id"], [message_id], operation="upsert")
            return True

    def update_context_usage(self, turn_id: str, context_usage: dict[str, Any] | None) -> bool:
        if not isinstance(context_usage, dict) or not context_usage:
            return False

        started_at = time.perf_counter()
        now = _utc_now()
        context_usage_json = json.dumps(context_usage, ensure_ascii=False)
        try:
            with self._connect_for_write() as conn:
                turn = conn.execute(
                    "SELECT conversation_id, assistant_message_id FROM turns WHERE id = ?",
                    (turn_id,),
                ).fetchone()
                if turn is None:
                    raise KeyError(turn_id)
                result = conn.execute(
                    """
                    UPDATE turns
                    SET context_usage_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (context_usage_json, now, turn_id),
                )
                if result.rowcount == 0:
                    raise KeyError(turn_id)
                self._record_message_changes(
                    conn,
                    str(turn["conversation_id"]),
                    [str(turn["assistant_message_id"])],
                    operation="upsert",
                    now=now,
                )
            return True
        finally:
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
            diag_log_slow(
                logger,
                "chat_store",
                elapsed_ms,
                op="update_context_usage",
                turn_id=turn_id,
            )

    def ensure_endless_group(self, message_id: str, group_id: str) -> str:
        normalized_group_id = str(group_id or "").strip()
        if not normalized_group_id:
            raise ValueError("无尽模式缺少 group_id")
        now = _utc_now()
        with self._connect_for_write() as conn:
            row = conn.execute(
                """
                SELECT
                    m.id,
                    m.turn_id,
                    m.role,
                    m.content,
                    m.state,
                    t.conversation_id,
                    t.endless_group_id,
                    t.endless_events_json,
                    t.assistant_message_id
                FROM messages AS m
                JOIN turns AS t ON t.id = m.turn_id
                WHERE m.id = ? AND t.workspace_history_discarded_at IS NULL
                """,
                (str(message_id or "").strip(),),
            ).fetchone()
            if row is None or str(row["role"] or "") != "assistant":
                raise KeyError(message_id)
            existing_group_id = str(row["endless_group_id"] or "").strip()
            effective_group_id = existing_group_id or normalized_group_id
            try:
                parsed_events = _parse_json(row["endless_events_json"])
            except (TypeError, json.JSONDecodeError):
                parsed_events = None
            events = [dict(event) for event in (parsed_events if isinstance(parsed_events, list) else []) if isinstance(event, dict)]
            if not events and str(row["state"] or "") == "error" and str(row["content"] or "").strip():
                events.append({
                    "kind": "error",
                    "sequence": 1,
                    "attempt": 0,
                    "text": str(row["content"] or "").strip(),
                })
            if effective_group_id != existing_group_id or events != (parsed_events if isinstance(parsed_events, list) else []):
                conn.execute(
                    """
                    UPDATE turns
                    SET endless_group_id = ?, endless_events_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        effective_group_id,
                        json.dumps(events, ensure_ascii=False) if events else None,
                        now,
                        str(row["turn_id"]),
                    ),
                )
                self._record_message_changes(
                    conn,
                    str(row["conversation_id"]),
                    [str(row["assistant_message_id"])],
                    operation="upsert",
                    now=now,
                )
            self._consolidate_endless_group_conn(
                conn,
                str(row["conversation_id"]),
                effective_group_id,
            )
            return effective_group_id

    def append_endless_event(
        self,
        *,
        event: dict[str, Any],
        turn_id: str = "",
        assistant_message_id: str = "",
    ) -> bool:
        kind = str(event.get("kind") or "").strip().lower()
        text = str(event.get("text") or "").strip()
        if kind not in {"error", "continue"} or not text:
            return False
        now = _utc_now()
        normalized_turn_id = str(turn_id or "").strip()
        normalized_message_id = str(assistant_message_id or "").strip()
        with self._connect_for_write() as conn:
            if normalized_turn_id:
                row = conn.execute(
                    """
                    SELECT id, conversation_id, assistant_message_id, endless_events_json
                    FROM turns
                    WHERE id = ?
                    """,
                    (normalized_turn_id,),
                ).fetchone()
            elif normalized_message_id:
                row = conn.execute(
                    """
                    SELECT t.id, t.conversation_id, t.assistant_message_id, t.endless_events_json
                    FROM turns AS t
                    JOIN messages AS m ON m.turn_id = t.id
                    WHERE m.id = ?
                    """,
                    (normalized_message_id,),
                ).fetchone()
            else:
                return False
            if row is None:
                return False
            try:
                parsed_events = _parse_json(row["endless_events_json"])
            except (TypeError, json.JSONDecodeError):
                parsed_events = None
            events = [dict(item) for item in (parsed_events if isinstance(parsed_events, list) else []) if isinstance(item, dict)]
            duplicate = any(
                str(item.get("kind") or "").strip().lower() == kind
                and int(item.get("attempt") or 0) == max(0, int(event.get("attempt") or 0))
                and str(item.get("text") or "").strip() == text
                and str(item.get("code") or "") == str(event.get("code") or "")
                for item in events
            )
            if duplicate:
                created_at = str(event.get("created_at") or event.get("createdAt") or "").strip()
                if created_at:
                    changed = False
                    for item in events:
                        if (
                            str(item.get("kind") or "").strip().lower() == kind
                            and int(item.get("attempt") or 0) == max(0, int(event.get("attempt") or 0))
                            and str(item.get("text") or "").strip() == text
                            and str(item.get("code") or "") == str(event.get("code") or "")
                            and not str(item.get("created_at") or item.get("createdAt") or "").strip()
                        ):
                            item["created_at"] = created_at
                            changed = True
                            break
                    if changed:
                        conn.execute(
                            "UPDATE turns SET endless_events_json = ?, updated_at = ? WHERE id = ?",
                            (json.dumps(events, ensure_ascii=False), now, str(row["id"])),
                        )
                        self._record_message_changes(
                            conn,
                            str(row["conversation_id"]),
                            [str(row["assistant_message_id"])],
                            operation="upsert",
                            now=now,
                        )
                return False
            next_event = {
                "kind": kind,
                "sequence": max((int(item.get("sequence") or 0) for item in events), default=0) + 1,
                "attempt": max(0, int(event.get("attempt") or 0)),
                "text": text,
            }
            if event.get("code"):
                next_event["code"] = str(event["code"])
            created_at = str(event.get("created_at") or event.get("createdAt") or "").strip()
            if created_at:
                next_event["created_at"] = created_at
            events.append(next_event)
            conn.execute(
                "UPDATE turns SET endless_events_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(events, ensure_ascii=False), now, str(row["id"])),
            )
            self._record_message_changes(
                conn,
                str(row["conversation_id"]),
                [str(row["assistant_message_id"])],
                operation="upsert",
                now=now,
            )
            return True

    def get_latest_native_session_context_usage(
        self,
        *,
        native_provider: str,
        native_session_id: str,
    ) -> dict[str, Any] | None:
        normalized_provider = str(native_provider or "").strip().lower()
        normalized_session_id = str(native_session_id or "").strip()
        if not normalized_provider or not normalized_session_id:
            return None

        conn = self._connect(create=False)
        if conn is None:
            return None
        with closing(conn):
            row = conn.execute(
                """
                SELECT context_usage_json
                FROM turns
                WHERE native_provider = ?
                  AND native_session_id = ?
                  AND context_usage_json IS NOT NULL
                  AND context_usage_json <> ''
                ORDER BY completed_at DESC, started_at DESC, rowid DESC
                LIMIT 1
                """,
                (normalized_provider, normalized_session_id),
            ).fetchone()
        if row is None:
            return None
        context_usage = _parse_json_dict(row["context_usage_json"])
        return context_usage or None

    def list_recent_native_session_context_usages(
        self,
        *,
        native_provider: str,
        native_session_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Return the newest stored context usages of a native session, newest first."""

        normalized_provider = str(native_provider or "").strip().lower()
        normalized_session_id = str(native_session_id or "").strip()
        if not normalized_provider or not normalized_session_id:
            return []
        conn = self._connect(create=False)
        if conn is None:
            return []
        with closing(conn):
            rows = conn.execute(
                """
                SELECT context_usage_json
                FROM turns
                WHERE native_provider = ?
                  AND native_session_id = ?
                  AND context_usage_json IS NOT NULL
                  AND context_usage_json <> ''
                ORDER BY completed_at DESC, started_at DESC, rowid DESC
                LIMIT ?
                """,
                (normalized_provider, normalized_session_id, max(1, int(limit))),
            ).fetchall()
        return [usage for row in rows if (usage := _parse_json_dict(row["context_usage_json"]))]

    def append_trace_event(
        self,
        turn_id: str,
        *,
        kind: str,
        summary: str,
        raw_type: str = "",
        title: str = "",
        tool_name: str = "",
        call_id: str = "",
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.append_trace_events(
            turn_id,
            [
                {
                    "kind": kind,
                    "summary": summary,
                    "raw_type": raw_type,
                    "title": title,
                    "tool_name": tool_name,
                    "call_id": call_id,
                    "payload": payload,
                }
            ],
        )

    def append_trace_events(self, turn_id: str, events: list[dict[str, Any]]) -> None:
        started_at = time.perf_counter()
        if not any(isinstance(event, dict) for event in events):
            return
        now = _utc_now()
        with self._connect_for_write() as conn:
            self._append_trace_events_conn(conn, turn_id, events, now=now)
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="append_trace_events",
            turn_id=turn_id,
            trace_count=sum(1 for event in events if isinstance(event, dict)),
        )

    def _complete_voice_turn_conn(
        self,
        conn: sqlite3.Connection,
        voice_row: sqlite3.Row,
        *,
        task_state: str,
        content: str | None,
        native_session_id: str | None,
        error_code: str | None,
        error_message: str | None,
        context_usage: dict[str, Any] | None,
        now: str,
        changed_message_ids: list[str],
    ) -> bool:
        current_state = self._normalize_voice_state(voice_row["state"])
        if current_state != "active":
            return False
        normalized_state = self._normalize_voice_state(task_state, default="unknown")
        had_content = False
        assistant_message_id = str(
            conn.execute(
                "SELECT assistant_message_id FROM turns WHERE id = ?",
                (str(voice_row["turn_id"]),),
            ).fetchone()["assistant_message_id"]
        )
        if content is None:
            content_row = conn.execute(
                "SELECT content FROM messages WHERE id = ?",
                (assistant_message_id,),
            ).fetchone()
            content = str(content_row["content"] or "") if content_row is not None else ""
        had_content = bool(str(content or "").strip())
        self._update_voice_message_conn(
            conn,
            assistant_message_id,
            str(content),
            state="done" if normalized_state == "completed" else "error",
            now=now,
            changed_message_ids=changed_message_ids,
        )
        if had_content:
            conn.execute(
                "UPDATE voice_turns SET assistant_transcript_final = 1 WHERE turn_id = ?",
                (str(voice_row["turn_id"]),),
            )
        user_message_id = str(
            conn.execute(
                "SELECT user_message_id FROM turns WHERE id = ?",
                (str(voice_row["turn_id"]),),
            ).fetchone()["user_message_id"]
        )
        user_state = "done" if normalized_state == "completed" else "error"
        user_changed = conn.execute(
            """
            UPDATE messages
            SET state = CASE WHEN state = 'streaming' THEN ? ELSE state END,
                updated_at = ?
            WHERE id = ?
            """,
            (user_state, now, user_message_id),
        ).rowcount
        if user_changed and user_message_id not in changed_message_ids:
            changed_message_ids.append(user_message_id)
        context_usage_json = (
            json.dumps(context_usage, ensure_ascii=False)
            if isinstance(context_usage, dict)
            else None
        )
        effective_error_code = error_code or (None if normalized_state == "completed" else normalized_state)
        conn.execute(
            """
            UPDATE turns
            SET assistant_state = ?, completion_state = ?, native_session_id = ?,
                updated_at = ?, completed_at = ?, error_code = ?, error_message = ?,
                context_usage_json = ?
            WHERE id = ?
            """,
            (
                "done" if normalized_state == "completed" else "error",
                normalized_state,
                native_session_id,
                now,
                now,
                effective_error_code,
                error_message,
                context_usage_json,
                str(voice_row["turn_id"]),
            ),
        )
        conn.execute(
            "UPDATE voice_turns SET state = ?, updated_at = ? WHERE turn_id = ?",
            (normalized_state, now, str(voice_row["turn_id"])),
        )
        if assistant_message_id not in changed_message_ids:
            changed_message_ids.append(assistant_message_id)
        conversation_id = str(voice_row["conversation_id"])
        title = self._derive_title(conn, conversation_id)
        preview_row = conn.execute(
            "SELECT content FROM messages WHERE id = ?",
            (assistant_message_id,),
        ).fetchone()
        conn.execute(
            """
            UPDATE conversations
            SET native_session_id = COALESCE(NULLIF(?, ''), native_session_id),
                title = CASE WHEN COALESCE(title, '') = '' THEN ? ELSE title END,
                last_message_preview = ?,
                message_count = (SELECT COUNT(*) FROM messages WHERE conversation_id = ?),
                updated_at = ?
            WHERE id = ?
            """,
            (
                native_session_id or "",
                title,
                self._summarize_preview(str(preview_row["content"] or "")) if preview_row else "",
                conversation_id,
                now,
                conversation_id,
            ),
        )
        return True

    def record_voice_event(self, handle: ChatTurnHandle, event: dict[str, Any]) -> bool:
        if not isinstance(event, dict):
            return False
        now = _utc_now()
        event_id = self._voice_event_id(event)
        seq: int | None
        try:
            seq = int(event["seq"]) if event.get("seq") is not None else None
        except (TypeError, ValueError):
            seq = None
        event_name = str(event.get("event_name") or event.get("type") or "").strip()
        codex_turn_id = str(event.get("codex_turn_id") or "").strip()
        realtime_session_id = str(event.get("realtime_session_id") or "").strip()
        item_id = str(event.get("item_id") or "").strip()
        role = str(event.get("role") or "").strip().lower()
        transcript_present = "transcript" in event or "transcript_text" in event
        transcript = str(event.get("transcript", event.get("transcript_text", "")) or "") if transcript_present else None
        is_final_present = any(key in event for key in ("is_final", "transcript_final", "final"))
        is_final = (
            self._voice_bool(
                event.get("is_final", event.get("transcript_final", event.get("final")))
            )
            if is_final_present
            else None
        )
        proposed_state = self._normalize_voice_state(event.get("task_state"), default="active")
        trace_events = event.get("trace_events")
        changed_message_ids: list[str] = []
        with self._connect_for_write() as conn:
            voice_row = self._voice_row(conn, handle.turn_id)
            existing = conn.execute(
                "SELECT 1 FROM voice_events WHERE turn_id = ? AND event_id = ?",
                (handle.turn_id, event_id),
            ).fetchone()
            if existing is not None:
                return False
            conn.execute(
                """
                INSERT INTO voice_events (
                    id, turn_id, event_id, seq, event_name, codex_turn_id,
                    realtime_session_id, item_id, role, transcript, is_final, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"voice_event_{uuid.uuid4().hex}",
                    handle.turn_id,
                    event_id,
                    seq,
                    event_name,
                    codex_turn_id or None,
                    realtime_session_id or None,
                    item_id or None,
                    role or None,
                    transcript,
                    int(is_final) if is_final is not None else None,
                    now,
                ),
            )
            current_state = self._normalize_voice_state(voice_row["state"])
            if current_state == "active":
                if transcript is not None and role in {"user", "assistant"}:
                    message_id = (
                        str(voice_row["user_message_id"])
                        if role == "user" and "user_message_id" in voice_row.keys()
                        else str(voice_row["assistant_message_id"])
                        if role == "assistant" and "assistant_message_id" in voice_row.keys()
                        else ""
                    )
                    if not message_id:
                        turn_row = conn.execute(
                            "SELECT user_message_id, assistant_message_id FROM turns WHERE id = ?",
                            (handle.turn_id,),
                        ).fetchone()
                        message_id = str(turn_row["user_message_id"] if role == "user" else turn_row["assistant_message_id"])
                    self._update_voice_message_conn(
                        conn,
                        message_id,
                        transcript,
                        state="done" if is_final else "streaming",
                        now=now,
                        changed_message_ids=changed_message_ids,
                    )
                    if role == "user":
                        conn.execute(
                            """
                            UPDATE voice_turns
                            SET user_transcript_final = CASE WHEN user_transcript_final = 1 THEN 1 ELSE ? END
                            WHERE turn_id = ?
                            """,
                            (int(bool(is_final)), handle.turn_id),
                        ) if is_final is not None else None
                    else:
                        conn.execute(
                            """
                            UPDATE voice_turns
                            SET assistant_transcript_final = CASE WHEN assistant_transcript_final = 1 THEN 1 ELSE ? END
                            WHERE turn_id = ?
                            """,
                            (int(bool(is_final)), handle.turn_id),
                        ) if is_final is not None else None
                if item_id:
                    item_column = "user_item_id" if role == "user" else "assistant_item_id" if role == "assistant" else ""
                    if item_column:
                        conn.execute(
                            f"UPDATE voice_turns SET {item_column} = ? WHERE turn_id = ?",
                            (item_id, handle.turn_id),
                        )
                update_fields = ["updated_at = ?"]
                update_params: list[Any] = [now]
                if codex_turn_id:
                    update_fields.append("codex_turn_id = ?")
                    update_params.append(codex_turn_id)
                if realtime_session_id:
                    update_fields.append("realtime_session_id = ?")
                    update_params.append(realtime_session_id)
                if seq is not None:
                    update_fields.append("last_seq = CASE WHEN last_seq IS NULL OR last_seq < ? THEN ? ELSE last_seq END")
                    update_params.extend([seq, seq])
                update_params.append(handle.turn_id)
                conn.execute(
                    f"UPDATE voice_turns SET {', '.join(update_fields)} WHERE turn_id = ?",
                    update_params,
                )
                if isinstance(trace_events, list):
                    self._append_trace_events_conn(conn, handle.turn_id, trace_events, now=now)
                if proposed_state != "active":
                    self._complete_voice_turn_conn(
                        conn,
                        voice_row,
                        task_state=proposed_state,
                        content=None,
                        native_session_id=(str(event.get("native_session_id") or "").strip() or None),
                        error_code=str(event.get("error_code") or "") or None,
                        error_message=str(event.get("error_message") or "") or None,
                        context_usage=event.get("context_usage") if isinstance(event.get("context_usage"), dict) else None,
                        now=now,
                        changed_message_ids=changed_message_ids,
                    )
            if changed_message_ids:
                self._record_message_changes(
                    conn,
                    str(voice_row["conversation_id"]),
                    changed_message_ids,
                    operation="upsert",
                    now=now,
                )
        return True

    def get_voice_task(self, handle: ChatTurnHandle) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(handle.turn_id)
        with closing(conn):
            with conn:
                voice_row = self._voice_row(conn, handle.turn_id)
                trace_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS count FROM trace_events WHERE turn_id = ?",
                        (handle.turn_id,),
                    ).fetchone()["count"]
                    or 0
                )
                task = self._voice_meta_from_row(
                    conn,
                    voice_row,
                    assistant_message_id=handle.assistant_message_id,
                    trace_count=trace_count,
                )
                task["tcb_turn_id"] = handle.turn_id
                task["conversation_id"] = handle.conversation_id
                return task

    def update_voice_transcript(
        self,
        handle: ChatTurnHandle,
        *,
        role: str,
        transcript: str,
        is_final: bool = False,
        item_id: str = "",
    ) -> bool:
        normalized_role = str(role or "").strip().lower()
        if normalized_role not in {"user", "assistant"}:
            raise ValueError("voice transcript role must be user or assistant")
        now = _utc_now()
        changed_message_ids: list[str] = []
        with self._connect_for_write() as conn:
            voice_row = self._voice_row(conn, handle.turn_id)
            if self._normalize_voice_state(voice_row["state"]) != "active":
                return False
            message_id = str(
                conn.execute(
                    "SELECT user_message_id, assistant_message_id FROM turns WHERE id = ?",
                    (handle.turn_id,),
                ).fetchone()["user_message_id" if normalized_role == "user" else "assistant_message_id"]
            )
            changed = self._update_voice_message_conn(
                conn,
                message_id,
                str(transcript or ""),
                state="done" if is_final else "streaming",
                now=now,
                changed_message_ids=changed_message_ids,
            )
            fields = ["updated_at = ?"]
            params: list[Any] = [now]
            if item_id:
                fields.append(f"{'user' if normalized_role == 'user' else 'assistant'}_item_id = ?")
                params.append(str(item_id))
            final_column = "user_transcript_final" if normalized_role == "user" else "assistant_transcript_final"
            fields.append(f"{final_column} = CASE WHEN {final_column} = 1 THEN 1 ELSE ? END")
            params.append(int(bool(is_final)))
            params.append(handle.turn_id)
            conn.execute(f"UPDATE voice_turns SET {', '.join(fields)} WHERE turn_id = ?", params)
            if changed_message_ids:
                self._record_message_changes(
                    conn,
                    str(voice_row["conversation_id"]),
                    changed_message_ids,
                    operation="upsert",
                    now=now,
                )
            return changed

    def append_voice_trace(self, handle: ChatTurnHandle, trace_events: list[dict[str, Any]]) -> bool:
        now = _utc_now()
        with self._connect_for_write() as conn:
            self._voice_row(conn, handle.turn_id)
            return self._append_trace_events_conn(conn, handle.turn_id, trace_events, now=now)

    def complete_voice_turn(
        self,
        handle: ChatTurnHandle,
        *,
        task_state: str | None = None,
        completion_state: str | None = None,
        state: str | None = None,
        content: str | None = None,
        native_session_id: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        context_usage: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        selected_state = task_state or completion_state or state or "completed"
        normalized_state = self._normalize_voice_state(selected_state, default="unknown")
        now = _utc_now()
        changed_message_ids: list[str] = []
        with self._connect_for_write() as conn:
            voice_row = self._voice_row(conn, handle.turn_id)
            self._complete_voice_turn_conn(
                conn,
                voice_row,
                task_state=normalized_state,
                content=content,
                native_session_id=native_session_id,
                error_code=error_code,
                error_message=error_message,
                context_usage=context_usage,
                now=now,
                changed_message_ids=changed_message_ids,
            )
            if changed_message_ids:
                self._record_message_changes(
                    conn,
                    str(voice_row["conversation_id"]),
                    changed_message_ids,
                    operation="upsert",
                    now=now,
                )
        return self.get_message(handle.assistant_message_id)

    def mark_trace_recovery_attempted(self, turn_id: str, *, status: str) -> None:
        now = _utc_now()
        normalized_status = str(status or "").strip() or "attempted"
        with self._connect_for_write() as conn:
            result = conn.execute(
                """
                UPDATE turns
                SET trace_recovery_attempted_at = ?,
                    trace_recovery_status = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, normalized_status, now, turn_id),
            )
            if result.rowcount == 0:
                raise KeyError(turn_id)

    def replace_trace_events(self, turn_id: str, trace: list[dict[str, Any]] | None) -> None:
        started_at = time.perf_counter()
        now = _utc_now()
        normalized_trace = [dict(item) for item in (trace or []) if isinstance(item, dict)]
        with self._connect_for_write() as conn:
            existing_turn = conn.execute(
                "SELECT id FROM turns WHERE id = ?",
                (turn_id,),
            ).fetchone()
            if existing_turn is None:
                raise KeyError(turn_id)

            conn.execute("DELETE FROM trace_events WHERE turn_id = ?", (turn_id,))
            conn.execute("DELETE FROM trace_stats WHERE turn_id = ?", (turn_id,))
            for ordinal, item in enumerate(normalized_trace, start=1):
                trace_previews.write_event(conn, turn_id, ordinal, f"trace_{uuid.uuid4().hex}", item,
                                           str(item.get("created_at") or now))
            conn.execute("UPDATE turns SET updated_at = ? WHERE id = ?", (now, turn_id))
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="replace_trace_events",
            turn_id=turn_id,
            trace_count=len(normalized_trace),
        )

    def _derive_title(self, conn: sqlite3.Connection, conversation_id: str) -> str:
        row = conn.execute(
            """
            SELECT content
            FROM messages
            WHERE conversation_id = ? AND role = 'user'
            ORDER BY created_at ASC, id ASC
            LIMIT 1
            """,
            (conversation_id,),
        ).fetchone()
        text = " ".join(str(row["content"] or "").strip().split()) if row is not None else ""
        if not text:
            return "新会话"
        return text if len(text) <= 32 else f"{text[:29].rstrip()}..."

    def _summarize_preview(self, content: str) -> str:
        preview = " ".join(str(content or "").strip().split())
        if len(preview) > 160:
            return f"{preview[:157].rstrip()}..."
        return preview

    def complete_turn(
        self,
        handle: ChatTurnHandle,
        *,
        content: str,
        completion_state: str,
        native_session_id: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        context_usage: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        started_at = time.perf_counter()
        now = _utc_now()
        message_state = "done" if completion_state == "completed" else "error"
        context_usage_json = json.dumps(context_usage, ensure_ascii=False) if isinstance(context_usage, dict) else None
        with self._connect_for_write() as conn:
            conn.execute(
                """
                UPDATE messages
                SET translation_json = CASE WHEN content = ? THEN translation_json END,
                    agent_input_text = CASE WHEN content = ? THEN agent_input_text END,
                    content = ?, state = ?, updated_at = ?
                WHERE id = ?
                """,
                (content, content, content, message_state, now, handle.assistant_message_id),
            )
            conn.execute(
                """
                UPDATE turns
                SET assistant_state = ?,
                    completion_state = ?,
                    native_session_id = ?,
                    updated_at = ?,
                    completed_at = ?,
                    error_code = ?,
                    error_message = ?,
                    context_usage_json = ?
                WHERE id = ?
                """,
                (
                    message_state,
                    completion_state,
                    native_session_id,
                    now,
                    now,
                    error_code,
                    error_message,
                    context_usage_json,
                    handle.turn_id,
                ),
            )
            self._record_message_changes(
                conn,
                handle.conversation_id,
                [handle.assistant_message_id],
                operation="upsert",
                now=now,
            )
            title = self._derive_title(conn, handle.conversation_id)
            conn.execute(
                """
                UPDATE conversations
                SET native_session_id = COALESCE(NULLIF(?, ''), native_session_id),
                    title = CASE WHEN COALESCE(title, '') = '' THEN ? ELSE title END,
                    last_message_preview = ?,
                    message_count = (SELECT COUNT(*) FROM messages WHERE conversation_id = ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    native_session_id or "",
                    title,
                    self._summarize_preview(content),
                    handle.conversation_id,
                    now,
                    handle.conversation_id,
                ),
            )
        message = self.get_message(handle.assistant_message_id)
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="complete_turn",
            turn_id=handle.turn_id,
            conversation_id=handle.conversation_id,
            completion_state=completion_state,
            content_chars=len(str(content or "")),
        )
        return message

    def list_error_turns(self, from_at: str, to_at: str, limit: int) -> list[dict[str, Any]]:
        normalized_limit = max(1, min(int(limit or 200), 5000))
        conn = self._connect(create=False)
        if conn is None:
            return []
        from bot.web.cli_error_stats import classify_cli_error

        with closing(conn):
            rows = conn.execute(
                """
                SELECT
                    conversations.bot_alias AS bot_alias,
                    conversations.cli_type AS cli_type,
                    conversations.working_dir AS working_dir,
                    conversations.id AS conversation_id,
                    turns.id AS turn_id,
                    turns.started_at AS started_at,
                    turns.completed_at AS completed_at,
                    turns.error_code AS error_code,
                    turns.error_message AS error_message,
                    turns.completion_state AS completion_state
                FROM turns
                JOIN conversations ON conversations.id = turns.conversation_id
                WHERE turns.started_at >= ?
                  AND turns.started_at <= ?
                  AND (
                    turns.completion_state IN ('failed', 'error', 'cancelled')
                    OR COALESCE(turns.error_code, '') != ''
                    OR COALESCE(turns.error_message, '') != ''
                  )
                ORDER BY turns.started_at DESC, turns.id DESC
                LIMIT ?
                """,
                (from_at, to_at, normalized_limit),
            ).fetchall()

        items: list[dict[str, Any]] = []
        for row in rows:
            error_code = str(row["error_code"] or "")
            error_message = str(row["error_message"] or "")
            category = classify_cli_error(" ".join(part for part in [error_code, error_message] if part))
            started_at = str(row["started_at"] or "")
            completed_at = str(row["completed_at"] or "")
            items.append(
                {
                    "bot_alias": str(row["bot_alias"] or ""),
                    "cli_type": str(row["cli_type"] or ""),
                    "working_dir": str(row["working_dir"] or ""),
                    "conversation_id": str(row["conversation_id"] or ""),
                    "turn_id": str(row["turn_id"] or ""),
                    "started_at": started_at,
                    "completed_at": completed_at,
                    "error_code": error_code,
                    "error_message": error_message,
                    "category": category,
                    "duration_ms": _duration_ms(started_at, completed_at),
                }
            )
        return items

    def _load_trace_stats(
        self,
        conn: sqlite3.Connection,
        turn_ids: list[str],
        final_text_by_turn: dict[str, str] | None = None,
    ) -> dict[str, dict[str, int]]:
        normalized_turn_ids = [str(turn_id) for turn_id in turn_ids if turn_id]
        if not normalized_turn_ids:
            return {}

        final_texts = final_text_by_turn or {}
        content_digests = {
            turn_id: hashlib.sha256(
                str(final_texts[turn_id] or "").encode("utf-8", errors="replace")
            ).hexdigest()
            for turn_id in normalized_turn_ids
            if turn_id in final_texts
        }
        placeholders = ", ".join("?" for _ in normalized_turn_ids)
        cached_rows = conn.execute(
            f"""
            SELECT turn_id, trace_count, tool_call_count, process_count, content_digest
            FROM trace_stats
            WHERE turn_id IN ({placeholders})
            """,
            normalized_turn_ids,
        ).fetchall()
        stats: dict[str, dict[str, int]] = {}
        cached_turn_ids: set[str] = set()
        missing_turn_ids: list[str] = []
        for row in cached_rows:
            turn_id = str(row["turn_id"] or "")
            cached_turn_ids.add(turn_id)
            expected_digest = content_digests.get(turn_id)
            cached_digest = str(row["content_digest"] or "")
            if expected_digest is not None and cached_digest != expected_digest:
                missing_turn_ids.append(turn_id)
                continue
            stats[turn_id] = {
                "trace_count": int(row["trace_count"] or 0),
                "tool_call_count": int(row["tool_call_count"] or 0),
                "process_count": int(row["process_count"] or 0),
            }
        missing_turn_ids.extend(
            turn_id for turn_id in normalized_turn_ids if turn_id not in cached_turn_ids
        )
        missing_turn_ids = list(dict.fromkeys(missing_turn_ids))
        if not missing_turn_ids:
            return stats

        # The cache row and the projections it counts must describe the same trace revision.
        trace_previews.begin_write(conn)
        for turn_id in missing_turn_ids:
            events, scores = trace_previews.read_turn(conn, turn_id, stats=True, backfill=True)
            normalized = _prune_redundant_final_trace(_normalize_trace_events(events, scores), final_texts.get(turn_id, ""))
            stats[turn_id] = _trace_counts(normalized)
        now = _utc_now()
        conn.executemany(
            """
            INSERT INTO trace_stats (
                turn_id, trace_count, tool_call_count, process_count, content_digest, updated_at
            ) SELECT id, ?, ?, ?, ?, ? FROM turns WHERE id = ?
            ON CONFLICT(turn_id) DO UPDATE SET
                trace_count = excluded.trace_count,
                tool_call_count = excluded.tool_call_count,
                process_count = excluded.process_count,
                content_digest = excluded.content_digest,
                updated_at = excluded.updated_at
            """,
            [
                (
                    stats[turn_id]["trace_count"],
                    stats[turn_id]["tool_call_count"],
                    stats[turn_id]["process_count"],
                    content_digests.get(turn_id, ""),
                    now,
                    turn_id,
                )
                for turn_id in missing_turn_ids
            ],
        )
        return stats

    def _message_from_row(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        trace_stats_by_turn: dict[str, dict[str, int]] | None = None,
        voice_row: sqlite3.Row | None = None,
    ) -> dict[str, Any]:
        turn_id = str(row["turn_id"])
        if trace_stats_by_turn is None:
            trace_stats_by_turn = self._load_trace_stats(
                conn,
                [turn_id],
                {turn_id: str(row["content"] or "")} if str(row["role"] or "") == "assistant" else None,
            )
        trace_stats = trace_stats_by_turn.get(turn_id, {})
        meta = {
            "completion_state": row["completion_state"],
            "native_provider": row["native_provider"],
            "native_session_id": row["native_session_id"],
        }
        is_assistant = str(row["role"] or "") == "assistant"
        try:
            endless_group_id = str(row["endless_group_id"] or "").strip()
        except (KeyError, IndexError):
            endless_group_id = ""
        if endless_group_id:
            meta["endless_group_id"] = endless_group_id
        if is_assistant:
            try:
                parsed_endless_events = _parse_json(row["endless_events_json"])
            except (KeyError, TypeError, json.JSONDecodeError):
                parsed_endless_events = None
            endless_events = [
                dict(event)
                for event in (parsed_endless_events if isinstance(parsed_endless_events, list) else [])
                if isinstance(event, dict)
                and str(event.get("kind") or "").strip() in {"error", "continue"}
                and str(event.get("text") or "").strip()
            ]
            if endless_events:
                meta["endless_events"] = endless_events
                meta["endless_continue_count"] = sum(
                    1 for event in endless_events if str(event.get("kind") or "").strip() == "continue"
                )
        if is_assistant and row["completion_state"] == "error":
            failure = failure_of_turn(row["error_code"], row["error_message"], row["completed_at"])
            if failure is not None:
                meta["failure"] = failure.to_payload()
        if is_assistant:
            meta.update({
                "trace_count": int(trace_stats.get("trace_count", 0) or 0),
                "tool_call_count": int(trace_stats.get("tool_call_count", 0) or 0),
                "process_count": int(trace_stats.get("process_count", 0) or 0),
            })
            native_provider = str(row["native_provider"] or "").strip()
            native_session_id = str(row["native_session_id"] or "").strip()
            if native_provider or native_session_id:
                meta["native_source"] = {
                    "provider": native_provider,
                    "session_id": native_session_id,
                }
            try:
                parsed_context_usage = _parse_json(row["context_usage_json"])
            except (KeyError, TypeError, json.JSONDecodeError):
                parsed_context_usage = None
            if isinstance(parsed_context_usage, dict):
                meta["context_usage"] = parsed_context_usage
            if voice_row is not None:
                meta["voice"] = self._voice_meta_from_row(
                    conn,
                    voice_row,
                    assistant_message_id=str(row["id"] or ""),
                    trace_count=int(trace_stats.get("trace_count", 0) or 0),
                )
        author: dict[str, Any] = {}
        try:
            author_user_id = row["author_user_id"]
        except (KeyError, IndexError):
            author_user_id = None
        try:
            author_account_id = row["author_account_id"]
        except (KeyError, IndexError):
            author_account_id = None
        try:
            author_username = row["author_username"]
        except (KeyError, IndexError):
            author_username = None
        if author_user_id is not None:
            author["user_id"] = int(author_user_id)
        if str(author_account_id or "").strip():
            author["account_id"] = str(author_account_id)
        if str(author_username or "").strip():
            author["username"] = str(author_username)
        try:
            updated_revision = int(row["updated_revision"] or 0)
        except (KeyError, IndexError, TypeError, ValueError):
            updated_revision = 0
        return {
            "id": row["id"],
            "turn_id": turn_id,
            "conversation_id": str(row["conversation_id"] or ""),
            "role": row["role"],
            "content": row["content"],
            "translation": _parse_json_dict(row["translation_json"]) or None,
            "agent_input_text": row["agent_input_text"],
            "state": row["state"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": updated_revision,
            "meta": meta,
            **({"author": author} if author else {}),
        }

    def _list_message_rows(
        self,
        conn: sqlite3.Connection,
        conversation_id: str,
        *,
        limit: int | None = None,
    ) -> list[sqlite3.Row]:
        if limit is None:
            return conn.execute(
                """
                SELECT
                    m.id,
                    m.turn_id,
                    m.conversation_id,
                    m.role,
                    m.content,
                    m.translation_json,
                    m.agent_input_text,
                    m.state,
                    m.author_user_id,
                    m.author_account_id,
                    m.author_username,
                    m.created_at,
                    m.updated_at,
                    m.updated_revision,
                    t.seq,
                    t.completion_state,
                    t.error_code,
                    t.error_message,
                    t.completed_at,
                    t.native_provider,
                    t.native_session_id,
                    t.context_usage_json,
                    t.endless_group_id,
                    t.endless_events_json
                FROM messages AS m
                JOIN turns AS t ON t.id = m.turn_id
                WHERE m.conversation_id = ?
                  AND t.workspace_history_discarded_at IS NULL
                ORDER BY
                    t.seq ASC,
                    CASE m.role WHEN 'user' THEN 0 ELSE 1 END ASC,
                    m.created_at ASC,
                    m.rowid ASC,
                    m.id ASC
                """,
                (conversation_id,),
            ).fetchall()

        safe_limit = max(1, int(limit))
        return conn.execute(
            """
            SELECT
                recent.id,
                recent.turn_id,
                recent.conversation_id,
                recent.role,
                recent.content,
                recent.translation_json,
                recent.agent_input_text,
                recent.state,
                recent.author_user_id,
                recent.author_account_id,
                recent.author_username,
                recent.created_at,
                recent.updated_at,
                recent.updated_revision,
                recent.seq,
                recent.completion_state,
                recent.error_code,
                recent.error_message,
                recent.completed_at,
                recent.native_provider,
                recent.native_session_id,
                recent.context_usage_json,
                recent.endless_group_id,
                recent.endless_events_json,
                recent.message_rowid,
                recent.role_order
            FROM (
                SELECT
                    m.id,
                    m.turn_id,
                    m.conversation_id,
                    m.role,
                    m.content,
                    m.translation_json,
                    m.agent_input_text,
                    m.state,
                    m.author_user_id,
                    m.author_account_id,
                    m.author_username,
                    m.created_at,
                    m.updated_at,
                    m.updated_revision,
                    t.seq,
                    t.completion_state,
                    t.error_code,
                    t.error_message,
                    t.completed_at,
                    t.native_provider,
                    t.native_session_id,
                    t.context_usage_json,
                    t.endless_group_id,
                    t.endless_events_json,
                    m.rowid AS message_rowid,
                    CASE m.role WHEN 'user' THEN 0 ELSE 1 END AS role_order
                FROM messages AS m
                JOIN turns AS t ON t.id = m.turn_id
                WHERE m.conversation_id = ?
                  AND t.workspace_history_discarded_at IS NULL
                ORDER BY
                    t.seq DESC,
                    role_order DESC,
                    m.created_at DESC,
                    message_rowid DESC,
                    m.id DESC
                LIMIT ?
            ) AS recent
            ORDER BY
                recent.seq ASC,
                recent.role_order ASC,
                recent.created_at ASC,
                recent.message_rowid ASC,
                recent.id ASC
            """,
            (conversation_id, safe_limit),
        ).fetchall()

    def _messages_from_rows(self, conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        if not rows:
            return []
        final_text_by_turn = {
            str(row["turn_id"]): str(row["content"] or "")
            for row in rows
            if str(row["role"] or "") == "assistant"
        }
        trace_stats_by_turn = self._load_trace_stats(
            conn,
            [str(row["turn_id"]) for row in rows],
            final_text_by_turn,
        )
        voice_rows_by_turn = self._voice_rows_for_turn_ids(
            conn,
            [str(row["turn_id"]) for row in rows],
        )
        return [
            self._message_from_row(
                conn,
                row,
                trace_stats_by_turn,
                voice_rows_by_turn.get(str(row["turn_id"])),
            )
            for row in rows
        ]

    def get_message(self, message_id: str) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(message_id)
        with closing(conn):
            with conn:
                row = conn.execute(
                    """
                    SELECT
                        m.id,
                        m.turn_id,
                        m.conversation_id,
                        m.role,
                        m.content,
                        m.translation_json,
                        m.agent_input_text,
                        m.state,
                        m.author_user_id,
                        m.author_account_id,
                        m.author_username,
                        m.created_at,
                        m.updated_at,
                        m.updated_revision,
                        t.completion_state,
                        t.error_code,
                        t.error_message,
                        t.completed_at,
                        t.native_provider,
                        t.native_session_id,
                        t.context_usage_json,
                        t.endless_group_id,
                        t.endless_events_json
                    FROM messages AS m
                    JOIN turns AS t ON t.id = m.turn_id
                    WHERE m.id = ? AND t.workspace_history_discarded_at IS NULL
                    """,
                    (message_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(message_id)
                return self._messages_from_rows(conn, [row])[0]

    def get_scoped_message(
        self, message_id: str, *, bot_id: int, user_id: int, agent_id: str,
        working_dir: str, session_epoch: int, conversation_id: str | None,
        native_provider: str | None = None, native_provider_exclude: str | None = None,
    ) -> dict[str, Any] | None:
        conn = self._connect(create=False)
        if conn is None:
            return None
        with closing(conn):
            with conn:
                scoped_id = self._get_scoped_conversation_id(
                    conn, conversation_id=conversation_id, bot_id=bot_id, user_id=user_id,
                    agent_id=agent_id, working_dir=working_dir, session_epoch=session_epoch,
                    native_provider=native_provider, native_provider_exclude=native_provider_exclude,
                )
                if scoped_id is None:
                    return None
                row = conn.execute(
                    "SELECT 1 FROM messages WHERE id = ? AND conversation_id = ?",
                    (message_id, scoped_id),
                ).fetchone()
                if row is None:
                    return None
        try:
            return self.get_message(message_id)
        except KeyError:
            return None

    def list_messages(self, conversation_id: str, *, limit: int | None = None) -> list[dict[str, Any]]:
        conn = self._connect(create=False)
        if conn is None:
            return []
        with closing(conn):
            with conn:
                rows = self._list_message_rows(conn, conversation_id, limit=limit)
                return self._messages_from_rows(conn, rows)

    def list_conversation_texts(self, conversation_id: str, *, skip_turn_id: str = "") -> list[dict[str, Any]]:
        """The bare messages of a conversation, oldest first, without one of its turns."""
        conn = self._connect(create=False)
        if conn is None:
            return []
        with closing(conn), conn:
            rows = conn.execute(
                """
                SELECT m.id, m.role, m.content, t.error_code, t.error_message
                FROM messages AS m
                JOIN turns AS t ON t.id = m.turn_id
                WHERE m.conversation_id = ? AND m.turn_id != ?
                  AND t.workspace_history_discarded_at IS NULL
                ORDER BY t.seq, CASE m.role WHEN 'user' THEN 0 ELSE 1 END, m.created_at, m.rowid
                """,
                (conversation_id, skip_turn_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def _message_rows_for_ids(
        self,
        conn: sqlite3.Connection,
        conversation_id: str,
        message_ids: list[str],
    ) -> list[sqlite3.Row]:
        if not message_ids:
            return []
        placeholders = ", ".join("?" for _ in message_ids)
        return conn.execute(
            f"""
            SELECT
                m.id,
                m.turn_id,
                m.conversation_id,
                m.role,
                m.content,
                m.translation_json,
                m.agent_input_text,
                m.state,
                m.author_user_id,
                m.author_account_id,
                m.author_username,
                m.created_at,
                m.updated_at,
                m.updated_revision,
                t.seq,
                t.completion_state,
                t.error_code,
                t.error_message,
                t.completed_at,
                t.native_provider,
                t.native_session_id,
                t.context_usage_json,
                t.endless_group_id,
                t.endless_events_json
            FROM messages AS m
            JOIN turns AS t ON t.id = m.turn_id
            WHERE m.conversation_id = ?
              AND m.id IN ({placeholders})
              AND t.workspace_history_discarded_at IS NULL
            """,
            (conversation_id, *message_ids),
        ).fetchall()

    def get_history_delta(
        self,
        conversation_id: str,
        *,
        revision: int,
        cursor: str | int | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        normalized_conversation_id = str(conversation_id or "").strip()
        safe_limit = max(1, min(int(limit or 100), 500))
        requested_revision = max(0, int(revision or 0))
        try:
            requested_cursor = max(0, int(cursor or 0))
        except (TypeError, ValueError):
            requested_cursor = 0
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(normalized_conversation_id)
        with closing(conn):
            with conn:
                current_revision = self.get_conversation_revision(normalized_conversation_id, conn=conn)
                latest_change_row = conn.execute(
                    "SELECT COALESCE(MAX(id), 0) AS id FROM history_changes WHERE conversation_id = ?",
                    (normalized_conversation_id,),
                ).fetchone()
                latest_cursor = int(latest_change_row["id"] or 0) if latest_change_row is not None else 0
                if requested_revision == 0 or requested_revision > current_revision:
                    rows = self._list_message_rows(
                        conn,
                        normalized_conversation_id,
                        limit=safe_limit,
                    )
                    return {
                        "items": self._messages_from_rows(conn, rows),
                        "deleted_ids": [],
                        "revision": current_revision,
                        "next_cursor": str(latest_cursor) if latest_cursor else "",
                        "has_more": False,
                        "reset": True,
                        "reason": "initial_snapshot" if requested_revision == 0 else "revision_ahead",
                    }

                if requested_cursor:
                    change_rows = conn.execute(
                        """
                        SELECT id, revision, message_id, operation
                        FROM history_changes
                        WHERE conversation_id = ? AND id > ?
                        ORDER BY id ASC
                        LIMIT ?
                        """,
                        (normalized_conversation_id, requested_cursor, safe_limit + 1),
                    ).fetchall()
                else:
                    change_rows = conn.execute(
                        """
                        SELECT id, revision, message_id, operation
                        FROM history_changes
                        WHERE conversation_id = ? AND revision > ?
                        ORDER BY id ASC
                        LIMIT ?
                        """,
                        (normalized_conversation_id, requested_revision, safe_limit + 1),
                    ).fetchall()
                has_more = len(change_rows) > safe_limit
                page_rows = change_rows[:safe_limit]
                latest_by_message: dict[str, sqlite3.Row] = {}
                for row in page_rows:
                    latest_by_message[str(row["message_id"])] = row
                upsert_ids = [
                    message_id
                    for message_id, row in latest_by_message.items()
                    if str(row["operation"]) == "upsert"
                ]
                message_rows = self._message_rows_for_ids(conn, normalized_conversation_id, upsert_ids)
                messages_by_id = {
                    str(item["id"]): message
                    for item, message in zip(message_rows, self._messages_from_rows(conn, message_rows))
                }
                items = [messages_by_id[message_id] for message_id in upsert_ids if message_id in messages_by_id]
                missing_upserts = [message_id for message_id in upsert_ids if message_id not in messages_by_id]
                deleted_ids = [
                    message_id
                    for message_id, row in latest_by_message.items()
                    if str(row["operation"]) == "delete"
                ]
                deleted_ids.extend(missing_upserts)
                next_cursor = int(page_rows[-1]["id"]) if page_rows else requested_cursor
                return {
                    "items": items,
                    "deleted_ids": list(dict.fromkeys(deleted_ids)),
                    "revision": current_revision,
                    "next_cursor": str(next_cursor) if next_cursor else "",
                    "has_more": has_more,
                    "reset": False,
                    "reason": "",
                }

    def get_scoped_history_delta(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        revision: int,
        cursor: str | int | None = None,
        limit: int = 100,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            return {
                "items": [],
                "deleted_ids": [],
                "revision": 0,
                "next_cursor": "",
                "has_more": False,
                "reset": False,
                "reason": "",
            }
        with closing(conn):
            resolved_conversation_id = self._get_scoped_conversation_id(
                conn,
                conversation_id=conversation_id,
                bot_id=bot_id,
                user_id=user_id,
                agent_id=agent_id,
                working_dir=working_dir,
                session_epoch=session_epoch,
                native_provider=native_provider,
                native_provider_exclude=native_provider_exclude,
            )
        if resolved_conversation_id is None:
            return {
                "items": [],
                "deleted_ids": [],
                "revision": 0,
                "next_cursor": "",
                "has_more": False,
                "reset": False,
                "reason": "",
            }
        result = self.get_history_delta(
            resolved_conversation_id,
            revision=revision,
            cursor=cursor,
            limit=limit,
        )
        result["conversation_id"] = resolved_conversation_id
        return result

    def list_active_history(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        started_at = time.perf_counter()
        conn = self._connect(create=False)
        if conn is None:
            return []
        with closing(conn):
            with conn:
                resolved_conversation_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=conversation_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
        if resolved_conversation_id is None:
            return []
        items = self.list_messages(resolved_conversation_id, limit=max(1, limit))
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="list_active_history",
            bot_id=bot_id,
            agent=agent_id,
            conversation_id=resolved_conversation_id,
            limit=limit,
            result_count=len(items),
        )
        return items

    def export_conversation(
        self,
        *,
        conversation_id: str,
        bot_id: int,
        user_id: int,
        working_dir: str,
        agent_id: str = "main",
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> dict[str, Any] | None:
        """Every message of one scoped conversation, oldest first, without traces or trace statistics."""
        normalized_id = str(conversation_id or "").strip()
        if not normalized_id:
            return None
        conn = self._connect(create=False)
        if conn is None:
            return None
        with closing(conn):
            with conn:
                resolved_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=normalized_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=0,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
                if resolved_id is None:
                    return None
                conversation_row = conn.execute(
                    "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
                    (resolved_id,),
                ).fetchone()
                items = []
                for row in self._list_message_rows(conn, resolved_id):
                    # Empty trace statistics keep the per-row mapping from querying traces.
                    message = self._message_from_row(conn, row, {})
                    items.append({
                        **{
                            key: message[key]
                            for key in (
                                "id", "turn_id", "conversation_id", "role", "content", "translation",
                                "state", "created_at", "updated_at", "author",
                            )
                            if key in message
                        },
                        "meta": {"completion_state": message["meta"].get("completion_state")},
                    })
        return {
            "conversation": {
                "id": str(conversation_row["id"]),
                "title": str(conversation_row["title"] or ""),
                "created_at": str(conversation_row["created_at"] or ""),
                "updated_at": str(conversation_row["updated_at"] or ""),
            },
            "items": items,
        }

    def _count_history_conn(self, conn: sqlite3.Connection, conversation_id: str) -> int:
        row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM messages AS m
            JOIN turns AS t ON t.id = m.turn_id
            WHERE m.conversation_id = ?
              AND t.workspace_history_discarded_at IS NULL
            """,
            (conversation_id,),
        ).fetchone()
        return int(row["count"] if row is not None else 0)

    def count_history(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> int:
        started_at = time.perf_counter()
        conn = self._connect(create=False)
        if conn is None:
            return 0
        with closing(conn):
            with conn:
                resolved_conversation_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=conversation_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
                if resolved_conversation_id is None:
                    return 0
                count = self._count_history_conn(conn, resolved_conversation_id)
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="count_history",
            bot_id=bot_id,
            agent=agent_id,
            conversation_id=resolved_conversation_id,
            result_count=count,
        )
        return count

    def mark_stale_streaming_turns(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
        error_code: str = "stale_stream_recovered",
        fallback_content: str = "上次运行未正常结束，已停止显示正在输出。",
    ) -> int:
        started_at = time.perf_counter()
        conn = self._connect(create=False)
        if conn is None:
            return 0
        now = _utc_now()
        with closing(conn):
            with conn:
                resolved_conversation_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=conversation_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
                if resolved_conversation_id is None:
                    return 0
                rows = conn.execute(
                    """
                    SELECT
                        t.id AS turn_id,
                        t.assistant_message_id AS assistant_message_id,
                        m.content AS assistant_content
                    FROM turns AS t
                    JOIN messages AS m ON m.id = t.assistant_message_id
                    WHERE t.conversation_id = ? AND m.role = ? AND m.state = ?
                      AND NOT EXISTS (
                          SELECT 1 FROM voice_turns AS voice_turn WHERE voice_turn.turn_id = t.id
                      )
                    """,
                    (resolved_conversation_id, "assistant", "streaming"),
                ).fetchall()
                for row in rows:
                    content = str(row["assistant_content"] or "").strip() or fallback_content
                    conn.execute(
                        """
                        UPDATE messages
                        SET translation_json = CASE WHEN content = ? THEN translation_json END,
                            agent_input_text = CASE WHEN content = ? THEN agent_input_text END,
                            content = ?, state = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (content, content, content, "error", now, row["assistant_message_id"]),
                    )
                    conn.execute(
                        """
                        UPDATE turns
                        SET assistant_state = ?,
                            completion_state = ?,
                            completed_at = ?,
                            updated_at = ?,
                            error_code = ?,
                            error_message = ?
                        WHERE id = ?
                        """,
                        ("error", error_code, now, now, error_code, content, row["turn_id"]),
                    )
                self._record_message_changes(
                    conn,
                    resolved_conversation_id,
                    [str(row["assistant_message_id"]) for row in rows],
                    operation="upsert",
                    now=now,
                )
                row_count = len(rows)
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="mark_stale_streaming_turns",
            bot_id=bot_id,
            agent=agent_id,
            conversation_id=resolved_conversation_id,
            result_count=row_count,
        )
        return row_count

    def _get_running_reply_conn(
        self,
        conn: sqlite3.Connection,
        conversation_id: str,
    ) -> dict[str, Any] | None:
        row = conn.execute(
            """
            SELECT
                t.id AS turn_id,
                t.conversation_id AS conversation_id,
                t.user_message_id AS user_message_id,
                t.assistant_message_id AS assistant_message_id,
                assistant.content AS preview_text,
                assistant.created_at AS started_at,
                assistant.updated_at AS updated_at,
                user.content AS user_text
            FROM turns AS t
            JOIN messages AS assistant ON assistant.id = t.assistant_message_id
            JOIN messages AS user ON user.id = t.user_message_id
            WHERE t.conversation_id = ?
              AND t.completion_state = 'streaming'
              AND (
                  assistant.state = ?
                  OR EXISTS (
                      SELECT 1
                      FROM voice_turns AS voice_turn
                      WHERE voice_turn.turn_id = t.id AND voice_turn.state = 'active'
                  )
              )
            ORDER BY t.seq DESC
            LIMIT 1
            """,
            (conversation_id, "streaming"),
        ).fetchone()
        if row is None:
            return None
        result = {
            "turn_id": str(row["turn_id"] or ""),
            "conversation_id": str(row["conversation_id"] or ""),
            "user_message_id": str(row["user_message_id"] or ""),
            "assistant_message_id": str(row["assistant_message_id"] or ""),
            "user_text": row["user_text"] or "",
            "preview_text": row["preview_text"] or "",
            "started_at": row["started_at"],
            "updated_at": row["updated_at"] or row["started_at"],
        }
        voice_row = conn.execute(
            "SELECT * FROM voice_turns WHERE turn_id = ?",
            (str(row["turn_id"] or ""),),
        ).fetchone()
        if voice_row is not None:
            trace_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM trace_events WHERE turn_id = ?",
                    (str(row["turn_id"] or ""),),
                ).fetchone()["count"]
                or 0
            )
            result["voice"] = self._voice_meta_from_row(
                conn,
                voice_row,
                assistant_message_id=str(row["assistant_message_id"] or ""),
                trace_count=trace_count,
            )
        return result

    def get_running_reply(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> dict[str, Any] | None:
        started_at = time.perf_counter()
        conn = self._connect(create=False)
        if conn is None:
            return None
        with closing(conn):
            with conn:
                resolved_conversation_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=conversation_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
                if resolved_conversation_id is None:
                    return None
                result = self._get_running_reply_conn(conn, resolved_conversation_id)
        elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
        diag_log_slow(
            logger,
            "chat_store",
            elapsed_ms,
            op="get_running_reply",
            bot_id=bot_id,
            agent=agent_id,
            conversation_id=resolved_conversation_id,
            found=bool(result),
        )
        return result

    def get_running_reply_and_history_count(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> tuple[dict[str, Any] | None, int]:
        """Read the running reply and exact history count in one connection."""
        conn = self._connect(create=False)
        if conn is None:
            return None, 0
        with closing(conn):
            with conn:
                resolved_conversation_id = self._get_scoped_conversation_id(
                    conn,
                    conversation_id=conversation_id,
                    bot_id=bot_id,
                    user_id=user_id,
                    agent_id=agent_id,
                    working_dir=working_dir,
                    session_epoch=session_epoch,
                    native_provider=native_provider,
                    native_provider_exclude=native_provider_exclude,
                )
                if resolved_conversation_id is None:
                    return None, 0
                return (
                    self._get_running_reply_conn(conn, resolved_conversation_id),
                    self._count_history_conn(conn, resolved_conversation_id),
                )

    def append_user_message_to_turn(
        self,
        *,
        turn_id: str,
        conversation_id: str,
        bot_id: int,
        user_id: int,
        agent_id: str,
        working_dir: str,
        session_epoch: int,
        user_text: str,
        agent_input_text: str | None = None,
        translation: dict[str, Any] | None = None,
        actor: dict[str, Any] | None = None,
        request_id: str | None = None,
        local_message_id: str | None = None,
        message_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> dict[str, Any]:
        """Append one user message to a currently streaming, scoped turn."""
        normalized_turn_id = str(turn_id or "").strip()
        normalized_conversation_id = str(conversation_id or "").strip()
        if not normalized_turn_id or not normalized_conversation_id:
            raise KeyError(normalized_turn_id or normalized_conversation_id)
        now = _utc_now()
        normalized_request_id = str(request_id or "").strip() or None
        normalized_message_id = str(local_message_id or message_id or "").strip() or f"msg_{uuid.uuid4().hex}"
        actor_data = dict(actor or {})
        author_user_id = actor_data.get("user_id")
        try:
            normalized_author_user_id = int(author_user_id) if author_user_id is not None else None
        except (TypeError, ValueError):
            normalized_author_user_id = None
        author_account_id = str(actor_data.get("account_id") or "").strip() or None
        author_username = str(actor_data.get("username") or "").strip() or None
        translation_json = json.dumps(translation, ensure_ascii=False) if isinstance(translation, dict) else None
        normalized_agent_id = str(agent_id or "main").strip() or "main"
        with self._connect_for_write() as conn:
            scoped_conversation_id = self._get_scoped_conversation_id(
                conn,
                conversation_id=normalized_conversation_id,
                bot_id=bot_id,
                user_id=user_id,
                agent_id=normalized_agent_id,
                working_dir=working_dir,
                session_epoch=session_epoch,
                native_provider=native_provider,
                native_provider_exclude=native_provider_exclude,
            )
            if scoped_conversation_id != normalized_conversation_id:
                raise KeyError(normalized_conversation_id)
            row = conn.execute(
                """
                SELECT t.id, t.conversation_id, t.assistant_message_id
                FROM turns AS t
                JOIN messages AS assistant ON assistant.id = t.assistant_message_id
                WHERE t.id = ?
                  AND t.conversation_id = ?
                  AND t.completion_state = 'streaming'
                  AND assistant.state = 'streaming'
                """,
                (normalized_turn_id, normalized_conversation_id),
            ).fetchone()
            if row is None:
                raise ValueError("active turn is no longer available")
            existing = None
            if normalized_request_id:
                existing = conn.execute(
                    "SELECT id FROM messages WHERE turn_id = ? AND request_id = ? LIMIT 1",
                    (normalized_turn_id, normalized_request_id),
                ).fetchone()
            if existing is None and (local_message_id or message_id):
                existing = conn.execute(
                    "SELECT id FROM messages WHERE id = ? AND turn_id = ? LIMIT 1",
                    (normalized_message_id, normalized_turn_id),
                ).fetchone()
            if existing is not None:
                existing_message_id = str(existing["id"])
                return self.get_message(existing_message_id)
            revision = self._next_conversation_revision(conn, normalized_conversation_id)
            conn.execute(
                """
                INSERT INTO messages (
                    id,
                    conversation_id,
                    turn_id,
                    role,
                    content,
                    translation_json,
                    agent_input_text,
                    request_id,
                    content_format,
                    state,
                    updated_revision,
                    author_user_id,
                    author_account_id,
                    author_username,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, 'user', ?, ?, ?, ?, 'markdown', 'done', ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized_message_id,
                    normalized_conversation_id,
                    normalized_turn_id,
                    user_text,
                    translation_json,
                    agent_input_text,
                    normalized_request_id,
                    revision,
                    normalized_author_user_id,
                    author_account_id,
                    author_username,
                    now,
                    now,
                ),
            )
            self._record_message_changes(
                conn,
                normalized_conversation_id,
                [normalized_message_id],
                operation="upsert",
                revision=revision,
                now=now,
            )
            conn.execute(
                """
                UPDATE conversations
                SET last_message_preview = ?,
                    message_count = (SELECT COUNT(*) FROM messages WHERE conversation_id = ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    self._summarize_preview(user_text),
                    normalized_conversation_id,
                    now,
                    normalized_conversation_id,
                ),
            )
        return self.get_message(normalized_message_id)

    def find_voice_steer_request(
        self,
        turn_id: str,
        request_id: str,
    ) -> dict[str, Any] | None:
        normalized_turn_id = str(turn_id or "").strip()
        normalized_request_id = str(request_id or "").strip()
        if not normalized_turn_id or not normalized_request_id:
            return None
        conn = self._connect(create=False)
        if conn is None:
            return None
        with closing(conn):
            with conn:
                row = conn.execute(
                    """
                    SELECT id
                    FROM messages
                    WHERE turn_id = ? AND request_id = ? AND role = 'user'
                    ORDER BY created_at ASC, id ASC
                    LIMIT 1
                    """,
                    (normalized_turn_id, normalized_request_id),
                ).fetchone()
                message_id = str(row["id"]) if row is not None else ""
        return self.get_message(message_id) if message_id else None

    def _turn_count(self, conn: sqlite3.Connection, conversation_id: str) -> int:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM turns WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        return int(row["count"]) if row is not None else 0

    def _merge_conversation_metadata(
        self,
        conn: sqlite3.Connection,
        *,
        source: sqlite3.Row,
        target: sqlite3.Row,
        new_alias: str,
    ) -> None:
        conn.execute(
            """
            UPDATE conversations
            SET bot_alias = ?,
                cli_type = ?,
                status = ?,
                native_provider = ?,
                native_session_id = ?,
                native_session_meta_json = ?,
                created_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                new_alias,
                _row_text(target, "cli_type") or _row_text(source, "cli_type"),
                "active"
                if _row_text(target, "status") == "active" or _row_text(source, "status") == "active"
                else _row_text(target, "status") or _row_text(source, "status") or "active",
                _row_text(target, "native_provider") or _row_text(source, "native_provider") or None,
                _row_text(target, "native_session_id") or _row_text(source, "native_session_id") or None,
                _row_text(target, "native_session_meta_json") or _row_text(source, "native_session_meta_json") or None,
                min(_row_text(source, "created_at"), _row_text(target, "created_at")),
                max(_row_text(source, "updated_at"), _row_text(target, "updated_at")),
                str(target["id"]),
            ),
        )

    def _merge_conversation_into_target(
        self,
        conn: sqlite3.Connection,
        *,
        source: sqlite3.Row,
        target: sqlite3.Row,
        new_alias: str,
    ) -> None:
        source_id = str(source["id"])
        target_id = str(target["id"])
        source_turns = self._turn_count(conn, source_id)
        target_turns = self._turn_count(conn, target_id)
        prepend_source = _row_text(source, "created_at") <= _row_text(target, "created_at")

        if prepend_source:
            conn.execute(
                "UPDATE turns SET seq = seq + ? WHERE conversation_id = ?",
                (source_turns, target_id),
            )
            conn.execute(
                "UPDATE turns SET conversation_id = ? WHERE conversation_id = ?",
                (target_id, source_id),
            )
        else:
            conn.execute(
                "UPDATE turns SET conversation_id = ?, seq = seq + ? WHERE conversation_id = ?",
                (target_id, target_turns, source_id),
            )

        conn.execute(
            "UPDATE messages SET conversation_id = ? WHERE conversation_id = ?",
            (target_id, source_id),
        )
        self._merge_conversation_metadata(conn, source=source, target=target, new_alias=new_alias)
        conn.execute("DELETE FROM conversations WHERE id = ?", (source_id,))

    def rename_bot_identity(
        self, *, old_bot_id: int, new_bot_id: int, old_alias: str, new_alias: str, include_unlabeled_legacy: bool = True,
    ) -> int:
        conn = self._connect(create=False)
        if conn is None:
            return 0

        moved = 0
        with closing(conn):
            with conn:
                if old_bot_id == new_bot_id:
                    return conn.execute(
                        "UPDATE conversations SET bot_alias = ?, updated_at = ? WHERE bot_id = ? AND "
                        "(bot_alias = ? OR (? AND bot_alias = '' AND agent_id NOT GLOB '@ses_*'))",
                        (new_alias, _utc_now(), new_bot_id, old_alias, include_unlabeled_legacy),
                    ).rowcount

                # Named sessions have globally generated identities and can have
                # several conversations in the same epoch (including archived ones).
                moved = conn.execute(
                    "UPDATE conversations SET bot_id = ?, bot_alias = ? "
                    "WHERE bot_id = ? AND bot_alias = ? AND agent_id GLOB '@ses_*'",
                    (new_bot_id, new_alias, old_bot_id, old_alias),
                ).rowcount
                rows = conn.execute(
                    """
                    SELECT *
                    FROM conversations
                    WHERE bot_id = ? AND (bot_alias = ? OR (? AND bot_alias = '')) AND agent_id NOT GLOB '@ses_*'
                    ORDER BY created_at ASC, id ASC
                    """,
                    (old_bot_id, old_alias, include_unlabeled_legacy),
                ).fetchall()
                for source in rows:
                    target = conn.execute(
                        """
                        SELECT *
                        FROM conversations
                        WHERE bot_id = ? AND bot_alias = ? AND user_id = ? AND agent_id = ? AND working_dir = ? AND session_epoch = ?
                        """,
                        (
                            new_bot_id,
                            new_alias,
                            source["user_id"],
                            source["agent_id"],
                            source["working_dir"],
                            source["session_epoch"],
                        ),
                    ).fetchone()
                    if target is None:
                        conn.execute(
                            "UPDATE conversations SET bot_id = ?, bot_alias = ?, updated_at = ? WHERE id = ?",
                            (new_bot_id, new_alias, _utc_now(), str(source["id"])),
                        )
                    else:
                        self._merge_conversation_into_target(conn, source=source, target=target, new_alias=new_alias)
                    moved += 1
        return moved

    def delete_conversation(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        session_epoch: int,
        agent_id: str = "main",
        conversation_id: str | None = None,
    ) -> None:
        conn = self._connect(create=False)
        if conn is None:
            return
        with closing(conn):
            with conn:
                if conversation_id:
                    conn.execute(
                        "DELETE FROM conversations WHERE id = ? AND bot_id = ? AND user_id = ? "
                        "AND agent_id = ? AND working_dir = ?",
                        (conversation_id, bot_id, user_id, agent_id, working_dir),
                    )
                    return
                conn.execute(
                    """
                    DELETE FROM conversations
                    WHERE bot_id = ? AND user_id = ? AND agent_id = ? AND working_dir = ? AND session_epoch = ?
                    """,
                    (bot_id, user_id, str(agent_id or "main"), working_dir, session_epoch),
                )

    def delete_conversation_by_id(self, conversation_id: str) -> None:
        conn = self._connect(create=False)
        if conn is None:
            return
        with closing(conn):
            with conn:
                conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def archive_conversation_by_id(self, conversation_id: str) -> bool:
        normalized_id = str(conversation_id or "").strip()
        if not normalized_id:
            return False
        conn = self._connect(create=False)
        if conn is None:
            return False
        now = _utc_now()
        with closing(conn):
            with conn:
                result = conn.execute(
                    """
                    UPDATE conversations
                    SET archived_at = COALESCE(archived_at, ?),
                        status = 'archived',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, normalized_id),
                )
        return bool(result.rowcount)

    def archive_bot_conversations(
        self,
        *,
        bot_id: int,
        user_id: int,
        working_dir: str,
        include_archived: bool = False,
        agent_id: str | None = None,
        native_provider: str | None = None,
        native_provider_exclude: str | None = None,
    ) -> int:
        conn = self._connect(create=False)
        if conn is None:
            return 0
        now = _utc_now()
        archived_clause = "" if include_archived else "AND archived_at IS NULL"
        agent_clause = ""
        params: list[Any] = [now, "archived", now, bot_id, user_id, working_dir]
        normalized_agent_id = str(agent_id or "").strip()
        if normalized_agent_id:
            agent_clause = "AND agent_id = ?"
            params.append(normalized_agent_id)
        provider_clause, provider_params = self._provider_scope_clause(
            native_provider=native_provider,
            native_provider_exclude=native_provider_exclude,
        )
        params.extend(provider_params)
        with closing(conn):
            with conn:
                result = conn.execute(
                    f"""
                    UPDATE conversations
                    SET archived_at = COALESCE(archived_at, ?),
                        status = ?,
                        updated_at = ?
                    WHERE bot_id = ? AND user_id = ? AND working_dir = ?
                    {agent_clause}
                    {archived_clause}
                    {provider_clause}
                    """,
                    params,
                )
                return int(result.rowcount or 0)

    def delete_bot_history(self, *, bot_id: int, bot_alias: str = "") -> int:
        conn = self._connect(create=False)
        if conn is None:
            return 0
        with closing(conn):
            with conn:
                result = conn.execute(
                    "DELETE FROM conversations WHERE bot_id = ? AND (agent_id NOT GLOB '@ses_*' OR bot_alias = ?)",
                    (bot_id, bot_alias),
                )
                return int(result.rowcount or 0)

    def get_message_trace(self, message_id: str, *, compact: bool = False) -> dict[str, Any]:
        """Return the turn's normalized trace; ``compact`` caps large summaries and payloads."""
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(message_id)
        with closing(conn), conn:
            for backfill in (False, True):
                conn.execute("BEGIN IMMEDIATE" if backfill else "BEGIN")
                row = conn.execute(
                    """
                    SELECT m.turn_id, m.content
                    FROM messages AS m
                    JOIN turns AS t ON t.id = m.turn_id
                    WHERE m.id = ? AND t.workspace_history_discarded_at IS NULL
                    """,
                    (message_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(message_id)
                turn_id = str(row["turn_id"])
                if compact:
                    result = trace_previews.read_turn(conn, turn_id, backfill=backfill)
                    if result is None:
                        # Drop this snapshot and re-read both the final answer and events after any concurrent writer.
                        conn.rollback()
                        continue
                    events, scores = result
                else:
                    rows = conn.execute(f"""
                        SELECT {trace_previews.BODY_COLUMNS} FROM trace_events
                        WHERE turn_id=? ORDER BY ordinal, created_at, id
                        """, (turn_id,))
                    events = [trace_previews.full_event(event, conn) for event in rows]
                    scores = None
                trace = _prune_redundant_final_trace(_normalize_trace_events(events, scores), str(row["content"] or ""))
                return {"message_id": message_id, **_trace_counts(trace), "trace": trace}

    def get_message_trace_event(
        self,
        message_id: str,
        *,
        owner: tuple[int, int, str] | None = None,
        accept_provider: Callable[[str], bool] | None = None,
        event_id: str = "",
        kind: str = "",
        call_id: str = "",
    ) -> dict[str, Any]:
        """Return one full trace event of the message's turn.

        The event is addressed by its row ``id`` or, for tool events that were
        streamed before they had one, by ``kind`` and ``call_id``. Rows that share
        a tool ``call_id`` are one entry in the transcript, so they resolve to the
        version it displays: the ranked result for tool results (as the normalized
        trace does), otherwise the richest row.
        """
        normalized_event_id = str(event_id or "").strip()
        normalized_kind = str(kind or "").strip()
        normalized_call_id = str(call_id or "").strip()
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(message_id)
        with closing(conn), conn:
            owner_clause = "AND c.bot_id = ? AND c.user_id = ? AND c.agent_id = ?" if owner else ""
            # The winning row and its body are read from one SQLite snapshot. Only
            # a group of duplicate legacy rows can require a second, writable snapshot.
            for backfill in (False, True):
                conn.execute("BEGIN IMMEDIATE" if backfill else "BEGIN")
                row = conn.execute(
                    f"""
                    SELECT m.turn_id, t.native_provider
                    FROM messages AS m
                    JOIN turns AS t ON t.id = m.turn_id
                    JOIN conversations AS c ON c.id = m.conversation_id
                    WHERE m.id = ? AND t.workspace_history_discarded_at IS NULL {owner_clause}
                    """, (message_id, *(owner or ())),
                ).fetchone()
                if row is None or (accept_provider is not None and not accept_provider(row["native_provider"] or "")):
                    raise KeyError(message_id)
                if not normalized_event_id and not normalized_call_id:
                    raise KeyError(message_id)
                event = trace_previews.detail(conn, row["turn_id"], normalized_event_id, normalized_kind,
                                              normalized_call_id, backfill=backfill)
                if event is not None:
                    break
                conn.rollback()
            assert event is not None
            event.pop("ordinal")
            if event["kind"] == "tool_call" and str(event.get("raw_type") or "") in PROCESS_TRACE_RAW_TYPES:
                event["kind"] = "event"
            return {"message_id": message_id, "native_provider": str(row["native_provider"] or ""), "event": event}

    def get_trace_recovery_context(
        self, message_id: str, *, owner: tuple[int, int, str] | None = None,
        accept_provider: Callable[[str], bool] | None = None,
    ) -> dict[str, Any]:
        conn = self._connect(create=False)
        if conn is None:
            raise KeyError(message_id)
        with closing(conn):
            with conn:
                owner_clause = (
                    "AND conversation.bot_id = ? AND conversation.user_id = ? AND conversation.agent_id = ?"
                    if owner else ""
                )
                row = conn.execute(
                    f"""
                    SELECT
                        assistant.id AS message_id,
                        assistant.turn_id AS turn_id,
                        assistant.conversation_id AS conversation_id,
                        assistant.role AS role,
                        assistant.content AS assistant_text,
                        COALESCE(user.agent_input_text, user.content) AS user_text,
                        conversation.working_dir AS working_dir,
                        turn.native_provider AS native_provider,
                        turn.native_session_id AS native_session_id,
                        turn.completion_state AS completion_state,
                        turn.trace_recovery_attempted_at AS trace_recovery_attempted_at,
                        turn.trace_recovery_status AS trace_recovery_status,
                        voice_turn.turn_id AS voice_turn_id
                    FROM messages AS assistant
                    JOIN turns AS turn ON turn.id = assistant.turn_id
                    JOIN conversations AS conversation ON conversation.id = assistant.conversation_id
                    JOIN messages AS user ON user.id = turn.user_message_id
                    LEFT JOIN voice_turns AS voice_turn ON voice_turn.turn_id = turn.id
                    WHERE assistant.id = ?
                      AND turn.workspace_history_discarded_at IS NULL {owner_clause}
                    """,
                    (message_id, *(owner or ())),
                ).fetchone()
                if row is None or (accept_provider is not None and not accept_provider(row["native_provider"] or "")):
                    raise KeyError(message_id)
                trace_stats = self._load_trace_stats(
                    conn,
                    [str(row["turn_id"])],
                    {str(row["turn_id"]): str(row["assistant_text"] or "")},
                ).get(str(row["turn_id"]), {})
                return {
                    "message_id": str(row["message_id"]),
                    "turn_id": str(row["turn_id"]),
                    "conversation_id": str(row["conversation_id"]),
                    "role": str(row["role"] or ""),
                    "assistant_text": str(row["assistant_text"] or ""),
                    "user_text": str(row["user_text"] or ""),
                    "working_dir": str(row["working_dir"] or ""),
                    "native_provider": str(row["native_provider"] or ""),
                    "native_session_id": str(row["native_session_id"] or ""),
                    "completion_state": str(row["completion_state"] or ""),
                    "trace_recovery_attempted_at": str(row["trace_recovery_attempted_at"] or ""),
                    "trace_recovery_status": str(row["trace_recovery_status"] or ""),
                    "is_voice": row["voice_turn_id"] is not None,
                    "trace_count": int(trace_stats.get("trace_count", 0) or 0),
                    "tool_call_count": int(trace_stats.get("tool_call_count", 0) or 0),
                    "process_count": int(trace_stats.get("process_count", 0) or 0),
                }
