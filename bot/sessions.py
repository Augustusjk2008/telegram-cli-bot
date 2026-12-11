"""按 (bot_id, shared_user_id, storage_scope) 管理 Web 聊天会话生命周期。"""

import logging
import threading
import uuid
from datetime import datetime
from typing import Any, Dict, Tuple

from bot.chat_identity import chat_session_user_id
from bot.models import UserSession, is_web_session_id, normalize_session_bot_alias
from bot.session_store import (
    LOCAL_HISTORY_BACKEND,
    _same_workspace_path,
    insert_web_session_snapshot,
    list_web_session_snapshots,
    load_session,
    migrate_local_history_snapshot,
    migrate_sessions_to_shared,
    remove_all_sessions_for_bot,
    remove_session,
    remove_web_session_snapshot,
    save_session,
    session_store_runtime_key,
)

logger = logging.getLogger(__name__)

# Legacy scopes are agent ids. Named Web sessions use @ses_<id> in the same key slot.
sessions: Dict[Tuple[int, int, str], UserSession] = {}
sessions_lock = threading.Lock()


class _InitializationState:
    def __init__(self) -> None:
        self.ready = threading.Event()
        self.error: BaseException | None = None


_session_initializations: dict[tuple[int, int, str, str], _InitializationState] = {}
_shared_migration_initializations: dict[tuple[str, int, int], _InitializationState] = {}
_shared_migration_completed: set[tuple[str, int, int]] = set()


def _normalize_agent_id(agent_id: str | None) -> str:
    return str(agent_id or "main").strip().lower() or "main"


def _ensure_shared_session_migration(bot_id: int, shared_user_id: int) -> None:
    migration_key = (session_store_runtime_key(), int(bot_id), int(shared_user_id))
    with sessions_lock:
        if migration_key in _shared_migration_completed:
            return
        initialization = _shared_migration_initializations.get(migration_key)
        is_initializer = initialization is None
        if initialization is None:
            initialization = _InitializationState()
            _shared_migration_initializations[migration_key] = initialization

    if not is_initializer:
        initialization.ready.wait()
        if initialization.error is not None:
            raise initialization.error
        return

    try:
        migrate_sessions_to_shared(bot_id, shared_user_id)
        with sessions_lock:
            _shared_migration_completed.add(migration_key)
    except BaseException as exc:
        initialization.error = exc
        raise
    finally:
        with sessions_lock:
            if _shared_migration_initializations.get(migration_key) is initialization:
                _shared_migration_initializations.pop(migration_key, None)
            initialization.ready.set()


def _parse_stored_datetime(value) -> datetime:
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return datetime.now()


def _session_rank(session: UserSession) -> tuple[int, int, int, str]:
    with session._lock:
        return (
            max(0, int(getattr(session, "message_count", 0) or 0)),
            int(bool(getattr(session, "codex_session_id", None)))
            + int(bool(getattr(session, "claude_session_id", None)))
            + int(bool(getattr(session, "antigravity_conversation_id", None)))
            + int(bool(getattr(session, "deepseek_session_id", None)))
            + int(bool(getattr(session, "opencode_session_id", None))),
            max(0, int(getattr(session, "session_epoch", 0) or 0)),
            getattr(session, "last_activity", datetime.min).isoformat() if getattr(session, "last_activity", None) else "",
        )


