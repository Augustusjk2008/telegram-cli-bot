"""Host-side queue for the next message of a shared Web chat session.

A Web message sent while its session is busy waits on the session itself
(``UserSession.queued_chat_message``) instead of in one browser tab. The entry is
saved with the session snapshot, and the installed :class:`ChatQueueDispatcher`
starts it as an ordinary turn once the session is idle and the Bot has a free chat
slot, so delivery no longer depends on an open page. Pages only show the entry and
let an account cancel it back into its composer or retry a failed one.

A session holds one entry. Later sends from the same account append to it, as the
Web composer always did; another account waits until it is sent or cancelled. The
entry is bound to the conversation that was active when it was queued: when another
conversation is active by the time it could start, it is marked failed rather than
sent there. Admission refusals (busy session, full Bot, update hand-off) keep it
queued and are retried; any other failure before the turn starts marks it failed.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Awaitable, Callable, Mapping

from bot.web.api_common import WebApiError
from bot.web.chat_sync_events import CHAT_SYNC_REASON_CONVERSATION, publish_chat_sync

logger = logging.getLogger(__name__)

QUEUE_STATUS_QUEUED = "queued"
QUEUE_STATUS_FAILED = "failed"
QUEUE_TASK_MODES = frozenset({"standard", "plan"})
QUEUE_TEXT_MAX_CHARS = 200_000
QUEUE_MAX_ATTACHMENTS = 50
# Releases of the session or of a Bot slot start a waiting entry at once; the timer
# only covers paths that free a session without announcing it.
QUEUE_RETRY_SECONDS = 15.0
# Refusals before a turn exists. The message stays unsent and queued until they pass.
QUEUE_ADMISSION_RETRY_CODES = frozenset({
    "session_busy",
    "bot_chat_capacity",
    "chat_catalog_busy",
    "conversation_switch_blocked",
    "update_restarting",
    "voice_connection_active",
    "bot_rename_pending",
})

Authorize = Callable[[Any, dict[str, Any]], Awaitable[Any]]
StartStream = Callable[[Any, dict[str, Any], Any], Awaitable[AsyncIterator[dict[str, Any]]]]
EventObserver = Callable[[Any, Any, dict[str, Any]], None]

_RUN_DONE = "done"
_RUN_RETRY = "retry"
_RUN_AGAIN = "again"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_ms() -> int:
    return int(time.time() * 1000)


def _string(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _attachment(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    filename = _string(raw.get("filename")).strip()
    saved_path = _string(raw.get("saved_path", raw.get("savedPath"))).strip()
    size = raw.get("size")
    if not filename or not saved_path or type(size) is not int or size < 0:
        return None
    attachment_id = _string(raw.get("id")).strip()[:128] or uuid.uuid4().hex
    return {"id": attachment_id, "filename": filename, "saved_path": saved_path, "size": size}


def compose_queued_message(entry: Mapping[str, Any]) -> str:
    """The text the agent receives, built like the Web composer's own sends."""
    text = _string(entry.get("text")).strip()
    block = "\n".join(f"Attachment path: {item['saved_path']}" for item in entry.get("attachments") or [])
    if text and block:
        return f"{text}\n\n{block}"
    return text or block


def _check_size(text: str, attachments: list[dict[str, Any]]) -> None:
    if len(text) > QUEUE_TEXT_MAX_CHARS or len(attachments) > QUEUE_MAX_ATTACHMENTS:
        raise WebApiError(
            400, "chat_queue_too_large",
            f"排队消息不能超过 {QUEUE_TEXT_MAX_CHARS} 字或 {QUEUE_MAX_ATTACHMENTS} 个附件",
        )


def normalize_queue_input(text: Any, attachments: Any, task_mode: Any) -> dict[str, Any]:
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise WebApiError(400, "invalid_message", "消息必须是字符串")
    if attachments is None:
        attachments = []
    if not isinstance(attachments, list):
        raise WebApiError(400, "invalid_attachments", "附件信息无效")
    normalized: list[dict[str, Any]] = []
    for raw in attachments:
        item = _attachment(raw)
        if item is None:
            raise WebApiError(400, "invalid_attachments", "附件信息无效")
        normalized.append(item)
    if task_mode is not None and not isinstance(task_mode, str):
        raise WebApiError(400, "invalid_task_mode", "任务模式无效")
    mode = (task_mode or "").strip().lower()
    if mode and mode not in QUEUE_TASK_MODES:
        raise WebApiError(400, "invalid_task_mode", "任务模式无效")
    item = {"text": text.strip(), "attachments": normalized, "task_mode": mode}
    if not compose_queued_message(item):
        raise WebApiError(400, "empty_message", "消息不能为空")
    _check_size(item["text"], normalized)
    return item


