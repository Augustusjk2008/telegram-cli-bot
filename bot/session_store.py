"""会话快照持久化存储。

按 (bot_id, user_id, agent_id) 保存会话相关状态，程序重启后可以恢复：
- 各 CLI 的 session_id
- 用户工作目录
- 文件浏览目录

默认后端是 SQLite；JSON 用于显式选择、SQLite 初始化失败后的自动回退和旧数据迁移。聊天消息、trace 和运行中回复由 ChatStore 管理，不写入此处。
"""

import atexit
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from bot.models import is_web_session_id, normalize_session_bot_alias
from bot.runtime_paths import get_session_store_path
from bot.session_store_sqlite import SessionStoreSQLite

logger = logging.getLogger(__name__)
LOCAL_HISTORY_BACKEND = "local_v1"

# JSON 回退及旧数据迁移路径；SQLite 默认使用同名 .sqlite3 文件。
STORE_FILE = get_session_store_path()

_store_lock = threading.RLock()
_sqlite_stores: dict[Path, SessionStoreSQLite] = {}
_sqlite_stores_lock = threading.Lock()
_sqlite_disabled_paths: set[Path] = set()


def _session_store_backend() -> str:
    value = os.environ.get(
        "SESSION_STORE_BACKEND",
        os.environ.get("TCB_SESSION_STORE_BACKEND", "sqlite"),
    )
    normalized = str(value or "sqlite").strip().lower()
    if normalized not in {"json", "sqlite"}:
        logger.warning("未知 SESSION_STORE_BACKEND=%s，回退到 json", normalized)
        return "json"
    return normalized


def _session_store_sqlite_path() -> Path:
    return STORE_FILE.with_suffix(".sqlite3")


def session_store_runtime_key() -> str:
    """Return a stable key for process-local initialization/migration guards."""
    backend = _session_store_backend()
    path = _session_store_sqlite_path() if backend == "sqlite" else STORE_FILE
    try:
        normalized_path = path.expanduser().resolve()
    except OSError:
        normalized_path = path.expanduser().absolute()
    return f"{backend}:{os.path.normcase(str(normalized_path))}"


def _get_sqlite_store() -> SessionStoreSQLite:
    path = _session_store_sqlite_path().resolve()
    with _sqlite_stores_lock:
        store = _sqlite_stores.get(path)
        if store is None:
            store = SessionStoreSQLite(
                path,
                legacy_json_path=STORE_FILE,
                flush_interval_seconds=float(
                    os.environ.get("SESSION_STORE_FLUSH_INTERVAL_SECONDS", "0.1")
                ),
            )
            _sqlite_stores[path] = store
        return store


def _using_sqlite() -> bool:
    if _session_store_backend() != "sqlite":
        return False
    path = _session_store_sqlite_path().resolve()
    if path in _sqlite_disabled_paths:
        return False
    try:
        _get_sqlite_store().ensure_ready()
        return True
    except Exception as exc:
        _sqlite_disabled_paths.add(path)
        logger.error("SQLite 会话存储初始化失败，继续使用 JSON: %s", exc)
        return False


def flush_session_store() -> int:
    try:
        from bot.models import flush_pending_session_persistence

        flush_pending_session_persistence()
    except ImportError:
        pass
    if not _using_sqlite():
        return 0
    return _get_sqlite_store().flush()


def close_session_store() -> None:
    try:
        from bot.models import flush_pending_session_persistence

        flush_pending_session_persistence()
    except ImportError:
        pass
    with _sqlite_stores_lock:
        stores = list(_sqlite_stores.values())
        _sqlite_stores.clear()
    for store in stores:
        try:
            store.close()
        except Exception as exc:
            logger.error("关闭 SQLite 会话存储失败: %s", exc)


def session_store_diagnostics() -> dict[str, Any]:
    backend = "sqlite" if _using_sqlite() else "json"
    diagnostics: dict[str, Any] = {
        "requested_backend": _session_store_backend(),
        "active_backend": backend,
        "json_path": str(STORE_FILE),
        "sqlite_path": str(_session_store_sqlite_path()),
    }
    if backend == "sqlite":
        diagnostics.update(_get_sqlite_store().diagnostics())
    return diagnostics


