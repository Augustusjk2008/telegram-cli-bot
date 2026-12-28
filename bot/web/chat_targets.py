"""Resolve a local Web session before handing a chat operation to the service."""

from __future__ import annotations

import functools
import inspect
import logging
import threading
from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from bot import config
from bot.cli import validate_cli_type
from bot.cli_params import CliParamsConfig, chat_cli_params
from bot.cluster.config import ClusterLeader
from bot.manager import MultiBotManager
from bot.models import AgentProfile, BotProfile, UserSession
from bot.platform.executables import resolve_cli_executable
from bot.sessions import (
    create_web_chat_session, get_bot_session_runtime, get_web_chat_session, list_web_chat_sessions, remove_web_chat_session,
)
from bot.web.api_common import WebApiError, get_profile_or_raise, resolve_session_bot_id
from bot.web.chat_favorite_store import ChatFavoriteStore, FavoriteScope
from bot.web.chat_store import ChatStore
from bot.web.chat_sync_events import CHAT_SYNC_REASON_CONVERSATION, publish_chat_sync

logger = logging.getLogger(__name__)


class ChatTarget(NamedTuple):
    profile: BotProfile
    agent: AgentProfile
    session: UserSession


_catalog_users: dict[tuple[int, str], int] = {}
_catalog_waiters: dict[tuple[int, str], list[Callable[[], None]]] = {}
_catalog_lock = threading.Lock()


def after_chat_catalog_change(manager: MultiBotManager, alias: str, callback: Callable[[], None]) -> None:
    key = (id(manager), alias.strip().lower())
    with _catalog_lock:
        if _catalog_users.get(key) == -1:
            _catalog_waiters.setdefault(key, []).append(callback)
            return
    callback()


@contextmanager
def reserve_chat_catalog(manager: MultiBotManager, alias: str, *, changing_owner: bool = False):
    """Session operations may overlap. A workspace move or rename requires exclusive ownership."""
    key = (id(manager), alias.strip().lower())
    with _catalog_lock:
        users = _catalog_users.get(key, 0)
        if users < 0 or (changing_owner and users):
            raise WebApiError(409, "chat_catalog_busy", "Bot 的会话或工作区正在变更，请稍后重试")
        _catalog_users[key] = -1 if changing_owner else users + 1
    try:
        yield
    finally:
        with _catalog_lock:
            if _catalog_users[key] <= 1:
                del _catalog_users[key]
            else:
                _catalog_users[key] -= 1
            waiters = _catalog_waiters.pop(key, ()) if changing_owner else ()
        for callback in waiters:
            callback()


def _local_profile(manager: MultiBotManager, alias: str) -> BotProfile:
    profile = get_profile_or_raise(manager, alias)
    if profile.remote_workspace or profile.archived:
        raise WebApiError(409, "local_chat_sessions_unavailable", "独立 Agent 仅支持本地工作区")
    return profile


def check_named_chat_owner(manager: MultiBotManager, alias: str, session: UserSession, workspace: str) -> None:
    profile = _local_profile(manager, alias)
    root = Path(profile.working_dir).resolve()
    if session.bot_alias != profile.alias or Path(workspace).resolve() != root or Path(session.working_dir).resolve() != root:
        raise WebApiError(409, "session_workdir_changed", "Agent 工作区已变化，请重新打开 Agent")


@contextmanager
def _use_chat_target(manager: MultiBotManager, alias: str, target: ChatTarget | None):
    if target is None or not target.session.web_session_id:
        yield
        return
    with reserve_chat_catalog(manager, alias):
        check_named_chat_owner(manager, alias, target.session, target.profile.working_dir)
        yield


def with_chat_target(function):
    """Keep a resolved named chat bound to its workspace until its operation completes."""
    if inspect.iscoroutinefunction(function):
        @functools.wraps(function)
        async def async_call(manager, alias, *args, **kwargs):
            with _use_chat_target(manager, alias, kwargs.get("target")):
                return await function(manager, alias, *args, **kwargs)
        return async_call

    @functools.wraps(function)
    def call(manager, alias, *args, **kwargs):
        with _use_chat_target(manager, alias, kwargs.get("target")):
            return function(manager, alias, *args, **kwargs)
    return call