def _merge_session_state(preferred: UserSession, fallback: UserSession, *, bot_id: int, bot_alias: str) -> UserSession:
    with preferred._lock, fallback._lock:
        if preferred.web_session_id and preferred.selected_cli_type is None and preferred.selected_cli_path is None:
            preferred.selected_cli_type = fallback.selected_cli_type
            preferred.selected_cli_path = fallback.selected_cli_path
        working_dir = preferred.working_dir or fallback.working_dir
        conversation_id = preferred.active_conversation_id or fallback.active_conversation_id
        session_epoch = max(preferred.session_epoch, fallback.session_epoch)
        deepseek_session_id = None
        for candidate in (preferred, fallback):
            if (
                candidate.deepseek_session_id
                and candidate.working_dir
                and _same_workspace_path(candidate.working_dir, working_dir)
                and candidate.active_conversation_id == conversation_id
                and candidate.active_conversation_id == preferred.active_conversation_id
                and candidate.session_epoch == session_epoch
                and candidate.session_epoch == preferred.session_epoch
            ):
                deepseek_session_id = candidate.deepseek_session_id
                break
        preferred.bot_id = bot_id
        preferred.bot_alias = bot_alias
        preferred.working_dir = preferred.working_dir or fallback.working_dir
        preferred.browse_dir = preferred.browse_dir or fallback.browse_dir or preferred.working_dir
        preferred.codex_session_id = preferred.codex_session_id or fallback.codex_session_id
        preferred.claude_session_id = preferred.claude_session_id or fallback.claude_session_id
        preferred.antigravity_conversation_id = (
            preferred.antigravity_conversation_id or fallback.antigravity_conversation_id
        )
        preferred.deepseek_session_id = deepseek_session_id
        preferred.opencode_session_id = preferred.opencode_session_id or fallback.opencode_session_id
        preferred.claude_session_initialized = (
            preferred.claude_session_initialized or fallback.claude_session_initialized
        )
        preferred.message_count = max(preferred.message_count, fallback.message_count)
        preferred.session_epoch = max(preferred.session_epoch, fallback.session_epoch)
        preferred.active_conversation_id = preferred.active_conversation_id or fallback.active_conversation_id
        preferred.agent_prompt_hash_seen = (
            preferred.agent_prompt_hash_seen or fallback.agent_prompt_hash_seen
        )
        preferred.local_history_backend = preferred.local_history_backend or fallback.local_history_backend
        if fallback.last_activity > preferred.last_activity:
            preferred.last_activity = fallback.last_activity
        if (not preferred.is_processing and fallback.is_processing) or (
            preferred.process is None and fallback.process is not None
        ):
            preferred.process = fallback.process
            preferred.is_processing = fallback.is_processing
            preferred.running_user_text = fallback.running_user_text
            preferred.running_preview_text = fallback.running_preview_text
            preferred.running_started_at = fallback.running_started_at
            preferred.running_updated_at = fallback.running_updated_at
            preferred.stop_requested = fallback.stop_requested
        if not preferred.web_turn_overlays and fallback.web_turn_overlays:
            preferred.web_turn_overlays = list(fallback.web_turn_overlays)
    return preferred


def get_bot_sessions(bot_alias: str) -> list[UserSession]:
    normalized_alias = str(bot_alias or "").strip().lower()
    targets: list[UserSession] = []
    with sessions_lock:
        for session in sessions.values():
            if session.bot_alias == normalized_alias:
                targets.append(session)
    return targets


def get_bot_session_runtime(bot_id: int, bot_alias: str) -> dict[str, dict[str, Any]]:
    """Snapshot shared activity by storage scope without opening idle chats from disk."""
    result = {}
    shared_user = chat_session_user_id()
    with sessions_lock:
        for (owner, user, scope), session in sessions.items():
            if owner != bot_id or user != shared_user or session.bot_alias != bot_alias:
                continue
            with session._lock:
                result[scope] = {
                    "is_processing": bool(session.is_processing or session.endless_mode),
                    "web_session_id": session.web_session_id,
                    "web_session_title": session.web_session_title,
                    "selected_cli_type": session.selected_cli_type,
                    "endless_group_id": session.endless_group_id if session.endless_mode else "",
                    "message_count": max(0, int(session.message_count or 0)),
                    "active_conversation_id": session.active_conversation_id or "",
                }
    return result


def get_or_create_session(
    bot_id: int,
    bot_alias: str,
    user_id: int,
    default_working_dir: str = None,
    load_persisted_state: bool = True,
    agent_id: str = "main",
) -> UserSession:
    normalized_agent_id = _normalize_agent_id(agent_id)
    if normalized_agent_id.startswith("@"):
        raise ValueError("reserved session storage scope")
    return _get_session(bot_id, bot_alias, user_id, default_working_dir, load_persisted_state, normalized_agent_id)


def create_web_chat_session(
    bot_id: int, bot_alias: str, user_id: int, working_dir: str, title: str,
    *, selected_cli_type: str | None = None, selected_cli_path: str | None = None,
) -> UserSession:
    user_id = chat_session_user_id(user_id)
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias:
        raise ValueError("missing named Web session owner")
    while True:
        session_id = "ses_" + uuid.uuid4().hex
        if insert_web_session_snapshot(
            bot_id, user_id, session_id, working_dir, title, bot_alias=bot_alias,
            selected_cli_type=selected_cli_type, selected_cli_path=selected_cli_path,
        ):
            return get_web_chat_session(bot_id, bot_alias, user_id, working_dir, session_id)