atexit.register(close_session_store)


def load_session_ids() -> Dict[str, dict]:
    """加载所有持久化的会话ID

    Returns:
        Dict[str, dict]: main agent 键为 "bot_id:user_id"，child agent 键追加 ":agent_id"
    """
    if _using_sqlite():
        return _get_sqlite_store().load_all()
    if not STORE_FILE.exists():
        return {}

    try:
        with _store_lock:
            with open(STORE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
                return {}
    except (json.JSONDecodeError, IOError) as e:
        logger.warning(f"加载会话存储文件失败: {e}")
        return {}


def save_session_ids(data: Dict[str, dict]):
    """保存所有会话ID到文件"""
    if _using_sqlite():
        _get_sqlite_store().replace_all(data)
        return
    try:
        with _store_lock:
            _write_json_snapshots(data)
    except IOError as e:
        logger.error(f"保存会话存储文件失败: {e}")


def _normalize_agent_id(agent_id: str | None = "main") -> str:
    return str(agent_id or "main").strip().lower() or "main"


def _make_key(bot_id: int, user_id: int, agent_id: str | None = "main") -> str:
    """生成存储键"""
    normalized_agent_id = _normalize_agent_id(agent_id)
    if normalized_agent_id == "main":
        return f"{bot_id}:{user_id}"
    return f"{bot_id}:{user_id}:{normalized_agent_id}"


def _parse_key(key: str) -> Tuple[int, int, str] | None:
    try:
        parts = str(key or "").split(":")
        if len(parts) == 2:
            return int(parts[0]), int(parts[1]), "main"
        if len(parts) == 3:
            return int(parts[0]), int(parts[1]), _normalize_agent_id(parts[2])
        return None
    except (TypeError, ValueError):
        return None


def _snapshot_rank(data: dict[str, Any] | None) -> tuple[int, int, int, str]:
    snapshot = dict(data or {})
    message_count = max(0, int(snapshot.get("message_count", 0) or 0))
    session_count = (
        int(bool(snapshot.get("codex_session_id")))
        + int(bool(snapshot.get("claude_session_id")))
        + int(bool(snapshot.get("antigravity_conversation_id")))
        + int(bool(snapshot.get("deepseek_session_id")))
        + int(bool(snapshot.get("opencode_session_id")))
    )
    session_epoch = max(0, int(snapshot.get("session_epoch", 0) or 0))
    last_activity = str(snapshot.get("last_activity") or "")
    return (message_count, session_count, session_epoch, last_activity)


def _merge_session_snapshots(source: dict[str, Any] | None, target: dict[str, Any] | None) -> dict[str, Any]:
    source_data = dict(source or {})
    target_data = dict(target or {})
    preferred = source_data if _snapshot_rank(source_data) >= _snapshot_rank(target_data) else target_data
    fallback = target_data if preferred is source_data else source_data
    merged = dict(preferred)

    for key, value in fallback.items():
        if key in ("selected_cli_type", "selected_cli_path") and (
            preferred.get("selected_cli_type") is not None or preferred.get("selected_cli_path") is not None
        ):
            # A command belongs to the tool choice in the same snapshot.
            continue
        if key not in merged or merged.get(key) in (None, "", [], {}):
            merged[key] = value

    merged["working_dir"] = str(
        merged.get("working_dir") or fallback.get("working_dir") or source_data.get("working_dir") or ""
    )
    browse_dir = merged.get("browse_dir") or fallback.get("browse_dir") or merged["working_dir"]
    if browse_dir:
        merged["browse_dir"] = str(browse_dir)
    elif "browse_dir" in merged:
        merged.pop("browse_dir", None)

    merged["message_count"] = max(
        0,
        int(source_data.get("message_count", 0) or 0),
        int(target_data.get("message_count", 0) or 0),
    )
    merged["session_epoch"] = max(
        0,
        int(source_data.get("session_epoch", 0) or 0),
        int(target_data.get("session_epoch", 0) or 0),
    )
    # A Harness binding belongs to one workspace, conversation and reset epoch.
    merged.pop("deepseek_session_id", None)
    for candidate in (preferred, fallback):
        if (
            candidate.get("deepseek_session_id")
            and candidate.get("working_dir")
            and _same_workspace_path(candidate["working_dir"], merged["working_dir"])
            and (candidate.get("active_conversation_id") or None) == (merged.get("active_conversation_id") or None)
            and (candidate.get("active_conversation_id") or None) == (preferred.get("active_conversation_id") or None)
            and int(candidate.get("session_epoch", 0) or 0) == merged["session_epoch"]
            and int(candidate.get("session_epoch", 0) or 0) == int(preferred.get("session_epoch", 0) or 0)
        ):
            merged["deepseek_session_id"] = candidate["deepseek_session_id"]
            break
    last_activity = max(str(source_data.get("last_activity") or ""), str(target_data.get("last_activity") or ""))
    if last_activity:
        merged["last_activity"] = last_activity
    elif "last_activity" in merged:
        merged.pop("last_activity", None)

    local_history_backend = (
        str(target_data.get("local_history_backend") or "")
        or str(source_data.get("local_history_backend") or "")
        or LOCAL_HISTORY_BACKEND
    )
    merged["local_history_backend"] = local_history_backend

    if not merged.get("codex_session_id"):
        merged.pop("codex_session_id", None)
    if not merged.get("claude_session_id"):
        merged.pop("claude_session_id", None)
    if not merged.get("antigravity_conversation_id"):
        merged.pop("antigravity_conversation_id", None)
    if not merged.get("opencode_session_id"):
        merged.pop("opencode_session_id", None)
    merged.pop("kimi_session_id", None)
    if not merged.get("active_conversation_id"):
        merged.pop("active_conversation_id", None)
    merged.pop("managed_prompt_hash_seen", None)
    if not merged.get("agent_prompt_hash_seen"):
        merged.pop("agent_prompt_hash_seen", None)
    return merged


def _flush_live_session_if_available(bot_id: int, user_id: int, agent_id: str, bot_alias: str):
    """在直接读取持久化快照前，尽量刷新同一会话的待写状态。

    `get_session()` 在持有 `sessions_lock` 时也会调用 `load_session()`，这里必须避免阻塞式重入。
    因此只在能立即拿到锁时刷新；拿不到锁就直接读取磁盘快照。
    """
    try:
        from bot.sessions import sessions, sessions_lock
    except ImportError:
        return

    if not sessions_lock.acquire(blocking=False):
        return

    try:
        session = sessions.get((bot_id, user_id, _normalize_agent_id(agent_id)))
    finally:
        sessions_lock.release()

    if session is not None and (not session.web_session_id or session.bot_alias == bot_alias):
        session.flush_persistence()


def load_session(bot_id: int, user_id: int, agent_id: str = "main", *, bot_alias: str = "") -> Optional[dict]:
    """加载指定会话的 session 信息
    
    Returns:
        dict: 包含 CLI 会话绑定和工作目录
        None: 如果没有找到
    """
    bot_alias = normalize_session_bot_alias(bot_alias)
    scope = _normalize_agent_id(agent_id)
    _flush_live_session_if_available(bot_id, user_id, scope, bot_alias)
    key = _make_key(bot_id, user_id, scope)
    payload = _get_sqlite_store().get(key) if _using_sqlite() else load_session_ids().get(key)
    if scope.startswith("@") and not _matches_named_owner(payload, bot_alias):
        return None
    return payload


def _matches_named_owner(payload: dict | None, alias: str) -> bool:
    return bool(alias and isinstance(payload, dict) and normalize_session_bot_alias(payload.get("bot_alias")) == alias)


def insert_web_session_snapshot(
    bot_id: int, user_id: int, session_id: str, working_dir: str, title: str, *, bot_alias: str,
    selected_cli_type: str | None = None, selected_cli_path: str | None = None,
) -> bool:
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias:
        raise ValueError("missing named Web session owner")
    scope = "@" + session_id
    key = _make_key(bot_id, user_id, scope)
    payload = {
        "bot_alias": bot_alias,
        "web_session_id": session_id,
        "web_session_title": title,
        "working_dir": working_dir,
        "browse_dir": working_dir,
        "local_history_backend": LOCAL_HISTORY_BACKEND,
        "session_epoch": 0,
    }
    if selected_cli_type is not None:
        payload["selected_cli_type"] = selected_cli_type
    if selected_cli_path is not None:
        payload["selected_cli_path"] = selected_cli_path
    with _store_lock:
        if _using_sqlite():
            return _get_sqlite_store().insert_session(key, bot_id, user_id, scope, payload)
        try:
            data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        if key in data:
            return False
        data[key] = payload
        _write_json_snapshots(data)
        return True


def _write_json_snapshots(data: dict) -> None:
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=STORE_FILE.parent, delete=False,
        ) as tmp:
            temp_path = Path(tmp.name)
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(temp_path, STORE_FILE)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def list_web_session_snapshots(bot_id: int, user_id: int, *, bot_alias: str) -> list[dict[str, str]]:
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias:
        return []
    if _using_sqlite():
        data = _get_sqlite_store().load_named(bot_id, user_id)
    else:
        data = load_session_ids()
    prefix = _make_key(bot_id, user_id) + ":@"
    result = []
    for key, payload in data.items():
        if not key.startswith(prefix) or not _matches_named_owner(payload, bot_alias):
            continue
        session_id = key[len(prefix):]
        if is_web_session_id(session_id) and payload.get("web_session_id") == session_id:
            item = {"id": session_id, "title": str(payload.get("web_session_title") or "")}
            if payload.get("selected_cli_type") is not None:
                item["selected_cli_type"] = payload["selected_cli_type"]
            result.append(item)
    return result