def _creation_cli_path(profile: BotProfile, cli_type: str) -> str:
    configured_type, configured_path = profile.cli_type, profile.cli_path
    command = config.CLI_COMMANDS[cli_type]
    if configured_path and config.CLI_COMMANDS.get(configured_type) == command:
        return configured_path
    if config.CLI_COMMANDS.get(config.CLI_TYPE) == command:
        return config.default_cli_path(config.CLI_TYPE)
    return config.default_cli_path(cli_type)


# Benchmark target resolution may reuse the same trusted mapping without
# changing the chat-session contract.
trusted_cli_path = _creation_cli_path


def require_chat_cli_executable(command: str, cli_type: str, working_dir: str) -> str:
    resolved = resolve_cli_executable(command, working_dir)
    if not resolved:
        raise WebApiError(409, "chat_cli_unavailable", f"找不到所选工具 {cli_type} 的可执行文件")
    return resolved


def _session_cli(profile: BotProfile, session: UserSession) -> tuple[str, str]:
    selected = session.selected_cli_type
    path = session.selected_cli_path
    if selected is None and path is None:
        return profile.cli_type, profile.cli_path
    if not isinstance(selected, str) or selected not in config.CLI_COMMANDS or (
        path is not None and (not isinstance(path, str) or "\x00" in path or not Path(path).is_absolute())
    ):
        raise WebApiError(409, "invalid_session_cli", "Agent 保存的工具配置无效")
    return selected, path or config.CLI_COMMANDS[selected]


def chat_cluster_leader(profile: BotProfile, session: UserSession) -> ClusterLeader | None:
    """The CLI that this chat's child tiers without their own CLI run; None follows the Bot CLI."""
    if not session.web_session_id or (session.selected_cli_type is None and session.selected_cli_path is None):
        return None
    cli_type, cli_path = _session_cli(profile, session)
    return ClusterLeader(cli_type=cli_type, cli_path=cli_path)


def chat_session_summary(
    session_id: str, title: str, selected: str | None, profile: BotProfile, *, is_processing: bool = False,
) -> dict:
    if selected is not None and (not isinstance(selected, str) or selected not in config.CLI_COMMANDS):
        # Keep other chats accessible without echoing arbitrary corrupt snapshot data.
        selected = "unknown"
    return {
        "id": session_id, "title": title, "selected_cli_type": selected,
        "effective_cli_type": selected or profile.cli_type, "is_processing": is_processing,
    }


def list_chat_sessions(manager: MultiBotManager, alias: str, user_id: int) -> dict:
    with reserve_chat_catalog(manager, alias):
        profile = get_profile_or_raise(manager, alias)
        enabled = not (profile.remote_workspace or profile.archived)
        bot_id = resolve_session_bot_id(manager, alias)
        runtime = get_bot_session_runtime(bot_id, alias) if not profile.archived else {}
        items = [chat_session_summary(
            "main", "主 Agent", None, profile, is_processing=runtime.get("main", {}).get("is_processing", False),
        )]
        options = []
        if enabled:
            for item in list_web_chat_sessions(bot_id, alias, user_id):
                items.append(chat_session_summary(
                    item["id"], item["title"], item.get("selected_cli_type"), profile,
                    is_processing=runtime.get("@" + item["id"], {}).get("is_processing", False),
                ))
            for cli_type in config.CLI_COMMANDS:
                command = _creation_cli_path(profile, cli_type)
                available = resolve_cli_executable(command, profile.working_dir) is not None
                options.append({"cli_type": cli_type, "available": available})
    return {"enabled": bool(enabled), "items": items, "cli_options": options}


def create_chat_session(
    manager: MultiBotManager, alias: str, user_id: int, title: str, cli_type: str | None = None,
) -> dict:
    if config.UPDATE_DRAINING or config.UPDATE_REQUESTED:
        raise WebApiError(503, "update_restarting", "更新正在交接，请等待宿主重新启动")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise WebApiError(400, "invalid_session_title", "Agent 名称须为 1 至 80 个字符")
    with reserve_chat_catalog(manager, alias):
        profile = _local_profile(manager, alias)
        custom_path = None
        if cli_type is not None:
            try:
                cli_type = validate_cli_type(cli_type if isinstance(cli_type, str) else "")
            except ValueError:
                raise WebApiError(400, "invalid_cli_type", "请选择受支持的 AI 工具") from None
            command = _creation_cli_path(profile, cli_type)
            resolved = require_chat_cli_executable(command, cli_type, profile.working_dir)
            if command != config.CLI_COMMANDS[cli_type]:
                custom_path = str(Path(resolved).absolute())
        session = create_web_chat_session(
            resolve_session_bot_id(manager, alias), alias, user_id, profile.working_dir, title.strip(),
            selected_cli_type=cli_type, selected_cli_path=custom_path,
        )
        return chat_session_summary(session.web_session_id, session.web_session_title, cli_type, profile)