def get_web_chat_session(
    bot_id: int, bot_alias: str, user_id: int, working_dir: str, session_id: str,
) -> UserSession:
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias or not is_web_session_id(session_id):
        raise KeyError(session_id)
    return _get_session(bot_id, bot_alias, user_id, working_dir, True, "main", web_session_id=session_id)


def list_web_chat_sessions(bot_id: int, bot_alias: str, user_id: int) -> list[dict[str, str]]:
    return list_web_session_snapshots(bot_id, chat_session_user_id(user_id), bot_alias=bot_alias)


def remove_web_chat_session(bot_id: int, bot_alias: str, user_id: int, session_id: str) -> bool:
    """Forget a named Web session: its cached object, any in-flight load and its snapshot.

    Callers must make sure the session is idle and keep it reserved; a stale object
    that is still referenced elsewhere can no longer persist itself.
    """
    user_id = chat_session_user_id(user_id)
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias or not is_web_session_id(session_id):
        return False
    key = (bot_id, user_id, "@" + session_id)
    with sessions_lock:
        initialization = _session_initializations.get((*key, bot_alias))
        if initialization is not None:
            initialization.error = KeyError(session_id)
        session = sessions.get(key)
        if session is not None and session.bot_alias == bot_alias:
            del sessions[key]
            session.disable_persistence()
        else:
            session = None
        removed = remove_web_session_snapshot(bot_id, user_id, session_id, bot_alias=bot_alias)
    if session is not None:
        from bot.codex_server.runtime import get_codex_server_registry
        get_codex_server_registry().release_owner(key)
        try:
            session.terminate_process()
        except Exception as exc:
            logger.warning("终止会话进程失败 bot=%s session=%s error=%s", bot_id, session_id, exc)
    return removed or session is not None


def _get_session(
    bot_id: int, bot_alias: str, user_id: int, default_working_dir: str | None,
    load_persisted_state: bool, normalized_agent_id: str, *, web_session_id: str = "",
) -> UserSession:
    user_id = chat_session_user_id(user_id)
    scope = "@" + web_session_id if web_session_id else normalized_agent_id
    key = (bot_id, user_id, scope)
    init_key = (*key, bot_alias if web_session_id else "")

    while True:
        with sessions_lock:
            session = sessions.get(key)
            if session is not None:
                if web_session_id and session.bot_alias != bot_alias:
                    raise KeyError(web_session_id)
                return session
            initialization = _session_initializations.get(init_key)
            is_initializer = initialization is None
            if initialization is None:
                initialization = _InitializationState()
                _session_initializations[init_key] = initialization

        if is_initializer:
            break
        initialization.ready.wait()
        if initialization.error is not None:
            raise initialization.error

    try:
        if load_persisted_state and not web_session_id:
            _ensure_shared_session_migration(bot_id, user_id)
        stored_data = None
        if web_session_id:
            stored_data = load_session(bot_id, user_id, agent_id=scope, bot_alias=bot_alias)
        elif load_persisted_state:
            stored_data = load_session(bot_id, user_id, agent_id=scope)
        if web_session_id and (stored_data is None or stored_data.get("web_session_id") != web_session_id):
            raise KeyError(web_session_id)
        session, should_persist_migration = _build_session_from_store(
            bot_id=bot_id,
            bot_alias=bot_alias,
            user_id=user_id,
            normalized_agent_id=normalized_agent_id,
            default_working_dir=default_working_dir,
            stored_data=stored_data,
            web_session_id=web_session_id,
        )

        with sessions_lock:
            if initialization.error is not None:
                raise initialization.error
            existing = sessions.get(key)
            if existing is not None:
                if web_session_id and existing.bot_alias != bot_alias:
                    raise KeyError(web_session_id)
                session = existing
            else:
                sessions[key] = session

        if should_persist_migration:
            _save_session_to_store(session)
        return session
    except BaseException as exc:
        initialization.error = exc
        raise
    finally:
        with sessions_lock:
            if _session_initializations.get(init_key) is initialization:
                _session_initializations.pop(init_key, None)
            initialization.ready.set()


# 保持向后兼容的别名
get_session = get_or_create_session