def migrate_sessions_to_shared(bot_id: int, shared_user_id: int) -> int:
    """将同一 bot 下旧用户会话快照合并到共享用户键。"""
    if _using_sqlite():
        moved = _get_sqlite_store().migrate_sessions_to_shared(
            bot_id,
            shared_user_id,
            _merge_session_snapshots,
        )
        if moved:
            logger.debug(
                "已合并 bot 会话快照到共享用户: bot=%s shared_user=%s moved=%s",
                bot_id,
                shared_user_id,
                moved,
            )
        return moved

    moved = 0
    with _store_lock:
        data = load_session_ids()

        next_data = dict(data)
        for key, value in list(data.items()):
            parsed = _parse_key(key)
            if parsed is None:
                continue
            item_bot_id, user_id, agent_id = parsed
            if item_bot_id != bot_id or user_id == shared_user_id or agent_id.startswith("@"):
                continue
            shared_key = _make_key(bot_id, shared_user_id, agent_id)
            source = value if isinstance(value, dict) else {}
            target = next_data.get(shared_key)
            next_data[shared_key] = _merge_session_snapshots(source, target if isinstance(target, dict) else {})
            next_data.pop(key, None)
            moved += 1

        if moved == 0:
            return 0

        save_session_ids(next_data)

    logger.debug("已合并 bot 会话快照到共享用户: bot=%s shared_user=%s moved=%s", bot_id, shared_user_id, moved)
    return moved