def delete_chat_session(
    manager: MultiBotManager, alias: str, user_id: int, session_id: str, *,
    cluster_busy: Callable[[UserSession], bool] | None = None,
    retire_cluster: Callable[[UserSession], None] | None = None,
) -> dict:
    """Delete an idle named chat together with its history and favorites; the default chat stays.

    ``cluster_busy`` reports child tasks the chat still runs, which block the deletion like
    its own turn. ``retire_cluster`` drops the chat's cluster state before its history goes.
    """
    if session_id == "main":
        raise WebApiError(400, "main_session_undeletable", "主 Agent 不能删除")
    with reserve_chat_catalog(manager, alias):
        profile = _local_profile(manager, alias)
        bot_id = resolve_session_bot_id(manager, alias)
        try:
            session = get_web_chat_session(bot_id, alias, user_id, profile.working_dir, session_id)
        except KeyError:
            raise WebApiError(404, "session_not_found", "Agent 不存在") from None
        with session._lock:
            if (session.is_processing or session.endless_mode or session.process is not None
                    or session._lifecycle_operation or session._control_stop_task is not None):
                raise WebApiError(409, "chat_session_busy", "该 Agent 正在处理任务，请先停止或等待完成")
            if cluster_busy is not None and cluster_busy(session):
                raise WebApiError(409, "chat_session_busy", "该 Agent 的子任务仍在运行，请先停止或等待完成")
            # Never cleared: requests that already resolved this object must not start a turn on it.
            session._lifecycle_operation = "deleted"
        try:
            remove_web_chat_session(bot_id, alias, user_id, session_id)
        except BaseException:
            with session._lock:
                session._lifecycle_operation = ""
            raise
        scope = session.storage_scope
        deleted_count = deleted_favorite_count = 0
        if retire_cluster is not None:
            try:
                # Needs the chat's conversations, so it runs before they are deleted.
                retire_cluster(session)
            except Exception:
                logger.warning("清理已删除 Agent 的集群状态失败 alias=%s session=%s", alias, session_id, exc_info=True)
        try:
            deleted_count = ChatStore(Path(session.working_dir)).delete_conversations_for_workspace(
                bot_id=session.bot_id, user_id=session.user_id, working_dir=session.working_dir, agent_id=scope,
            )
            deleted_favorite_count = ChatFavoriteStore(session.working_dir).delete_favorites_for_scope(FavoriteScope(
                bot_id=session.bot_id, user_id=session.user_id, agent_id=scope, bot_alias=session.bot_alias,
            ))
        except Exception:
            # The chat is already gone from every catalog; leftover rows are unreachable.
            logger.warning("清理已删除 Agent 的记录失败 alias=%s session=%s", alias, session_id, exc_info=True)
    publish_chat_sync(alias, "main", CHAT_SYNC_REASON_CONVERSATION)
    return {"id": session_id, "deleted_count": deleted_count, "deleted_favorite_count": deleted_favorite_count}


def resolve_named_chat_target(
    manager: MultiBotManager, alias: str, user_id: int, session_id: str,
) -> ChatTarget:
    with reserve_chat_catalog(manager, alias):
        profile = _local_profile(manager, alias)
        try:
            session = get_web_chat_session(
                resolve_session_bot_id(manager, alias), alias, user_id, profile.working_dir, session_id,
            )
        except KeyError:
            raise WebApiError(404, "session_not_found", "Agent 不存在") from None
        if Path(session.working_dir).resolve() != Path(profile.working_dir).resolve():
            raise WebApiError(409, "session_workdir_changed", "Agent 工作目录已变化，请在 Bot 管理中确认工作区")
        cli_type, cli_path = _session_cli(profile, session)
        params = chat_cli_params(profile.cli_params, profile.cli_type, cli_type)
        # The Bot's cluster switch and physical slots apply to every chat: a named chat
        # forms its own team, and its child tasks share the slots with the other chats.
        profile = deepcopy(replace(
            profile, cli_type=cli_type, cli_path=cli_path,
            cli_params=CliParamsConfig(**{cli_type: params}),
        ))
        return ChatTarget(profile, profile.get_agent("main"), session)