def _save_session_to_store(session: UserSession):
    """保存会话到持久化存储"""
    with session._lock:
        user_id = chat_session_user_id(session.user_id)
        save_session(
            bot_id=session.bot_id,
            user_id=user_id,
            agent_id=session.storage_scope,
            web_session_id=session.web_session_id,
            web_session_title=session.web_session_title,
            selected_cli_type=session.selected_cli_type,
            selected_cli_path=session.selected_cli_path,
            bot_alias=session.bot_alias,
            codex_session_id=session.codex_session_id,
            claude_session_id=session.claude_session_id,
            antigravity_conversation_id=session.antigravity_conversation_id,
            deepseek_session_id=session.deepseek_session_id,
            opencode_session_id=session.opencode_session_id,
            working_dir=session.working_dir,
            browse_dir=session.browse_dir,
            message_count=session.message_count,
            last_activity=session.last_activity.isoformat(),
            local_history_backend=session.local_history_backend,
            session_epoch=session.session_epoch,
            active_conversation_id=session.active_conversation_id,
            agent_prompt_hash_seen=session.agent_prompt_hash_seen,
            queued_chat_message=session.queued_chat_message,
        )


def _build_session_from_store(
    *,
    bot_id: int,
    bot_alias: str,
    user_id: int,
    normalized_agent_id: str,
    default_working_dir: str | None,
    stored_data: dict | None,
    web_session_id: str = "",
) -> tuple[UserSession, bool]:
    should_persist_migration = False
    codex_session_id = None
    claude_session_id = None
    antigravity_conversation_id = None
    deepseek_session_id = None
    opencode_session_id = None
    claude_session_initialized = False
    working_dir = default_working_dir
    browse_dir = None
    web_turn_overlays = []
    message_count = 0
    last_activity = datetime.now()
    running_user_text = None
    running_preview_text = ""
    running_started_at = None
    running_updated_at = None
    local_history_backend = LOCAL_HISTORY_BACKEND
    session_epoch = 0
    active_conversation_id = None
    agent_prompt_hash_seen = None
    queued_chat_message = None

    if stored_data:
        original_stored_data = dict(stored_data)
        stored_data = migrate_local_history_snapshot(
            stored_data,
            default_working_dir=default_working_dir,
        )
        should_persist_migration = original_stored_data != stored_data
        codex_session_id = stored_data.get("codex_session_id")
        claude_session_id = stored_data.get("claude_session_id")
        antigravity_conversation_id = stored_data.get("antigravity_conversation_id")
        deepseek_session_id = stored_data.get("deepseek_session_id")
        opencode_session_id = stored_data.get("opencode_session_id")
        working_dir = stored_data.get("working_dir") or default_working_dir
        browse_dir = stored_data.get("browse_dir") or None
        try:
            message_count = max(0, int(stored_data.get("message_count", 0) or 0))
        except (TypeError, ValueError):
            message_count = 0
        last_activity = _parse_stored_datetime(stored_data.get("last_activity"))
        local_history_backend = stored_data.get("local_history_backend") or LOCAL_HISTORY_BACKEND
        try:
            session_epoch = max(0, int(stored_data.get("session_epoch", 0) or 0))
        except (TypeError, ValueError):
            session_epoch = 0
        active_conversation_id = stored_data.get("active_conversation_id") or None
        agent_prompt_hash_seen = stored_data.get("agent_prompt_hash_seen") or None
        from bot.web.chat_queue import restore_queued_chat_message
        queued_chat_message = restore_queued_chat_message(stored_data.get("queued_chat_message"))
        claude_session_initialized = bool(claude_session_id)
        if (
            codex_session_id
            or claude_session_id
            or antigravity_conversation_id
            or deepseek_session_id
            or opencode_session_id
            or working_dir != default_working_dir
        ):
            logger.debug(
                f"已恢复会话: bot={bot_id}, user={user_id}, "
                f"codex={codex_session_id is not None}, "
                f"claude={claude_session_id is not None}, "
                f"antigravity={antigravity_conversation_id is not None}, "
                f"deepseek={deepseek_session_id is not None}, "
                f"opencode={opencode_session_id is not None}, "
                f"epoch={session_epoch}"
            )

    return (
        UserSession(
            bot_id=bot_id,
            bot_alias=bot_alias,
            user_id=user_id,
            working_dir=working_dir,
            agent_id=normalized_agent_id,
            web_session_id=web_session_id,
            web_session_title=str((stored_data or {}).get("web_session_title") or "") if web_session_id else "",
            selected_cli_type=(stored_data or {}).get("selected_cli_type") if web_session_id else None,
            selected_cli_path=(stored_data or {}).get("selected_cli_path") if web_session_id else None,
            browse_dir=browse_dir,
            history=[],
            codex_session_id=codex_session_id,
            claude_session_id=claude_session_id,
            antigravity_conversation_id=antigravity_conversation_id,
            deepseek_session_id=deepseek_session_id,
            opencode_session_id=opencode_session_id,
            claude_session_initialized=claude_session_initialized,
            web_turn_overlays=web_turn_overlays,
            running_user_text=running_user_text,
            running_preview_text=running_preview_text,
            running_started_at=running_started_at,
            running_updated_at=running_updated_at,
            last_activity=last_activity,
            message_count=message_count,
            local_history_backend=local_history_backend,
            session_epoch=session_epoch,
            active_conversation_id=active_conversation_id,
            agent_prompt_hash_seen=agent_prompt_hash_seen,
            queued_chat_message=queued_chat_message,
        ),
        should_persist_migration,
    )


