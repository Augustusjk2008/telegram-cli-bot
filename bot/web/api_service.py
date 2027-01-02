"""Web 模式共享服务层。"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import functools
import hmac
import inspect
import json
import logging
import math
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, aclosing, asynccontextmanager, contextmanager, nullcontext
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, AsyncIterator, Awaitable, Callable, Optional, TypeVar

from bot import app_settings
from bot.claude_done import ClaudeDoneDetector, build_claude_done_session, strip_claude_done_sentinel
from bot.agents import build_agent_prompt_input
from bot.chat_rename import ChatRenamePending
from bot.chat_identity import chat_session_user_id
from bot.cli_params import (
    CliParamsConfig,
    DEEPSEEK_MODEL_OPTIONS,
    MODEL_OPTION_NONE,
    antigravity_model_effort,
    clamp_unsafe_cli_params,
    get_cli_output_limits,
    get_cli_model_options,
    get_default_params,
    get_params_schema,
    normalize_deepseek_selection,
    normalize_deepseek_value,
    normalize_opencode_selection,
    normalize_opencode_value,
    normalize_cli_model_options,
    visible_params,
    with_global_extra_args,
)
from bot.cluster.config import (
    CLUSTER_CHILD_ENV,
    CLUSTER_CLI_TYPES,
    MODEL_TIER_KEYS,
    TIER_EDITOR_ENV,
    ClusterExecutionSnapshot,
    ClusterLeader,
    ClusterTierConfig,
    accepts_reasoning_effort,
    configured_cluster_tier,
    leader_tier_selection,
    patch_bot_cluster_config,
    resolve_cluster_cli,
    resolve_cluster_execution,
    with_cluster_tier,
)
from bot.cluster.runtime import (
    ClusterRuntime,
    ClusterRunRequest,
    ClusterToolError,
    derive_cluster_run_id,
    set_task_change_listener,
)
from bot.cluster.team_service import ClusterTeamService
from bot.agent_providers.catalog import MANAGED_CLI_TYPES
from bot.agent_providers.choices import (
    apply_tier, linked_depths, look_up_services, provider_catalog, require_service, service_of_tier, used_model_and_effort,
    usual_models,
)
from bot.agent_providers.codex_models import (
    cached_codex_native_models, discover_codex_native_models, is_codex_official_default,
)
from bot.agent_providers.failures import classify_failure
from bot.agent_providers.launch import default_by_name, names_by_route, normalize_provider_choice, route_in_use
from bot.agent_providers.store import ProviderError, get_provider_store, saves_choice
from bot.agent_providers.turns import default_for_open_chat, find_turn_service, move_codex_thread, note_turn_result
from bot.cluster.tier_selection import (
    check_tier_revision, patched_tier, public_tier_settings, read_tier_request, tier_summary, validate_tier_selection,
)
from bot.cluster.setup import (
    CLUSTER_MCP_SERVER_NAME,
    build_cli_install_command,
    build_cli_remove_command,
    build_cli_verify_command,
    CLUSTER_MCP_TOOL_NAMES,
    ensure_antigravity_mcp_config,
    get_antigravity_mcp_config_path,
    get_deepseek_mcp_patch_path,
    get_opencode_mcp_config_path,
    inspect_antigravity_mcp_config,
    prepare_cluster_mcp_launcher,
    remove_antigravity_mcp_config,
    write_claude_cluster_mcp_config,
    write_deepseek_child_patch,
    write_deepseek_mcp_patch,
    write_opencode_mcp_config,
)
from bot.git_runtime import apply_git_fsmonitor_disabled_env
from bot.prompts import render_prompt
from bot import config
from bot.config import CLI_MODEL_OPTIONS, WEB_PORT
try:
    from bot.deepseek_cli import discover_deepseek_catalog
except ImportError:
    discover_deepseek_catalog = None
from bot.opencode_cli import (
    OPENCODE_DEFAULT_EFFORT_OPTIONS,
    ORBIT_OPENCODE_ARCHIVED_FLAG,
    ORBIT_OPENCODE_MCP_FLAG,
    ORBIT_OPENCODE_NO_SUBAGENTS_FLAG,
    discover_opencode_catalog,
    estimate_opencode_catalog_cost,
    format_opencode_model_spec,
    get_opencode_model_context_window,
)
from bot.cli import (
    AntigravityJsonStreamParser,
    ClaudeJsonStreamParser,
    CodexJsonStreamParser,
    DeepSeekJsonStreamParser,
    OpenCodeJsonStreamParser,
    build_cli_command,
    cli_data_provider,
    normalize_cli_type,
    parse_antigravity_model_options,
    resolve_cli_executable,
    should_mark_claude_session_initialized,
    should_reset_claude_session,
    should_reset_codex_session,
    should_suggest_reset_codex_session,
)
from bot.codex_usage import (
    record_claude_rate_limit_capture as _record_claude_rate_limit_capture,
    record_codex_rate_limit_capture as _record_codex_rate_limit_capture,
    start_claude_rate_limit_capture as _start_claude_rate_limit_capture,
    start_codex_rate_limit_capture as _start_codex_rate_limit_capture,
)
from bot.cost_stats import (
    cost_stats_enabled as _cost_stats_enabled,
    record_turn_cost as _record_turn_cost,
)
from bot.manager import MultiBotManager
from bot.messages import msg
from bot.model_pricing import estimate_usage_cost
from bot.models import AgentProfile, BotProfile, EXECUTION_MODE_CLI, UserSession
from .chat_translation import (
    AWAITING_DECISION_KEY,
    ChatInputCancelled, cancel_input_preparation, check_chat_stopped,
    input_is_preparing, input_translation_pending, prepare_chat_input, retry_failed_input_translation,
    skip_pending_input_translation,
    submit_answer_translation, translate_chat_input, translation_snapshot, wait_for_input_decision,
)
from bot.scheduler import notify_bot_removed as notify_scheduler_bot_removed
from bot.platform.output import strip_ansi_escape
from bot.platform.executables import build_executable_invocation
from bot.platform.processes import (
    ProcessTreeHandle,
    attach_process_tree,
    build_chat_cli_process_kwargs,
    build_hidden_process_kwargs,
    resume_suspended_process,
    terminate_process_tree_sync,
)
from bot.platform.subprocess_streams import close_process_streams
from bot.plugins.mcp_injection import has_plugin_mcp_servers, with_plugin_mcp_servers
from bot.remote_workspace import get_remote_workspace_service
from bot.sessions import (
    align_session_paths,
    clear_bot_sessions,
    get_bot_session_runtime,
    get_bot_sessions,
    get_or_create_session,
    get_web_chat_session,
    list_web_chat_sessions,
    reset_session,
    sessions,
    sessions_lock,
    update_bot_working_dir,
)
from bot.utils import is_dangerous_command, split_command_argv
from bot.web.chat_history_service import ChatHistoryService, StreamingPersistenceBuffer, restore_conversation_binding
from bot.web.native_history_builder import native_transcript_signature
from bot.web.chat_queue import (
    notify_bot_chat_slot_released,
    notify_chat_queue_read,
    notify_chat_session_released,
    queue_state as chat_queue_state,
)
from bot.web.chat_sync_events import (
    CHAT_SYNC_REASON_CLUSTER,
    CHAT_SYNC_REASON_CONVERSATION,
    CHAT_SYNC_REASON_PROGRESS,
    CHAT_SYNC_REASON_TURN_FINISHED,
    CHAT_SYNC_REASON_TURN_STARTED,
    publish_chat_sync,
)
from bot.web.chat_targets import (
    ChatTarget, after_chat_catalog_change, chat_cluster_leader, chat_session_summary, check_named_chat_owner,
    delete_chat_session, require_chat_cli_executable, reserve_chat_catalog, resolve_named_chat_target,
    with_chat_target,
)
from bot.web.chat_favorite_store import ChatFavoriteStore, FavoriteScope, build_favorite_item
from bot.web.async_chat_store import run_chat_store_io
from bot.web.chat_store import ChatStore, is_cli_history_provider
from bot.web.cli_context_usage import (
    get_antigravity_statusline_telemetry_path,
    record_claude_context_windows,
    resolve_cli_context_usage,
)
from bot.web.cli_turn_cost import CliTurnCost
from bot.web.codex_file_changes import CodexFileChanges
from bot.web.diagnostics import diag_log_event, diag_log_slow
from bot.web.native_history_adapter import (
    consume_stream_trace_chunk,
    consume_stream_trace_event,
    create_stream_trace_state,
)
from bot.web.plan_mode import (
    PLAN_MODE_TASK_MODE,
    build_plan_execution_prompt,
    build_plan_mode_prompt,
    is_plan_execution_prompt,
    save_execution_plan,
    save_remote_execution_plan,
)
from bot.web.api_common import (
    AuthContext,
    WebApiError,
    _raise,
    _require_capability,
    get_chat_session_for_alias,
    get_profile_or_raise,
    get_session_for_alias,
    resolve_session_bot_id,
)

_CODEX_EMPTY_PARSED: dict[str, Optional[str]] = {
    "thread_id": None,
    "completed_text": None,
    "delta_text": None,
    "error_text": None,
}

from bot.web.auth_store import CAP_RUN_PLUGINS, CAP_TERMINAL_EXEC, CAP_VIEW_PLUGINS, CAP_WRITE_FILES
from bot.web.files_service import (
    change_working_directory,
    compress_directory,
    copy_path,
    create_directory,
    create_workdir_directory,
    create_text_file,
    delete_chat_attachment,
    delete_path,
    display_browser_directory as _display_browser_directory,
    ensure_path_within_base_dir as _ensure_path_within_base_dir,
    get_browser_directory as _get_browser_directory,
    get_chat_attachment_image,
    get_directory_listing,
    get_file_metadata,
    get_working_directory,
    invalidate_workspace_indexes as _invalidate_workspace_indexes,
    is_windows_drive_root as _is_windows_drive_root,
    is_windows_drives_virtual_root as _is_windows_drives_virtual_root,
    list_directory_entries as _list_directory_entries,
    list_directory_entry_items as _list_directory_entry_items,
    looks_like_windows_path as _looks_like_windows_path,
    move_path,
    normalize_windows_drive_root as _normalize_windows_drive_root,
    read_file_content,
    require_real_browser_directory as _require_real_browser_directory,
    resolve_browser_target_path as _resolve_browser_target_path,
    reveal_directory_tree,
    rename_path,
    save_chat_attachment,
    save_chat_attachment_from_chunks,
    save_uploaded_file,
    save_uploaded_file_from_chunks,
    write_file_content,
)
from bot.web.plugin_api_service import (
    dispose_plugin_view,
    get_plugin_artifact,
    get_plugin_view_window,
    install_plugin,
    install_plugins_from_path,
    install_plugin_runtime,
    invoke_plugin_action,
    list_installable_plugins,
    list_plugins,
    open_plugin_view,
    render_plugin_view,
    resolve_plugin_file_target,
    update_plugin,
    uninstall_plugin,
)
from bot.web.terminal_actions import (
    TerminalActionConfigConflict,
    TerminalActionValidationError,
    load_terminal_actions_config,
    resolve_terminal_action,
    save_terminal_actions_config,
    serialize_terminal_actions_config,
)

logger = logging.getLogger(__name__)
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ResultT = TypeVar("_ResultT")
_CLUSTER_RUNTIME = ClusterRuntime()
_CLUSTER_TEAM_SERVICE = ClusterTeamService()
# Child task state shows in the main conversation's team dock; tell open pages when it changes.
set_task_change_listener(lambda alias: publish_chat_sync(alias, "main", CHAT_SYNC_REASON_CLUSTER))


def _publishes_conversation_sync(function: Callable[..., Awaitable[_ResultT]]) -> Callable[..., Awaitable[_ResultT]]:
    """After a conversation or session change succeeds, hint other pages of that session to sync."""
    signature = inspect.signature(function)
    function = with_chat_target(function)

    @functools.wraps(function)
    async def wrapper(*args: Any, **kwargs: Any) -> _ResultT:
        result = await function(*args, **kwargs)
        try:
            arguments = signature.bind_partial(*args, **kwargs).arguments
            publish_chat_sync(
                str(arguments.get("alias") or ""),
                str(arguments.get("agent_id") or "main"),
                CHAT_SYNC_REASON_CONVERSATION,
            )
        except Exception:  # pragma: no cover - a hint must never fail the operation
            logger.debug("发布会话变更同步提示失败", exc_info=True)
        return result

    return wrapper


@dataclass
class _ClusterRunControl:
    semaphore: asyncio.Semaphore
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    task_handles: dict[str, asyncio.Task[Any]] = field(default_factory=dict)
    cancel_requested: bool = False
    stop_holds: int = 0


_CLUSTER_RUN_CONTROLS: dict[str, _ClusterRunControl] = {}
_CLUSTER_SLOT_LOCKS: dict[tuple[asyncio.AbstractEventLoop, str, int, str], asyncio.Lock] = {}


def _cluster_slot_lock(alias: str, user_id: int, agent_id: str) -> asyncio.Lock:
    """One child task at a time per physical slot, whichever chat's team queued it."""
    key = (
        asyncio.get_running_loop(),
        str(alias or "").strip().lower(),
        int(user_id),
        str(agent_id or "").strip().lower(),
    )
    return _CLUSTER_SLOT_LOCKS.setdefault(key, asyncio.Lock())


def _is_cluster_parent_session(session: UserSession) -> bool:
    """The default chat and every named chat can lead a cluster; child slot sessions cannot."""
    return session.agent_id == "main"


_WINDOWS_DRIVES_VIRTUAL_ROOT = "::windows-drives::"
_WINDOWS_DRIVES_DISPLAY_ROOT = "盘符列表"
_WINDOWS_DRIVE_ROOT_RE = re.compile(r"^[A-Za-z]:[\\/]*$")
_WINDOWS_STYLE_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
WORKDIR_CHANGE_REQUIRES_RESET = "workdir_change_requires_reset"
WORKDIR_CHANGE_BLOCKED_PROCESSING = "workdir_change_blocked_processing"
CODEX_DONE_QUIET_SECONDS = 0.5
CODEX_TERMINATE_GRACE_SECONDS = 1.0
CLI_CONTEXT_USAGE_RESOLVE_TIMEOUT_SECONDS = 0.25
CLI_STATUS_MIN_INTERVAL_SECONDS = 0.25
CLI_LIVE_TRACE_MAX_EVENTS = 2000
_CLI_CONTEXT_USAGE_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cli-context-usage")
_NATIVE_TRACE_RECONCILE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="native-trace-reconcile")
@dataclass
class CliAttemptState:
    """单次 CLI 尝试的会话状态。"""

    cli_session_id: Optional[str]
    resume_session: bool
    codex_session_id: Optional[str] = None


@dataclass
class _ChatRunRequest:
    bot_alias: str
    user_id: int
    text: str
    visible_text: str | None = None
    task_mode: str = "standard"
    task_payload: dict[str, Any] | None = None
    endless_mode: bool = False
    endless_group_id: str = ""
    endless_parent_message_id: str = ""
    # Preserve fixed prompts from the Continue button and cluster completion notices.
    skip_input_translation: bool = False
    # Only Web turns have someone who can answer when the question's translation fails.
    ask_on_input_translation_failure: bool = False
    actor_user_id: int | None = None
    actor_account_id: str | None = None
    actor_username: str | None = None


def _new_stage_durations() -> dict[str, int]:
    return {"cli_ms": 0, "trace_ms": 0, "db_ms": 0}


def _is_plan_request(request: _ChatRunRequest | None) -> bool:
    return bool(request is not None and request.task_mode == PLAN_MODE_TASK_MODE)


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalize_stream_protocol_version(value: Any) -> int:
    return 2 if type(value) is int and value == 2 else 1


def _compact_cli_done_event(event: dict[str, Any], stream_protocol_version: int) -> dict[str, Any]:
    if normalize_stream_protocol_version(stream_protocol_version) != 2:
        return event
    message = event.get("message")
    output = event.get("output")
    if isinstance(message, dict) and isinstance(output, str) and output and message.get("content") == output:
        event.pop("output", None)
    return event


def _build_chat_run_request(
    alias: str,
    user_id: int,
    user_text: str,
    *,
    task_mode: str = "standard",
    task_payload: dict[str, Any] | None = None,
    endless_mode: bool = False,
    endless_group_id: str = "",
    endless_parent_message_id: str = "",
    skip_input_translation: bool = False,
    ask_on_input_translation_failure: bool = False,
    visible_text: str | None = None,
    actor: dict[str, Any] | None = None,
) -> _ChatRunRequest:
    normalized_task_mode = task_mode if task_mode in {"standard", PLAN_MODE_TASK_MODE} else "standard"
    if normalized_task_mode == PLAN_MODE_TASK_MODE and is_plan_execution_prompt(user_text):
        normalized_task_mode = "standard"
    shared_user_id = chat_session_user_id(user_id)
    actor_data = dict(actor or {})
    return _ChatRunRequest(
        bot_alias=alias,
        user_id=shared_user_id,
        text=user_text,
        visible_text=visible_text if visible_text is not None else user_text,
        task_mode=normalized_task_mode,
        task_payload=task_payload,
        endless_mode=bool(endless_mode),
        endless_group_id=str(endless_group_id or "").strip(),
        endless_parent_message_id=str(endless_parent_message_id or "").strip(),
        skip_input_translation=bool(skip_input_translation),
        ask_on_input_translation_failure=bool(ask_on_input_translation_failure),
        actor_user_id=_optional_int(actor_data.get("user_id")),
        actor_account_id=str(actor_data.get("account_id") or "").strip() or None,
        actor_username=str(actor_data.get("username") or "").strip() or None,
    )


def _actor_from_request(request: _ChatRunRequest | None) -> dict[str, Any] | None:
    if request is None:
        return None
    actor: dict[str, Any] = {}
    if request.actor_user_id is not None:
        actor["user_id"] = request.actor_user_id
    if request.actor_account_id:
        actor["account_id"] = request.actor_account_id
    if request.actor_username:
        actor["username"] = request.actor_username
    return actor or None


def get_chat_session_for_alias(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
) -> tuple[BotProfile, AgentProfile, UserSession]:
    profile = get_profile_or_raise(manager, alias)
    shared_user_id = chat_session_user_id(user_id)
    normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
    try:
        agent = profile.get_agent(normalized_agent_id)
    except KeyError:
        _raise(404, "agent_not_found", "未找到 agent")
    if normalized_agent_id == "main":
        return profile, agent, get_session_for_alias(manager, alias, shared_user_id)
    session = get_or_create_session(
        bot_id=resolve_session_bot_id(manager, alias),
        bot_alias=alias,
        user_id=shared_user_id,
        default_working_dir=profile.working_dir,
        agent_id=agent.id,
    )
    return profile, agent, align_session_paths(session, profile.working_dir)


def _clear_all_native_sessions_locked(session: UserSession) -> bool:
    _release_codex_server(session)
    changed = bool(
        session.codex_session_id
        or session.claude_session_id
        or session.antigravity_conversation_id
        or session.deepseek_session_id
        or session.opencode_session_id
        or session.claude_session_initialized
    )
    session.codex_session_id = None
    session.claude_session_id = None
    session.antigravity_conversation_id = None
    session.deepseek_session_id = None
    session.opencode_session_id = None
    session.claude_session_initialized = False
    session._cluster_prompt_state = None
    return changed


def _get_chat_store(session: UserSession) -> ChatStore:
    store = ChatStore(Path(session.working_dir))
    shared_user_id = chat_session_user_id(session.user_id)
    if not store.has_shared_user_migration_marker(session.bot_id, shared_user_id):
        store.migrate_conversations_to_shared(session.bot_id, shared_user_id)
    return store


def _get_chat_history_service(session: UserSession) -> ChatHistoryService:
    store = _get_chat_store(session)
    return ChatHistoryService(store)


def _history_service_for_execution_mode(session: UserSession, execution_mode: str) -> ChatHistoryService:
    return ChatHistoryService(_get_chat_store(session))


def _resolve_requested_execution_mode(execution_mode: str, profile: BotProfile) -> str:
    if str(execution_mode or "").strip().lower() not in {"", EXECUTION_MODE_CLI}:
        _raise(400, "invalid_execution_mode", "仅支持 CLI 执行模式")
    return EXECUTION_MODE_CLI


def _resolve_chat_execution_mode(profile: BotProfile, execution_mode: str, session: UserSession) -> str:
    resolved = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        conversation_id = str(session.active_conversation_id or "").strip()
    if conversation_id:
        try:
            provider = _get_chat_store(session).get_conversation_native_provider(conversation_id)
        except KeyError:
            pass
        else:
            _ensure_conversation_execution_mode({"native_provider": provider}, resolved)
    return resolved


def _current_conversation_execution_mode(profile: BotProfile, session: UserSession) -> str:
    return EXECUTION_MODE_CLI


_UNSPECIFIED_CONVERSATION = object()


def _check_expected_conversation(session: UserSession, expected: Any) -> None:
    if expected is _UNSPECIFIED_CONVERSATION:
        return
    if (str(session.active_conversation_id or "").strip() or None) != expected:
        _raise(409, "conversation_changed", "当前会话已变化，请刷新面板后重试")


def _finish_control_execution(session: UserSession, execution_id: str | None) -> None:
    with session._lock:
        if session._execution_id != execution_id:
            return
        session._execution_id = None
        session._execution_turn_id = None
        session._execution_mode = ""
        session._steer_requires_unsafe_cli = False


def _require_update_admission() -> None:
    if config.UPDATE_DRAINING or config.UPDATE_REQUESTED:
        _raise(503, "update_restarting", "更新正在交接，请等待宿主重新启动")


@dataclass
class BotChatSlot:
    manager: MultiBotManager
    alias: str
    scope: str
    active: bool = True


_bot_chat_counts: dict[tuple[int, str], int] = {}
_capacity_blocked_wakeups: dict[tuple[int, str], set[str]] = {}
_bot_chat_counts_lock = threading.Lock()


@contextmanager
def reserve_bot_chat_slot(
    manager: MultiBotManager, profile: BotProfile, scope: str = "main", *, session: UserSession | None = None,
):
    """Hold a local text-turn slot. A schedule takes it before switching its conversation."""
    if profile.remote_workspace:
        yield None
        return
    key = (id(manager), profile.alias)
    with reserve_chat_catalog(manager, profile.alias):
        if session is not None and session.web_session_id:
            check_named_chat_owner(manager, profile.alias, session, profile.working_dir)
        with _bot_chat_counts_lock:
            active = _bot_chat_counts.get(key, 0)
            if active >= profile.cluster.max_parallel_agents:
                _raise(409, "bot_chat_capacity", f"此 Bot 已有 {active} 个 Agent 运行，请在其结束后重试")
            _bot_chat_counts[key] = active + 1
        slot = BotChatSlot(manager, profile.alias, scope)
        try:
            yield slot
        finally:
            slot.active = False
            with _bot_chat_counts_lock:
                _bot_chat_counts[key] -= 1
                if not _bot_chat_counts[key]:
                    del _bot_chat_counts[key]
                wakeups = _capacity_blocked_wakeups.pop(key, ())
            for run_id in wakeups:
                asyncio.get_running_loop().call_soon(_schedule_cluster_parent_wakeup, manager, run_id)
            notify_bot_chat_slot_released(profile.alias)


def _bot_chat_slot(
    manager: MultiBotManager, session: UserSession, profile: BotProfile, reserved: BotChatSlot | None = None,
):
    if reserved is None:
        return reserve_bot_chat_slot(manager, profile, session.storage_scope, session=session)
    if (not reserved.active or reserved.manager is not manager
            or reserved.alias != profile.alias or reserved.scope != session.storage_scope):
        raise ValueError("chat slot does not belong to this session")
    return nullcontext(reserved)


@contextmanager
def _session_lifecycle_scope(
    session: UserSession, *, conversation_change: bool = False,
    expected_conversation_id: Any = _UNSPECIFIED_CONVERSATION,
):
    """Reserve a shared session across async preparation and conversation-store IO."""
    with session._lock:
        _require_update_admission()
        _check_expected_conversation(session, expected_conversation_id)
        if (session.is_processing or getattr(session, "_lifecycle_operation", "")
                or getattr(session, "_control_stop_task", None) is not None):
            if conversation_change:
                _raise(409, "conversation_switch_blocked", "当前会话忙碌，请等待任务或会话操作完成")
            _raise(409, "session_busy", msg("chat", "busy"))
        session._lifecycle_operation = "conversation" if conversation_change else "chat"
        token = session._lifecycle_token = uuid.uuid4().hex
        if not conversation_change:
            session._execution_id = f"exec_{token}"
            session._execution_turn_id = None
            session.stop_requested = False
    try:
        yield
    finally:
        with session._lock:
            if session._lifecycle_token == token:
                session._lifecycle_operation = ""
                session._lifecycle_token = ""
                if not conversation_change:
                    _finish_control_execution(session, f"exec_{token}")
        notify_chat_session_released(session)


def _set_endless_session_state(
    session: UserSession,
    *,
    active: bool,
    attempt: int = 0,
    group_id: str = "",
    retry_at_ms: int = 0,
    processing: bool | None = None,
) -> None:
    """Keep endless-mode ownership on the server session while a run is alive."""
    with session._lock:
        session.endless_mode = bool(active)
        session.endless_attempt = max(0, int(attempt or 0)) if active else 0
        session.endless_group_id = group_id if active else ""
        session.endless_retry_at_ms = retry_at_ms if active else 0
        if processing is not None:
            session.is_processing = processing


def get_file_browser_directory(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = _require_real_browser_directory(_get_browser_directory(session))
    return {"working_dir": browser_dir}


def build_session_snapshot(profile: BotProfile, session: UserSession) -> dict[str, Any]:
    return {
        **_get_chat_history_service(session).build_session_snapshot(profile, session),
        "session_epoch": max(0, int(getattr(session, "session_epoch", 0) or 0)),
    }


def _build_capabilities(is_main: bool) -> list[str]:
    capabilities = ["session", "history", "chat", "exec", "files"]
    if is_main:
        capabilities.append("admin")
    return capabilities


def _build_run_status(manager: MultiBotManager, alias: str, profile: BotProfile) -> str:
    if alias == manager.main_profile.alias:
        return "configured"
    return "configured" if profile.enabled and not profile.archived else "stopped"


def _agent_summary_with_runtime(
    profile: BotProfile,
    agent: AgentProfile,
    runtime_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    runtime = runtime_map.get(agent.id, {})
    return {
        **agent.to_dict(),
        "is_main": agent.id == "main",
        "is_processing": bool(runtime.get("is_processing", False)),
        "message_count": max(0, int(runtime.get("message_count", 0) or 0)),
        "active_conversation_id": str(runtime.get("active_conversation_id") or ""),
    }


def _build_agent_status_items(
    profile: BotProfile,
    runtime_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        _agent_summary_with_runtime(profile, agent, runtime_map)
        for agent in profile.normalized_agents()
    ]


def _cluster_role_names(run: Any | None) -> dict[str, str]:
    if run is None:
        return {}
    team = getattr(run, "team", None)
    assignments = team.get("assignments") if isinstance(team, dict) else []
    if not isinstance(assignments, list):
        return {}
    return {
        str(item.get("agent_id") or "").strip().lower(): str(item.get("name") or "").strip()
        for item in assignments
        if isinstance(item, dict)
        and str(item.get("agent_id") or "").strip()
        and str(item.get("name") or "").strip()
    }


def _build_activity_summary(
    agent_items: list[dict[str, Any]],
    cluster_role_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    busy_agents = [item for item in agent_items if item.get("is_processing")]
    busy_agent_ids = [str(item.get("id") or "main") for item in busy_agents]
    busy_agent_names = [
        (cluster_role_names or {}).get(agent_id)
        or str(item.get("name") or agent_id or "agent")
        for item, agent_id in zip(busy_agents, busy_agent_ids)
    ]
    return {
        "activity_status": "busy" if busy_agents else "idle",
        "busy_agent_ids": busy_agent_ids,
        "busy_agent_names": busy_agent_names,
        "busy_agent_count": len(busy_agents),
        "is_processing": bool(busy_agents),
    }


def build_bot_summary(
    manager: MultiBotManager,
    alias: str,
    user_id: Optional[int] = None,
    *,
    profile: Optional[BotProfile] = None,
    session: Optional[UserSession] = None,
    runtime_map: dict[str, dict[str, Any]] | None = None,
    named_view: bool = False,
) -> dict[str, Any]:
    profile = profile or get_profile_or_raise(manager, alias)
    run_status = _build_run_status(manager, alias, profile)
    service_status = "offline" if run_status in {"stopped", "offline"} else "online"
    remote_workspace_status = (
        get_remote_workspace_service().connection_status(profile.remote_workspace)
        if profile.remote_workspace else None
    )
    remote_workspace_mcp = None
    if profile.remote_workspace:
        from bot.remote_workspace.chat import inspect_remote_mcp_config
        remote_workspace_mcp = inspect_remote_mcp_config(profile)
    bot_id = resolve_session_bot_id(manager, alias)

    # 优先使用共享聊天 session 的工作目录（如果已建立）
    working_dir = profile.working_dir
    current_session = session
    if user_id is not None and not profile.archived:
        try:
            current_session = session or get_session_for_alias(manager, alias, chat_session_user_id(user_id))
            if current_session and current_session.working_dir:
                working_dir = current_session.working_dir
        except Exception:
            # 如果获取 session 失败，使用 profile 的工作目录
            pass
    if runtime_map is None:
        runtime_map = {} if profile.archived else get_bot_session_runtime(bot_id, alias)
    agent_items = _build_agent_status_items(profile, runtime_map)
    busy_chat_sessions = [
        chat_session_summary(
            item["web_session_id"], item["web_session_title"], item["selected_cli_type"], profile, is_processing=True,
        )
        for item in runtime_map.values() if item.get("web_session_id") and item["is_processing"]
    ]
    if runtime_map.get("main", {}).get("is_processing"):
        busy_chat_sessions.insert(0, chat_session_summary("main", "主 Agent", None, profile, is_processing=True))
    if busy_chat_sessions:
        # Older clients count the physical main agent once, even when several chats are busy.
        agent_items[0]["is_processing"] = True
    active_cluster_run = None
    if user_id is not None and current_session is not None and profile.cluster.enabled:
        try:
            active_cluster_run = _find_active_cluster_run_for_session(alias, user_id, current_session)
        except Exception:
            # 集群状态只用于展示，读取失败时仍返回普通 agent 活动状态。
            pass
    activity = _build_activity_summary(agent_items, _cluster_role_names(active_cluster_run))
    latest_answer_completed_at = ""
    latest_answer_terminal_at = ""
    latest_answer_preview = ""
    if not profile.archived:
        latest_answer_store = ChatStore(Path(working_dir))
        latest_answer_user_id = chat_session_user_id(user_id) if user_id is not None else None
        if latest_answer_user_id is not None:
            latest_answer_store.migrate_conversations_to_shared(bot_id, latest_answer_user_id)
        excluded_endless_group_ids = [
            str(item.get("endless_group_id") or "")
            for scope, item in runtime_map.items()
            if scope == "main" or str(scope).startswith("@")
        ]
        if latest_answer_user_id is None:
            latest_answer_completed_at, latest_answer_terminal_at = latest_answer_store.get_latest_answer_times(
                bot_id=bot_id,
                user_id=None,
                exclude_endless_group_ids=excluded_endless_group_ids,
            )
        else:
            latest_answer_completed_at, latest_answer_terminal_at, latest_answer_preview = latest_answer_store.get_latest_answer_summary(
                bot_id=bot_id,
                user_id=latest_answer_user_id,
                exclude_endless_group_ids=excluded_endless_group_ids,
            )

    named_chat = named_view or bool(getattr(session, "web_session_id", ""))
    cluster = profile.cluster.to_dict()
    if named_chat:
        # Like the Bot's own executable, the tiers' host paths stay out of named chat views.
        for tier_config in cluster.get("tier_configs", {}).values():
            tier_config.pop("cli_path", None)
    return {
        "alias": profile.alias,
        "display_name": profile.display_name,
        "enabled": profile.enabled,
        "cli_type": profile.cli_type,
        **({} if named_chat else {"cli_path": profile.cli_path}),
        "working_dir": working_dir,
        "archived": profile.archived,
        **({"remote_workspace": dict(profile.remote_workspace)} if profile.remote_workspace else {}),
        **({"remote_workspace_mcp": remote_workspace_mcp} if remote_workspace_mcp else {}),
        "prompt_presets": [dict(item) for item in profile.prompt_presets],
        "global_prompt_presets": app_settings.get_global_prompt_presets(manager.app_settings_file),
        "is_main": alias == manager.main_profile.alias,
        "status": run_status,
        "service_status": service_status,
        **({"remote_workspace_status": remote_workspace_status} if remote_workspace_status else {}),
        "cluster": cluster,
        "last_answer_completed_at": latest_answer_completed_at,
        "last_answer_terminal_at": latest_answer_terminal_at,
        "last_answer_preview": latest_answer_preview,
        **activity,
        "busy_chat_sessions": busy_chat_sessions,
        "capabilities": _build_capabilities(alias == manager.main_profile.alias),
    }


def list_bots(
    manager: MultiBotManager,
    user_id: Optional[int] = None,
    *,
    profiles: Mapping[str, BotProfile] | None = None,
) -> list[dict[str, Any]]:
    if profiles is None:
        profiles = {manager.main_profile.alias: manager.main_profile, **manager.managed_profiles}
    main_alias = manager.main_profile.alias
    aliases = [main_alias, *sorted(alias for alias in profiles if alias != main_alias)]
    return [build_bot_summary(manager, alias, user_id, profile=profiles[alias]) for alias in aliases]


def list_archived_bots(manager: MultiBotManager) -> list[dict[str, Any]]:
    return [build_bot_summary(manager, alias, profile=profile)
            for alias, profile in sorted(manager.load_archived_profiles().items())]


@with_chat_target
def get_overview(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    can_chat_send: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    from bot.codex_server.voice import voice_capability
    voice = voice_capability(
        enabled=config.TCB_CODEX_SERVER_VOICE_ENABLED,
        cli_type=normalize_cli_type(profile.cli_type),
        execution_mode=resolved_execution_mode,
        can_send=can_chat_send,
        valid_session=not session.web_session_id and session.agent_id == str(agent_id or "main").strip().lower(),
    )
    bot_id = resolve_session_bot_id(manager, alias)
    active_cluster_run = _find_active_cluster_run_for_session(alias, user_id, session)
    active_cluster_status = (
        _CLUSTER_RUNTIME.build_status(active_cluster_run.run_id)
        if active_cluster_run is not None
        else None
    )
    history_service = _history_service_for_execution_mode(session, resolved_execution_mode)
    session_snapshot = history_service.build_session_snapshot(profile, session)
    session_snapshot["session_epoch"] = max(0, int(getattr(session, "session_epoch", 0) or 0))
    runtime_map = get_bot_session_runtime(bot_id, alias)
    child_view = isinstance(target, ClusterChildView)
    if child_view:
        # A named chat's child view lists only the viewed slot, in the state of its pinned
        # conversation, and keeps host paths out like the chat's own views.
        session_snapshot.pop("cli_path", None)
        agent_items = [item for item in _build_agent_status_items(profile, {session.agent_id: {
            "is_processing": session_snapshot["is_processing"],
            "message_count": session.message_count,
            "active_conversation_id": session.active_conversation_id,
        }}) if item["id"] == session.agent_id]
    elif session.web_session_id:
        # A named chat addresses only its own main agent (listed first); its team's child
        # tasks show through active_cluster_run.
        agent_items = _build_agent_status_items(profile, {"main": runtime_map.get(session.storage_scope, {})})[:1]
    else:
        agent_items = _build_agent_status_items(profile, runtime_map)
    notify_chat_queue_read(session)
    return {
        "chat_queue": chat_queue_state(session),
        "bot": {
            **build_bot_summary(manager, alias, user_id, session=session, runtime_map=runtime_map, named_view=child_view),
            "execution_mode": resolved_execution_mode,
            "voice": voice,
        },
        "voice": voice,
        "session": session_snapshot,
        "agents": agent_items,
        "active_agent_id": session.agent_id,
        "active_cluster_run": (
            {
                "run_id": active_cluster_run.run_id,
                "status": active_cluster_run.status,
                # Task outputs are read on demand through the cluster tasks endpoint;
                # the overview is polled, so it only carries task status.
                "tasks": _CLUSTER_RUNTIME.build_task_status(active_cluster_run.run_id, include_output=False),
                "team": active_cluster_status["team"],
                "team_revision": active_cluster_status["team_revision"],
                "capacity": active_cluster_status["capacity"],
                "free_slots": active_cluster_status["free_slots"],
                "slots": active_cluster_status["slots"],
            }
            if active_cluster_run is not None
            else None
        ),
    }


def list_agents(manager: MultiBotManager, alias: str, user_id: int | None = None) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    bot_id = resolve_session_bot_id(manager, alias)
    return {"items": _build_agent_status_items(profile, get_bot_session_runtime(bot_id, alias))}


def _cluster_token_path() -> Path:
    return _cluster_mcp_config_path().with_name("token")


def _cluster_launcher_path() -> Path:
    launcher_name = "tcb-cluster-mcp.cmd" if sys.platform.startswith("win") else "tcb-cluster-mcp.sh"
    return _cluster_mcp_config_path().parent.parent / "bin" / launcher_name


def _cluster_mcp_config_path() -> Path:
    from bot.cluster.setup import get_cluster_mcp_config_path
    return get_cluster_mcp_config_path()


def _cluster_target_cli_types(profile: BotProfile) -> list[str]:
    """Return the deduplicated CLI entries used by the main Bot and tiers."""
    active = _profile_cluster_active_cli_type(profile)
    result: list[str] = []
    for candidate in [active, normalize_cli_type(profile.cli_type), *[
        str(getattr(config, "cli_type", "") or "").strip().lower()
        for config in (profile.cluster.tier_configs or {}).values()
    ]]:
        if candidate in CLUSTER_CLI_TYPES:
            if candidate not in result:
                result.append(candidate)
    return result or [normalize_cli_type(profile.cli_type)]


def _cluster_bridge_url() -> str:
    return f"http://127.0.0.1:{WEB_PORT}"


def verify_cluster_mcp_request(request_headers: dict[str, str]) -> None:
    auth = str(request_headers.get("Authorization") or "")
    if not auth.startswith("Bearer "):
        _raise(401, "cluster_mcp_unauthorized", "cluster MCP 未授权")
    token = auth.removeprefix("Bearer ").strip()
    token_path = _cluster_token_path()
    try:
        expected = token_path.read_text(encoding="utf-8").strip()
    except OSError:
        _raise(401, "cluster_mcp_unauthorized", "cluster MCP token 不存在")
    if not token or not expected or not hmac.compare_digest(token, expected):
        _raise(401, "cluster_mcp_unauthorized", "cluster MCP 未授权")


def _cluster_cli_path(profile: BotProfile, cli_type: str) -> str:
    normalized = normalize_cli_type(cli_type)
    if normalized == normalize_cli_type(profile.cli_type) and profile.cli_path:
        return str(profile.cli_path)
    for tier_config in (profile.cluster.tier_configs or {}).values():
        if str(getattr(tier_config, "cli_type", "") or "").strip().lower() != normalized:
            continue
        configured = str(getattr(tier_config, "cli_path", "") or "").strip()
        if configured:
            return configured
    return config.default_cli_path(normalized)


def _cluster_runtime_mcp_status() -> dict[str, str]:
    launcher_path = _cluster_launcher_path()
    config_path = _cluster_mcp_config_path()
    token_path = _cluster_token_path()
    if not launcher_path.exists() or not config_path.exists():
        return {"state": "launcher_missing", "message": "未生成运行配置"}
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"state": "broken", "message": f"运行配置无效: {exc}"}
    if str(config.get("server_name") or "") != CLUSTER_MCP_SERVER_NAME:
        return {"state": "stale", "message": "运行配置需更新"}
    configured_token_path = Path(str(config.get("token_file") or token_path))
    if not configured_token_path.exists():
        return {"state": "broken", "message": "运行 token 不存在"}
    return {"state": "runtime_ready", "message": "运行态可用"}


def _cluster_inactive_target_status() -> dict[str, str]:
    return {"state": "not_checked", "message": "未使用"}


def _cluster_unsupported_target_status() -> dict[str, str]:
    return {"state": "unsupported", "message": "Antigravity CLI 暂不支持集群 MCP"}


def _cluster_mcp_target_status(profile: BotProfile, cli_type: str, *, active_cli_type: str) -> dict[str, Any]:
    if cli_type != active_cli_type:
        return _cluster_inactive_target_status()
    if cli_type == "deepseek":
        return {
            **_cluster_runtime_mcp_status(),
            "config_path": str(get_deepseek_mcp_patch_path()),
            "scope": "cluster turn",
            "allowed_tools": list(CLUSTER_MCP_TOOL_NAMES),
        }
    if cli_type == "opencode":
        return {
            **_cluster_runtime_mcp_status(),
            "config_path": str(get_opencode_mcp_config_path()),
            "scope": "cluster turn",
            "allowed_tools": list(CLUSTER_MCP_TOOL_NAMES),
        }
    if cli_data_provider(cli_type) == "antigravity":
        launcher_path = _cluster_launcher_path()
        inspected = inspect_antigravity_mcp_config(profile.working_dir, launcher_path)
        return {
            "state": str(inspected.get("state") or "not_checked"),
            "message": str(inspected.get("message") or ""),
            "config_path": str(inspected.get("config_path") or get_antigravity_mcp_config_path(profile.working_dir)),
            "allowed_tools": list(inspected.get("allowed_tools") or CLUSTER_MCP_TOOL_NAMES),
            "scope": "workspace",
        }
    cli_path = _cluster_cli_path(profile, cli_type)
    return _cached_cluster_cli_probe(cli_type, cli_path)


# `<cli> mcp get` takes 1-2 s per CLI and the Bot manager reads cluster status every time
# it opens, so keep a result briefly. Setup preparation and config saves drop the cache.
_CLUSTER_CLI_PROBE_TTL_SECONDS = 30.0
_CLUSTER_CLI_PROBE_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_CLUSTER_CLI_PROBE_LOCK = threading.Lock()


def _invalidate_cluster_cli_probes() -> None:
    with _CLUSTER_CLI_PROBE_LOCK:
        _CLUSTER_CLI_PROBE_CACHE.clear()


def _cached_cluster_cli_probe(cli_type: str, cli_path: str) -> dict[str, Any]:
    key = (cli_type, str(cli_path or ""))
    now = time.monotonic()
    with _CLUSTER_CLI_PROBE_LOCK:
        cached = _CLUSTER_CLI_PROBE_CACHE.get(key)
        if cached is not None and now - cached[0] < _CLUSTER_CLI_PROBE_TTL_SECONDS:
            return dict(cached[1])
    result = _probe_cluster_cli_mcp(cli_type, cli_path)
    with _CLUSTER_CLI_PROBE_LOCK:
        _CLUSTER_CLI_PROBE_CACHE[key] = (time.monotonic(), dict(result))
    return result


def _probe_cluster_cli_mcp(cli_type: str, cli_path: str) -> dict[str, Any]:
    command = build_cli_verify_command(cli_type, cli_path)
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=config.build_cli_environment(),
            **build_hidden_process_kwargs(),
        )
    except FileNotFoundError:
        return {"state": "cli_missing", "message": f"未找到 {cli_type}"}
    except subprocess.TimeoutExpired:
        return {"state": "broken", "message": "检测超时"}
    except OSError as exc:
        return {"state": "broken", "message": str(exc)}

    output = f"{completed.stdout or ''}\n{completed.stderr or ''}".strip()
    if completed.returncode == 0 and CLUSTER_MCP_SERVER_NAME in output:
        if "enabled: false" in output.lower():
            return {"state": "broken", "message": "已安装但未启用"}
        return {"state": "installed", "message": "已安装"}
    runtime_status = _cluster_runtime_mcp_status()
    if runtime_status["state"] == "runtime_ready":
        return runtime_status
    if "not found" in output.lower() or "no mcp" in output.lower() or completed.returncode != 0:
        return {"state": "mcp_missing", "message": "未安装"}
    return {"state": "mcp_missing", "message": "未安装"}


def _profile_cluster_active_cli_type(profile: BotProfile) -> str:
    try:
        return normalize_cli_type(profile.cli_type)
    except ValueError:
        return ""


def get_cluster_status(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    active_cli_type = _profile_cluster_active_cli_type(profile)
    target_cli_types = _cluster_target_cli_types(profile)
    target_statuses = {
        cli_type: (
            _cluster_mcp_target_status(profile, cli_type, active_cli_type=cli_type)
            if cli_type in target_cli_types
            else _cluster_inactive_target_status()
        )
        for cli_type in ("codex", "codex_server", "claude", "deepseek", "opencode", "antigravity")
    }
    return {
        "enabled": bool(profile.cluster.enabled),
        "model_tiers": dict(profile.cluster.model_tiers),
        "reasoning_efforts": dict(profile.cluster.reasoning_efforts),
        "tier_configs": {
            tier: profile.cluster.tier_configs[tier].to_dict()
            for tier in MODEL_TIER_KEYS
        },
        "mcp": {
            "server_name": CLUSTER_MCP_SERVER_NAME,
            "active_cli_type": active_cli_type,
            "target_cli_types": target_cli_types,
            "tools": list(CLUSTER_MCP_TOOL_NAMES),
            "runtime": _cluster_runtime_mcp_status(),
            **target_statuses,
            "targets": target_statuses,
            "by_cli_type": target_statuses,
        },
        "agents": [
            {
                "id": agent.id,
                "name": agent.name,
                "enabled": agent.enabled,
                "allow_cluster": agent.cluster.allow_cluster,
                "allow_write": agent.cluster.allow_write,
                "session_policy": agent.cluster.session_policy,
                "timeout_seconds": agent.cluster.timeout_seconds,
            }
            for agent in profile.normalized_agents()
            if agent.id != "main"
        ],
    }


def prepare_cluster_setup(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    _invalidate_cluster_cli_probes()
    profile = get_profile_or_raise(manager, alias)
    active_cli_type = _profile_cluster_active_cli_type(profile)
    launcher = prepare_cluster_mcp_launcher(
        home_dir=Path.home(),
        repo_root=_REPO_ROOT,
        bridge_url=_cluster_bridge_url(),
    )
    target_setups: list[dict[str, Any]] = []
    for cli_type in _cluster_target_cli_types(profile):
        cli_path = _cluster_cli_path(profile, cli_type) if cli_type in CLUSTER_CLI_TYPES else ""
        entry: dict[str, Any] = {"cli_type": cli_type}
        if cli_type == "antigravity":
            setup = ensure_antigravity_mcp_config(profile.working_dir, launcher.launcher_path)
            entry.update({
                "install_command": [],
                "verify_command": build_cli_verify_command(cli_type, cli_path),
                "remove_command": [],
                "workspace_mcp_config_path": setup["config_path"],
                "workspace_mcp_scope": "workspace",
                "mcp_allowed_tools": list(setup.get("allowed_tools") or CLUSTER_MCP_TOOL_NAMES),
                "mcp_setup_state": "conflict" if setup.get("conflict") else "installed",
                "statusline_command": [sys.executable, str(_REPO_ROOT / "bot" / "antigravity_statusline.py")],
                "code": "cluster_mcp_config_conflict" if setup.get("conflict") else "",
                "message": setup.get("message") or "Antigravity 工作区 MCP 已配置",
            })
        elif cli_type == "deepseek":
            patch_path = write_deepseek_mcp_patch(
                working_dir=profile.working_dir,
                repo_root=_REPO_ROOT,
            )
            entry.update({
                "install_command": [],
                "verify_command": [],
                "remove_command": [],
                "deepseek_patch_path": str(patch_path),
                "mcp_setup_state": "runtime",
                "mcp_setup_snippet": "DeepSeek Harness 集群轮次会自动注入 tcb-cluster MCP，无需修改 Harness 全局配置。",
                "message": "DeepSeek Harness 集群 MCP 已准备，下一次集群轮次会自动加载。",
            })
        elif cli_type == "opencode":
            mcp_path = write_opencode_mcp_config(
                working_dir=profile.working_dir,
                repo_root=_REPO_ROOT,
            )
            entry.update({
                "install_command": [],
                "verify_command": [],
                "remove_command": [],
                "opencode_mcp_path": str(mcp_path),
                "mcp_setup_state": "runtime",
                "mcp_setup_snippet": "OpenCode V2 集群轮次会通过 OPENCODE_CONFIG_CONTENT 自动注入 tcb-cluster MCP，无需修改用户配置。",
                "message": "OpenCode 集群 MCP 已准备，下一次集群轮次会自动加载。",
            })
        else:
            entry.update({
                "install_command": build_cli_install_command(
                    cli_type=cli_type,
                    cli_path=cli_path,
                    launcher_path=launcher.launcher_path,
                ),
                "verify_command": build_cli_verify_command(cli_type, cli_path),
                "remove_command": build_cli_remove_command(cli_type, cli_path),
            })
        target_setups.append(entry)

    primary = next((item for item in target_setups if item["cli_type"] == active_cli_type), target_setups[0])
    return {
        **launcher.to_dict(),
        **primary,
        "targets": target_setups,
    }


def _validate_cluster_deepseek_tiers(
    profile: BotProfile,
    cluster: Any,
    tiers: Sequence[str] = MODEL_TIER_KEYS,
    changed: Collection[str] = MODEL_TIER_KEYS,
) -> None:
    """Validate configured DeepSeek tier selections when a catalog is available.

    A saved tier leaves out a depth that it cannot use where it runs now; nobody can choose such a one.
    """
    for tier in tiers:
        tier_config = (cluster.tier_configs or {}).get(tier)
        if tier_config is None:
            continue
        effective_cli_type = str(tier_config.cli_type or profile.cli_type or "").strip().lower()
        if effective_cli_type != "deepseek":
            continue
        provider = str(tier_config.provider or "").strip()
        model = str(tier_config.model or "").strip()
        reasoning_effort = (normalize_deepseek_value(tier_config.reasoning_effort) or "").lower()
        if not provider and not model and not reasoning_effort:
            continue
        candidate = copy.copy(profile)
        candidate.cli_type, candidate.cli_path = resolve_cluster_cli(profile, tier_config)
        base_params = candidate.cli_params.get_params("deepseek")
        if reasoning_effort and tier not in changed:
            reasoning_effort = resolve_cluster_execution(profile, tier, selection=tier_config).reasoning_effort.lower()
        service = provider or route_in_use("deepseek", base_params, profile.working_dir)
        if not accepts_reasoning_effort("deepseek", reasoning_effort, service):
            raise ValueError(f"DeepSeek 档位 {tier} 的 reasoning_effort 无效")
        catalog = _get_deepseek_catalog(candidate, base_params)
        allowed_providers = {
            str(item or "").strip()
            for item in catalog.get("_allowed_providers", [])
            if str(item or "").strip()
        }
        if provider and allowed_providers and provider not in allowed_providers:
            raise ValueError(f"DeepSeek provider 无效: {provider}")
        provider_key = provider or catalog.get("selected_provider") or str(base_params.get("provider") or "").strip()
        allowed_models = catalog.get("_allowed_models_by_provider", {}).get(provider_key, [])
        if model and allowed_models and model not in {str(item or "").strip() for item in allowed_models}:
            raise ValueError(f"DeepSeek 模型不属于 provider {provider_key or '当前 provider'}: {model}")
        model_efforts = catalog.get("_model_efforts_by_provider", {}).get(provider_key, {})
        allowed_efforts = model_efforts.get(model, catalog.get("_allowed_reasoning_efforts_by_provider", {}).get(provider_key, []))
        if reasoning_effort and allowed_efforts:
            if reasoning_effort not in {str(item or "").strip().lower() for item in allowed_efforts}:
                raise ValueError(f"DeepSeek provider {provider_key or '当前 provider'} 不支持思考深度: {reasoning_effort}")


async def update_cluster_config(manager: MultiBotManager, alias: str, data: dict[str, Any]) -> dict[str, Any]:
    try:
        async with _CLUSTER_TEAM_SERVICE.bot_lock(alias), get_provider_store().guard.saving():
            source = data.get("cluster") if isinstance(data.get("cluster"), dict) else data
            profile = get_profile_or_raise(manager, alias)
            next_config = patch_bot_cluster_config(profile.cluster, source)
            changed_tiers = [
                tier for tier in MODEL_TIER_KEYS
                if configured_cluster_tier(next_config, tier) != configured_cluster_tier(profile.cluster, tier)
            ]
            for tier in changed_tiers:
                selection = await asyncio.to_thread(
                    _as_listed, profile, tier, configured_cluster_tier(next_config, tier), from_page=True,
                )
                next_config = with_cluster_tier(next_config, tier, selection)
            validation_profile = copy.copy(profile)
            validation_profile.cluster = next_config
            validation_mode = EXECUTION_MODE_CLI
            if not next_config.enabled:
                validation_profile.remote_workspace = {}
            # A saved tier may have lost its model or depth to a change elsewhere, and that must not
            # keep the others from being saved.
            enabling = next_config.enabled and not profile.cluster.enabled
            checked_tiers = MODEL_TIER_KEYS if enabling else changed_tiers
            for tier in checked_tiers:
                resolve_cluster_execution(
                    validation_profile,
                    tier,
                    execution_mode=validation_mode,
                )
            await asyncio.to_thread(
                _validate_cluster_deepseek_tiers, validation_profile, next_config, checked_tiers, changed_tiers,
            )
            current_uses_antigravity = (
                normalize_cli_type(profile.cli_type) == "antigravity"
                or any(
                    str(getattr(item, "cli_type", "") or "").strip().lower() == "antigravity"
                    for item in (profile.cluster.tier_configs or {}).values()
                )
            )
            next_uses_antigravity = any(
                str(getattr(item, "cli_type", "") or "").strip().lower() == "antigravity"
                for item in (next_config.tier_configs or {}).values()
            )
            remove_antigravity_config = (
                not next_config.enabled
                and (bool(profile.cluster.enabled) or current_uses_antigravity or next_uses_antigravity)
            )
            current_size = max(1, int(profile.cluster.max_parallel_agents or 1))
            target_size = max(1, int(next_config.max_parallel_agents or 1))
            if target_size < current_size:
                slot_agent_ids = [agent.id for agent in profile.normalized_agents() if agent.id != "main"]
                blockers = ChatStore(Path(profile.working_dir)).list_cluster_resize_blockers(
                    bot_id=resolve_session_bot_id(manager, alias),
                    slot_agent_ids=slot_agent_ids,
                    target_size=target_size,
                )
                has_pending_tasks = _CLUSTER_RUNTIME.has_pending_tasks(bot_alias=alias)
                if blockers or has_pending_tasks:
                    minimum_size = max(
                        [target_size, *[int(item.get("minimum_size") or target_size) for item in blockers]],
                    )
                    if has_pending_tasks:
                        minimum_size = max(minimum_size, current_size)
                    _raise(
                        409,
                        "cluster_resize_blocked",
                        "仍有会话编组或运行中子任务占用目标范围之外的槽位",
                        {
                            "code": "cluster_resize_blocked",
                            "target_size": target_size,
                            "minimum_size": minimum_size,
                            "blockers": blockers,
                            **({"active_tasks": True} if has_pending_tasks else {}),
                        },
                    )
            cluster = await manager.update_bot_cluster(alias, next_config.to_dict())
            if remove_antigravity_config:
                try:
                    remove_antigravity_mcp_config(profile.working_dir)
                except (OSError, ValueError, TimeoutError):
                    logger.warning("清理 Antigravity MCP 配置失败 working_dir=%s", profile.working_dir, exc_info=True)
    except ValueError as exc:
        _raise(400, "invalid_cluster_config", str(exc))
    _invalidate_cluster_cli_probes()
    # The status check runs CLI subprocesses; keep them off the event loop.
    return {"cluster": cluster, "status": await asyncio.to_thread(get_cluster_status, manager, alias)}


def get_cluster_task_status(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    run_id: str,
    *,
    task_ids: list[str] | None = None,
    include_output: bool = True,
    include_messages: bool = False,
    message_limit: int = 20,
) -> dict[str, Any]:
    user_id = chat_session_user_id(user_id)
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if run is None or run.bot_alias != alias or run.user_id != user_id:
        _raise(404, "cluster_run_not_found", "未找到集群任务")
    _ = get_profile_or_raise(manager, alias)
    return _CLUSTER_RUNTIME.build_task_status(
        run_id,
        task_ids,
        include_output=include_output,
        include_messages=include_messages,
        message_limit=message_limit,
    )


def _cluster_task_wait_seconds(payload: dict[str, Any]) -> float:
    raw = payload.get("wait_seconds", payload.get("waitSeconds", 0))
    try:
        seconds = float(raw)
    except (TypeError, ValueError):
        seconds = 0.0
    return max(0.0, min(60.0, seconds))


def _cluster_wait_seconds(payload: dict[str, Any]) -> float:
    raw = payload.get("wait_seconds", payload.get("waitSeconds", 60))
    try:
        seconds = float(raw)
    except (TypeError, ValueError):
        seconds = 60.0
    return max(1.0, min(300.0, seconds))


def _cluster_task_message_limit(payload: dict[str, Any]) -> int:
    raw = payload.get("message_limit", payload.get("messageLimit", 20))
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        limit = 20
    return max(1, min(100, limit))


def _cluster_after_sequence(payload: dict[str, Any], run_id: str) -> int:
    if "after_sequence" in payload or "afterSequence" in payload:
        raw = payload.get("after_sequence", payload.get("afterSequence", 0))
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0
    return _CLUSTER_RUNTIME.agent_message_read_sequence(run_id)


async def _wait_for_cluster_tasks_if_requested(
    run_id: str,
    task_ids: list[str] | None,
    wait_seconds: float,
) -> None:
    if wait_seconds <= 0:
        return
    await _CLUSTER_RUNTIME.wait_for_task_change(run_id, task_ids, wait_seconds)


def _cluster_parent_session(manager: MultiBotManager, run: Any) -> UserSession:
    """The chat that leads ``run``: the default chat, or the named chat that started it."""
    session_id = str(getattr(run, "parent_session_id", "") or "").strip()
    if not session_id:
        return get_chat_session_for_alias(manager, run.bot_alias, run.user_id, "main")[2]
    profile = get_profile_or_raise(manager, run.bot_alias)
    try:
        return get_web_chat_session(
            resolve_session_bot_id(manager, run.bot_alias),
            run.bot_alias,
            run.user_id,
            profile.working_dir,
            session_id,
        )
    except KeyError:
        raise ClusterToolError("cluster_team_changed", "主会话所在的 Agent 已删除") from None


def _cluster_parent_target(manager: MultiBotManager, run: Any) -> ChatTarget:
    """Resolve the leading chat for a new turn, with a named chat's own tool and owner checks."""
    session_id = str(getattr(run, "parent_session_id", "") or "").strip()
    if not session_id:
        return ChatTarget(*get_chat_session_for_alias(manager, run.bot_alias, run.user_id, "main"))
    return resolve_named_chat_target(manager, run.bot_alias, run.user_id, session_id)


def _cluster_leader(manager: MultiBotManager, run: Any, profile: BotProfile) -> ClusterLeader | None:
    """The CLI that the leading named chat runs; tiers without a CLI inherit it, or the Bot CLI when None."""
    if not str(getattr(run, "parent_session_id", "") or "").strip():
        return None
    return chat_cluster_leader(profile, _cluster_parent_session(manager, run))


def _chat_store_for_cluster_run(manager: MultiBotManager, run: Any) -> ChatStore:
    return _get_chat_store(_cluster_parent_session(manager, run))


def _active_main_conversation_for_cluster_run(manager: MultiBotManager, run: Any) -> str:
    return str(_cluster_parent_session(manager, run).active_conversation_id or "").strip()


def _cluster_parent_turn_snapshot(manager: MultiBotManager, run: Any) -> tuple[str, str]:
    parent_conversation_id = str(run.main_conversation_id or "").strip()
    if not parent_conversation_id:
        return "", ""
    try:
        session = _cluster_parent_session(manager, run)
    except Exception:
        return parent_conversation_id, ""
    with session._lock:
        return parent_conversation_id, str(session._execution_turn_id or "").strip()


def _require_current_cluster_team(manager: MultiBotManager, run: Any) -> None:
    parent_conversation_id = str(run.main_conversation_id or "").strip()
    if not parent_conversation_id:
        return
    if _active_main_conversation_for_cluster_run(manager, run) != parent_conversation_id:
        raise ClusterToolError("cluster_team_changed", "主会话已切换，请在当前会话重新委派")
    state = _chat_store_for_cluster_run(manager, run).get_conversation_team(parent_conversation_id)
    if int(state.get("cluster_team_revision") or 0) != int(run.team_revision or 0):
        _raise(
            409,
            "cluster_run_changed",
            "编组已更新，请改用当前 run_id 后重试",
            {
                "run_id": derive_cluster_run_id(
                    parent_conversation_id,
                    max(0, int(state.get("cluster_team_revision") or 0)),
                ),
            },
        )


def _as_listed(
    profile: BotProfile, tier: str, selection: ClusterTierConfig, *, from_page: bool = False,
) -> ClusterTierConfig:
    """What a tier saves that was changed to ``selection``.

    A page can be older than the removal of a service; the main agent only picks from the present list.
    """
    before, cli_type = configured_cluster_tier(profile.cluster, tier), selection.cli_type or profile.cli_type
    if (before.cli_type or profile.cli_type, before.provider, before.model) == (cli_type, selection.provider, selection.model):
        # An older name without a service keeps its meaning while only the depth changes.
        return selection
    selection = _with_listed_service(profile, cli_type, replace(selection, model_efforts={}))
    if from_page and cli_type == "opencode":
        look_up_services(cli_type, profile.working_dir)
        require_service(service_of_tier(
            cli_type, profile.cli_params.opencode, provider=selection.provider, model=selection.model,
            folder=profile.working_dir,
        ))
    return selection


def _with_listed_service(profile: BotProfile, cli_type: str, selection: ClusterTierConfig) -> ClusterTierConfig:
    """Complete an OpenCode or Harness model picked now with its depths and with the service whose list it is from.

    OpenRouter names its models like ``deepseek/v4``, and to OpenCode that alone means DeepSeek itself.
    """
    if cli_type not in ("opencode", "deepseek") or not selection.model:
        return selection
    target = copy.copy(profile)
    target.cli_type, target.cli_path = resolve_cluster_cli(profile, selection)
    read = _get_opencode_catalog if cli_type == "opencode" else _get_deepseek_catalog
    params = profile.cli_params.get_params(cli_type)
    catalog = read(target, params)
    service = selection.provider or catalog["selected_provider"]
    if selection.model not in catalog["model_options_by_provider"].get(service, ()):
        return selection
    route = route_in_use(cli_type, params, profile.working_dir)
    if cli_type == "opencode" and ("/" in selection.model or route != service):
        # A launch could not tell the service from the model alone.
        selection = replace(selection, provider=service)
    depths = catalog.get("_depths_by_model", {}).get(service, {}).get(selection.model)
    if depths is None:
        return selection
    # The Bot can move to another service later. The Harness finds one that nobody chose by itself, without a name here.
    return replace(selection, model_efforts=dict.fromkeys(sorted({service, selection.provider or route}), tuple(depths)))


def _cluster_tier_options(
    profile: BotProfile, tier: str, selection: ClusterTierConfig, *, validate: bool,
    leader: ClusterLeader | None = None,
) -> dict[str, Any]:
    effective = leader_tier_selection(profile, selection, leader)
    cli_type = effective.cli_type or (leader.cli_type if leader is not None else profile.cli_type)
    options: dict[str, Any] = {
        "cli_type": cli_type, "availability": "available", "provider": "",
        "default_model": "", "default_reasoning_effort": "",
        "models": [], "reasoning_efforts": [], "reasoning_efforts_by_model": {},
    }
    try:
        cli_type, cli_path = resolve_cluster_cli(profile, selection, leader)
    except ValueError as exc:
        if validate:
            raise ClusterToolError("cluster_tier_invalid", str(exc)) from exc
        return {**options, "availability": "unsupported", "reason": str(exc)}
    if not resolve_cli_executable(cli_path, profile.working_dir):
        options["availability"] = "missing"
    else:
        # Discover using the trusted executable and Bot parameters. Feeding the
        # proposed model into discovery would add it to some fallback catalogs.
        target = copy.copy(profile)
        target.cli_type, target.cli_path = cli_type, cli_path
        params = profile.cli_params.get_params(cli_type)
        schema, catalog = _cli_selection_schema(target, params)
        # What a tier inherits; at another service than the Bot's, that service decides.
        inherited = dict(params)
        if tier_provider := normalize_deepseek_value(effective.provider):
            with contextlib.suppress(ValueError):
                apply_tier(cli_type, inherited, provider=tier_provider)
        inherited_effort = inherited.get("reasoning_effort" if "reasoning_effort" in schema else "effort")
        if used := used_model_and_effort(cli_type, inherited):
            inherited["model"], inherited_effort = used
        models = _deepseek_catalog_list(schema["model"]["enum"])
        efforts = _deepseek_catalog_list((schema.get("reasoning_effort") or schema["effort"])["enum"])
        provider = tier_provider or catalog.get("selected_provider") or ""
        default_model = normalize_deepseek_value(inherited.get("model")) or ""
        if cli_type == "antigravity":
            options["reasoning_efforts_by_model"] = {
                name: [effort] if (effort := antigravity_model_effort(name)) else []
                for name in dict.fromkeys([*models, default_model]) if name
            }
        if catalog:
            options["catalog_status"] = catalog["catalog_status"]
            if catalog["catalog_status"] == _DEEPSEEK_CATALOG_AVAILABLE:
                if provider and provider not in catalog["_catalog_provider_ids"]:
                    options.update(availability="unsupported", reason=f"The configured {cli_type} provider is unavailable.")
                models = catalog["model_options_by_provider"].get(provider, [])
                depths = catalog.get("_depths_by_model", catalog["_model_efforts_by_provider"])
                options["reasoning_efforts_by_model"] = dict(depths.get(provider, {}))
                efforts = catalog["reasoning_efforts_by_provider"].get(provider) or efforts
                if not default_model and provider == catalog.get("selected_provider"):
                    default_model = catalog.get("selected_model") or ""
                default_model = default_model or catalog["_default_models_by_provider"].get(provider, "")
            else:
                # A failed Harness lookup can label its built-in model suggestions
                # with the current provider. Those names need not exist there.
                base_provider = normalize_deepseek_value(params.get("provider")) or ""
                known_models = [default_model] if provider == base_provider else []
                if not provider and isinstance(CLI_MODEL_OPTIONS, Mapping):
                    known_models.extend(get_cli_model_options(CLI_MODEL_OPTIONS, cli_type) or [])
                saved = configured_cluster_tier(profile.cluster, tier)
                if ((saved.cli_type or profile.cli_type) == cli_type and saved.cli_path == selection.cli_path
                        and (normalize_deepseek_value(saved.provider) or base_provider) == provider):
                    known_models.append(saved.model)
                models = _deepseek_catalog_list(known_models)
        options.update(provider=provider, default_model=default_model, models=models, reasoning_efforts=efforts)
        options["default_reasoning_effort"] = normalize_deepseek_value(inherited_effort) or ""
        if cli_type == "antigravity" and default_model:
            options["default_reasoning_effort"] = antigravity_model_effort(default_model) or ""
    if validate:
        try:
            execution = resolve_cluster_execution(profile, tier, selection=selection, leader=leader)
        except ValueError as exc:
            raise ClusterToolError("cluster_tier_invalid", str(exc), options) from exc
        validate_tier_selection(effective, execution, options)
    return options


def _require_cluster_tier_editor(
    manager: MultiBotManager, run: Any, run_id: str, editor: str, *, expected_execution: str = "",
) -> str:
    if run.run_id != run_id:
        _raise(409, "cluster_run_changed", "Use the current run_id.", {"run_id": run.run_id})
    expected = _CLUSTER_RUNTIME.tier_editor(run_id)
    if not expected or not editor.isascii() or not hmac.compare_digest(editor, expected):
        _raise(403, "cluster_tier_edit_forbidden", "Only the active main agent can edit the Bot's child tiers.")
    _require_update_admission()
    _require_cluster_run_control_ready(run_id)
    _require_current_cluster_team(manager, run)
    session = _cluster_parent_session(manager, run)
    with session._lock:
        execution_id = session._execution_id
        active = session.is_processing and not session.stop_requested and execution_id
    if run.status != "running" or not active or (expected_execution and execution_id != expected_execution):
        _raise(409, "cluster_tier_edit_inactive", "The main agent's turn has ended.")
    return execution_id


async def _cluster_tier_tool(
    manager: MultiBotManager, run: Any, run_id: str, payload: dict[str, Any], *, editing: bool, editor: str,
) -> dict[str, Any]:
    execution_id = _require_cluster_tier_editor(manager, run, run_id, editor) if editing else ""
    tier, patch = read_tier_request(payload, editing=editing)
    profile = copy.deepcopy(get_profile_or_raise(manager, run.bot_alias))
    # A tier without a CLI runs the CLI of the chat that leads this run.
    leader = _cluster_leader(manager, run, profile)
    data = {"run_id": run_id, "scope": "bot", "cli_types": sorted(CLUSTER_CLI_TYPES)}
    if not tier:
        tiers = await asyncio.to_thread(
            lambda: {key: tier_summary(profile, key, leader=leader) for key in MODEL_TIER_KEYS},
        )
        return {**data, "tiers": tiers}
    if editing:
        check_tier_revision(profile, tier, payload["expected_revision"], patch.get("cli_type"), leader=leader)
    selection = patched_tier(profile, tier, patch, leader=leader)
    if editing:
        selection = await asyncio.to_thread(_as_listed, profile, tier, selection)
    options = await asyncio.to_thread(
        _cluster_tier_options, profile, tier, selection, validate=editing, leader=leader,
    )
    if editing:
        def require_current_turn() -> None:
            _require_cluster_tier_editor(manager, run, run_id, editor, expected_execution=execution_id)

        async with (
            _CLUSTER_TEAM_SERVICE.bot_lock(run.bot_alias),
            _CLUSTER_TEAM_SERVICE.conversation_lock(run.bot_alias, run.user_id, run.main_conversation_id),
            get_provider_store().guard.saving(),
        ):
            try:
                data["changed"] = await manager.update_cluster_tier(
                    run.bot_alias, tier, selection, payload["expected_revision"],
                    require_current_turn=require_current_turn, leader=leader,
                )
            except OSError:
                logger.exception("Could not save cluster tier %s for %s", tier, run.bot_alias)
                _raise(500, "cluster_tier_save_failed", "The host could not save the tier settings.")
            profile = copy.deepcopy(get_profile_or_raise(manager, run.bot_alias))
    summary = await asyncio.to_thread(tier_summary, profile, tier, selection.cli_type, leader=leader)
    return {**data, "model_tier": tier, **summary, "options": options}


async def handle_cluster_mcp_tool(
    manager: MultiBotManager,
    run_id: str,
    tool_name: str,
    payload: dict[str, Any],
    *,
    tier_editor: str = "",
) -> dict[str, Any]:
    if tool_name in {"ask_agent", "configure_team", "new_agent_session", "update_agent_tier"}:
        _require_update_admission()
    try:
        run = _CLUSTER_RUNTIME.get_run(run_id)
        if run is None:
            _raise(404, "cluster_run_not_found", "未找到集群任务")
        current_profile = get_profile_or_raise(manager, run.bot_alias)
        if not current_profile.cluster.enabled and tool_name != "cancel_agent_task":
            _raise(409, "cluster_not_enabled", "该 Bot 未启用集群模式")
        requested_run_id = str(run_id or "").strip()
        if run.run_id != requested_run_id:
            # extend re-keyed this run; reads follow it, side effects need the current run_id.
            if tool_name in {"ask_agent", "cancel_agent_task", "new_agent_session", "update_agent_tier"}:
                _raise(409, "cluster_run_changed", "编组已更新，请改用当前 run_id 后重试", {"run_id": run.run_id})
            if tool_name != "configure_team":
                run_id = run.run_id

        if tool_name == "cluster_status":
            return {"ok": True, "data": _CLUSTER_RUNTIME.build_status(run_id)}
        if tool_name == "list_agents":
            return {"ok": True, "data": _CLUSTER_RUNTIME.build_status(run_id)}
        if tool_name in {"get_agent_tiers", "update_agent_tier"}:
            result = await _cluster_tier_tool(
                manager, run, run_id, payload, editing=tool_name == "update_agent_tier", editor=tier_editor,
            )
            return {"ok": True, "data": result}
        if tool_name == "configure_team":
            configured = await _CLUSTER_TEAM_SERVICE.configure(
                runtime=_CLUSTER_RUNTIME,
                store=_chat_store_for_cluster_run(manager, run),
                run_id=run_id,
                payload=payload,
                current_profile=current_profile,
                current_conversation_id=lambda: _active_main_conversation_for_cluster_run(manager, run),
            )
            if configured.get("changed") and _CLUSTER_RUNTIME.get_run(configured.get("run_id", "")) is run:
                _move_cluster_run_control(run_id, str(configured.get("run_id") or ""))
            return {"ok": True, "data": configured}
        if tool_name == "new_agent_session":
            def create_child_session() -> tuple[str, str]:
                _require_update_admission()
                _require_cluster_run_control_ready(run_id)
                _require_current_cluster_team(manager, run)
                agent_id = _CLUSTER_RUNTIME.validate_new_agent_session(run_id, payload)
                assignment = _CLUSTER_RUNTIME.get_team_assignment(run_id, agent_id)
                if assignment is None:
                    raise ClusterToolError("cluster_agent_not_assigned", "该槽位不在当前编组中")
                conversation_id = _ensure_cluster_child_conversation(
                    manager,
                    run,
                    SimpleNamespace(
                        agent_id=agent_id,
                        assignment_revision=int(assignment.get("assignment_revision") or 0),
                    ),
                    force_new=True,
                )
                return agent_id, conversation_id

            parent_conversation_id = str(run.main_conversation_id or "").strip()
            if parent_conversation_id:
                async with _CLUSTER_TEAM_SERVICE.conversation_lock(
                    run.bot_alias,
                    run.user_id,
                    parent_conversation_id,
                ):
                    agent_id, conversation_id = create_child_session()
            else:
                agent_id, conversation_id = create_child_session()
            return {
                "ok": True,
                "data": {
                    "agent_id": agent_id,
                    "conversation_id": conversation_id,
                    "execution_mode": run.execution_mode,
                },
            }
        if tool_name == "poll_agent_tasks":
            raw_task_ids = payload.get("task_ids", payload.get("taskIds"))
            task_ids = [str(item) for item in raw_task_ids] if isinstance(raw_task_ids, list) else None
            include_output = payload.get("include_output", payload.get("includeOutput", True)) is not False
            include_messages = payload.get("include_messages", payload.get("includeMessages", True)) is not False
            await _wait_for_cluster_tasks_if_requested(run_id, task_ids, _cluster_task_wait_seconds(payload))
            _CLUSTER_RUNTIME.adopt_unfinished_tasks(run_id, task_ids)
            status = _CLUSTER_RUNTIME.build_task_status(
                run_id,
                task_ids,
                include_output=include_output,
                include_messages=include_messages,
                message_limit=_cluster_task_message_limit(payload),
            )
            _CLUSTER_RUNTIME.mark_results_observed(run_id, (item["task_id"] for item in status["tasks"]))
            return {"ok": True, "data": status}
        if tool_name == "cancel_agent_task":
            _require_current_cluster_team(manager, run)
            task_id = str(payload.get("task_id", payload.get("taskId", "")) or "").strip()
            message = str(payload.get("message") or "主 agent 已取消子 agent 任务").strip()
            result = await _cancel_cluster_agent_task(
                run_id,
                task_id,
                message or "主 agent 已取消子 agent 任务",
            )
            return {"ok": True, "data": result}
        if tool_name == "wait_agent_messages":
            uses_managed_cursor = "after_sequence" not in payload and "afterSequence" not in payload
            result = await _CLUSTER_RUNTIME.wait_agent_messages(
                run_id,
                after_sequence=_cluster_after_sequence(payload, run_id),
                wait_seconds=_cluster_wait_seconds(payload),
                include_progress=payload.get("include_progress", payload.get("includeProgress", True)) is not False,
                include_final=payload.get("include_final", payload.get("includeFinal", True)) is not False,
                message_limit=_cluster_task_message_limit(payload),
            )
            if uses_managed_cursor and result.get("messages"):
                _CLUSTER_RUNTIME.mark_agent_messages_read(run_id, result.get("cursor", 0))
            _CLUSTER_RUNTIME.mark_results_observed(
                run_id,
                (message["task_id"] for message in result.get("messages") or [] if message.get("kind") == "final"),
            )
            return {"ok": True, "data": result}
        if tool_name != "ask_agent":
            _raise(404, "cluster_tool_not_found", "未知集群工具")

        lock = (
            _CLUSTER_TEAM_SERVICE.conversation_lock(run.bot_alias, run.user_id, run.main_conversation_id)
            if run.main_conversation_id else nullcontext()
        )
        async with lock:
            _require_update_admission()
            _require_cluster_run_control_ready(run_id)
            if run.run_id != run_id:
                _raise(409, "cluster_run_changed", "Use the current run_id.", {"run_id": run.run_id})
            _require_current_cluster_team(manager, run)
            current_profile = get_profile_or_raise(manager, run.bot_alias)
            if not current_profile.cluster.enabled:
                _raise(409, "cluster_not_enabled", "该 Bot 未启用集群模式")
            leader = _cluster_leader(manager, run, current_profile)
            request = _CLUSTER_RUNTIME.validate_ask_agent(
                run_id, payload, execution_profile=current_profile, leader=leader,
            )
            parent_conversation_id, parent_turn_id = _cluster_parent_turn_snapshot(manager, run)
            task = _CLUSTER_RUNTIME.create_agent_task(
                run_id, request, execution_profile=current_profile, leader=leader,
                parent_conversation_id=parent_conversation_id, parent_turn_id=parent_turn_id,
            )
        control = _cluster_run_control(run_id, run.profile.cluster.max_parallel_agents)
        background_task = asyncio.create_task(_run_cluster_agent_task(manager, run_id, task.task_id))
        control.tasks.add(background_task)
        control.task_handles[task.task_id] = background_task
        background_task.add_done_callback(control.tasks.discard)
        background_task.add_done_callback(
            lambda _task, current_control=control, current_task_id=task.task_id: current_control.task_handles.pop(
                current_task_id,
                None,
            )
        )
        background_task.add_done_callback(lambda _task, current_run_id=run_id: _cleanup_cluster_run_control_if_idle(current_run_id))
        return {
            "ok": True,
            "data": {
                "task_id": task.task_id,
                "agent_id": task.agent_id,
                "status": task.status,
                "model_tier": task.model_tier,
                **public_tier_settings(task.execution),
                "timeout_seconds": task.timeout_seconds,
                "created_at": task.created_at,
            },
        }
    except KeyError:
        _raise(404, "cluster_run_not_found", "未找到集群任务")
    except ClusterToolError as exc:
        conflict_codes = {
            "cluster_agent_busy",
            "cluster_run_changed",
            "cluster_team_busy",
            "cluster_team_changed",
            "cluster_team_sync_failed",
            "cluster_tier_changed",
            "cluster_not_enabled",
        }
        _raise(409 if exc.code in conflict_codes else 400, exc.code, exc.message, exc.data)


_ANTIGRAVITY_MODEL_DISCOVERY_TIMEOUT_SECONDS = 15.0
_ANTIGRAVITY_MODEL_CACHE_TTL_SECONDS = 300.0
_antigravity_model_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}
_antigravity_model_cache_lock = threading.Lock()

_DEEPSEEK_CATALOG_AVAILABLE = "ready"
_DEEPSEEK_CATALOG_FALLBACK = "fallback"
_DEEPSEEK_CATALOG_FALLBACK_MESSAGE = "Provider catalog 不可用，已使用静态模型选项"
_DEEPSEEK_CATALOG_SECRET_RE = re.compile(
    r"(?i)\b(api[_ -]?key|token|secret|password|credentials?)\b\s*[:=]\s*[^\s,;]+"
)


def _deepseek_catalog_text(value: Any, default: str = "") -> str:
    candidate = str(value or "").strip()
    return candidate or default


def _deepseek_catalog_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, Mapping):
            item = item.get("id") or item.get("model") or item.get("value")
        candidate = _deepseek_catalog_text(item)
        if not candidate or candidate.casefold() == "none" or candidate in seen:
            continue
        seen.add(candidate)
        result.append(candidate)
    return result


def _deepseek_catalog_mapping_value(source: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in source:
            return source.get(key)
    return None


def _redact_deepseek_catalog_diagnostic(value: Any) -> str:
    if isinstance(value, Mapping):
        value = value.get("message") or value.get("diagnostic") or value.get("code") or ""
    diagnostic = _deepseek_catalog_text(value)
    if not diagnostic:
        return ""
    return _DEEPSEEK_CATALOG_SECRET_RE.sub("<redacted>", diagnostic[:500])


def _deepseek_catalog_invocation(
    profile: BotProfile,
    params: Mapping[str, Any],
) -> tuple[Any, str]:
    if not callable(discover_deepseek_catalog):
        return None, _DEEPSEEK_CATALOG_FALLBACK_MESSAGE
    resolved_cli = resolve_cli_executable(profile.cli_path, profile.working_dir)
    if not resolved_cli:
        return None, "未找到 DeepSeek CLI，已使用静态模型选项"

    values = {
        "profile": profile,
        "params": dict(params),
        "resolved_cli": str(resolved_cli),
        "resolved_cli_path": str(resolved_cli),
        "cli_path": str(resolved_cli),
        "executable": str(resolved_cli),
        "working_dir": str(profile.working_dir or ""),
        "cwd": str(profile.working_dir or ""),
    }
    try:
        signature = inspect.signature(discover_deepseek_catalog)
        positional: list[Any] = []
        keyword: dict[str, Any] = {}
        has_varargs = False
        for parameter in signature.parameters.values():
            if parameter.kind == inspect.Parameter.VAR_POSITIONAL:
                has_varargs = True
                continue
            if parameter.kind == inspect.Parameter.VAR_KEYWORD:
                continue
            if parameter.name not in values:
                if parameter.default is inspect.Parameter.empty:
                    raise TypeError(f"unsupported catalog parameter: {parameter.name}")
                continue
            value = values[parameter.name]
            if parameter.kind == inspect.Parameter.POSITIONAL_ONLY:
                positional.append(value)
            elif parameter.kind == inspect.Parameter.POSITIONAL_OR_KEYWORD:
                keyword[parameter.name] = value
            elif parameter.kind == inspect.Parameter.KEYWORD_ONLY:
                keyword[parameter.name] = value
        if has_varargs and not positional and not keyword:
            return discover_deepseek_catalog(str(resolved_cli), str(profile.working_dir or ""), dict(params)), ""
        return discover_deepseek_catalog(*positional, **keyword), ""
    except Exception as exc:
        logger.warning("DeepSeek Provider catalog discovery failed: %s", type(exc).__name__)
        return None, "DeepSeek Provider catalog 读取失败，已使用静态模型选项"


def _normalize_deepseek_catalog(
    raw: Any,
    *,
    current_provider: str | None,
    current_model: str | None,
    diagnostic: str = "",
) -> dict[str, Any]:
    source = raw if isinstance(raw, Mapping) else {}
    provider_items: list[dict[str, Any]] = []
    provider_by_id: dict[str, dict[str, Any]] = {}
    model_options_by_provider: dict[str, list[str]] = {}
    model_efforts_by_provider: dict[str, dict[str, list[str]]] = {}
    reasoning_efforts_by_provider: dict[str, list[str]] = {}
    default_models_by_provider: dict[str, str] = {}
    default_reasoning_by_provider: dict[str, str] = {}

    def ensure_provider(provider_id: Any, *, name: Any = None) -> dict[str, Any] | None:
        normalized_id = _deepseek_catalog_text(provider_id)
        if not normalized_id:
            return None
        record = provider_by_id.get(normalized_id)
        if record is None:
            record = {
                "id": normalized_id,
                "label": _deepseek_catalog_text(name, normalized_id),
                "model_options": [],
                "reasoning_efforts": [],
                "default_model": None,
                "default_reasoning_effort": None,
            }
            provider_by_id[normalized_id] = record
            provider_items.append(record)
        elif name and record["label"] == record["id"]:
            record["label"] = _deepseek_catalog_text(name, record["id"])
        return record

    def catalog_models(provider_id: str, values: Any) -> list[str]:
        for item in values if isinstance(values, (list, tuple)) else []:
            if isinstance(item, Mapping):
                model_id = _deepseek_catalog_text(item.get("id") or item.get("model") or item.get("value"))
                efforts = _deepseek_catalog_list(_deepseek_catalog_mapping_value(item, "reasoning_efforts", "reasoningEfforts"))
                if model_id and efforts:
                    model_efforts_by_provider.setdefault(provider_id, {})[model_id] = efforts
        return _deepseek_catalog_list(values)

    raw_provider_items = _deepseek_catalog_mapping_value(source, "providers", "provider_options", "providerOptions")
    if isinstance(raw_provider_items, Mapping):
        raw_provider_items = [
            {"id": provider_id, **(item if isinstance(item, Mapping) else {})}
            for provider_id, item in raw_provider_items.items()
        ]
    for item in raw_provider_items if isinstance(raw_provider_items, (list, tuple)) else []:
        if isinstance(item, Mapping):
            provider_id = _deepseek_catalog_mapping_value(item, "id", "provider", "provider_id", "providerId")
            name = _deepseek_catalog_mapping_value(item, "name", "label", "display_name", "displayName")
            record = ensure_provider(provider_id, name=name)
            if record is None:
                continue
            model_values = _deepseek_catalog_mapping_value(item, "model_options", "models", "modelOptions")
            effort_values = _deepseek_catalog_mapping_value(
                item,
                "reasoning_efforts",
                "reasoningEfforts",
            )
            models = catalog_models(record["id"], model_values)
            efforts = _deepseek_catalog_list(effort_values)
            if models:
                model_options_by_provider[record["id"]] = models
            if efforts:
                reasoning_efforts_by_provider[record["id"]] = efforts
            default_model = _deepseek_catalog_text(
                _deepseek_catalog_mapping_value(item, "default_model", "defaultModel")
            )
            default_effort = _deepseek_catalog_text(
                _deepseek_catalog_mapping_value(item, "default_reasoning_effort", "defaultReasoningEffort")
            )
            if default_model:
                default_models_by_provider[record["id"]] = default_model
            if default_effort:
                default_reasoning_by_provider[record["id"]] = default_effort
        else:
            ensure_provider(item)

    raw_models_by_provider = _deepseek_catalog_mapping_value(
        source,
        "model_options_by_provider",
        "modelOptionsByProvider",
    )
    if isinstance(raw_models_by_provider, Mapping):
        for provider_id, values in raw_models_by_provider.items():
            record = ensure_provider(provider_id)
            if record is None:
                continue
            models = catalog_models(record["id"], values)
            if models:
                model_options_by_provider[record["id"]] = models

    raw_efforts_by_provider = _deepseek_catalog_mapping_value(
        source,
        "reasoning_efforts_by_provider",
        "reasoningEffortsByProvider",
    )
    if isinstance(raw_efforts_by_provider, Mapping):
        for provider_id, values in raw_efforts_by_provider.items():
            record = ensure_provider(provider_id)
            if record is None:
                continue
            efforts = _deepseek_catalog_list(values)
            if efforts:
                reasoning_efforts_by_provider[record["id"]] = efforts

    global_reasoning_efforts = _deepseek_catalog_list(
        _deepseek_catalog_mapping_value(source, "reasoning_efforts", "reasoningEfforts")
    )

    raw_model_options = _deepseek_catalog_mapping_value(source, "model_options", "modelOptions")
    if isinstance(raw_model_options, (list, tuple)):
        for item in raw_model_options:
            if not isinstance(item, Mapping):
                continue
            provider_id = _deepseek_catalog_mapping_value(item, "provider", "provider_id", "providerId")
            model_id = _deepseek_catalog_mapping_value(item, "id", "model", "model_id", "modelId")
            record = ensure_provider(provider_id, name=item.get("provider_name") or item.get("providerName"))
            model = _deepseek_catalog_text(model_id)
            if record is None or not model or model.casefold() == "none":
                continue
            values = model_options_by_provider.setdefault(record["id"], [])
            if model not in values:
                values.append(model)
            efforts = _deepseek_catalog_list(
                _deepseek_catalog_mapping_value(item, "reasoning_efforts", "reasoningEfforts")
            )
            if efforts:
                model_efforts_by_provider.setdefault(record["id"], {})[model] = efforts
                reasoning_efforts_by_provider.setdefault(record["id"], [])
                for effort in efforts:
                    if effort not in reasoning_efforts_by_provider[record["id"]]:
                        reasoning_efforts_by_provider[record["id"]].append(effort)

    raw_default_models = _deepseek_catalog_mapping_value(
        source,
        "default_models_by_provider",
        "defaultModelsByProvider",
    )
    if isinstance(raw_default_models, Mapping):
        for provider_id, value in raw_default_models.items():
            if (record := ensure_provider(provider_id)) is not None:
                default_models_by_provider[record["id"]] = _deepseek_catalog_text(value)

    raw_default_efforts = _deepseek_catalog_mapping_value(
        source,
        "default_reasoning_efforts_by_provider",
        "defaultReasoningEffortsByProvider",
    )
    if isinstance(raw_default_efforts, Mapping):
        for provider_id, value in raw_default_efforts.items():
            if (record := ensure_provider(provider_id)) is not None:
                default_reasoning_by_provider[record["id"]] = _deepseek_catalog_text(value)

    for record in provider_items:
        provider_id = record["id"]
        models = list(model_options_by_provider.get(provider_id, record["model_options"]))
        efforts = list(reasoning_efforts_by_provider.get(provider_id, record["reasoning_efforts"]))
        record["model_options"] = models
        record["reasoning_efforts"] = efforts
        record["default_model"] = default_models_by_provider.get(provider_id) or (models[0] if models else None)
        # Only what the agent says itself: the first depth of a list is often the weakest.
        record["default_reasoning_effort"] = default_reasoning_by_provider.get(provider_id)
        model_options_by_provider[provider_id] = models
        reasoning_efforts_by_provider[provider_id] = efforts
        if record["default_model"]:
            default_models_by_provider[provider_id] = record["default_model"]

    selected_provider = normalize_deepseek_selection(
        provider=_deepseek_catalog_mapping_value(source, "selected_provider", "selectedProvider")
    )["provider"]
    selected_provider = current_provider or selected_provider
    if selected_provider is None and len(provider_items) == 1:
        selected_provider = provider_items[0]["id"]
    catalog_provider_ids = list(provider_by_id)
    if selected_provider and selected_provider not in provider_by_id:
        ensure_provider(selected_provider)
        model_options_by_provider.setdefault(selected_provider, [])
        reasoning_efforts_by_provider.setdefault(selected_provider, [])
    if current_provider and current_provider not in provider_by_id:
        ensure_provider(current_provider)
        model_options_by_provider.setdefault(current_provider, [])
        reasoning_efforts_by_provider.setdefault(current_provider, [])
    if global_reasoning_efforts and selected_provider and not reasoning_efforts_by_provider.get(selected_provider):
        reasoning_efforts_by_provider[selected_provider] = list(global_reasoning_efforts)

    selected_model = normalize_deepseek_selection(
        model=_deepseek_catalog_mapping_value(source, "selected_model", "selectedModel")
    )["model"]
    selected_model = current_model or selected_model
    if selected_model is None and selected_provider:
        selected_model = default_models_by_provider.get(selected_provider)

    raw_status = _deepseek_catalog_text(_deepseek_catalog_mapping_value(source, "catalog_status", "status"))
    has_catalog = bool(catalog_provider_ids)
    status = _DEEPSEEK_CATALOG_AVAILABLE if has_catalog else _DEEPSEEK_CATALOG_FALLBACK
    if raw_status.casefold() in {"fallback", "unavailable", "error"}:
        status = _DEEPSEEK_CATALOG_FALLBACK
    elif raw_status.casefold() in {"available", "ready", "ok"} and has_catalog:
        status = _DEEPSEEK_CATALOG_AVAILABLE
    safe_diagnostic = _redact_deepseek_catalog_diagnostic(
        _deepseek_catalog_mapping_value(source, "catalog_diagnostic", "diagnostic", "message", "error")
    ) or diagnostic
    if status == _DEEPSEEK_CATALOG_FALLBACK and not safe_diagnostic:
        safe_diagnostic = _DEEPSEEK_CATALOG_FALLBACK_MESSAGE

    return {
        "provider_options": provider_items,
        "model_options_by_provider": model_options_by_provider,
        "reasoning_efforts_by_provider": reasoning_efforts_by_provider,
        "_model_efforts_by_provider": model_efforts_by_provider,
        "_catalog_provider_ids": catalog_provider_ids,
        "selected_provider": selected_provider,
        "selected_model": selected_model,
        "catalog_status": status,
        "catalog_diagnostic": safe_diagnostic or None,
        "_allowed_providers": [item["id"] for item in provider_items],
        "_allowed_models_by_provider": {
            provider_id: list(values)
            for provider_id, values in model_options_by_provider.items()
            if values
        },
        "_allowed_reasoning_efforts_by_provider": {
            provider_id: list(values)
            for provider_id, values in reasoning_efforts_by_provider.items()
            if values
        },
        "_default_models_by_provider": dict(default_models_by_provider),
    }


def _with_linked_depths(cli_type: str, listed: Mapping[str, Mapping[str, list[str]]]) -> dict[str, dict[str, list[str]]]:
    """The depths of the models by service: what the user's own configuration says comes before the agent's list."""
    linked = linked_depths(cli_type)
    return {route: {**listed.get(route, {}), **linked.get(route, {})} for route in {**listed, **linked}}


def _start_with_usual_models(cli_type: str, catalog: dict[str, Any]) -> None:
    """Let a linked service start with the model that was set for the agent, not with the first of its list."""
    usual, ready = usual_models(cli_type), catalog["catalog_status"] == _DEEPSEEK_CATALOG_AVAILABLE
    for option in catalog["provider_options"]:
        # A list from before the service was linked does not have it yet.
        listed = option["model_options"] if ready else ()
        if (name := usual.get(option["id"])) and (not listed or name in listed):
            option["default_model"] = catalog["_default_models_by_provider"][option["id"]] = name


def _get_opencode_catalog(profile: BotProfile, params: Mapping[str, Any]) -> dict[str, Any]:
    # OpenCode lists its services without saying which one it uses when a Bot chose none.
    params = {**params, **default_by_name("opencode", params, profile.working_dir)}
    selection = normalize_opencode_selection(
        provider=params.get("provider"),
        model=params.get("model"),
        reasoning_effort=params.get("reasoning_effort"),
    )
    resolved_cli = resolve_cli_executable(str(profile.cli_path or "opencode"), profile.working_dir)
    raw = discover_opencode_catalog(str(resolved_cli or ""), str(profile.working_dir or ""), dict(params))
    diagnostic = str(raw.get("catalog_diagnostic") or "") if isinstance(raw, Mapping) else ""
    normalized = _normalize_deepseek_catalog(
        raw,
        current_provider=selection["provider"],
        current_model=selection["model"],
        diagnostic=diagnostic,
    )
    _start_with_usual_models("opencode", normalized)
    # OpenCode lists its services by ID alone, and its own online one before those that the user added.
    names = names_by_route("opencode")
    normalized["provider_options"].sort(key=lambda option: option["id"] not in names)
    for option in normalized["provider_options"]:
        option["label"] = names.get(option["id"], option["label"])
    raw_models_by_provider = raw.get("model_options_by_provider") if isinstance(raw, Mapping) else None
    if isinstance(raw_models_by_provider, Mapping):
        rich_models: dict[str, list[dict[str, Any]]] = {}
        for pid, items in raw_models_by_provider.items():
            if isinstance(pid, str) and isinstance(items, list):
                rich_models[pid] = [dict(item) for item in items if isinstance(item, Mapping) and item.get("id")]
        if rich_models:
            # A model listed without any depth has none, but a mere list of names says nothing about depths.
            listed = {} if raw.get("names_only") else {
                pid: {item["id"]: item.get("reasoning_efforts") or [] for item in items} for pid, items in rich_models.items()
            }
            depths = _with_linked_depths("opencode", listed)
            for pid, items in rich_models.items():
                for item in items:
                    item.pop("reasoning_efforts", None)
                    if item["id"] in depths.get(pid, {}):
                        item["reasoning_efforts"] = depths[pid][item["id"]]
            normalized.update({"_rich_model_options_by_provider": rich_models, "_depths_by_model": depths})
    return normalized


def _get_deepseek_catalog(profile: BotProfile, params: Mapping[str, Any]) -> dict[str, Any]:
    selection = normalize_deepseek_selection(
        provider=params.get("provider"),
        model=params.get("model"),
        reasoning_effort=params.get("reasoning_effort"),
    )
    raw, diagnostic = _deepseek_catalog_invocation(profile, params)
    normalized = _normalize_deepseek_catalog(
        raw,
        current_provider=selection["provider"],
        current_model=selection["model"],
        diagnostic=diagnostic,
    )
    _start_with_usual_models("deepseek", normalized)
    depths = _with_linked_depths("deepseek", normalized["_model_efforts_by_provider"])
    normalized["_depths_by_model"] = depths
    # A model whose depths nobody knows stays a plain name.
    normalized["_rich_model_options_by_provider"] = {
        route: [
            {"id": name, "reasoning_efforts": depths[route][name]} if name in depths.get(route, {}) else name for name in names
        ]
        for route, names in normalized["model_options_by_provider"].items()
    }
    return normalized


def _apply_cli_model_options(
    schema: dict[str, Any],
    model_options: Optional[list[str]] = None,
) -> dict[str, Any]:
    next_schema = copy.deepcopy(schema)
    model_field = next_schema.get("model")
    resolved_options = normalize_cli_model_options(
        (get_cli_model_options(CLI_MODEL_OPTIONS, "codex") or [])
        if model_options is None
        else model_options
    )
    if isinstance(model_field, dict) and resolved_options:
        model_field["enum"] = resolved_options
    return next_schema


def get_antigravity_model_options(profile: BotProfile) -> list[str]:
    current_model = ""
    try:
        current_model = str(profile.cli_params.get_params("antigravity").get("model") or "").strip()
    except (AttributeError, ValueError):
        pass

    resolved_cli = resolve_cli_executable(profile.cli_path, profile.working_dir)
    if not resolved_cli:
        return normalize_cli_model_options([current_model])

    cache_key = (
        os.path.abspath(str(resolved_cli)).lower(),
        os.path.abspath(str(profile.working_dir or "")).lower(),
    )
    now = time.monotonic()
    with _antigravity_model_cache_lock:
        cached = _antigravity_model_cache.get(cache_key)
        if cached is not None and now - cached[0] < _ANTIGRAVITY_MODEL_CACHE_TTL_SECONDS:
            return normalize_cli_model_options([*cached[1], current_model])

    try:
        completed = subprocess.run(
            [*build_executable_invocation(str(resolved_cli)), "models"],
            cwd=profile.working_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_ANTIGRAVITY_MODEL_DISCOVERY_TIMEOUT_SECONDS,
            check=False,
            env=config.build_cli_environment(),
            **build_hidden_process_kwargs(),
        )
        discovered = (
            parse_antigravity_model_options(completed.stdout or "")
            if completed.returncode == 0
            else []
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        discovered = []

    with _antigravity_model_cache_lock:
        _antigravity_model_cache[cache_key] = (time.monotonic(), discovered)
    return normalize_cli_model_options([*discovered, current_model])


_CHAT_CLI_PARAMS = frozenset({"provider", "model", "reasoning_effort", "effort"})


def _settings_cli_type(profile: BotProfile, requested: str | None, target: ChatTarget | None) -> str:
    current = target.profile.cli_type if target else profile.cli_type
    kind = str(requested or current or "").strip().lower()
    if target and kind != target.profile.cli_type:
        _raise(409, "session_cli_mismatch", "此配置与该 Agent 的 AI 工具不匹配")
    return kind


def _cli_selection_schema(
    profile: BotProfile, params: dict[str, Any], deepseek_catalog: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    cli_type = profile.cli_type
    schema = get_params_schema(cli_type)
    if cli_type == "antigravity":
        configured_options = (
            get_cli_model_options(CLI_MODEL_OPTIONS, cli_type)
            if isinstance(CLI_MODEL_OPTIONS, Mapping)
            else None
        )
        if configured_options is None:
            configured_options = get_antigravity_model_options(profile)
        else:
            configured_options = [
                *configured_options,
                str(params.get("model") or ""),
            ]
        schema = _apply_cli_model_options(schema, configured_options)
    elif cli_type == "deepseek":
        table_options = (
            get_cli_model_options(CLI_MODEL_OPTIONS, cli_type)
            if isinstance(CLI_MODEL_OPTIONS, Mapping)
            else None
        )
        static_options = DEEPSEEK_MODEL_OPTIONS if table_options is None else table_options
        deepseek_catalog = deepseek_catalog or _get_deepseek_catalog(profile, params)
        selected_provider = deepseek_catalog.get("selected_provider")
        catalog_options = deepseek_catalog.get("model_options_by_provider", {}).get(selected_provider or "")
        configured_options = catalog_options or static_options
        schema = _apply_cli_model_options(
            schema,
            [*configured_options, str(params.get("model") or "")],
        )
    elif cli_type == "opencode":
        table_options = (
            get_cli_model_options(CLI_MODEL_OPTIONS, cli_type)
            if isinstance(CLI_MODEL_OPTIONS, Mapping)
            else None
        )
        deepseek_catalog = deepseek_catalog or _get_opencode_catalog(profile, params)
        selected_provider = deepseek_catalog.get("selected_provider")
        catalog_options = deepseek_catalog.get("model_options_by_provider", {}).get(selected_provider or "")
        configured_options = catalog_options or (table_options or [])
        schema = _apply_cli_model_options(
            schema,
            [*configured_options, str(params.get("model") or "")],
        )
    else:
        if (
            cli_type in ("codex", "codex_server")
            and deepseek_catalog is None
            and (get_provider_store().snapshot().linked_providers("codex") or normalize_provider_choice(params.get("provider")))
            and not cached_codex_native_models()
        ):
            discover_codex_native_models(profile.cli_path, profile.working_dir)
        deepseek_catalog = deepseek_catalog or provider_catalog(cli_type, params)
        if deepseek_catalog:
            configured_options = [
                *deepseek_catalog["model_options_by_provider"].get(deepseek_catalog["selected_provider"], []),
                str(deepseek_catalog["selected_model"] or ""),
            ]
        else:
            # Nothing to choose from: the agent uses its own account.
            schema.pop("provider", None)
            configured_options = get_cli_model_options(CLI_MODEL_OPTIONS, cli_type) or []
            if cli_type in ("codex", "codex_server"):
                has_configured = any(item.lower() != MODEL_OPTION_NONE for item in configured_options)
                official_default = is_codex_official_default()
                native = cached_codex_native_models()
                if not native and official_default and not has_configured:
                    native = discover_codex_native_models(profile.cli_path, profile.working_dir)
                if native and (official_default or not has_configured):
                    configured_options = [model.id for model in native]
                    selected_name = str(params.get("model") or "").strip()
                    if selected_name:
                        matched = next((model for model in native if model.id == selected_name and model.efforts), None)
                        if matched is not None:
                            schema["reasoning_effort"]["enum"] = list(reversed(matched.efforts))
                    elif any(model.efforts for model in native):
                        schema["reasoning_effort"]["enum"] = list(dict.fromkeys(
                            effort for model in native for effort in reversed(model.efforts)
                        ))
        schema = _apply_cli_model_options(schema, configured_options)
    return schema, deepseek_catalog or {}


def _depths_in_use(catalog: Mapping[str, Any]) -> list[str] | None:
    """The depths of the model that a Bot uses, else the ones its service has at all."""
    service, by_model = catalog.get("selected_provider"), catalog.get("_depths_by_model", catalog.get("_model_efforts_by_provider", {}))
    depths = by_model.get(service, {}).get(catalog.get("selected_model"))
    return depths if depths is not None else catalog.get("reasoning_efforts_by_provider", {}).get(service) or None


def cli_params_payload(profile: BotProfile, *, deepseek_catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """The parameters of ``profile`` for its CLI, and what that CLI offers instead."""
    cli_type = profile.cli_type
    try:
        params = profile.cli_params.get_params(cli_type)
        schema, deepseek_catalog = _cli_selection_schema(profile, params, deepseek_catalog)
        defaults = get_default_params(cli_type)
    except ValueError as exc:
        _raise(400, "invalid_cli_type", str(exc))

    payload = {
        "cli_type": cli_type,
        "cli_path": str(profile.cli_path or ""),
        "params": visible_params(params),
        "schema": schema,
        "defaults": defaults,
        "availability": "available" if resolve_cli_executable(profile.cli_path, profile.working_dir) else "missing",
    }
    if cli_type in MANAGED_CLI_TYPES:
        if deepseek_catalog:
            # What a launch really uses: a Bot on another default keeps its old model name.
            payload["params"].update({
                "model": deepseek_catalog["selected_model"],
                ("effort" if cli_type == "claude" else "reasoning_effort"): deepseek_catalog["selected_effort"],
            })
        else:
            payload["params"].pop("provider", None)
            payload["defaults"].pop("provider", None)
    else:
        payload["params"].update(default_by_name(cli_type, params, profile.working_dir))
    if (depths := _depths_in_use(deepseek_catalog)) is not None:
        # The gateways offer these names as they are.
        schema["effort" if "effort" in schema else "reasoning_effort"]["enum"] = list(dict.fromkeys(["none", *depths]))
    if cli_type in {"deepseek", "opencode"} or deepseek_catalog:
        exported_models = (
            deepseek_catalog.get("_rich_model_options_by_provider")
            or deepseek_catalog.get("model_options_by_provider", {})
        )
        payload.update(
            {
                "provider_options": copy.deepcopy(deepseek_catalog.get("provider_options", [])),
                "model_options_by_provider": copy.deepcopy(exported_models),
                "reasoning_efforts_by_provider": copy.deepcopy(
                    deepseek_catalog.get("reasoning_efforts_by_provider", {})
                ),
                "selected_provider": deepseek_catalog.get("selected_provider"),
                "selected_model": deepseek_catalog.get("selected_model"),
                "catalog_status": deepseek_catalog.get("catalog_status", _DEEPSEEK_CATALOG_FALLBACK),
                "catalog_diagnostic": deepseek_catalog.get("catalog_diagnostic"),
            }
        )
    return payload


def selectable_cli_params(payload: dict[str, Any]) -> dict[str, Any]:
    """Only what somebody who cannot set up the host may see and choose."""
    del payload["cli_path"]
    for key in ("params", "defaults", "schema"):
        payload[key] = {name: value for name, value in payload[key].items() if name in _CHAT_CLI_PARAMS}
    if payload.get("catalog_diagnostic"):
        payload["catalog_diagnostic"] = _DEEPSEEK_CATALOG_FALLBACK_MESSAGE if payload["catalog_status"] != _DEEPSEEK_CATALOG_AVAILABLE else None
    return payload


@with_chat_target
def get_cli_params_payload(
    manager: MultiBotManager,
    alias: str,
    cli_type: Optional[str] = None,
    *,
    deepseek_catalog: dict[str, Any] | None = None,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    resolved_cli_type = _settings_cli_type(profile, cli_type, target)
    if not resolved_cli_type:
        _raise(400, "missing_cli_type", "缺少 CLI 类型")

    target_profile = copy.copy(target.profile if target else profile)
    target_profile.cli_type = resolved_cli_type
    try:
        if target is None:
            target_profile.cli_path = _cluster_cli_path(profile, resolved_cli_type)
        target_profile.cli_params = CliParamsConfig.from_dict(profile.cli_params.to_dict())
    except ValueError as exc:
        _raise(400, "invalid_cli_type", str(exc))
    payload = cli_params_payload(target_profile, deepseek_catalog=deepseek_catalog)
    return selectable_cli_params(payload) if target else payload


@with_chat_target
@saves_choice
async def update_cli_params(
    manager: MultiBotManager,
    alias: str,
    cli_type: Optional[str],
    key: str,
    value: Any,
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    resolved_cli_type = _settings_cli_type(profile, cli_type, target)
    if not key or not key.strip():
        _raise(400, "missing_param_key", "缺少参数名")
    if target and (key.strip() not in _CHAT_CLI_PARAMS or resolved_cli_type in {"deepseek", "opencode"}):
        _raise(400, "invalid_chat_cli_param", "请使用该聊天工具的模型和思考深度设置")
    if key.strip() == "provider" and resolved_cli_type in MANAGED_CLI_TYPES:
        return await update_provider_selection(manager, alias, resolved_cli_type, provider=value, target=target)

    depths, listing = None, ""
    if key.strip() == "provider":
        await asyncio.to_thread(look_up_services, resolved_cli_type, profile.working_dir)
    if key.strip() == "model" and resolved_cli_type in {"deepseek", "opencode"}:
        asked = copy.copy(profile)
        asked.cli_type, asked.cli_path = resolved_cli_type, _cluster_cli_path(profile, resolved_cli_type)
        read = _get_opencode_catalog if resolved_cli_type == "opencode" else _get_deepseek_catalog
        catalog = await asyncio.to_thread(read, asked, profile.cli_params.get_params(resolved_cli_type))
        depths, service = catalog.get("_depths_by_model"), catalog["selected_provider"]
        name = str(value or "").partition("#")[0]
        if resolved_cli_type == "opencode" and name in catalog["model_options_by_provider"].get(service, ()):
            # The gateways offer the models of this service without its name, and OpenCode asks for both.
            listing = service
    try:
        await manager.set_bot_cli_param(
            alias, resolved_cli_type, key.strip(), value, depths_by_model=depths, listing=listing,
        )
    except ValueError as exc:
        _raise(400, "invalid_param_value", str(exc))

    return await asyncio.to_thread(get_cli_params_payload, manager, alias, resolved_cli_type, target=target)


@with_chat_target
async def update_provider_selection(
    manager: MultiBotManager,
    alias: str,
    cli_type: str,
    *,
    provider: Any = None,
    model: Any = None,
    reasoning_effort: Any = None,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Persist the service, model and thinking depth of a Codex or Claude Bot as one update."""
    resolved_cli_type = _settings_cli_type(get_profile_or_raise(manager, alias), cli_type, target)
    try:
        await manager.update_provider_selection(
            alias, resolved_cli_type, provider=provider, model=model, reasoning_effort=reasoning_effort,
        )
    except ProviderError as exc:
        _raise(exc.status, exc.code, exc.message)
    except ValueError as exc:
        _raise(400, "invalid_param_value", str(exc))
    return await asyncio.to_thread(get_cli_params_payload, manager, alias, resolved_cli_type, target=target)


@with_chat_target
@saves_choice
async def update_opencode_selection(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    provider: Any = None,
    model: Any = None,
    reasoning_effort: Any = None,
    agent_id: str = "main",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Validate and persist an OpenCode V2 provider/model/effort selection atomically."""
    del user_id, agent_id
    profile = target.profile if target else get_profile_or_raise(manager, alias)
    _settings_cli_type(profile, "opencode", target)
    if profile.cli_type != "opencode":
        _raise(400, "invalid_cli_type", "当前聊天未使用 OpenCode")

    catalog = await asyncio.to_thread(
        _get_opencode_catalog,
        profile,
        profile.cli_params.get_params("opencode"),
    )
    try:
        await manager.update_opencode_selection(
            alias,
            provider,
            model,
            reasoning_effort,
            default_models_by_provider=catalog.get("_default_models_by_provider"),
            depths_by_model=catalog.get("_depths_by_model"),
        )
    except ValueError as exc:
        _raise(400, "invalid_opencode_selection", str(exc))

    return await asyncio.to_thread(get_cli_params_payload, manager, alias, "opencode", target=target)


@with_chat_target
@saves_choice
async def update_deepseek_selection(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    provider: Any = None,
    model: Any = None,
    reasoning_effort: Any = None,
    agent_id: str = "main",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Validate and persist the DeepSeek selection as one user-visible update."""
    del user_id, agent_id
    profile = target.profile if target else get_profile_or_raise(manager, alias)
    _settings_cli_type(profile, "deepseek", target)
    if profile.cli_type != "deepseek":
        _raise(400, "invalid_cli_type", "只有 DeepSeek Bot 支持 provider 选择")

    catalog = await asyncio.to_thread(
        _get_deepseek_catalog,
        profile,
        profile.cli_params.get_params("deepseek"),
    )
    try:
        await manager.update_deepseek_selection(
            alias,
            provider,
            model,
            reasoning_effort,
            allowed_providers=catalog.get("_allowed_providers"),
            default_models_by_provider=catalog.get("_default_models_by_provider"),
            depths_by_model=catalog.get("_depths_by_model"),
        )
    except ValueError as exc:
        _raise(400, "invalid_deepseek_selection", str(exc))

    return await asyncio.to_thread(get_cli_params_payload, manager, alias, "deepseek", target=target)


async def reset_cli_params(manager: MultiBotManager, alias: str, cli_type: Optional[str] = None) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    resolved_cli_type = (cli_type or profile.cli_type or "").strip().lower()
    try:
        await manager.reset_bot_cli_params(alias, resolved_cli_type)
    except ValueError as exc:
        _raise(400, "invalid_cli_type", str(exc))
    return await asyncio.to_thread(get_cli_params_payload, manager, alias, resolved_cli_type)


@with_chat_target
def get_history(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    limit: int = 50,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    service = _history_service_for_execution_mode(session, resolved_execution_mode)
    items = service.list_history(profile, session, limit=max(1, limit))
    with session._lock:
        conversation_id = str(session.active_conversation_id or "").strip()
    try:
        revision = service.store.get_conversation_revision(conversation_id) if conversation_id else 0
    except KeyError:
        revision = 0
    return {
        "items": items,
        "revision": revision,
        "conversation_id": conversation_id,
    }


def _conversation_execution_mode(conversation: dict[str, Any]) -> str:
    return EXECUTION_MODE_CLI


def _ensure_conversation_execution_mode(conversation: dict[str, Any], requested_execution_mode: str) -> str:
    if not is_cli_history_provider(conversation.get("native_provider")):
        _raise(409, "conversation_provider_unsupported", "该会话的执行后端已停用，请新建会话")
    return EXECUTION_MODE_CLI


def _favorite_execution_mode_for_request(execution_mode: str, profile: BotProfile) -> str:
    return _resolve_requested_execution_mode(execution_mode, profile)


def _active_conversation_matches_execution_mode(store: ChatStore, conversation_id: str, execution_mode: str) -> bool:
    if not str(conversation_id or "").strip():
        return False
    try:
        provider = store.get_conversation_native_provider(conversation_id)
    except KeyError:
        return False
    return is_cli_history_provider(provider)


@with_chat_target
def list_conversations(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    limit: int = 50,
    query: str = "",
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    store = _get_chat_store(session)
    bounded_limit = min(200, max(1, int(limit)))
    active_id = str(getattr(session, "active_conversation_id", "") or "")
    visible_active_id = active_id if _active_conversation_matches_execution_mode(store, active_id, resolved_execution_mode) else ""
    items = store.list_conversations(
        bot_id=session.bot_id,
        user_id=session.user_id,
        agent_id=session.storage_scope,
        working_dir=session.working_dir,
        limit=bounded_limit,
        query=query,
    )
    if isinstance(target, ClusterChildView):
        # The slot also holds other chats' child conversations; list the ones of this chat's conversation.
        try:
            parent_id = store.get_conversation(active_id)["cluster_parent_conversation_id"]
        except KeyError:
            parent_id = ""
        items = [item for item in items if parent_id and item.get("cluster_parent_conversation_id") == parent_id]
    decorated_items = [
        {
            **item,
            "agent_id": session.agent_id,
            "active": str(item.get("id") or "") == visible_active_id,
            "execution_mode": _conversation_execution_mode(item),
        }
        for item in items
    ]

    return {
        "items": decorated_items,
        "active_conversation_id": visible_active_id,
        "execution_mode": resolved_execution_mode,
    }


def search_bot_conversations(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    query: str = "",
    session_id: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    bounded_limit = min(100, max(1, int(limit)))
    normalized_query = " ".join(str(query or "").strip().split())
    normalized_session_filter = str(session_id or "").strip()

    with reserve_chat_catalog(manager, alias):
        profile = get_profile_or_raise(manager, alias)
        shared_user_id = chat_session_user_id(user_id)
        main_session = get_session_for_alias(manager, alias, shared_user_id)
        named_enabled = not (profile.remote_workspace or profile.archived)

        session_by_scope: dict[str, dict[str, str]] = {
            "main": {
                "session_id": "main",
                "session_title": "主 Agent",
                "active_conversation_id": str(getattr(main_session, "active_conversation_id", "") or ""),
            }
        }
        if named_enabled:
            for item in list_web_chat_sessions(main_session.bot_id, alias, shared_user_id):
                sid = str(item.get("id") or "").strip()
                if not sid:
                    continue
                scope = f"@{sid}"
                active_conv_id = ""
                try:
                    named_session = get_web_chat_session(
                        main_session.bot_id,
                        alias,
                        shared_user_id,
                        profile.working_dir,
                        sid,
                    )
                    active_conv_id = str(getattr(named_session, "active_conversation_id", "") or "")
                except KeyError:
                    pass
                session_by_scope[scope] = {
                    "session_id": sid,
                    "session_title": str(item.get("title") or sid),
                    "active_conversation_id": active_conv_id,
                }

        if normalized_session_filter and normalized_session_filter != "all":
            target_scope = "main" if normalized_session_filter == "main" else f"@{normalized_session_filter}"
            if target_scope not in session_by_scope:
                raise WebApiError(404, "session_not_found", "Agent 不存在")
            target_scopes = [target_scope]
        else:
            target_scopes = list(session_by_scope.keys())

        if not normalized_query:
            return {
                "query": "",
                "items": [],
            }

        store = _get_chat_store(main_session)
        raw_hits = store.search_conversations(
            bot_id=main_session.bot_id,
            user_id=main_session.user_id,
            working_dir=main_session.working_dir,
            query=normalized_query,
            agent_ids=target_scopes,
            limit=bounded_limit,
        )

    decorated_items: list[dict[str, Any]] = []
    for hit in raw_hits:
        scope = str(hit.get("agent_id") or "main")
        meta = session_by_scope.get(scope)
        if meta is None:
            continue
        conv_id = str(hit.get("conversation_id") or "")
        decorated_items.append(
            {
                **hit,
                "session_id": meta["session_id"],
                "session_title": meta["session_title"],
                "conversation_active": bool(conv_id and conv_id == meta["active_conversation_id"]),
            }
        )

    return {
        "query": normalized_query,
        "items": decorated_items,
    }


@with_chat_target
def list_favorite_answers(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    query: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _favorite_execution_mode_for_request(execution_mode, profile)
    scope = _favorite_scope_for_session(session, resolved_execution_mode)
    store = ChatFavoriteStore(session.working_dir)
    return {
        "items": [{**item, "agent_id": session.agent_id} for item in store.list_favorites(scope, query=query)],
        "execution_mode": resolved_execution_mode,
    }


def _favorite_scope_for_session(session: UserSession, execution_mode: str) -> FavoriteScope:
    return FavoriteScope(
        bot_id=session.bot_id,
        bot_alias=session.bot_alias,
        user_id=session.user_id,
        agent_id=session.storage_scope,
        execution_mode=execution_mode,
    )


def _validate_favorite_conversation(
    store: ChatStore,
    session: UserSession,
    conversation_id: str,
    requested_execution_mode: str,
) -> dict[str, Any]:
    normalized_conversation_id = str(conversation_id or "").strip()
    if not normalized_conversation_id:
        _raise(400, "conversation_id_required", "缺少会话 ID")
    try:
        conversation = store.get_conversation(normalized_conversation_id)
    except KeyError:
        _raise(404, "conversation_not_found", "未找到会话")
    if int(conversation.get("bot_id") or 0) != session.bot_id or int(conversation.get("user_id") or 0) != session.user_id:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("agent_id") or "main") != session.storage_scope:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("working_dir") or "") != session.working_dir:
        _raise(409, "conversation_workdir_mismatch", "会话工作目录和当前 Bot 不一致")
    if str(conversation.get("archived_at") or "").strip():
        _raise(404, "conversation_not_found", "未找到会话")
    _ensure_conversation_execution_mode(conversation, requested_execution_mode)
    return conversation


def _message_key_from_message(message: dict[str, Any]) -> str:
    meta = message.get("meta")
    native_source = meta.get("native_source") if isinstance(meta, dict) else None
    provider = str((native_source or {}).get("provider") or "").strip() if isinstance(native_source, dict) else ""
    session_id = str((native_source or {}).get("session_id") or "").strip() if isinstance(native_source, dict) else ""
    if str(message.get("role") or "") == "assistant" and (provider or session_id) and str(message.get("created_at") or ""):
        return "|".join([
            str(message.get("role") or ""),
            provider,
            session_id,
            str(message.get("created_at") or ""),
        ])
    return f"{message.get('role') or ''}|{message.get('id') or ''}"


def _favorite_preview(answer_text: str, fallback: str = "") -> str:
    text = " ".join(str(answer_text or fallback or "").strip().split())
    if len(text) <= 240:
        return text
    return f"{text[:237].rstrip()}..."


@with_chat_target
def upsert_favorite_answer(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    payload: dict[str, Any],
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _favorite_execution_mode_for_request(execution_mode, profile)
    store = _get_chat_store(session)
    conversation = _validate_favorite_conversation(
        store,
        session,
        str(payload.get("conversation_id") or payload.get("conversationId") or ""),
        resolved_execution_mode,
    )
    message_id = str(payload.get("message_id") or payload.get("messageId") or "").strip()
    message_key = str(payload.get("message_key") or payload.get("messageKey") or "").strip()
    if not message_id:
        _raise(400, "message_id_required", "缺少消息 ID")
    try:
        message = store.get_message(message_id)
    except KeyError:
        _raise(404, "message_not_found", "未找到回答")
    if str(message.get("conversation_id") or "") != str(conversation.get("id") or ""):
        _raise(404, "message_not_found", "未找到回答")
    if str(message.get("role") or "") != "assistant":
        _raise(409, "favorite_message_not_assistant", "只能收藏 assistant 回答")
    if str(message.get("state") or "done") != "done":
        _raise(409, "favorite_message_not_done", "只能收藏已完成回答")
    answer_text = str(message.get("content") or payload.get("answer_text") or payload.get("answerText") or "")
    if not answer_text.strip():
        _raise(409, "favorite_message_empty", "回答内容为空，不能收藏")
    if not message_key:
        message_key = _message_key_from_message(message)
    scope = _favorite_scope_for_session(session, resolved_execution_mode)
    item = build_favorite_item(
        scope=scope,
        bot_alias=session.bot_alias,
        conversation_id=str(conversation.get("id") or ""),
        message_id=message_id,
        message_key=message_key,
        turn_id=str(message.get("turn_id") or payload.get("turn_id") or payload.get("turnId") or ""),
        title=str(conversation.get("title") or payload.get("title") or ""),
        preview=_favorite_preview(answer_text, str(payload.get("preview") or "")),
        answer_text=answer_text,
        created_at=str(message.get("created_at") or payload.get("created_at") or payload.get("createdAt") or ""),
    )
    favorite_store = ChatFavoriteStore(session.working_dir)
    return {"item": {**favorite_store.upsert_favorite(item), "agent_id": session.agent_id}}


@with_chat_target
def delete_favorite_answer(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    favorite_id: str,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _favorite_execution_mode_for_request(execution_mode, profile)
    scope = _favorite_scope_for_session(session, resolved_execution_mode)
    deleted = ChatFavoriteStore(session.working_dir).delete_favorite(favorite_id, scope)
    return {
        "deleted": deleted,
        "favorite_id": str(favorite_id or "").strip(),
        "execution_mode": resolved_execution_mode,
    }


def _create_agent_conversation(
    profile: BotProfile,
    session: UserSession,
    *,
    title: str = "",
    execution_mode: str = "",
    cluster_parent_conversation_id: str | None = None,
    cluster_assignment_revision: int | None = None,
) -> tuple[ChatStore, str]:
    store = _get_chat_store(session)
    previous_conversation_id = str(session.active_conversation_id or "").strip()
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    native_provider = cli_data_provider(profile.cli_type)
    conversation_id = store.create_conversation(
        bot_id=session.bot_id,
        bot_alias=session.bot_alias,
        user_id=session.user_id,
        agent_id=session.storage_scope,
        cli_type=profile.cli_type,
        working_dir=session.working_dir,
        session_epoch=max(0, int(getattr(session, "session_epoch", 0) or 0)),
        native_provider=native_provider,
        title=title,
        cluster_parent_conversation_id=cluster_parent_conversation_id,
        cluster_assignment_revision=cluster_assignment_revision,
    )
    if previous_conversation_id and previous_conversation_id != conversation_id:
        _invalidate_codex_server_voice(session, previous_conversation_id)
    with session._lock:
        session.active_conversation_id = conversation_id
        _clear_all_native_sessions_locked(session)
    session.persist()
    return store, conversation_id


def _clear_cluster_child_session_bindings(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    profile: BotProfile,
    parent_conversation_id: str,
) -> None:
    normalized_parent_id = str(parent_conversation_id or "").strip()
    if not normalized_parent_id:
        return
    for agent in profile.normalized_agents():
        if agent.id == "main":
            continue
        _profile, _agent, child_session = get_chat_session_for_alias(manager, alias, user_id, agent.id)
        with child_session._lock:
            active_conversation_id = str(child_session.active_conversation_id or "").strip()
            if child_session.is_processing or not active_conversation_id:
                continue
        try:
            conversation = _get_chat_store(child_session).get_conversation(active_conversation_id)
        except KeyError:
            continue
        if str(conversation.get("cluster_parent_conversation_id") or "").strip() != normalized_parent_id:
            continue
        with child_session._lock:
            if child_session.is_processing:
                continue
            if str(child_session.active_conversation_id or "").strip() != active_conversation_id:
                continue
            child_session.active_conversation_id = None
            _clear_all_native_sessions_locked(child_session)
        child_session.persist()


def _release_cluster_slot_binding(manager: MultiBotManager, run: Any, agent_id: str, conversation_id: str) -> None:
    """Detach a shared slot from a named chat's child conversation once that chat's task ends.

    The default chat's child view shows the slot's current conversation, so another chat's
    finished work must not stay there; named chats read theirs through ``resolve_cluster_child_view``.
    That chat's next task on the slot selects its child conversation again, with its native session.
    """
    try:
        child_session = get_chat_session_for_alias(manager, run.bot_alias, run.user_id, agent_id)[2]
        with child_session._lock:
            if child_session.is_processing or str(child_session.active_conversation_id or "") != conversation_id:
                return
            child_session.active_conversation_id = None
            _clear_all_native_sessions_locked(child_session)
        child_session.persist()
    except Exception:
        logger.warning("释放集群槽位的子会话绑定失败 run_id=%s agent=%s", run.run_id, agent_id, exc_info=True)


class ClusterChildView(ChatTarget):
    """A named chat's read-only view of the conversation its team runs on a cluster slot."""

    __slots__ = ()


# Pins a child view while the chat has no child conversation on the slot. No stored conversation
# has this ID, so reads stay empty instead of falling back to the slot's latest conversation.
_NO_CHILD_CONVERSATION = "cluster-child-none"
# Run state a child view copies from the slot while the slot runs the viewed conversation.
_CHILD_VIEW_LIVE_FIELDS = (
    "is_processing", "endless_mode", "endless_attempt", "endless_group_id", "endless_retry_at_ms",
    "codex_session_id", "claude_session_id", "antigravity_conversation_id", "deepseek_session_id",
    "opencode_session_id", "claude_session_initialized",
)


def _named_chat_child_conversation_id(leader: UserSession, agent_id: str) -> str:
    """The child conversation that the chat's current team last ran on the slot ``agent_id``."""
    parent_id = str(leader.active_conversation_id or "").strip()
    if not parent_id:
        return ""
    store = _get_chat_store(leader)
    try:
        assignments = store.get_conversation_team(parent_id)["cluster_team"].get("assignments") or []
    except KeyError:
        return ""
    revision = next(
        (int(item.get("assignment_revision") or 0) for item in assignments
         if str(item.get("agent_id") or "").strip().lower() == agent_id),
        0,
    )
    if revision < 1:
        return ""
    child = store.find_active_cluster_child_conversation(
        parent_conversation_id=parent_id, agent_id=agent_id, assignment_revision=revision,
        execution_mode=EXECUTION_MODE_CLI,
    )
    return str(child["id"]) if child else ""


def resolve_cluster_child_view(
    manager: MultiBotManager, alias: str, user_id: int, session_id: str, agent_id: str,
) -> ClusterChildView:
    """Resolve a named chat's read-only view of its child conversation on a cluster slot.

    Every chat's team shares the slot's session, which holds only the conversation it runs now.
    The view therefore reads a detached copy pinned to this chat's child conversation: it never
    persists, and it shows the slot's run state only while the slot runs that conversation.
    """
    leader = resolve_named_chat_target(manager, alias, user_id, session_id).session
    profile, agent, slot = get_chat_session_for_alias(manager, alias, user_id, agent_id)
    if agent.id == "main":
        _raise(400, "invalid_agent_id", "独立 Agent 仅支持 main")
    conversation_id = _named_chat_child_conversation_id(leader, agent.id)
    with slot._lock:
        view = UserSession(
            slot.bot_id, slot.bot_alias, slot.user_id, slot.working_dir, slot.agent_id,
            session_epoch=slot.session_epoch, message_count=slot.message_count,
            active_conversation_id=conversation_id or _NO_CHILD_CONVERSATION, _persist_enabled=False,
        )
        if conversation_id and str(slot.active_conversation_id or "") == conversation_id:
            for name in _CHILD_VIEW_LIVE_FIELDS:
                setattr(view, name, getattr(slot, name))
    return ClusterChildView(profile, agent, view)


def _retire_cluster_child_conversations(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    parent_conversation_id: str,
) -> int:
    normalized_parent_id = str(parent_conversation_id or "").strip()
    if not normalized_parent_id:
        return 0
    _profile, _agent, main_session = get_chat_session_for_alias(manager, alias, user_id, "main")
    return _get_chat_store(main_session).deactivate_cluster_child_conversations(normalized_parent_id)


def _conversation_cluster_team_revision(store: Any, conversation_id: str) -> int:
    getter = getattr(store, "get_conversation_team", None)
    if not callable(getter):
        return 0
    try:
        state = getter(conversation_id)
    except KeyError:
        return 0
    return max(0, int(state.get("cluster_team_revision") or 0))


def _retire_cluster_run_for_conversation(
    alias: str,
    user_id: int,
    conversation_id: str,
    team_revision: int,
) -> None:
    normalized_conversation_id = str(conversation_id or "").strip()
    if not normalized_conversation_id:
        return
    run_id = derive_cluster_run_id(normalized_conversation_id, max(0, int(team_revision or 0)))
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if run is None:
        return
    if run.bot_alias != alias or run.user_id != chat_session_user_id(user_id):
        return
    _CLUSTER_RUNTIME.retire_run(run_id)
    _cleanup_cluster_run_control_if_idle(run_id)


def _retire_named_chat_cluster(manager: MultiBotManager, alias: str, user_id: int, session: UserSession) -> None:
    """Retire the cluster runs and child conversations of a named chat that is being deleted."""
    user_id = chat_session_user_id(user_id)
    try:
        for run in _CLUSTER_RUNTIME.parent_session_runs(alias, user_id, session.web_session_id):
            _CLUSTER_RUNTIME.retire_run(run.run_id)
            _cleanup_cluster_run_control_if_idle(run.run_id)
    except Exception:
        # The child conversations below must still be retired.
        logger.warning("结束已删除 Agent 的集群运行失败 alias=%s", alias, exc_info=True)
    child_ids = set(_get_chat_store(session).deactivate_cluster_children_of_scope(
        bot_id=session.bot_id,
        user_id=session.user_id,
        working_dir=session.working_dir,
        agent_id=session.storage_scope,
    ))
    if not child_ids:
        return
    # Slots are shared, so detach only the idle ones still showing this chat's child work.
    for agent in get_profile_or_raise(manager, alias).normalized_agents():
        if agent.id == "main":
            continue
        _profile, _agent, child_session = get_chat_session_for_alias(manager, alias, user_id, agent.id)
        with child_session._lock:
            if child_session.is_processing or str(child_session.active_conversation_id or "") not in child_ids:
                continue
            child_session.active_conversation_id = None
            _clear_all_native_sessions_locked(child_session)
        child_session.persist()


def delete_named_chat_session(manager: MultiBotManager, alias: str, user_id: int, session_id: str) -> dict[str, Any]:
    """Delete a named chat once its own turn and the child tasks it delegated have ended."""
    shared_user_id = chat_session_user_id(user_id)
    return delete_chat_session(
        manager,
        alias,
        user_id,
        session_id,
        cluster_busy=lambda session: _CLUSTER_RUNTIME.has_pending_tasks(
            bot_alias=alias,
            user_id=shared_user_id,
            parent_session_id=session.web_session_id,
        ),
        retire_cluster=lambda session: _retire_named_chat_cluster(manager, alias, shared_user_id, session),
    )


@asynccontextmanager
async def _cluster_parent_lock_scope(
    alias: str,
    user_id: int,
    *parent_conversation_ids: str,
) -> AsyncIterator[None]:
    normalized_user_id = chat_session_user_id(user_id)
    conversation_ids = sorted({
        str(conversation_id or "").strip()
        for conversation_id in parent_conversation_ids
        if str(conversation_id or "").strip()
    })
    locks = [
        _CLUSTER_TEAM_SERVICE.conversation_lock(alias, normalized_user_id, conversation_id)
        for conversation_id in conversation_ids
    ]
    acquired_locks: list[asyncio.Lock] = []
    try:
        for lock in locks:
            await lock.acquire()
            acquired_locks.append(lock)
        yield
    finally:
        for lock in reversed(acquired_locks):
            lock.release()


async def _await_cancel_safe_lifecycle_io(
    awaitable: Awaitable[Any],
) -> Any:
    inner_task = asyncio.ensure_future(awaitable)
    try:
        return await asyncio.shield(inner_task)
    except asyncio.CancelledError as cancelled:
        while not inner_task.done():
            try:
                await asyncio.shield(inner_task)
            except asyncio.CancelledError:
                continue
            except BaseException:
                break
        try:
            inner_task.result()
        except BaseException:
            pass
        raise cancelled


def _create_conversation_locked(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    title: str = "",
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        is_processing = bool(session.is_processing)
    if is_processing:
        _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")
    previous_conversation_id = str(session.active_conversation_id or "").strip()
    if (
        _is_cluster_parent_session(session)
        and previous_conversation_id
        and _CLUSTER_RUNTIME.has_pending_tasks(
            bot_alias=alias,
            user_id=chat_session_user_id(user_id),
            main_conversation_id=previous_conversation_id,
        )
    ):
        _raise(409, "cluster_team_busy", "当前主会话仍有子任务运行，暂不能切换会话")

    store, conversation_id = _create_agent_conversation(profile, session, title=title, execution_mode=resolved_execution_mode)
    if _is_cluster_parent_session(session) and conversation_id != previous_conversation_id:
        _retire_cluster_child_conversations(manager, alias, user_id, previous_conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            previous_conversation_id,
        )
    return {
        "conversation": {
            **store.get_conversation(conversation_id),
            "active": True,
            "agent_id": session.agent_id,
            "execution_mode": resolved_execution_mode,
        },
        "messages": [],
    }


@_publishes_conversation_sync
async def create_conversation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    title: str = "",
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    follow_current_conversation: bool = False,
    expected_conversation_id: Any = _UNSPECIFIED_CONVERSATION,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    profile, _agent, session = target
    with _session_lifecycle_scope(session, conversation_change=True, expected_conversation_id=expected_conversation_id):
        if follow_current_conversation:
            execution_mode = _current_conversation_execution_mode(profile, session)
        normalized_agent_id = str(session.agent_id or "main").strip().lower() or "main"
        write_key = f"{alias}:{chat_session_user_id(user_id)}:{session.storage_scope}"
        while True:
            previous_conversation_id = (
                str(session.active_conversation_id or "").strip()
                if _is_cluster_parent_session(session)
                else ""
            )
            async with _cluster_parent_lock_scope(alias, user_id, previous_conversation_id):
                if (
                    _is_cluster_parent_session(session)
                    and str(session.active_conversation_id or "").strip() != previous_conversation_id
                ):
                    continue
                io = run_chat_store_io(
                    _create_conversation_locked,
                    manager,
                    alias,
                    user_id,
                    title,
                    agent_id=normalized_agent_id,
                    execution_mode=execution_mode,
                    write_key=write_key,
                    target=target,
                )
                return await _await_cancel_safe_lifecycle_io(io)


def _select_conversation_locked(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    agent_id: str = "main",
    execution_mode: str = "",
    profile_override: BotProfile | None = None,
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    if profile_override is not None:
        profile = copy.deepcopy(profile_override)
    requested_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        is_processing = bool(session.is_processing)
    if is_processing:
        _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")
    previous_conversation_id = str(session.active_conversation_id or "").strip()
    if (
        _is_cluster_parent_session(session)
        and str(conversation_id or "").strip() != previous_conversation_id
        and _CLUSTER_RUNTIME.has_pending_tasks(
            bot_alias=alias,
            user_id=chat_session_user_id(user_id),
            main_conversation_id=previous_conversation_id,
        )
    ):
        _raise(409, "cluster_team_busy", "当前主会话仍有子任务运行，暂不能切换会话")

    store = _get_chat_store(session)
    try:
        conversation = store.get_conversation(conversation_id)
    except KeyError:
        _raise(404, "conversation_not_found", "未找到会话")

    if int(conversation.get("bot_id") or 0) != session.bot_id or int(conversation.get("user_id") or 0) != session.user_id:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("agent_id") or "main") != session.storage_scope:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("working_dir") or "") != session.working_dir:
        _raise(409, "conversation_workdir_mismatch", "会话工作目录和当前 Bot 不一致")
    if str(conversation.get("archived_at") or "").strip():
        _raise(404, "conversation_not_found", "未找到会话")

    conversation_cli_type = str(conversation.get("cli_type") or profile.cli_type).strip().lower()
    expected_cli_type = normalize_cli_type(profile.cli_type)
    try:
        conversation_cli_type = normalize_cli_type(conversation_cli_type)
    except ValueError:
        conversation_cli_type = ""
    if conversation_cli_type != expected_cli_type:
        _raise(409, "conversation_cli_type_mismatch", "会话的 CLI 类型与当前执行配置不一致")

    conversation_execution_mode = _ensure_conversation_execution_mode(conversation, requested_execution_mode)
    if previous_conversation_id and previous_conversation_id != str(conversation["id"]):
        _invalidate_codex_server_voice(session, previous_conversation_id)
    with session._lock:
        session.active_conversation_id = str(conversation["id"])
        _clear_all_native_sessions_locked(session)
        restore_conversation_binding(profile, session, conversation)
    session.persist()
    if _is_cluster_parent_session(session) and str(conversation["id"]) != previous_conversation_id:
        _retire_cluster_child_conversations(manager, alias, user_id, previous_conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            previous_conversation_id,
        )

    messages = _history_service_for_execution_mode(session, conversation_execution_mode).list_history(profile, session, limit=50)
    return {
        "conversation": {
            **conversation,
            "active": True,
            "agent_id": session.agent_id,
            "execution_mode": conversation_execution_mode,
        },
        "messages": messages,
    }


@_publishes_conversation_sync
async def select_conversation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    _profile, _agent, session = target
    with _session_lifecycle_scope(session, conversation_change=True):
        normalized_agent_id = str(session.agent_id or "main").strip().lower() or "main"
        target_conversation_id = str(conversation_id or "").strip()
        write_key = f"{alias}:{chat_session_user_id(user_id)}:{session.storage_scope}"
        while True:
            previous_conversation_id = (
                str(session.active_conversation_id or "").strip()
                if _is_cluster_parent_session(session)
                else ""
            )
            target_parent_id = target_conversation_id if _is_cluster_parent_session(session) else ""
            async with _cluster_parent_lock_scope(
                alias,
                user_id,
                previous_conversation_id,
                target_parent_id,
            ):
                if (
                    _is_cluster_parent_session(session)
                    and str(session.active_conversation_id or "").strip() != previous_conversation_id
                ):
                    continue
                io = run_chat_store_io(
                    _select_conversation_locked,
                    manager,
                    alias,
                    user_id,
                    target_conversation_id,
                    agent_id=normalized_agent_id,
                    execution_mode=execution_mode,
                    write_key=write_key,
                    target=target,
                )
                return await _await_cancel_safe_lifecycle_io(io)


def _delete_conversation_locked(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    *,
    agent_id: str = "main",
    delete_native_session: bool = False,
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    requested_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        is_processing = bool(session.is_processing)
    if is_processing:
        _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")

    store = _get_chat_store(session)
    try:
        conversation = store.get_conversation(conversation_id)
    except KeyError:
        _raise(404, "conversation_not_found", "未找到会话")

    if int(conversation.get("bot_id") or 0) != session.bot_id or int(conversation.get("user_id") or 0) != session.user_id:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("agent_id") or "main") != session.storage_scope:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("working_dir") or "") != session.working_dir:
        _raise(409, "conversation_workdir_mismatch", "会话工作目录和当前 Bot 不一致")
    if str(conversation.get("archived_at") or "").strip():
        _raise(404, "conversation_not_found", "未找到会话")

    native_cleared = False
    is_active = str(session.active_conversation_id or "") == str(conversation_id or "")
    _ensure_conversation_execution_mode(conversation, requested_execution_mode)
    native_provider = cli_data_provider(str(conversation.get("native_provider") or profile.cli_type))
    if _is_cluster_parent_session(session) and _CLUSTER_RUNTIME.has_pending_tasks(
        bot_alias=alias,
        user_id=chat_session_user_id(user_id),
        main_conversation_id=str(conversation_id or "").strip(),
    ):
        _raise(409, "cluster_team_busy", "该主会话仍有子任务运行，暂不能删除")
    cluster_team_revision = (
        _conversation_cluster_team_revision(store, conversation_id)
        if _is_cluster_parent_session(session)
        else 0
    )
    native_session_id = str(conversation.get("native_session_id") or "").strip()
    with session._lock:
        if is_active:
            _release_codex_server(session)
            session.active_conversation_id = None
            if native_provider == "deepseek":
                native_cleared = bool(session.deepseek_session_id)
                session.deepseek_session_id = None
            elif native_provider == "opencode":
                native_cleared = bool(session.opencode_session_id)
                session.opencode_session_id = None
        if delete_native_session and native_session_id:
            if native_provider == "codex" and session.codex_session_id == native_session_id:
                session.codex_session_id = None
                native_cleared = True
            elif native_provider == "claude" and session.claude_session_id == native_session_id:
                session.claude_session_id = None
                session.claude_session_initialized = False
                native_cleared = True
            elif native_provider == "antigravity" and session.antigravity_conversation_id == native_session_id:
                session.antigravity_conversation_id = None
                native_cleared = True
            elif native_provider == "deepseek" and session.deepseek_session_id == native_session_id:
                session.deepseek_session_id = None
                native_cleared = True
            elif native_provider == "opencode" and session.opencode_session_id == native_session_id:
                session.opencode_session_id = None
                native_cleared = True
    session.persist()

    store.delete_conversation_by_id(conversation_id)
    if _is_cluster_parent_session(session):
        _retire_cluster_child_conversations(manager, alias, user_id, conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            conversation_id,
        )
        _retire_cluster_run_for_conversation(alias, user_id, conversation_id, cluster_team_revision)
    deleted_favorite_count = ChatFavoriteStore(session.working_dir).delete_favorites_for_conversations(
        [conversation_id],
        _favorite_scope_for_session(session, requested_execution_mode),
    )
    listed = list_conversations(manager, alias, user_id, agent_id=agent_id, execution_mode=requested_execution_mode, target=target)
    return {
        "deleted_conversation_id": conversation_id,
        "deleted_favorite_count": deleted_favorite_count,
        "active_conversation_id": str(session.active_conversation_id or ""),
        "native_session_cleared": native_cleared,
        "items": listed["items"],
        "messages": [] if is_active else None,
    }


@_publishes_conversation_sync
async def delete_conversation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    *,
    agent_id: str = "main",
    delete_native_session: bool = False,
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    session = target.session
    parent = conversation_id if _is_cluster_parent_session(session) else ""
    with _session_lifecycle_scope(session, conversation_change=True):
        async with _cluster_parent_lock_scope(alias, user_id, parent):
            io = run_chat_store_io(
                _delete_conversation_locked,
                manager, alias, user_id, conversation_id,
                agent_id=target.agent.id,
                execution_mode=execution_mode,
                delete_native_session=delete_native_session,
                write_key=f"{alias}:{chat_session_user_id(user_id)}:{session.storage_scope}",
                target=target,
            )
            return await _await_cancel_safe_lifecycle_io(io)


def _archive_conversation_locked(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    requested_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        if session.is_processing:
            _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")
        is_active = str(session.active_conversation_id or "") == str(conversation_id or "")
    store = _get_chat_store(session)
    try:
        conversation = store.get_conversation(conversation_id)
    except KeyError:
        _raise(404, "conversation_not_found", "未找到会话")
    if int(conversation.get("bot_id") or 0) != session.bot_id or int(conversation.get("user_id") or 0) != session.user_id:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("agent_id") or "main") != session.storage_scope:
        _raise(404, "conversation_not_found", "未找到会话")
    if str(conversation.get("working_dir") or "") != session.working_dir:
        _raise(409, "conversation_workdir_mismatch", "会话工作目录和当前 Bot 不一致")
    if str(conversation.get("archived_at") or "").strip():
        _raise(404, "conversation_not_found", "未找到会话")
    _ensure_conversation_execution_mode(conversation, requested_execution_mode)
    if _is_cluster_parent_session(session) and _CLUSTER_RUNTIME.has_pending_tasks(
        bot_alias=alias,
        user_id=chat_session_user_id(user_id),
        main_conversation_id=str(conversation_id or "").strip(),
    ):
        _raise(409, "cluster_team_busy", "该主会话仍有子任务运行，暂不能归档")
    cluster_team_revision = (
        _conversation_cluster_team_revision(store, conversation_id)
        if _is_cluster_parent_session(session)
        else 0
    )

    store.archive_conversation_by_id(conversation_id)
    if _is_cluster_parent_session(session):
        _retire_cluster_child_conversations(manager, alias, user_id, conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            conversation_id,
        )
        _retire_cluster_run_for_conversation(alias, user_id, conversation_id, cluster_team_revision)
    if is_active:
        with session._lock:
            session.active_conversation_id = None
            _clear_all_native_sessions_locked(session)
        session.persist()
    listed = list_conversations(
        manager,
        alias,
        user_id,
        agent_id=agent_id,
        execution_mode=requested_execution_mode,
        target=target,
    )
    return {
        "archived_conversation_id": str(conversation_id or ""),
        "active_conversation_id": str(session.active_conversation_id or ""),
        "items": listed["items"],
        "messages": [] if is_active else None,
    }


@_publishes_conversation_sync
async def archive_conversation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    session = target.session
    parent = conversation_id if _is_cluster_parent_session(session) else ""
    with _session_lifecycle_scope(session, conversation_change=True):
        async with _cluster_parent_lock_scope(alias, user_id, parent):
            io = run_chat_store_io(
                _archive_conversation_locked,
                manager, alias, user_id, conversation_id,
                agent_id=target.agent.id,
                execution_mode=execution_mode,
                write_key=f"{alias}:{chat_session_user_id(user_id)}:{session.storage_scope}",
                target=target,
            )
            return await _await_cancel_safe_lifecycle_io(io)


def _normalized_resolved_path(value: str | Path) -> str:
    return os.path.normcase(str(Path(value).expanduser().resolve()))


def _is_same_or_descendant_path(candidate: str | Path, root: str | Path) -> bool:
    try:
        candidate_text = _normalized_resolved_path(candidate).rstrip("\\/")
        root_text = _normalized_resolved_path(root).rstrip("\\/")
    except Exception:
        return False
    if not candidate_text or not root_text:
        return False
    return candidate_text == root_text or candidate_text.startswith(root_text + os.sep)


def _paths_overlap(left: str | Path, right: str | Path) -> bool:
    return _is_same_or_descendant_path(left, right) or _is_same_or_descendant_path(right, left)


def _is_symlink_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        pass
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            if bool(is_junction()):
                return True
        except OSError:
            pass
    if os.name == "nt":
        try:
            import ctypes

            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            return attrs != 0xFFFFFFFF and bool(attrs & 0x400)
        except Exception:
            return False
    return False


def _resolve_bot_delete_workspace(profile: BotProfile) -> Path:
    workspace = Path(str(profile.working_dir or "").strip())
    if not str(workspace).strip():
        _raise(409, "workspace_delete_scope_mismatch", "工作区路径为空，已拒绝彻底删除")
    try:
        resolved_workspace = workspace.expanduser().resolve()
    except Exception as exc:
        raise WebApiError(
            409,
            "workspace_delete_scope_mismatch",
            f"工作区路径不可解析: {exc}",
        ) from exc
    if resolved_workspace.parent == resolved_workspace:
        _raise(409, "workspace_delete_scope_mismatch", "不能删除磁盘根目录")
    if workspace.exists() and _is_symlink_or_junction(workspace):
        _raise(409, "workspace_delete_scope_mismatch", "工作区是符号链接或 junction，已拒绝彻底删除")
    return resolved_workspace


def _ensure_no_other_bot_workspace_overlap(
    manager: MultiBotManager,
    alias: str,
    resolved_workspace: Path,
) -> None:
    normalized_alias = str(alias or "").strip().lower()
    for item_alias, item_working_dir in manager.bot_workspaces().items():
        if item_alias == normalized_alias or not item_working_dir:
            continue
        if _paths_overlap(item_working_dir, resolved_workspace):
            _raise(
                409,
                "workspace_delete_scope_mismatch",
                f"其它 Bot（{item_alias}）的工作区与当前工作区重叠，已拒绝彻底删除",
            )


def _delete_workspace_directory(resolved_workspace: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "workspace_path": str(resolved_workspace),
        "workspace_deleted": False,
        "workspace_missing": False,
        "errors": [],
    }
    if not resolved_workspace.exists():
        result["workspace_missing"] = True
        return result
    if not resolved_workspace.is_dir():
        _raise(409, "workspace_delete_scope_mismatch", "工作区不是目录，已拒绝删除")

    try:
        shutil.rmtree(resolved_workspace)
    except Exception as exc:
        result["errors"].append({"code": "workspace_delete_failed", "message": str(exc)})
        raise WebApiError(500, "workspace_delete_failed", f"删除工作区失败: {exc}", result) from exc

    result["workspace_deleted"] = True
    return result


def _ensure_bot_delete_idle(bot_id: int) -> None:
    with sessions_lock:
        candidates = list(sessions.values())
    for candidate in candidates:
        with candidate._lock:
            same_scope = candidate.bot_id == bot_id
            busy = bool(candidate.is_processing or candidate.process is not None)
        if same_scope and busy:
            _raise(409, "conversation_switch_blocked", "当前 Bot 工作区有任务运行中，先终止或等待完成")


def delete_all_conversations(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    delete_native_session: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with session._lock:
        if bool(session.is_processing):
            _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")
        active_conversation_id = str(session.active_conversation_id or "")

    store = _get_chat_store(session)
    conversations_to_delete = store.list_conversations(
        bot_id=session.bot_id,
        user_id=session.user_id,
        working_dir=session.working_dir,
        agent_id=session.storage_scope,
        limit=100,
    )
    cluster_conversations = (
        [str(item.get("id") or "").strip() for item in conversations_to_delete]
        if _is_cluster_parent_session(session)
        else []
    )
    for conversation_id in cluster_conversations:
        if _CLUSTER_RUNTIME.has_pending_tasks(
            bot_alias=alias,
            user_id=chat_session_user_id(user_id),
            main_conversation_id=conversation_id,
        ):
            _raise(409, "cluster_team_busy", "仍有主会话子任务运行，暂不能全部删除")
    cluster_team_revisions = {
        conversation_id: _conversation_cluster_team_revision(store, conversation_id)
        for conversation_id in cluster_conversations
    }
    deleted_count = store.archive_bot_conversations(
        bot_id=session.bot_id,
        user_id=session.user_id,
        working_dir=session.working_dir,
        agent_id=session.storage_scope,
    )
    deleted_favorite_count = ChatFavoriteStore(session.working_dir).delete_favorites_for_scope(
        _favorite_scope_for_session(session, resolved_execution_mode)
    )

    native_cleared = False
    with session._lock:
        if _active_conversation_matches_execution_mode(store, active_conversation_id, resolved_execution_mode):
            _release_codex_server(session)
            session.active_conversation_id = None
            session.message_count = 0
            if resolved_execution_mode == EXECUTION_MODE_CLI and session.deepseek_session_id:
                session.deepseek_session_id = None
                native_cleared = True
            if resolved_execution_mode == EXECUTION_MODE_CLI and session.opencode_session_id:
                session.opencode_session_id = None
                native_cleared = True
        if delete_native_session:
            if session.codex_session_id is not None:
                session.codex_session_id = None
                native_cleared = True
            if session.claude_session_id is not None:
                session.claude_session_id = None
                session.claude_session_initialized = False
                native_cleared = True
            if session.antigravity_conversation_id is not None:
                session.antigravity_conversation_id = None
                native_cleared = True
            if session.deepseek_session_id is not None:
                session.deepseek_session_id = None
                native_cleared = True
            if session.opencode_session_id is not None:
                session.opencode_session_id = None
                native_cleared = True
    session.persist()

    for conversation_id in cluster_conversations:
        _retire_cluster_child_conversations(manager, alias, user_id, conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            conversation_id,
        )
        _retire_cluster_run_for_conversation(
            alias,
            user_id,
            conversation_id,
            cluster_team_revisions[conversation_id],
        )

    return {
        "deleted_count": deleted_count,
        "deleted_favorite_count": deleted_favorite_count,
        "active_conversation_id": str(session.active_conversation_id or ""),
        "native_session_cleared": native_cleared,
        "items": [],
        "messages": [],
    }


@_publishes_conversation_sync
async def delete_all_conversations_async(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    delete_native_session: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    profile, agent, session = target
    resolved_mode = _resolve_requested_execution_mode(execution_mode, profile)
    with _session_lifecycle_scope(session, conversation_change=True):
        parents = []
        if _is_cluster_parent_session(session):
            conversations = _get_chat_store(session).list_conversations(
                bot_id=session.bot_id,
                user_id=session.user_id,
                working_dir=session.working_dir,
                agent_id=session.storage_scope,
                limit=100,
            )
            parents = [str(item.get("id") or "").strip() for item in conversations]
        async with _cluster_parent_lock_scope(alias, user_id, *parents):
            io = run_chat_store_io(
                delete_all_conversations,
                manager, alias, user_id,
                agent_id=agent.id,
                execution_mode=resolved_mode,
                delete_native_session=delete_native_session,
                write_key=f"{alias}:{chat_session_user_id(user_id)}:{session.storage_scope}",
                target=target,
            )
            return await _await_cancel_safe_lifecycle_io(io)


@with_chat_target
def get_history_delta(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    after_id: str,
    limit: int = 50,
    agent_id: str = "main",
    execution_mode: str = "",
    revision: int | None = None,
    cursor: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    service = _history_service_for_execution_mode(session, resolved_execution_mode)
    if revision is not None or str(cursor or "").strip():
        return service.list_history_delta(
            profile,
            session,
            revision=max(0, int(revision or 0)),
            cursor=cursor,
            limit=max(1, limit),
        )
    items = service.list_history(profile, session, limit=max(1, limit))
    marker = str(after_id or "")
    if not marker:
        return {"items": items, "reset": False}

    ids = [str(item.get("id") or "") for item in items]
    if marker not in ids:
        return {"items": items, "reset": True}
    return {"items": items[ids.index(marker) + 1:], "reset": False}


@with_chat_target
def export_conversation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    conversation_id: str,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """The whole stored conversation for a download: messages only, no traces and no history window."""
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    normalized_id = str(conversation_id or "").strip()
    # A named chat's child view only ever shows the child conversation it is pinned to.
    if isinstance(target, ClusterChildView) and normalized_id != str(session.active_conversation_id or "").strip():
        _raise(404, "conversation_not_found", "未找到会话")
    data = _history_service_for_execution_mode(session, resolved_execution_mode).export_conversation(session, normalized_id)
    if data is None:
        _raise(404, "conversation_not_found", "未找到会话")
    return data


@with_chat_target
def get_history_trace(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    message_id: str,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    compact: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    service = _history_service_for_execution_mode(session, resolved_execution_mode)
    data = service.get_message_trace(profile, session, message_id, compact=compact)
    if data is None:
        _raise(404, "trace_not_found", "未找到对应消息的过程详情")
    return data


@with_chat_target
def get_history_trace_event(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    message_id: str,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    event_id: str = "",
    kind: str = "",
    call_id: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    if not str(event_id or "").strip() and not (str(kind or "").strip() and str(call_id or "").strip()):
        _raise(400, "missing_trace_event_ref", "缺少过程事件标识")
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    service = _history_service_for_execution_mode(session, resolved_execution_mode)
    data = service.get_message_trace_event(
        profile,
        session,
        message_id,
        event_id=event_id,
        kind=kind,
        call_id=call_id,
    )
    if data is None:
        _raise(404, "trace_event_not_found", "未找到对应的过程事件")
    return data


@with_chat_target
def get_answer_translation_retry_target(
    manager: MultiBotManager, alias: str, user_id: int, message_id: str,
    agent_id: str = "main", execution_mode: str = "",
    *,
    target: ChatTarget | None = None,
) -> tuple[ChatHistoryService, dict[str, Any] | None]:
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    mode = _resolve_requested_execution_mode(execution_mode, profile)
    history = _history_service_for_execution_mode(session, mode)
    return history, history.get_scoped_message(session, message_id)


def _reset_user_session_locked(manager: MultiBotManager, alias: str, user_id: int, agent_id: str = "main") -> dict[str, Any]:
    user_id = chat_session_user_id(user_id)
    normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
    profile, _agent, session = get_chat_session_for_alias(manager, alias, user_id, normalized_agent_id)
    bot_id = session.bot_id

    with session._lock:
        if bool(session.is_processing):
            _raise(409, "conversation_switch_blocked", "当前任务运行中，先终止或等待完成")
        active_conversation_id = str(session.active_conversation_id or "").strip()

    if (
        normalized_agent_id == "main"
        and active_conversation_id
        and _CLUSTER_RUNTIME.has_pending_tasks(
            bot_alias=alias,
            user_id=user_id,
            main_conversation_id=active_conversation_id,
        )
    ):
        _raise(409, "cluster_team_busy", "该主会话仍有子任务运行，暂不能重置")

    store = _get_chat_store(session)
    team_revision = _conversation_cluster_team_revision(store, active_conversation_id)
    _invalidate_codex_server_voice(session, active_conversation_id)
    _get_chat_history_service(session).reset_active_conversation(session)
    if normalized_agent_id == "main" and active_conversation_id:
        _retire_cluster_child_conversations(manager, alias, user_id, active_conversation_id)
        _clear_cluster_child_session_bindings(
            manager,
            alias,
            user_id,
            profile,
            active_conversation_id,
        )
        _retire_cluster_run_for_conversation(alias, user_id, active_conversation_id, team_revision)
    removed = reset_session(bot_id, user_id, agent_id=normalized_agent_id)
    return {"reset": removed}


@_publishes_conversation_sync
async def reset_user_session(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
) -> dict[str, Any]:
    normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
    if normalized_agent_id != "main":
        return _reset_user_session_locked(manager, alias, user_id, normalized_agent_id)
    _profile, _agent, session = get_chat_session_for_alias(manager, alias, user_id, "main")
    while True:
        parent_conversation_id = str(session.active_conversation_id or "").strip()
        async with _cluster_parent_lock_scope(alias, user_id, parent_conversation_id):
            if str(session.active_conversation_id or "").strip() != parent_conversation_id:
                continue
            return _reset_user_session_locked(manager, alias, user_id, "main")


def _find_active_cluster_run_for_session(alias: str, user_id: int, session: UserSession) -> Any | None:
    if not _is_cluster_parent_session(session):
        return None
    user_id = chat_session_user_id(user_id)
    conversation_id = str(session.active_conversation_id or "").strip()
    if not conversation_id:
        return None
    try:
        state = _get_chat_store(session).get_conversation_team(conversation_id)
    except KeyError:
        return None
    run = _CLUSTER_RUNTIME.get_run(
        derive_cluster_run_id(
            conversation_id,
            max(0, int(state.get("cluster_team_revision") or 0)),
        )
    )
    if (
        run is None
        or run.bot_alias != alias
        or run.user_id != user_id
        or getattr(run, "parent_session_id", "") != session.web_session_id
    ):
        return None
    return run


def _control_history(session: UserSession) -> tuple[dict[str, Any], str | None, dict[str, Any] | None]:
    """Read only the explicit conversation; never migrate or reconcile history."""
    conversation_id = str(session.active_conversation_id or "").strip()
    if not conversation_id:
        return {}, None, None
    store = ChatStore(Path(session.working_dir))
    if not store.db_path.is_file():
        return {}, None, None
    # ChatStore's regular read connection can initialize/migrate its schema.
    conn = sqlite3.connect(f"{store.db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ? AND bot_id = ? AND user_id = ? AND agent_id = ?",
            (conversation_id, session.bot_id, chat_session_user_id(session.user_id), session.storage_scope),
        ).fetchone()
        if row is None:
            return {}, None, None
        conversation = dict(row)
        if not is_cli_history_provider(conversation.get("native_provider")):
            return {}, None, None
        running = conn.execute(
            "SELECT id FROM turns WHERE conversation_id = ? AND completion_state = 'streaming' "
            "AND workspace_history_discarded_at IS NULL ORDER BY seq DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
        usage = conn.execute(
            "SELECT context_usage_json FROM turns WHERE conversation_id = ? AND context_usage_json IS NOT NULL "
            "AND workspace_history_discarded_at IS NULL ORDER BY seq DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
        context = json.loads(usage[0]) if usage and usage[0] else None
        return conversation, str(running[0]) if running else None, context if isinstance(context, dict) else None
    finally:
        conn.close()


def _control_runtime(profile: BotProfile, session: UserSession) -> Any:
    if profile.cli_type == "codex_server":
        from bot.codex_server.runtime import get_codex_server_registry
        return getattr(get_codex_server_registry(), "_runtimes", {}).get(_codex_server_owner(session))
    return None


def _control_snapshot_locked(profile: BotProfile, session: UserSession) -> dict[str, Any]:
    conversation, stored_turn_id, context_usage = _control_history(session)
    conversation_id = str(session.active_conversation_id or "").strip() or None
    run = None
    if conversation_id and session.agent_id == "main":
        candidate = _CLUSTER_RUNTIME.get_run(derive_cluster_run_id(
            conversation_id, max(0, int(conversation.get("cluster_team_revision") or 0)),
        ))
        if candidate is not None and candidate.bot_alias == session.bot_alias and candidate.user_id == chat_session_user_id(session.user_id):
            run = candidate
    task_ids = sorted(task.task_id for task in run.tasks.values() if task.status in {"queued", "running"}) if run else []
    runtime = _control_runtime(profile, session)
    active = bool(session.is_processing or session._lifecycle_operation == "chat")
    runtime_turn = getattr(runtime, "active_turn_id", None) if runtime is not None else None
    turn_id = None
    if active:
        turn_id = session._execution_turn_id if session._execution_id else (stored_turn_id or runtime_turn)
    execution_id = session._execution_id if active else None
    if active and not execution_id:
        execution_id = runtime_turn or turn_id
        if not execution_id and session.process is not None:
            execution_id = f"process_{id(session.process)}"
    waiting = bool(active and runtime is not None and getattr(getattr(runtime, "state", None), "pending_permission_ids", None))
    if session._control_stop_task is not None or (active and session.stop_requested):
        phase = "stopping"
    elif waiting:
        phase = "waiting_approval"
    elif active and (input_is_preparing(session) or not turn_id):
        phase = "preparing"
    elif active or task_ids:
        phase = "running"
    else:
        phase = "idle"
    return {
        "conversation_id": conversation_id,
        "execution_mode": session._execution_mode or (_conversation_execution_mode(conversation) if conversation else EXECUTION_MODE_CLI),
        "phase": phase,
        "execution_id": execution_id,
        "turn_id": turn_id,
        "cluster_run_id": run.run_id if run else None,
        "cluster_task_ids": task_ids,
        "context_usage": context_usage,
    }


async def get_conversation_control_snapshot(
    manager: MultiBotManager, alias: str, user_id: int, *, agent_id: str = "main",
) -> dict[str, Any]:
    profile, _agent, session = get_chat_session_for_alias(manager, alias, user_id, agent_id)
    with session._lock:
        return _control_snapshot_locked(profile, session)


def _check_expected_control(expected: dict[str, Any] | None, actual: dict[str, Any]) -> None:
    if expected is None:
        return
    keys = ("conversation_id", "execution_mode", "execution_id", "turn_id", "cluster_run_id", "cluster_task_ids")
    if any(key not in expected or expected[key] != actual.get(key) for key in keys):
        _raise(409, "execution_changed", "当前任务已变化，请刷新面板后重新确认停止")


@with_chat_target
async def kill_user_process(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
    execution_mode: str = "",
    *,
    expected_conversation_id: Any = _UNSPECIFIED_CONVERSATION,
    expected_control: dict[str, Any] | None = None,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    user_id = chat_session_user_id(user_id)
    profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_execution_mode = _resolve_requested_execution_mode(execution_mode, profile)
    normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
    with session._lock:
        _check_expected_conversation(session, expected_conversation_id)
        if session._control_stop_task is not None:
            _check_expected_control(expected_control, session._control_stop_snapshot or {})
            stop_task = session._control_stop_task
        else:
            if session._lifecycle_operation == "conversation":
                _raise(409, "conversation_switch_blocked", "当前会话正在切换，请稍后重试")
            snapshot = _control_snapshot_locked(profile, session) if expected_control is not None else {}
            _check_expected_control(expected_control, snapshot)
            execution_id = session._execution_id
            process = session.process
            process_lifecycle = _get_cli_process_lifecycle(process)
            runtime = _control_runtime(profile, session)
            processing = bool(session.is_processing or session._lifecycle_operation == "chat")
            preparing = input_is_preparing(session)
            conversation_id = session.active_conversation_id
            if expected_control is not None:
                cluster_run = _CLUSTER_RUNTIME.get_run(snapshot["cluster_run_id"]) if snapshot["cluster_run_id"] else None
            else:
                cluster_run = _find_active_cluster_run_for_session(alias, user_id, session) if normalized_agent_id == "main" else None
            if cluster_run is not None and not processing and not any(task.status in {"queued", "running"} for task in cluster_run.tasks.values()):
                parent_wakeup_active = bool(
                    cluster_run.pending_parent_wakeup_task_ids
                    or (
                        cluster_run.parent_wakeup_task is not None
                        and not cluster_run.parent_wakeup_task.done()
                    )
                )
                if not parent_wakeup_active:
                    cluster_run = None
            cluster_control = None
            if cluster_run is not None:
                cluster_control = _cluster_run_control(cluster_run.run_id, profile.cluster.max_parallel_agents)
                cluster_control.stop_holds += 1
                cluster_control.cancel_requested = True
            stale = processing and process is None and runtime is None and not (
                preparing or session.running_user_text is not None
                or session._lifecycle_operation == "chat"
            )
            if processing:
                session.stop_requested = True
                cancel_input_preparation(session)

            async def stop_captured() -> dict[str, Any]:
                try:
                    result: dict[str, Any] = {"killed": False, "message": msg("kill", "no_task")}
                    if processing:
                        result = {"killed": True, "message": "已请求停止", "stop_requested": True}
                        if runtime is not None and getattr(runtime, "voice_task_active", False):
                            await runtime.interrupt()
                        elif process is not None:
                            if process_lifecycle is not None:
                                await _terminate_cli_process_lifecycle(process_lifecycle)
                            elif process.poll() is None:
                                await asyncio.to_thread(_terminate_process_sync, process)
                            else:
                                await asyncio.to_thread(close_process_streams, process)
                                result = {"killed": False, "message": msg("kill", "already_done"), "stale_cleared": True}
                        elif stale:
                            result = {"killed": False, "message": msg("kill", "already_done"), "stale_cleared": True}
                    if cluster_run is not None:
                        await _cancel_cluster_run(cluster_run.run_id, "主 agent 已停止", captured_run=cluster_run, captured_control=cluster_control)
                        result["cluster_run_cancelled"] = cluster_run.run_id
                        if not processing:
                            result["message"] = "已取消子 agent 任务"
                    with session._lock:
                        same_execution = (
                            session._execution_id == execution_id
                            and session.active_conversation_id == conversation_id
                            and session.process is process
                        )
                        if same_execution and result.get("stale_cleared"):
                            _reset_session_runtime_flags(session)
                            _get_chat_history_service(session).reconcile_idle_streaming_turns(session)
                        if same_execution:
                            session.persist()
                    return result
                except Exception as exc:
                    _raise(500, "kill_failed", msg("kill", "error", error=str(exc)))
                finally:
                    if cluster_control is not None:
                        cluster_control.stop_holds -= 1
                        _cleanup_cluster_run_control_if_idle(cluster_run.run_id)
                    with session._lock:
                        if session._control_stop_task is asyncio.current_task():
                            session._control_stop_task = None
                            session._control_stop_snapshot = None
                    notify_chat_session_released(session)

            stop_task = asyncio.create_task(stop_captured())
            session._control_stop_task = stop_task
            session._control_stop_snapshot = snapshot
    return await _await_cancel_safe_lifecycle_io(stop_task)


@with_chat_target
async def skip_user_input_translation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
    *,
    message_id: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Stop waiting for the pending prompt translation and run the turn with the original text."""
    user_id = chat_session_user_id(user_id)
    _profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    return {"skipped": skip_pending_input_translation(session, message_id=str(message_id or "").strip())}


@with_chat_target
async def retry_user_input_translation(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    agent_id: str = "main",
    *,
    message_id: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Translate a question again while its turn waits after a failed translation."""
    user_id = chat_session_user_id(user_id)
    _profile, _agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    return {"retrying": retry_failed_input_translation(session, message_id=str(message_id or "").strip())}


def _build_cli_env(cli_type: str) -> dict[str, str]:
    env = config.build_cli_environment()
    env.pop(TIER_EDITOR_ENV, None)
    env.pop(CLUSTER_CHILD_ENV, None)
    env["PYTHONUNBUFFERED"] = "1"
    if sys.platform == "win32":
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
    if cli_data_provider(cli_type) == "codex":
        env["CI"] = "true"
    apply_git_fsmonitor_disabled_env(env)
    return env


def _cluster_execution_profile(
    profile: BotProfile,
    execution: ClusterExecutionSnapshot | None,
) -> BotProfile:
    """Build the profile a queued child task is allowed to execute with."""
    result = copy.deepcopy(profile)
    if execution is None or execution.execution_mode != EXECUTION_MODE_CLI:
        return result
    result.cli_type = execution.cli_type
    result.cli_path = execution.cli_path
    result.cli_params = copy.deepcopy(execution.params_config)
    if execution.cli_type == "opencode":
        oc_extra = list(result.cli_params.opencode.get("extra_args") or [])
        if ORBIT_OPENCODE_ARCHIVED_FLAG not in oc_extra:
            oc_extra.append(ORBIT_OPENCODE_ARCHIVED_FLAG)
        result.cli_params.opencode["extra_args"] = oc_extra
    return result


def build_cluster_cli_params_override(profile: BotProfile, model_tier: str) -> CliParamsConfig:
    execution = resolve_cluster_execution(profile, model_tier, execution_mode=EXECUTION_MODE_CLI)
    return copy.deepcopy(execution.params_config)


def _quote_toml_string(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _filter_claude_host_cluster_extra_args(extra_args: list[str]) -> list[str]:
    filtered: list[str] = []
    skip_next = False
    skip_mcp_values = False
    args_with_values = {"--mcp-config", "--agent", "--agents"}
    args_without_values = {"--strict-mcp-config"}
    for arg in extra_args:
        if skip_mcp_values:
            if not arg.startswith("-"):
                continue
            skip_mcp_values = False
        if skip_next:
            skip_next = False
            continue
        if arg == "--mcp-config":
            skip_mcp_values = True
            continue
        if arg in {"--agent", "--agents"}:
            skip_next = True
            continue
        if any(arg.startswith(f"{name}=") for name in args_with_values):
            continue
        if arg in args_without_values:
            continue
        filtered.append(arg)
    return filtered


def _append_missing_cli_arg_pairs(
    extra_args: list[str],
    pairs: list[tuple[str, str]],
) -> list[str]:
    merged = list(extra_args)
    for flag, value in pairs:
        if flag in merged and value in merged:
            continue
        merged.extend([flag, value])
    return merged


def _prepare_remote_chat_for_api(profile: BotProfile, base_url: str = ""):
    """Prepare a remote capability and map preparation failures to Web API errors."""
    from bot.remote_workspace.chat import RemoteChatPreparationError, prepare_remote_chat

    try:
        return prepare_remote_chat(profile, base_url)
    except RemoteChatPreparationError as exc:
        _raise(exc.status, exc.code, str(exc), exc.data)
    except ValueError as exc:
        _raise(400, "remote_workspace_invalid", str(exc))
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        _raise(502, "remote_bridge_unavailable", "远程工作区 bridge 配置不可用，请确认 Web 服务仍在运行")
        raise AssertionError from exc


def _cluster_mcp_injected_params(profile: BotProfile, params_config: CliParamsConfig) -> CliParamsConfig:
    cli_type = normalize_cli_type(profile.cli_type)
    launcher_name = "tcb-cluster-mcp.cmd" if sys.platform.startswith("win") else "tcb-cluster-mcp.sh"
    home_root = _cluster_mcp_config_path().parent.parent
    launcher_path = home_root / "bin" / launcher_name
    params = params_config.to_dict()
    cli_params = params.setdefault(cli_type, {})
    extra_args = [str(item) for item in cli_params.get("extra_args", []) if str(item).strip()]
    if cli_data_provider(cli_type) == "codex":
        original_extra_args = list(extra_args)
        extra_args = _append_missing_cli_arg_pairs(
            extra_args,
            [
                (
                    "-c",
                    f"mcp_servers.{CLUSTER_MCP_SERVER_NAME}.command={_quote_toml_string(str(launcher_path))}",
                ),
                (
                    "-c",
                    f"mcp_servers.{CLUSTER_MCP_SERVER_NAME}.default_tools_approval_mode={_quote_toml_string('approve')}",
                ),
                ("-c", f"mcp_servers.{CLUSTER_MCP_SERVER_NAME}.env_vars={json.dumps([TIER_EDITOR_ENV])}"),
            ],
        )
        if extra_args != original_extra_args:
            cli_params["extra_args"] = extra_args
        injection = []
    elif cli_type == "claude":
        extra_args = _filter_claude_host_cluster_extra_args(extra_args)
        config_path = _cluster_mcp_config_path().with_name("mcp_config.json")
        write_claude_cluster_mcp_config(config_path, launcher_path)
        injection = ["--mcp-config", str(config_path), "--strict-mcp-config"]
    elif cli_type == "antigravity":
        launcher = prepare_cluster_mcp_launcher(
            home_dir=Path.home(),
            repo_root=_REPO_ROOT,
            bridge_url=_cluster_bridge_url(),
        )
        setup = ensure_antigravity_mcp_config(profile.working_dir, launcher.launcher_path)
        if setup.get("conflict"):
            _raise(
                409,
                "cluster_mcp_config_conflict",
                str(setup.get("message") or "工作区已有用户管理的 tcb-cluster 配置"),
                {
                    "config_path": setup.get("config_path"),
                    "allowed_tools": setup.get("allowed_tools") or list(CLUSTER_MCP_TOOL_NAMES),
                },
            )
        injection = []
    elif cli_type == "deepseek":
        prepare_cluster_mcp_launcher(
            home_dir=Path.home(),
            repo_root=_REPO_ROOT,
            bridge_url=_cluster_bridge_url(),
        )
        patch_path = write_deepseek_mcp_patch(
            working_dir=profile.working_dir,
            repo_root=_REPO_ROOT,
        )
        cli_params["extra_args"] = _append_missing_cli_arg_pairs(
            extra_args,
            [("--patch", str(patch_path))],
        )
        injection = []
    elif cli_type == "opencode":
        prepare_cluster_mcp_launcher(
            home_dir=Path.home(),
            repo_root=_REPO_ROOT,
            bridge_url=_cluster_bridge_url(),
        )
        mcp_path = write_opencode_mcp_config(
            working_dir=profile.working_dir,
            repo_root=_REPO_ROOT,
        )
        cli_params["extra_args"] = _append_missing_cli_arg_pairs(
            extra_args,
            [(ORBIT_OPENCODE_MCP_FLAG, str(mcp_path))],
        )
        injection = []
    else:
        injection = []
    if injection and not all(arg in extra_args for arg in injection):
        cli_params["extra_args"] = [*extra_args, *injection]
    return CliParamsConfig.from_dict(params)


def _cluster_child_params(params_config: CliParamsConfig, cli_type: str) -> CliParamsConfig:
    """Keep a child task from creating agents, through cluster MCP or the CLI's own tools.

    Antigravity has no per-run switch for its own subagents; CLUSTER_CHILD_ENV still hides
    the cluster tools it finds in the workspace config.
    """
    params = params_config.to_dict()
    cli_params = params.setdefault(cli_type, {})
    extra_args = [str(item) for item in cli_params.get("extra_args", []) if str(item).strip()]
    if cli_data_provider(cli_type) == "codex":
        for override in (
            "agents.enabled=false",
            "features.multi_agent=false",
            "features.multi_agent_v2=false",
            # A user-installed entry needs a transport to stay valid while disabled.
            f"mcp_servers.{CLUSTER_MCP_SERVER_NAME}.command={_quote_toml_string('disabled')}",
            f"mcp_servers.{CLUSTER_MCP_SERVER_NAME}.enabled=false",
        ):
            extra_args.extend(["-c", override])
    elif cli_type == "claude":
        extra_args = [
            *_filter_claude_host_cluster_extra_args(extra_args),
            "--strict-mcp-config",
            f"--disallowedTools=Agent,Task,Workflow,RemoteTrigger,mcp__{CLUSTER_MCP_SERVER_NAME}",
        ]
    elif cli_type == "deepseek":
        extra_args.extend(["--patch", str(write_deepseek_child_patch())])
    elif cli_type == "opencode":
        extra_args.append(ORBIT_OPENCODE_NO_SUBAGENTS_FLAG)
    cli_params["extra_args"] = extra_args
    return CliParamsConfig.from_dict(params)


def _effective_cli_params(
    profile: BotProfile,
    params_config: CliParamsConfig,
    cluster_run_id: str,
    *,
    allow_unsafe_cli: bool = False,
    cluster_child: bool = False,
    plugin_service: Any = None,
) -> CliParamsConfig:
    cli_type = normalize_cli_type(profile.cli_type)
    if cluster_run_id and getattr(profile, "remote_workspace", None) and cli_type == "antigravity":
        _raise(409, "remote_workspace_cluster_unsupported", "远程 Antigravity 暂不支持 Cluster 编排")
    params = with_global_extra_args(params_config, config.CLI_GLOBAL_EXTRA_ARGS)
    params = clamp_unsafe_cli_params(params, allow_unsafe_cli=allow_unsafe_cli)
    if cluster_child:
        params = _cluster_child_params(params, cli_type)
    elif cluster_run_id:
        params = _cluster_mcp_injected_params(profile, params)
    if getattr(profile, "remote_workspace", None):
        remote = _prepare_remote_chat_for_api(profile)
        values = params.to_dict()
        cli_values = values.setdefault(cli_type, {})
        extra_args = list(cli_values.get("extra_args") or [])
        injection = remote.cli_args(cli_type)
        if cli_type == "claude" and "--mcp-config" in extra_args:
            # Claude accepts multiple configurations as values of one option.
            index = extra_args.index("--mcp-config") + 1
            extra_args.insert(index, injection[1])
        else:
            extra_args.extend(injection)
        cli_values["extra_args"] = extra_args
        return CliParamsConfig.from_dict(values)
    return with_plugin_mcp_servers(params, cli_type, plugin_service, allow_unsafe_cli=allow_unsafe_cli)


def _move_cluster_run_control(previous_run_id: str, next_run_id: str) -> None:
    """Keep one control (concurrency, stop state, background tasks) when extend re-keys a run."""
    previous = str(previous_run_id or "").strip()
    target = str(next_run_id or "").strip()
    if not previous or not target or previous == target:
        return
    control = _CLUSTER_RUN_CONTROLS.pop(previous, None)
    if control is not None and target not in _CLUSTER_RUN_CONTROLS:
        _CLUSTER_RUN_CONTROLS[target] = control


def _cluster_run_control(run_id: str, max_parallel_agents: int) -> _ClusterRunControl:
    run_id = _CLUSTER_RUNTIME.resolve_run_id(run_id)
    control = _CLUSTER_RUN_CONTROLS.get(run_id)
    if control is None:
        control = _ClusterRunControl(asyncio.Semaphore(max(1, int(max_parallel_agents or 1))))
        _CLUSTER_RUN_CONTROLS[run_id] = control
    return control


def _require_cluster_run_control_ready(run_id: str) -> None:
    run_id = _CLUSTER_RUNTIME.resolve_run_id(run_id)
    control = _CLUSTER_RUN_CONTROLS.get(run_id)
    if control is None or not control.cancel_requested:
        return
    if control.stop_holds or any(not task.done() for task in control.tasks):
        raise ClusterToolError("cluster_agent_busy", "子 agent 正在停止，请等待完成后重试")
    _cleanup_cluster_run_control_if_idle(run_id)


def _cleanup_cluster_run_control_if_idle(run_id: str) -> None:
    run_id = _CLUSTER_RUNTIME.resolve_run_id(run_id)
    control = _CLUSTER_RUN_CONTROLS.get(run_id)
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if control is None:
        return
    if control.stop_holds:
        return
    if any(not task.done() for task in control.tasks):
        return
    if run is not None and (
        run.pending_parent_wakeup_task_ids
        or (run.parent_wakeup_task is not None and not run.parent_wakeup_task.done())
    ):
        return
    if run is not None and any(task.status in {"queued", "running"} for task in run.tasks.values()):
        return
    _CLUSTER_RUN_CONTROLS.pop(run_id, None)


def _cluster_task_is_cancelled(run_id: str, task_id: str, control: _ClusterRunControl | None = None) -> bool:
    if control is not None and control.cancel_requested:
        return True
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if run is None or run.status == "cancelled":
        return True
    task = run.tasks.get(task_id)
    return task is None or task.status == "cancelled"


def _clear_cluster_parent_wakeup_pending(run: Any) -> None:
    for task_id in list(getattr(run, "pending_parent_wakeup_task_ids", set())):
        task = run.tasks.get(task_id)
        if task is not None:
            task.wakeup_pending = False
    run.pending_parent_wakeup_task_ids.clear()


def _cluster_parent_wakeup_tasks(run: Any) -> list[Any]:
    pending_ids = getattr(run, "pending_parent_wakeup_task_ids", set())
    tasks: list[Any] = []
    for task_id in list(pending_ids):
        task = run.tasks.get(task_id)
        if task is None or not _CLUSTER_RUNTIME.parent_wakeup_eligible(run, task):
            pending_ids.discard(task_id)
            if task is not None:
                task.wakeup_pending = False
            continue
        task.wakeup_pending = True
        tasks.append(task)
    tasks.sort(key=lambda task: (str(task.completed_at or ""), str(task.created_at or ""), str(task.task_id)))
    return tasks


def _queue_cluster_parent_wakeup(run: Any, task_id: str) -> bool:
    """Queue a completion notice for a finished child, whenever it finished.

    Delivery waits until the main session is idle, so a child finishing during the
    main turn is announced after that turn unless the main agent read its result first.
    """
    task = run.tasks.get(str(task_id or ""))
    if task is None or not _CLUSTER_RUNTIME.parent_wakeup_eligible(run, task):
        return False
    task.wakeup_pending = True
    run.pending_parent_wakeup_task_ids.add(task.task_id)
    return True


def _cluster_parent_wakeup_message(tasks: list[Any]) -> str:
    task_ids = json.dumps([task.task_id for task in tasks])
    if len(tasks) == 1:
        task = tasks[0]
        role_name = str(task.role_name or task.agent_id or "child agent").strip()
        outcome, detail = ("completed", "result") if task.status == "completed" else ("failed", "error details")
        return (
            "[TCB cluster completion]\n"
            f'Child agent "{role_name}" {outcome} and you have not read its {detail} yet (task_id={task.task_id}).\n'
            f"Call poll_agent_tasks with task_ids={task_ids} to read its {detail}, then continue."
        )
    lines = ["[TCB cluster completion]", "These child agents finished and you have not read their results yet:"]
    for task in tasks:
        role_name = str(task.role_name or task.agent_id or "child agent").strip()
        outcome = "completed" if task.status == "completed" else "failed"
        lines.append(f"- {role_name}: {outcome} (task_id={task.task_id})")
    lines.append("")
    lines.append(f"Call poll_agent_tasks with task_ids={task_ids} to read their results, then continue.")
    return "\n".join(lines)


async def _run_cluster_parent_wakeup(manager: MultiBotManager, run_id: str) -> bool:
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if run is None:
        return False
    parent_conversation_id = str(run.main_conversation_id or "").strip()
    if not parent_conversation_id:
        _clear_cluster_parent_wakeup_pending(run)
        return False

    claimed_tasks: list[Any] = []
    async with _cluster_parent_lock_scope(run.bot_alias, run.user_id, parent_conversation_id):
        live_run = _CLUSTER_RUNTIME.get_run(run_id)
        if live_run is None or live_run is not run or live_run.status != "running":
            if live_run is not None:
                _clear_cluster_parent_wakeup_pending(live_run)
            return False
        control = _CLUSTER_RUN_CONTROLS.get(live_run.run_id)
        if control is not None and control.cancel_requested:
            _clear_cluster_parent_wakeup_pending(live_run)
            return False
        try:
            profile = get_profile_or_raise(manager, live_run.bot_alias)
        except Exception:
            _clear_cluster_parent_wakeup_pending(live_run)
            return False
        if not profile.cluster.enabled:
            _clear_cluster_parent_wakeup_pending(live_run)
            return False
        try:
            _require_current_cluster_team(manager, live_run)
        except (WebApiError, ClusterToolError):
            _clear_cluster_parent_wakeup_pending(live_run)
            return False
        try:
            target = _cluster_parent_target(manager, live_run)
        except WebApiError as exc:
            if exc.code == "chat_catalog_busy":
                # A workspace change holds the named chats; deliver the notice once it ends.
                loop = asyncio.get_running_loop()
                after_chat_catalog_change(
                    manager, live_run.bot_alias,
                    functools.partial(loop.call_soon_threadsafe, _schedule_cluster_parent_wakeup, manager, run_id),
                )
            else:
                _clear_cluster_parent_wakeup_pending(live_run)
            return False

        session = target.session
        with session._lock:
            session_busy = bool(
                session.active_conversation_id != parent_conversation_id
                or session.is_processing
                or session._lifecycle_operation
                or session._execution_id
                or session.stop_requested
                or session._control_stop_task is not None
            )
        if session_busy:
            return False

        claimed_tasks = _cluster_parent_wakeup_tasks(live_run)
        if not claimed_tasks:
            return False
        message = _cluster_parent_wakeup_message(claimed_tasks)
        # Cost of reading the results belongs to whoever queued the work, not to an empty author.
        wakeup_cost_user = next(
            (str(task.cost_user) for task in claimed_tasks if str(getattr(task, "cost_user", "") or "").strip()),
            str(getattr(live_run, "cost_user", "") or ""),
        )
        for task in claimed_tasks:
            task.wakeup_pending = False
            task.wakeup_sent = True
        live_run.pending_parent_wakeup_task_ids.difference_update(task.task_id for task in claimed_tasks)

    try:
        await run_chat(
            manager,
            run.bot_alias,
            run.user_id,
            message,
            agent_id="main",
            cluster=False,
            mentions=list(run.mentions or []),
            execution_mode=run.execution_mode,
            internal_continuation=True,
            skip_input_translation=True,
            expected_conversation_id=parent_conversation_id,
            cluster_run_id=run.run_id,
            allow_unsafe_cli=run.allow_unsafe_cli,
            cost_stats_user=wakeup_cost_user,
            **({"target": target} if target.session.web_session_id else {}),
        )
    except WebApiError as exc:
        if exc.code in {"session_busy", "bot_chat_capacity", "chat_catalog_busy", "conversation_changed", "execution_changed", "conversation_switch_blocked"}:
            live_run = _CLUSTER_RUNTIME.get_run(run_id)
            if live_run is not None:
                for task in claimed_tasks:
                    if task.wakeup_sent:
                        task.wakeup_sent = False
                        task.wakeup_pending = True
                        live_run.pending_parent_wakeup_task_ids.add(task.task_id)
                if exc.code == "bot_chat_capacity":
                    with _bot_chat_counts_lock:
                        _capacity_blocked_wakeups.setdefault((id(manager), run.bot_alias), set()).add(run_id)
                elif exc.code == "chat_catalog_busy":
                    loop = asyncio.get_running_loop()
                    after_chat_catalog_change(
                        manager, run.bot_alias,
                        functools.partial(loop.call_soon_threadsafe, _schedule_cluster_parent_wakeup, manager, run_id),
                    )
        logger.debug("集群父会话唤醒未启动 run_id=%s code=%s", run_id, exc.code)
        return False
    except Exception:
        live_run = _CLUSTER_RUNTIME.get_run(run_id)
        if live_run is not None:
            for task in claimed_tasks:
                if task.wakeup_sent:
                    task.wakeup_sent = False
                    task.wakeup_pending = True
                    live_run.pending_parent_wakeup_task_ids.add(task.task_id)
        logger.exception("集群父会话唤醒失败 run_id=%s", run_id)
        return False
    return True


def _schedule_cluster_parent_wakeup(
    manager: MultiBotManager,
    run_id: str,
    task_id: str | None = None,
) -> None:
    run = _CLUSTER_RUNTIME.get_run(str(run_id or "").strip())
    if run is None:
        return
    if task_id:
        _queue_cluster_parent_wakeup(run, task_id)
    if not run.pending_parent_wakeup_task_ids:
        return
    existing = run.parent_wakeup_task
    if existing is not None and not existing.done():
        return
    try:
        wakeup_task = asyncio.create_task(
            _run_cluster_parent_wakeup(manager, run.run_id),
            name=f"cluster-parent-wakeup-{run.run_id}",
        )
    except RuntimeError:
        return
    run.parent_wakeup_task = wakeup_task

    def finish_wakeup(completed_task: asyncio.Task[Any]) -> None:
        live_run = _CLUSTER_RUNTIME.get_run(run.run_id)
        started = False
        try:
            started = bool(completed_task.result())
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("集群父会话唤醒任务异常 run_id=%s", run.run_id)
        if live_run is None or live_run.parent_wakeup_task is not completed_task:
            return
        live_run.parent_wakeup_task = None
        _cleanup_cluster_run_control_if_idle(run.run_id)
        if started and live_run.pending_parent_wakeup_task_ids:
            _schedule_cluster_parent_wakeup(manager, run.run_id)

    wakeup_task.add_done_callback(finish_wakeup)


async def _cancel_cluster_agent_task(
    run_id: str,
    task_id: str,
    message: str = "已取消",
) -> dict[str, Any]:
    """Cancel one child task and its actual background execution."""
    normalized_run_id = _CLUSTER_RUNTIME.resolve_run_id(run_id)
    if not normalized_run_id:
        raise ClusterToolError("cluster_run_not_found", "未找到集群任务")
    run = _CLUSTER_RUNTIME.get_run(normalized_run_id)
    if run is None:
        raise ClusterToolError("cluster_run_not_found", "未找到集群任务")
    normalized_task_id = str(task_id or "").strip()
    if not normalized_task_id:
        raise ClusterToolError("cluster_task_required", "缺少子 agent task_id")
    task = run.tasks.get(normalized_task_id)
    if task is None:
        raise ClusterToolError("cluster_task_not_found", "未找到子 agent 任务")

    was_pending = task.status in {"queued", "running"}
    if was_pending:
        _CLUSTER_RUNTIME.cancel_agent_task(normalized_run_id, normalized_task_id, message)
        control = _CLUSTER_RUN_CONTROLS.get(normalized_run_id)
        background_task = control.task_handles.get(normalized_task_id) if control is not None else None
        current_task = asyncio.current_task()
        if background_task is not None and not background_task.done() and background_task is not current_task:
            background_task.cancel()
            await asyncio.gather(background_task, return_exceptions=True)
        if control is not None:
            control.task_handles.pop(normalized_task_id, None)
            if background_task is not None:
                control.tasks.discard(background_task)
        await _CLUSTER_RUNTIME.notify_agent_task_message(normalized_run_id)
        _cleanup_cluster_run_control_if_idle(normalized_run_id)

    return {
        "task_id": normalized_task_id,
        "agent_id": task.agent_id,
        "status": task.status,
        "cancelled": was_pending,
    }


def _finish_cluster_parent_turn(manager: MultiBotManager, run_id: str) -> None:
    """Deliver completion notices deferred while a main-agent turn was running.

    The conversation may hold a newer run_id when configure_team rotated it mid-turn.
    """
    run = _CLUSTER_RUNTIME.get_run(str(run_id or "").strip())
    if run is None or not str(run.main_conversation_id or "").strip():
        return
    for conversation_run in _CLUSTER_RUNTIME.conversation_runs(run.main_conversation_id):
        _schedule_cluster_parent_wakeup(manager, conversation_run.run_id)


async def _cancel_cluster_run(
    run_id: str, message: str = "已取消", *, captured_run: Any = None,
    captured_control: _ClusterRunControl | None = None,
) -> None:
    normalized_run_id = _CLUSTER_RUNTIME.resolve_run_id(run_id)
    if not normalized_run_id:
        return
    run = _CLUSTER_RUNTIME.get_run(normalized_run_id)
    if captured_run is not None and run is not captured_run:
        return
    if run is None:
        _CLUSTER_RUN_CONTROLS.pop(normalized_run_id, None)
        return
    control = captured_control or _CLUSTER_RUN_CONTROLS.get(normalized_run_id)
    if control is not None:
        control.cancel_requested = True
    parent_wakeup_task = run.parent_wakeup_task
    _clear_cluster_parent_wakeup_pending(run)
    run.parent_wakeup_task = None
    _CLUSTER_RUNTIME.cancel_run_tasks(normalized_run_id, message)
    running_tasks = [
        task
        for task in list(control.tasks if control is not None else [])
        if not task.done()
    ]
    current_task = asyncio.current_task()
    if parent_wakeup_task is not None and not parent_wakeup_task.done() and parent_wakeup_task is not current_task:
        parent_wakeup_task.cancel()
        running_tasks.append(parent_wakeup_task)
    for task in running_tasks:
        task.cancel()
    await _CLUSTER_RUNTIME.notify_agent_task_message(normalized_run_id)
    if running_tasks:
        if captured_run is not None:
            await asyncio.gather(*running_tasks, return_exceptions=True)
        else:
            await asyncio.wait(running_tasks, timeout=0.2)
    _cleanup_cluster_run_control_if_idle(normalized_run_id)


def _start_cluster_run_if_requested(
    *,
    profile: BotProfile,
    alias: str,
    shared_user_id: int,
    cluster: bool,
    execution_mode: str,
    mentions: list[dict[str, Any]] | None,
    allow_unsafe_cli: bool,
    allow_cluster_tier_edit: bool = False,
    agent_id: str = "main",
    internal_continuation: bool = False,
    main_conversation_id: str = "",
    team_state: dict[str, Any] | None = None,
    parent_request_id: str = "",
    cost_user: str = "",
    parent_session_id: str = "",
):
    del cluster  # Legacy clients may still send this field; orchestration is Bot-scoped.
    if not profile.cluster.enabled:
        return None
    if str(agent_id or "main").strip().lower() != "main" or internal_continuation:
        return None
    _require_update_admission()
    saved_team_state = team_state if isinstance(team_state, dict) else {}
    request = ClusterRunRequest(
        bot_alias=alias,
        user_id=shared_user_id,
        profile=profile,
        execution_mode=execution_mode,
        mentions=list(mentions or []),
        allow_unsafe_cli=allow_unsafe_cli,
        main_conversation_id=str(main_conversation_id or "").strip(),
        team_revision=max(0, int(saved_team_state.get("cluster_team_revision") or 0)),
        team=(
            dict(saved_team_state.get("cluster_team"))
            if isinstance(saved_team_state.get("cluster_team"), dict)
            else {"version": 1, "assignments": []}
        ),
        cost_user=str(cost_user or "").strip(),
        parent_session_id=str(parent_session_id or "").strip(),
    )
    run = _CLUSTER_RUNTIME.ensure_run(
        request,
        derive_cluster_run_id(request.main_conversation_id, request.team_revision),
    )
    _CLUSTER_RUNTIME.begin_parent_request(
        run.main_conversation_id, parent_request_id, allow_tier_edit=allow_cluster_tier_edit,
    )
    return run


def _ensure_cluster_main_conversation_locked(
    profile: BotProfile,
    session: UserSession,
    execution_mode: str,
) -> tuple[str, dict[str, Any]]:
    store = _get_chat_store(session)
    conversation_id = str(session.active_conversation_id or "").strip()
    if conversation_id:
        try:
            conversation = store.get_conversation(conversation_id)
        except KeyError:
            conversation_id = ""
        else:
            _ensure_conversation_execution_mode(conversation, execution_mode)
    if not conversation_id:
        store, conversation_id = _create_agent_conversation(profile, session, execution_mode=execution_mode)
    return conversation_id, store.get_conversation_team(conversation_id)


async def _ensure_cluster_main_conversation(
    manager: MultiBotManager,
    profile: BotProfile,
    alias: str,
    user_id: int,
    execution_mode: str,
    *,
    session: UserSession | None = None,
) -> tuple[str, dict[str, Any]]:
    """Return the leading chat's active conversation and its team; ``session`` defaults to the default chat."""
    if session is None:
        _profile, _agent, session = get_chat_session_for_alias(manager, alias, user_id, "main")
    while True:
        parent_conversation_id = str(session.active_conversation_id or "").strip()
        if not parent_conversation_id:
            return _ensure_cluster_main_conversation_locked(profile, session, execution_mode)
        async with _CLUSTER_TEAM_SERVICE.conversation_lock(
            alias,
            chat_session_user_id(user_id),
            parent_conversation_id,
        ):
            if str(session.active_conversation_id or "").strip() != parent_conversation_id:
                continue
            return _ensure_cluster_main_conversation_locked(profile, session, execution_mode)


def _cluster_agent_result_error(result: dict[str, Any]) -> str:
    output = str(result.get("output") or "").strip()
    returncode = result.get("returncode")
    if isinstance(returncode, int) and returncode != 0:
        return output or f"子 agent 命令退出码 {returncode}"

    message = result.get("message") if isinstance(result.get("message"), dict) else {}
    state = str(message.get("state") or "").strip()
    meta = message.get("meta") if isinstance(message.get("meta"), dict) else {}
    completion_state = str(meta.get("completion_state") or "").strip()
    if state == "error" or (completion_state and completion_state != "completed"):
        reason = completion_state or state or "error"
        return output or str(message.get("content") or "").strip() or f"子 agent 执行失败: {reason}"
    return ""


def _ensure_cluster_child_conversation(
    manager: MultiBotManager,
    run: Any,
    task: Any,
    *,
    force_new: bool = False,
) -> str:
    if not str(run.main_conversation_id or "").strip() or int(task.assignment_revision or 0) < 1:
        raise ClusterToolError("cluster_team_changed", "子 agent 的角色分配已失效，请重新编组后重试")
    profile, _agent, child_session = get_chat_session_for_alias(
        manager,
        run.bot_alias,
        run.user_id,
        task.agent_id,
    )
    execution = getattr(task, "execution_snapshot", None) or getattr(task, "execution", None)
    task_profile = _cluster_execution_profile(profile, execution)
    task_cli_type = normalize_cli_type(
        execution.cli_type if execution is not None else task_profile.cli_type
    )
    with child_session._lock:
        if child_session.is_processing:
            raise ClusterToolError("cluster_agent_busy", "子 agent 正在运行，请等待完成后重试")
    store = _get_chat_store(child_session)
    task_execution_mode = str(getattr(task, "execution_mode", "") or run.execution_mode)
    existing = None
    if not force_new:
        existing = store.find_active_cluster_child_conversation(
            parent_conversation_id=run.main_conversation_id,
            agent_id=task.agent_id,
            assignment_revision=task.assignment_revision,
            execution_mode=task_execution_mode,
            cli_type=task_cli_type,
        )
    if existing is not None:
        conversation_id = str(existing["id"])
        _select_conversation_locked(
            manager,
            run.bot_alias,
            run.user_id,
            conversation_id,
            agent_id=task.agent_id,
            execution_mode=task_execution_mode,
            profile_override=task_profile,
        )
    else:
        _store, conversation_id = _create_agent_conversation(
            task_profile,
            child_session,
            execution_mode=task_execution_mode,
            cluster_parent_conversation_id=run.main_conversation_id,
            cluster_assignment_revision=task.assignment_revision,
        )
    model_tier = getattr(task, "model_tier", "")
    if model_tier:
        # Tasks live in memory only; this keeps the tier known after they are gone.
        store.record_cluster_model_tier(conversation_id, model_tier)
    return conversation_id


async def _run_cluster_agent_task(
    manager: MultiBotManager,
    run_id: str,
    task_id: str,
) -> None:
    run = _CLUSTER_RUNTIME.get_run(run_id)
    if run is None:
        return
    task = run.tasks.get(task_id)
    if task is None:
        return
    control = _cluster_run_control(run_id, run.profile.cluster.max_parallel_agents)
    # The slot's session runs one task at a time, so a task queued by another chat's team
    # for the same slot waits here until that task ends. The slot comes before this run's
    # concurrency permit, which a task waiting for a busy slot would otherwise hold idle.
    slot_lock = _cluster_slot_lock(run.bot_alias, run.user_id, task.agent_id)
    try:
        async with slot_lock:
            async with control.semaphore, AsyncExitStack() as slot_release:
                if _cluster_task_is_cancelled(run_id, task_id, control):
                    return
                live_run = _CLUSTER_RUNTIME.get_run(run_id)
                if live_run is None:
                    return
                live_task = live_run.tasks.get(task_id)
                if live_task is None or live_task.status != "queued":
                    return
                live_task = _CLUSTER_RUNTIME.mark_agent_task_running(run_id, task_id)
                if _cluster_task_is_cancelled(run_id, task_id, control):
                    return
                dynamic_cluster_task = bool(live_run.main_conversation_id)
                if dynamic_cluster_task:
                    child_conversation_id = _ensure_cluster_child_conversation(manager, live_run, live_task)
                    if live_run.parent_session_id:
                        # Runs after the stream below is closed, while the slot is still held.
                        slot_release.callback(
                            _release_cluster_slot_binding, manager, live_run, live_task.agent_id, child_conversation_id,
                        )
                execution = getattr(live_task, "execution_snapshot", None) or getattr(live_task, "execution", None)
                task_profile = _cluster_execution_profile(live_task.profile, execution)
                final_output = ""
                returncode = 0
                event_stream = _stream_cli_chat(
                    manager,
                    live_run.bot_alias,
                    live_run.user_id,
                    live_task.message,
                    agent_id=live_task.agent_id,
                    profile_override=task_profile,
                    cli_params_override=(
                        copy.deepcopy(execution.params_config)
                        if execution is not None
                        else build_cluster_cli_params_override(live_task.profile, live_task.model_tier)
                    ),
                    allow_unsafe_cli=live_task.allow_unsafe_cli,
                    cluster_run_id=run_id,
                    suppress_agent_prompt=dynamic_cluster_task,
                    translate_chat=False,
                    cost_stats_user=getattr(live_task, "cost_user", ""),
                )
                # Close the stream before the slot lock is released: its cleanup clears the
                # session's execution ID and running flags, and the next queued task for this
                # slot must not inherit them (a late cleanup would mark that run idle).
                async with aclosing(event_stream):
                    async for event in event_stream:
                        if _cluster_task_is_cancelled(run_id, task_id, control):
                            return
                        event_type = str(event.get("type") or "")
                        if event_type == "status":
                            progress_text = str(event.get("preview_text") or "").strip()
                            if progress_text:
                                _CLUSTER_RUNTIME.append_agent_task_message(
                                    run_id,
                                    task_id,
                                    kind="progress",
                                    content=progress_text,
                                )
                                await _CLUSTER_RUNTIME.notify_agent_task_message(run_id)
                            continue
                        if event_type in {"trace", "meta"}:
                            continue
                        if event_type == "done":
                            final_output = str(event.get("output") or "")
                            raw_returncode = event.get("returncode")
                            returncode = raw_returncode if isinstance(raw_returncode, int) else 0
                            break
                        if event_type == "error":
                            final_output = str(event.get("message") or "")
                            returncode = 1
                            break

                if _cluster_task_is_cancelled(run_id, task_id, control):
                    return
                result = {"output": final_output, "returncode": returncode}
                error = _cluster_agent_result_error(result)
                if error:
                    _CLUSTER_RUNTIME.fail_agent_task(run_id, task_id, error)
                else:
                    _CLUSTER_RUNTIME.complete_agent_task(run_id, task_id, final_output)
                await _CLUSTER_RUNTIME.notify_agent_task_message(run_id)
                _schedule_cluster_parent_wakeup(manager, run_id, task_id)
    except asyncio.TimeoutError:
        if not _cluster_task_is_cancelled(run_id, task_id, control):
            _CLUSTER_RUNTIME.fail_agent_task(run_id, task_id, "子 agent 执行超时")
            await _CLUSTER_RUNTIME.notify_agent_task_message(run_id)
            _schedule_cluster_parent_wakeup(manager, run_id, task_id)
    except Exception as exc:
        if not _cluster_task_is_cancelled(run_id, task_id, control):
            _CLUSTER_RUNTIME.fail_agent_task(run_id, task_id, str(exc))
            await _CLUSTER_RUNTIME.notify_agent_task_message(run_id)
            _schedule_cluster_parent_wakeup(manager, run_id, task_id)


def _build_cluster_prompt(
    mentions: list[dict[str, Any]] | None,
    run_id: str = "",
    *,
    allow_child_write: bool = False,
) -> str:
    mentioned = ", ".join(
        str(item.get("agent_id") or item.get("agentId") or "").strip()
        for item in (mentions or [])
        if str(item.get("agent_id") or item.get("agentId") or "").strip()
    )
    write_guidance = (
        "Sub-agents may write files this turn. When delegating implementation, fixes, or other tasks that require file changes, "
        "set allow_write=true for the implementing sub-agent. Keep analysis, research, and review tasks read-only."
        if allow_child_write
        else "Only the main agent may write files this turn. Keep all sub-agent tasks read-only; do not set allow_write=true."
    )
    return render_prompt(
        "cluster_mode",
        run_id=run_id or "none",
        mentioned_agents=mentioned or "none",
        write_guidance=write_guidance,
    )


def _has_cluster_child_agents(profile: BotProfile) -> bool:
    return any(agent.id != "main" for agent in profile.normalized_agents())


def _build_cluster_disabled_prompt() -> str:
    return render_prompt("cluster_disabled")


def _build_cluster_turn_prompt(run_id: str) -> str:
    return render_prompt("cluster_turn", run_id=run_id or "none")


def _apply_cluster_prompt(
    profile: BotProfile,
    prompt_text: str,
    *,
    session: UserSession | None = None,
    context_kind: str = "",
    context_id: str = "",
    cluster_run_id: str = "",
    cluster_mentions: list[dict[str, Any]] | None = None,
    force_full: bool = False,
) -> str:
    prompt_fingerprint = ""
    full_prompt = ""
    if cluster_run_id:
        write_policy = str(profile.cluster.write_policy or "").strip()
        prompt_fingerprint = f"enabled:{write_policy}"
        full_prompt = _build_cluster_prompt(
            cluster_mentions,
            cluster_run_id,
            allow_child_write=write_policy == "all_agents",
        )
    elif not profile.cluster.enabled and _has_cluster_child_agents(profile):
        prompt_fingerprint = "disabled"
        full_prompt = _build_cluster_disabled_prompt()
    else:
        return prompt_text

    inject_full = True
    normalized_context_kind = str(context_kind or "").strip().lower()
    normalized_context_id = str(context_id or "").strip()
    if session is not None and normalized_context_kind:
        with session._lock:
            seen = session._cluster_prompt_state
            same_prompt = bool(seen and seen[0] == prompt_fingerprint and seen[1] == normalized_context_kind)
            same_context = bool(
                same_prompt
                and (
                    not seen[2]
                    or not normalized_context_id
                    or seen[2] == normalized_context_id
                )
            )
            inject_full = bool(force_full or not normalized_context_id or not same_context)
            session._cluster_prompt_state = (
                prompt_fingerprint,
                normalized_context_kind,
                normalized_context_id,
            )

    if inject_full:
        return full_prompt + prompt_text
    if cluster_run_id:
        return _build_cluster_turn_prompt(cluster_run_id) + prompt_text
    return prompt_text


def _apply_codex_exec_prompt(session: UserSession, prompt_text: str) -> str:
    """Tell a Codex exec thread that nobody can answer it during a turn.

    Sent on the thread's first turn and again after a host restart, not on every turn,
    so the end-of-turn native trace match still finds the user's own text.
    """
    if prompt_text.startswith("/") and len(prompt_text.split()) == 1:
        return prompt_text  # runs a Codex subcommand, not a turn
    with session._lock:
        thread_id = str(session.codex_session_id or "").strip()
        seen = session._codex_exec_prompt_thread
        session._codex_exec_prompt_thread = thread_id
    if seen is not None and thread_id and seen in {"", thread_id}:
        return prompt_text
    return render_prompt("codex_exec") + prompt_text


def _current_native_session_id(session: UserSession, cli_type: str) -> str:
    normalized = normalize_cli_type(cli_type)
    if cli_data_provider(normalized) == "codex":
        return str(session.codex_session_id or "").strip()
    if normalized == "claude":
        return str(session.claude_session_id or "").strip()
    if normalized == "antigravity":
        return str(session.antigravity_conversation_id or "").strip()
    if normalized == "deepseek":
        return str(session.deepseek_session_id or "").strip()
    if normalized == "opencode":
        return str(session.opencode_session_id or "").strip()
    return ""


def _cost_stats_user(request: _ChatRunRequest | None) -> str:
    if request is None:
        return ""
    if request.actor_username:
        return request.actor_username
    if request.actor_account_id:
        return request.actor_account_id
    if request.actor_user_id is not None:
        return str(request.actor_user_id)
    return ""


def _cost_stats_user_from_actor(actor: dict[str, Any] | None) -> str:
    """Cost statistics account of a chat actor, normalized like a chat run request."""

    return _cost_stats_user(_build_chat_run_request("", 0, "", actor=actor))


def _cost_stats_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number >= 0 else None


_CODEX_PREVIOUS_TOTAL_SCAN_LIMIT = 20


async def _codex_cost_previous_total(
    service: Any,
    session: UserSession,
    cli_type: str,
) -> tuple[float, str] | None:
    """Running total of the session's latest Codex exec turn that reported one.

    Used as the baseline of the first cumulative record of a session. Turns without a
    cost, partial estimates, per-turn amounts and app-server turns are skipped. Reads
    chat history only while Codex cost statistics are enabled.
    """

    if cli_type != "codex":
        return None
    native_session_id = _current_native_session_id(session, cli_type)
    if not native_session_id:
        return None
    try:
        if not await _cost_stats_enabled("codex"):
            return None
        usages = await service.list_recent_native_session_context_usages_async(
            native_provider="codex",
            native_session_id=native_session_id,
            limit=_CODEX_PREVIOUS_TOTAL_SCAN_LIMIT,
        )
        for usage in usages or []:
            if not isinstance(usage, dict):
                continue
            provider = str(usage.get("provider") or "")
            source = str(usage.get("source") or "")
            cost = usage.get("estimated_cost")
            if provider == "codex_server" or source.startswith("codex_server") or not isinstance(cost, dict):
                continue
            if cost.get("is_partial") or cost.get("basis") == "turn":
                continue
            total = _cost_stats_number(cost.get("total"))
            currency = str(cost.get("currency") or "").strip().upper()
            if total is not None and currency:
                return total, currency
        return None
    except Exception:
        logger.debug("读取 Codex 上一轮累计费用失败", exc_info=True)
        return None


async def _record_cli_turn_cost(
    base: dict[str, Any],
    estimated_cost: dict[str, Any],
    *,
    previous: tuple[float, str] | None,
    turn_handle: Any,
    native_session_id: str | None,
) -> None:
    """Best-effort statistics write; a disabled provider returns without disk access."""

    try:
        currency = str(estimated_cost.get("currency") or "").strip().upper()
        is_partial = bool(estimated_cost.get("is_partial"))
        # Only the Codex exec fallback priced from the thread's terminal usage is a running
        # total; per-turn amounts (``basis == "turn"``) and partial estimates stand on their own.
        cumulative = (
            base["cli_type"] == "codex"
            and not is_partial
            and estimated_cost.get("basis") != "turn"
        )
        await _record_turn_cost(
            **base,
            model=str(estimated_cost.get("model") or ""),
            currency=currency,
            total=estimated_cost.get("total"),
            cumulative=cumulative,
            previous_total=previous[0] if cumulative and previous and previous[1] == currency else None,
            is_partial=is_partial,
            source=estimated_cost.get("source"),
            conversation_id=getattr(turn_handle, "conversation_id", None),
            turn_id=getattr(turn_handle, "turn_id", None),
            native_session_id=native_session_id,
        )
    except Exception:
        logger.warning("费用统计记录失败，CLI 流程将继续", exc_info=True)


def _cluster_prompt_context_id(session: UserSession, provider: str) -> str:
    normalized = str(provider or "").strip().lower()
    with session._lock:
        if normalized == "claude" and not session.claude_session_initialized:
            return ""
        return _current_native_session_id(session, normalized)


def _status_context_session_id(
    session: UserSession,
    cli_type: str,
    attempt: CliAttemptState,
    *,
    thread_id: Optional[str] = None,
) -> str:
    normalized = normalize_cli_type(cli_type)
    if cli_data_provider(normalized) == "codex":
        candidate = str(thread_id or attempt.cli_session_id or "").strip()
        if candidate:
            return candidate
        with session._lock:
            return str(session.codex_session_id or "").strip()
    if normalized == "claude":
        candidate = str(attempt.cli_session_id or "").strip()
        if candidate:
            return candidate
        with session._lock:
            return str(session.claude_session_id or "").strip()
    if normalized == "antigravity":
        candidate = str(attempt.cli_session_id or "").strip()
        if candidate:
            return candidate
        with session._lock:
            return str(session.antigravity_conversation_id or "").strip()
    if normalized == "deepseek":
        return str(attempt.cli_session_id or session.deepseek_session_id or "").strip()
    if normalized == "opencode":
        return str(attempt.cli_session_id or session.opencode_session_id or "").strip()
    return ""


def _context_usage_signature(context_usage: dict[str, Any] | None) -> tuple[tuple[str, str], ...] | None:
    if not context_usage:
        return None
    items: list[tuple[str, str]] = []
    for key, value in sorted(context_usage.items()):
        try:
            encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            encoded = str(value)
        items.append((str(key), encoded))
    return tuple(items)


def _build_deepseek_context_usage(
    usage: dict[str, Any] | None, *, session_id: str,
    context_usage: dict[str, Any] | None = None,
    provider: str | None = None,
) -> dict[str, Any] | None:
    base = dict(context_usage) if isinstance(context_usage, dict) else {}
    if not usage and not base:
        return None
    turn_usage = usage if isinstance(usage, dict) else {}
    names = {
        "input_tokens": "input_tokens", "output_tokens": "output_tokens",
        "cache_read_input_tokens": "cache_read_tokens",
        "cache_creation_input_tokens": "cache_write_tokens", "total_tokens": "total_tokens",
    }
    values = {
        target: turn_usage[source] for source, target in names.items()
        if type(turn_usage.get(source)) is int and turn_usage[source] >= 0
    }
    if not values and not base:
        return None
    has_context = any(
        key in base for key in ("used_tokens", "context_used", "context_window", "context_left_percent")
    )
    selected_provider = str(provider or "").strip()
    return {
        **base,
        "provider": selected_provider or str(base.get("provider") or "deepseek").strip() or "deepseek",
        "source": base.get("source") or "deepseek_headless",
        "session_id": session_id,
        "usage_scope": base.get("usage_scope") or ("conversation" if has_context else "turn"),
        "status_text": base.get("status_text") or ("上下文占用" if has_context else "本轮用量"),
        **values,
    }


def _build_opencode_context_usage(
    usage: dict[str, Any] | None,
    *,
    session_id: str,
    model: str | None = None,
    provider: str | None = None,
    context_window: int | None = None,
) -> dict[str, Any] | None:
    if not isinstance(usage, dict) or not usage:
        return None
    names = {
        "input_tokens": "input_tokens",
        "output_tokens": "output_tokens",
        "cache_read_input_tokens": "cache_read_tokens",
        "cache_creation_input_tokens": "cache_write_tokens",
        "total_tokens": "total_tokens",
    }
    values = {
        target: usage[source]
        for source, target in names.items()
        if type(usage.get(source)) is int and usage[source] >= 0
    }
    if not values:
        return None
    occupancy = usage.get("context_occupancy_tokens")
    used_tokens = int(occupancy) if isinstance(occupancy, int) and occupancy > 0 else int(values.get("total_tokens", 0) or 0)
    window = context_window or get_opencode_model_context_window(model, provider)
    base: dict[str, Any] = {
        "provider": str(provider or "opencode").strip() or "opencode",
        "source": "opencode_headless",
        "session_id": session_id,
        **values,
    }
    if window and window > 0 and used_tokens > 0:
        used_pct = round(min(100.0, used_tokens * 100.0 / window), 1)
        left_pct = round(max(0.0, 100.0 - (used_tokens * 100.0 / window)), 1)
        base.update({
            "used_tokens": used_tokens,
            "context_used": used_tokens,
            "context_window": window,
            "context_used_percent": used_pct,
            "context_left_percent": left_pct,
            "usage_scope": "conversation",
            "status_text": "上下文占用",
        })
    else:
        base.update({
            "usage_scope": "turn",
            "status_text": "本轮用量",
        })
    return base


# A compaction is inferred only when the remaining context jumps from below the
# first threshold to above the second one while the used tokens actually drop.
CLI_CONTEXT_COMPACTION_BEFORE_LEFT_PERCENT = 20
CLI_CONTEXT_COMPACTION_AFTER_LEFT_PERCENT = 80

# (remaining context percent, used tokens when known)
_ContextReading = tuple[float, int | None]


def _context_used_tokens(context_usage: dict[str, Any] | None) -> int | None:
    if not isinstance(context_usage, dict):
        return None
    for key in ("used_tokens", "context_used"):
        value = context_usage.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return max(0, int(value))
    return None


def _context_reading(context_usage: dict[str, Any] | None) -> _ContextReading | None:
    if not isinstance(context_usage, dict):
        return None
    used_tokens = _context_used_tokens(context_usage)
    left_percent = context_usage.get("context_left_percent")
    if isinstance(left_percent, (int, float)) and not isinstance(left_percent, bool):
        return float(left_percent), used_tokens
    context_window = context_usage.get("context_window")
    if (
        used_tokens is not None
        and isinstance(context_window, (int, float))
        and not isinstance(context_window, bool)
        and context_window > 0
    ):
        return max(0.0, min(100.0, (context_window - used_tokens) / context_window * 100)), used_tokens
    return None


def _is_context_compaction(previous: _ContextReading | None, current: _ContextReading) -> bool:
    if previous is None:
        return False
    previous_left, previous_used = previous
    current_left, current_used = current
    if previous_used is not None and current_used is not None and current_used >= previous_used:
        # A larger context window alone can raise the remaining percent.
        return False
    return (
        previous_left < CLI_CONTEXT_COMPACTION_BEFORE_LEFT_PERCENT
        and current_left > CLI_CONTEXT_COMPACTION_AFTER_LEFT_PERCENT
    )


def _context_compaction_count(context_usage: dict[str, Any] | None) -> int:
    if not isinstance(context_usage, dict):
        return 0
    value = context_usage.get("compaction_count")
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    return 0


def _with_compaction_count(
    context_usage: dict[str, Any] | None,
    *,
    previous_reading: _ContextReading | None,
    compaction_count: int,
    observed_count: int | None = None,
) -> tuple[dict[str, Any] | None, _ContextReading | None, int]:
    if not isinstance(context_usage, dict) or not context_usage:
        return context_usage, previous_reading, compaction_count

    current_reading = _context_reading(context_usage)
    if observed_count is not None:
        next_usage = dict(context_usage)
        next_usage["compaction_count"] = max(0, observed_count)
        return next_usage, current_reading, max(0, observed_count)
    if current_reading is None:
        return dict(context_usage), previous_reading, compaction_count

    next_count = compaction_count
    if _is_context_compaction(previous_reading, current_reading):
        next_count += 1

    next_usage = dict(context_usage)
    if next_count > 0:
        next_usage["compaction_count"] = next_count
    else:
        next_usage.pop("compaction_count", None)

    return next_usage, current_reading, next_count


def _with_turn_model(
    context_usage: dict[str, Any] | None,
    model: str | None,
) -> dict[str, Any] | None:
    if not isinstance(context_usage, dict) or not context_usage:
        return context_usage
    normalized_model = str(model or "").strip()
    if not normalized_model or str(context_usage.get("model") or "").strip():
        return context_usage
    return {**context_usage, "model": normalized_model}


def _build_antigravity_context_usage(
    usage: dict[str, Any] | None,
    *,
    model: str,
    session_id: str,
) -> dict[str, Any] | None:
    if not isinstance(usage, dict) or not usage:
        return None
    result: dict[str, Any] = {
        "provider": "antigravity",
        "source": "antigravity_stream_json",
        "session_id": str(session_id or "").strip(),
        "usage_scope": "conversation",
        "status_text": "CLI usage only · conversation total",
    }
    normalized_model = str(model or "").strip()
    if normalized_model:
        result["model"] = normalized_model
    for key in ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens"):
        value = usage.get(key)
        if type(value) is int and value >= 0:
            result[key] = value
    return result if any(key in result for key in ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens")) else None


def _merge_antigravity_context_usage(
    statusline_usage: dict[str, Any] | None,
    raw_usage: dict[str, Any] | None,
    *,
    model: str,
    session_id: str,
) -> dict[str, Any] | None:
    raw_context = _build_antigravity_context_usage(
        raw_usage,
        model=model,
        session_id=session_id,
    )
    if (
        not isinstance(statusline_usage, dict)
        or not statusline_usage
        or str(statusline_usage.get("source") or "") != "antigravity_statusline"
    ):
        return raw_context
    result = dict(statusline_usage)
    result.setdefault("provider", "antigravity")
    result.setdefault("source", "antigravity_statusline")
    result.setdefault("session_id", str(session_id or "").strip())
    result.setdefault("usage_scope", "conversation")
    if model and not str(result.get("model") or "").strip():
        result["model"] = model
    if raw_context is not None:
        result["turn_usage"] = {
            key: value
            for key, value in raw_context.items()
            if key in {"input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens"}
        }
    return result


async def _resolve_cli_context_usage_bounded(
    cli_type: str,
    session_id: str | None,
    *,
    cwd_hint: str | None,
    telemetry_path: str | None = None,
    timeout_seconds: float = CLI_CONTEXT_USAGE_RESOLVE_TIMEOUT_SECONDS,
) -> dict[str, Any] | None:
    normalized_session_id = str(session_id or "").strip()
    if not normalized_session_id:
        return None
    normalized_cli_type = cli_data_provider(cli_type)
    loop = asyncio.get_running_loop()
    task = loop.run_in_executor(
        _CLI_CONTEXT_USAGE_EXECUTOR,
        functools.partial(resolve_cli_context_usage, telemetry_path=telemetry_path) if telemetry_path else resolve_cli_context_usage,
        normalized_cli_type,
        normalized_session_id,
        cwd_hint,
    )
    done, _pending = await asyncio.wait({task}, timeout=timeout_seconds)
    if not done:
        def _consume_late_result(late_task: asyncio.Future[dict[str, Any] | None]) -> None:
            try:
                late_task.result()
            except Exception:
                logger.debug(
                    "异步查询 CLI context_usage 失败 cli_type=%s session_id=%s",
                    normalized_cli_type,
                    normalized_session_id,
                    exc_info=True,
                )

        task.add_done_callback(_consume_late_result)
        logger.debug(
            "查询 CLI context_usage 超时 cli_type=%s session_id=%s timeout=%.2f",
            normalized_cli_type,
            normalized_session_id,
            timeout_seconds,
        )
        return None
    try:
        return task.result()
    except Exception:
        logger.debug(
            "查询 CLI context_usage 失败 cli_type=%s session_id=%s",
            normalized_cli_type,
            normalized_session_id,
            exc_info=True,
        )
        return None


def _apply_agent_prompt_if_needed(
    prompt_text: str, agent: AgentProfile, session: UserSession, cli_type: str, *, new_thread: bool = False,
) -> str:
    if agent.id == "main" or (_current_native_session_id(session, cli_type) and not new_thread):
        return prompt_text
    wrapped, prompt_hash = build_agent_prompt_input(prompt_text, agent.system_prompt)
    with session._lock:
        session.agent_prompt_hash_seen = prompt_hash or None
    return wrapped


def _prepare_cli_attempt_state(session: UserSession, cli_type: str) -> CliAttemptState:
    with session._lock:
        if cli_data_provider(cli_type) == "codex":
            return CliAttemptState(
                cli_session_id=session.codex_session_id,
                resume_session=bool(session.codex_session_id),
                codex_session_id=session.codex_session_id,
            )
        if cli_type == "claude":
            if not session.claude_session_id:
                session.claude_session_id = str(uuid.uuid4())
                session.claude_session_initialized = False
            return CliAttemptState(
                cli_session_id=session.claude_session_id,
                resume_session=session.claude_session_initialized,
            )
        if cli_type == "antigravity":
            return CliAttemptState(
                cli_session_id=session.antigravity_conversation_id,
                resume_session=bool(session.antigravity_conversation_id),
            )
        if cli_type == "deepseek":
            return CliAttemptState(
                cli_session_id=session.deepseek_session_id,
                resume_session=bool(session.deepseek_session_id),
            )
        if cli_type == "opencode":
            return CliAttemptState(
                cli_session_id=session.opencode_session_id,
                resume_session=bool(session.opencode_session_id),
            )
    return CliAttemptState(cli_session_id=None, resume_session=False)


def _clear_invalid_cli_session(session: UserSession, cli_type: str) -> bool:
    with session._lock:
        if cli_data_provider(cli_type) == "codex":
            if session.codex_session_id is None:
                return False
            session.codex_session_id = None
            return True
        if cli_type == "claude":
            changed = session.claude_session_id is not None or session.claude_session_initialized
            session.claude_session_id = None
            session.claude_session_initialized = False
            return changed
        if cli_type == "antigravity":
            if session.antigravity_conversation_id is None:
                return False
            session.antigravity_conversation_id = None
            return True
        if cli_type == "deepseek":
            changed = session.deepseek_session_id is not None
            session.deepseek_session_id = None
            return changed
        if cli_type == "opencode":
            changed = session.opencode_session_id is not None
            session.opencode_session_id = None
            return changed
    return False


def _parse_codex_event(line: str) -> tuple[dict[str, Optional[str]], dict[str, Any]]:
    try:
        event: Any = json.loads(line)
    except json.JSONDecodeError:
        return dict(_CODEX_EMPTY_PARSED), {}
    if not isinstance(event, dict):
        return dict(_CODEX_EMPTY_PARSED), {}
    return _parse_codex_event_dict(event), event


def _extract_codex_content_text_from_event(content: Any) -> Optional[str]:
    if isinstance(content, str) and content.strip():
        return content.strip()
    if not isinstance(content, list):
        return None

    text_parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").strip()
        if block_type not in {"text", "output_text"}:
            continue
        text_value = block.get("text")
        if isinstance(text_value, str) and text_value.strip():
            text_parts.append(text_value.strip())
    return "\n".join(text_parts).strip() or None


def _extract_codex_thread_id_from_event(event: dict[str, Any]) -> Optional[str]:
    for key in ("thread_id", "threadId", "session_id", "sessionId", "conversation_id", "conversationId"):
        value = event.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    for nested_key in ("thread", "session", "conversation"):
        nested = event.get(nested_key)
        if not isinstance(nested, dict):
            continue
        for key in ("id", "thread_id", "threadId", "session_id", "sessionId", "conversation_id", "conversationId"):
            value = nested.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _extract_codex_error_text_from_event(event: dict[str, Any]) -> Optional[str]:
    values: list[str] = []

    def append(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            values.append(value.strip())

    append(event.get("message"))
    append(event.get("error"))
    error = event.get("error")
    if isinstance(error, dict):
        append(error.get("message"))
        append(error.get("detail"))
        append(error.get("code"))
    for key in ("detail", "details", "reason"):
        append(event.get(key))
    return "\n".join(dict.fromkeys(values)).strip() or None


def _parse_codex_event_dict(event: dict[str, Any]) -> dict[str, Optional[str]]:
    result = dict(_CODEX_EMPTY_PARSED)
    result["thread_id"] = _extract_codex_thread_id_from_event(event)
    event_type = str(event.get("type") or "").strip()

    if event_type == "error":
        result["error_text"] = _extract_codex_error_text_from_event(event)
        return result

    if event_type in {"response_item", "event_msg"}:
        payload = event.get("item")
        if not isinstance(payload, dict):
            payload = event.get("payload")
        if not isinstance(payload, dict):
            return result
        payload_type = str(payload.get("type") or "").strip()
        if payload_type == "message":
            role = str(payload.get("role") or "").strip().lower()
            if role != "assistant":
                return result
            text_value = _extract_codex_content_text_from_event(payload.get("content"))
            if not text_value:
                return result
            phase = str(payload.get("phase") or "").strip().lower()
            if phase in {"final", "final_answer"}:
                result["completed_text"] = text_value
            else:
                result["delta_text"] = text_value
            return result
        if payload_type == "agent_message":
            message = payload.get("message")
            if isinstance(message, str) and message.strip():
                text_value = message.strip()
                phase = str(payload.get("phase") or "").strip().lower()
                if phase in {"commentary", "progress", "partial"}:
                    result["delta_text"] = text_value
                else:
                    result["completed_text"] = text_value
            return result
        return result

    if not event_type.startswith("item."):
        return result
    item = event.get("item")
    if not isinstance(item, dict):
        return result
    item_type = str(item.get("type") or "").strip()
    if item_type not in {"agent_message", "assistant_message"}:
        return result
    text_value = item.get("text")
    delta_value = item.get("delta")

    if event_type == "item.completed":
        if isinstance(text_value, str) and text_value:
            phase = str(item.get("phase") or "").strip().lower()
            if phase in {"commentary", "progress", "partial"}:
                result["delta_text"] = text_value
            else:
                result["completed_text"] = text_value
        return result

    if event_type == "item.delta":
        if isinstance(delta_value, str) and delta_value:
            result["delta_text"] = delta_value
        elif isinstance(text_value, str) and text_value:
            result["delta_text"] = text_value
    return result


class _StreamPreviewState:
    def __init__(self, cli_type: str, *, named_chat: bool = False, plain_stdout: bool = False):
        self.cli_type = cli_type
        self.terminal_failed = False
        self.diagnostic_event = False
        self.saw_diagnostic = False
        # DeepSeek's and OpenCode's parsers already keep diagnostics separate from the message body.
        self._assistant_output = (
            _BoundedOutputBuffer(_CLI_OUTPUT_LIMITS.final_text_max_bytes)
            if named_chat and cli_type not in {"deepseek", "opencode"}
            else None
        )
        self.plain_stdout = named_chat and plain_stdout
        parser_type = (
            CodexJsonStreamParser
            if cli_data_provider(cli_type) == "codex"
            else AntigravityJsonStreamParser
            if cli_type == "antigravity"
            else DeepSeekJsonStreamParser
            if cli_type == "deepseek"
            else OpenCodeJsonStreamParser
            if cli_type == "opencode"
            else ClaudeJsonStreamParser
        )
        self._parser = parser_type(
            raw_tail_max_bytes=_CLI_OUTPUT_LIMITS.raw_tail_max_bytes,
            final_text_max_bytes=_CLI_OUTPUT_LIMITS.final_text_max_bytes,
        )

    def consume(
        self,
        chunk: str,
        *,
        parsed_event: dict[str, Any] | None = None,
    ) -> dict[str, Optional[str]]:
        if self.plain_stdout:
            self._assistant_output.append(chunk)
            return {}
        parsed = self._parser.consume_line(str(chunk or ""), parsed_event=parsed_event)
        event = parsed_event or {}
        claude_error = self.cli_type == "claude" and (
            event.get("is_error") or str(event.get("subtype") or "").startswith("error")
            or (event.get("type") == "assistant" and event.get("error"))
        )
        self.diagnostic_event = bool(parsed.get("error_text") or claude_error)
        self.saw_diagnostic |= self.diagnostic_event
        if event.get("type") == "turn.failed" or claude_error:
            self.terminal_failed = True
        if self._assistant_output is not None and not self.diagnostic_event:
            if parsed.get("completed_text"):
                self._assistant_output.replace(parsed["completed_text"])
            elif parsed.get("delta_text"):
                self._assistant_output.append(parsed["delta_text"])
        return parsed

    @property
    def assistant_text(self) -> str:
        if self.plain_stdout:
            return ""
        return self._assistant_output.text() if self._assistant_output is not None else (self._parser.preview_text or "")

    def named_reply(self, *, successful_exit: bool) -> str:
        if self.plain_stdout and successful_exit:
            return self._assistant_output.text().strip()
        return self.assistant_text

    def status_event(self, *, elapsed_seconds: int) -> dict[str, Any]:
        event: dict[str, Any] = {"type": "status", "elapsed_seconds": elapsed_seconds}
        preview_text = self.assistant_text
        if preview_text:
            event["preview_text"] = preview_text[-800:]
            if self.cli_type == "antigravity":
                event["replace_text"] = preview_text[-800:]
        return event

    def result(self):
        return self._parser.result()


def _codex_server_owner(session: UserSession) -> tuple[int, int, str]:
    return (session.bot_id, chat_session_user_id(session.user_id), session.storage_scope)


def _invalidate_codex_server_voice(session: UserSession, conversation_id: str) -> None:
    normalized_conversation_id = str(conversation_id or "").strip()
    if not normalized_conversation_id:
        return
    from bot.codex_server.voice import voice_leases

    voice_leases.invalidate((*_codex_server_owner(session), normalized_conversation_id))


def get_codex_server_voice_session(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    agent_id: str = "main",
    execution_mode: str = "",
    conversation_id: str = "",
    session_epoch: int | str | None = None,
    allow_voice_recovery: bool = False,
    recovery_actor: tuple[str, int] | None = None,
    client_generation: str = "",
    recovery_token: str = "",
):
    if not config.TCB_CODEX_SERVER_VOICE_ENABLED:
        _raise(403, "voice_disabled", "语音连接未启用")
    profile, _agent, session = get_chat_session_for_alias(manager, alias, user_id, agent_id)
    resolved_mode = _resolve_requested_execution_mode(execution_mode, profile)
    if normalize_cli_type(profile.cli_type) != "codex_server":
        _raise(409, "voice_unsupported_cli", "语音连接仅支持 codex_server")
    if resolved_mode != EXECUTION_MODE_CLI or str(execution_mode or "").strip().lower() not in {"", "cli"}:
        _raise(409, "voice_unsupported_execution_mode", "语音连接仅支持 cli 执行模式")
    requested_conversation_id = str(conversation_id or "").strip()
    try:
        requested_epoch = int(session_epoch)
    except (TypeError, ValueError):
        _raise(400, "voice_session_binding_required", "语音连接缺少有效的 session_epoch")
    with session._lock:
        active_conversation_id = str(session.active_conversation_id or "").strip()
        current_epoch = max(0, int(getattr(session, "session_epoch", 0) or 0))
        current_agent_id = str(session.agent_id or "main").strip().lower() or "main"
        session_is_processing = bool(session.is_processing)
    if session_is_processing:
        from bot.codex_server.voice import voice_leases

        can_recover = bool(
            allow_voice_recovery
            and recovery_actor is not None
            and client_generation
            and recovery_token
            and voice_leases.can_recover(
                (session.bot_id, chat_session_user_id(session.user_id), session.agent_id, active_conversation_id),
                recovery_actor,
                client_generation,
                recovery_token,
            )
        )
        if not can_recover:
            _raise(409, "voice_task_active", "当前有活动任务，语音任务/混合输入将在 M2 支持")
    if str(agent_id or "main").strip().lower() != current_agent_id:
        _raise(409, "voice_session_changed", "当前 agent 会话已切换")
    if requested_epoch != current_epoch or requested_conversation_id != active_conversation_id:
        _raise(409, "voice_session_changed", "当前聊天会话已切换")
    conversation_id = active_conversation_id
    if not conversation_id:
        _raise(409, "voice_conversation_required", "请先选择当前聊天会话")
    store = _get_chat_store(session)
    try:
        conversation = store.get_conversation(conversation_id)
    except KeyError:
        _raise(409, "voice_session_changed", "当前聊天会话已失效")
    if (conversation.get("bot_id") != session.bot_id or conversation.get("user_id") != session.user_id
            or str(conversation.get("agent_id") or "main") != session.storage_scope
            or conversation.get("working_dir") != session.working_dir or conversation.get("archived_at")
            or conversation.get("native_provider") not in {"", None, "codex", "codex_server"}):
        _raise(409, "voice_session_changed", "当前聊天会话不支持语音")
    _ensure_conversation_execution_mode(conversation, EXECUTION_MODE_CLI)
    return profile, session, conversation_id


async def open_codex_server_voice_runtime(profile: BotProfile, session: UserSession,
                                        conversation_id: str, *, allow_unsafe_cli: bool = False,
                                        actor: dict[str, Any] | None = None,
                                        voice_lease: Any | None = None):
    """Open only a server-resolved binding. Voice does not create chat turns."""
    from bot.codex_server.runtime import CodexServerRuntimeRequest, get_codex_server_registry

    thread_id = str(session.codex_session_id or "")
    if not thread_id:
        try:
            thread_id = str(_get_chat_store(session).get_conversation(conversation_id).get("native_session_id") or "")
        except KeyError:
            _raise(409, "voice_session_changed", "当前聊天会话已失效")
    epoch, cwd = session.session_epoch, session.working_dir
    env = _build_cli_env("codex_server")
    if getattr(profile, "remote_workspace", None):
        env.update(_prepare_remote_chat_for_api(profile).env)
    resolved_cli = resolve_cli_executable(profile.cli_path, session.working_dir)
    if resolved_cli is None:
        _raise(400, "cli_not_found", msg("chat", "no_cli", cli_path=profile.cli_path))
    params = _effective_cli_params(
        profile,
        profile.cli_params,
        "",
        allow_unsafe_cli=allow_unsafe_cli,
    )
    registry = get_codex_server_registry()
    allow_voice_rebind = bool(getattr(voice_lease, "recovery_claimed", False))
    runtime = await registry.open_or_create(CodexServerRuntimeRequest(
        owner_key=_codex_server_owner(session),
        conversation_id=conversation_id,
        command=resolved_cli,
        cwd=session.working_dir,
        env=env,
        params_config=params,
        thread_id=thread_id,
        experimental_api=True,
        agent_label=f"{session.bot_alias}.{session.agent_id}",
    ), allow_voice_rebind=allow_voice_rebind)
    with session._lock:
        changed = (
            session.active_conversation_id != conversation_id
            or session.session_epoch != epoch
            or session.working_dir != cwd
            or (session.is_processing and not allow_voice_rebind)
        )
    if changed:
        await registry.close_owner(_codex_server_owner(session))
        _raise(409, "voice_session_changed", "当前聊天会话已切换")
    if not thread_id or thread_id != runtime.thread_id:
        with session._lock:
            session.codex_session_id = runtime.thread_id
        session.persist()
        _get_chat_store(session).set_conversation_native_session(conversation_id, runtime.thread_id)
    from bot.web.voice_task_persistence import VoiceTaskPersistence
    current_persistence = getattr(runtime, "voice_persistence", None)
    if current_persistence is None:
        runtime.voice_persistence = VoiceTaskPersistence(
            _history_service_for_execution_mode(session, EXECUTION_MODE_CLI),
            profile,
            session,
            conversation_id,
            runtime,
            actor=actor,
        )
    return runtime


def _codex_server_steering_turn_id(registry: Any, session: UserSession, fallback: str) -> str:
    """Resolve the app-server turn id behind the persisted web turn id."""
    runtimes = getattr(registry, "_runtimes", None)
    if isinstance(runtimes, dict):
        runtime = runtimes.get(_codex_server_owner(session))
        native_turn_id = str(
            getattr(runtime, "active_turn_id", "")
            or getattr(runtime, "turn_id", "")
            or getattr(runtime, "_turn_id", "")
            or getattr(runtime, "voice_turn_id", "")
            or getattr(runtime, "_voice_turn_id", "")
            or ""
        ).strip()
        if native_turn_id:
            return native_turn_id
    return fallback


def _release_codex_server(session: UserSession) -> None:
    from bot.codex_server.runtime import get_codex_server_registry
    get_codex_server_registry().release_owner(_codex_server_owner(session))


class _CodexServerOutputReader:
    """Feed one app-server turn into the shared CLI persistence and SSE loop."""

    def __init__(self, runtime: Any, prompt: str, output_queue: queue.Queue[Any]):
        self.runtime = runtime
        self.output_queue = output_queue
        self.done = threading.Event()
        self.returncode = 0
        self._closing = False
        self.task = asyncio.create_task(self._read(prompt))

    async def _put(self, value: Any) -> None:
        while not self._closing:
            try:
                self.output_queue.put_nowait(value)
                return
            except queue.Full:
                await asyncio.sleep(0.01)

    async def _read(self, prompt: str) -> None:
        try:
            async for event in self.runtime.stream_turn(prompt):
                await self._put(json.dumps(event, ensure_ascii=False) + "\n")
            self.returncode = int(self.runtime.returncode or 0)
        except asyncio.CancelledError:
            self.returncode = -1
            raise
        except Exception as exc:
            self.returncode = -1
            await self._put(json.dumps({"type": "turn.failed", "error": {"message": str(exc)}}) + "\n")
        finally:
            await self._put(_PROCESS_STDOUT_EOF)
            self.done.set()

    async def close(self, *, abort: bool) -> None:
        if abort:
            self._closing = True
            try:
                await self.runtime.interrupt()
            finally:
                if not self.task.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(self.task), timeout=5.0)
                    except (asyncio.TimeoutError, asyncio.CancelledError):
                        self.task.cancel()
                        await self.runtime.close()
                        await asyncio.gather(self.task, return_exceptions=True)
        if not self.task.done():
            await self.task
        elif not self.task.cancelled():
            self.task.result()


def _load_codex_json_event(line: str) -> dict[str, Any]:
    _parsed, event = _parse_codex_event(line)
    return event


def _codex_line_allows_quiet_finish(
    line: str,
    completed_text: str,
    event: dict[str, Any] | None = None,
) -> bool:
    if event is None:
        event = _load_codex_json_event(line)
    event_type = str(event.get("type") or "").strip()
    if event_type == "turn.completed":
        return True

    payload: Any = None
    if event_type == "event_msg":
        payload = event.get("payload")
    elif event_type == "response_item":
        payload = event.get("item")

    if not isinstance(payload, dict):
        return False

    payload_type = str(payload.get("type") or "").strip()
    if event_type == "event_msg" and payload_type == "agent_message" and completed_text:
        phase = str(payload.get("phase") or "").strip().lower()
        return phase not in {"commentary", "progress", "partial"}
    if event_type == "response_item" and payload_type == "message":
        phase = str(payload.get("phase") or "").strip().lower()
        return bool(completed_text and phase in {"final", "final_answer"})
    return False


def _advance_codex_done_candidate(
    line: str,
    *,
    thread_id: Optional[str],
    candidate_text: Optional[str],
    candidate_seen_at: Optional[float],
    now: float,
    event: dict[str, Any] | None = None,
) -> tuple[Optional[str], Optional[str], Optional[float]]:
    stripped = line.strip()
    if not stripped:
        return thread_id, candidate_text, candidate_seen_at

    if event is None:
        parsed, event = _parse_codex_event(stripped)
    else:
        parsed = _parse_codex_event_dict(event)
    next_thread_id = thread_id
    if parsed["thread_id"]:
        next_thread_id = parsed["thread_id"]

    completed_text = str(parsed.get("completed_text") or "").strip()
    if completed_text:
        candidate_text = completed_text

    if _codex_line_allows_quiet_finish(stripped, completed_text, event):
        return next_thread_id, candidate_text, now

    return next_thread_id, candidate_text, candidate_seen_at


def _trace_event_key(event: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(event.get("kind") or ""),
        str(event.get("raw_type") or ""),
        str(event.get("call_id") or ""),
        str(event.get("summary") or ""),
    )


def _merge_trace_events(*sources: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for source in sources:
        for item in source or []:
            if not isinstance(item, dict):
                continue
            key = _trace_event_key(item)
            if key in seen:
                continue
            seen.add(key)
            merged.append(dict(item))
    return merged


def _build_terminal_trace(
    *,
    live_trace: list[dict[str, Any]],
    stop_requested: bool,
    returncode: int,
    error_detail: str = "",
    force_error: bool = False,
) -> list[dict[str, Any]]:
    trace = _merge_trace_events(live_trace)
    if stop_requested:
        return _merge_trace_events(
            trace,
            [{"kind": "cancelled", "source": "runtime", "summary": "用户终止输出"}],
        )
    if force_error or (isinstance(returncode, int) and returncode not in (0,)):
        summary = f"命令退出码 {returncode}" if isinstance(returncode, int) and returncode not in (0,) else "CLI 返回失败状态"
        detail = str(error_detail or "").strip()
        if detail:
            summary = f"{summary}\n{detail[-2000:]}"
        return _merge_trace_events(
            trace,
            [{"kind": "error", "source": "runtime", "summary": summary}],
        )
    return trace


def _format_cli_error_display(
    response: str,
    *,
    returncode: int,
    completion_state: str,
) -> str:
    raw_text = str(response or "")
    if completion_state != "error" or not isinstance(returncode, int) or returncode == 0:
        return raw_text

    text = raw_text.strip()
    prefix = f"命令退出码 {returncode}"
    if text == prefix or text.startswith(f"{prefix}\n"):
        return text
    if not text:
        return prefix
    return f"{prefix}\n{text}"


async def _reconcile_native_trace_before_completion(
    service: ChatHistoryService,
    turn_handle,
    *,
    profile: BotProfile,
    session: UserSession,
    user_text: str,
    assistant_text: str,
    completion_state: str,
    native_session_id: str | None,
    poll_attempts: int = 4,
    poll_interval_seconds: float = 0.1,
) -> None:
    started_at = time.perf_counter()
    provider = normalize_cli_type(getattr(profile, "cli_type", ""))
    if provider in {"deepseek", "opencode"}:
        return
    if completion_state != "completed":
        return
    normalized_session_id = str(native_session_id or "").strip()
    if not normalized_session_id:
        return

    # Reading a native transcript takes seconds for large sessions; on the event loop it
    # froze every stream and request of the host, so it runs on its own small pool.
    attempts_used, recovered = await asyncio.get_running_loop().run_in_executor(
        _NATIVE_TRACE_RECONCILE_EXECUTOR,
        functools.partial(
            _reconcile_native_trace_attempts,
            service,
            turn_handle,
            profile=profile,
            session=session,
            user_text=user_text,
            assistant_text=assistant_text,
            provider=provider,
            native_session_id=normalized_session_id,
            attempts=max(1, int(poll_attempts)),
            poll_interval_seconds=poll_interval_seconds,
        ),
    )
    elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
    diag_log_slow(
        logger,
        "trace_reconcile_slow",
        elapsed_ms,
        alias=session.bot_alias,
        agent=session.agent_id,
        provider=provider,
        turn_id=getattr(turn_handle, "turn_id", ""),
        attempts=attempts_used,
        recovered=recovered,
    )


def _reconcile_native_trace_attempts(
    service: ChatHistoryService,
    turn_handle,
    *,
    profile: BotProfile,
    session: UserSession,
    user_text: str,
    assistant_text: str,
    provider: str,
    native_session_id: str,
    attempts: int,
    poll_interval_seconds: float,
) -> tuple[int, bool]:
    """Poll briefly for the CLI's final transcript writes; returns (attempts used, recovered)."""
    last_signature = None
    for attempt_index in range(attempts):
        signature = native_transcript_signature(provider, native_session_id, cwd_hint=session.working_dir)
        # An unchanged transcript would give the previous attempt's answer again.
        if attempt_index == 0 or signature is None or signature != last_signature:
            if service.reconcile_turn_trace(
                turn_handle,
                profile=profile,
                session=session,
                user_text=user_text,
                assistant_text=assistant_text,
                native_session_id=native_session_id,
            ):
                return attempt_index + 1, True
            last_signature = signature
        if attempt_index + 1 < attempts:
            time.sleep(poll_interval_seconds)
    return attempts, False


def _resolve_completion_state(
    session: UserSession,
    *,
    returncode: int,
    response_text: str,
    force_error: bool = False,
) -> str:
    with session._lock:
        stop_requested = bool(session.stop_requested)
    has_response = bool(str(response_text or "").strip())
    if stop_requested and (not isinstance(returncode, int) or returncode != 0):
        return "cancelled"
    if stop_requested and returncode == 0 and has_response:
        return "completed"
    if stop_requested:
        return "cancelled"
    if force_error:
        return "error"
    if isinstance(returncode, int) and returncode not in (0,):
        return "error"
    return "completed"


def _decorate_codex_resume_error(
    response: str,
    *,
    session_id: Optional[str],
    returncode: int,
) -> tuple[str, bool]:
    normalized = str(response or "").strip()
    if not should_suggest_reset_codex_session(session_id, normalized, returncode):
        return normalized, False

    hint = str(msg("chat", "codex_resume_reset_hint") or "").strip()
    if not hint:
        return normalized, True
    if "新会话" in normalized or "重置会话" in normalized:
        return normalized, True
    if not normalized:
        return hint, True
    return f"{normalized}\n\n{hint}", True


def _calculate_elapsed_seconds(loop: asyncio.AbstractEventLoop, started_at: float) -> int:
    return max(0, int(loop.time() - started_at))


def _wait_for_process_exit_sync(process: subprocess.Popen, timeout: float) -> Optional[int]:
    try:
        return process.wait(timeout=timeout)
    except Exception:
        return None


def _resolve_process_returncode(process: subprocess.Popen | None, waited_returncode: Any = None) -> int:
    if isinstance(waited_returncode, int):
        return waited_returncode
    candidate = getattr(process, "returncode", None) if process is not None else None
    if isinstance(candidate, int):
        return candidate
    if process is None:
        return -1
    try:
        polled = process.poll()
    except Exception:
        return -1
    return polled if isinstance(polled, int) else -1


def _terminate_process_sync(process: subprocess.Popen, kill_timeout: float = 2.0) -> None:
    try:
        if process.poll() is not None:
            pass
        else:
            terminate_process_tree_sync(process)
    except Exception:
        pass


PROCESS_STDOUT_EXIT_DRAIN_SECONDS = 0.2
_PROCESS_STDOUT_EOF = object()
_CLI_OUTPUT_LIMITS = get_cli_output_limits()
_CLI_STREAM_DRAIN_BATCH_SIZE = 64


class CliOutputLimitError(RuntimeError):
    pass


class _BoundedOutputBuffer:
    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max(1, int(max_bytes))
        self._data = bytearray()
        self.truncated = False

    def append(self, text: str) -> None:
        self._data.extend(str(text or "").encode("utf-8", errors="replace"))
        if len(self._data) > self.max_bytes:
            del self._data[: len(self._data) - self.max_bytes]
            self.truncated = True

    def text(self) -> str:
        value = bytes(self._data).decode("utf-8", errors="ignore")
        if self.truncated:
            return f"[前序输出已截断]\n{value}"
        return value

    def replace(self, text: str) -> None:
        self._data.clear()
        self.truncated = False
        self.append(text)


class _ProcessStdoutReader:
    def __init__(
        self,
        process: subprocess.Popen,
        output_queue: queue.Queue[Any],
        *,
        max_line_bytes: int,
        max_total_bytes: int | None,
    ) -> None:
        self.process = process
        self.output_queue = output_queue
        self.max_line_bytes = max(1, int(max_line_bytes))
        parsed_total = int(max_total_bytes) if max_total_bytes is not None else 0
        self.max_total_bytes = max(self.max_line_bytes, parsed_total) if parsed_total > 0 else None
        self.done = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="cli-stdout-reader", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def request_stop(self) -> None:
        self._stop.set()

    def stop(self) -> None:
        self.request_stop()

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    def _put(self, item: Any) -> bool:
        while not self._stop.is_set():
            try:
                self.output_queue.put(item, timeout=0.1)
                return True
            except queue.Full:
                continue
        return False

    def _put_critical(self, item: Any) -> None:
        while True:
            try:
                self.output_queue.put(item, timeout=0.1)
                return
            except queue.Full:
                if self._stop.is_set():
                    return

    def _run(self) -> None:
        total_bytes = 0
        try:
            stdout = self.process.stdout
            if stdout is None or not hasattr(stdout, "readline"):
                return
            while not self._stop.is_set():
                line = stdout.readline(self.max_line_bytes + 1)
                if not line:
                    break
                line_bytes = len(str(line).encode("utf-8", errors="replace"))
                if line_bytes > self.max_line_bytes:
                    raise CliOutputLimitError(f"CLI 单行输出超过 {self.max_line_bytes} 字节")
                total_bytes += line_bytes
                if self.max_total_bytes is not None and total_bytes > self.max_total_bytes:
                    raise CliOutputLimitError(f"CLI 累计输出超过 {self.max_total_bytes} 字节")
                if not self._put(line):
                    return
        except Exception as exc:
            if not self._stop.is_set():
                self._put_critical(exc)
        finally:
            self._put_critical(_PROCESS_STDOUT_EOF)
            self.done.set()


class _ProcessStderrReader:
    """Continuously consume diagnostic stderr without feeding the JSON parser."""

    def __init__(
        self,
        process: subprocess.Popen,
        *,
        max_bytes: int,
    ) -> None:
        self.process = process
        self._buffer = _BoundedOutputBuffer(max_bytes)
        self.done = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="cli-stderr-reader", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def request_stop(self) -> None:
        self._stop.set()

    def stop(self) -> None:
        self.request_stop()

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    @property
    def text(self) -> str:
        return self._buffer.text()

    def _run(self) -> None:
        try:
            stderr = getattr(self.process, "stderr", None)
            if stderr is None or not hasattr(stderr, "readline"):
                return
            while not self._stop.is_set():
                line = stderr.readline(4096)
                if not line:
                    break
                self._buffer.append(str(line))
        except Exception:
            if not self._stop.is_set():
                logger.debug("CLI stderr reader failed", exc_info=True)
        finally:
            self.done.set()


def _request_process_stdout_reader_stop(reader: Any) -> None:
    request_stop = getattr(reader, "request_stop", None)
    if callable(request_stop):
        request_stop()
        return
    stop = getattr(reader, "stop", None)
    if callable(stop):
        stop()


def _request_process_stderr_reader_stop(reader: Any) -> None:
    request_stop = getattr(reader, "request_stop", None)
    if callable(request_stop):
        request_stop()
        return
    stop = getattr(reader, "stop", None)
    if callable(stop):
        stop()


def _start_process_stderr_reader(
    process: subprocess.Popen,
    *,
    max_bytes: int = _CLI_OUTPUT_LIMITS.raw_tail_max_bytes,
) -> _ProcessStderrReader:
    reader = _ProcessStderrReader(process, max_bytes=max_bytes)
    reader.start()
    return reader


def _start_process_stdout_reader(
    process: subprocess.Popen,
    output_queue: queue.Queue[Any],
    *,
    max_line_bytes: int = _CLI_OUTPUT_LIMITS.max_line_bytes,
    max_total_bytes: int | None = _CLI_OUTPUT_LIMITS.max_total_bytes,
) -> _ProcessStdoutReader:
    reader = _ProcessStdoutReader(
        process,
        output_queue,
        max_line_bytes=max_line_bytes,
        max_total_bytes=max_total_bytes,
    )
    reader.start()
    return reader


_CLI_PROCESS_LIFECYCLE_ATTR = "_tcb_cli_process_lifecycle"
_CLI_READER_CLEANUP_TIMEOUT_SECONDS = 1.0
_CLI_DEFERRED_CLEANUP_TIMEOUT_SECONDS = 30.0


@dataclass
class _CliProcessLifecycle:
    process: Any
    process_tree: ProcessTreeHandle
    reader: _ProcessStdoutReader | None = None
    stderr_reader: _ProcessStderrReader | None = None
    cleanup_task: asyncio.Task[None] | None = field(default=None, repr=False)
    state_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    streams_closed: bool = False
    finalizer_started: bool = False


def _create_cli_process_lifecycle(
    process: Any,
    *,
    contain_process_tree: bool = True,
    agent_label: str = "",
) -> _CliProcessLifecycle:
    lifecycle = _CliProcessLifecycle(
        process=process,
        process_tree=attach_process_tree(
            process,
            terminate_fallback=_terminate_process_sync,
            use_job=contain_process_tree,
            agent_label=agent_label,
        ),
    )
    try:
        setattr(process, _CLI_PROCESS_LIFECYCLE_ATTR, lifecycle)
    except Exception:
        pass
    return lifecycle


def _get_cli_process_lifecycle(process: Any) -> _CliProcessLifecycle | None:
    lifecycle = getattr(process, _CLI_PROCESS_LIFECYCLE_ATTR, None)
    return lifecycle if isinstance(lifecycle, _CliProcessLifecycle) else None


def _ensure_cli_process_lifecycle(
    process: Any,
    lifecycle: _CliProcessLifecycle | None = None,
) -> _CliProcessLifecycle:
    return lifecycle or _get_cli_process_lifecycle(process) or _create_cli_process_lifecycle(process)


async def _terminate_cli_process_lifecycle(lifecycle: _CliProcessLifecycle) -> None:
    await asyncio.to_thread(lifecycle.process_tree.terminate)


def _deferred_cli_stream_cleanup(lifecycle: _CliProcessLifecycle) -> None:
    reader = lifecycle.reader
    if reader is not None:
        if not reader.done.wait(_CLI_DEFERRED_CLEANUP_TIMEOUT_SECONDS):
            logger.warning(
                "CLI stdout reader 清理超时，保留流以避免跨线程 close: pid=%s",
                getattr(lifecycle.process, "pid", 0),
            )
            return
        reader.join(0.1)
    stderr_reader = lifecycle.stderr_reader
    if stderr_reader is not None:
        if not stderr_reader.done.wait(_CLI_DEFERRED_CLEANUP_TIMEOUT_SECONDS):
            logger.warning(
                "CLI stderr reader 清理超时，保留流以避免跨线程 close: pid=%s",
                getattr(lifecycle.process, "pid", 0),
            )
            return
        stderr_reader.join(0.1)
    _close_cli_process_streams_once(lifecycle)


def _close_cli_process_streams_once(lifecycle: _CliProcessLifecycle) -> None:
    with lifecycle.state_lock:
        if lifecycle.streams_closed:
            return
        lifecycle.streams_closed = True
    close_process_streams(lifecycle.process)


def _start_deferred_cli_stream_cleanup(lifecycle: _CliProcessLifecycle) -> None:
    with lifecycle.state_lock:
        if lifecycle.finalizer_started:
            return
        lifecycle.finalizer_started = True
    threading.Thread(
        target=_deferred_cli_stream_cleanup,
        args=(lifecycle,),
        name="cli-stream-finalizer",
        daemon=True,
    ).start()


async def _run_cli_process_lifecycle_cleanup(lifecycle: _CliProcessLifecycle) -> None:
    await _terminate_cli_process_lifecycle(lifecycle)
    await asyncio.to_thread(lifecycle.process_tree.close)

    reader = lifecycle.reader
    stderr_reader = lifecycle.stderr_reader
    if reader is not None:
        reader_done = await asyncio.to_thread(
            reader.done.wait,
            _CLI_READER_CLEANUP_TIMEOUT_SECONDS,
        )
        if not reader_done:
            _start_deferred_cli_stream_cleanup(lifecycle)
            return
        await asyncio.to_thread(reader.join, 0.1)

    if stderr_reader is not None:
        stderr_done = await asyncio.to_thread(
            stderr_reader.done.wait,
            _CLI_READER_CLEANUP_TIMEOUT_SECONDS,
        )
        if not stderr_done:
            _start_deferred_cli_stream_cleanup(lifecycle)
            return
        await asyncio.to_thread(stderr_reader.join, 0.1)

    await asyncio.to_thread(_close_cli_process_streams_once, lifecycle)


async def _cleanup_cli_process_lifecycle(
    lifecycle: _CliProcessLifecycle,
    *,
    abort: bool,
) -> None:
    if abort and lifecycle.reader is not None:
        _request_process_stdout_reader_stop(lifecycle.reader)
    if abort and lifecycle.stderr_reader is not None:
        _request_process_stderr_reader_stop(lifecycle.stderr_reader)
    cleanup_task = lifecycle.cleanup_task
    if cleanup_task is None:
        cleanup_task = asyncio.create_task(
            _run_cli_process_lifecycle_cleanup(lifecycle),
            name="cli-process-cleanup",
        )
        lifecycle.cleanup_task = cleanup_task
    await asyncio.shield(cleanup_task)


def _maybe_stop_waiting_for_stdout_after_exit(
    process: subprocess.Popen,
    reader: _ProcessStdoutReader,
    output_queue: queue.Queue[Any],
    exit_seen_at: float | None,
    *,
    drain_seconds: float = PROCESS_STDOUT_EXIT_DRAIN_SECONDS,
) -> tuple[bool, float | None]:
    if reader.done.is_set():
        return False, None
    if process.poll() is None:
        return False, None
    now = time.monotonic()
    if exit_seen_at is None:
        return False, now
    if not output_queue.empty():
        return False, exit_seen_at
    if now - exit_seen_at < drain_seconds:
        return False, exit_seen_at
    return True, exit_seen_at


def _reset_session_runtime_flags(session: UserSession) -> None:
    session.process = None
    session.is_processing = False
    session.stop_requested = False
    session.running_user_text = None
    session.running_preview_text = ""
    session.running_started_at = None
    session.running_updated_at = None


def _log_cli_history_reconcile_result(task: asyncio.Task[Any]) -> None:
    try:
        task.result()
    except asyncio.CancelledError:
        return
    except Exception as exc:
        logger.warning("CLI 异常轮次后台收尾失败: %s", exc)


async def _reconcile_idle_cli_turns(session: UserSession) -> None:
    task = asyncio.create_task(
        asyncio.to_thread(
            _get_chat_history_service(session).reconcile_idle_streaming_turns,
            session,
        ),
        name="cli-history-reconcile",
    )
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        task.add_done_callback(_log_cli_history_reconcile_result)
        raise
    except Exception as exc:
        logger.warning("CLI 异常轮次收尾失败: %s", exc)


async def _communicate_process(
    process: subprocess.Popen,
    *,
    lifecycle: _CliProcessLifecycle | None = None,
) -> tuple[str, int]:
    lifecycle = _ensure_cli_process_lifecycle(process, lifecycle)
    reader: _ProcessStdoutReader | None = None
    cleanup_abort = False
    try:
        stdout = getattr(process, "stdout", None)
        if stdout is None or not hasattr(stdout, "readline"):
            output_buffer = _BoundedOutputBuffer(_CLI_OUTPUT_LIMITS.final_text_max_bytes)
            total_bytes = 0
            read = getattr(stdout, "read", None)
            try:
                if callable(read):
                    while True:
                        chunk = await asyncio.get_running_loop().run_in_executor(None, read, 64 * 1024)
                        if not chunk:
                            break
                        total_bytes += len(str(chunk).encode("utf-8", errors="replace"))
                        if (
                            _CLI_OUTPUT_LIMITS.max_total_bytes is not None
                            and total_bytes > _CLI_OUTPUT_LIMITS.max_total_bytes
                        ):
                            raise CliOutputLimitError(
                                f"CLI 累计输出超过 {_CLI_OUTPUT_LIMITS.max_total_bytes} 字节"
                            )
                        output_buffer.append(str(chunk))
                waited_returncode = await asyncio.get_running_loop().run_in_executor(
                    None,
                    _wait_for_process_exit_sync,
                    process,
                    1.0,
                )
                return output_buffer.text(), _resolve_process_returncode(process, waited_returncode)
            except asyncio.CancelledError:
                cleanup_abort = True
                raise

        output_queue: queue.Queue[Any] = queue.Queue(maxsize=_CLI_OUTPUT_LIMITS.queue_max_chunks)
        reader = _start_process_stdout_reader(process, output_queue)
        lifecycle.reader = reader
        output_buffer = _BoundedOutputBuffer(_CLI_OUTPUT_LIMITS.final_text_max_bytes)
        eof_seen = False
        stdout_exit_seen_at: float | None = None

        try:
            while not eof_seen and (not reader.done.is_set() or not output_queue.empty()):
                drained = False
                while True:
                    try:
                        item = output_queue.get_nowait()
                    except queue.Empty:
                        break
                    drained = True
                    if item is _PROCESS_STDOUT_EOF:
                        eof_seen = True
                        break
                    if isinstance(item, Exception):
                        raise item
                    output_buffer.append(str(item))

                stop_waiting, stdout_exit_seen_at = _maybe_stop_waiting_for_stdout_after_exit(
                    process,
                    reader,
                    output_queue,
                    stdout_exit_seen_at,
                )
                if stop_waiting:
                    await _terminate_cli_process_lifecycle(lifecycle)
                if not drained:
                    await asyncio.sleep(0.05)
        except Exception:
            cleanup_abort = True
            raise
        except asyncio.CancelledError:
            cleanup_abort = True
            raise

        waited_returncode = await asyncio.get_running_loop().run_in_executor(
            None,
            _wait_for_process_exit_sync,
            process,
            1.0,
        )
        return output_buffer.text(), _resolve_process_returncode(process, waited_returncode)
    finally:
        await _cleanup_cli_process_lifecycle(lifecycle, abort=cleanup_abort)


async def _stream_cli_chat(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    user_text: str,
    *,
    request: _ChatRunRequest | None = None,
    agent_id: str = "main",
    profile_override: BotProfile | None = None,
    cli_params_override: CliParamsConfig | None = None,
    allow_unsafe_cli: bool = False,
    cluster_run_id: str = "",
    cluster_mentions: list[dict[str, Any]] | None = None,
    include_trace: bool = True,
    stream_protocol_version: int = 1,
    suppress_agent_prompt: bool = False,
    translate_chat: bool = True,
    cost_stats_user: str | None = None,
    target: ChatTarget | None = None,
) -> AsyncIterator[dict[str, Any]]:
    total_started_at = time.perf_counter()
    user_id = chat_session_user_id(user_id)
    profile, agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    # A named target is already detached. Snapshot the other entry points before input
    # preparation so native binding, provider metadata and launch use the same settings.
    if profile_override is not None or cli_params_override is not None or not session.web_session_id:
        profile = copy.deepcopy(profile_override or profile)
        if cli_params_override is not None:
            profile.cli_params = copy.deepcopy(cli_params_override)
    cli_type = normalize_cli_type(profile.cli_type)
    remote_chat = None
    if getattr(profile, "remote_workspace", None):
        if cluster_run_id and cli_type == "antigravity":
            _raise(409, "remote_workspace_cluster_unsupported", "远程 Antigravity 暂不支持 Cluster 编排")
        remote_chat = _prepare_remote_chat_for_api(
            profile,
            getattr(manager, "remote_bridge_url", "") or _cluster_bridge_url(),
        )

    visible_input = request.visible_text if request is not None and request.visible_text is not None else user_text
    text = (visible_input or "").strip()
    if not text:
        _raise(400, "empty_message", "消息不能为空")
    is_plan_mode = _is_plan_request(request)
    stage_durations = _new_stage_durations()
    cluster_child = bool(cluster_run_id) and agent.id != "main"

    def prepare_prompt(*, force_full_cluster_prompt: bool = False):
        prepared = base_prompt_text
        # Cluster instructions address the main agent; a child task receives only its message.
        if not cluster_child:
            prepared = _apply_cluster_prompt(
                profile,
                prepared,
                session=session,
                context_kind=f"cli:{cli_type}",
                context_id=_cluster_prompt_context_id(session, cli_type),
                cluster_run_id=cluster_run_id,
                cluster_mentions=cluster_mentions,
                force_full=force_full_cluster_prompt,
            )
        if agent.id != "main" and not suppress_agent_prompt:
            prepared = _apply_agent_prompt_if_needed(
                prepared, agent, session, cli_type, new_thread=moved_thread_id is not None,
            )
        if cli_type == "codex":
            prepared = _apply_codex_exec_prompt(session, prepared)
        if getattr(profile, "remote_workspace", None):
            from bot.remote_workspace.chat import remote_chat_prompt
            prepared = remote_chat_prompt(profile) + "\n" + prepared
        prepared_done_session = None
        if cli_type == "claude":
            prepared_done_session = build_claude_done_session(prepared, cli_type=cli_type)
            prepared = prepared_done_session.prompt_text
        return prepared, prepared_done_session

    env = _build_cli_env(cli_type)
    if remote_chat is not None:
        env.update(remote_chat.env)
    telemetry_path = None
    if cli_type == "antigravity":
        path = get_antigravity_statusline_telemetry_path(cwd_hint=session.working_dir)
        if session.web_session_id:
            path = path.with_name(f"{path.stem}-{session.web_session_id}{path.suffix}")
            telemetry_path = str(path)
        env["TCB_ANTIGRAVITY_STATUSLINE_PATH"] = str(path)
    if cluster_child:
        env[CLUSTER_CHILD_ENV] = "1"
    if cluster_run_id:
        env["TCB_CLUSTER_ACTIVE"] = "1"
        env["TCB_CLUSTER_BOT_ALIAS"] = alias
        env["TCB_CLUSTER_USER_ID"] = str(user_id)
        env[TIER_EDITOR_ENV] = (
            _CLUSTER_RUNTIME.tier_editor(cluster_run_id) if _is_cluster_parent_session(session) else ""
        )
    public_cli = cli_type if session.web_session_id else profile.cli_path
    named_failure = f"{cli_type} 执行失败，请检查该工具的配置和运行状态"
    separate_stderr = bool(session.web_session_id) or cli_type in {"antigravity", "deepseek", "opencode"}
    if session.selected_cli_type is not None:
        resolved_cli = require_chat_cli_executable(profile.cli_path, cli_type, session.working_dir)
    else:
        resolved_cli = resolve_cli_executable(profile.cli_path, session.working_dir)
        if resolved_cli is None:
            _raise(400, "cli_not_found", msg("chat", "no_cli", cli_path=public_cli))
    try:
        turn_service = await asyncio.to_thread(
            find_turn_service, cli_type, profile.cli_params.get_params(cli_type), session.working_dir,
        )
    except ProviderError as exc:
        _raise(exc.status, exc.code, exc.message)
    moved_thread_id: str | None = None

    with session._lock:
        _require_update_admission()
        if (session.is_processing or session._lifecycle_operation == "conversation"
                or session._control_stop_task is not None):
            _raise(409, "session_busy", msg("chat", "busy"))
        if cli_type == "codex_server":
            from bot.codex_server.voice import voice_leases, VOICE_BUSY_MESSAGE
            if voice_leases.owner_busy(_codex_server_owner(session)):
                _raise(409, "voice_connection_active", VOICE_BUSY_MESSAGE)
        owns_execution = not session._execution_id
        if owns_execution:
            session._execution_id = f"exec_{uuid.uuid4().hex}"
            session.stop_requested = False
        execution_id = session._execution_id
        session._execution_mode = EXECUTION_MODE_CLI
        session.is_processing = True
        session.running_user_text = text

    loop: asyncio.AbstractEventLoop | None = None
    process_pid = 0
    output_bytes = 0
    final_trace_count = 0
    sqlite_flush_count = 0
    completion_state_for_diag = ""
    normal_return_for_diag = False
    turn_finished_published = False
    active_lifecycle: _CliProcessLifecycle | None = None
    active_server_reader: _CodexServerOutputReader | None = None
    turn_handle = None
    turn_completed = False
    completion_started = False
    persistence_buffer = None
    preview_state = None
    deepseek_attempt: CliAttemptState | None = None
    stderr_output = ""
    try:
        translation_config = translation_snapshot(
            enabled=translate_chat and profile.chat_translation_enabled and session.agent_id == "main",
            profile=profile,
        )
        input_translation_config = (
            None if request is not None and request.skip_input_translation else translation_config
        )
        session.touch()
        loop = asyncio.get_running_loop()
        started_at = loop.time()
        session_id_changed = False
        meta_sent = False
        max_attempts = 2 if cli_type == "claude" else 1
        service = _get_chat_history_service(session)
        persist_started_at = time.perf_counter()
        turn_handle = service.start_turn(
            profile=profile,
            session=session,
            user_text=text,
            native_provider=cli_data_provider(cli_type),
            endless_group_id=request.endless_group_id if request is not None else None,
            actor=_actor_from_request(request),
        )
        with session._lock:
            session._execution_turn_id = turn_handle.turn_id
        if cli_type == "deepseek":
            conversation = service.store.get_conversation(turn_handle.conversation_id)
            with session._lock:
                previous_binding = session.deepseek_session_id
                restore_conversation_binding(profile, session, conversation)
                deepseek_attempt = _prepare_cli_attempt_state(session, cli_type)
            if session.deepseek_session_id != previous_binding:
                session.persist()
        elif cli_type == "opencode":
            conversation = service.store.get_conversation(turn_handle.conversation_id)
            with session._lock:
                previous_binding = session.opencode_session_id
                restore_conversation_binding(profile, session, conversation)
                deepseek_attempt = _prepare_cli_attempt_state(session, cli_type)
            if session.opencode_session_id != previous_binding:
                session.persist()
        persist_input = not bool(getattr(turn_handle, "reused", False))
        pending_translation = input_translation_pending(text, input_translation_config) if persist_input else None
        if pending_translation is not None:
            yield {"type": "status", "turn_id": turn_handle.turn_id, "assistant_message_id": turn_handle.assistant_message_id,
                   "user_message_id": turn_handle.user_message_id, "user_translation": pending_translation, "status": "正在翻译提问"}
        ask_on_failure = bool(request is not None and request.ask_on_input_translation_failure)
        execution_text, user_translation = await prepare_chat_input(
            text=text,
            session=session,
            history=service,
            turn=turn_handle,
            config=input_translation_config,
            persist_input=persist_input,
            bot_alias=profile.alias,
            ask_on_failure=ask_on_failure,
        )
        # A failed question translation can wait for the user, who sends the original,
        # translates it again (possibly waiting again) or stops the turn.
        while user_translation is not None and user_translation.get(AWAITING_DECISION_KEY):
            yield {"type": "status", "turn_id": turn_handle.turn_id, "assistant_message_id": turn_handle.assistant_message_id,
                   "user_message_id": turn_handle.user_message_id, "user_translation": user_translation,
                   "status": "提问翻译失败，等待选择：重新翻译、按原文发送或终止任务"}
            decision = await wait_for_input_decision(
                text=text, session=session, history=service, turn=turn_handle, translation=user_translation,
            )
            if not decision.retry:
                execution_text, user_translation = decision.execution_text, decision.translation
                break
            yield {"type": "status", "turn_id": turn_handle.turn_id, "assistant_message_id": turn_handle.assistant_message_id,
                   "user_message_id": turn_handle.user_message_id,
                   "user_translation": input_translation_pending(text, input_translation_config),
                   "status": "正在重新翻译提问"}
            execution_text, user_translation = await prepare_chat_input(
                text=text,
                session=session,
                history=service,
                turn=turn_handle,
                config=input_translation_config,
                persist_input=persist_input,
                bot_alias=profile.alias,
                ask_on_failure=ask_on_failure,
            )
        if not persist_input:
            user_translation = None
        base_prompt_text = build_plan_mode_prompt(execution_text, cluster_active=bool(cluster_run_id)) if is_plan_mode else execution_text
        if cli_data_provider(cli_type) == "codex":
            check_chat_stopped(session)
            moved_thread_id = await move_codex_thread(
                service.store, turn_service.launch, thread_id=session.codex_session_id,
                conversation_id=turn_handle.conversation_id,
                # An endless run continues in one turn, whose own request must move along.
                skip_turn_id=turn_handle.turn_id if persist_input else "",
                executable=resolved_cli, env=env, cwd=session.working_dir, agent_label=f"{alias}.{session.agent_id}",
            )
            if moved_thread_id is not None:
                with session._lock:
                    session.codex_session_id = moved_thread_id
                session.persist()
                service.store.set_conversation_native_session(turn_handle.conversation_id, moved_thread_id)
        prompt_text, done_session = prepare_prompt()
        stage_durations["db_ms"] += max(
            0,
            int(round((time.perf_counter() - persist_started_at) * 1000)),
        )
        compaction_session_id: str | None = None
        session_context_reading: _ContextReading | None = None
        session_compaction_count = 0
        session_compaction_baseline = 0

        async def load_compaction_session(session_id: str | None) -> None:
            nonlocal compaction_session_id, session_context_reading, session_compaction_count, session_compaction_baseline
            normalized_session_id = str(session_id or "").strip()
            if normalized_session_id == compaction_session_id:
                return
            previous_usage = await service.get_latest_native_session_context_usage_async(
                native_provider=cli_data_provider(cli_type),
                native_session_id=normalized_session_id,
            )
            compaction_session_id = normalized_session_id
            session_context_reading = _context_reading(previous_usage)
            session_compaction_count = _context_compaction_count(previous_usage)
            session_compaction_baseline = session_compaction_count

        cost_record_base: dict[str, Any] | None = None
        cost_previous_total: tuple[float, str] | None = None
        if cli_data_provider(cli_type) in {"codex", "claude"} and not turn_service.third_party:
            cost_record_base = {
                "invocation_id": uuid.uuid4().hex,
                "provider": cli_data_provider(cli_type),
                "cli_type": cli_type,
                "bot_alias": alias,
                "agent_id": agent_id,
                # Cluster child tasks have no request; they carry the run starter's account.
                "user": _cost_stats_user(request) or str(cost_stats_user or "").strip(),
            }
            cost_previous_total = await _codex_cost_previous_total(service, session, cli_type)

        for attempt_index in range(max_attempts):
            check_chat_stopped(session)
            attempt = deepseek_attempt or _prepare_cli_attempt_state(session, cli_type)
            params_for_attempt = _effective_cli_params(
                profile,
                profile.cli_params,
                cluster_run_id,
                allow_unsafe_cli=allow_unsafe_cli,
                cluster_child=cluster_child,
                plugin_service=getattr(manager, "plugin_service", None),
            )
            turn_model = str(params_for_attempt.get_param(cli_type, "model") or "").strip()
            if turn_service.launch is not None:
                turn_model = turn_service.launch.model
            if cli_type == "deepseek" and turn_model == "none":
                turn_model = ""
            elif cli_type == "opencode":
                opencode_params = params_for_attempt.get_params("opencode")
                opencode_params.update(await asyncio.to_thread(
                    default_for_open_chat, opencode_params, session_id=attempt.cli_session_id,
                    executable=resolved_cli, folder=session.working_dir,
                ))
                spec = format_opencode_model_spec({
                    **opencode_params, **default_by_name(cli_type, opencode_params, session.working_dir),
                })
                turn_model = spec.partition("#")[0] if spec else ""
            output_queue: queue.Queue[Any] = queue.Queue(maxsize=_CLI_OUTPUT_LIMITS.queue_max_chunks)
            server_reader = None
            server_runtime = None
            process = None
            process_lifecycle = None
            stderr_output = ""
            quota_capture = None
            turn_cost = CliTurnCost(cli_data_provider(cli_type), turn_model)
            codex_file_changes = CodexFileChanges() if cli_type == "codex" else None
            if cli_type == "codex_server":
                from bot.codex_server.runtime import CodexServerRuntimeRequest, get_codex_server_registry
                # Compare the configured flags before adding the host's own MCP arguments.
                # Plugin tools run outside the sandbox, so steering a turn that has them needs the right too.
                requires_unsafe = has_plugin_mcp_servers(params_for_attempt, cli_type)
                if allow_unsafe_cli:
                    configured = with_global_extra_args(profile.cli_params, config.CLI_GLOBAL_EXTRA_ARGS)
                    restricted = clamp_unsafe_cli_params(configured, allow_unsafe_cli=False)
                    requires_unsafe = requires_unsafe or configured.codex_server != restricted.codex_server
                with session._lock:
                    session._steer_requires_unsafe_cli = requires_unsafe
                server_env = dict(env)
                if cluster_run_id:
                    from bot.cluster.setup import get_cluster_mcp_config_path
                    server_env["TCB_CLUSTER_MCP_CONFIG"] = str(get_cluster_mcp_config_path())
                if turn_service.uses_account:
                    quota_capture = await _start_codex_rate_limit_capture(
                        env=server_env,
                        command=[
                            resolved_cli, "app-server", "--stdio", *(turn_service.launch.args if turn_service.launch else ()),
                            *params_for_attempt.get_params(cli_type).get("extra_args", []),
                        ],
                    )
                try:
                    server_runtime = await get_codex_server_registry().open_or_create(CodexServerRuntimeRequest(
                        owner_key=_codex_server_owner(session),
                        conversation_id=turn_handle.conversation_id,
                        command=resolved_cli,
                        cwd=session.working_dir,
                        env=server_env,
                        params_config=params_for_attempt,
                        thread_id=str(attempt.cli_session_id or ""),
                        experimental_api=False,
                        agent_label=f"{alias}.{session.agent_id}",
                    ))
                except Exception:
                    if session.web_session_id:
                        _raise(400, "cli_launch_failed", "Codex app-server 启动失败，请检查工具安装和参数配置")
                    raise
                check_chat_stopped(session)
                server_reader = _CodexServerOutputReader(server_runtime, prompt_text, output_queue)
                active_server_reader = server_reader
            else:
                if cli_type == "codex":
                    from bot.codex_server.runtime import get_codex_server_registry
                    await get_codex_server_registry().close_owner(_codex_server_owner(session))
                try:
                    cmd, use_stdin = build_cli_command(
                        cli_type=cli_type,
                        resolved_cli=resolved_cli,
                        user_text=prompt_text,
                        env=env,
                        session_id=attempt.cli_session_id,
                        resume_session=attempt.resume_session,
                        json_output=(cli_type in ("codex", "claude")),
                        params_config=params_for_attempt,
                        working_dir=session.working_dir,
                        task_mode=request.task_mode if request is not None else "standard",
                    )
                except ValueError as exc:
                    detail = f"{cli_type} 启动参数无效，请检查工具配置" if session.web_session_id else str(exc)
                    _raise(400, "invalid_cli_command", detail)

                quota_capture = None
                if cli_type == "codex" and turn_service.uses_account:
                    quota_capture = await _start_codex_rate_limit_capture(env=env, command=cmd)
                elif cli_type == "claude" and turn_service.uses_account:
                    quota_capture = await _start_claude_rate_limit_capture(env=env, command=cmd)

                try:
                    check_chat_stopped(session)
                    spawn_started_at = time.perf_counter()
                    # DeepSeek Harness owns a Windows Job runner for pwsh. Nesting
                    # the CLI inside Orbit's Job makes that runner fail before spawn.
                    deepseek_windows_process = cli_type == "deepseek" and os.name == "nt"
                    process = subprocess.Popen(
                        cmd,
                        stdin=subprocess.PIPE if use_stdin else None,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE if separate_stderr else subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        cwd=session.working_dir,
                        env=env,
                        encoding="utf-8",
                        errors="replace",
                        **build_chat_cli_process_kwargs(
                            suspended=not deepseek_windows_process,
                            breakaway_from_job=deepseek_windows_process,
                        ),
                    )
                    process_lifecycle = _create_cli_process_lifecycle(
                        process,
                        contain_process_tree=not deepseek_windows_process,
                        agent_label=f"{alias}.{session.agent_id}",
                    )
                    if separate_stderr:
                        process_lifecycle.stderr_reader = _start_process_stderr_reader(process)
                    active_lifecycle = process_lifecycle
                    with session._lock:
                        session.process = process
                    if not deepseek_windows_process:
                        try:
                            await asyncio.to_thread(
                                resume_suspended_process,
                                process,
                                process_lifecycle.process_tree,
                            )
                        except Exception as exc:
                            await _cleanup_cli_process_lifecycle(process_lifecycle, abort=True)
                            active_lifecycle = None
                            check_chat_stopped(session)
                            _raise(500, "cli_process_isolation_failed", f"CLI 进程隔离初始化失败: {exc}")
                    process_pid = int(getattr(process, "pid", 0) or 0)
                    diag_log_event(
                        logger,
                        "cli_stream_start",
                        alias=alias,
                        agent=session.agent_id,
                        cli_type=cli_type,
                        pid=process_pid,
                        cluster_run_id=cluster_run_id,
                        resume_session=attempt.resume_session,
                        attempt=attempt_index + 1,
                    )
                    diag_log_slow(
                        logger,
                        "cli_spawn",
                        int(round((time.perf_counter() - spawn_started_at) * 1000)),
                        alias=alias,
                        agent=session.agent_id,
                        cli_type=cli_type,
                        pid=process_pid,
                        cluster_run_id=cluster_run_id,
                    )
                except FileNotFoundError:
                    _raise(400, "cli_not_found", msg("chat", "no_cli", cli_path=public_cli))
                except OSError:
                    if session.web_session_id:
                        _raise(400, "cli_launch_failed", f"{cli_type} 启动失败，请检查工具安装和执行权限")
                    raise

                if use_stdin:
                    check_chat_stopped(session)
                    try:
                        assert process.stdin is not None
                        process.stdin.write(prompt_text + "\n")
                        process.stdin.flush()
                        process.stdin.close()
                    except (BrokenPipeError, OSError) as exc:
                        _raise(500, "cli_write_failed", msg("chat", "cli_failed") + f": {exc}")

            turn_event_ids = {
                "turn_id": turn_handle.turn_id,
                "assistant_message_id": turn_handle.assistant_message_id,
            }

            if not meta_sent:
                # Other pages and channels watching this session can pick up the new turn now.
                publish_chat_sync(alias, session.agent_id, CHAT_SYNC_REASON_TURN_STARTED)
                yield {
                    "type": "meta",
                    **turn_event_ids,
                    "user_message_id": turn_handle.user_message_id,
                    "user_translation": user_translation,
                    "agent_input_text": execution_text,
                    "alias": alias,
                    "cli_type": cli_type,
                    "working_dir": session.working_dir,
                    "resume_session": attempt.resume_session,
                    "cluster_run_id": cluster_run_id,
                }
                meta_sent = True

            if server_reader is not None:
                stdout_reader = server_reader
            else:
                stdout_reader = _start_process_stdout_reader(process, output_queue)
                process_lifecycle.reader = stdout_reader
            plain_stdout = cli_type in {"codex", "claude"} and (
                (not use_stdin and prompt_text.startswith("/") and len(prompt_text.split()) == 1)
                or not params_for_attempt.get_param(cli_type, "json_output" if cli_type == "codex" else "stream_json")
            )
            preview_state = _StreamPreviewState(cli_type, named_chat=bool(session.web_session_id), plain_stdout=plain_stdout)
            persistence_buffer = StreamingPersistenceBuffer(
                service,
                turn_handle,
                loop=loop,
                on_preview_persisted=lambda: publish_chat_sync(alias, session.agent_id, CHAT_SYNC_REASON_PROGRESS),
            )
            thread_id: Optional[str] = None
            last_status_signature: tuple[int, Optional[str], tuple[tuple[str, str], ...] | None] | None = None
            pending_status_event: dict[str, Any] | None = None
            last_status_sent_at: float | None = None
            last_context_usage: dict[str, Any] | None = None
            last_context_usage_session_id = ""
            last_context_usage_signature: tuple[tuple[str, str], ...] | None = None
            last_context_usage_resolved_session_id = ""
            claude_detector = None
            if done_session and done_session.enabled and done_session.sentinel:
                claude_detector = ClaudeDoneDetector(done_session.sentinel, done_session.quiet_seconds)
            done_terminate_started_at: Optional[float] = None
            done_force_killed = False
            stdout_eof_seen = False
            stdout_exit_seen_at: float | None = None
            codex_done_candidate: Optional[str] = None
            codex_done_seen_at: Optional[float] = None
            trace_state = create_stream_trace_state(cli_data_provider(cli_type))
            live_trace_events: list[dict[str, Any]] = []
            live_trace_event_keys: set[tuple[str, str, str, str]] = set()
            live_trace_truncated = False
            latest_preview_text = ""
            last_context_usage_resolved_at = 0.0

            async def with_estimated_cost(
                context_usage: dict[str, Any] | None, *, usage_complete: bool = True,
            ) -> dict[str, Any] | None:
                if turn_service.third_party:
                    # Another service has its own prices, which nobody states here.
                    return context_usage
                parsed = preview_state.result()
                cost_model = str(parsed.model or (context_usage or {}).get("model") or turn_model).strip()
                cost_session_id = parsed.session_id or _current_native_session_id(session, cli_type)
                estimated_cost = None
                codex_turn_cost = None
                if cli_type == "codex" and parsed.reported_cost is None:
                    # Codex exec's terminal usage is the thread's running total; price this
                    # turn's own token increases from the rollout instead.
                    try:
                        codex_turn_cost = await asyncio.wait_for(
                            asyncio.to_thread(turn_cost.estimate_turn, cost_session_id),
                            timeout=3.0,
                        )
                    except Exception:
                        logger.debug("读取 Codex 本轮费用失败", exc_info=True)
                if parsed.reported_cost is not None:
                    # Claude Code / OpenCode 自报的本次调用费用。
                    reported_models = parsed.reported_cost.get("models") or []
                    estimated_cost = {
                        "model": ", ".join(reported_models) or cost_model,
                        "currency": "USD",
                        "scope": "turn",
                        "source": "opencode_reported" if cli_type == "opencode" else "claude_reported",
                        "total": parsed.reported_cost["total"],
                    }
                    if cleanup_abort or not usage_complete:
                        estimated_cost["is_partial"] = True
                elif codex_turn_cost is not None:
                    estimated_cost = {**codex_turn_cost, "basis": "turn"}
                    returncode = getattr(process, "returncode", None)
                    if (
                        parsed.terminal_usage is None or not parsed.terminal_usage_complete
                        or cleanup_abort or not usage_complete or returncode not in (None, 0)
                    ):
                        estimated_cost["is_partial"] = True
                elif (
                    cli_type == "opencode" and cost_model
                    and parsed.terminal_usage is not None and parsed.terminal_usage_complete
                ):
                    estimated_cost = (
                        estimate_opencode_catalog_cost(parsed.terminal_usage, model=cost_model)
                        or estimate_usage_cost(cost_model, parsed.terminal_usage, protocol="opencode", scope="turn")
                    )
                elif (
                    cli_type != "antigravity" and cost_model
                    and parsed.terminal_usage is not None and parsed.terminal_usage_complete
                ):
                    estimated_cost = estimate_usage_cost(
                        cost_model, parsed.terminal_usage, protocol=cli_data_provider(cli_type), scope="turn",
                    )
                elif cli_type not in {"antigravity", "deepseek", "opencode", "codex"} and parsed.terminal_usage is None:
                    try:
                        estimated_cost = await asyncio.wait_for(
                            asyncio.to_thread(turn_cost.estimate_partial, cost_session_id),
                            timeout=3.0,
                        )
                    except Exception:
                        logger.debug("读取本轮 CLI 部分费用失败", exc_info=True)
                if estimated_cost is None:
                    return context_usage
                if server_reader is not None and (cleanup_abort or server_reader.returncode != 0):
                    estimated_cost = {**estimated_cost, "is_partial": True}
                if cli_type in {"deepseek", "opencode"} and (
                    not usage_complete or cleanup_abort or parsed.terminal_status != "completed" or process.returncode != 0
                ):
                    estimated_cost = {**estimated_cost, "is_partial": True}
                if cost_record_base is not None:
                    await _record_cli_turn_cost(
                        cost_record_base,
                        estimated_cost,
                        previous=cost_previous_total,
                        turn_handle=turn_handle,
                        native_session_id=cost_session_id,
                    )
                return {
                    **(context_usage or {
                        "provider": cli_type,
                        "model": cost_model or estimated_cost["model"],
                        "session_id": cost_session_id,
                    }),
                    "estimated_cost": estimated_cost,
                }

            def take_pending_status(*, force: bool = False) -> dict[str, Any] | None:
                nonlocal pending_status_event, last_status_sent_at
                if pending_status_event is None:
                    return None
                now = loop.time()
                if (
                    not force
                    and last_status_sent_at is not None
                    and now - last_status_sent_at < CLI_STATUS_MIN_INTERVAL_SECONDS
                ):
                    return None
                event = pending_status_event
                pending_status_event = None
                last_status_sent_at = now
                return event

            def append_live_trace_event(trace_event: dict[str, Any]) -> dict[str, Any] | None:
                nonlocal live_trace_truncated
                if session.web_session_id and trace_event.get("kind") == "error":
                    trace_event = {"kind": "error", "source": cli_type, "summary": named_failure}
                event_key = _trace_event_key(trace_event)
                if event_key in live_trace_event_keys:
                    return None
                if len(live_trace_events) >= CLI_LIVE_TRACE_MAX_EVENTS:
                    remove_index = 1 if live_trace_truncated else 0
                    removed = live_trace_events.pop(remove_index)
                    live_trace_event_keys.discard(_trace_event_key(removed))
                    if not live_trace_truncated:
                        marker = {
                            "kind": "truncated",
                            "source": "runtime",
                            "summary": "高频 CLI trace 已截断，仅保留最近事件",
                        }
                        live_trace_events.insert(0, marker)
                        live_trace_event_keys.add(_trace_event_key(marker))
                        persistence_buffer.queue_trace(marker)
                        live_trace_truncated = True
                        if len(live_trace_events) >= CLI_LIVE_TRACE_MAX_EVENTS:
                            removed = live_trace_events.pop(1)
                            live_trace_event_keys.discard(_trace_event_key(removed))
                live_trace_event_keys.add(event_key)
                live_trace_events.append(trace_event)
                persistence_buffer.queue_trace(trace_event)
                persistence_buffer.maybe_flush()
                return trace_event

            cli_started_at = time.perf_counter()
            cleanup_abort = False

            try:
                while not stdout_eof_seen and (not stdout_reader.done.is_set() or not output_queue.empty()):
                    drained = False
                    for _ in range(_CLI_STREAM_DRAIN_BATCH_SIZE):
                        try:
                            item = output_queue.get_nowait()
                        except queue.Empty:
                            break
                        drained = True
                        if item is _PROCESS_STDOUT_EOF:
                            stdout_eof_seen = True
                            break
                        if isinstance(item, Exception):
                            raise item

                        text_chunk = str(item)
                        output_bytes += len(text_chunk.encode("utf-8", errors="replace"))
                        if preview_state.plain_stdout:
                            # A successful plain answer may itself be JSON. It is never a protocol event.
                            preview_state.consume(text_chunk)
                            continue
                        parsed_stream_event: dict[str, Any] | None = None
                        stripped_chunk = text_chunk.strip()
                        if stripped_chunk:
                            try:
                                candidate_event = json.loads(stripped_chunk)
                            except (json.JSONDecodeError, RecursionError):
                                candidate_event = None
                            if isinstance(candidate_event, dict):
                                parsed_stream_event = candidate_event
                        preview_state.consume(text_chunk, parsed_event=parsed_stream_event)
                        if cli_type == "antigravity":
                            parsed_preview = preview_state.result()
                            if parsed_preview.session_id:
                                with session._lock:
                                    if session.antigravity_conversation_id != parsed_preview.session_id:
                                        session.antigravity_conversation_id = parsed_preview.session_id
                                        session_id_changed = True
                                attempt.cli_session_id = parsed_preview.session_id
                        elif cli_type == "deepseek":
                            received_session_id = preview_state.result().session_id
                            if received_session_id and received_session_id != session.deepseek_session_id:
                                service.store.set_conversation_native_session(
                                    turn_handle.conversation_id, received_session_id,
                                )
                                with session._lock:
                                    session.deepseek_session_id = received_session_id
                                session.persist()
                            if received_session_id:
                                attempt.cli_session_id = received_session_id
                        elif cli_type == "opencode":
                            received_session_id = preview_state.result().session_id
                            if received_session_id and received_session_id != session.opencode_session_id:
                                service.store.set_conversation_native_session(
                                    turn_handle.conversation_id, received_session_id,
                                )
                                with session._lock:
                                    session.opencode_session_id = received_session_id
                                session.persist()
                            if received_session_id:
                                attempt.cli_session_id = received_session_id
                        turn_cost.observe(text_chunk, parsed_event=parsed_stream_event)
                        if session.web_session_id and preview_state.diagnostic_event:
                            trace_events = [{"kind": "error", "source": cli_type, "summary": named_failure}]
                        elif parsed_stream_event is not None:
                            trace_events = consume_stream_trace_event(
                                cli_data_provider(cli_type),
                                parsed_stream_event,
                                trace_state,
                            )
                            if codex_file_changes is not None and not trace_events:
                                trace_events = await codex_file_changes.trace_events(parsed_stream_event, thread_id)
                        else:
                            trace_events = consume_stream_trace_chunk(
                                cli_data_provider(cli_type),
                                text_chunk,
                                trace_state,
                            )
                        for trace_event in trace_events:
                            appended_trace = append_live_trace_event(trace_event)
                            if appended_trace is not None and include_trace:
                                yield {"type": "trace", **turn_event_ids, "event": appended_trace}

                        if cli_data_provider(cli_type) == "codex":
                            if cli_type == "codex_server":
                                received_thread_id = preview_state.result().session_id
                                if received_thread_id and received_thread_id != session.codex_session_id:
                                    with session._lock:
                                        session.codex_session_id = received_thread_id
                                    session.persist()
                                    service.store.set_conversation_native_session(turn_handle.conversation_id, received_thread_id)
                            now = loop.time()
                            thread_id, codex_done_candidate, codex_done_seen_at = _advance_codex_done_candidate(
                                text_chunk,
                                thread_id=thread_id,
                                candidate_text=codex_done_candidate,
                                candidate_seen_at=codex_done_seen_at,
                                now=now,
                                event=parsed_stream_event,
                            )
                        elif claude_detector is not None:
                            claude_detector.observe_text(
                                preview_state.result().final_text,
                                now=loop.time(),
                            )

                    with session._lock:
                        stop_requested = bool(session.stop_requested)

                    if server_reader is not None:
                        if stop_requested and done_terminate_started_at is None:
                            done_terminate_started_at = loop.time()
                            try:
                                await server_runtime.interrupt()
                            except Exception:
                                await server_runtime.close()
                    else:
                        if (
                            stop_requested
                            and done_terminate_started_at is None
                        ):
                            if process.poll() is None:
                                done_terminate_started_at = loop.time()
                            await _terminate_cli_process_lifecycle(process_lifecycle)
                        elif (
                            claude_detector is not None
                            and done_terminate_started_at is None
                            and claude_detector.poll(now=loop.time())
                            and process.poll() is None
                        ):
                            done_terminate_started_at = loop.time()
                            await _terminate_cli_process_lifecycle(process_lifecycle)
                        elif (
                            cli_type == "codex"
                            and codex_done_seen_at is not None
                            and done_terminate_started_at is None
                            and process.poll() is None
                            and (loop.time() - codex_done_seen_at) >= CODEX_DONE_QUIET_SECONDS
                            and output_queue.empty()
                        ):
                            done_terminate_started_at = loop.time()
                            await _terminate_cli_process_lifecycle(process_lifecycle)
                        elif (
                            done_terminate_started_at is not None
                            and not done_force_killed
                            and process.poll() is None
                            and (loop.time() - done_terminate_started_at) >= CODEX_TERMINATE_GRACE_SECONDS
                        ):
                            done_force_killed = True
                            await _terminate_cli_process_lifecycle(process_lifecycle)

                        if (
                            cli_type == "codex"
                            and codex_done_seen_at is not None
                            and (loop.time() - codex_done_seen_at) >= CODEX_DONE_QUIET_SECONDS
                            and process.poll() is not None
                            and output_queue.empty()
                        ):
                            await _terminate_cli_process_lifecycle(process_lifecycle)

                        stop_waiting, stdout_exit_seen_at = _maybe_stop_waiting_for_stdout_after_exit(
                            process,
                            stdout_reader,
                            output_queue,
                            stdout_exit_seen_at,
                        )
                        if stop_waiting:
                            await _terminate_cli_process_lifecycle(process_lifecycle)

                    status_event = preview_state.status_event(elapsed_seconds=int(loop.time() - started_at))
                    status_event.update(turn_event_ids)
                    status_context_usage = None
                    status_session_id = _status_context_session_id(
                        session,
                        cli_type,
                        attempt,
                        thread_id=thread_id,
                    )
                    now = loop.time()
                    should_refresh_context_usage = (
                        bool(status_session_id)
                        and (
                            last_context_usage is None
                            or status_session_id != last_context_usage_resolved_session_id
                            or (now - last_context_usage_resolved_at) >= 1.0
                        )
                    )
                    if should_refresh_context_usage and status_session_id:
                        status_context_usage = await _resolve_cli_context_usage_bounded(
                            cli_type,
                            status_session_id,
                            cwd_hint=session.working_dir,
                            telemetry_path=telemetry_path,
                        )
                        if server_runtime is not None and server_runtime.context_usage:
                            status_context_usage = server_runtime.context_usage
                        last_context_usage_resolved_at = now
                        last_context_usage_resolved_session_id = status_session_id
                    elif status_session_id and status_session_id == last_context_usage_session_id:
                        status_context_usage = last_context_usage
                    if cli_type == "antigravity":
                        status_context_usage = _merge_antigravity_context_usage(
                            status_context_usage,
                            preview_state.result().terminal_usage,
                            model=turn_model,
                            session_id=status_session_id,
                        )
                    elif cli_type == "deepseek":
                        status_context_usage = _build_deepseek_context_usage(
                            preview_state.result().terminal_usage,
                            session_id=status_session_id,
                            context_usage=status_context_usage,
                            provider=preview_state.result().provider,
                        )
                    elif cli_type == "opencode":
                        status_context_usage = _build_opencode_context_usage(
                            preview_state.result().terminal_usage,
                            session_id=status_session_id,
                            model=turn_model,
                            provider=params_for_attempt.get_param("opencode", "provider"),
                            context_window=turn_service.context_window,
                        )
                    if status_context_usage:
                        status_context_usage = _with_turn_model(status_context_usage, preview_state.result().model or turn_model)
                        if cli_type != "deepseek":
                            await load_compaction_session(status_session_id)
                            (
                                status_context_usage,
                                session_context_reading,
                                session_compaction_count,
                            ) = _with_compaction_count(
                                status_context_usage,
                                previous_reading=session_context_reading,
                                compaction_count=session_compaction_count,
                                observed_count=(session_compaction_baseline + _context_compaction_count(server_runtime.context_usage))
                                if server_runtime is not None else None,
                            )
                        status_event["context_usage"] = status_context_usage
                        context_usage_signature = _context_usage_signature(status_context_usage)
                        last_context_usage = status_context_usage
                        last_context_usage_session_id = status_session_id
                        # Persist only real changes: an unchanged reading rewrote the turn once a
                        # second for the whole run, each time adding a history change row.
                        if context_usage_signature != last_context_usage_signature:
                            await service.update_context_usage_async(turn_handle, status_context_usage)
                            last_context_usage_signature = context_usage_signature
                    status_signature = (
                        int(status_event.get("elapsed_seconds", 0)),
                        status_event.get("preview_text"),
                        _context_usage_signature(status_context_usage),
                    )
                    if status_signature != last_status_signature and (
                        status_signature[0] > 0 or status_signature[1]
                    ):
                        preview_text = str(status_event.get("preview_text") or "")
                        if preview_text:
                            latest_preview_text = preview_text
                            persistence_buffer.queue_preview(preview_text)
                            persistence_buffer.maybe_flush()
                        pending_status_event = status_event
                        last_status_signature = status_signature

                    ready_status = take_pending_status()
                    if ready_status is not None:
                        yield ready_status

                    # Trace queued behind a running flush has no later event to trigger its own
                    # flush while tools run; store it now so viewers can read those events back.
                    persistence_buffer.maybe_flush()

                    if drained:
                        await asyncio.sleep(0)
                    else:
                        await asyncio.sleep(0.1)

                if server_reader is not None:
                    await server_reader.task
                    returncode = server_reader.returncode
                else:
                    waited_returncode = await loop.run_in_executor(None, _wait_for_process_exit_sync, process, 1.0)
                    returncode = _resolve_process_returncode(process, waited_returncode)
                    if done_terminate_started_at is not None and cli_type not in {"antigravity", "deepseek", "opencode"}:
                        returncode = 0
            except asyncio.CancelledError:
                cleanup_abort = True
                await persistence_buffer.close()
                raise
            except Exception:
                cleanup_abort = True
                final_status = take_pending_status(force=True)
                if final_status is not None:
                    yield final_status
                await persistence_buffer.close()
                raise
            finally:
                parsed_result = preview_state.result()
                try:
                    if cli_data_provider(cli_type) == "codex":
                        await _record_codex_rate_limit_capture(quota_capture, parsed_result)
                    elif cli_type == "claude":
                        await _record_claude_rate_limit_capture(quota_capture, parsed_result)
                finally:
                    try:
                        if server_reader is not None:
                            await server_reader.close(abort=cleanup_abort)
                            active_server_reader = None
                        else:
                            await _cleanup_cli_process_lifecycle(process_lifecycle, abort=cleanup_abort)
                            if separate_stderr and process_lifecycle.stderr_reader is not None:
                                stderr_output = process_lifecycle.stderr_reader.text
                    finally:
                        with session._lock:
                            session.process = None
                        active_lifecycle = None
                if cleanup_abort:
                    interrupted_usage = await with_estimated_cost(last_context_usage)
                    if interrupted_usage is not None:
                        await service.update_context_usage_async(turn_handle, interrupted_usage)
            final_status = take_pending_status(force=True)
            if final_status is not None:
                yield final_status
            stage_durations["cli_ms"] += max(0, int(round((time.perf_counter() - cli_started_at) * 1000)))
            sqlite_flush_count = persistence_buffer.flush_count

            parsed_result = preview_state.result()
            error_detail = ""
            if cli_data_provider(cli_type) == "codex":
                thread_id = thread_id or parsed_result.session_id
                response = codex_done_candidate or parsed_result.final_text
                if returncode != 0:
                    error_detail = parsed_result.error_text or ""
                    if error_detail:
                        response = (
                            error_detail
                            if cli_type != "codex_server" or response in ("(无输出)", error_detail)
                            else f"{error_detail}\n\n{response}"
                        )
            elif cli_type == "claude":
                response = strip_claude_done_sentinel(
                    parsed_result.final_text,
                    getattr(done_session, "sentinel", None),
                ).strip()
                if returncode != 0:
                    error_detail = parsed_result.error_text or ""
                    response = error_detail or response
            elif cli_type == "antigravity":
                response = parsed_result.final_text.strip()
                terminal_failed = bool(
                    parsed_result.terminal_error
                    or parsed_result.denied_actions
                    or str(parsed_result.terminal_status or "").upper() not in {"", "SUCCESS"}
                )
                if terminal_failed or returncode != 0:
                    error_detail = "\n".join(
                        part
                        for part in (
                            str(parsed_result.terminal_error or parsed_result.error_text or "").strip(),
                            str(stderr_output or "").strip(),
                        )
                        if part
                    ).strip()
                    response = error_detail or response
            elif cli_type in {"deepseek", "opencode"}:
                cli_display_name = "OpenCode" if cli_type == "opencode" else "DeepSeek Harness"
                response = parsed_result.final_text.strip()
                with session._lock:
                    stopped = bool(session.stop_requested)
                if not stopped and (parsed_result.terminal_error or returncode != 0):
                    error_detail = "\n".join(part for part in (
                        str(parsed_result.terminal_error or "").strip(), str(stderr_output or "").strip(),
                    ) if part)
                    if not error_detail:
                        error_detail = f"{cli_display_name} 执行失败，退出码 {returncode}"
                    response = "\n\n".join(part for part in (
                        error_detail, response if response != "(无输出)" else "",
                    ) if part)
            else:
                response = parsed_result.final_text.strip()
                if returncode != 0:
                    error_detail = response

            # Only the CLI's own events tell why a turn failed, because other programs write next to
            # them. A CLI that never got to a session has nothing but what it printed, and one that
            # something else ended (128 and more, or negative) gave no reason at all.
            failure_texts = [parsed_result.terminal_error]
            if not parsed_result.session_id and 0 < returncode < 128:
                failure_texts += [parsed_result.error_text, stderr_output]
            if session.web_session_id and returncode and stderr_output and not error_detail:
                error_detail = response = stderr_output
            response = response or msg("chat", "no_output")
            should_force_error_output = False
            antigravity_failed = bool(
                cli_type == "antigravity"
                and (
                    parsed_result.terminal_error
                    or parsed_result.denied_actions
                    or str(parsed_result.terminal_status or "").upper() not in {"", "SUCCESS"}
                    or returncode != 0
                )
            )
            deepseek_failed = bool(
                cli_type in {"deepseek", "opencode"} and (parsed_result.terminal_error or returncode != 0)
            )
            terminal_failed = antigravity_failed or deepseek_failed or (bool(session.web_session_id) and preview_state.terminal_failed)

            if (
                cli_type == "claude"
                and attempt.resume_session
                and should_reset_claude_session(response, returncode)
                and attempt_index + 1 < max_attempts
            ):
                if _clear_invalid_cli_session(session, cli_type):
                    session_id_changed = True
                prompt_text, done_session = prepare_prompt(force_full_cluster_prompt=True)
                continue

            if cli_data_provider(cli_type) == "codex":
                with session._lock:
                    if thread_id:
                        if session.codex_session_id != thread_id:
                            session.codex_session_id = thread_id
                            session_id_changed = True
                    elif should_reset_codex_session(attempt.codex_session_id, response, returncode):
                        if session.codex_session_id is not None:
                            session.codex_session_id = None
                            session_id_changed = True
            elif cli_type == "claude":
                with session._lock:
                    if should_mark_claude_session_initialized(response, returncode):
                        if not session.claude_session_initialized:
                            session.claude_session_initialized = True
                            session_id_changed = True
                    elif should_reset_claude_session(response, returncode):
                        if session.claude_session_id is not None or session.claude_session_initialized:
                            session.claude_session_id = None
                            session.claude_session_initialized = False
                            session_id_changed = True
            elif cli_type == "antigravity":
                with session._lock:
                    if parsed_result.session_id and session.antigravity_conversation_id != parsed_result.session_id:
                        session.antigravity_conversation_id = parsed_result.session_id
                        session_id_changed = True
            elif cli_type == "deepseek":
                with session._lock:
                    if parsed_result.session_id and session.deepseek_session_id != parsed_result.session_id:
                        session.deepseek_session_id = parsed_result.session_id
                        session_id_changed = True
            elif cli_type == "opencode":
                with session._lock:
                    if parsed_result.session_id and session.opencode_session_id != parsed_result.session_id:
                        session.opencode_session_id = parsed_result.session_id
                        session_id_changed = True
            if cli_data_provider(cli_type) == "codex":
                response, should_force_error_output = _decorate_codex_resume_error(
                    response,
                    session_id=attempt.codex_session_id,
                    returncode=returncode,
                )

            if session_id_changed:
                session.persist()
                session_id_changed = False

            elapsed_seconds = _calculate_elapsed_seconds(loop, started_at)
            if session.web_session_id:
                # Parser fallbacks include diagnostics. Only the assistant's projection can
                # become a shared reply, including when Stop normalizes the exit code.
                response = preview_state.named_reply(successful_exit=returncode == 0 and not session.stop_requested)
                if cli_type == "claude":
                    response = strip_claude_done_sentinel(response, getattr(done_session, "sentinel", None))
                terminal_failed = terminal_failed or (preview_state.saw_diagnostic and not response)
                error_detail = ""
            completion_state = _resolve_completion_state(
                session,
                returncode=returncode,
                response_text=response,
                force_error=terminal_failed,
            )
            if cli_type in {"deepseek", "opencode"} and session.stop_requested and parsed_result.terminal_status != "completed":
                completion_state = "cancelled"
            limit_notice = process_lifecycle.process_tree.limit_notice if server_reader is None else ""
            failure = None
            if completion_state == "error" and not limit_notice:
                failure = classify_failure(*failure_texts, provider=turn_service.choice)
            if completion_state == "error" and (limit_notice or session.web_session_id):
                error_detail = limit_notice or (failure.excerpt if failure is not None else named_failure)
                reply = "" if response == msg("chat", "no_output") else response
                response = "\n\n".join(part for part in (error_detail, reply) if part)
            elif session.web_session_id and completion_state == "completed" and not response:
                response = msg("chat", "no_output")
            display_response = _format_cli_error_display(
                response,
                returncode=returncode,
                completion_state=completion_state,
            )
            with session._lock:
                stop_requested = bool(session.stop_requested)
            final_trace = _build_terminal_trace(
                live_trace=live_trace_events,
                stop_requested=stop_requested,
                returncode=returncode,
                error_detail=(error_detail or response) if completion_state == "error" else error_detail,
                force_error=terminal_failed,
            )
            final_trace_count = len(final_trace)
            for trace_event in final_trace[len(live_trace_events):]:
                persistence_buffer.queue_trace(trace_event)
            await persistence_buffer.close()
            sqlite_flush_count = persistence_buffer.flush_count
            native_session_id = deepseek_attempt.cli_session_id if deepseek_attempt else _current_native_session_id(session, cli_type)
            trace_started_at = time.perf_counter()
            if session.web_session_id and preview_state.saw_diagnostic:
                # A native transcript may include the diagnostic that was removed from the Web trace.
                service.store.mark_trace_recovery_attempted(turn_handle.turn_id, status="kept_existing")
            else:
                await _reconcile_native_trace_before_completion(
                    service,
                    turn_handle,
                    profile=profile,
                    session=session,
                    user_text=execution_text,
                    assistant_text=display_response,
                    completion_state=completion_state,
                    native_session_id=native_session_id,
                )
            stage_durations["trace_ms"] += max(0, int(round((time.perf_counter() - trace_started_at) * 1000)))
            fallback_output = (
                display_response
                if completion_state == "completed" or should_force_error_output
                else (display_response or latest_preview_text)
            )
            if cli_type == "claude":
                record_claude_context_windows(native_session_id, parsed_result.context_windows)
            context_usage = await _resolve_cli_context_usage_bounded(
                cli_type,
                native_session_id,
                cwd_hint=session.working_dir,
                telemetry_path=telemetry_path,
            )
            if server_runtime is not None and server_runtime.context_usage:
                context_usage = server_runtime.context_usage
            if context_usage is None and native_session_id == last_context_usage_session_id:
                context_usage = last_context_usage
            if cli_type == "antigravity":
                context_usage = _merge_antigravity_context_usage(
                    context_usage,
                    parsed_result.terminal_usage,
                    model=turn_model,
                    session_id=native_session_id,
                )
            elif cli_type == "deepseek":
                context_usage = _build_deepseek_context_usage(
                    parsed_result.terminal_usage,
                    session_id=native_session_id,
                    context_usage=context_usage,
                    provider=parsed_result.provider,
                )
            elif cli_type == "opencode":
                context_usage = _build_opencode_context_usage(
                    parsed_result.terminal_usage,
                    session_id=native_session_id,
                    model=turn_model,
                    provider=params_for_attempt.get_param("opencode", "provider"),
                    context_window=turn_service.context_window,
                )
            context_usage = _with_turn_model(context_usage, parsed_result.model or turn_model)
            if cli_type != "deepseek":
                await load_compaction_session(native_session_id)
                (
                    context_usage,
                    session_context_reading,
                    session_compaction_count,
                ) = _with_compaction_count(
                    context_usage,
                    previous_reading=session_context_reading,
                    compaction_count=session_compaction_count,
                    observed_count=(session_compaction_baseline + _context_compaction_count(server_runtime.context_usage))
                    if server_runtime is not None else None,
                )
            context_usage = await with_estimated_cost(context_usage)
            complete_started_at = time.perf_counter()
            completion_started = True
            done_message = await asyncio.to_thread(
                service.complete_turn,
                turn_handle,
                completion_state=completion_state,
                content=fallback_output,
                native_session_id=native_session_id,
                error_code=None if completion_state == "completed" else (
                    failure.error_code if failure is not None else completion_state
                ),
                error_message=None if completion_state == "completed" else (
                    error_detail or (parsed_result.terminal_error if failure is not None else None) or response
                ),
                context_usage=context_usage,
            )
            turn_completed = True
            await asyncio.to_thread(note_turn_result, turn_service, completion_state, failure)
            stage_durations["db_ms"] += max(
                0,
                int(round((time.perf_counter() - complete_started_at) * 1000)),
            )
            completion_state_for_diag = completion_state
            submit_answer_translation(
                history=service, message=done_message, config=translation_config,
                completion_state=completion_state, bot_alias=profile.alias,
            )
            with session._lock:
                session.is_processing = False
            done_event = {
                "type": "done",
                **turn_event_ids,
                "user_message_id": turn_handle.user_message_id,
                "output": str(done_message.get("content") or response),
                "message": done_message,
                "elapsed_seconds": elapsed_seconds,
                "returncode": returncode,
                "session": build_session_snapshot(profile, session),
            }
            _compact_cli_done_event(done_event, stream_protocol_version)
            elapsed_ms = int(round((time.perf_counter() - total_started_at) * 1000))
            diag_log_event(
                logger,
                "cli_stream_done",
                alias=alias,
                agent=session.agent_id,
                cli_type=cli_type,
                pid=process_pid,
                cluster_run_id=cluster_run_id,
                completion_state=completion_state,
                returncode=returncode,
                elapsed_ms=elapsed_ms,
                output_bytes=output_bytes,
                trace_count=final_trace_count,
                sqlite_flush_count=sqlite_flush_count,
                cli_ms=stage_durations.get("cli_ms", 0),
                trace_ms=stage_durations.get("trace_ms", 0),
                db_ms=stage_durations.get("db_ms", 0),
            )
            diag_log_slow(
                logger,
                "cli_stream_total",
                elapsed_ms,
                alias=alias,
                agent=session.agent_id,
                cli_type=cli_type,
                pid=process_pid,
                cluster_run_id=cluster_run_id,
                completion_state=completion_state,
                output_bytes=output_bytes,
                trace_count=final_trace_count,
                sqlite_flush_count=sqlite_flush_count,
            )
            normal_return_for_diag = True
            publish_chat_sync(alias, session.agent_id, CHAT_SYNC_REASON_TURN_FINISHED)
            turn_finished_published = True
            yield done_event
            return
    except ChatInputCancelled:
        if turn_handle is not None:
            done_message = service.complete_turn(turn_handle, content="", completion_state="cancelled", error_code="cancelled", error_message="用户终止输出")
            with session._lock:
                session.is_processing = False
            normal_return_for_diag = True
            yield {"type": "done", "turn_id": turn_handle.turn_id, "assistant_message_id": turn_handle.assistant_message_id,
                   "user_message_id": turn_handle.user_message_id,
                   "output": "", "message": done_message, "returncode": -1, "elapsed_seconds": 0,
                   "session": build_session_snapshot(profile, session)}
    except Exception as exc:
        if (not session.web_session_id and cli_type not in {"codex_server", "deepseek", "opencode"}
                and not isinstance(exc, ProviderError)
                or turn_handle is None or turn_completed or completion_started):
            raise
        if active_server_reader is not None:
            await active_server_reader.close(abort=True)
            active_server_reader = None
        if persistence_buffer is not None:
            await persistence_buffer.close()
        failure_detail = str(exc)
        failure = classify_failure(failure_detail, provider=turn_service.choice)
        if session.web_session_id and not isinstance(exc, ProviderError) and not (
            isinstance(exc, WebApiError) and exc.code in {"cli_launch_failed", "invalid_cli_command", "cli_not_found"}
        ):
            failure_detail = failure.excerpt if failure is not None else named_failure
        failure_output = failure_detail
        failure_usage = None
        failure_session_id = deepseek_attempt.cli_session_id if deepseek_attempt else _current_native_session_id(session, cli_type)
        if cli_type in {"deepseek", "opencode"}:
            if active_lifecycle is not None:
                await _cleanup_cli_process_lifecycle(active_lifecycle, abort=True)
                if active_lifecycle.stderr_reader is not None:
                    stderr_output = active_lifecycle.stderr_reader.text
                active_lifecycle = None
                with session._lock:
                    session.process = None
            if not session.web_session_id:
                failure_detail = "\n".join(part for part in (str(exc), str(stderr_output or "").strip()) if part)
            partial_text = preview_state.assistant_text if preview_state is not None else ""
            failure_output = "\n\n".join(part for part in (failure_detail, partial_text) if part)
            if preview_state is not None:
                failure_usage = (
                    _build_opencode_context_usage(
                        preview_state.result().terminal_usage,
                        session_id=failure_session_id,
                        context_window=turn_service.context_window,
                    )
                    if cli_type == "opencode"
                    else _build_deepseek_context_usage(
                        preview_state.result().terminal_usage,
                        session_id=failure_session_id,
                        provider=preview_state.result().provider,
                    )
                )
                if failure_usage is not None:
                    failure_usage = await with_estimated_cost(failure_usage, usage_complete=False)
            service.append_trace_event(turn_handle, {
                "kind": "error", "source": "runtime", "summary": failure_detail,
            })
        completion_started = True
        done_message = service.complete_turn(
            turn_handle, content=failure_output, completion_state="error",
            native_session_id=failure_session_id,
            error_code=failure.error_code if failure is not None else f"{cli_type}_failed", error_message=failure_detail,
            context_usage=failure_usage,
        )
        turn_completed = True
        await asyncio.to_thread(note_turn_result, turn_service, "error", failure)
        with session._lock:
            session.is_processing = False
        normal_return_for_diag = True
        yield {"type": "done", "turn_id": turn_handle.turn_id,
               "user_message_id": turn_handle.user_message_id,
               "assistant_message_id": turn_handle.assistant_message_id,
               "output": failure_output, "message": done_message, "returncode": -1,
               "elapsed_seconds": _calculate_elapsed_seconds(loop, started_at),
               "session": build_session_snapshot(profile, session)}
    finally:
        elapsed_ms = int(round((time.perf_counter() - total_started_at) * 1000))
        if not normal_return_for_diag:
            diag_log_slow(
                logger,
                "cli_stream_total",
                elapsed_ms,
                alias=alias,
                agent=getattr(session, "agent_id", agent_id),
                cli_type=cli_type,
                pid=process_pid,
                cluster_run_id=cluster_run_id,
                completion_state=completion_state_for_diag or "incomplete",
                output_bytes=output_bytes,
                trace_count=final_trace_count,
                sqlite_flush_count=sqlite_flush_count,
            )
        lingering_process: subprocess.Popen | None = None
        with session._lock:
            if session._execution_id == execution_id:
                lingering_process = session.process
        lingering_lifecycle = _get_cli_process_lifecycle(lingering_process) or active_lifecycle
        try:
            if active_server_reader is not None:
                await active_server_reader.close(abort=True)
            if lingering_lifecycle is not None:
                await _cleanup_cli_process_lifecycle(lingering_lifecycle, abort=True)
            elif lingering_process is not None:
                await asyncio.to_thread(_terminate_process_sync, lingering_process)
                await asyncio.to_thread(close_process_streams, lingering_process)
        finally:
            with session._lock:
                if session._execution_id == execution_id:
                    _reset_session_runtime_flags(session)
                    if owns_execution:
                        _finish_control_execution(session, execution_id)
            if not turn_finished_published:
                # Covers every other exit (error, cancel, abandoned stream) once the session is idle again.
                publish_chat_sync(alias, getattr(session, "agent_id", agent_id), CHAT_SYNC_REASON_TURN_FINISHED)
        if not normal_return_for_diag:
            await _reconcile_idle_cli_turns(session)


async def run_cli_chat(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    user_text: str,
    *,
    request: _ChatRunRequest | None = None,
    agent_id: str = "main",
    cli_params_override: CliParamsConfig | None = None,
    allow_unsafe_cli: bool = False,
    cluster_run_id: str = "",
    cluster_mentions: list[dict[str, Any]] | None = None,
    cost_stats_user: str | None = None,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    last_event: dict[str, Any] | None = None
    events = _stream_cli_chat(
        manager,
        alias,
        user_id,
        user_text,
        request=request,
        agent_id=agent_id,
        cli_params_override=cli_params_override,
        allow_unsafe_cli=allow_unsafe_cli,
        cluster_run_id=cluster_run_id,
        cluster_mentions=cluster_mentions,
        include_trace=False,
        cost_stats_user=cost_stats_user,
        **({"target": target} if target is not None else {}),
    )
    try:
        async for event in events:
            event_type = str(event.get("type") or "")
            if event_type == "done":
                last_event = event
                break
            if event_type == "error":
                raise RuntimeError(str(event.get("message") or msg("chat", "cli_failed")))
    finally:
        await events.aclose()

    if last_event is None:
        raise RuntimeError("CLI 未返回结果")
    return {
        "output": str(last_event.get("output") or ""),
        "message": last_event.get("message"),
        "elapsed_seconds": last_event.get("elapsed_seconds", 0),
        "returncode": last_event.get("returncode", 0),
        "session": last_event.get("session"),
    }


def _normalized_chat_text(
    user_text: str,
    *,
    request: _ChatRunRequest | None = None,
    visible_text: str | None = None,
) -> str:
    visible_input = request.visible_text if request is not None and request.visible_text is not None else visible_text
    text = (visible_input if visible_input is not None else user_text or "").strip()
    if not text:
        _raise(400, "empty_message", "消息不能为空")
    return text


@with_chat_target
async def steer_chat(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    user_text: str,
    *,
    turn_id: str,
    visible_text: str | None = None,
    agent_id: str = "main",
    execution_mode: str = "",
    actor: dict[str, Any] | None = None,
    conversation_id: str = "",
    session_epoch: int | str | None = None,
    codex_turn_id: str = "",
    request_id: str = "",
    allow_unsafe_cli: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    """Append input to the active codex app-server turn without opening a reader."""
    profile, agent, session = target or get_chat_session_for_alias(manager, alias, user_id, agent_id)
    if normalize_cli_type(profile.cli_type) != "codex_server":
        _raise(409, "steering_unsupported_cli", "当前 CLI 不支持运行中追加消息")
    requested_mode = str(execution_mode or "").strip().lower()
    if requested_mode and requested_mode != EXECUTION_MODE_CLI:
        _raise(409, "steering_unsupported_execution_mode", "运行中追加消息仅支持 cli 执行模式")
    if _resolve_requested_execution_mode(execution_mode, profile) != EXECUTION_MODE_CLI:
        _raise(409, "steering_unsupported_execution_mode", "运行中追加消息仅支持 cli 执行模式")
    if str(getattr(session, "agent_id", "main") or "main").strip().lower() != str(agent.id).strip().lower():
        _raise(409, "steering_scope_mismatch", "追加消息的 agent 范围无效")

    requested_conversation_id = str(conversation_id or "").strip()
    if session_epoch is not None:
        try:
            requested_epoch = int(session_epoch)
        except (TypeError, ValueError):
            _raise(400, "steering_session_binding_required", "追加消息缺少有效的 session_epoch")
    else:
        requested_epoch = None
    with session._lock:
        current_conversation_id = str(session.active_conversation_id or "").strip()
        current_epoch = max(0, int(getattr(session, "session_epoch", 0) or 0))
    if requested_conversation_id and requested_conversation_id != current_conversation_id:
        _raise(409, "steering_session_changed", "当前聊天会话已切换")
    if requested_epoch is not None and requested_epoch != current_epoch:
        _raise(409, "steering_session_changed", "当前聊天会话已切换")

    normalized_turn_id = str(turn_id or "").strip()
    if not normalized_turn_id:
        _raise(400, "missing_turn_id", "缺少 turn_id")
    with session._lock:
        if not session.is_processing:
            _raise(409, "steering_turn_done", "当前 turn 已结束")
        if session._steer_requires_unsafe_cli and not allow_unsafe_cli:
            _raise(403, "unsafe_steering_forbidden", "当前任务使用高权限 CLI，追加消息需要相应权限")
        execution_id = session._execution_id

    history = _history_service_for_execution_mode(session, EXECUTION_MODE_CLI)
    running_reply = await history.get_running_reply_async(session)
    if running_reply is None:
        _raise(409, "steering_turn_done", "当前 turn 已结束或不存在")
    active_turn_id = str(running_reply.get("turn_id") or "").strip()

    from bot.codex_server.runtime import get_codex_server_registry

    registry = get_codex_server_registry()
    steer_owner = getattr(registry, "steer_owner", None)
    if not callable(steer_owner):
        _raise(409, "steering_runtime_missing", "当前 Codex app-server 运行时不可用")
    observed_runtime_turn_id = _codex_server_steering_turn_id(registry, session, active_turn_id)
    if normalized_turn_id not in {active_turn_id, observed_runtime_turn_id}:
        _raise(409, "steering_turn_mismatch", "请求的 turn 与当前活动 turn 不匹配")
    normalized_codex_turn_id = str(codex_turn_id or "").strip()
    if normalized_codex_turn_id and normalized_codex_turn_id != observed_runtime_turn_id:
        _raise(409, "steering_turn_mismatch", "请求的 Codex turn 与当前活动 turn 不匹配")
    normalized_request_id = str(request_id or "").strip()
    runtime_for_request = getattr(registry, "_runtimes", {}).get(_codex_server_owner(session))
    persistence_for_request = getattr(runtime_for_request, "voice_persistence", None)
    if normalized_request_id and persistence_for_request is not None:
        cached = persistence_for_request.cached_steer_result(normalized_request_id)
        if cached is not None:
            return cached

    request = _build_chat_run_request(
        alias,
        chat_session_user_id(user_id),
        user_text,
        visible_text=visible_text,
        actor=actor,
    )
    text = _normalized_chat_text(user_text, request=request)
    translation_config = translation_snapshot(
        enabled=bool(getattr(profile, "chat_translation_enabled", False) and session.agent_id == "main"),
        profile=profile,
    )
    try:
        execution_text, user_translation = await translate_chat_input(
            text=text,
            session=session,
            config=translation_config,
            bot_alias=str(getattr(profile, "alias", "") or alias),
        )
    except ChatInputCancelled:
        _raise(409, "steering_cancelled", "追加消息已取消")

    with session._lock:
        if not session.is_processing or session._execution_id != execution_id:
            _raise(409, "steering_turn_done", "当前 turn 已结束")
        if session._steer_requires_unsafe_cli and not allow_unsafe_cli:
            _raise(403, "unsafe_steering_forbidden", "当前任务使用高权限 CLI，追加消息需要相应权限")
    try:
        result = steer_owner(_codex_server_owner(session), observed_runtime_turn_id, execution_text)
        if inspect.isawaitable(result):
            await result
    except WebApiError:
        raise
    except Exception as exc:
        message = str(exc).strip() or "Codex app-server steering 失败"
        lowered = message.lower()
        if isinstance(exc, (AttributeError, KeyError)) or any(
            marker in lowered for marker in ("runtime", "运行时", "owner", "不存在", "未找到", "closed", "关闭")
        ):
            code = "steering_runtime_missing"
        elif "turn" in lowered and any(marker in lowered for marker in ("没有活动", "no active", "尚未完成")):
            code = "steering_turn_done"
        elif "turn" in lowered and any(
            marker in lowered for marker in ("mismatch", "match", "不匹配", "活动", "active")
        ):
            code = "steering_turn_mismatch"
        else:
            code = "steering_failed"
        _raise(409, code, "无法向当前 Codex app-server 任务追加消息" if session.web_session_id else message)

    try:
        user_message = await history.append_user_message_to_turn_async(
            session,
            turn_id=active_turn_id,
            conversation_id=str(running_reply.get("conversation_id") or ""),
            user_text=text,
            agent_input_text=execution_text,
            translation=user_translation,
            actor=_actor_from_request(request),
            request_id=str(request_id or "").strip() or None,
        )
    except (KeyError, ValueError):
        _raise(409, "steering_turn_done", "当前 turn 已结束，追加消息未保存")
    session.touch()
    result = {
        "turn_id": active_turn_id,
        "assistant_message_id": str(running_reply.get("assistant_message_id") or ""),
        "conversation_id": str(running_reply.get("conversation_id") or ""),
        "user_message": user_message,
        "request_id": str(request_id or "").strip(),
        "status": "accepted",
    }
    if normalized_request_id and persistence_for_request is not None:
        persistence_for_request.cache_steer_result(normalized_request_id, result)
    return result


async def _notify_telegram_completion(
    event: dict[str, Any],
    *,
    alias: str,
    agent_id: str,
    source_chat_id: int | None,
    source_channel: str = "",
    source_external_id: str = "",
) -> None:
    """Fan out one persisted terminal reply to the active optional channels."""
    if str(event.get("type") or "") != "done":
        return
    if str(agent_id or "main").strip().lower() != "main":
        # Cluster child conversations are implementation details of the main
        # turn and must not create user-facing Telegram notifications.
        return
    if event.get("cluster_child") or event.get("is_cluster_child") or event.get("internal"):
        return
    try:
        from bot.channel_notifications import CompletionNotification, get_active_channel_notifiers
        from bot.telegram.notifications import get_active_completion_notifier

        notifiers: list[Any] = []
        legacy_notifier = get_active_completion_notifier()
        if legacy_notifier is not None:
            notifiers.append(legacy_notifier)
        for candidate in get_active_channel_notifiers():
            if candidate not in notifiers:
                notifiers.append(candidate)
        if not notifiers:
            return
        message = event.get("message") if isinstance(event.get("message"), dict) else {}
        message_meta = message.get("meta") if isinstance(message.get("meta"), dict) else {}
        endless_group_id = str(
            message_meta.get("endless_group_id")
            or message.get("endless_group_id")
            or event.get("endless_group_id")
            or event.get("endlessGroupId")
            or ""
        ).strip()
        terminal_at = str(
            message.get("updated_at")
            or message.get("updatedAt")
            or message_meta.get("terminal_at")
            or event.get("terminal_at")
            or event.get("terminalAt")
            or ""
        ).strip()
        endless_completion_token = str(
            event.get("endless_completion_token")
            or message_meta.get("endless_completion_token")
            or event.get("completion_token")
            or ""
        ).strip()
        session = event.get("session") if isinstance(event.get("session"), dict) else {}
        conversation_id = str(
            event.get("conversation_id")
            or message.get("conversation_id")
            or session.get("active_conversation_id")
            or ""
        )
        turn_id = str(event.get("turn_id") or message.get("turn_id") or "")
        assistant_message_id = str(
            event.get("assistant_message_id")
            or message.get("assistant_message_id")
            or message.get("id")
            or ""
        )
        context_usage = message_meta.get("context_usage") or event.get("context_usage")
        if not isinstance(context_usage, dict):
            context_usage = None
        completion_state = str(
            message_meta.get("completion_state")
            or event.get("completion_state")
            or message.get("completion_state")
            or "completed"
        )
        content = str(message.get("content") or event.get("output") or "")
        if not content and completion_state == "cancelled":
            content = "任务已停止。"
        elif not content and completion_state in {"error", "failed"}:
            content = str(
                message_meta.get("error_message")
                or message.get("error_message")
                or event.get("error_message")
                or "执行失败，请在 Web 查看任务详情。"
            )
        completion = CompletionNotification(
            alias=alias,
            agent_id=str(agent_id or "main"),
            conversation_id=conversation_id,
            turn_id=turn_id,
            assistant_message_id=assistant_message_id,
            content=content,
            completion_state=completion_state,
            context_usage=context_usage,
            source_chat_id=source_chat_id,
            source_channel=str(source_channel or "").strip().lower(),
            source_external_id=str(source_external_id or "").strip(),
            endless_group_id=endless_group_id,
            terminal_at=terminal_at,
            endless_completion_token=endless_completion_token,
        )
        for notifier in notifiers:
            await notifier.notify_completion(completion)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # Telegram is an optional side effect.
        logger.warning(
            "Telegram 最终回复通知失败 alias=%s turn_id=%s (%s)",
            alias,
            str(event.get("turn_id") or ""),
            type(exc).__name__,
        )


async def _stream_with_telegram_completion_notifications(
    events: AsyncIterator[dict[str, Any]],
    *,
    alias: str,
    agent_id: str,
    source_chat_id: int | None,
    source_channel: str = "",
    source_external_id: str = "",
) -> AsyncIterator[dict[str, Any]]:
    async for event in events:
        await _notify_telegram_completion(
            event,
            alias=alias,
            agent_id=agent_id,
            source_chat_id=source_chat_id,
            source_channel=source_channel,
            source_external_id=source_external_id,
        )
        yield event


def _endless_retryable_done_event(event: dict[str, Any]) -> bool:
    if str(event.get("type") or "") != "done":
        return False
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    state = str(message.get("state") or "").strip().lower()
    meta = message.get("meta") if isinstance(message.get("meta"), dict) else {}
    completion_state = str(
        meta.get("completion_state")
        or message.get("completion_state")
        or event.get("completion_state")
        or ""
    ).strip().lower()
    if state in {"cancelled", "canceled"} or completion_state in {"cancelled", "canceled"}:
        return False
    return state in {"error", "failed"} or completion_state in {"error", "failed", "incomplete"}


_ENDLESS_TERMINAL_ERROR_CODES = {
    "chat_cli_unavailable",
    "cancelled",
    "canceled",
    "conversation_changed",
    "execution_changed",
    "session_busy",
    "invalid_execution_mode",
    "update_restarting",
    "remote_workspace_cluster_unsupported",
}


def _endless_retryable_error_event(event: dict[str, Any]) -> bool:
    if str(event.get("type") or "") != "error":
        return False
    code = str(event.get("code") or "").strip().lower()
    return code not in _ENDLESS_TERMINAL_ERROR_CODES


def _endless_retry_event_from_error(event: dict[str, Any]) -> dict[str, Any]:
    content = str(event.get("message") or event.get("error") or "Continue 执行失败")
    assistant_message_id = str(event.get("assistant_message_id") or "")
    turn_id = str(event.get("turn_id") or "")
    message_id = assistant_message_id or f"assistant-endless-error-{uuid.uuid4().hex}"
    return {
        "type": "done",
        "turn_id": turn_id,
        "assistant_message_id": assistant_message_id,
        "user_message_id": str(event.get("user_message_id") or ""),
        "output": content,
        "message": {
            "id": message_id,
            "turn_id": turn_id,
            "role": "assistant",
            "content": content,
            "state": "error",
            "meta": {
                "completion_state": "error",
                "error_code": str(event.get("code") or "endless_attempt_error"),
            },
        },
    }


async def _wait_for_endless_retry(session: UserSession) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(0.0, (session.endless_retry_at_ms - time.time() * 1000) / 1000)
    while True:
        with session._lock:
            if getattr(session, "_persist_enabled", True) is False:
                raise WebApiError(409, "conversation_changed", "当前会话已失效")
        check_chat_stopped(session)
        remaining = deadline - loop.time()
        if remaining <= 0:
            return
        await asyncio.sleep(min(0.1, remaining))


def _normalize_endless_group_id(value: Any) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > 128:
        return ""
    if not all(char.isalnum() or char in {"_", "-"} for char in normalized):
        return ""
    return normalized


def _with_endless_completion_identity(
    event: dict[str, Any],
    *,
    endless_group_id: str,
    completion_token: str,
) -> dict[str, Any]:
    if str(event.get("type") or "") != "done":
        return event
    prepared = dict(event)
    prepared["endless_group_id"] = endless_group_id
    prepared["endless_completion_token"] = str(
        event.get("endless_completion_token") or completion_token
    )
    message = event.get("message") if isinstance(event.get("message"), dict) else None
    if message is not None:
        prepared_message = dict(message)
        meta = dict(message.get("meta") or {}) if isinstance(message.get("meta"), dict) else {}
        meta.setdefault("endless_group_id", endless_group_id)
        meta.setdefault("endless_completion_token", prepared["endless_completion_token"])
        prepared_message["meta"] = meta
        prepared["message"] = prepared_message
    return prepared


async def _stream_endless_attempts(
    *,
    session: UserSession,
    alias: str,
    shared_user_id: int,
    initial_text: str,
    initial_request: _ChatRunRequest,
    attempt_factory: Callable[[str, _ChatRunRequest], AsyncIterator[dict[str, Any]]],
    history_service: ChatHistoryService | None = None,
) -> AsyncIterator[dict[str, Any]]:
    endless_group_id = _normalize_endless_group_id(initial_request.endless_group_id)
    if not endless_group_id:
        endless_group_id = f"endless_{uuid.uuid4().hex}"
    parent_message_id = str(initial_request.endless_parent_message_id or "").strip()
    if parent_message_id and history_service is not None:
        try:
            endless_group_id = await history_service.ensure_endless_group_async(
                session,
                parent_message_id,
                endless_group_id,
            )
        except Exception as exc:
            logger.warning(
                "无尽模式父消息无法绑定 group alias=%s message_id=%s error=%s",
                alias,
                parent_message_id,
                type(exc).__name__,
            )
    initial_request.endless_group_id = endless_group_id

    async def persist_endless_event(event: dict[str, Any], *, turn_id: str, assistant_message_id: str) -> None:
        if history_service is None:
            return
        try:
            await history_service.append_endless_event_async(
                event=event,
                turn_id=turn_id,
                assistant_message_id=assistant_message_id,
            )
            # Pages that watch this run without the stream show the retry record from history.
            publish_chat_sync(alias, getattr(session, "agent_id", "main"), CHAT_SYNC_REASON_PROGRESS)
        except Exception as exc:
            logger.warning(
                "无尽模式事件持久化失败 alias=%s kind=%s error=%s",
                alias,
                str(event.get("kind") or ""),
                type(exc).__name__,
            )

    current_text = initial_text
    current_request = initial_request
    attempt = 0
    while True:
        _set_endless_session_state(
            session, active=True, attempt=attempt, group_id=endless_group_id, processing=False,
        )
        retry_event: dict[str, Any] | None = None
        completion_token = f"endless_completion_{uuid.uuid4().hex}"
        events = attempt_factory(current_text, current_request)
        try:
            async with aclosing(events):
                async for event in events:
                    if _endless_retryable_done_event(event):
                        retry_event = event
                        break
                    if _endless_retryable_error_event(event):
                        retry_event = _endless_retry_event_from_error(event)
                        break
                    if str(event.get("type") or "") == "done":
                        event = _with_endless_completion_identity(
                            event,
                            endless_group_id=endless_group_id,
                            completion_token=completion_token,
                        )
                    yield event
                    if str(event.get("type") or "") in {"done", "error"}:
                        return
        except WebApiError as exc:
            error_event = {"type": "error", "code": exc.code, "message": exc.message}
            if not _endless_retryable_error_event(error_event):
                yield error_event
                return
            retry_event = _endless_retry_event_from_error(error_event)
        except Exception as exc:
            retry_event = _endless_retry_event_from_error(
                {"type": "error", "code": "endless_attempt_error", "message": str(exc)},
            )

        if retry_event is None:
            return

        attempt += 1
        retry_at_ms = int(time.time() * 1000) + max(0, int(round(float(config.ENDLESS_CONTINUE_DELAY_SECONDS) * 1000)))
        error_created_at = datetime.now(timezone.utc).isoformat()
        _set_endless_session_state(
            session,
            active=True,
            attempt=attempt,
            group_id=endless_group_id,
            retry_at_ms=retry_at_ms,
            processing=True,
        )
        message = retry_event.get("message") if isinstance(retry_event.get("message"), dict) else {}
        if not message:
            message = {
                "id": str(retry_event.get("assistant_message_id") or f"assistant-endless-error-{uuid.uuid4().hex}"),
                "turn_id": str(retry_event.get("turn_id") or ""),
                "role": "assistant",
                "content": str(retry_event.get("output") or "Continue 执行失败"),
                "state": "error",
                "meta": {"completion_state": "error"},
            }
        retry_turn_id = str(retry_event.get("turn_id") or message.get("turn_id") or "").strip()
        retry_assistant_message_id = str(
            retry_event.get("assistant_message_id") or message.get("id") or ""
        ).strip()
        await persist_endless_event(
            {
                "kind": "error",
                "attempt": attempt,
                "text": str(retry_event.get("output") or message.get("content") or "Continue 执行失败"),
                "created_at": error_created_at,
                **({"code": str(retry_event.get("code"))} if retry_event.get("code") else {}),
            },
            turn_id=retry_turn_id,
            assistant_message_id=retry_assistant_message_id,
        )
        yield {
            "type": "endless_error",
            "turn_id": str(retry_event.get("turn_id") or message.get("turn_id") or ""),
            "assistant_message_id": str(
                retry_event.get("assistant_message_id") or message.get("id") or ""
            ),
            "user_message_id": str(retry_event.get("user_message_id") or ""),
            "attempt": attempt,
            "message": message,
            "output": str(retry_event.get("output") or message.get("content") or ""),
            "next_delay_ms": max(0, int(round(float(config.ENDLESS_CONTINUE_DELAY_SECONDS) * 1000))),
            "retry_at_ms": retry_at_ms,
            "created_at": error_created_at,
        }
        try:
            await _wait_for_endless_retry(session)
        except ChatInputCancelled:
            yield {"type": "error", "code": "cancelled", "message": "用户终止输出"}
            return
        except WebApiError as exc:
            yield {"type": "error", "code": exc.code, "message": exc.message}
            return
        _set_endless_session_state(
            session, active=True, attempt=attempt, group_id=endless_group_id, processing=True,
        )
        continue_created_at = datetime.now(timezone.utc).isoformat()
        await persist_endless_event(
            {
                "kind": "continue",
                "attempt": attempt,
                "text": "Continue",
                "created_at": continue_created_at,
            },
            turn_id=retry_turn_id,
            assistant_message_id=retry_assistant_message_id,
        )
        yield {
            "type": "endless_continue",
            "attempt": attempt,
            "text": "Continue",
            "created_at": continue_created_at,
        }
        _set_endless_session_state(
            session, active=True, attempt=attempt, group_id=endless_group_id, processing=False,
        )
        current_text = "Continue"
        current_request = _build_chat_run_request(
            alias,
            shared_user_id,
            current_text,
            task_mode="standard",
            visible_text=current_text,
            endless_mode=True,
            endless_group_id=endless_group_id,
            skip_input_translation=initial_request.skip_input_translation,
            actor=_actor_from_request(initial_request),
        )


async def run_chat(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    user_text: str,
    *,
    task_mode: str = "standard",
    task_payload: dict[str, Any] | None = None,
    visible_text: str | None = None,
    agent_id: str = "main",
    cluster: bool = False,
    mentions: list[dict[str, Any]] | None = None,
    execution_mode: str = "",
    actor: dict[str, Any] | None = None,
    allow_unsafe_cli: bool = False,
    allow_cluster_tier_edit: bool = False,
    internal_continuation: bool = False,
    expected_conversation_id: Any = _UNSPECIFIED_CONVERSATION,
    cluster_run_id: str = "",
    cost_stats_user: str | None = None,
    skip_input_translation: bool = False,
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    shared_user_id = chat_session_user_id(user_id)
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, shared_user_id, agent_id))
    profile, _agent, session = target
    cluster_run = None
    with (
        _session_lifecycle_scope(session, expected_conversation_id=expected_conversation_id),
        _bot_chat_slot(manager, session, profile),
    ):
        resolved_execution_mode = _resolve_chat_execution_mode(profile, execution_mode, session)
        session._execution_mode = resolved_execution_mode
        main_conversation_id = ""
        cluster_team_state: dict[str, Any] | None = None
        if (
            profile.cluster.enabled
            and str(agent_id or "main").strip().lower() == "main"
            and not internal_continuation
        ):
            main_conversation_id, cluster_team_state = await _ensure_cluster_main_conversation(
                manager,
                profile,
                alias,
                shared_user_id,
                EXECUTION_MODE_CLI,
                session=session,
            )
        cluster_run = _start_cluster_run_if_requested(
            profile=profile,
            alias=alias,
            shared_user_id=shared_user_id,
            cluster=cluster,
            execution_mode=EXECUTION_MODE_CLI,
            mentions=mentions,
            allow_unsafe_cli=allow_unsafe_cli,
            agent_id=agent_id,
            internal_continuation=internal_continuation,
            main_conversation_id=main_conversation_id,
            team_state=cluster_team_state,
            allow_cluster_tier_edit=allow_cluster_tier_edit,
            parent_request_id=str(session._execution_id or ""),
            cost_user=_cost_stats_user_from_actor(actor),
            parent_session_id=session.web_session_id,
        )
        request = _build_chat_run_request(
            alias,
            shared_user_id,
            user_text,
            task_mode=task_mode,
            task_payload=task_payload,
            skip_input_translation=skip_input_translation,
            visible_text=visible_text,
            actor=actor,
        )
        try:
            return await run_cli_chat(
                manager,
                alias,
                shared_user_id,
                user_text,
                request=request,
                agent_id=agent_id,
                cluster_run_id=cluster_run.run_id if cluster_run else cluster_run_id,
                cluster_mentions=list(mentions or []),
                allow_unsafe_cli=allow_unsafe_cli,
                cost_stats_user=cost_stats_user,
                target=target,
            )
        finally:
            if cluster_run:
                _cleanup_cluster_run_control_if_idle(cluster_run.run_id)
            if str(agent_id or "main").strip().lower() == "main":
                wakeup_run_id = cluster_run.run_id if cluster_run is not None else str(cluster_run_id or "").strip()
                if wakeup_run_id:
                    _finish_cluster_parent_turn(manager, wakeup_run_id)


async def stream_chat(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    user_text: str,
    *,
    task_mode: str = "standard",
    task_payload: dict[str, Any] | None = None,
    visible_text: str | None = None,
    agent_id: str = "main",
    cluster: bool = False,
    mentions: list[dict[str, Any]] | None = None,
    execution_mode: str = "",
    cluster_run_id: str = "",
    follow_current_conversation: bool = False,
    expected_conversation_id: Any = _UNSPECIFIED_CONVERSATION,
    actor: dict[str, Any] | None = None,
    allow_unsafe_cli: bool = False,
    allow_cluster_tier_edit: bool = False,
    include_trace: bool = True,
    stream_protocol_version: int = 1,
    telegram_origin_chat_id: int | None = None,
    source_channel: str = "",
    source_external_id: str = "",
    endless_mode: bool = False,
    endless_group_id: str = "",
    endless_parent_message_id: str = "",
    skip_input_translation: bool = False,
    internal_continuation: bool = False,
    target: ChatTarget | None = None,
    reserved_slot: BotChatSlot | None = None,
) -> AsyncIterator[dict[str, Any]]:
    endless_requested = bool(endless_mode)
    endless_started = False
    session: UserSession | None = None
    cluster_run = None
    try:
        shared_user_id = chat_session_user_id(user_id)
        target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, shared_user_id, agent_id))
        profile, _agent, session = target
        with (
            _session_lifecycle_scope(session, expected_conversation_id=expected_conversation_id),
            _bot_chat_slot(manager, session, profile, reserved_slot),
        ):
            if endless_requested:
                _set_endless_session_state(session, active=True, attempt=0)
                endless_started = True
            normalized_stream_protocol_version = normalize_stream_protocol_version(stream_protocol_version)
            with session._lock:
                _check_expected_conversation(session, expected_conversation_id)
                requested_mode = _current_conversation_execution_mode(profile, session) if follow_current_conversation else execution_mode
                resolved_execution_mode = _resolve_chat_execution_mode(profile, requested_mode, session)
                session._execution_mode = resolved_execution_mode
            main_conversation_id = ""
            cluster_team_state: dict[str, Any] | None = None
            if (
                profile.cluster.enabled
                and str(agent_id or "main").strip().lower() == "main"
                and not internal_continuation
            ):
                main_conversation_id, cluster_team_state = await _ensure_cluster_main_conversation(
                    manager,
                    profile,
                    alias,
                    shared_user_id,
                    EXECUTION_MODE_CLI,
                    session=session,
                )
            cluster_run = _start_cluster_run_if_requested(
                profile=profile,
                alias=alias,
                shared_user_id=shared_user_id,
                cluster=cluster,
                execution_mode=EXECUTION_MODE_CLI,
                mentions=mentions,
                allow_unsafe_cli=allow_unsafe_cli,
                agent_id=agent_id,
                internal_continuation=internal_continuation,
                main_conversation_id=main_conversation_id,
                team_state=cluster_team_state,
                allow_cluster_tier_edit=allow_cluster_tier_edit,
                parent_request_id=str(session._execution_id or ""),
                cost_user=_cost_stats_user_from_actor(actor),
                parent_session_id=session.web_session_id,
            )
            request = _build_chat_run_request(
                alias,
                shared_user_id,
                user_text,
                task_mode=task_mode,
                task_payload=task_payload,
                endless_mode=endless_mode,
                endless_group_id=endless_group_id,
                endless_parent_message_id=endless_parent_message_id,
                skip_input_translation=skip_input_translation,
                ask_on_input_translation_failure=(
                    not str(source_channel or "").strip() and telegram_origin_chat_id is None
                ),
                visible_text=visible_text,
                actor=actor,
            )
            try:
                def cli_attempt(text: str, attempt_request: _ChatRunRequest) -> AsyncIterator[dict[str, Any]]:
                    return _stream_cli_chat(
                        manager,
                        alias,
                        shared_user_id,
                        text,
                        request=attempt_request,
                        agent_id=agent_id,
                        cluster_run_id=cluster_run.run_id if cluster_run else str(cluster_run_id or "").strip(),
                        cluster_mentions=list(mentions or []),
                        allow_unsafe_cli=allow_unsafe_cli,
                        include_trace=include_trace,
                        stream_protocol_version=normalized_stream_protocol_version,
                        target=target,
                    )

                events = (
                    _stream_endless_attempts(
                        session=session,
                        alias=alias,
                        shared_user_id=shared_user_id,
                        initial_text=user_text,
                        initial_request=request,
                        history_service=_history_service_for_execution_mode(session, EXECUTION_MODE_CLI),
                        attempt_factory=cli_attempt,
                    )
                    if endless_mode
                    else cli_attempt(user_text, request)
                )
                async with aclosing(events):
                    outbound = events
                    if not session.web_session_id:
                        outbound = _stream_with_telegram_completion_notifications(
                            events,
                            alias=alias,
                            agent_id=agent_id,
                            source_chat_id=telegram_origin_chat_id,
                            source_channel=("telegram" if telegram_origin_chat_id is not None else source_channel),
                            source_external_id=(
                                str(telegram_origin_chat_id)
                                if telegram_origin_chat_id is not None
                                else source_external_id
                            ),
                        )
                    async for event in outbound:
                        yield {**event, "session_id": session.web_session_id} if session.web_session_id else event
            finally:
                if cluster_run:
                    _cleanup_cluster_run_control_if_idle(cluster_run.run_id)
    except WebApiError as exc:
        yield {"type": "error", "code": exc.code, "message": exc.message}
    except Exception as exc:  # pragma: no cover - defensive
        yield {"type": "error", "code": "internal_error", "message": str(exc)}
    finally:
        if str(agent_id or "main").strip().lower() == "main":
            wakeup_run_id = cluster_run.run_id if cluster_run is not None else str(cluster_run_id or "").strip()
            if not wakeup_run_id and session is not None:
                try:
                    active_run = _find_active_cluster_run_for_session(alias, user_id, session)
                    wakeup_run_id = str(active_run.run_id if active_run is not None else "").strip()
                except Exception:
                    wakeup_run_id = ""
            if wakeup_run_id:
                _finish_cluster_parent_turn(manager, wakeup_run_id)
        if endless_started and session is not None:
            _set_endless_session_state(session, active=False, processing=False)
            # The run's endless state ends after its last attempt already reported its own end.
            publish_chat_sync(alias, agent_id, CHAT_SYNC_REASON_TURN_FINISHED)


async def execute_shell_command(manager: MultiBotManager, alias: str, user_id: int, command: str) -> dict[str, Any]:
    get_profile_or_raise(manager, alias)
    cmd = (command or "").strip()
    if not cmd:
        _raise(400, "empty_command", msg("shell", "usage"))
    if is_dangerous_command(cmd):
        _raise(400, "dangerous_command", msg("shell", "dangerous"))
    try:
        argv = split_command_argv(cmd)
    except ValueError:
        _raise(400, "empty_command", msg("shell", "usage"))

    session = get_session_for_alias(manager, alias, user_id)
    try:
        process = await asyncio.wait_for(
            asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=session.working_dir,
            ),
            timeout=60,
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
    except asyncio.TimeoutError:
        if "process" in locals() and process.returncode is None:
            process.kill()
            await process.wait()
        _raise(408, "shell_timeout", "命令执行超时 (60秒)")
    except Exception as exc:
        _raise(500, "shell_failed", str(exc))

    output = strip_ansi_escape((stdout or b"").decode("utf-8", errors="replace") if isinstance(stdout, bytes) else (stdout or ""))
    stderr = strip_ansi_escape((stderr or b"").decode("utf-8", errors="replace") if isinstance(stderr, bytes) else (stderr or ""))
    if stderr:
        output += f"\n\n[stderr]\n{stderr}"
    output = output or msg("shell", "no_output")
    return {
        "command": cmd,
        "output": output,
        "returncode": process.returncode,
        "working_dir": session.working_dir,
    }


@with_chat_target
async def execute_plan(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    content: str,
    *,
    title: str = "",
    agent_id: str = "main",
    execution_mode: str = "",
    target: ChatTarget | None = None,
) -> dict[str, Any]:
    user_id = chat_session_user_id(user_id)
    plan_text = str(content or "").strip()
    if not plan_text:
        _raise(400, "empty_plan", "方案不能为空")
    target = target or ChatTarget(*get_chat_session_for_alias(manager, alias, user_id, agent_id))
    profile, _agent, session = target
    if profile.remote_workspace:
        from bot.remote_workspace import get_remote_workspace_service

        connection = get_remote_workspace_service().get(profile.remote_workspace)
        saved = await asyncio.to_thread(
            save_remote_execution_plan, connection, profile.remote_workspace["root"], plan_text, title=title,
        )
    else:
        saved = save_execution_plan(session.working_dir, plan_text, title=title)
    conversation_data = await create_conversation(
        manager,
        alias,
        user_id,
        title=title or "执行方案",
        agent_id=agent_id,
        execution_mode=execution_mode,
        target=target,
    )
    execution_message = build_plan_execution_prompt(saved.relative_path)
    return {
        "plan_path": saved.relative_path,
        "conversation": conversation_data["conversation"],
        "messages": conversation_data["messages"],
        "execution_message": execution_message,
    }


def get_terminal_actions_config(manager: MultiBotManager, alias: str, auth: AuthContext) -> dict[str, Any]:
    _require_capability(auth, CAP_TERMINAL_EXEC)
    profile = get_profile_or_raise(manager, alias)
    result = load_terminal_actions_config(profile.working_dir)
    return serialize_terminal_actions_config(result, editable=CAP_WRITE_FILES in auth.capabilities)


def save_terminal_actions_config_for_bot(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    payload: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_WRITE_FILES)
    profile = get_profile_or_raise(manager, alias)
    try:
        result = save_terminal_actions_config(
            profile.working_dir,
            dict(payload.get("config") or {}),
            expected_mtime_ns=str(payload.get("expectedMtimeNs") or ""),
        )
    except TerminalActionConfigConflict as exc:
        _raise(409, "terminal_actions_conflict", str(exc))
    except TerminalActionValidationError as exc:
        _raise(400, "invalid_terminal_actions_config", str(exc))
    return serialize_terminal_actions_config(result, editable=True)


def resolve_terminal_action_for_bot(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    action_id: str,
    *,
    confirmed: bool,
):
    _require_capability(auth, CAP_TERMINAL_EXEC)
    profile = get_profile_or_raise(manager, alias)
    try:
        return resolve_terminal_action(profile.working_dir, action_id, confirmed=confirmed)
    except KeyError as exc:
        _raise(404, "terminal_action_not_found", str(exc))
    except TerminalActionValidationError as exc:
        if "需要确认" in str(exc):
            _raise(409, "terminal_action_confirmation_required", str(exc))
        _raise(400, "invalid_terminal_action", str(exc))


async def _stream_update_download(repo_root: Path | None = None) -> AsyncIterator[dict[str, Any]]:
    from bot.update_service import get_update_service
    service = get_update_service(repo_root)
    status = await asyncio.to_thread(service.start_online)
    async for event in service.events(status["job"]["job_id"]):
        yield event


async def stream_update_download(repo_root: Path | None = None) -> AsyncIterator[dict[str, Any]]:
    try:
        async for event in _stream_update_download(repo_root):
            yield event
    except Exception as exc:
        yield {"type": "error", "code": "update_download_failed", "message": str(exc)}


async def add_managed_bot(
    manager: MultiBotManager,
    alias: str,
    cli_type: Optional[str],
    cli_path: Optional[str],
    working_dir: Optional[str],
    bypass_approval_and_sandbox: bool = False,
    remote_workspace: Any = None,
    display_name: Any = None,
) -> dict[str, Any]:
    try:
        profile = await manager.add_bot(
            alias=alias,
            cli_type=cli_type,
            cli_path=cli_path,
            working_dir=working_dir,
            bypass_approval_and_sandbox=bypass_approval_and_sandbox,
            remote_workspace=remote_workspace,
            display_name=display_name,
        )
    except ValueError as exc:
        _raise(400, "invalid_bot_config", str(exc))
    return {"bot": build_bot_summary(manager, profile.alias)}


async def remove_managed_bot(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    try:
        await manager.remove_bot(alias)
    except ValueError as exc:
        _raise(400, "invalid_bot_config", str(exc))
    notify_scheduler_bot_removed(alias)
    return {"removed": True, "alias": alias}


async def remove_managed_bot_with_history(
    manager: MultiBotManager,
    alias: str,
    *,
    delete_history: bool = False,
    delete_workspace: bool = False,
) -> dict[str, Any]:
    normalized_alias = str(alias or "").strip().lower()
    if normalized_alias == str(manager.main_profile.alias or "").strip().lower():
        _raise(400, "invalid_bot_config", f"无法移除主 Bot `{normalized_alias}`")
    try:
        profile = manager.get_management_profile(alias)
    except ValueError as exc:
        _raise(404, "bot_not_found", str(exc))
    bot_id = resolve_session_bot_id(manager, alias)
    should_delete_history = bool(delete_history or delete_workspace)
    workspace_result: dict[str, Any] = {
        "workspace_path": "",
        "workspace_deleted": False,
        "workspace_missing": False,
        "errors": [],
    }
    if delete_workspace:
        resolved_workspace = _resolve_bot_delete_workspace(profile)
        _ensure_no_other_bot_workspace_overlap(manager, alias, resolved_workspace)
        _ensure_bot_delete_idle(bot_id)
        workspace_result = _delete_workspace_directory(resolved_workspace)
    history_deleted = 0
    favorite_deleted = 0
    if should_delete_history:
        chat_store = ChatStore(Path(profile.working_dir))
        favorite_deleted = ChatFavoriteStore(Path(profile.working_dir)).delete_favorites_for_bot(bot_id=bot_id, bot_alias=profile.alias)
        history_deleted = chat_store.delete_bot_history(bot_id=bot_id, bot_alias=profile.alias)
        clear_bot_sessions(bot_id, bot_alias=profile.alias)
    try:
        await manager.remove_bot(alias)
    except ValueError as exc:
        _raise(400, "invalid_bot_config", str(exc))
    notify_scheduler_bot_removed(profile.alias)
    return {
        "removed": True,
        "alias": alias,
        "history_deleted": should_delete_history,
        "history_deleted_count": history_deleted,
        "favorite_deleted_count": favorite_deleted,
        **workspace_result,
    }


async def start_managed_bot(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    await manager.start_bot(alias)
    return {"bot": build_bot_summary(manager, alias)}


async def stop_managed_bot(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    await manager.stop_bot(alias)
    return {"bot": build_bot_summary(manager, alias)}


async def archive_managed_bot(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    if _CLUSTER_RUNTIME.has_pending_tasks(bot_alias=alias):
        _raise(409, "conversation_switch_blocked", "当前 Bot 有集群任务运行中，先终止或等待完成后再归档")
    try:
        profile = await manager.archive_bot(alias)
    except ValueError as exc:
        _raise(400, "invalid_bot_config", str(exc))
    for run_id in _CLUSTER_RUNTIME.unload_bot_runs(alias):
        _CLUSTER_RUN_CONTROLS.pop(run_id, None)
    return {"bot": build_bot_summary(manager, alias, profile=profile)}


async def unarchive_managed_bot(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    try:
        await manager.unarchive_bot(alias)
    except ValueError as exc:
        _raise(400, "invalid_bot_config", str(exc))
    return {"bot": build_bot_summary(manager, alias)}


async def update_bot_cli(manager: MultiBotManager, alias: str, cli_type: str, cli_path: str) -> dict[str, Any]:
    await manager.set_bot_cli(alias, cli_type, cli_path)
    return {"bot": build_bot_summary(manager, alias)}


async def update_bot_execution_config(manager: MultiBotManager, alias: str, data: dict[str, Any]) -> dict[str, Any]:
    try:
        await manager.set_bot_execution_config(alias, data)
    except ValueError as exc:
        _raise(400, "invalid_bot_execution_config", str(exc))
    return {"bot": build_bot_summary(manager, alias)}


def sync_cluster_bot_alias(old_alias: str, new_alias: str) -> None:
    _CLUSTER_RUNTIME.rename_bot_alias(old_alias, new_alias)


async def rename_managed_bot(manager: MultiBotManager, alias: str, new_alias: str) -> dict[str, Any]:
    new_alias = str(new_alias or "").strip().lower()
    if manager.on_chat_renamed is None:
        manager.on_chat_renamed = sync_cluster_bot_alias
    with (
        reserve_chat_catalog(manager, alias, changing_owner=True),
        reserve_chat_catalog(manager, new_alias, changing_owner=True) if new_alias != alias else nullcontext(),
    ):
        # Child tasks and their slot locks are keyed by alias. No turn can delegate while
        # the catalog is held, so tasks that are still pending are the only ones to wait for.
        if _CLUSTER_RUNTIME.has_pending_tasks(bot_alias=alias):
            _raise(409, "conversation_switch_blocked", "当前 Bot 有集群任务运行中，先终止或等待完成后再改名")
        try:
            profile = await manager.rename_bot(alias, new_alias)
        except ChatRenamePending as exc:
            raise WebApiError(503, "bot_rename_pending", str(exc)) from exc
        except ValueError as exc:
            raise WebApiError(400, "invalid_bot_config", str(exc)) from exc
    return {"bot": build_bot_summary(manager, profile.alias)}


def _reset_session_for_workdir_change(session: UserSession, working_dir: str) -> None:
    next_epoch = max(0, int(getattr(session, "session_epoch", 0) or 0)) + 1
    with session._lock:
        _clear_all_native_sessions_locked(session)
        session.active_conversation_id = None
        session.history = []
        session.web_turn_overlays = []
        session.running_user_text = None
        session.running_preview_text = ""
        session.running_started_at = None
        session.running_updated_at = None
        session.stop_requested = False
        session.message_count = 0
        session.session_epoch = next_epoch
        session.working_dir = working_dir
        session.browse_dir = working_dir
    session.persist()


def _get_bot_sessions_for_workdir_change(manager: MultiBotManager, alias: str) -> list[UserSession]:
    bot_id = resolve_session_bot_id(manager, alias)
    profile = get_profile_or_raise(manager, alias)
    if not profile.remote_workspace:
        shared_user_id = chat_session_user_id()
        for item in list_web_chat_sessions(bot_id, alias, shared_user_id):
            get_web_chat_session(bot_id, alias, shared_user_id, profile.working_dir, item["id"])
    return [session for session in get_bot_sessions(alias) if session.bot_id == bot_id]


async def update_bot_workdir(
    manager: MultiBotManager,
    alias: str,
    working_dir: str,
    user_id: Optional[int] = None,
    force_reset: bool = False,
    remote_workspace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with reserve_chat_catalog(manager, alias, changing_owner=True):
        return await _update_bot_workdir(manager, alias, working_dir, user_id, force_reset, remote_workspace)


async def _update_bot_workdir(
    manager: MultiBotManager,
    alias: str,
    working_dir: str,
    user_id: int | None,
    force_reset: bool,
    remote_workspace: dict[str, Any] | None,
) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    if remote_workspace is not None:
        if not profile.remote_workspace:
            _raise(400, "not_remote_workspace", "当前智能体没有远程工作区")
        resolved_working_dir = profile.working_dir
        target_changed = remote_workspace != profile.remote_workspace
    else:
        if profile.remote_workspace:
            _raise(409, "remote_workspace_bound", "远程智能体的工作区已绑定；请提供远程工作区连接")
        resolved_working_dir = os.path.abspath(os.path.expanduser(str(working_dir or "").strip()))
        if not os.path.isdir(resolved_working_dir):
            _raise(400, "invalid_working_dir", f"工作目录不存在: {resolved_working_dir}")
        target_changed = resolved_working_dir != profile.working_dir
    target_sessions = (
        await asyncio.to_thread(_get_bot_sessions_for_workdir_change, manager, alias)
        if target_changed or force_reset else []
    )
    if target_changed:
        for target_session in target_sessions:
            service = _get_chat_history_service(target_session)
            with target_session._lock:
                is_processing = bool(target_session.is_processing)
            if is_processing:
                _raise(
                    409,
                    WORKDIR_CHANGE_BLOCKED_PROCESSING,
                    "当前仍有任务运行，请先停止任务再切换工作目录",
                    data=service.summarize_active_conversation(target_session),
                )
            if service.has_active_conversation(target_session) and not force_reset:
                summary = service.summarize_active_conversation(target_session)
                if remote_workspace is not None:
                    summary["current_working_dir"] = profile.remote_workspace["root"]
                summary["requested_working_dir"] = remote_workspace["root"] if remote_workspace is not None else resolved_working_dir
                _raise(
                    409,
                    WORKDIR_CHANGE_REQUIRES_RESET,
                    "切换工作目录会丢失当前会话，确认后重试",
                    data=summary,
                )
    session = get_session_for_alias(manager, alias, user_id) if user_id is not None else None
    if force_reset:
        for target_session in target_sessions:
            service = _get_chat_history_service(target_session)
            if service.has_active_conversation(target_session):
                service.reset_active_conversation(target_session)
    if target_changed:
        for target_session in target_sessions:
            _reset_session_for_workdir_change(target_session, resolved_working_dir)

    if remote_workspace is not None:
        await manager.set_bot_remote_workspace(alias, remote_workspace)
    else:
        await manager.set_bot_workdir(alias, resolved_working_dir, update_sessions=False)
    return {"bot": build_bot_summary(manager, alias, user_id, profile=profile, session=session)}


async def update_bot_display_name(
    manager: MultiBotManager,
    alias: str,
    display_name: Any,
    user_id: Optional[int] = None,
) -> dict[str, Any]:
    get_profile_or_raise(manager, alias)
    try:
        await manager.set_bot_display_name(alias, display_name)
    except ValueError as exc:
        _raise(400, "invalid_bot_display_name", str(exc))
    return {"bot": build_bot_summary(manager, alias, user_id)}


async def update_bot_prompt_presets(
    manager: MultiBotManager,
    alias: str,
    presets: Any,
    user_id: Optional[int] = None,
) -> dict[str, Any]:
    get_profile_or_raise(manager, alias)
    try:
        await manager.set_bot_prompt_presets(alias, presets)
    except ValueError as exc:
        _raise(400, "invalid_prompt_presets", str(exc))
    return {"bot": build_bot_summary(manager, alias, user_id)}


async def update_global_prompt_presets(
    manager: MultiBotManager,
    presets: Any,
) -> dict[str, Any]:
    try:
        normalized = app_settings.update_global_prompt_presets(presets, manager.app_settings_file)
    except ValueError as exc:
        _raise(400, "invalid_prompt_presets", str(exc))
    return {"global_prompt_presets": normalized}


def get_processing_sessions(alias: str) -> list[dict[str, Any]]:
    items = []
    with sessions_lock:
        for (bot_id, user_id, _scope), session in sessions.items():
            if session.bot_alias != alias:
                continue
            if not session.is_processing:
                continue
            items.append(
                {
                    "bot_id": bot_id,
                    "user_id": user_id,
                    "agent_id": session.agent_id,
                    **({"session_id": session.web_session_id} if session.web_session_id else {}),
                    "working_dir": session.working_dir,
                    "message_count": session.message_count,
                }
            )
    return items
