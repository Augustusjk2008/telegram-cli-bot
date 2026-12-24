"""What every busy agent is doing right now, for all Bots of one account.

Open pages poll this every few seconds, so an answer costs little and changes nothing:
the running turns come from the sessions in memory, and SQLite is opened read-only for
those turns alone. Only stored previews are read (``trace_event_previews``), never event
bodies; an event whose preview is not built yet is reported by its metadata.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Iterable, Set
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from bot.chat_identity import chat_session_user_id
from bot.manager import MultiBotManager
from bot.models import BotProfile, UserSession
from bot.sessions import sessions, sessions_lock
from bot.web import api_service, trace_previews
from bot.web.api_common import WebApiError, resolve_session_bot_id
from bot.web.auth_store import CAP_VIEW_BOT_STATUS, CAP_VIEW_CHAT_TRACE
from bot.web.chat_store import ChatStore, _normalize_trace_events, _parse_json_dict, is_cli_history_provider
from bot.web.trace_compaction import _preview, estimate_json_chars

logger = logging.getLogger(__name__)

CHAT_TRACE_EVENTS = 24
AGENT_TRACE_EVENTS = 12
ENDED_TASK_SECONDS = 60
_PENDING = frozenset({"queued", "running"})
# WAL readers do not wait for writers; anything else must not hold up the poll.
_BUSY_TIMEOUT_SECONDS = 0.25

# ------------------------------------------------------------------------------ small events

SUMMARY_CHARS = 600
_EVENT_BYTES = 1700
# A call names the step, so its payload keeps more room beside a long summary than a result.
_MIN_CALL_BYTES = 900
_MIN_PAYLOAD_BYTES = 400
_TEXT_LIMITS = (600, 200, 60, 0)
_PATH_KEYS = frozenset({
    "file_path", "filePath", "path", "TargetFile", "AbsolutePath", "notebook_path", "move_path",
})
_PATH_CHARS = 400
_PATCH_START = "*** Begin Patch"


def _json_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))


def _cut_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    start = text.find(_PATCH_START)
    if start >= 0:
        # The files of a patch matter, its lines do not.
        headers = [line for line in text[start:].split("\n") if line.startswith("*** ")]
        if len(headers) > 1:
            return text[max(0, start - 200):start] + "\n".join(headers)
    return text[:limit]


def _cut(value: Any, limit: int, key: str = "") -> Any:
    if isinstance(value, str):
        return _cut_text(value, max(limit, _PATH_CHARS) if key in _PATH_KEYS else limit)
    if isinstance(value, dict):
        return {name: _cut(child, limit, str(name)) for name, child in value.items()}
    if isinstance(value, list):
        return [_cut(child, limit) for child in value]
    return value


def _small_payload(payload: Any, budget: int) -> Any:
    """Shorten texts evenly, so that short fields after a long one (a path, an exit code) stay."""
    if _json_bytes(payload) <= budget:
        return payload
    for limit in _TEXT_LIMITS:
        cut = _cut(payload, limit)
        if _json_bytes(cut) <= budget:
            return cut
    return _preview(payload, [budget // 2], 0)


def _with_all_files(payload: Any, summary: str, summary_cut: bool) -> Any:
    """Restore the files that a long first diff pushed out of a preview; the summary lists them all."""
    changes = payload.get("changes") if isinstance(payload, dict) else None
    if not isinstance(changes, list):
        return payload
    paths = summary.split(", ")
    if summary_cut:
        paths.pop()
    known = [str(change.get("path") or "") for change in changes if isinstance(change, dict)]
    if len(known) != len(changes) or paths[:len(known)] != known:
        return payload
    return {**payload, "changes": [*changes, *({"path": path} for path in paths[len(known):])]}


def small_event(event: dict[str, Any]) -> dict[str, Any]:
    """The event in about 2 KB, with what identifies the step kept."""
    summary, payload = event["summary"], event["payload"]
    result = {**event, "summary": summary[:SUMMARY_CHARS]}
    if len(summary) > SUMMARY_CHARS:
        result.setdefault("summary_chars", len(summary))
        result["content_truncated"] = True
    if payload is None:
        return result
    if event["raw_type"] == "file_change" and "payload_chars" in event:
        payload = _with_all_files(payload, summary, "summary_chars" in event)
    is_call = event["kind"] == "tool_call"
    room = _EVENT_BYTES - _json_bytes(result["summary"])
    result["payload"] = _small_payload(payload, max(room, _MIN_CALL_BYTES if is_call else _MIN_PAYLOAD_BYTES))
    if result["payload"] is not payload:
        result.setdefault("payload_chars", estimate_json_chars(payload))
        result["content_truncated"] = True
    return result


# ------------------------------------------------------------------------------ SQLite, read-only


@dataclass(frozen=True)
class _Turn:
    """Where the running turn of one session is stored, copied from the session."""

    working_dir: str
    bot_id: int
    user_id: int
    scope: str
    conversation_id: str
    # The turn of the current execution; empty until it is stored.
    turn_id: str
    # No execution is registered: the conversation's newest turn is the only candidate.
    newest: bool
    endless: bool
    with_trace: bool
    limit: int = CHAT_TRACE_EVENTS
    parent_conversation_id: str = ""


@dataclass
class _Reading:
    turn_id: str = ""
    assistant_message_id: str = ""
    started_at: str = ""
    trace_count: int = 0
    trace: list[dict[str, Any]] = field(default_factory=list)
    context_usage: dict[str, Any] | None = None


# Columns after payload_json would make SQLite walk the whole body, so created_at comes from
# the covering index; the other columns lie in front of it.
_TAIL_SQL = """
    SELECT e.id, e.ordinal, e.kind, e.raw_type, e.title, e.tool_name, e.call_id,
           (SELECT i.created_at FROM trace_events AS i INDEXED BY idx_trace_events_turn_kind_call
            WHERE i.turn_id = e.turn_id AND i.kind = e.kind AND i.call_id IS e.call_id
              AND i.ordinal = e.ordinal) AS created_at,
           p.version, p.summary, p.payload_json, p.summary_chars, p.payload_chars,
           p.priority, p.weight, p.message_id
    FROM trace_events AS e INDEXED BY idx_trace_events_turn_ordinal
    LEFT JOIN trace_event_previews AS p ON p.event_id = e.id AND p.version = ?
    WHERE e.turn_id = ? ORDER BY e.ordinal DESC LIMIT ?