def reset_session(bot_id: int, user_id: int, agent_id: str = "main") -> bool:
    user_id = chat_session_user_id(user_id)
    normalized_agent_id = _normalize_agent_id(agent_id)
    if normalized_agent_id.startswith("@"):
        return False
    key = (bot_id, user_id, normalized_agent_id)
    removed_in_memory = False
    with sessions_lock:
        session = sessions.pop(key, None)
        removed_in_memory = session is not None

    if session is not None:
        session.disable_persistence()
        try:
            session.terminate_process()
        except Exception as exc:
            logger.warning("终止会话进程失败 bot=%s user=%s error=%s", bot_id, user_id, exc)

    removed_from_store = remove_session(bot_id, user_id, agent_id=normalized_agent_id)
    return removed_in_memory or removed_from_store


def unload_bot_sessions(bot_alias: str) -> None:
    """Release idle in-memory sessions while retaining their persisted bindings."""
    with sessions_lock:
        for key, session in list(sessions.items()):
            if session.bot_alias == bot_alias:
                from bot.codex_server.runtime import get_codex_server_registry
                get_codex_server_registry().release_owner((session.bot_id, chat_session_user_id(session.user_id), session.storage_scope))
                _save_session_to_store(session)
                session.disable_persistence()
                del sessions[key]


def _invalidate_named_loads(bot_id: int, bot_alias: str) -> None:
    # Called under sessions_lock. A restore that read the old owner before
    # rename/removal must not publish that object back into the cache.
    for (owner_id, _, scope, alias), initialization in _session_initializations.items():
        if owner_id == bot_id and alias == bot_alias and scope.startswith("@"):
            initialization.error = KeyError(scope[1:])


def clear_bot_sessions(bot_id: int, *, bot_alias: str = ""):
    bot_alias = normalize_session_bot_alias(bot_alias)
    targets: list[UserSession] = []
    with sessions_lock:
        _invalidate_named_loads(bot_id, bot_alias)
        keys = [
            key for key, session in sessions.items() if key[0] == bot_id
            and (session.bot_alias == bot_alias or (not bot_alias and not session.web_session_id))
        ]
        for key in keys:
            session = sessions.pop(key)
            session.disable_persistence()
            targets.append(session)
        remove_all_sessions_for_bot(bot_id, bot_alias=bot_alias)
        completed_migrations = [
            key for key in _shared_migration_completed if key[1] == int(bot_id)
        ]
        for key in completed_migrations:
            _shared_migration_completed.discard(key)

    for session in targets:
        try:
            session.terminate_process()
        except Exception as exc:
            logger.warning("终止会话进程失败 bot=%s user=%s error=%s", bot_id, session.user_id, exc)


def is_bot_processing(bot_id: int) -> bool:
    """检查指定 bot 是否有正在处理消息的会话"""
    # 使用非阻塞方式快速检查，避免长时间持有锁
    if not sessions_lock.acquire(timeout=1.0):
        # 如果获取锁超时，假设正在处理（保守策略）
        return True
    try:
        for key, session in sessions.items():
            if key[0] == bot_id and session.is_processing:
                return True
        return False
    finally:
        sessions_lock.release()


def terminate_bot_processes(bot_alias: str) -> int:
    """终止指定 bot 的所有活动会话进程。"""
    targets: list[UserSession] = []
    with sessions_lock:
        for session in sessions.values():
            with session._lock:
                has_process = session.process is not None
                is_processing = session.is_processing
                alias_matches = session.bot_alias == bot_alias
            if alias_matches and (has_process or is_processing):
                targets.append(session)

    terminated = 0
    for session in targets:
        try:
            session.terminate_process()
            terminated += 1
        except Exception as exc:
            logger.warning("终止 bot 会话进程失败 alias=%s user=%s error=%s", bot_alias, session.user_id, exc)
    return terminated