def _author(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    account_id = _string(raw.get("account_id")).strip()
    if not account_id:
        return None
    user_id = raw.get("user_id")
    return {
        "user_id": user_id if type(user_id) is int else 0,
        "account_id": account_id,
        "username": _string(raw.get("username")),
        "role": _string(raw.get("role")) or "member",
        "is_local_admin": raw.get("is_local_admin") is True,
    }


def restore_queued_chat_message(raw: Any) -> dict[str, Any] | None:
    """Validate an entry read back from a session snapshot; drop anything malformed."""
    if not isinstance(raw, Mapping):
        return None
    entry_id = _string(raw.get("id")).strip()
    author = _author(raw.get("author"))
    if not entry_id or author is None:
        return None
    raw_attachments = raw.get("attachments")
    attachments = [
        item for item in (_attachment(value) for value in raw_attachments) if item is not None
    ] if isinstance(raw_attachments, list) else []
    status = raw.get("status") if raw.get("status") in {QUEUE_STATUS_QUEUED, QUEUE_STATUS_FAILED} else QUEUE_STATUS_QUEUED
    task_mode = _string(raw.get("task_mode")).strip().lower()
    entry = {
        "id": entry_id,
        "text": _string(raw.get("text")),
        "attachments": attachments,
        "task_mode": task_mode if task_mode in QUEUE_TASK_MODES else "standard",
        "conversation_id": _string(raw.get("conversation_id")),
        "status": status,
        "error_code": _string(raw.get("error_code")) if status == QUEUE_STATUS_FAILED else "",
        "error_message": _string(raw.get("error_message")) if status == QUEUE_STATUS_FAILED else "",
        "created_at": _string(raw.get("created_at")),
        "updated_at": _string(raw.get("updated_at")),
        "author": author,
    }
    return entry if compose_queued_message(entry) else None


def _public_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "text": entry["text"],
        "attachments": [dict(item) for item in entry["attachments"]],
        "task_mode": entry["task_mode"] or "standard",
        "status": entry["status"],
        "error_code": entry.get("error_code") or "",
        "error_message": entry.get("error_message") or "",
        "created_at": entry.get("created_at") or "",
        "updated_at": entry.get("updated_at") or "",
        "author_name": entry["author"].get("username") or "",
    }


def queue_state(session: Any) -> dict[str, Any]:
    """The entry as pages see it. A higher revision always describes a later state."""
    with session._lock:
        if not session.queued_chat_revision:
            # Wall-clock based, so a client still holding a revision from before a host
            # restart accepts what this process reports.
            session.queued_chat_revision = _now_ms()
        entry = session.queued_chat_message
        return {
            "revision": session.queued_chat_revision,
            "message": _public_entry(entry) if entry else None,
        }


def _bump_locked(session: Any) -> None:
    session.queued_chat_revision = max(int(session.queued_chat_revision or 0) + 1, _now_ms())


def _publish_change(session: Any) -> None:
    try:
        session.persist()
    except Exception:
        logger.warning("排队消息持久化失败 alias=%s scope=%s", session.bot_alias, session.storage_scope, exc_info=True)
    publish_chat_sync(session.bot_alias, "main", CHAT_SYNC_REASON_CONVERSATION)


def _merge(current: Mapping[str, Any], later: Mapping[str, Any], now: str) -> dict[str, Any]:
    text = "\n\n".join(part for part in (current["text"].strip(), later["text"].strip()) if part)
    known = {item["id"] for item in current["attachments"]}
    attachments = [*current["attachments"], *(item for item in later["attachments"] if item["id"] not in known)]
    return {
        **current,
        "text": text,
        "attachments": attachments,
        "task_mode": later["task_mode"] or current["task_mode"],
        "updated_at": now,
    }


def _session_busy(session: Any) -> bool:
    return bool(
        session.is_processing
        or getattr(session, "endless_mode", False)
        or session._lifecycle_operation
        or session._execution_id
        or session._control_stop_task is not None
    )


def _waiting(session: Any) -> bool:
    entry = getattr(session, "queued_chat_message", None)
    return bool(entry) and entry.get("status") == QUEUE_STATUS_QUEUED


def _conversation_moved(session: Any, entry: Mapping[str, Any]) -> bool:
    # An entry queued before the chat had a conversation (its first turn was still starting)
    # follows the conversation that turn created.
    bound = entry.get("conversation_id") or ""
    return bool(bound) and bound != str(session.active_conversation_id or "")