"""
_TAIL_WITHOUT_PREVIEWS_SQL = """
    SELECT id, ordinal, kind, raw_type, title, tool_name, call_id, created_at, NULL AS version
    FROM trace_events WHERE turn_id = ? ORDER BY ordinal DESC LIMIT ?
"""


def _event(row: sqlite3.Row) -> dict[str, Any]:
    event = {name: str(row[name] or "") for name in ("id", "kind", "raw_type", "title", "tool_name", "call_id")}
    event.update(ordinal=int(row["ordinal"]), summary="", payload=None, created_at=str(row["created_at"] or ""))
    if row["version"] is None:
        # The full event can still be read on demand.
        event["content_truncated"] = True
        return event
    event["summary"] = str(row["summary"] or "")
    try:
        event["payload"] = json.loads(row["payload_json"]) if row["payload_json"] else None
    except (TypeError, ValueError):
        event["content_truncated"] = True
    for name in ("summary_chars", "payload_chars"):
        if row[name] is not None:
            event[name] = row[name]
            event["content_truncated"] = True
    return event


def _read_tail(conn: sqlite3.Connection, turn_id: str, limit: int) -> list[dict[str, Any]]:
    try:
        rows = conn.execute(_TAIL_SQL, (trace_previews.VERSION, turn_id, limit)).fetchall()
    except sqlite3.OperationalError:
        # A store from before the previews.
        rows = conn.execute(_TAIL_WITHOUT_PREVIEWS_SQL, (turn_id, limit)).fetchall()
    events = [_event(row) for row in reversed(rows)]
    scores = {
        row["id"]: trace_previews.Selection()
        if row["version"] is None
        else trace_previews.Selection(row["priority"], row["weight"], row["message_id"])
        for row in rows
    }
    # Same kinds and duplicates as in the transcript, but with the stored position: numbering
    # the tail from 1 would give an event a new ordinal on every poll.
    ordinals = {event["id"]: event["ordinal"] for event in events}
    trace = [{**event, "ordinal": ordinals[event["id"]]} for event in _normalize_trace_events(events, scores)]
    return [small_event(event) for event in sorted(trace, key=lambda event: event["ordinal"])]


def _read_turn(conn: sqlite3.Connection, turn: _Turn, reading: _Reading) -> None:
    conversation = conn.execute(
        "SELECT * FROM conversations WHERE id = ? AND bot_id = ? AND user_id = ? AND agent_id = ?",
        (turn.conversation_id, turn.bot_id, turn.user_id, turn.scope),
    ).fetchone()
    if conversation is None or not is_cli_history_provider(conversation["native_provider"]):
        return
    if turn.parent_conversation_id and conversation["cluster_parent_conversation_id"] != turn.parent_conversation_id:
        return
    columns = "SELECT id, assistant_message_id, started_at, completion_state FROM turns"
    row = None
    if turn.turn_id:
        row = conn.execute(
            f"{columns} WHERE id = ? AND conversation_id = ? AND workspace_history_discarded_at IS NULL",
            (turn.turn_id, turn.conversation_id),
        ).fetchone()
    elif turn.newest:
        row = conn.execute(
            f"{columns} WHERE conversation_id = ? AND workspace_history_discarded_at IS NULL "
            "ORDER BY seq DESC LIMIT 1",
            (turn.conversation_id,),
        ).fetchone()
    # An endless run keeps one turn, which is not streaming while the next attempt waits.
    if row is not None and (row["completion_state"] == "streaming" or turn.endless):
        reading.turn_id = str(row["id"])
        reading.assistant_message_id = str(row["assistant_message_id"] or "")
        reading.started_at = str(row["started_at"] or "")
    if not turn.with_trace:
        return
    try:
        usage = conn.execute(
            "SELECT context_usage_json FROM turns WHERE conversation_id = ? AND context_usage_json IS NOT NULL "
            "AND workspace_history_discarded_at IS NULL ORDER BY seq DESC LIMIT 1",
            (turn.conversation_id,),
        ).fetchone()
        reading.context_usage = _parse_json_dict(usage[0]) or None if usage else None
    except sqlite3.OperationalError:
        logger.debug("读取上下文用量失败 conversation=%s", turn.conversation_id, exc_info=True)
    if reading.turn_id:
        reading.trace = _read_tail(conn, reading.turn_id, turn.limit)
        reading.trace_count = conn.execute(
            "SELECT COUNT(*) FROM trace_events WHERE turn_id = ?", (reading.turn_id,),
        ).fetchone()[0]


def _read_turns(turns: Iterable[_Turn]) -> dict[_Turn, _Reading]:
    """Read running turns, with one connection and one snapshot per workspace.

    What cannot be read (missing, old, locked or damaged stores) stays empty: the page still
    shows who is busy.
    """
    readings: dict[_Turn, _Reading] = {}
    by_workspace: dict[str, list[_Turn]] = {}
    for turn in turns:
        readings[turn] = _Reading()
        if turn.conversation_id:
            by_workspace.setdefault(turn.working_dir, []).append(turn)
    for working_dir, items in by_workspace.items():
        try:
            db_path = ChatStore(Path(working_dir)).db_path
            if not db_path.is_file():
                continue
            # ChatStore's own connections may create or migrate the schema.
            with closing(sqlite3.connect(
                f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=_BUSY_TIMEOUT_SECONDS, isolation_level=None,
            )) as conn:
                conn.row_factory = sqlite3.Row
                conn.execute("BEGIN")
                for turn in items:
                    try:
                        _read_turn(conn, turn, readings[turn])
                    except Exception:
                        logger.debug("读取运行中的步骤失败 conversation=%s", turn.conversation_id, exc_info=True)
        except (OSError, sqlite3.Error):
            logger.debug("打开聊天数据库失败 workspace=%s", working_dir, exc_info=True)
    return readings


# ------------------------------------------------------------------------------ who is busy


def _busy_sessions() -> dict[tuple[int, str], dict[str, UserSession]]:
    """Running sessions in memory by Bot and storage scope; idle chats are never opened from disk."""
    shared_user = chat_session_user_id()
    busy: dict[tuple[int, str], dict[str, UserSession]] = {}
    with sessions_lock:
        for (bot_id, user_id, scope), session in sessions.items():
            if user_id == shared_user and (session.is_processing or session.endless_mode):
                busy.setdefault((bot_id, session.bot_alias), {})[scope] = session
    return busy


def _running_turn(session: UserSession, **scope: Any) -> _Turn | None:
    with session._lock:
        if not (session.is_processing or session.endless_mode):
            return None
        return _Turn(
            working_dir=str(session.working_dir),
            bot_id=session.bot_id,
            user_id=chat_session_user_id(session.user_id),
            scope=session.storage_scope,
            conversation_id=str(session.active_conversation_id or "").strip(),
            turn_id=str(session._execution_turn_id or "") if session._execution_id else "",
            newest=not session._execution_id,
            endless=bool(session.endless_mode),
            **scope,
        )


def _waiting_approval(profile: BotProfile, session: UserSession) -> bool:
    cli_type = session.selected_cli_type or profile.cli_type
    runtime = api_service._control_runtime(SimpleNamespace(cli_type=cli_type), session)
    return bool(getattr(getattr(runtime, "state", None), "pending_permission_ids", None))


def _listed(task: Any, ended_after: datetime) -> bool:
    if task.status in _PENDING:
        return True
    try:
        return datetime.fromisoformat(task.completed_at).astimezone() >= ended_after
    except ValueError:
        return False


def _bot_activity(
    profile: BotProfile, busy: dict[str, UserSession], tasks: list[tuple[Any, Any]], capabilities: Set[str],
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], _Turn]]]:
    """The Bot's item without stored data, and the turns that complete its entries."""
    turns: list[tuple[dict[str, Any], _Turn]] = []
    with_trace = CAP_VIEW_CHAT_TRACE in capabilities
    chats = []
    # Slot sessions show through their tasks, as in ``busy_chat_sessions``.
    leaders = [session for scope, session in busy.items() if scope == "main"]
    if CAP_VIEW_BOT_STATUS in capabilities:
        leaders += [session for session in busy.values() if session.web_session_id]
    else:
        # Without it the Bot list hides named chats, their IDs included (``busy_chat_sessions``).
        tasks = [(run, task) for run, task in tasks if not run.parent_session_id]
    for session in leaders:
        turn = _running_turn(session, with_trace=with_trace)
        if turn is None:
            continue
        entry = {
            "id": session.web_session_id or "main",
            "title": session.web_session_title if session.web_session_id else "主 Agent",
            "cli_type": session.selected_cli_type or profile.cli_type,
            "turn_id": "",
            "assistant_message_id": "",
            "started_at": "",
            "trace_count": 0,
            "trace": [],
            "context_usage": None,
            "waiting_approval": _waiting_approval(profile, session),
        }
        chats.append(entry)
        turns.append((entry, turn))
    agents = []
    names = {agent.id: agent.name for agent in profile.normalized_agents()} if tasks else {}
    for run, task in sorted(tasks, key=lambda item: item[1].created_at):
        entry = {
            "id": task.agent_id,
            "name": task.role_name or names.get(task.agent_id) or task.agent_id,
            "chat_id": run.parent_session_id or "main",
            "task_id": task.task_id,
            "status": task.status,
            "model_tier": task.model_tier,
            "cli_type": task.execution.cli_type if task.execution is not None else "",
            "created_at": task.created_at,
            "started_at": task.started_at,
            "completed_at": task.completed_at,
            "trace_count": 0,
            "trace": [],
        }
        agents.append(entry)
        # The slot's session runs one task at a time, and holds that task's conversation meanwhile.
        slot = busy.get(task.agent_id) if task.status == "running" else None
        turn = _running_turn(
            slot, with_trace=with_trace, limit=AGENT_TRACE_EVENTS, parent_conversation_id=run.main_conversation_id,
        ) if slot is not None else None
        if turn is not None:
            turns.append((entry, turn))
    return {"alias": profile.alias, "chats": chats, "agents": agents}, turns