def update_bot_working_dir(bot_alias: str, working_dir: str) -> int:
    """更新指定 bot 的所有会话的工作目录
    
    返回更新的会话数量
    """
    targets = get_bot_sessions(bot_alias)

    for session in targets:
        from bot.codex_server.runtime import get_codex_server_registry
        get_codex_server_registry().release_owner((session.bot_id, chat_session_user_id(session.user_id), session.storage_scope))
        with session._lock:
            session.working_dir = working_dir
            session.browse_dir = working_dir
            session.codex_session_id = None
            session.claude_session_id = None
            session.antigravity_conversation_id = None
            session.deepseek_session_id = None
            session.opencode_session_id = None
            session.claude_session_initialized = False
            session.active_conversation_id = None
            session.agent_prompt_hash_seen = None
            session.history = []
            session.web_turn_overlays = []
            session.running_user_text = None
            session.running_preview_text = ""
            session.running_started_at = None
            session.running_updated_at = None
            session.stop_requested = False
            session.is_processing = False
            session.process = None
            session.message_count = 0
            session.session_epoch = max(0, int(getattr(session, "session_epoch", 0) or 0)) + 1
        session.persist()

    return len(targets)


def align_session_paths(session: UserSession, default_working_dir: str) -> UserSession:
    """统一修正真实工作目录与文件浏览目录。"""
    changed = False
    with session._lock:
        current_browse_dir = (
            session.browse_dir
            if isinstance(session.browse_dir, str) and session.browse_dir
            else session.working_dir or default_working_dir
        )
        if session.browse_dir != current_browse_dir:
            session.browse_dir = current_browse_dir
            changed = True

    if changed:
        session.persist()
    return session


def update_bot_alias(old_alias: str, new_alias: str) -> int:
    """Update legacy aliases. Named owners change together with the Bot id in rekey_bot_sessions."""
    targets: list[UserSession] = []
    with sessions_lock:
        for session in sessions.values():
            if not session.web_session_id and session.bot_alias == old_alias:
                targets.append(session)

    for session in targets:
        with session._lock:
            session.bot_alias = new_alias
        session.persist()

    return len(targets)


def rekey_bot_sessions(
    old_bot_id: int, new_bot_id: int, *, old_alias: str, new_alias: str, include_legacy: bool = True,
) -> int:
    """将内存中的 bot 会话迁移到新的 bot_id。"""
    old_alias = normalize_session_bot_alias(old_alias)
    new_alias = normalize_session_bot_alias(new_alias)
    if not old_alias or not new_alias:
        raise ValueError("missing Bot alias for session rename")

    moved = 0
    with sessions_lock:
        _invalidate_named_loads(old_bot_id, old_alias)
        for key in [item for item in list(sessions.keys()) if item[0] == old_bot_id]:
            source = sessions[key]
            if not include_legacy and not source.web_session_id:
                continue
            if source.bot_alias != old_alias:
                # manager.rename_bot already updates the aliases of legacy sessions.
                if source.web_session_id or source.bot_alias != new_alias or old_bot_id == new_bot_id:
                    continue
            shared_user_id = chat_session_user_id(source.user_id)
            target_key = (new_bot_id, shared_user_id, source.storage_scope)
            target = sessions.get(target_key)
            if (source.web_session_id and target is not None and target is not source
                    and target.bot_alias != new_alias):
                raise ValueError("named Web session target belongs to a different Bot")
            del sessions[key]
            target = sessions.pop(target_key, None)
            if target is None:
                with source._lock:
                    source.user_id = shared_user_id
                    source.bot_id = new_bot_id
                    source.bot_alias = new_alias
                sessions[target_key] = source
                moved += 1
                continue

            preferred, fallback = (
                (source, target) if _session_rank(source) >= _session_rank(target) else (target, source)
            )
            merged = _merge_session_state(preferred, fallback, bot_id=new_bot_id, bot_alias=new_alias)
            with merged._lock:
                merged.user_id = shared_user_id
            sessions[target_key] = merged
            fallback.disable_persistence()
            moved += 1

    return moved


def save_all_sessions():
    """保存所有会话到持久化存储
    
    用于程序正常退出时保存状态
    """
    targets: list[UserSession] = []
    with sessions_lock:
        targets = list(sessions.values())

    for session in targets:
        session.persist()
    logger.debug("已保存所有会话到持久化存储")