def enqueue_chat_message(
    session: Any, *, text: Any, attachments: Any = None, task_mode: Any = None, author: Mapping[str, Any],
) -> dict[str, Any]:
    item = normalize_queue_input(text, attachments, task_mode)
    normalized_author = _author(author)
    if normalized_author is None:
        raise WebApiError(400, "invalid_author", "缺少排队账号")
    now = _now_iso()
    with session._lock:
        current = session.queued_chat_message
        holder = current or session._queued_chat_inflight
        if holder is not None and holder["author"]["account_id"] != normalized_author["account_id"]:
            raise WebApiError(409, "chat_queue_occupied", "另一个账号的排队消息尚未发送，请等它发送或被取消后再试")
        if current is not None and current["status"] == QUEUE_STATUS_FAILED:
            raise WebApiError(409, "chat_queue_failed", "排队消息发送失败，请先重试或取消它")
        if current is None:
            entry = {
                "id": f"cq_{uuid.uuid4().hex}",
                **item,
                "task_mode": item["task_mode"] or "standard",
                "conversation_id": str(session.active_conversation_id or ""),
                "status": QUEUE_STATUS_QUEUED,
                "error_code": "",
                "error_message": "",
                "created_at": now,
                "updated_at": now,
            }
        else:
            entry = _merge(current, item, now)
        entry["author"] = normalized_author
        _check_size(entry["text"], entry["attachments"])
        session.queued_chat_message = entry
        _bump_locked(session)
    _publish_change(session)
    notify_chat_session_released(session)
    return queue_state(session)