def read_activity(
    manager: MultiBotManager, capabilities_for: Callable[[str], Set[str] | None],
) -> dict[str, Any]:
    """The activity of every busy Bot. Blocking: call it in a worker thread.

    ``capabilities_for`` gives the account's capabilities on a Bot, or ``None`` when the
    account does not see it. It is asked for busy Bots only.
    """
    now = datetime.now(timezone.utc)
    main = manager.main_profile
    managed = dict(manager.managed_profiles)
    busy = _busy_sessions()
    tasks: dict[str, list[tuple[Any, Any]]] = {}
    ended_after = now - timedelta(seconds=ENDED_TASK_SECONDS)
    for run, task in api_service._CLUSTER_RUNTIME.tasks_snapshot(chat_session_user_id()):
        if _listed(task, ended_after):
            tasks.setdefault(run.bot_alias, []).append((run, task))

    items, turns = [], []
    for profile in [main, *(managed[alias] for alias in sorted(managed) if alias != main.alias)]:
        bot_sessions = busy.get((resolve_session_bot_id(manager, profile.alias), profile.alias), {})
        bot_tasks = tasks.get(profile.alias, [])
        if not bot_sessions and not bot_tasks:
            continue
        try:
            capabilities = capabilities_for(profile.alias)
        except WebApiError:
            # The Bot is being renamed.
            continue
        if capabilities is None:
            continue
        item, bot_turns = _bot_activity(profile, bot_sessions, bot_tasks, capabilities)
        if not item["chats"] and not item["agents"]:
            continue
        items.append(item)
        turns.extend(bot_turns)

    readings = _read_turns(turn for _entry, turn in turns)
    for entry, turn in turns:
        reading = readings[turn]
        entry["trace_count"], entry["trace"] = reading.trace_count, reading.trace
        if "turn_id" in entry:
            entry["turn_id"] = reading.turn_id
            entry["assistant_message_id"] = reading.assistant_message_id
            entry["started_at"] = reading.started_at
            entry["context_usage"] = reading.context_usage
    return {"now": now.isoformat(), "items": items}