def migrate_local_history_snapshot(data: dict[str, Any] | None, *, default_working_dir: str) -> dict[str, Any]:
    next_data = dict(data or {})
    next_data.pop("kimi_session_id", None)
    next_data.pop("managed_prompt_hash_seen", None)
    if next_data.get("local_history_backend") == LOCAL_HISTORY_BACKEND:
        next_data["session_epoch"] = max(0, int(next_data.get("session_epoch", 0) or 0))
        if default_working_dir:
            next_data["working_dir"] = next_data.get("working_dir") or default_working_dir
            next_data["browse_dir"] = next_data.get("browse_dir") or next_data["working_dir"]
        return next_data

    next_data["local_history_backend"] = LOCAL_HISTORY_BACKEND
    next_data["session_epoch"] = max(1, int(next_data.get("session_epoch", 0) or 0) + 1)
    next_data["working_dir"] = next_data.get("working_dir") or default_working_dir
    next_data["browse_dir"] = next_data.get("browse_dir") or next_data["working_dir"]
    next_data["codex_session_id"] = None
    next_data["claude_session_id"] = None
    next_data["antigravity_conversation_id"] = None
    next_data["deepseek_session_id"] = None
    next_data["opencode_session_id"] = None
    next_data.pop("kimi_session_id", None)
    next_data["claude_session_initialized"] = False
    next_data.pop("running_user_text", None)
    next_data.pop("running_preview_text", None)
    next_data.pop("running_started_at", None)
    next_data.pop("running_updated_at", None)
    next_data.pop("web_turn_overlays", None)
    return next_data