def cancel_queued_chat_message(session: Any, *, expected_id: str = "") -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Remove the waiting entry and return it, so the caller can restore its draft."""
    removed = None
    with session._lock:
        current = session.queued_chat_message
        if current is not None and (not expected_id or current["id"] == expected_id):
            removed = _public_entry(current)
            session.queued_chat_message = None
            _bump_locked(session)
    if removed is not None:
        _publish_change(session)
    return removed, queue_state(session)


def retry_queued_chat_message(session: Any, *, expected_id: str = "") -> dict[str, Any]:
    """Queue a failed entry again for the conversation that is active now."""
    with session._lock:
        current = session.queued_chat_message
        if current is None or (expected_id and current["id"] != expected_id):
            raise WebApiError(409, "chat_queue_changed", "排队消息已变化，请刷新后重试")
        changed = current["status"] == QUEUE_STATUS_FAILED
        if changed:
            session.queued_chat_message = {
                **current,
                "status": QUEUE_STATUS_QUEUED,
                "error_code": "",
                "error_message": "",
                "conversation_id": str(session.active_conversation_id or ""),
                "updated_at": _now_iso(),
            }
            _bump_locked(session)
    if changed:
        _publish_change(session)
    notify_chat_session_released(session)
    return queue_state(session)


def _mark_failed(session: Any, entry_id: str, code: str, message: str) -> None:
    with session._lock:
        current = session.queued_chat_message
        if current is None or current["id"] != entry_id:
            return
        session.queued_chat_message = {
            **current,
            "status": QUEUE_STATUS_FAILED,
            "error_code": code,
            "error_message": message,
            "updated_at": _now_iso(),
        }
        _bump_locked(session)
    logger.info("排队消息未发送 alias=%s scope=%s code=%s", session.bot_alias, session.storage_scope, code)
    _publish_change(session)


def _restore_inflight(session: Any, entry: Mapping[str, Any], *, code: str = "", message: str = "") -> None:
    """Put an entry that never became a turn back in front of anything queued meanwhile."""
    now = _now_iso()
    restored = dict(entry)
    if code:
        restored.update(status=QUEUE_STATUS_FAILED, error_code=code, error_message=message, updated_at=now)
    with session._lock:
        if session._queued_chat_inflight is entry:
            session._queued_chat_inflight = None
        later = session.queued_chat_message
        if later is not None:
            # Only the same account can queue while its entry is in flight.
            failed = restored if restored["status"] == QUEUE_STATUS_FAILED else later
            restored = {
                **_merge(restored, later, now),
                "author": later["author"],
                "status": failed["status"],
                "error_code": failed.get("error_code") or "",
                "error_message": failed.get("error_message") or "",
            }
        session.queued_chat_message = restored
        _bump_locked(session)
    if code:
        logger.info("排队消息未发送 alias=%s scope=%s code=%s", session.bot_alias, session.storage_scope, code)
    _publish_change(session)


class ChatQueueDispatcher:
    """Start each session's queued message when the session can take it.

    ``authorize(session, entry)`` re-checks the queuing account and returns the
    authorization ``start_stream`` and ``observe`` receive; ``start_stream`` returns the
    turn's event stream, which this dispatcher drains. Everything runs on one event loop;
    :meth:`kick` and :meth:`kick_bot` may be called from any thread.
    """

    def __init__(
        self,
        *,
        authorize: Authorize,
        start_stream: StartStream,
        observe: EventObserver | None = None,
        retry_seconds: float = QUEUE_RETRY_SECONDS,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._authorize = authorize
        self._start_stream = start_stream
        self._observe = observe
        self._retry_seconds = max(0.01, float(retry_seconds))
        self._loop = loop or asyncio.get_running_loop()
        self._sessions: dict[int, Any] = {}
        self._tasks: dict[int, asyncio.Task[str]] = {}
        self._timers: dict[int, asyncio.TimerHandle] = {}
        self._again: set[int] = set()
        self._closed = False

    def _call(self, callback: Callable[..., None], *args: Any) -> None:
        if self._closed or self._loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            callback(*args)
        else:
            self._loop.call_soon_threadsafe(callback, *args)

    def kick(self, session: Any, *, passive: bool = False) -> None:
        """Try the session's entry now. A passive kick only starts an unscheduled one."""
        self._call(self._kick, session, passive)

    def kick_bot(self, alias: str) -> None:
        """A chat slot of ``alias`` was released; waiting entries of that Bot may start."""
        self._call(self._kick_bot, str(alias or "").strip().lower())

    def _kick_bot(self, alias: str) -> None:
        for session in list(self._sessions.values()):
            if str(session.bot_alias or "").strip().lower() == alias:
                self._kick(session, False)

    def _kick(self, session: Any, passive: bool) -> None:
        if self._closed:
            return
        key = id(session)
        if not _waiting(session):
            self._forget(key)
            return
        self._sessions[key] = session
        if key in self._tasks:
            if not passive:
                self._again.add(key)
            return
        timer = self._timers.get(key)
        if timer is not None:
            if passive:
                return
            timer.cancel()
            del self._timers[key]
        task = self._loop.create_task(
            self._run(session), name=f"chat-queue-{session.bot_alias}-{session.storage_scope}",
        )
        self._tasks[key] = task
        task.add_done_callback(functools.partial(self._finished, session))

    def _finished(self, session: Any, task: asyncio.Task[str]) -> None:
        key = id(session)
        if self._tasks.get(key) is task:
            del self._tasks[key]
        outcome = _RUN_DONE
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                logger.error("排队消息调度异常 alias=%s", session.bot_alias, exc_info=error)
                outcome = _RUN_RETRY
            else:
                outcome = task.result()
        if self._closed:
            return
        if key in self._again or outcome == _RUN_AGAIN:
            self._again.discard(key)
            self._kick(session, False)
        elif outcome == _RUN_RETRY and _waiting(session):
            self._timers[key] = self._loop.call_later(self._retry_seconds, self._timer_fired, session)
        elif not _waiting(session):
            self._forget(key)

    def _timer_fired(self, session: Any) -> None:
        self._timers.pop(id(session), None)
        self._kick(session, False)

    def _forget(self, key: int) -> None:
        self._sessions.pop(key, None)
        timer = self._timers.pop(key, None)
        if timer is not None:
            timer.cancel()

    async def close(self) -> None:
        self._closed = True
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._sessions.clear()
        self._again.clear()

    @staticmethod
    def _inspect(session: Any) -> str:
        """``none``, ``busy``, ``moved`` (other conversation active) or ``ready``; call under the lock."""
        entry = session.queued_chat_message
        if not entry or entry.get("status") != QUEUE_STATUS_QUEUED:
            return "none"
        if _session_busy(session):
            return "busy"
        if _conversation_moved(session, entry):
            return "moved"
        return "ready"

    async def _run(self, session: Any) -> str:
        with session._lock:
            state = self._inspect(session)
            entry = session.queued_chat_message
        if state == "moved":
            _mark_failed(session, entry["id"], "conversation_changed", "Agent 已切换到其他对话，排队消息未发送")
            return _RUN_DONE
        if state != "ready":
            return _RUN_RETRY if state == "busy" else _RUN_DONE
        try:
            authorization = await self._authorize(session, entry)
        except WebApiError as exc:
            if exc.code in QUEUE_ADMISSION_RETRY_CODES:
                return _RUN_RETRY
            _mark_failed(session, entry["id"], exc.code, exc.message)
            return _RUN_DONE

        with session._lock:
            state = self._inspect(session)
            current = session.queued_chat_message
            claimed = state == "ready" and current["id"] == entry["id"]
            if claimed:
                entry = {**current, "conversation_id": str(session.active_conversation_id or "")}
                session.queued_chat_message = None
                session._queued_chat_inflight = entry
                _bump_locked(session)
        if not claimed:
            if state == "busy":
                return _RUN_RETRY
            # Changed while authorizing: inspect the current entry again.
            return _RUN_AGAIN if state in {"ready", "moved"} else _RUN_DONE
        _publish_change(session)
        logger.info("排队消息开始发送 alias=%s scope=%s", session.bot_alias, session.storage_scope)
        return await self._send(session, entry, authorization)

    async def _send(self, session: Any, entry: dict[str, Any], authorization: Any) -> str:
        try:
            events = await self._start_stream(session, entry, authorization)
        except WebApiError as exc:
            retry = exc.code in QUEUE_ADMISSION_RETRY_CODES
            _restore_inflight(session, entry, code="" if retry else exc.code, message="" if retry else exc.message)
            return _RUN_RETRY if retry else _RUN_DONE
        except Exception:
            logger.exception("排队消息启动失败 alias=%s", session.bot_alias)
            _restore_inflight(session, entry, code="internal_error", message="排队消息启动失败，请查看宿主日志")
            return _RUN_DONE

        admitted = False
        try:
            async for event in events:
                if not admitted:
                    if event.get("type") == "error" and not event.get("turn_id"):
                        code = str(event.get("code") or "agent_error")
                        retry = code in QUEUE_ADMISSION_RETRY_CODES
                        _restore_inflight(
                            session, entry,
                            code="" if retry else code,
                            message="" if retry else str(event.get("message") or "排队消息发送失败"),
                        )
                        return _RUN_RETRY if retry else _RUN_DONE
                    admitted = True
                    with session._lock:
                        if session._queued_chat_inflight is entry:
                            session._queued_chat_inflight = None
                if self._observe is not None:
                    try:
                        self._observe(session, authorization, event)
                    except Exception:
                        logger.warning("排队消息事件处理失败 alias=%s", session.bot_alias, exc_info=True)
        except asyncio.CancelledError:
            if not admitted:
                _restore_inflight(session, entry)
            raise
        except Exception:
            logger.exception("排队消息执行异常 alias=%s", session.bot_alias)
            if not admitted:
                _restore_inflight(session, entry, code="internal_error", message="排队消息发送失败，请查看宿主日志")
                return _RUN_DONE
        finally:
            close = getattr(events, "aclose", None)
            if callable(close):
                try:
                    await close()
                except Exception:
                    logger.debug("关闭排队消息事件流失败", exc_info=True)
        if not admitted:
            _restore_inflight(session, entry, code="no_terminal_event", message="排队消息未能开始，请重试")
        return _RUN_DONE