def save_session(
    bot_id: int,
    user_id: int,
    codex_session_id: Optional[str] = None,
    claude_session_id: Optional[str] = None,
    working_dir: Optional[str] = None,
    browse_dir: Optional[str] = None,
    history: Optional[list[dict]] = None,
    web_turn_overlays: Optional[list[dict]] = None,
    message_count: Optional[int] = None,
    last_activity: Optional[str] = None,
    local_history_backend: Optional[str] = None,
    session_epoch: Optional[int] = None,
    active_conversation_id: Optional[str] = None,
    agent_prompt_hash_seen: Optional[str] = None,
    running_user_text: Optional[str] = None,
    running_preview_text: Optional[str] = None,
    running_started_at: Optional[str] = None,
    running_updated_at: Optional[str] = None,
    agent_id: str = "main",
    antigravity_conversation_id: Optional[str] = None,
    deepseek_session_id: Optional[str] = None,
    opencode_session_id: Optional[str] = None,
    web_session_id: str = "",
    web_session_title: str = "",
    bot_alias: str = "",
    selected_cli_type: str | None = None,
    selected_cli_path: str | None = None,
    queued_chat_message: dict | None = None,
):
    """保存会话信息到持久化存储（原子读-改-写）"""
    key = _make_key(bot_id, user_id, agent_id)

    session_data: dict = {}
    if web_session_id or _normalize_agent_id(agent_id).startswith("@"):
        if not is_web_session_id(web_session_id) or agent_id != "@" + web_session_id:
            raise ValueError("invalid named Web session storage scope")
        bot_alias = normalize_session_bot_alias(bot_alias)
        if not bot_alias:
            raise ValueError("missing named Web session owner")
        session_data.update(bot_alias=bot_alias, web_session_id=web_session_id, web_session_title=web_session_title)
        if selected_cli_type is not None:
            session_data["selected_cli_type"] = selected_cli_type
        if selected_cli_path is not None:
            session_data["selected_cli_path"] = selected_cli_path
    if codex_session_id:
        session_data["codex_session_id"] = codex_session_id
    if claude_session_id:
        session_data["claude_session_id"] = claude_session_id
    if antigravity_conversation_id:
        session_data["antigravity_conversation_id"] = antigravity_conversation_id
    if deepseek_session_id:
        session_data["deepseek_session_id"] = deepseek_session_id
    if opencode_session_id:
        session_data["opencode_session_id"] = opencode_session_id
    if isinstance(working_dir, str) and working_dir:
        session_data["working_dir"] = working_dir
    if isinstance(browse_dir, str) and browse_dir:
        session_data["browse_dir"] = browse_dir
    if isinstance(message_count, int):
        session_data["message_count"] = max(0, message_count)
    if last_activity:
        session_data["last_activity"] = last_activity
    if local_history_backend:
        session_data["local_history_backend"] = local_history_backend
    if isinstance(session_epoch, int):
        session_data["session_epoch"] = max(0, session_epoch)
    if active_conversation_id:
        session_data["active_conversation_id"] = str(active_conversation_id)
    if agent_prompt_hash_seen:
        session_data["agent_prompt_hash_seen"] = agent_prompt_hash_seen
    if isinstance(queued_chat_message, dict) and queued_chat_message:
        session_data["queued_chat_message"] = dict(queued_chat_message)
    if session_data and "local_history_backend" not in session_data:
        session_data["local_history_backend"] = LOCAL_HISTORY_BACKEND
    # legacy history is intentionally no longer persisted
    # legacy running_* and web_turn_overlays are intentionally dropped on local_v1

    if _using_sqlite():
        _get_sqlite_store().queue_upsert(
            key,
            bot_id=bot_id,
            user_id=user_id,
            agent_id=agent_id,
            payload=session_data or None,
        )
        logger.debug("已排队保存会话: bot=%s, user=%s", bot_id, user_id)
        return

    with _store_lock:
        try:
            if STORE_FILE.exists():
                with open(STORE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    data = {}
            else:
                data = {}
        except (json.JSONDecodeError, IOError):
            data = {}

        if web_session_id and not _matches_named_owner(data.get(key), bot_alias):
            raise KeyError(web_session_id)
        if not session_data:
            data.pop(key, None)
        else:
            data[key] = session_data

        try:
            _write_json_snapshots(data)
        except IOError as e:
            logger.error(f"保存会话存储文件失败: {e}")
            return

    logger.debug(f"已保存会话: bot={bot_id}, user={user_id}")


def remove_session(bot_id: int, user_id: int, agent_id: str = "main") -> bool:
    """删除指定会话的持久化存储（原子读-改-写）"""
    if _normalize_agent_id(agent_id).startswith("@"):
        return False
    key = _make_key(bot_id, user_id, agent_id)

    if _using_sqlite():
        store = _get_sqlite_store()
        if store.get(key) is None:
            return False
        store.queue_upsert(
            key,
            bot_id=bot_id,
            user_id=user_id,
            agent_id=agent_id,
            payload=None,
        )
        return True

    with _store_lock:
        if not STORE_FILE.exists():
            return False
        try:
            with open(STORE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or key not in data:
                return False
        except (json.JSONDecodeError, IOError):
            return False

        del data[key]
        try:
            _write_json_snapshots(data)
        except IOError as e:
            logger.error(f"保存会话存储文件失败: {e}")
            return False

    logger.debug(f"已删除会话: bot={bot_id}, user={user_id}")
    return True


def remove_web_session_snapshot(bot_id: int, user_id: int, session_id: str, *, bot_alias: str) -> bool:
    """Delete one named Web session snapshot owned by ``bot_alias``."""
    bot_alias = normalize_session_bot_alias(bot_alias)
    if not bot_alias or not is_web_session_id(session_id):
        return False
    key = _make_key(bot_id, user_id, "@" + session_id)
    with _store_lock:
        if _using_sqlite():
            store = _get_sqlite_store()
            return _matches_named_owner(store.get(key), bot_alias) and store.remove_session(key)
        try:
            data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        if not isinstance(data, dict) or not _matches_named_owner(data.get(key), bot_alias):
            return False
        del data[key]
        _write_json_snapshots(data)
    logger.debug("已删除命名会话: bot=%s user=%s session=%s", bot_id, user_id, session_id)
    return True


def _same_workspace_path(left: str, right: str) -> bool:
    if str(left) == str(right):
        return True
    try:
        return os.path.normcase(str(Path(left).expanduser().resolve())) == os.path.normcase(
            str(Path(right).expanduser().resolve())
        )
    except Exception:
        return False


def remove_sessions_for_workspace(
    bot_id: int,
    user_id: int,
    *,
    working_dir: str,
    agent_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    bot_alias: str = "",
) -> int:
    """删除同一 bot/user/workdir 下的持久化会话快照。"""
    bot_alias = normalize_session_bot_alias(bot_alias)
    normalized_agents = {_normalize_agent_id(agent_id) for agent_id in (agent_ids or [])}
    removed = 0

    with _store_lock:
        data = load_session_ids()

        keys_to_remove: list[str] = []
        for key, value in data.items():
            parsed = _parse_key(key)
            if parsed is None:
                continue
            item_bot_id, item_user_id, item_agent_id = parsed
            if item_bot_id != int(bot_id) or item_user_id != int(user_id):
                continue
            if item_agent_id.startswith("@") and not _matches_named_owner(value, bot_alias):
                continue
            if normalized_agents and item_agent_id not in normalized_agents:
                continue
            if not isinstance(value, dict) or not _same_workspace_path(str(value.get("working_dir") or ""), str(working_dir)):
                continue
            keys_to_remove.append(key)

        if not keys_to_remove:
            return 0
        for key in keys_to_remove:
            del data[key]
            removed += 1
        save_session_ids(data)

    logger.debug("已删除工作区会话快照: bot=%s user=%s count=%s", bot_id, user_id, removed)
    return removed


def remove_all_sessions_for_bot(bot_id: int, *, bot_alias: str = ""):
    """删除指定bot的所有会话（原子读-改-写）"""
    bot_alias = normalize_session_bot_alias(bot_alias)
    if _using_sqlite():
        _get_sqlite_store().remove_bot(bot_id, bot_alias)
        return
    prefix = f"{bot_id}:"

    with _store_lock:
        data = load_session_ids()

        keys_to_remove = [
            key for key, payload in data.items() if key.startswith(prefix)
            and (":@" not in key or _matches_named_owner(payload, bot_alias))
        ]
        if not keys_to_remove:
            return
        for key in keys_to_remove:
            del data[key]
        save_session_ids(data)

    logger.debug(f"已删除bot={bot_id}的所有会话，共{len(keys_to_remove)}个")


def rename_bot_sessions(
    old_bot_id: int, new_bot_id: int, *, old_alias: str = "", new_alias: str = "", include_legacy: bool = True,
) -> int:
    """Move legacy keys by id and named snapshots by id plus authoritative alias."""
    old_alias = normalize_session_bot_alias(old_alias)
    new_alias = normalize_session_bot_alias(new_alias)
    same_id = old_bot_id == new_bot_id
    if same_id and old_alias == new_alias:
        return 0

    def rename_payload(scope: str, source: dict, target: dict | None) -> dict | None:
        if scope.startswith("@"):
            if not new_alias or not _matches_named_owner(source, old_alias):
                return None
            if target is not None and not _matches_named_owner(target, new_alias):
                raise ValueError("named Web session target belongs to a different Bot")
            source = {**source, "bot_alias": new_alias}
        elif same_id or not include_legacy:
            return None
        return _merge_session_snapshots(source, target) if target is not None else source

    moved = 0
    sqlite_path = _session_store_sqlite_path().resolve()
    if _session_store_backend() == "sqlite" and sqlite_path.is_file():
        # A locked existing database must be retried before the new alias is published.
        store = _get_sqlite_store()
        store.ensure_ready()
        moved = store.rename_bot(old_bot_id, new_bot_id, rename_payload)
        if sqlite_path not in _sqlite_disabled_paths:
            return moved
        # This process has also been writing to the JSON fallback.
    elif _using_sqlite():
        return _get_sqlite_store().rename_bot(old_bot_id, new_bot_id, rename_payload)

    with _store_lock:
        try:
            data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return moved
        if not isinstance(data, dict):
            raise ValueError("invalid session snapshot store")
        for key, value in list(data.items()):
            parsed = _parse_key(key)
            if parsed is None or parsed[0] != old_bot_id:
                continue
            _, user_id, scope = parsed
            new_key = _make_key(new_bot_id, user_id, scope)
            renamed = rename_payload(scope, value, None if same_id else data.get(new_key))
            if renamed is not None:
                del data[key]
                data[new_key] = renamed
                moved += 1
        if moved:
            _write_json_snapshots(data)
    return moved