_dispatcher: ChatQueueDispatcher | None = None


def install_chat_queue_dispatcher(dispatcher: ChatQueueDispatcher | None) -> ChatQueueDispatcher | None:
    """Install the dispatcher the session hooks below wake; returns the one it replaces."""
    global _dispatcher
    previous = _dispatcher
    _dispatcher = dispatcher
    return previous


def uninstall_chat_queue_dispatcher(dispatcher: ChatQueueDispatcher) -> None:
    global _dispatcher
    if _dispatcher is dispatcher:
        _dispatcher = None


def notify_chat_session_released(session: Any) -> None:
    """The session may be idle now: start its queued message. Never raises."""
    dispatcher = _dispatcher
    if dispatcher is not None and _waiting(session):
        try:
            dispatcher.kick(session)
        except Exception:  # pragma: no cover - a hint must never fail the caller
            logger.debug("排队消息唤醒失败", exc_info=True)


def notify_chat_queue_read(session: Any) -> None:
    """A page read the entry; resume one nothing has scheduled yet, e.g. after a restart."""
    dispatcher = _dispatcher
    if dispatcher is not None and _waiting(session):
        try:
            dispatcher.kick(session, passive=True)
        except Exception:  # pragma: no cover
            logger.debug("排队消息唤醒失败", exc_info=True)


def notify_bot_chat_slot_released(alias: str) -> None:
    dispatcher = _dispatcher
    if dispatcher is not None:
        try:
            dispatcher.kick_bot(alias)
        except Exception:  # pragma: no cover
            logger.debug("排队消息唤醒失败", exc_info=True)
