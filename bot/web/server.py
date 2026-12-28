"""aiohttp Web API 服务器。"""

from __future__ import annotations

import asyncio
import base64
import copy
import functools
import getpass
import ipaddress
import json
import logging
import mimetypes
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlparse

from aiohttp.client_exceptions import ClientConnectionResetError
from aiohttp.http import WSCloseCode, WSMsgType
from aiohttp import web

from bot import config
from bot.agent_providers.catalog import MANAGED_CLI_TYPES
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.permissions import BenchmarkPermissions
from bot.cluster.config import TIER_EDITOR_HEADER
from bot.chat_identity import chat_session_user_id
from bot.codex_usage import close_codex_usage_service_sync, get_codex_usage_service
from bot.cost_stats import close_cost_stats_service_sync, get_cost_stats_service
from bot.config import (
    ALLOWED_USER_IDS,
    CHAT_COMPLETION_NOTIFY_ENABLED,
    PUSHPLUS_API_URL,
    PUSHPLUS_CHANNEL,
    PUSHPLUS_ENABLED,
    PUSHPLUS_PREVIEW_CHARS,
    PUSHPLUS_TEMPLATE,
    PUSHPLUS_TIMEOUT_SECONDS,
    PUSHPLUS_TOKEN,
    PUSHPLUS_TOPIC,
    TCB_HUB_FRPC_AUTOSTART,
    TCB_HUB_FRPC_PATH,
    TCB_HUB_FRPS_PORT,
    TCB_HUB_FRPS_TOKEN,
    TCB_HUB_NODE_TOKEN,
    TCB_NODE_ID,
    WEB_BASE_PATH,
    WEB_ALLOWED_ORIGINS,
    WEB_DEFAULT_USER_ID,
    WEB_FIXED_PUBLIC_FORWARD_ENABLED,
    WEB_FIXED_PUBLIC_FORWARD_URL,
    WEB_HOST,
    WEB_PORT,
    WEB_PUBLIC_URL,
    WEB_TERMINAL_SHELL_PATH,
    WEB_TUNNEL_AUTOSTART,
    WEB_TUNNEL_CLOUDFLARED_PATH,
    WEB_TUNNEL_MODE,
    WEB_TUNNEL_STATE_FILE,
    request_restart,
)
from bot.codex_server.voice import (
    VoiceError,
    VOICE_PROTOCOL_VERSION,
    voice_leases,
    validate_message,
)
from bot.codex_server.client import CodexServerError
from bot.debug.service import DebugService
from bot.language_server import (
    DocumentRequestSuperseded,
    ExternalSourceRegistry,
    LanguageDocumentLimitError,
    LanguageServerCatalog,
    LanguageServerInstallError,
    LanguageServerInstaller,
    LanguageServerRuntimeManager,
    LanguageServerUnavailableError,
    describe_clangd_configuration,
)
from bot.language_server.code_intelligence import code_intelligence_result, normalize_code_intelligence_kind
from bot.language_server.python_ast_navigation import resolve_code_navigation
from bot.manager import MultiBotManager
from bot.models import session_persistence_diagnostics
from bot.platform.runtime import get_default_shell
from bot.remote_workspace.transport import RemoteWorkspaceError
from bot.runtime_paths import (
    get_announcements_content_path,
    get_announcements_reads_path,
    get_auth_accounts_dir,
    get_auth_register_codes_path,
    get_auth_secret_path,
    get_lan_chat_config_path,
    get_lan_chat_messages_path,
    get_permissions_root,
    get_tunnel_state_path,
)
from bot.session_store import close_session_store, session_store_diagnostics
from bot.updater import list_offline_update_packages
from bot.update_service import get_update_service, UpdateServiceError, ACTIVE_PHASES
from bot.update_state import UpdateConflict
from .activity_service import read_activity
from .announcement_store import AnnouncementStore
from .chat_read_store import ChatReadStore
from .current_bot_store import CurrentBotStore
from .theme_store import ThemeStore
from .trace_compaction import compact_trace_event
from .async_chat_store import ChatStoreOverloadedError, chat_store_executor_diagnostics, run_chat_store_io
from .cli_error_stats import collect_cli_error_stats
from .file_downloads import DownloadFileResponse, content_disposition
from .translation_failures import get_translation_failure_log
from .diagnostics import diag_enabled, diag_log_event, diag_log_slow, diag_loop_lag_ms
from .runtime_diagnostics import EventLoopStallWatchdog, LoopLagTracker, RuntimeDiagnosticsRegistry
from .env_service import EnvConfigService, EnvValidationError
from bot.weixin.onboarding import WeixinOnboardingError, WeixinOnboardingService
from .exposure_service import WebExposureService
from .fixed_forward_service import FixedForwardService
from .inline_completion_config import InlineCompletionConfigError, InlineCompletionConfigStore
from .inline_completion_service import InlineCompletionService, InlineCompletionServiceError
from .translation_service import get_translation_service
from .lan_chat_service import LanChatService
from . import chat_targets
from .chat_queue import (
    ChatQueueDispatcher,
    cancel_queued_chat_message,
    compose_queued_message,
    enqueue_chat_message,
    install_chat_queue_dispatcher,
    retry_queued_chat_message,
    uninstall_chat_queue_dispatcher,
)
from .chat_sync_events import clear_chat_sync_publisher, set_chat_sync_publisher
from .notification_service import NOTIFICATION_FEATURE_CHAT_SYNC, ChatNotificationService
from .os_open_service import DesktopOpenError, open_directory_in_desktop
from .pushplus_client import PushPlusClient
from .auth_store import (
    AuthStoreError,
    CAP_ADMIN_OPS,
    CAP_CHAT_SEND,
    CAP_DEBUG_EXEC,
    CAP_GIT_OPS,
    CAP_INLINE_COMPLETION,
    CAP_CREATE_WORKDIR_DIRECTORY,
    CAP_MANAGE_BOTS,
    CAP_MANAGE_REGISTER_CODES,
    CAP_MUTATE_BROWSE_STATE,
    CAP_READ_FILE_CONTENT,
    CAP_RUN_PLUGINS,
    CAP_RUN_UNSAFE_CLI,
    CAP_TERMINAL_EXEC,
    CAP_VIEW_BOTS,
    CAP_VIEW_BOT_STATUS,
    CAP_VIEW_CHAT_HISTORY,
    CAP_VIEW_CHAT_TRACE,
    CAP_VIEW_FILE_TREE,
    CAP_VIEW_PLUGINS,
    CAP_WRITE_FILES,
    GUEST_CAPABILITIES,
    LOCAL_ADMIN_CAPABILITIES,
    MEMBER_CAPABILITIES,
    ROLE_ADMIN,
    ROLE_GUEST,
    WebAuthSession,
    WebAuthStore,
)
from .permission_store import BotPermissionStore
from .terminal_manager import (
    TERMINAL_CLIENT_EOF,
    TerminalDelivery,
    TerminalLaunchError,
    TerminalNotRunningError,
    TerminalSessionManager,
    encode_terminal_ws_v2,
)
from .tunnel_service import TunnelService
from .html_preview_service import HtmlPreviewStore
from .storage_migration_api import StorageMigrationApi, StorageMigrationApiError
from .benchmark_host import BenchmarkHost

_RUNTIME_ENV_BINDINGS = (
    "ALLOWED_USER_IDS",
    "CHAT_COMPLETION_NOTIFY_ENABLED",
    "PUSHPLUS_API_URL",
    "PUSHPLUS_CHANNEL",
    "PUSHPLUS_ENABLED",
    "PUSHPLUS_PREVIEW_CHARS",
    "PUSHPLUS_TEMPLATE",
    "PUSHPLUS_TIMEOUT_SECONDS",
    "PUSHPLUS_TOKEN",
    "PUSHPLUS_TOPIC",
    "WEB_ALLOWED_ORIGINS",
    "WEB_DEFAULT_USER_ID",
    "WEB_FIXED_PUBLIC_FORWARD_URL",
    "WEB_PUBLIC_URL",
)

from .routes import (
    admin_routes,
    agent_provider_routes,
    announcement_routes,
    auth_routes,
    benchmark_routes,
    bot_settings_routes,
    chat_read_routes,
    chat_routes,
    cluster_routes,
    codex_usage_routes,
    cost_stats_routes,
    debug_routes,
    files_routes,
    html_preview_routes,
    git_routes,
    github_routes,
    lan_chat_routes,
    plugin_market_routes,
    plugin_routes,
    terminal_routes,
    remote_routes,
    schedule_routes,
    translation_routes,
    theme_routes,
)
from .plugin_market_api_service import (
    get_active_plugin_market_operation,
    get_plugin_market,
    get_plugin_market_operation,
    require_plugin_package_upload,
    start_plugin_market_operation,
    upload_plugin_market_package,
)
from .api_service import (
    AuthContext,
    _require_capability,
    WebApiError,
    get_chat_session_for_alias,
    add_managed_bot,
    archive_managed_bot,
    build_bot_summary,
    change_working_directory,
    create_conversation,
    archive_conversation,
    delete_all_conversations_async,
    delete_conversation,
    delete_favorite_answer,
    delete_named_chat_session,
    resolve_cluster_child_view,
    execute_plan,
    create_directory,
    create_workdir_directory,
    create_text_file,
    compress_directory,
    copy_path,
    delete_path,
    dispose_plugin_view,
    execute_shell_command,
    export_conversation,
    get_plugin_artifact,
    get_plugin_view_window,
    install_plugin_runtime,
    invoke_plugin_action,
    install_plugin,
    install_plugins_from_path,
    uninstall_plugin,
    get_directory_listing,
    get_file_metadata,
    get_file_browser_directory,
    get_history,
    get_history_delta,
    get_history_trace,
    get_history_trace_event,
    get_overview,
    get_codex_server_voice_session,
    open_codex_server_voice_runtime,
    get_cluster_task_status,
    get_terminal_actions_config,
    get_cli_params_payload,
    get_cluster_status,
    get_processing_sessions,
    get_working_directory,
    kill_user_process,
    retry_user_input_translation,
    skip_user_input_translation,
    list_bots,
    list_archived_bots,
    list_agents,
    list_conversations,
    list_favorite_answers,
    search_bot_conversations,
    list_installable_plugins,
    list_plugins,
    open_plugin_view,
    read_file_content,
    rename_path,
    move_path,
    normalize_stream_protocol_version,
    remove_managed_bot,
    remove_managed_bot_with_history,
    reset_user_session,
    reset_cli_params,
    resolve_terminal_action_for_bot,
    run_chat,
    steer_chat,
    handle_cluster_mcp_tool,
    render_plugin_view,
    resolve_plugin_file_target,
    reveal_directory_tree,
    save_chat_attachment_from_chunks,
    save_uploaded_file_from_chunks,
    save_terminal_actions_config_for_bot,
    start_managed_bot,
    stop_managed_bot,
    unarchive_managed_bot,
    stream_update_download,
    stream_chat,
    select_conversation,
    delete_chat_attachment,
    get_chat_attachment_image,
    update_cli_params,
    update_deepseek_selection,
    update_opencode_selection,
    update_provider_selection,
    update_cluster_config,
    update_bot_cli,
    update_bot_execution_config,
    update_global_prompt_presets,
    update_bot_display_name,
    update_bot_prompt_presets,
    update_plugin,
    upsert_favorite_answer,
    rename_managed_bot,
    update_bot_workdir,
    sync_cluster_bot_alias,
    write_file_content,
    prepare_cluster_setup,
    verify_cluster_mcp_request,
)
from bot.migrations.runner import migration_diagnostics
from .api_common import ensure_bot_rename_ready, web_api_error_from_remote
from .git_backend import resolve_git_backend
from .frontend_rebuild import FrontendRebuildError, FrontendRebuildService
from .git_operations import GIT_OPERATION_KINDS, GIT_OPERATION_NOTICES, GIT_SYNC_OPERATIONS, GitOperationRegistry
from .github_service import get_github_service
from .git_service import git_service_diagnostics
from .workspace_search_service import (
    build_file_outline,
    quick_open_files,
    search_workspace_text,
    workspace_search_diagnostics,
)

logger = logging.getLogger(__name__)
DEFAULT_TERMINAL_OWNER_ID = "default"
# 给浏览器留出响应落地时间，避免服务重启过快导致前端请求悬挂。
RESTART_RESPONSE_DELAY_SECONDS = 1.0
# Automatic update checks run at startup and then at this interval.
UPDATE_AUTO_CHECK_INTERVAL_SECONDS = 6 * 3600
_LOOP_LAG_WATCH_INTERVAL_SECONDS = 1.0
_TUNNEL_STATUS_REFRESH_TIMEOUT = 1.0
_LANGUAGE_SERVER_PROVIDER_LABELS = {
    "pyright": "Python",
    "typescript": "TypeScript / JavaScript",
    "clangd": "C / C++",
}
_LANGUAGE_SERVER_RUNTIME_STATES = frozenset(
    {"starting", "indexing", "restarting", "degraded", "ready", "error", "stopped"}
)


def _language_server_runtime_message(provider_label: str, state: str) -> str:
    return {
        "starting": f"正在启动 {provider_label} 语言服务",
        "indexing": f"{provider_label} 语言服务正在索引工作区",
        "restarting": f"{provider_label} 语言服务正在重启",
        "degraded": f"{provider_label} 语言服务已降级，请手动重启",
        "ready": f"{provider_label} 语言服务已就绪",
        "error": f"{provider_label} 语言服务启动失败",
        "stopped": f"{provider_label} 语言服务已停止",
    }.get(state, "")


def _safe_language_server_runtime_state(value: object, *, default: str = "") -> str:
    """Return only the lifecycle vocabulary that is safe to render in Web API responses."""

    if not isinstance(value, str):
        return default
    state = value.strip().lower()
    return state if state in _LANGUAGE_SERVER_RUNTIME_STATES else default


def _safe_nonnegative_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _safe_language_server_count_map(value: object, allowed_keys: frozenset[str]) -> dict[str, int]:
    if not isinstance(value, Mapping):
        return {}
    return {
        key: _safe_nonnegative_int(value[key])
        for key in allowed_keys
        if key in value
    }


def _safe_language_server_diagnostics_summary(value: object) -> dict[str, object]:
    """Project LSP diagnostics to operational counters safe for browser delivery.

    Runtime diagnostics deliberately retain stderr and error tails for local
    troubleshooting.  They can include source text or absolute paths, so Web
    responses must use an allow-list instead of copying that structure.
    """

    diagnostics = value if isinstance(value, Mapping) else {}
    summary: dict[str, object] = {
        "enabled": bool(diagnostics.get("enabled")) if isinstance(diagnostics.get("enabled"), bool) else False,
        "runtime_count": _safe_nonnegative_int(diagnostics.get("runtime_count")),
        "starting_count": _safe_nonnegative_int(diagnostics.get("starting_count")),
        "restarting_count": _safe_nonnegative_int(diagnostics.get("restarting_count")),
        "degraded_count": _safe_nonnegative_int(diagnostics.get("degraded_count")),
        "restart_pending_count": _safe_nonnegative_int(diagnostics.get("restart_pending_count")),
        "process_count": _safe_nonnegative_int(diagnostics.get("process_count")),
        "active_request_count": _safe_nonnegative_int(diagnostics.get("active_request_count")),
        "active_operation_count": _safe_nonnegative_int(diagnostics.get("active_operation_count")),
        "pending_count": _safe_nonnegative_int(diagnostics.get("pending_count")),
        "open_document_count": _safe_nonnegative_int(diagnostics.get("open_document_count")),
        "restart_count": _safe_nonnegative_int(diagnostics.get("restart_count")),
        "crash_count": _safe_nonnegative_int(diagnostics.get("crash_count")),
        "provider_counts": _safe_language_server_count_map(
            diagnostics.get("provider_counts"),
            frozenset(_LANGUAGE_SERVER_PROVIDER_LABELS),
        ),
        "state_counts": _safe_language_server_count_map(
            diagnostics.get("state_counts"),
            _LANGUAGE_SERVER_RUNTIME_STATES,
        ),
    }
    document_store = diagnostics.get("document_store")
    if isinstance(document_store, Mapping):
        summary["document_store"] = {
            "runtime_count": _safe_nonnegative_int(document_store.get("runtime_count")),
            "document_count": _safe_nonnegative_int(document_store.get("document_count")),
        }
    return summary


_CLIENT_DISCONNECT_ERRORS = (
    ClientConnectionResetError,
    ConnectionResetError,
    BrokenPipeError,
)
_PUBLIC_RUNTIME_ENV_SCRIPT_RE = re.compile(
    r"<script\b[^>]*>\s*window\.__TCB_PUBLIC_ENV__\s*=\s*.*?;\s*</script>",
    re.IGNORECASE | re.DOTALL,
)
_HEAD_TAG_RE = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
# Vite names emitted files `<name>-<8-character hash>.<ext>`; only files the build
# manifest references are trusted to carry such a hash (pdf.js cmaps look alike).
_VITE_FINGERPRINTED_ASSET_RE = re.compile(r"^assets/(?:[^/]+/)*[^/]+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")
STATIC_IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
# Unhashed but rarely changing assets: theme art, tutorial shots, the soundfont and
# the pdf.js data files whose names never change between pdf.js versions.
STATIC_SHARED_CACHE_CONTROL = "public, max-age=86400, stale-while-revalidate=604800"
STATIC_REVALIDATE_CACHE_CONTROL = "no-cache"
_STATIC_SHARED_CACHE_PREFIXES = (
    "assets/theme-illustrations/",
    "assets/tutorial/",
    "assets/soundfonts/",
    "assets/pdfjs/cmaps/",
    "assets/pdfjs/standard_fonts/",
    "assets/pdfjs/iccs/",
)
# Types the platform MIME table may not know (Python's table lacks them on some hosts).
_STATIC_CONTENT_TYPE_FALLBACKS = {
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".mjs": "text/javascript",
    ".wasm": "application/wasm",
}


def _static_asset_cache_control(asset_path: str, immutable_assets: frozenset[str]) -> str:
    if asset_path in immutable_assets:
        return STATIC_IMMUTABLE_CACHE_CONTROL
    if asset_path.startswith(_STATIC_SHARED_CACHE_PREFIXES):
        return STATIC_SHARED_CACHE_CONTROL
    # Everything else (logos, pdf.js wasm that must match the hashed worker) is
    # revalidated with the ETag / Last-Modified aiohttp already sends.
    return STATIC_REVALIDATE_CACHE_CONTROL
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_default_auth_store() -> WebAuthStore:
    return WebAuthStore(
        users_path=get_auth_accounts_dir(),
        register_codes_path=get_auth_register_codes_path(),
        secret_path=get_auth_secret_path(),
    )


def _build_default_permission_store() -> BotPermissionStore:
    return BotPermissionStore(get_permissions_root(), legacy_path=_REPO_ROOT / ".web_permissions.json")


def _rename_web_bot_permissions(old_alias: str, new_alias: str) -> None:
    # Both rewrites are idempotent, so a retried rename intent may repeat them.
    _BOT_PERMISSION_STORE.rename_bot(old_alias, new_alias)
    _WEB_AUTH_STORE.rename_register_code_bot(old_alias, new_alias)


def _build_default_announcement_store() -> AnnouncementStore:
    return AnnouncementStore(get_announcements_content_path(), reads_path=get_announcements_reads_path())


def _resolve_tunnel_state_file() -> Path:
    raw_value = str(WEB_TUNNEL_STATE_FILE or "").strip()
    if raw_value:
        raw_path = Path(raw_value).expanduser()
        if raw_path.is_absolute():
            return raw_path
    return get_tunnel_state_path()


_WEB_AUTH_STORE = _build_default_auth_store()
_BOT_PERMISSION_STORE = _build_default_permission_store()
_ANNOUNCEMENT_STORE = _build_default_announcement_store()


def _json(data: dict[str, Any], status: int = 200) -> web.Response:
    response = web.json_response(data, status=status, dumps=lambda obj: json.dumps(obj, ensure_ascii=False))
    response.enable_compression()
    return response


def _serialize_file_version_fields(data: dict[str, Any]) -> dict[str, Any]:
    if "last_modified_ns" not in data:
        return data
    return {
        **data,
        "last_modified_ns": str(data["last_modified_ns"]),
    }


def _error_response(exc: WebApiError) -> web.Response:
    return _json(
        {
            "ok": False,
            "error": {
                "code": exc.code,
                "message": exc.message,
                "data": exc.data,
            },
        },
        status=exc.status,
    )


def _auth_error(exc: AuthStoreError) -> WebApiError:
    return WebApiError(exc.status, exc.code, exc.message, exc.data)


AUTH_SESSION_COOKIE_NAME = "tcb_web_session"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
AUTH_TOKEN_SOURCE_AUTHORIZATION = "authorization"
AUTH_TOKEN_SOURCE_X_API_TOKEN = "x-api-token"
AUTH_TOKEN_SOURCE_QUERY = "query"
AUTH_TOKEN_SOURCE_COOKIE = "cookie"
AUTH_TOKEN_SOURCE_NONE = "none"


@dataclass(frozen=True)
class AuthToken:
    token: str
    source: str = AUTH_TOKEN_SOURCE_NONE


def _extract_auth_token_info(request: web.Request) -> AuthToken:
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return AuthToken(auth_header[7:].strip(), AUTH_TOKEN_SOURCE_AUTHORIZATION)
    x_api_token = request.headers.get("X-API-Token", "").strip()
    if x_api_token:
        return AuthToken(x_api_token, AUTH_TOKEN_SOURCE_X_API_TOKEN)
    query_token = request.query.get("token", "").strip()
    if query_token:
        return AuthToken(query_token, AUTH_TOKEN_SOURCE_QUERY)
    cookie_token = request.cookies.get(AUTH_SESSION_COOKIE_NAME, "").strip()
    if cookie_token:
        return AuthToken(cookie_token, AUTH_TOKEN_SOURCE_COOKIE)
    return AuthToken("", AUTH_TOKEN_SOURCE_NONE)


def _extract_auth_token(request: web.Request) -> str:
    return _extract_auth_token_info(request).token


def _is_loopback_value(value: object) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    if text.startswith("[") and "]" in text:
        text = text[1:text.index("]")]
    if ":" in text and text.count(":") == 1:
        host, _, port = text.partition(":")
        if port.isdigit():
            text = host
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return text.lower() == "localhost"


_FORWARDED_CLIENT_IP_HEADER_NAMES = (
    "Forwarded",
    "X-Forwarded-For",
    "X-Real-IP",
    "CF-Connecting-IP",
    "True-Client-IP",
)


def _has_forwarded_client_headers(request: web.Request) -> bool:
    return any(str(request.headers.get(name, "")).strip() for name in _FORWARDED_CLIENT_IP_HEADER_NAMES)


def _request_targets_non_loopback_host(request: web.Request) -> bool:
    host = str(request.headers.get("Host", "")).strip()
    return bool(host) and not _is_loopback_value(host)


def _is_loopback_request(request: web.Request) -> bool:
    if _has_forwarded_client_headers(request):
        return False
    if _request_targets_non_loopback_host(request):
        return False
    if _is_loopback_value(request.remote):
        return True
    transport = request.transport
    if transport is None:
        return False
    peername = transport.get_extra_info("peername")
    if isinstance(peername, tuple) and peername:
        return _is_loopback_value(peername[0])
    return _is_loopback_value(peername)


def _serialize_auth_context(auth: AuthContext, *, token: str = "", current_bot_alias: str = "") -> dict[str, Any]:
    payload = {
        "user_id": auth.user_id,
        "account_id": auth.account_id,
        "username": auth.username,
        "role": auth.role,
        "capabilities": sorted(auth.capabilities),
        "current_bot_alias": current_bot_alias,
        "current_path": "",
        "is_logged_in": True,
        "allowed_user_ids": ALLOWED_USER_IDS,
        "is_local_admin": auth.is_local_admin,
        "allowed_bots": ["*"] if auth.is_local_admin else sorted(auth.allowed_bot_aliases),
        "owned_bots": ["*"] if auth.is_local_admin else sorted(auth.owned_bot_aliases),
    }
    if token:
        payload["token"] = token
    return payload


def _configured_public_web_base_path(base_path: str) -> str:
    normalized_base_path = str(base_path or "").strip().rstrip("/")
    if not normalized_base_path:
        return ""

    public_urls = []
    if WEB_FIXED_PUBLIC_FORWARD_ENABLED:
        public_urls.append(WEB_FIXED_PUBLIC_FORWARD_URL)
    public_urls.append(WEB_PUBLIC_URL)
    for public_url in public_urls:
        parsed = urlparse(str(public_url or "").strip())
        public_path = str(parsed.path or "").strip().rstrip("/")
        if parsed.netloc and public_path and (
            public_path == normalized_base_path or public_path.endswith(normalized_base_path)
        ):
            return public_path
    return normalized_base_path


def _request_public_web_base_path(request: web.Request, base_path: str) -> str:
    normalized_base_path = str(base_path or "").strip().rstrip("/")
    public_path = _configured_public_web_base_path(normalized_base_path)
    if not public_path or public_path == normalized_base_path:
        return normalized_base_path

    request_path = str(request.path or "").rstrip("/")
    if request_path == public_path or request_path.startswith(f"{public_path}/"):
        return public_path
    forwarded_prefix = str(request.headers.get("X-Forwarded-Prefix") or "").split(",", 1)[0].strip().rstrip("/")
    if forwarded_prefix and (
        public_path == forwarded_prefix or public_path.startswith(f"{forwarded_prefix}/")
    ):
        return public_path
    forwarded_node_id = str(request.headers.get("X-TCB-Node-ID") or "").strip()
    if (
        WEB_FIXED_PUBLIC_FORWARD_ENABLED
        and forwarded_node_id
        and forwarded_node_id == TCB_NODE_ID
        and normalized_base_path == f"/node/{forwarded_node_id}"
    ):
        return public_path
    request_hosts = {
        str(request.headers.get(header_name) or "").split(",", 1)[0].strip().lower()
        for header_name in ("X-Forwarded-Host", "X-Original-Host", "Host")
    }
    public_hosts = {
        parsed.netloc.lower()
        for parsed in (
            urlparse(str(public_url or "").strip())
            for public_url in (
                WEB_FIXED_PUBLIC_FORWARD_URL if WEB_FIXED_PUBLIC_FORWARD_ENABLED else "",
                WEB_PUBLIC_URL,
            )
            if str(public_url or "").strip()
        )
        if parsed.netloc
    }
    if public_hosts.intersection(request_hosts):
        return public_path
    return normalized_base_path


def _auth_cookie_path(request: web.Request | None = None) -> str:
    base_path = str(WEB_BASE_PATH or "").strip()
    if not base_path or base_path == "/":
        return "/"
    if request is not None:
        base_path = _request_public_web_base_path(request, base_path)
    return "/" + base_path.strip("/")


def _request_is_secure(request: web.Request) -> bool:
    if request.secure:
        return True
    forwarded_proto = str(request.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
    return forwarded_proto == "https"


def _set_auth_cookie(request: web.Request, response: web.Response, token: str, *, remember: bool = False) -> None:
    kwargs: dict[str, Any] = {
        "path": _auth_cookie_path(request),
        "httponly": True,
        "samesite": "Strict",
        "secure": _request_is_secure(request),
    }
    if remember:
        kwargs["max_age"] = 60 * 60 * 24 * 30
    response.set_cookie(AUTH_SESSION_COOKIE_NAME, token, **kwargs)


def _clear_auth_cookie(request: web.Request, response: web.Response) -> None:
    response.del_cookie(AUTH_SESSION_COOKIE_NAME, path=_auth_cookie_path(request))


def _session_user_id_for_account(account_id: str, session_user_id: int | None = None) -> int:
    if str(account_id or "").strip() == "local-admin":
        return WEB_DEFAULT_USER_ID
    if isinstance(session_user_id, int) and session_user_id > 0:
        return session_user_id
    seed = zlib.adler32(str(account_id or "web-account").encode("utf-8"))
    return 1_000_000 + int(seed)


def _same_origin_host(origin: str, host: str) -> bool:
    parsed = urlparse(origin)
    origin_host = parsed.netloc or parsed.path
    return bool(origin_host) and origin_host.lower() == str(host or "").strip().lower()


def _forwarded_request_origin(request: web.Request) -> str:
    host = str(
        request.headers.get("X-Forwarded-Host")
        or request.headers.get("X-Original-Host")
        or ""
    ).split(",", 1)[0].strip()
    if not host:
        return ""
    proto = str(
        request.headers.get("X-Forwarded-Proto")
        or request.headers.get("X-Forwarded-Scheme")
        or ""
    ).split(",", 1)[0].strip() or "http"
    return _normalize_origin(f"{proto}://{host}")


def _is_request_origin_allowed(request: web.Request) -> bool:
    origin = str(request.headers.get("Origin") or "").strip()
    if not origin:
        return True
    normalized_allowed = {
        _normalize_origin(item)
        for item in chain(
            WEB_ALLOWED_ORIGINS,
            (_origin_only(WEB_PUBLIC_URL), _origin_only(WEB_FIXED_PUBLIC_FORWARD_URL)),
        )
        if str(item or "").strip()
    }
    normalized_origin = _normalize_origin(origin)
    if "*" in normalized_allowed or normalized_origin in normalized_allowed:
        return True
    return (
        _same_origin_host(origin, request.headers.get("Host", ""))
        or normalized_origin == _forwarded_request_origin(request)
    )


def _cookie_auth_requires_origin(request: web.Request, token_info: AuthToken) -> bool:
    return token_info.source == AUTH_TOKEN_SOURCE_COOKIE and request.method.upper() in UNSAFE_METHODS


def _is_cookie_write_origin_allowed(request: web.Request) -> bool:
    if not str(request.headers.get("Origin") or "").strip():
        return False
    return _is_request_origin_allowed(request)


def _require_auth_cookie_issue_origin(request: web.Request) -> None:
    if str(request.headers.get("Origin") or "").strip() and not _is_request_origin_allowed(request):
        raise WebApiError(403, "csrf_origin_rejected", "请求来源不被允许")


def _is_loopback_auto_auth_allowed(request: web.Request) -> bool:
    return _is_loopback_request(request) and _is_request_origin_allowed(request)


def _iter_field_chunks(field, *, chunk_size: int = 64 * 1024):
    async def iterator():
        while True:
            chunk = await field.read_chunk(size=chunk_size)
            if not chunk:
                break
            yield chunk

    return iterator()

def _auth_context_for_session(session: WebAuthSession, *, active_aliases: set[str] | None = None) -> AuthContext:
    auth = AuthContext(
        user_id=_session_user_id_for_account(session.account.account_id, session.account.session_user_id),
        token_used=True,
        account_id=session.account.account_id,
        username=session.account.username,
        role=session.account.role,
        capabilities=set(session.capabilities),
        allowed_bot_aliases=_BOT_PERMISSION_STORE.allowed_bots_for_account(session.account.account_id),
        owned_bot_aliases=_BOT_PERMISSION_STORE.owned_bot_aliases(session.account.account_id),
        is_local_admin=session.account.account_id == "local-admin" or session.account.role == ROLE_ADMIN,
    )
    if active_aliases is not None:
        auth.allowed_bot_aliases &= active_aliases
        auth.owned_bot_aliases &= active_aliases
    return auth


def _parse_optional_int(value: object, *, field_name: str) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise WebApiError(400, "invalid_request", f"{field_name} 必须是整数") from exc


def _parse_optional_bool(value: object, *, field_name: str, default: bool = False) -> bool:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
        raise WebApiError(400, "invalid_request", f"{field_name} 必须是布尔值")
    if isinstance(value, (int, float)) and value in {0, 1}:
        return bool(value)
    raise WebApiError(400, "invalid_request", f"{field_name} 必须是布尔值")


def _normalize_origin(origin: str) -> str:
    return origin.rstrip("/")


def _origin_only(value: str) -> str:
    parsed = urlparse(str(value or "").strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    return str(value or "").strip().rstrip("/")


def _format_sse(event_type: str, data: dict[str, Any]) -> bytes:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event_type}\ndata: {payload}\n\n".encode("utf-8")


def _sse_headers() -> dict[str, str]:
    return {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store, no-cache, must-revalidate, no-transform",
        "Pragma": "no-cache",
        "Expires": "0",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }


# A chat stream viewer whose socket falls this far behind is no longer served: its
# buffer is dropped and the response ends, and the browser recovers by polling.
SSE_OUTBOX_MAX_BYTES = 8 * 1024 * 1024
SSE_OUTBOX_MAX_EVENTS = 4096
# Silence longer than this gets an SSE comment so proxies and tunnels keep the stream open.
SSE_KEEPALIVE_INTERVAL_SECONDS = 15.0
# After the turn ends (or the viewer was dropped), a write that is still stuck on a dead
# connection gets this long before the transport is aborted.
SSE_WRITER_GRACE_SECONDS = 30.0
_SSE_KEEPALIVE_FRAME = b": ping\n\n"
# A status event made only of these keys is a snapshot (elapsed time, preview, context
# usage); an unwritten one may be replaced by a newer snapshot of the same shape.
_SSE_STATUS_SNAPSHOT_KEYS = frozenset({
    "type", "turn_id", "assistant_message_id", "elapsed_seconds",
    "preview_text", "replace_text", "context_usage", "session_id",
})


def _sse_status_coalesce_key(event: dict[str, Any]) -> tuple[Any, ...] | None:
    if event.get("type") != "status" or not set(event) <= _SSE_STATUS_SNAPSHOT_KEYS:
        return None
    return (event.get("turn_id"), event.get("assistant_message_id"), event.get("session_id"), frozenset(event))


class _SseOutbox:
    """Unwritten SSE frames of one chat stream viewer.

    The turn appends without waiting for the socket; the handler writes whatever is
    pending. Only a pending snapshot status can be replaced (by a newer one of the same
    shape, which is then appended at the end); every other frame keeps its order.
    """

    def __init__(self, *, max_bytes: int, max_events: int) -> None:
        self._max_bytes = max(1, int(max_bytes))
        self._max_events = max(1, int(max_events))
        self._entries: list[list[Any]] = []
        self._status_entry: list[Any] | None = None
        self._bytes = 0
        self._count = 0
        self._wakeup = asyncio.Event()
        self.closed = False
        self.overflowed = False
        self.coalesced_count = 0

    @property
    def has_frames(self) -> bool:
        return self._count > 0

    @property
    def pending_bytes(self) -> int:
        return self._bytes

    def put(self, frame: bytes, *, coalesce_key: tuple[Any, ...] | None = None, is_status: bool = False) -> bool:
        """Queue one frame; False means the viewer fell too far behind and was dropped."""
        if self.overflowed or self.closed:
            return False
        previous = self._status_entry
        if coalesce_key is not None and previous is not None and previous[1] == coalesce_key:
            self._bytes -= len(previous[0])
            self._count -= 1
            previous[0] = None
            self.coalesced_count += 1
        entry = [frame, coalesce_key]
        self._entries.append(entry)
        self._bytes += len(frame)
        self._count += 1
        if is_status:
            # A status that is not a snapshot ends the run that a later snapshot may replace.
            self._status_entry = entry if coalesce_key is not None else None
        if self._bytes > self._max_bytes or self._count > self._max_events:
            self.overflowed = True
            self.discard()
        self._wakeup.set()
        return not self.overflowed

    def take(self) -> bytes:
        frames = b"".join(entry[0] for entry in self._entries if entry[0] is not None)
        self.discard()
        return frames

    def discard(self) -> None:
        self._entries = []
        self._status_entry = None
        self._bytes = 0
        self._count = 0

    def close(self) -> None:
        self.closed = True
        self._wakeup.set()

    async def wait(self, timeout: float) -> None:
        """Return when a frame is pending, the producer finished, or after ``timeout``."""
        if self._count or self.closed or self.overflowed:
            return
        self._wakeup.clear()
        try:
            await asyncio.wait_for(self._wakeup.wait(), timeout=max(0.0, timeout))
        except asyncio.TimeoutError:
            pass


def _abort_request_transport(request: web.Request) -> None:
    transport = request.transport
    if transport is None:
        return
    abort = getattr(transport, "abort", None)
    try:
        if callable(abort):
            abort()
        else:
            transport.close()
    except Exception:  # pragma: no cover - the connection is already gone
        logger.debug("关闭 Web SSE 连接失败", exc_info=True)


def _get_total_memory_bytes() -> int | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            memory_status = _MemoryStatusEx()
            memory_status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory_status)):
                return int(memory_status.ullTotalPhys)

        if hasattr(os, "sysconf"):
            page_size = os.sysconf("SC_PAGE_SIZE")
            page_count = os.sysconf("SC_PHYS_PAGES")
            if isinstance(page_size, int) and isinstance(page_count, int) and page_size > 0 and page_count > 0:
                return int(page_size * page_count)
    except (AttributeError, OSError, TypeError, ValueError):
        return None

    return None


def _format_memory_label(total_memory_bytes: int | None) -> str:
    if not total_memory_bytes or total_memory_bytes <= 0:
        return "内存未知"

    total_gb = total_memory_bytes / (1024 ** 3)
    rounded = round(total_gb, 1)
    if abs(rounded - round(rounded)) < 0.05:
        return f"{int(round(rounded))} GB 内存"
    return f"{rounded:.1f} GB 内存"


def _build_public_host_info() -> dict[str, str]:
    username = (
        str(os.environ.get("USERNAME") or "").strip()
        or str(os.environ.get("USER") or "").strip()
    )
    if not username:
        try:
            username = getpass.getuser().strip()
        except Exception:
            username = ""

    system = str(platform.system() or "").strip() or "未知系统"
    release = str(platform.release() or "").strip()
    # Older Python 3.10 builds can map Windows 11's 10.0 kernel to release "10".
    if system == "Windows" and release == "10":
        try:
            windows_version = sys.getwindowsversion()
            if windows_version.product_type == 1 and windows_version.build >= 22000:
                release = "11"
        except (AttributeError, TypeError, ValueError):
            pass
    operating_system = " ".join(part for part in [system, release] if part).strip() or system

    hardware_platform = str(platform.machine() or "").strip() or "未知平台"
    logical_cores = os.cpu_count()
    hardware_spec_parts: list[str] = []
    if isinstance(logical_cores, int) and logical_cores > 0:
        hardware_spec_parts.append(f"{logical_cores} 逻辑核心")
    hardware_spec_parts.append(_format_memory_label(_get_total_memory_bytes()))

    return {
        "username": username or "未知用户",
        "operating_system": operating_system,
        "hardware_platform": hardware_platform,
        "hardware_spec": " · ".join(part for part in hardware_spec_parts if part) or "规格未知",
    }
def _parse_terminal_size(payload: dict[str, Any]) -> tuple[int, int] | None:
    try:
        cols = int(payload.get("cols") or 0)
        rows = int(payload.get("rows") or 0)
    except (TypeError, ValueError):
        return None

    if cols < 2 or rows < 2:
        return None
    return cols, rows


@web.middleware
async def error_middleware(request: web.Request, handler):
    try:
        return await handler(request)
    except WebApiError as exc:
        return _error_response(exc)
    except RemoteWorkspaceError as exc:
        return _error_response(web_api_error_from_remote(exc))
    except BenchmarkError as exc:
        return _error_response(WebApiError(exc.status, exc.code, exc.message))
    except ChatStoreOverloadedError as exc:
        return _json(
            {"ok": False, "error": {"code": "chat_store_busy", "message": str(exc)}},
            status=503,
        )
    except web.HTTPException:
        raise
    except Exception as exc:
        logger.exception("Web API 未处理异常: %s", exc)
        return _json(
            {"ok": False, "error": {"code": "internal_error", "message": str(exc)}},
            status=500,
        )


def _is_api_request_path(path: str) -> bool:
    # API routes are also mounted under WEB_BASE_PATH and the public forward path.
    # Without no-store there, browsers heuristically cache file downloads by Last-Modified.
    base = WebApiServer._web_base_path()
    prefixes = ("", base, _configured_public_web_base_path(base))
    return any(path.startswith(f"{prefix}/api/") for prefix in prefixes)


@web.middleware
async def cors_middleware(request: web.Request, handler):
    base = WebApiServer._web_base_path()
    if html_preview_routes.is_resource_request(request.path, base) or (
        "/api/file-previews/" in request.path
        and html_preview_routes.is_resource_request(request.path, _configured_public_web_base_path(base))
    ):
        try:
            response = web.Response(status=204) if request.method == "OPTIONS" else await handler(request)
        except web.HTTPException as exc:
            response = web.Response(status=exc.status, text=exc.text, headers=exc.headers)
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
        response.headers.pop("Access-Control-Allow-Credentials", None)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; sandbox")
        return response
    if request.headers.get("Origin", "").strip().lower() == "null":
        return _error_response(WebApiError(403, "csrf_origin_rejected", "请求来源不被允许"))
    # 处理 OPTIONS 预检请求
    if request.method == "OPTIONS":
        response = web.Response(status=204)
        origin = request.headers.get("Origin", "")
        normalized = {_normalize_origin(item) for item in WEB_ALLOWED_ORIGINS}
        if "*" in normalized:
            response.headers["Access-Control-Allow-Origin"] = origin or "*"
        elif origin and _normalize_origin(origin) in normalized:
            response.headers["Access-Control-Allow-Origin"] = origin

        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-API-Token"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Credentials"] = "true"
        return response

    response = await handler(request)

    origin = request.headers.get("Origin", "")
    normalized = {_normalize_origin(item) for item in WEB_ALLOWED_ORIGINS}
    if "*" in normalized and origin:
        response.headers["Access-Control-Allow-Origin"] = origin
    elif origin and _normalize_origin(origin) in normalized:
        response.headers["Access-Control-Allow-Origin"] = origin
    elif not origin and "*" in normalized:
        response.headers["Access-Control-Allow-Origin"] = "*"

    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-API-Token"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Credentials"] = "true"
    if _is_api_request_path(request.path):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


def _request_diag_alias(request: web.Request) -> str:
    return str(request.match_info.get("alias") or request.query.get("alias") or "").strip()


def _request_diag_agent(request: web.Request) -> str:
    value = request.match_info.get("agent_id") or request.query.get("agent_id") or request.query.get("agentId")
    return str(value or "").strip() or "main"


def _is_websocket_request(request: web.Request) -> bool:
    return str(request.headers.get("Upgrade") or "").strip().lower() == "websocket"


@web.middleware
async def diag_slow_request_middleware(request: web.Request, handler):
    if not diag_enabled():
        return await handler(request)
    started_at = time.perf_counter()
    status = 500
    try:
        response = await handler(request)
        status = int(getattr(response, "status", 200) or 200)
        return response
    except web.HTTPException as exc:
        status = int(exc.status)
        raise
    finally:
        if not (_is_websocket_request(request) or status == 101):
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))
            route = getattr(getattr(request, "match_info", None), "route", None)
            route_name = getattr(route, "resource", None)
            diag_log_slow(
                logger,
                "web_request",
                elapsed_ms,
                method=request.method,
                route=getattr(route_name, "canonical", "") or request.path,
                status=status,
                alias=_request_diag_alias(request),
                agent=_request_diag_agent(request),
            )


class WebApiServer:
    """可嵌入现有进程的 Web API 服务器。"""

    def __init__(
        self,
        manager: MultiBotManager,
        *,
        host: str | None = None,
        port: int | None = None,
        tunnel_service: TunnelService | None = None,
        fixed_forward_service: FixedForwardService | None = None,
        language_server_catalog: LanguageServerCatalog | None = None,
        language_server_installer: LanguageServerInstaller | None = None,
        language_server_manager: LanguageServerRuntimeManager | None = None,
        external_source_registry: ExternalSourceRegistry | None = None,
        instance_id: str | None = None,
        storage_migration_service: Any | None = None,
        storage_migration_stop_all_agents: Any | None = None,
    ):
        self.manager = manager
        if isinstance(manager, MultiBotManager):
            manager.rename_bot_permissions = _rename_web_bot_permissions
            manager.on_chat_renamed = sync_cluster_bot_alias
        self.html_preview_store = HtmlPreviewStore()
        self._host = str(host or WEB_HOST or "").strip() or "0.0.0.0"
        self._port = int(port if port is not None else WEB_PORT)
        if hasattr(manager, "remote_bridge_url"):
            bridge_host = "[::1]" if self._host in {"::", "::1"} else "127.0.0.1"
            manager.remote_bridge_url = f"http://{bridge_host}:{self._port}"
        self._instance_id = str(instance_id or "").strip() or uuid.uuid4().hex
        self.storage_migration_api = StorageMigrationApi(
            storage_migration_service,
            stop_all_agents=storage_migration_stop_all_agents,
            update_guard=self._guard_storage_update,
        )
        self._update_service = None
        self._github_service = None
        self._agent_providers = None
        self._update_readiness = None
        self._update_exit_pending = False
        self.benchmarks = BenchmarkHost(
            BenchmarkPermissions(_WEB_AUTH_STORE, _BOT_PERMISSION_STORE, manager),
            blocked=lambda: (
                self.storage_migration_api.maintenance or self._update_exit_pending or config.UPDATE_DRAINING
                or config.UPDATE_REQUESTED or config.RESTART_REQUESTED
            ),
        )
        self._update_active_requests = 0
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._loop_lag_task: asyncio.Task[None] | None = None
        self._restart_task: asyncio.Task[None] | None = None
        self._update_task: asyncio.Task[None] | None = None
        self._plugin_market_service = None
        self._tunnel_ready_task: asyncio.Task[None] | None = None
        self._exposure_restart_lock = asyncio.Lock()
        self._started_monotonic = time.monotonic()
        self._terminal_sockets: set[web.WebSocketResponse] = set()
        self._terminal_tasks: set[asyncio.Task[Any]] = set()
        self._terminal_manager = TerminalSessionManager()
        self._debug_service = DebugService(manager)
        self._debug_sockets: set[web.WebSocketResponse] = set()
        self._debug_tasks: set[asyncio.Task[Any]] = set()
        self._notification_tasks: set[asyncio.Task[Any]] = set()
        self._chat_stream_tasks: set[asyncio.Task[Any]] = set()
        self._chat_queue: ChatQueueDispatcher | None = None
        self._notification_service = ChatNotificationService(
            pushplus=PushPlusClient(
                enabled=PUSHPLUS_ENABLED,
                token=PUSHPLUS_TOKEN,
                topic=PUSHPLUS_TOPIC,
                template=PUSHPLUS_TEMPLATE,
                channel=PUSHPLUS_CHANNEL,
                api_url=PUSHPLUS_API_URL,
                timeout_seconds=PUSHPLUS_TIMEOUT_SECONDS,
            ),
            enabled=CHAT_COMPLETION_NOTIFY_ENABLED,
            preview_chars=PUSHPLUS_PREVIEW_CHARS,
        )
        self.announcement_store = _ANNOUNCEMENT_STORE
        self.chat_read_store = ChatReadStore()
        self.current_bot_store = CurrentBotStore()
        self.theme_store = ThemeStore()
        self.lan_chat_service = LanChatService(
            repo_root=_REPO_ROOT,
            config_path=get_lan_chat_config_path(),
            messages_path=get_lan_chat_messages_path(),
        )
        self.env_config_service = EnvConfigService(_REPO_ROOT)
        self._frontend_rebuild = FrontendRebuildService(
            _REPO_ROOT / "front",
            environment=lambda: config.project_env_for_restart(self.env_config_service.env_path),
        )
        self.weixin_onboarding = WeixinOnboardingService(env_service=self.env_config_service, repo_root=_REPO_ROOT)
        if language_server_catalog is not None:
            self.language_server_catalog = language_server_catalog
            self.language_server_installer = language_server_installer or language_server_catalog.installer
        else:
            self.language_server_installer = language_server_installer or LanguageServerInstaller()
            self.language_server_catalog = LanguageServerCatalog(installer=self.language_server_installer)
        manager_registry = (
            getattr(language_server_manager, "external_source_registry", None)
            if language_server_manager is not None
            else None
        )
        # The provider that issued a source_id and the read endpoint must share
        # one registry.  An explicitly supplied registry wins; otherwise reuse
        # an injected runtime manager's registry before creating a new one.
        self.external_source_registry = (
            external_source_registry
            if external_source_registry is not None
            else manager_registry if manager_registry is not None else ExternalSourceRegistry()
        )
        if language_server_manager is None:
            self.language_server_manager = LanguageServerRuntimeManager(
                self.language_server_catalog,
                external_source_registry=self.external_source_registry,
            )
        else:
            self.language_server_manager = language_server_manager
            # Keep custom managers/test doubles intact while allowing the real
            # manager to receive the registry for future runtime instances.
            if getattr(self.language_server_manager, "external_source_registry", None) is not self.external_source_registry:
                try:
                    self.language_server_manager.external_source_registry = self.external_source_registry
                except Exception:
                    pass
        self._git_smart_commit_jobs: dict[str, dict[str, Any]] = {}
        self._git_smart_commit_latest_by_alias: dict[str, str] = {}
        self._git_smart_commit_repo_locks: dict[str, str] = {}
        self._git_smart_commit_task_by_job: dict[str, asyncio.Task[None]] = {}
        self._git_operations = GitOperationRegistry()
        self._tunnel_service = tunnel_service or TunnelService(
            host=self._host,
            port=self._port,
            mode=WEB_TUNNEL_MODE,
            autostart=WEB_TUNNEL_AUTOSTART,
            public_url=WEB_PUBLIC_URL,
            cloudflared_path=WEB_TUNNEL_CLOUDFLARED_PATH,
            state_file=str(_resolve_tunnel_state_file()),
            fixed_public_forward_enabled=WEB_FIXED_PUBLIC_FORWARD_ENABLED,
        )
        self._fixed_forward_service = fixed_forward_service or FixedForwardService(
            host=self._host,
            port=self._port,
            enabled=WEB_FIXED_PUBLIC_FORWARD_ENABLED,
            autostart=TCB_HUB_FRPC_AUTOSTART,
            public_url=WEB_FIXED_PUBLIC_FORWARD_URL,
            node_id=TCB_NODE_ID,
            base_path=WEB_BASE_PATH,
            frps_port=TCB_HUB_FRPS_PORT,
            node_token=TCB_HUB_NODE_TOKEN,
            frps_token=TCB_HUB_FRPS_TOKEN,
            frpc_path=TCB_HUB_FRPC_PATH,
            runtime_dir=get_tunnel_state_path().parent / "fixed-forward",
            instance_id=self._instance_id,
        )
        self._exposure_service = WebExposureService(
            tunnel_service=self._tunnel_service,
            fixed_forward_service=self._fixed_forward_service,
            fixed_public_forward_enabled=WEB_FIXED_PUBLIC_FORWARD_ENABLED,
            fixed_public_forward_url=WEB_FIXED_PUBLIC_FORWARD_URL,
            hub_node_token=TCB_HUB_NODE_TOKEN,
            node_id=TCB_NODE_ID,
            base_path=WEB_BASE_PATH,
        )
        self.inline_completion_config_store = InlineCompletionConfigStore()
        self.inline_completion_service = InlineCompletionService(config_store=self.inline_completion_config_store)
        self.codex_usage_service = get_codex_usage_service()
        self.cost_stats_service = get_cost_stats_service()
        loop_lag_threshold_ms = diag_loop_lag_ms()
        self._loop_lag_tracker = LoopLagTracker(threshold_ms=loop_lag_threshold_ms)
        loop_stall_threshold_ms = max(
            1,
            loop_lag_threshold_ms + int(round(_LOOP_LAG_WATCH_INTERVAL_SECONDS * 1000)),
        )
        self._loop_stall_watchdog = EventLoopStallWatchdog(
            threshold_ms=loop_stall_threshold_ms,
            poll_interval_ms=min(1000.0, max(10.0, loop_stall_threshold_ms / 4)),
            on_stall=self._log_loop_stall,
            enabled=diag_enabled,
        )
        self._runtime_diagnostics = RuntimeDiagnosticsRegistry()
        self._runtime_diagnostics.register("loop_lag", self._loop_lag_tracker.diagnostics)
        self._runtime_diagnostics.register("loop_stall_watchdog", self._loop_stall_watchdog.diagnostics)
        self._runtime_diagnostics.register("terminal", self._terminal_manager.diagnostics)
        self._runtime_diagnostics.register("workspace_search", workspace_search_diagnostics)
        self._runtime_diagnostics.register("git", git_service_diagnostics)
        self._runtime_diagnostics.register("chat_store", chat_store_executor_diagnostics)
        self._runtime_diagnostics.register(
            "session_store",
            lambda: {**session_store_diagnostics(), **session_persistence_diagnostics()},
        )
        self._runtime_diagnostics.register("language_servers", self.language_server_manager.diagnostics)
        self._runtime_diagnostics.register("codex_usage", self.codex_usage_service.diagnostics)
        self._runtime_diagnostics.register("cost_stats", self.cost_stats_service.diagnostics)
        plugin_service = getattr(self.manager, "plugin_service", None)
        if plugin_service is not None:
            self._runtime_diagnostics.register("plugins", plugin_service.snapshot_cache_diagnostics)

    def _auth_context(self, request: web.Request) -> AuthContext:
        token_info = _extract_auth_token_info(request)
        raw_token = token_info.token
        if _cookie_auth_requires_origin(request, token_info) and not _is_cookie_write_origin_allowed(request):
            raise WebApiError(403, "csrf_origin_rejected", "请求来源不被允许")
        if raw_token:
            if token_info.source == AUTH_TOKEN_SOURCE_QUERY:
                raise WebApiError(401, "query_token_disabled", "URL token 已禁用")
            session = _WEB_AUTH_STORE.get_session(raw_token)
            if session is not None:
                return self._session_auth_context(session)
            if _is_loopback_auto_auth_allowed(request):
                return self._local_admin_auth_context()
            raise WebApiError(401, "unauthorized", "访问令牌无效")

        if _is_loopback_auto_auth_allowed(request):
            return self._local_admin_auth_context()
        if _WEB_AUTH_STORE.can_bootstrap_without_auth():
            raise WebApiError(401, "setup_required", "请从本机完成初始化")
        raise WebApiError(401, "unauthorized", "请先登录")

    def _ensure_allowed_user_id(self, user_id: int) -> None:
        if ALLOWED_USER_IDS and user_id not in ALLOWED_USER_IDS:
            raise WebApiError(403, "forbidden", f"用户 {user_id} 未授权")

    def _session_auth_context(self, session: WebAuthSession) -> AuthContext:
        if session.account.account_id == "local-admin":
            self._ensure_allowed_user_id(WEB_DEFAULT_USER_ID)
        return AuthContext(
            user_id=_session_user_id_for_account(session.account.account_id, session.account.session_user_id),
            token_used=True,
            account_id=session.account.account_id,
            username=session.account.username,
            role=session.account.role,
            capabilities=set(session.capabilities),
            allowed_bot_aliases=_BOT_PERMISSION_STORE.allowed_bots_for_account(session.account.account_id),
            owned_bot_aliases=_BOT_PERMISSION_STORE.owned_bot_aliases(session.account.account_id),
            is_local_admin=session.account.account_id == "local-admin" or session.account.role == ROLE_ADMIN,
        )

    def account_capabilities(self, account_id: str) -> frozenset[str] | None:
        """Current capabilities of an account, for background work authorized earlier."""
        return _WEB_AUTH_STORE.current_capabilities(account_id)

    def _local_admin_auth_context(self) -> AuthContext:
        self._ensure_allowed_user_id(WEB_DEFAULT_USER_ID)
        return AuthContext(
            user_id=WEB_DEFAULT_USER_ID,
            token_used=False,
            account_id="local-admin",
            username="127.0.0.1",
            role="member",
            capabilities=set(LOCAL_ADMIN_CAPABILITIES),
            allowed_bot_aliases=set(),
            owned_bot_aliases=set(),
            is_local_admin=True,
        )

    async def _parse_json(self, request: web.Request) -> dict[str, Any]:
        try:
            data = await request.json()
        except json.JSONDecodeError as exc:
            raise WebApiError(400, "invalid_json", "请求体不是合法 JSON") from exc
        if not isinstance(data, dict):
            raise WebApiError(400, "invalid_json", "请求体必须是 JSON 对象")
        return data

    async def _with_auth(self, request: web.Request) -> AuthContext:
        auth = self._auth_context(request)
        active_aliases = {self.manager.main_profile.alias, *self.manager.managed_profiles}
        auth.allowed_bot_aliases &= active_aliases
        auth.owned_bot_aliases &= active_aliases
        request["auth"] = auth
        return auth

    async def _with_capability(self, request: web.Request, capability: str) -> AuthContext:
        auth = await self._with_auth(request)
        raw_alias = request.match_info.get("alias")
        alias = str(raw_alias or "").strip().lower() if isinstance(raw_alias, str) else ""
        if alias:
            auth = self._bot_auth(auth, alias)
            request["auth"] = auth
        if self._allows_readonly_bot_capability(request, capability, auth):
            elevated = auth.with_capabilities({*auth.capabilities, capability})
            request["auth"] = elevated
            return elevated
        _require_capability(auth, capability)
        return auth

    async def _with_any_capability(self, request: web.Request, capabilities: set[str]) -> AuthContext:
        auth = await self._with_auth(request)
        if any(capability in auth.capabilities for capability in capabilities):
            return auth
        raise WebApiError(403, "forbidden", "权限不足")

    def _can_configure_bot(self, auth: AuthContext) -> bool:
        return self._is_local_admin(auth) or auth.role == "member"

    async def _with_bot_config_access(self, request: web.Request) -> AuthContext:
        auth = await self._with_auth(request)
        if not self._can_configure_bot(auth):
            raise WebApiError(403, "forbidden", "权限不足")
        raw_alias = request.match_info.get("alias")
        alias = str(raw_alias or "").strip().lower() if isinstance(raw_alias, str) else ""
        if alias:
            auth = self._bot_auth(auth, alias)
            request["auth"] = auth
        return auth

    async def _with_cluster_bot_config_access(self, request: web.Request) -> AuthContext:
        return await self._with_bot_config_access(request)

    def _schedule_restart_request(self) -> None:
        if self._restart_task is not None and not self._restart_task.done():
            return

        async def delayed_restart() -> None:
            try:
                await asyncio.sleep(RESTART_RESPONSE_DELAY_SECONDS)
                request_restart()
            except asyncio.CancelledError:
                return

        self._restart_task = asyncio.create_task(delayed_restart())

    def host_restart_refusal(self) -> str:
        """Return why an ordinary restart must not start now, or an empty string."""
        # Exit 75 during an update handoff would break the executor's health check.
        if config.UPDATE_DRAINING or config.UPDATE_REQUESTED or self._update_exit_pending:
            return "升级交接进行中，暂不能重启"
        return ""

    def request_host_restart(self) -> str:
        """Schedule an ordinary restart (idempotent while one is pending); return a refusal reason instead."""
        refusal = self.host_restart_refusal()
        if not refusal and not config.RESTART_REQUESTED:
            self._schedule_restart_request()
        return refusal

    async def host_status(self) -> dict[str, Any]:
        """Summarize host health for out-of-band controls such as Telegram."""
        from bot.version import APP_VERSION
        try:
            busy_reason = self._update_idle_reason()
        except Exception:
            logger.warning("无法确认宿主任务状态", exc_info=True)
            busy_reason = "无法确认任务状态"
        return {
            "version": APP_VERSION,
            "pid": os.getpid(),
            "uptime_seconds": max(0, int(time.monotonic() - self._started_monotonic)),
            "busy_reason": busy_reason,
            "exposure": await self._fresh_tunnel_snapshot(),
        }

    async def restart_public_exposure(self) -> dict[str, Any]:
        """Restart frpc or the Cloudflare tunnel; Admin Center and Telegram share this path."""
        async with self._exposure_restart_lock:
            if self._exposure_service.is_fixed_public_forward():
                return await self._fixed_forward_service.restart()
            started_at = time.perf_counter()
            diag_log_event(logger, "tunnel_restart_stage", stage="request")
            snapshot = await self._tunnel_service.restart()
            diag_log_slow(
                logger,
                "tunnel_restart",
                int(round((time.perf_counter() - started_at) * 1000)),
                stage=str(snapshot.get("status") or ""),
                public_url=str(snapshot.get("public_url") or ""),
            )
            await self._notify_or_schedule_tunnel_public_url(snapshot, reason="manual_tunnel_restart")
            return snapshot

    def _manager_alias(self, request: web.Request) -> str:
        alias = request.match_info.get("alias", "").strip().lower()
        if not alias:
            raise WebApiError(400, "missing_alias", "缺少 Bot 别名")
        return alias

    @property
    def github_service(self):
        if self._github_service is None:
            self._github_service = get_github_service()
        return self._github_service

    @property
    def agent_providers(self):
        if self._agent_providers is None:
            from bot.agent_providers.service import AgentProviderService

            self._agent_providers = AgentProviderService(self.manager, lambda: get_translation_service().config_store)
        return self._agent_providers

    async def _get_git_backend(self, alias: str, user_id: int, *, account_id: str = ""):
        provider = None
        if account_id:
            service = self.github_service

            def provider():
                return service.git_auth_config(account_id)

        return await asyncio.to_thread(resolve_git_backend, self.manager, alias, user_id, provider)

    def _normalize_bot_alias(self, alias: str) -> str:
        return str(alias or "").strip().lower()

    def _is_local_admin(self, auth: AuthContext) -> bool:
        return auth.is_local_admin or auth.account_id == "local-admin"

    def _require_websocket_origin(self, request: web.Request) -> None:
        if _is_request_origin_allowed(request):
            return
        logger.warning(
            "WebSocket Origin 不被允许 path=%s origin=%s host=%s forwarded_host=%s forwarded_proto=%s allowed_origins=%s public_url=%s fixed_public_url=%s",
            request.path,
            request.headers.get("Origin", ""),
            request.headers.get("Host", ""),
            request.headers.get("X-Forwarded-Host", ""),
            request.headers.get("X-Forwarded-Proto", ""),
            ",".join(WEB_ALLOWED_ORIGINS),
            WEB_PUBLIC_URL,
            WEB_FIXED_PUBLIC_FORWARD_URL,
        )
        raise web.HTTPForbidden(text="WebSocket Origin 不被允许")

    async def _with_websocket_auth(self, request: web.Request) -> AuthContext:
        token_info = _extract_auth_token_info(request)
        auth = await self._with_auth(request)
        if token_info.source in {AUTH_TOKEN_SOURCE_COOKIE, AUTH_TOKEN_SOURCE_NONE}:
            self._require_websocket_origin(request)
        return auth

    async def _with_websocket_capability(self, request: web.Request, capability: str) -> AuthContext:
        token_info = _extract_auth_token_info(request)
        auth = await self._with_capability(request, capability)
        if token_info.source in {AUTH_TOKEN_SOURCE_COOKIE, AUTH_TOKEN_SOURCE_NONE}:
            self._require_websocket_origin(request)
        return auth

    def _can_operate_bot(self, auth: AuthContext, alias: str) -> bool:
        normalized_alias = self._normalize_bot_alias(alias)
        ensure_bot_rename_ready(self.manager, normalized_alias)
        if normalized_alias != self.manager.main_profile.alias and normalized_alias not in self.manager.managed_profiles:
            return False
        if auth.role == ROLE_GUEST:
            return normalized_alias == self._normalize_bot_alias(self.manager.main_profile.alias)
        return self._is_local_admin(auth) or _BOT_PERMISSION_STORE.can_operate_bot(auth.account_id, normalized_alias)

    def _bot_auth(self, auth: AuthContext, alias: str) -> AuthContext:
        if self._can_operate_bot(auth, alias):
            return auth
        raise WebApiError(403, "bot_forbidden", "无权访问该 Bot")

    async def _with_archive_management_access(self, request: web.Request) -> AuthContext:
        auth = await self._with_auth(request)
        _require_capability(auth, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        if not (self._is_local_admin(auth) or self._can_operate_bot(auth, alias)
                or _BOT_PERMISSION_STORE.bot_owner(alias) == auth.account_id):
            raise WebApiError(403, "bot_forbidden", "无权管理该 Bot")
        return auth

    def _allows_readonly_bot_capability(self, request: web.Request, capability: str, auth: AuthContext) -> bool:
        if capability in auth.capabilities:
            return True
        return False

    def _decorate_bot_for_auth(self, auth: AuthContext, item: dict[str, Any]) -> dict[str, Any]:
        alias = self._normalize_bot_alias(str(item.get("alias") or ""))
        can_operate = self._can_operate_bot(auth, alias)
        if can_operate:
            effective = auth
            bot_item = dict(item)
        else:
            effective = auth.with_capabilities(set())
            bot_item = self._redact_bot_summary(item)
        if CAP_VIEW_BOT_STATUS not in effective.capabilities:
            bot_item.pop("busy_chat_sessions", None)
        if CAP_VIEW_CHAT_HISTORY not in effective.capabilities:
            bot_item.pop("last_answer_preview", None)
        return {
            **bot_item,
            "can_operate": can_operate,
            "effective_capabilities": sorted(effective.capabilities),
            "owner_account_id": _BOT_PERMISSION_STORE.bot_owner(alias),
        }

    def _decorate_bots_for_auth(self, auth: AuthContext, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self._decorate_bot_for_auth(auth, item) for item in items]

    def _redact_bot_summary(self, item: dict[str, Any]) -> dict[str, Any]:
        redacted = dict(item)
        for key in (
            "cli_path",
            "working_dir",
            "remote_workspace",
            "prompt_presets",
            "global_prompt_presets",
            "cluster",
            "active_cluster_run",
            "agents",
        ):
            redacted.pop(key, None)
        return redacted

    def _authorized_bot_aliases(self, auth: AuthContext) -> set[str]:
        if self._is_local_admin(auth):
            return {self._normalize_bot_alias(self.manager.main_profile.alias), *self.manager.managed_profiles.keys()}
        if auth.role == ROLE_GUEST:
            return {self._normalize_bot_alias(self.manager.main_profile.alias)}
        return {
            alias
            for alias in set(auth.allowed_bot_aliases) | set(auth.owned_bot_aliases)
            if self._normalize_bot_alias(alias)
        }

    def _filter_bots_for_auth(self, auth: AuthContext, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self._is_local_admin(auth):
            return items
        allowed = self._authorized_bot_aliases(auth)
        return [
            item
            for item in items
            if self._normalize_bot_alias(str(item.get("alias") or "")) in allowed
        ]

    def _copy_text_to_clipboard(self, text: str) -> bool:
        value = str(text or "").strip()
        if not value:
            return False

        commands: list[list[str]] = []
        if os.name == "nt":
            commands.append(["clip"])
        elif sys.platform == "darwin":
            commands.append(["pbcopy"])
        else:
            commands.extend(
                [
                    ["xclip", "-selection", "clipboard"],
                    ["xsel", "--clipboard", "--input"],
                ]
            )

        creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        for command in commands:
            try:
                subprocess.run(
                    command,
                    input=value,
                    text=True,
                    capture_output=True,
                    check=True,
                    timeout=5,
                    creationflags=creationflags,
                )
                return True
            except FileNotFoundError:
                continue
            except Exception as exc:
                logger.warning("复制 Web 公网地址到剪贴板失败 command=%s: %s", command[0], exc)
                return False

        logger.warning("复制 Web 公网地址到剪贴板失败: 未找到可用的剪贴板命令")
        return False

    def _build_git_smart_commit_job(
        self,
        *,
        alias: str,
        user_id: int,
    ) -> dict[str, Any]:
        job_id = f"gsc_{uuid.uuid4().hex}"
        job = {
            "job_id": job_id,
            "alias": alias,
            "user_id": user_id,
            "repo_root": "",
            "status": "queued",
            "phase": "preflight",
            "message": "",
            "overview": None,
            "error": "",
        }
        self._git_smart_commit_jobs[job_id] = job
        self._git_smart_commit_latest_by_alias[alias] = job_id
        return job

    def _git_smart_commit_snapshot(self, job: dict[str, Any]) -> dict[str, Any]:
        overview = job.get("overview")
        return {
            "job_id": str(job.get("job_id") or ""),
            "alias": str(job.get("alias") or ""),
            "user_id": int(job.get("user_id") or 0),
            "status": str(job.get("status") or "queued"),
            "phase": str(job.get("phase") or "preflight"),
            "message": str(job.get("message") or ""),
            "overview": overview if isinstance(overview, dict) and overview else None,
            "error": str(job.get("error") or ""),
        }

    def _set_git_smart_commit_job(
        self,
        job: dict[str, Any],
        *,
        status: str | None = None,
        phase: str | None = None,
        message: str | None = None,
        overview: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        if status is not None:
            job["status"] = status
        if phase is not None:
            job["phase"] = phase
        if message is not None:
            job["message"] = message
        if overview is not None:
            job["overview"] = overview
        if error is not None:
            job["error"] = error

    def _get_git_smart_commit_job_or_raise(self, alias: str, job_id: str) -> dict[str, Any]:
        job = self._git_smart_commit_jobs.get(job_id)
        if not job or str(job.get("alias") or "") != alias:
            raise WebApiError(404, "git_smart_commit_job_not_found", "未找到智能提交任务")
        return job

    async def _run_git_smart_commit_job(
        self,
        job_id: str,
        *,
        alias: str,
        user_id: int,
    ) -> None:
        job = self._git_smart_commit_jobs.get(job_id)
        if not job:
            return

        repo_root = str(job.get("repo_root") or "")
        try:
            self._set_git_smart_commit_job(job, status="running", phase="preflight", error="")
            backend = await self._get_git_backend(alias, user_id)
            _working_dir, repo_root, snapshot = await asyncio.to_thread(
                backend.smart_commit_preflight,
            )
            lock_holder = self._git_smart_commit_repo_locks.get(repo_root)
            if lock_holder and lock_holder != job_id:
                raise WebApiError(409, "git_smart_commit_conflict", "当前仓库已有智能提交任务在运行")
            self._git_smart_commit_repo_locks[repo_root] = job_id
            job["repo_root"] = repo_root

            self._set_git_smart_commit_job(job, phase="generating")
            generated = await backend.generate_smart_commit_message(repo_root=repo_root)
            message = str(generated.get("message") or "").strip()
            self._set_git_smart_commit_job(job, message=message)

            await asyncio.to_thread(backend.ensure_smart_commit_snapshot, repo_root, snapshot)

            self._set_git_smart_commit_job(job, phase="staging")
            await asyncio.to_thread(backend.stage_all_changes, repo_root)

            self._set_git_smart_commit_job(job, phase="committing")
            await asyncio.to_thread(backend.commit_message, repo_root, message)
            overview = await asyncio.to_thread(backend.overview)

            self._set_git_smart_commit_job(
                job,
                status="succeeded",
                phase="done",
                overview=overview,
                error="",
            )
        except WebApiError as exc:
            self._set_git_smart_commit_job(job, status="failed", error=exc.message)
        except Exception as exc:
            logger.exception("smart commit job failed: %s", exc)
            self._set_git_smart_commit_job(job, status="failed", error=str(exc) or "智能提交失败")
        finally:
            if repo_root and self._git_smart_commit_repo_locks.get(repo_root) == job_id:
                self._git_smart_commit_repo_locks.pop(repo_root, None)
            self._git_smart_commit_task_by_job.pop(job_id, None)

    def _build_public_url_qr_text(self, public_url: str) -> str:
        import qrcode

        qr = qrcode.QRCode(border=1)
        qr.add_data(public_url)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        return "\n".join("".join("██" if cell else "  " for cell in row) for row in matrix)

    def _print_public_url_qr(self, public_url: str) -> bool:
        value = str(public_url or "").strip()
        if not value:
            return False

        try:
            print(f"[INFO] Quick tunnel URL: {value}")
            print(self._build_public_url_qr_text(value))
            return True
        except Exception as exc:
            logger.warning("打印 quick tunnel 二维码失败: %s", exc)
            print(f"[INFO] Quick tunnel URL: {value}")
            return False

    async def _notify_tunnel_public_url(self, snapshot: dict[str, Any], *, reason: str) -> bool:
        if snapshot.get("status") != "running":
            return False
        if snapshot.get("source") != "quick_tunnel":
            return False

        public_url = str(snapshot.get("public_url") or "").strip()
        if not public_url:
            return False

        copied = self._copy_text_to_clipboard(public_url)
        if copied:
            logger.debug("已复制 Web 公网地址到剪贴板 reason=%s url=%s", reason, public_url)
        qr_printed = self._print_public_url_qr(public_url)
        return copied or qr_printed

    def _schedule_tunnel_ready_notification(self, snapshot: dict[str, Any], *, reason: str) -> None:
        if snapshot.get("status") not in {"starting", "connected", "verifying_public"}:
            return
        if snapshot.get("source") != "quick_tunnel":
            return
        if not str(snapshot.get("public_url") or "").strip():
            return
        if self._tunnel_ready_task is not None and not self._tunnel_ready_task.done():
            self._tunnel_ready_task.cancel()

        async def wait_and_notify() -> None:
            try:
                ready_snapshot = await self._tunnel_service.wait_until_public_ready()
                await self._notify_tunnel_public_url(ready_snapshot, reason=f"{reason}_ready")
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("等待 Web tunnel 公网地址就绪失败: %s", exc)

        self._tunnel_ready_task = asyncio.create_task(wait_and_notify())

    async def _notify_or_schedule_tunnel_public_url(self, snapshot: dict[str, Any], *, reason: str) -> None:
        if snapshot.get("status") == "running":
            await self._notify_tunnel_public_url(snapshot, reason=reason)
            return
        self._schedule_tunnel_ready_notification(snapshot, reason=reason)

    async def _fresh_tunnel_snapshot(self) -> dict[str, Any]:
        return self._exposure_service.snapshot()

    async def health(self, request: web.Request) -> web.Response:
        import secrets
        from bot.version import APP_VERSION
        from bot.update_migration_gate import frontend_readiness
        if self._update_readiness is None:
            self._update_readiness = await asyncio.to_thread(
                frontend_readiness, _REPO_ROOT, self._get_static_dir(), self._web_base_path())
        try:
            build = json.loads((_REPO_ROOT / ".update-manifest.json").read_text(encoding="utf-8")).get("commit", "")
        except (OSError, ValueError):
            build = ""
        readiness = {"migrations": config.MIGRATIONS_READY, "web": self._site is not None,
                     "frontend": self._update_readiness}
        expected_token = os.environ.get("TCB_UPDATE_HEALTH_TOKEN", "")
        received_token = request.headers.get("X-TCB-Update-Token", "") if request is not None else ""
        health_token = expected_token if expected_token and secrets.compare_digest(received_token, expected_token) else ""
        return _json(
            {
                "ok": True,
                "service": "telegram-cli-bridge-web",
                "web_enabled": True,
                "host": self._host,
                "port": self._port,
                "instance_id": self._instance_id,
                "node_id": TCB_NODE_ID,
                "base_path": self._web_base_path(),
                "host_info": _build_public_host_info(),
                "version": APP_VERSION,
                "build": build,
                "build_id": build,
                "job_id": os.environ.get("TCB_UPDATE_JOB_ID", ""),
                "update_job_id": os.environ.get("TCB_UPDATE_JOB_ID", ""),
                "token": health_token,
                "health_token": health_token,
                "update_health_token": health_token,
                "ready": all(readiness.values()),
                "readiness": readiness,
            }
        )

    async def auth_me(self, request: web.Request) -> web.Response:
        auth = await self._with_auth(request)
        token_info = _extract_auth_token_info(request)
        include_token = auth.token_used and token_info.source in {AUTH_TOKEN_SOURCE_AUTHORIZATION, AUTH_TOKEN_SOURCE_X_API_TOKEN}
        response = _json({"ok": True, "data": await self._auth_payload(auth, token=token_info.token if include_token else "")})
        if include_token and _WEB_AUTH_STORE.get_session(token_info.token) is not None:
            _set_auth_cookie(request, response, token_info.token, remember=False)
        return response

    async def auth_login(self, request: web.Request) -> web.Response:
        _require_auth_cookie_issue_origin(request)
        if _is_loopback_auto_auth_allowed(request):
            return _json({"ok": True, "data": await self._auth_payload(self._local_admin_auth_context())})
        body = await self._parse_json(request)
        try:
            session = _WEB_AUTH_STORE.login_member(
                str(body.get("username", "")),
                str(body.get("password", "")),
            )
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        response = _json({"ok": True, "data": await self._auth_payload(_auth_context_for_session(
            session, active_aliases={self.manager.main_profile.alias, *self.manager.managed_profiles},
        ))})
        _set_auth_cookie(request, response, session.token, remember=bool(body.get("remember")))
        return response

    async def auth_register(self, request: web.Request) -> web.Response:
        _require_auth_cookie_issue_origin(request)
        body = await self._parse_json(request)
        active_aliases = self._active_bot_aliases()

        def grant_bots(account_id: str, aliases: list[str]) -> None:
            # Bots removed or archived since the invite was written are skipped.
            granted = [alias for alias in aliases if alias in active_aliases]
            if granted:
                _BOT_PERMISSION_STORE.set_allowed_bots(account_id, granted)

        try:
            session = _WEB_AUTH_STORE.register_member(
                str(body.get("username", "")),
                str(body.get("password", "")),
                str(body.get("register_code", "")),
                grant_bots=grant_bots,
            )
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        response = _json({"ok": True, "data": await self._auth_payload(_auth_context_for_session(
            session, active_aliases={self.manager.main_profile.alias, *self.manager.managed_profiles},
        ))})
        _set_auth_cookie(request, response, session.token, remember=bool(body.get("remember")))
        return response

    async def auth_guest(self, request: web.Request) -> web.Response:
        _require_auth_cookie_issue_origin(request)
        session = _WEB_AUTH_STORE.create_guest_session()
        response = _json({"ok": True, "data": await self._auth_payload(_auth_context_for_session(
            session, active_aliases={self.manager.main_profile.alias, *self.manager.managed_profiles},
        ))})
        _set_auth_cookie(request, response, session.token, remember=False)
        return response

    async def _auth_payload(self, auth: AuthContext, *, token: str = "") -> dict[str, Any]:
        current_bot_alias = ""
        # Every guest shares one account ID, so guests have no last opened Bot.
        if auth.role != ROLE_GUEST:
            stored = await asyncio.to_thread(self.current_bot_store.get, auth.account_id)
            if stored in self._authorized_bot_aliases(auth):
                current_bot_alias = stored
        return _serialize_auth_context(auth, token=token, current_bot_alias=current_bot_alias)

    async def auth_set_current_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_auth(request)
        if auth.role == ROLE_GUEST:
            raise WebApiError(403, "current_bot_unavailable", "访客不保存上次打开的 Bot")
        body = await self._parse_json(request)
        alias = self._normalize_bot_alias(str(body.get("alias") or ""))
        if not alias:
            raise WebApiError(400, "invalid_bot_alias", "Bot 不能为空")
        if alias not in self._authorized_bot_aliases(auth):
            raise WebApiError(403, "bot_forbidden", "无权访问该 Bot")
        await asyncio.to_thread(self.current_bot_store.set, auth.account_id, alias)
        return _json({"ok": True, "data": {"current_bot_alias": alias}})

    async def auth_logout(self, request: web.Request) -> web.Response:
        auth = await self._with_auth(request)
        raw_token = _extract_auth_token(request)
        if raw_token and _WEB_AUTH_STORE.get_session(raw_token) is not None:
            _WEB_AUTH_STORE.delete_session(raw_token)
        response = _json({"ok": True, "data": {"username": auth.username}})
        _clear_auth_cookie(request, response)
        return response

    async def admin_register_codes(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        return _json({"ok": True, "data": _WEB_AUTH_STORE.list_register_codes()})

    def _active_bot_aliases(self) -> set[str]:
        return {
            self._normalize_bot_alias(alias)
            for alias in (self.manager.main_profile.alias, *self.manager.managed_profiles)
        }

    def _assert_delegate_can_grant(
        self, auth: AuthContext, *, capabilities: Any = (), bots: Any = (), code: str,
    ) -> None:
        """A non-admin account manager may only hand out what it holds itself."""
        if self._is_local_admin(auth):
            return
        missing_capabilities = sorted(set(capabilities) - set(auth.capabilities))
        missing_bots = sorted(set(bots) - set(auth.allowed_bot_aliases))
        if missing_capabilities or missing_bots:
            raise WebApiError(
                403, code, "不能授予自己没有的账号能力或 Bot",
                {"capabilities": missing_capabilities, "aliases": missing_bots},
            )

    def _register_code_grant_from_body(self, body: dict[str, Any]) -> dict[str, list[str]] | None:
        raw = body.get("grant")
        if raw is None:
            return None
        try:
            grant = _WEB_AUTH_STORE.normalize_register_code_grant(raw)
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        unknown = sorted(alias for alias in grant["allowed_bots"] if alias not in self._active_bot_aliases())
        if unknown:
            raise WebApiError(400, "unknown_bot_alias", "包含不存在的 Bot", {"aliases": unknown})
        return grant

    def _assert_delegate_can_issue_grant(self, auth: AuthContext, grant: dict[str, Any] | None) -> None:
        # A legacy invite (no grant) gives the read-only member set and no Bot.
        self._assert_delegate_can_grant(
            auth,
            capabilities=grant["capabilities"] if grant is not None else MEMBER_CAPABILITIES,
            bots=grant["allowed_bots"] if grant is not None else (),
            code="register_code_grant_forbidden",
        )

    async def admin_register_code_create(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        body = await self._parse_json(request)
        grant = self._register_code_grant_from_body(body)
        self._assert_delegate_can_issue_grant(auth, grant)
        try:
            data = _WEB_AUTH_STORE.create_register_code(
                created_by=auth.username,
                max_uses=int(body.get("max_uses", 1)),
                grant=grant,
            )
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        return _json({"ok": True, "data": data})

    async def admin_register_code_patch(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        body = await self._parse_json(request)
        code_id = request.match_info["code_id"]
        max_uses_delta = _parse_optional_int(body.get("max_uses_delta"), field_name="max_uses_delta")
        disabled = body.get("disabled") if "disabled" in body else None
        grant = self._register_code_grant_from_body(body)
        try:
            # Disabling or shrinking an invite is always allowed; anything that lets
            # more people register with its grant needs the grant to be within reach.
            if grant is not None or (max_uses_delta or 0) > 0 or disabled is False:
                effective = grant if grant is not None else _WEB_AUTH_STORE.get_register_code(code_id)["grant"]
                self._assert_delegate_can_issue_grant(auth, effective)
            data = _WEB_AUTH_STORE.update_register_code(
                code_id,
                max_uses_delta=max_uses_delta,
                disabled=disabled,
                grant=grant,
            )
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        return _json({"ok": True, "data": data})

    async def admin_register_code_delete(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        try:
            _WEB_AUTH_STORE.delete_register_code(request.match_info["code_id"])
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        return _json({"ok": True, "data": {"deleted": True}})

    async def admin_users(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        permission_items = _BOT_PERMISSION_STORE.list_user_permission_summaries()["items"]
        permissions = {item["account_id"]: item for item in permission_items}
        users = []
        active_aliases = {self.manager.main_profile.alias, *self.manager.managed_profiles}
        for user in _WEB_AUTH_STORE.list_members()["items"]:
            account_id = user["account_id"]
            permission = permissions.get(account_id, {})
            users.append(
                {
                    **user,
                    "allowed_bots": [alias for alias in permission.get("allowed_bots", []) if alias in active_aliases],
                    "owned_bots": [alias for alias in permission.get("owned_bots", []) if alias in active_aliases],
                    "owned_bot_count": permission.get("owned_bot_count", 0),
                    "bot_create_limit": permission.get("bot_create_limit", _BOT_PERMISSION_STORE.MEMBER_BOT_LIMIT),
                }
            )
        return _json({"ok": True, "data": {"items": users}})

    def _delegate_target_member(self, auth: AuthContext, account_id: str) -> dict[str, Any] | None:
        """Account a non-admin manager edits; admin accounts stay out of its reach."""
        if self._is_local_admin(auth):
            return None
        target = next(
            (item for item in _WEB_AUTH_STORE.list_members()["items"] if item["account_id"] == account_id),
            None,
        )
        if target is None:
            raise WebApiError(404, "account_not_found", "账号不存在")
        if target["role"] == ROLE_ADMIN:
            raise WebApiError(403, "permission_grant_forbidden", "只有管理员可以修改管理员账号")
        return target

    async def admin_user_patch(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        body = await self._parse_json(request)
        account_id = request.match_info["account_id"]
        capabilities = body.get("capabilities") if isinstance(body.get("capabilities"), list) else None
        target = self._delegate_target_member(auth, account_id)
        if target is not None:
            if "role" in body:
                raise WebApiError(403, "permission_grant_forbidden", "只有管理员可以修改账号角色")
            if capabilities is not None:
                requested = {str(value).strip() for value in capabilities}
                self._assert_delegate_can_grant(
                    auth,
                    capabilities=requested ^ set(target["capabilities"]),
                    code="permission_grant_forbidden",
                )
        try:
            user = _WEB_AUTH_STORE.update_member(
                account_id,
                disabled=body.get("disabled") if "disabled" in body else None,
                capabilities=capabilities,
                role=body.get("role") if "role" in body else None,
            )
        except AuthStoreError as exc:
            raise _auth_error(exc) from exc
        return _json({"ok": True, "data": user})

    async def admin_user_permissions_patch(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_REGISTER_CODES)
        body = await self._parse_json(request)
        account_id = request.match_info["account_id"]
        allowed_bots = body.get("allowed_bots")
        if not isinstance(allowed_bots, list):
            raise WebApiError(400, "invalid_allowed_bots", "allowed_bots 必须是数组")
        known_aliases = {self.manager.main_profile.alias, *self.manager.managed_profiles.keys()}
        normalized = [str(alias or "").strip().lower() for alias in allowed_bots]
        unknown = sorted(alias for alias in normalized if alias and alias not in known_aliases)
        if unknown:
            raise WebApiError(400, "unknown_bot_alias", "包含不存在的 Bot", {"aliases": unknown})
        if self._delegate_target_member(auth, account_id) is not None:
            current = _BOT_PERMISSION_STORE.allowed_bots_for_account(account_id)
            self._assert_delegate_can_grant(
                auth,
                bots=(set(normalized) - {""}) ^ (current & known_aliases),
                code="permission_grant_forbidden",
            )
        data = _BOT_PERMISSION_STORE.set_allowed_bots(account_id, normalized)
        return _json({"ok": True, "data": data})

    async def _list_bots_for_auth(self, auth: AuthContext, *, include_archived: bool = False) -> list[dict[str, Any]]:
        # Management can rename or remove profiles while the worker reads storage.
        profiles = copy.deepcopy({self.manager.main_profile.alias: self.manager.main_profile, **self.manager.managed_profiles})

        def build_items() -> list[dict[str, Any]]:
            items = self._filter_bots_for_auth(auth, list_bots(self.manager, auth.user_id, profiles=profiles))
            archived = []
            if include_archived:
                archived = [
                    {**item, "can_operate": False, "effective_capabilities": [],
                     "owner_account_id": _BOT_PERMISSION_STORE.bot_owner(item["alias"])}
                    for item in list_archived_bots(self.manager)
                    if self._is_local_admin(auth) or _BOT_PERMISSION_STORE.bot_owner(item["alias"]) == auth.account_id
                ]
            return [*self._decorate_bots_for_auth(auth, items), *archived]

        return await asyncio.to_thread(build_items)

    async def get_bots(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_BOTS)
        items = await self._list_bots_for_auth(auth)
        return _json({"ok": True, "data": items})

    async def get_activity(self, request: web.Request) -> web.Response:
        """What every busy agent of the account's Bots is doing now; pages poll it."""
        auth = await self._with_capability(request, CAP_VIEW_BOTS)

        def capabilities_for(alias: str) -> set[str] | None:
            if not self._filter_bots_for_auth(auth, [{"alias": alias}]):
                return None
            return auth.capabilities if self._can_operate_bot(auth, alias) else set()

        return _json({"ok": True, "data": await asyncio.to_thread(read_activity, self.manager, capabilities_for)})

    async def get_plugins(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        refresh = str(request.query.get("refresh", "")).lower() in {"1", "true", "yes"}
        return _json({"ok": True, "data": await list_plugins(self.manager, auth, refresh=refresh)})

    async def get_installable_plugins(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        return _json({"ok": True, "data": await list_installable_plugins(self.manager, auth)})

    async def post_install_plugin(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        body = await self._parse_json(request)
        return _json({"ok": True, "data": await install_plugin(self.manager, auth, dict(body or {}))})

    async def post_install_plugins_from_path(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        body = await self._parse_json(request)
        return _json({"ok": True, "data": await install_plugins_from_path(self.manager, auth, dict(body or {}))})

    async def patch_plugin(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        body = await self._parse_json(request)
        return _json({"ok": True, "data": await update_plugin(self.manager, auth, plugin_id, dict(body or {}))})

    async def delete_plugin(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        return _json({"ok": True, "data": await uninstall_plugin(self.manager, auth, plugin_id)})

    @property
    def plugin_market(self):
        """The plugin market service, created on first use so hosts without plugins never build it."""
        if getattr(self, "_plugin_market_service", None) is None:
            plugin_service = getattr(self.manager, "plugin_service", None)
            if plugin_service is None:
                raise WebApiError(503, "plugins_unavailable", "插件服务不可用")
            from bot.plugins.market.service import PluginMarketService

            self._plugin_market_service = PluginMarketService(plugin_service)
        return self._plugin_market_service

    async def get_plugin_market(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        refresh = str(request.query.get("refresh", "")).lower() in {"1", "true", "yes"}
        return _json({"ok": True, "data": await get_plugin_market(self.plugin_market, auth, refresh=refresh)})

    async def post_plugin_market_operation(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        body = await self._parse_json(request)
        data = start_plugin_market_operation(self.plugin_market, auth, dict(body or {}))
        return _json({"ok": True, "data": data}, status=202)

    async def get_active_plugin_market_operation(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        return _json({"ok": True, "data": get_active_plugin_market_operation(self.plugin_market, auth)})

    async def get_plugin_market_operation(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        operation_id = request.match_info.get("operation_id", "").strip()
        return _json({"ok": True, "data": get_plugin_market_operation(self.plugin_market, auth, operation_id)})

    async def post_plugin_market_package(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        require_plugin_package_upload(auth)
        size_text = request.query.get("size", "").strip()
        expected_bytes = None
        if size_text:
            if not size_text.isdigit():
                raise WebApiError(400, "invalid_plugin_package_size", "size 必须是非负整数")
            expected_bytes = int(size_text)
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file" or not field.filename:
            raise WebApiError(400, "missing_plugin_package", "需要 multipart file 插件包")

        async def chunks():
            while chunk := await field.read_chunk(1024 * 1024):
                yield chunk

        data = await upload_plugin_market_package(
            self.plugin_market, auth, field.filename, chunks(), expected_bytes=expected_bytes,
        )
        return _json({"ok": True, "data": data}, status=202)

    async def get_chat_sessions_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_BOT_STATUS)
        data = await run_chat_store_io(
            chat_targets.list_chat_sessions, self.manager, self._manager_alias(request), self._chat_user_id(auth),
        )
        return _json({"ok": True, "data": data})

    async def post_chat_session_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        if body.keys() - {"title", "cli_type"} or not isinstance(body.get("title"), str):
            raise WebApiError(400, "invalid_chat_session", "须提供 Agent 名称 title，可选工具 cli_type")
        if "cli_type" in body and not isinstance(body["cli_type"], str):
            raise WebApiError(400, "invalid_cli_type", "请选择受支持的 AI 工具")
        user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            chat_targets.create_chat_session, self.manager, alias, user_id, body["title"], body.get("cli_type"),
            write_key=f"{alias}:{user_id}:sessions",
        )
        return _json({"ok": True, "data": data})

    async def delete_chat_session_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            delete_named_chat_session, self.manager, alias, user_id, request.match_info["session_id"],
            write_key=f"{alias}:{user_id}:sessions",
        )
        return _json({"ok": True, "data": data})

    async def get_bot_overview(self, request: web.Request) -> web.Response:
        base_auth = await self._with_auth(request)
        alias = self._manager_alias(request)
        auth = self._bot_auth(base_auth, alias)
        _require_capability(auth, CAP_VIEW_BOT_STATUS)
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        data = await run_chat_store_io(
            get_overview,
            self.manager,
            alias,
            auth.user_id,
            **scope,
            execution_mode=execution_mode,
            can_chat_send=CAP_CHAT_SEND in auth.capabilities,
        )
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(base_auth, data["bot"])}})

    async def chat_voice_ws(self, request: web.Request) -> web.WebSocketResponse:
        auth = await self._with_websocket_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        agent_id = (await self._chat_request_scope(request, alias, auth))["agent_id"]
        execution_mode = self._request_execution_mode(request, include_body=False)
        if not config.TCB_CODEX_SERVER_VOICE_ENABLED:
            raise WebApiError(403, "voice_disabled", "语音连接未启用")
        if execution_mode and execution_mode.strip().lower() != "cli":
            raise WebApiError(409, "voice_unsupported_execution_mode", "语音连接仅支持 cli 执行模式")
        raw_agent_id = request.query.get("agent_id") or request.query.get("agentId")
        if not isinstance(raw_agent_id, str) or not raw_agent_id.strip():
            raise WebApiError(400, "voice_session_binding_required", "语音连接缺少 agent_id")
        protocol_version = request.query.get("protocol_version") or request.query.get("protocolVersion")
        if str(protocol_version or "").strip() != str(VOICE_PROTOCOL_VERSION):
            raise WebApiError(400, "voice_protocol_unsupported", "不支持的语音协议版本")
        requested_conversation_id = str(
            request.query.get("conversation_id") or request.query.get("conversationId") or ""
        ).strip()
        requested_epoch = request.query.get("session_epoch") or request.query.get("sessionEpoch")
        if not requested_conversation_id or requested_epoch is None:
            raise WebApiError(400, "voice_session_binding_required", "语音连接缺少会话绑定")
        try:
            requested_epoch = int(requested_epoch)
        except (TypeError, ValueError) as exc:
            raise WebApiError(400, "voice_session_binding_required", "语音连接缺少有效的 session_epoch") from exc
        requested_client_generation = str(
            request.query.get("client_generation") or request.query.get("clientGeneration") or ""
        ).strip()
        requested_recovery_token = str(
            request.query.get("recovery_token") or request.query.get("recoveryToken")
            or request.query.get("resume_token") or request.query.get("resumeToken") or ""
        ).strip()
        if bool(requested_client_generation) != bool(requested_recovery_token):
            raise WebApiError(400, "voice_recovery_binding_required", "语音恢复需要 clientGeneration 和恢复令牌")

        runtime = None
        lease = None
        voice_queue = None
        bound_connection_id = ""
        ws = web.WebSocketResponse(heartbeat=30.0)
        try:
            profile, session, conversation_id = get_codex_server_voice_session(
                self.manager,
                alias,
                self._chat_user_id(auth),
                agent_id=agent_id,
                execution_mode=execution_mode,
                conversation_id=requested_conversation_id,
                session_epoch=requested_epoch,
                allow_voice_recovery=bool(requested_client_generation and requested_recovery_token),
                recovery_actor=(auth.account_id, auth.user_id),
                client_generation=requested_client_generation,
                recovery_token=requested_recovery_token,
            )
            lease_key = (session.bot_id, chat_session_user_id(session.user_id), session.agent_id, conversation_id)
            await ws.prepare(request)
            try:
                lease = voice_leases.acquire(
                    lease_key,
                    (auth.account_id, auth.user_id),
                    client_generation=requested_client_generation,
                    recovery_token=requested_recovery_token,
                )
            except VoiceError as exc:
                await ws.send_json({"type": "voice.error", "code": exc.code, "message": exc.message,
                                    "state": "idle"})
                await ws.close(code=WSCloseCode.POLICY_VIOLATION, message=exc.code.encode("utf-8"))
                return ws
            try:
                runtime = await open_codex_server_voice_runtime(
                    profile,
                    session,
                    conversation_id,
                    allow_unsafe_cli=CAP_RUN_UNSAFE_CLI in auth.capabilities,
                    actor=self._chat_actor(auth),
                    voice_lease=lease,
                )
            except CodexServerError as exc:
                await ws.send_json({"type": "voice.error", "code": "voice_runtime_unavailable",
                                    "message": str(exc), "state": "idle"})
                await ws.close(code=WSCloseCode.INTERNAL_ERROR, message=b"voice runtime unavailable")
                return ws
            try:
                voice_queue = runtime.subscribe_voice()
                lease.bind(runtime)
                bound_connection_id = lease.connection_id
            except VoiceError as exc:
                await ws.send_json({"type": "voice.error", "code": exc.code, "message": exc.message,
                                    "state": lease.state if lease is not None else "idle"})
                await ws.close(code=WSCloseCode.INTERNAL_ERROR, message=exc.code.encode("utf-8"))
                return ws
            lease.summary(_expected_connection_id=bound_connection_id)

            async def forward_events() -> None:
                while True:
                    event = await voice_queue.get()
                    await ws.send_json(event)
                    if event.get("terminal"):
                        await ws.close(code=WSCloseCode.POLICY_VIOLATION, message=b"voice subscriber too slow")
                        return

            async def receive_commands() -> None:
                seen_ids: set[str] = set()
                async for message in ws:
                    try:
                        lease.renew(_expected_connection_id=bound_connection_id)
                    except VoiceError as exc:
                        await ws.send_json({"type": "voice.error", "code": exc.code,
                                            "message": exc.message, "state": lease.state})
                        return
                    if message.type != WSMsgType.TEXT:
                        if message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                            return
                        continue
                    if len((message.data or "").encode("utf-8")) > 160_000:
                        await ws.send_json({"type": "voice.error", "code": "voice_message_too_large",
                                            "message": "语音消息超过大小限制", "state": lease.state})
                        continue
                    try:
                        payload = validate_message(json.loads(message.data or "{}"), seen_ids)
                        op = payload["op"]
                        if op == "start":
                            await lease.start(payload["sdp"], _expected_connection_id=bound_connection_id)
                        elif op == "stop_voice":
                            await lease.stop_voice(_expected_connection_id=bound_connection_id)
                        elif op == "summary":
                            lease.summary(payload["id"], _expected_connection_id=bound_connection_id)
                        else:
                            lease.publish({"type": "voice.event", "event_id": payload["id"],
                                           "name": f"browser/{payload['name']}",
                                           "thread_id": lease.thread_id, "data": payload["data"]},
                                          _expected_connection_id=bound_connection_id)
                    except (json.JSONDecodeError, VoiceError) as exc:
                        if isinstance(exc, VoiceError):
                            error = {"type": "voice.error", "code": exc.code, "message": exc.message,
                                     "state": lease.state}
                        else:
                            error = {"type": "voice.error", "code": "invalid_json", "message": "请求不是合法 JSON",
                                     "state": lease.state}
                        await ws.send_json(error)

            async def heartbeat_lease() -> None:
                try:
                    while not ws.closed:
                        await asyncio.sleep(15)
                        lease.renew(_expected_connection_id=bound_connection_id)
                except (asyncio.CancelledError, VoiceError):
                    return

            tasks = [asyncio.create_task(forward_events()), asyncio.create_task(receive_commands()),
                     asyncio.create_task(heartbeat_lease())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            return ws
        finally:
            if voice_queue is not None and runtime is not None:
                runtime.unsubscribe_voice(voice_queue)
            if lease is not None:
                if not bound_connection_id:
                    lease.cancel_recovery_claim()
                await lease.disconnect(unexpected=True, _expected_connection_id=bound_connection_id)
                voice_leases.release(lease, _expected_connection_id=bound_connection_id)

    def _request_agent_id(self, request: web.Request, body: dict[str, Any] | None = None) -> str:
        value = request.query.get("agent_id") or request.query.get("agentId")
        if not value and isinstance(body, dict):
            value = body.get("agent_id") or body.get("agentId")
        if not isinstance(value, str):
            return "main"
        return str(value or "main").strip().lower() or "main"

    async def _optional_chat_body(self, request: web.Request) -> dict[str, Any]:
        if getattr(request, "content_length", None) or getattr(request, "can_read_body", False):
            return await self._parse_json(request)
        return {}

    async def _chat_request_scope(
        self, request: web.Request, alias: str, auth: AuthContext, body: dict[str, Any] | None = None,
        *, child_view: bool = False,
    ) -> dict[str, Any]:
        """Resolve the chat a request addresses.

        On a named chat's route, ``child_view`` lets a read select a cluster slot with
        ``agent_id``; it then reads that chat's own child conversation on the slot.
        """
        session_id = request.match_info.get("session_id")
        selector_body = body if body is not None else await self._optional_chat_body(request)
        child_agent_ids = set()
        for key, value in chain(request.query.items(), selector_body.items()):
            if key in {"session_id", "sessionId"} and value not in (None, "", session_id or "main"):
                raise WebApiError(400, "session_scope_mismatch", "请求的 Agent 与 URL 不一致，请重新选择 Agent")
            if session_id is not None and key in {"agent_id", "agentId"}:
                agent_id = value.strip().lower() if isinstance(value, str) else None
                if agent_id is None or (agent_id not in {"", "main"} and not (child_view and session_id != "main")):
                    raise WebApiError(400, "invalid_agent_id", "独立 Agent 仅支持 main")
                if agent_id not in {"", "main"}:
                    child_agent_ids.add(agent_id)
        if session_id is None:
            # Legacy handlers that read only the query keep their original agent selection.
            agent_id = self._request_agent_id(request) if body is None else self._request_agent_id(request, body)
            return {"agent_id": agent_id}
        if session_id == "main":
            return {"agent_id": "main"}
        user_id = self._chat_user_id(auth)
        if child_agent_ids:
            if len(child_agent_ids) > 1:
                raise WebApiError(400, "invalid_agent_id", "请求同时指定了多个子 Agent")
            [agent_id] = child_agent_ids
            target = await run_chat_store_io(
                resolve_cluster_child_view, self.manager, alias, user_id, session_id, agent_id,
            )
            return {"agent_id": agent_id, "target": target}
        target = await run_chat_store_io(chat_targets.resolve_named_chat_target, self.manager, alias, user_id, session_id)
        return {"agent_id": "main", "target": target}

    @staticmethod
    def _scope_chat_session(scope: dict[str, Any]) -> Any:
        """The named chat a request addresses, or None for the default chat and legacy agents."""
        target = scope.get("target")
        return target.session if target is not None else None

    @staticmethod
    def _chat_store_write_key(alias: str, user_id: int, scope: dict[str, Any]) -> str:
        storage_scope = scope["target"].session.storage_scope if "target" in scope else scope["agent_id"]
        return f"{alias}:{user_id}:{storage_scope}"

    def _request_execution_mode(
        self,
        request: web.Request,
        body: dict[str, Any] | None = None,
        *,
        include_query: bool = True,
        include_body: bool = True,
    ) -> str:
        value: Any = ""
        if include_body and isinstance(body, dict):
            value = body.get("execution_mode") or body.get("executionMode") or value
        if include_query and not value:
            value = request.query.get("execution_mode") or request.query.get("executionMode") or value
        normalized = str(value or "").strip()
        if normalized.lower() not in {"", "cli"}:
            raise WebApiError(400, "invalid_execution_mode", "仅支持 CLI 执行模式")
        return normalized

    def _chat_user_id(self, auth: AuthContext) -> int:
        return chat_session_user_id(auth.user_id)

    def _chat_actor(self, auth: AuthContext) -> dict[str, Any]:
        return {
            "user_id": auth.user_id,
            "account_id": auth.account_id,
            "username": auth.username,
        }

    def _decorate_chat_authors(self, data: Any, auth: AuthContext) -> Any:
        if isinstance(data, list):
            return [self._decorate_chat_authors(item, auth) for item in data]
        if not isinstance(data, dict):
            return data
        result = dict(data)
        author = result.get("author")
        if isinstance(author, dict):
            next_author = dict(author)
            if int(next_author.get("user_id") or 0) == int(auth.user_id):
                next_author["is_current_user"] = True
            elif next_author:
                next_author["is_current_user"] = False
            result["author"] = next_author
        for key in ("items", "messages"):
            if isinstance(result.get(key), list):
                result[key] = [self._decorate_chat_authors(item, auth) for item in result[key]]
        message = result.get("message")
        if isinstance(message, dict):
            result["message"] = self._decorate_chat_authors(message, auth)
        return result

    def _public_tunnel_url(self) -> str:
        return self._exposure_service.public_url()

    def _chat_notification_url(self, alias: str, conversation_id: str = "") -> str:
        base_url = self._public_tunnel_url()
        if not base_url:
            return ""
        safe_alias = quote(str(alias or "").strip().lower() or "main", safe="")
        path = f"/bots/{safe_alias}/chat"
        if conversation_id:
            path = f"{path}?{urlencode({'conversation_id': conversation_id})}"
        return f"{base_url}{path}"

    def chat_public_url(self, alias: str, conversation_id: str = "") -> str:
        return self._chat_notification_url(alias, conversation_id)

    def _extract_chat_notification_payload(
        self,
        *,
        alias: str,
        agent_id: str,
        data: dict[str, Any],
        account_id: str = "",
        fallback_status: str = "success",
        chat_session: Any = None,
    ) -> dict[str, Any]:
        message = data.get("message") if isinstance(data.get("message"), dict) else {}
        session = data.get("session") if isinstance(data.get("session"), dict) else {}
        meta = message.get("meta") if isinstance(message.get("meta"), dict) else {}
        completion_state = str(meta.get("completion_state") or "").strip().lower()
        state = str(message.get("state") or "").strip().lower()
        status = "error" if fallback_status == "error" or completion_state in {"error", "failed"} or state == "error" else "success"
        conversation_id = str(
            session.get("active_conversation_id")
            or data.get("conversation_id")
            or data.get("conversationId")
            or message.get("conversation_id")
            or ""
        ).strip()
        message_id = str(message.get("id") or data.get("message_id") or data.get("messageId") or "").strip()
        if not message_id and not conversation_id:
            message_id = str(data.get("id") or data.get("code") or f"event_{uuid.uuid4().hex}")
        preview = str(
            data.get("output")
            or message.get("content")
            or data.get("preview")
            or data.get("message")
            or ""
        ).strip()
        if completion_state == "cancelled":
            status = "cancelled"
        terminal_at = str(
            message.get("updated_at")
            or message.get("updatedAt")
            or meta.get("terminal_at")
            or data.get("terminal_at")
            or data.get("terminalAt")
            or data.get("completed_at")
            or data.get("completedAt")
            or ""
        ).strip()
        endless_group_id = str(
            meta.get("endless_group_id")
            or message.get("endless_group_id")
            or data.get("endless_group_id")
            or data.get("endlessGroupId")
            or ""
        ).strip()
        endless_completion_token = str(
            meta.get("endless_completion_token")
            or message.get("endless_completion_token")
            or data.get("endless_completion_token")
            or data.get("completion_token")
            or ""
        ).strip()
        payload = {
            "bot_alias": alias,
            "agent_id": agent_id,
            "conversation_id": conversation_id,
            "message_id": message_id,
            "status": status,
            "preview": preview,
            "elapsed_seconds": data.get("elapsed_seconds"),
            "url": self._chat_notification_url(alias, conversation_id),
            "terminal_at": terminal_at,
        }
        if chat_session is not None and getattr(chat_session, "web_session_id", ""):
            payload["session_id"] = str(chat_session.web_session_id)
            payload["session_title"] = str(getattr(chat_session, "web_session_title", "") or "")
        if endless_group_id:
            completion_identity = terminal_at or endless_completion_token
            if completion_identity:
                payload["dedupe_key"] = ":".join(
                    [
                        "endless",
                        str(account_id or ""),
                        str(alias or ""),
                        str(agent_id or "main"),
                        conversation_id,
                        endless_group_id,
                        completion_identity,
                    ]
                )
        return payload

    async def _safe_notify_chat_terminal_event(
        self,
        *,
        auth: AuthContext,
        alias: str,
        agent_id: str,
        data: dict[str, Any],
        fallback_status: str = "success",
        chat_session: Any = None,
    ) -> None:
        try:
            payload = self._extract_chat_notification_payload(
                alias=alias,
                agent_id=agent_id,
                data=data,
                account_id=auth.account_id,
                fallback_status=fallback_status,
                chat_session=chat_session,
            )
            if payload.get("status") == "cancelled":
                return
            try:
                bot_name = self.manager.get_profile(alias).display_name
            except (KeyError, ValueError):
                bot_name = ""
            await self._notification_service.notify_chat_completed(
                account_id=auth.account_id,
                user_id=auth.user_id,
                bot_name=bot_name,
                **payload,
            )
        except Exception as exc:
            logger.warning("聊天完成通知失败 alias=%s user_id=%s error=%s", alias, auth.user_id, exc)

    def _schedule_chat_terminal_event(
        self,
        *,
        auth: AuthContext,
        alias: str,
        agent_id: str,
        data: dict[str, Any],
        fallback_status: str = "success",
        chat_session: Any = None,
    ) -> None:
        task = asyncio.create_task(
            self._safe_notify_chat_terminal_event(
                auth=auth,
                alias=alias,
                agent_id=agent_id,
                data=data,
                fallback_status=fallback_status,
                chat_session=chat_session,
            )
        )
        self._notification_tasks.add(task)

        def discard_task(done_task: asyncio.Task[Any]) -> None:
            self._notification_tasks.discard(done_task)
            try:
                done_task.result()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("聊天完成通知任务失败 alias=%s user_id=%s error=%s", alias, auth.user_id, exc)

        task.add_done_callback(discard_task)

    async def get_agents_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_BOT_STATUS)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": list_agents(self.manager, alias, auth.user_id)})

    async def get_cluster_status_view(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_VIEW_BOT_STATUS)
        alias = self._manager_alias(request)
        # The status probes each CLI (`<cli> mcp get`), which can take seconds.
        data = await asyncio.to_thread(get_cluster_status, self.manager, alias)
        return _json({"ok": True, "data": data})

    async def get_cluster_run_tasks_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        run_id = request.match_info.get("run_id", "")
        raw_task_ids = request.query.get("task_ids", "")
        task_ids = [item.strip() for item in raw_task_ids.split(",") if item.strip()] if raw_task_ids else None
        include_output = request.query.get("include_output", "1") not in {"0", "false", "False"}
        include_messages = request.query.get("include_messages", "0") in {"1", "true", "True"}
        try:
            message_limit = int(request.query.get("message_limit", "20"))
        except ValueError:
            message_limit = 20
        data = get_cluster_task_status(
            self.manager,
            alias,
            self._chat_user_id(auth),
            run_id,
            task_ids=task_ids,
            include_output=include_output,
            include_messages=include_messages,
            message_limit=message_limit,
        )
        return _json({"ok": True, "data": data})

    async def post_cluster_setup_prepare(self, request: web.Request) -> web.Response:
        await self._with_cluster_bot_config_access(request)
        alias = self._manager_alias(request)
        # Setup writes the MCP launcher and per-CLI configuration files.
        data = await asyncio.to_thread(prepare_cluster_setup, self.manager, alias)
        return _json({"ok": True, "data": data})

    async def post_cluster_config(self, request: web.Request) -> web.Response:
        await self._with_cluster_bot_config_access(request)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        return _json({"ok": True, "data": await update_cluster_config(self.manager, alias, dict(body or {}))})

    async def cluster_mcp_ping(self, request: web.Request) -> web.Response:
        verify_cluster_mcp_request(request.headers)
        return _json({"ok": True, "data": {"status": "ok"}})

    async def cluster_mcp_tool(self, request: web.Request) -> web.Response:
        verify_cluster_mcp_request(request.headers)
        run_id = request.headers.get("X-TCB-Cluster-Run-Id", "")
        tool_name = request.match_info.get("tool_name", "")
        body = await self._parse_json(request)
        data = await handle_cluster_mcp_tool(
            self.manager, run_id, tool_name, dict(body or {}), tier_editor=request.headers.get(TIER_EDITOR_HEADER, ""),
        )
        return _json({"ok": True, "data": data})

    async def post_chat(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        task_mode = str(body.get("task_mode") or "").strip()
        task_payload = body.get("task_payload")
        visible_text = body.get("visible_text")
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        scope = await self._chat_request_scope(request, alias, auth, body)
        cluster_enabled = bool(body.get("cluster"))
        mentions = body.get("mentions") if isinstance(body.get("mentions"), list) else []
        chat_user_id = self._chat_user_id(auth)
        actor = self._chat_actor(auth)
        allow_unsafe_cli = CAP_RUN_UNSAFE_CLI in auth.capabilities
        try:
            if task_mode or isinstance(task_payload, dict) or visible_text is not None:
                data = await run_chat(
                    self.manager,
                    alias,
                    chat_user_id,
                    body.get("message", ""),
                    task_mode=task_mode or "standard",
                    task_payload=dict(task_payload) if isinstance(task_payload, dict) else None,
                    visible_text=str(visible_text) if visible_text is not None else None,
                    **scope,
                    cluster=cluster_enabled,
                    mentions=mentions,
                    execution_mode=execution_mode,
                    actor=actor,
                    allow_unsafe_cli=allow_unsafe_cli,
                    allow_cluster_tier_edit=self._can_configure_bot(auth),
                )
            else:
                data = await run_chat(
                    self.manager,
                    alias,
                    chat_user_id,
                    body.get("message", ""),
                    **scope,
                    cluster=cluster_enabled,
                    mentions=mentions,
                    execution_mode=execution_mode,
                    actor=actor,
                    allow_unsafe_cli=allow_unsafe_cli,
                    allow_cluster_tier_edit=self._can_configure_bot(auth),
                )
        except Exception as exc:
            self._schedule_chat_terminal_event(
                auth=auth,
                alias=alias,
                agent_id=scope["agent_id"],
                data={"output": str(exc), "elapsed_seconds": 0},
                fallback_status="error",
                chat_session=self._scope_chat_session(scope),
            )
            raise
        self._schedule_chat_terminal_event(
            auth=auth, alias=alias, agent_id=scope["agent_id"], data=data,
            chat_session=self._scope_chat_session(scope),
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def post_chat_steer(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        raw_turn_id = body.get("turn_id", body.get("turnId", ""))
        if not isinstance(raw_turn_id, str) or not raw_turn_id.strip():
            raise WebApiError(400, "missing_turn_id", "缺少 turn_id")
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        scope = await self._chat_request_scope(request, alias, auth, body)
        visible_text = body.get("visible_text")
        raw_conversation_id = body.get("conversation_id", body.get("conversationId", ""))
        raw_session_epoch = body.get("session_epoch", body.get("sessionEpoch"))
        raw_codex_turn_id = body.get("codex_turn_id", body.get("codexTurnId", ""))
        raw_request_id = body.get("request_id", body.get("requestId", ""))
        if any(value is not None and not isinstance(value, (str, int))
               for value in (raw_conversation_id, raw_session_epoch, raw_codex_turn_id, raw_request_id)):
            raise WebApiError(400, "invalid_steering_binding", "追加消息绑定字段无效")
        data = await steer_chat(
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("message", ""),
            turn_id=raw_turn_id.strip(),
            visible_text=str(visible_text) if visible_text is not None else None,
            **scope,
            execution_mode=execution_mode,
            actor=self._chat_actor(auth),
            conversation_id=str(raw_conversation_id or ""),
            session_epoch=raw_session_epoch,
            codex_turn_id=str(raw_codex_turn_id or ""),
            request_id=str(raw_request_id or ""),
            allow_unsafe_cli=CAP_RUN_UNSAFE_CLI in auth.capabilities,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def post_chat_stream(self, request: web.Request) -> web.StreamResponse:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        task_mode = str(body.get("task_mode") or "").strip()
        task_payload = body.get("task_payload")
        visible_text = body.get("visible_text")
        endless_mode = bool(body.get("endless_mode") or body.get("endlessMode"))
        raw_endless_group_id = body.get("endless_group_id", body.get("endlessGroupId", ""))
        raw_endless_parent_message_id = body.get(
            "endless_parent_message_id",
            body.get("endlessParentMessageId", ""),
        )
        if raw_endless_group_id is None:
            raw_endless_group_id = ""
        if raw_endless_parent_message_id is None:
            raw_endless_parent_message_id = ""
        if not isinstance(raw_endless_group_id, str) or not isinstance(raw_endless_parent_message_id, str):
            raise WebApiError(400, "invalid_endless_binding", "无尽模式绑定字段必须是字符串")
        endless_group_id = raw_endless_group_id.strip()
        endless_parent_message_id = raw_endless_parent_message_id.strip()
        if len(endless_group_id) > 128 or len(endless_parent_message_id) > 128:
            raise WebApiError(400, "invalid_endless_binding", "无尽模式绑定字段过长")
        skip_input_translation = bool(body.get("skip_input_translation") or body.get("skipInputTranslation"))
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        scope = await self._chat_request_scope(request, alias, auth, body)
        cluster_enabled = bool(body.get("cluster"))
        mentions = body.get("mentions") if isinstance(body.get("mentions"), list) else []
        chat_user_id = self._chat_user_id(auth)
        actor = self._chat_actor(auth)
        allow_unsafe_cli = CAP_RUN_UNSAFE_CLI in auth.capabilities
        include_trace = CAP_VIEW_CHAT_TRACE in auth.capabilities
        stream_protocol_version = normalize_stream_protocol_version(
            body.get("stream_protocol_version", body.get("streamProtocolVersion"))
        )
        # Transport-only projection: persistence and other channels keep full trace events.
        compact_trace = str(body.get("trace_payload", body.get("tracePayload")) or "").strip().lower() == "compact"

        stream_kwargs: dict[str, Any] = {
            "allow_unsafe_cli": allow_unsafe_cli,
            "allow_cluster_tier_edit": self._can_configure_bot(auth),
            "include_trace": include_trace,
            "stream_protocol_version": stream_protocol_version,
        }
        if execution_mode:
            stream_kwargs["execution_mode"] = execution_mode
        if scope["agent_id"] != "main" or "target" in scope:
            stream_kwargs.update(scope)
        if cluster_enabled:
            stream_kwargs["cluster"] = True
            stream_kwargs["mentions"] = mentions
        if task_mode or isinstance(task_payload, dict) or visible_text is not None:
            stream_kwargs.update({
                "task_mode": task_mode or "standard",
                "task_payload": dict(task_payload) if isinstance(task_payload, dict) else None,
                "visible_text": str(visible_text) if visible_text is not None else None,
            })
        if endless_mode:
            stream_kwargs["endless_mode"] = True
            if endless_group_id:
                stream_kwargs["endless_group_id"] = endless_group_id
            if endless_parent_message_id:
                stream_kwargs["endless_parent_message_id"] = endless_parent_message_id
        if skip_input_translation:
            stream_kwargs["skip_input_translation"] = True
        event_stream = stream_chat(
            self.manager,
            alias,
            chat_user_id,
            body.get("message", ""),
            **stream_kwargs,
            actor=actor,
        )
        # The handler owns the socket. A single server task owns the turn, even if
        # the socket disappears during the handshake or while waiting for an event.
        # The turn never waits for the socket: frames go to a bounded per-viewer outbox
        # that the handler drains, so a slow or half-open viewer cannot stall the CLI.
        outbox = _SseOutbox(max_bytes=SSE_OUTBOX_MAX_BYTES, max_events=SSE_OUTBOX_MAX_EVENTS)
        loop = asyncio.get_running_loop()
        connected = True
        writing = True
        last_write_at = loop.time()
        abort_handle: asyncio.TimerHandle | None = None

        def abort_if_writer_stuck() -> None:
            # A viewer that is still receiving (slowly) keeps its connection.
            nonlocal abort_handle
            abort_handle = None
            if not writing:
                return
            remaining = last_write_at + SSE_WRITER_GRACE_SECONDS - loop.time()
            if remaining > 0:
                abort_handle = loop.call_later(remaining, abort_if_writer_stuck)
                return
            logger.debug("Web SSE 写入停滞，关闭连接: alias=%s user_id=%s", alias, auth.user_id)
            _abort_request_transport(request)

        def abort_stuck_writer_later() -> None:
            # A write blocked on a dead connection must not outlive the turn forever.
            # Once the handler returned, the connection may already serve another request.
            nonlocal abort_handle
            if writing and abort_handle is None:
                abort_handle = loop.call_later(SSE_WRITER_GRACE_SECONDS, abort_if_writer_stuck)

        def deliver(event: dict[str, Any]) -> None:
            nonlocal connected
            if compact_trace and event.get("type") == "trace":
                event = {**event, "event": compact_trace_event(event.get("event"))}
            encoded_event = _format_sse(event["type"], event)
            if event.get("sequence") is not None:
                encoded_event = f"id: {int(event['sequence'])}\n".encode("ascii") + encoded_event
            if not outbox.put(
                encoded_event,
                coalesce_key=_sse_status_coalesce_key(event),
                is_status=event.get("type") == "status",
            ):
                # The viewer fell too far behind: stop serving it, as if it had disconnected.
                connected = False
                logger.info("Web SSE 客户端积压过多，停止推送: alias=%s user_id=%s", alias, auth.user_id)
                abort_stuck_writer_later()

        async def consume_stream() -> None:
            try:
                async for event in event_stream:
                    event_type = event.get("type")
                    notify_terminal = event_type in {"done", "error"}
                    if not connected and (endless_mode or not notify_terminal):
                        continue
                    event = self._decorate_chat_authors(event, auth)
                    if notify_terminal:
                        self._schedule_chat_terminal_event(
                            auth=auth, alias=alias, agent_id=scope["agent_id"],
                            data=event,
                            fallback_status="error" if event_type == "error" else "success",
                            chat_session=self._scope_chat_session(scope),
                        )
                    if connected:
                        deliver(event)
            finally:
                close_event_stream = getattr(event_stream, "aclose", None)
                if callable(close_event_stream):
                    await close_event_stream()

        def stream_finished(task: asyncio.Task[None]) -> None:
            self._chat_stream_tasks.discard(task)
            outbox.close()
            abort_stuck_writer_later()
            if not task.cancelled():
                error = task.exception()
                if error is not None and not connected:
                    logger.warning("后台收尾聊天流失败 alias=%s user_id=%s error=%s", alias, auth.user_id, error)

        response = web.StreamResponse(status=200, headers=_sse_headers())
        task = asyncio.create_task(consume_stream(), name=f"chat-stream-{alias}-{chat_user_id}")
        self._chat_stream_tasks.add(task)
        task.add_done_callback(stream_finished)
        try:
            await response.prepare(request)
            await response.write(b": ready\n\n")
            last_write_at = loop.time()
            while not outbox.overflowed:
                if outbox.has_frames:
                    await response.write(outbox.take())
                    last_write_at = loop.time()
                    continue
                if outbox.closed:
                    break
                idle_seconds = loop.time() - last_write_at
                if idle_seconds >= SSE_KEEPALIVE_INTERVAL_SECONDS:
                    await response.write(_SSE_KEEPALIVE_FRAME)
                    last_write_at = loop.time()
                    continue
                await outbox.wait(SSE_KEEPALIVE_INTERVAL_SECONDS - idle_seconds)
            if not outbox.overflowed:
                task.result()
            # A dropped viewer gets a plain end of stream without a terminal event.
            await response.write_eof()
        except (ClientConnectionResetError, ConnectionResetError, BrokenPipeError):
            logger.debug("Web SSE 客户端已断开: alias=%s user_id=%s", alias, auth.user_id)
        finally:
            connected = False
            writing = False
            outbox.discard()
            if abort_handle is not None:
                abort_handle.cancel()
        return response

    # Queued chat messages ---------------------------------------------------
    # A message sent while its session is busy waits on the session and the host starts
    # it later (bot/web/chat_queue.py), so no page has to stay open for it.

    def _start_chat_queue(self) -> None:
        dispatcher = ChatQueueDispatcher(
            authorize=self._authorize_queued_chat,
            start_stream=self._start_queued_chat_stream,
            observe=self._observe_queued_chat_event,
        )
        self._chat_queue = dispatcher
        install_chat_queue_dispatcher(dispatcher)

    async def _stop_chat_queue(self) -> None:
        dispatcher = getattr(self, "_chat_queue", None)
        if dispatcher is None:
            return
        self._chat_queue = None
        uninstall_chat_queue_dispatcher(dispatcher)
        await dispatcher.close()

    @staticmethod
    def _chat_queue_author(auth: AuthContext) -> dict[str, Any]:
        return {
            "user_id": auth.user_id,
            "account_id": auth.account_id,
            "username": auth.username,
            "role": auth.role,
            "is_local_admin": auth.is_local_admin,
        }

    async def _authorize_queued_chat(self, session: Any, entry: dict[str, Any]) -> AuthContext:
        """Re-check the queuing account: its rights may have changed since it queued."""
        author = entry["author"]
        capabilities = await asyncio.to_thread(self.account_capabilities, author["account_id"])
        if not capabilities or CAP_CHAT_SEND not in capabilities:
            raise WebApiError(403, "chat_queue_forbidden", "排队账号已没有发送消息的权限")
        auth = AuthContext(
            user_id=author["user_id"],
            token_used=False,
            account_id=author["account_id"],
            username=author["username"],
            role=author["role"],
            capabilities=set(capabilities),
            is_local_admin=bool(author["is_local_admin"]),
        )
        if not self._can_operate_bot(auth, session.bot_alias):
            raise WebApiError(403, "chat_queue_forbidden", "排队账号已无权使用此 Bot")
        return auth

    async def _start_queued_chat_stream(self, session: Any, entry: dict[str, Any], auth: AuthContext):
        alias = session.bot_alias
        kwargs: dict[str, Any] = {
            "actor": self._chat_actor(auth),
            "allow_unsafe_cli": CAP_RUN_UNSAFE_CLI in auth.capabilities,
            "allow_cluster_tier_edit": self._can_configure_bot(auth),
            "include_trace": False,
            "expected_conversation_id": entry["conversation_id"] or None,
        }
        if entry["task_mode"] != "standard":
            kwargs["task_mode"] = entry["task_mode"]
        if session.web_session_id:
            kwargs["target"] = await run_chat_store_io(
                chat_targets.resolve_named_chat_target, self.manager, alias, session.user_id, session.web_session_id,
            )
        return stream_chat(self.manager, alias, session.user_id, compose_queued_message(entry), **kwargs)

    def _observe_queued_chat_event(self, session: Any, auth: AuthContext, event: dict[str, Any]) -> None:
        event_type = event.get("type")
        # Like a streamed send, the default chat and every named chat notify their result.
        if event_type not in {"done", "error"}:
            return
        self._schedule_chat_terminal_event(
            auth=auth, alias=session.bot_alias, agent_id="main",
            data=self._decorate_chat_authors(event, auth),
            fallback_status="error" if event_type == "error" else "success",
            chat_session=session,
        )

    async def _chat_queue_session(
        self, request: web.Request, alias: str, auth: AuthContext, body: dict[str, Any] | None,
    ) -> Any:
        scope = await self._chat_request_scope(request, alias, auth, body)
        if "target" in scope:
            return scope["target"].session
        if scope["agent_id"] != "main":
            raise WebApiError(400, "invalid_agent_id", "只能给主 Agent 排队消息")
        _profile, _agent, session = await run_chat_store_io(
            get_chat_session_for_alias, self.manager, alias, self._chat_user_id(auth), "main",
        )
        return session

    async def post_chat_queue(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        session = await self._chat_queue_session(request, alias, auth, body)
        raw_task_mode = body.get("task_mode", body.get("taskMode"))
        state = enqueue_chat_message(
            session,
            text=body.get("message", ""),
            attachments=body.get("attachments"),
            task_mode=raw_task_mode if raw_task_mode not in (None, "") else None,
            author=self._chat_queue_author(auth),
        )
        return _json({"ok": True, "data": {"chat_queue": state}})

    async def delete_chat_queue(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        session = await self._chat_queue_session(request, alias, auth, None)
        removed, state = cancel_queued_chat_message(session, expected_id=str(request.query.get("id") or "").strip())
        return _json({"ok": True, "data": {"removed": removed, "chat_queue": state}})

    async def post_chat_queue_retry(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        session = await self._chat_queue_session(request, alias, auth, body)
        state = retry_queued_chat_message(session, expected_id=str(body.get("id") or "").strip())
        return _json({"ok": True, "data": {"chat_queue": state}})

    async def post_exec(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await execute_shell_command(self.manager, alias, auth.user_id, body.get("command", ""))
        return _json({"ok": True, "data": data})

    def _resolve_terminal_owner_id(self, value: object) -> str:
        owner_id = str(value or "").strip()
        if owner_id:
            return owner_id
        logger.warning("终端请求缺少 owner_id，回退默认 owner=%s", DEFAULT_TERMINAL_OWNER_ID)
        return DEFAULT_TERMINAL_OWNER_ID

    def _resolve_terminal_shell(self, value: object) -> str:
        configured_shell = WEB_TERMINAL_SHELL_PATH.strip()
        if configured_shell:
            return configured_shell
        default_shell = get_default_shell()
        shell_type = str(value or default_shell).strip() or default_shell
        if shell_type == "auto":
            return default_shell
        return shell_type

    def _terminal_launch_error(self, exc: TerminalLaunchError) -> WebApiError:
        message = str(exc).strip() or "终端 shell 启动失败"
        return WebApiError(400, "terminal_launch_failed", message)

    def _request_log_path(self, request: web.Request) -> str:
        return request.path_qs.split("?", 1)[0]

    async def get_terminal_ws_probe(self, request: web.Request) -> web.Response:
        origin_allowed = _is_request_origin_allowed(request)
        token_info = _extract_auth_token_info(request)
        has_token = bool(token_info.token and token_info.source != AUTH_TOKEN_SOURCE_QUERY)
        auth_status = "not_checked"
        auth_error = ""
        try:
            await self._with_capability(request, CAP_TERMINAL_EXEC)
            auth_status = "ok"
        except WebApiError as exc:
            auth_status = f"error:{exc.code}"
            auth_error = exc.message

        upgrade_hint = "not_websocket_probe"
        if str(request.headers.get("Upgrade") or "").lower() == "websocket":
            upgrade_hint = "websocket_upgrade_reached_probe"

        data = {
            "path": self._request_log_path(request),
            "configured_base_path": self._web_base_path(),
            "has_token": has_token,
            "token_source": token_info.source,
            "auth_status": auth_status,
            "auth_error": auth_error,
            "origin_allowed": origin_allowed,
            "origin": request.headers.get("Origin", ""),
            "host": request.headers.get("Host", ""),
            "forwarded_host": request.headers.get("X-Forwarded-Host", ""),
            "forwarded_proto": request.headers.get("X-Forwarded-Proto", ""),
            "upgrade_hint": upgrade_hint,
        }
        logger.debug(
            "终端 WebSocket 探针 path=%s auth=%s origin_allowed=%s host=%s origin=%s forwarded_host=%s forwarded_proto=%s",
            data["path"],
            auth_status,
            origin_allowed,
            data["host"],
            data["origin"],
            data["forwarded_host"],
            data["forwarded_proto"],
        )
        return _json({"ok": True, "data": data})

    async def get_terminal_session(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        owner_id = self._resolve_terminal_owner_id(request.query.get("owner_id"))
        data = await self._terminal_manager.get_snapshot(auth.user_id, owner_id)
        return _json({"ok": True, "data": data})

    async def post_terminal_create(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        body = await self._parse_json(request)
        remote_response = await remote_routes.create_terminal(self, request, auth, body, _parse_terminal_size(body))
        if remote_response is not None:
            return remote_response
        owner_id = self._resolve_terminal_owner_id(body.get("owner_id"))
        shell_type = self._resolve_terminal_shell(body.get("shell"))
        raw_cwd = str(body.get("cwd") or os.getcwd()).strip() or os.getcwd()
        cwd = os.path.abspath(os.path.expanduser(raw_cwd))
        if not os.path.isdir(cwd):
            cwd = os.getcwd()
        size = _parse_terminal_size(body)
        try:
            data = await self._terminal_manager.create(
                auth.user_id,
                owner_id,
                cwd=cwd,
                shell_type=shell_type,
                cols=size[0] if size else None,
                rows=size[1] if size else None,
            )
        except TerminalLaunchError as exc:
            logger.warning("终端启动失败 owner=%s shell=%s cwd=%s: %s", owner_id, shell_type, cwd, exc)
            raise self._terminal_launch_error(exc) from exc
        return _json({"ok": True, "data": data})

    async def post_terminal_rebuild(self, request: web.Request) -> web.Response:
        """Compatibility endpoint for older clients; new clients create a fresh tab."""
        return await self.post_terminal_create(request)

    async def post_terminal_close(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        body = await self._parse_json(request)
        owner_id = self._resolve_terminal_owner_id(body.get("owner_id"))
        data = await self._terminal_manager.close(auth.user_id, owner_id)
        return _json({"ok": True, "data": data})

    async def get_terminal_stream(self, request: web.Request) -> web.StreamResponse:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        owner_id = self._resolve_terminal_owner_id(request.query.get("owner_id"))
        from_seq = int(request.query.get("from_seq") or 0)
        protocol_version = 2 if str(request.query.get("protocol") or request.query.get("version") or "1") == "2" else 1
        request_path = self._request_log_path(request)
        logger.debug(
            "终端 HTTP stream attach 开始 path=%s user_id=%s owner=%s from_seq=%s",
            request_path,
            auth.user_id,
            owner_id,
            from_seq,
        )
        queue = None
        try:
            queue, snapshot = await self._terminal_manager.attach(
                auth.user_id,
                owner_id,
                from_seq=from_seq,
                protocol_version=protocol_version,
            )
        except TerminalNotRunningError as exc:
            logger.warning(
                "终端 HTTP stream attach 失败，终端未启动 user_id=%s owner=%s path=%s: %s",
                auth.user_id,
                owner_id,
                request_path,
                exc,
            )
            raise WebApiError(409, "terminal_not_running", str(exc)) from exc

        response = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
        await response.prepare(request)

        client_disconnected = False
        try:
            await response.write(
                _format_sse(
                    "ready",
                    {
                        "pty_mode": snapshot.get("pty_mode"),
                        "connection_text": snapshot.get("connection_text"),
                        "last_seq": snapshot.get("last_seq"),
                        "stream_id": snapshot.get("stream_id"),
                        "protocol_version": protocol_version,
                    },
                )
            )
            logger.debug(
                "终端 HTTP stream attach 成功 user_id=%s owner=%s pty=%s last_seq=%s",
                auth.user_id,
                owner_id,
                snapshot.get("pty_mode"),
                snapshot.get("last_seq"),
            )
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    await response.write(_format_sse("ping", {"ts": int(time.time())}))
                    continue
                if data is TERMINAL_CLIENT_EOF:
                    await response.write(_format_sse("closed", {"reason": "terminal_closed"}))
                    break
                if isinstance(data, TerminalDelivery):
                    event_name = "closed" if data.kind == "eof" else "gap" if data.kind == "gap" else "output"
                    envelope = {
                        "stream_id": data.stream_id,
                        "kind": data.kind,
                        "sequence": data.sequence,
                        "data": base64.b64encode(data.payload).decode("ascii"),
                        "encoding": "base64",
                        "gap_from": data.gap_from,
                        "gap_to": data.gap_to,
                        "snapshot_required": data.snapshot_required,
                        "reason": data.reason,
                    }
                    await response.write(
                        f"id: {data.sequence}\n".encode("ascii")
                        + _format_sse(event_name, envelope)
                    )
                    continue
                if not isinstance(data, bytes):
                    continue
                await response.write(
                    _format_sse(
                        "output",
                        {
                            "data": base64.b64encode(data).decode("ascii"),
                            "encoding": "base64",
                        },
                    )
                )
        except _CLIENT_DISCONNECT_ERRORS:
            client_disconnected = True
            logger.debug("终端 HTTP stream 客户端已断开，停止转发输出: owner=%s", owner_id)
        except Exception as exc:
            logger.exception("终端 HTTP stream 转发失败: owner=%s", owner_id)
            try:
                await response.write(
                    _format_sse(
                        "error",
                        {"code": "terminal_stream_error", "message": str(exc).strip() or "终端流异常"},
                    )
                )
                await response.write(_format_sse("closed", {"reason": "terminal_stream_error"}))
            except _CLIENT_DISCONNECT_ERRORS:
                client_disconnected = True
        finally:
            if queue is not None:
                await self._terminal_manager.detach(auth.user_id, owner_id, queue)
            if not client_disconnected:
                try:
                    await response.write_eof()
                except _CLIENT_DISCONNECT_ERRORS:
                    pass
        return response

    async def post_terminal_input(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        body = await self._parse_json(request)
        owner_id = self._resolve_terminal_owner_id(body.get("owner_id"))
        input_type = str(body.get("type") or "input").strip()
        try:
            if input_type == "resize":
                size = _parse_terminal_size(body)
                if size is not None:
                    await self._terminal_manager.resize(auth.user_id, owner_id, *size)
                return _json({"ok": True, "data": {"accepted": size is not None}})
            data = str(body.get("data") or "").encode("utf-8")
            await self._terminal_manager.write_input(auth.user_id, owner_id, data)
        except TerminalNotRunningError as exc:
            raise WebApiError(409, "terminal_not_running", str(exc)) from exc
        return _json({"ok": True, "data": {"accepted": True}})

    async def get_terminal_actions_config(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        alias = self._manager_alias(request)
        data = get_terminal_actions_config(self.manager, alias, auth)
        return _json({"ok": True, "data": data})

    async def put_terminal_actions_config(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = save_terminal_actions_config_for_bot(self.manager, alias, auth, dict(body or {}))
        return _json({"ok": True, "data": data})

    async def post_run_terminal_action(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_TERMINAL_EXEC)
        alias = self._manager_alias(request)
        action_id = request.match_info.get("action_id", "").strip()
        body = await self._parse_json(request)
        owner_id = self._resolve_terminal_owner_id(body.get("ownerId") or body.get("owner_id"))
        action = resolve_terminal_action_for_bot(
            self.manager,
            alias,
            auth,
            action_id,
            confirmed=bool(body.get("confirmed", False)),
        )
        snapshot = await self._terminal_manager.get_snapshot(auth.user_id, owner_id)
        started_terminal = False
        if not snapshot.get("started"):
            shell_type = self._resolve_terminal_shell(body.get("shell"))
            size = _parse_terminal_size(body)
            try:
                snapshot = await self._terminal_manager.create(
                    auth.user_id,
                    owner_id,
                    cwd=action.resolved_cwd,
                    shell_type=shell_type,
                    cols=size[0] if size else None,
                    rows=size[1] if size else None,
                )
            except TerminalLaunchError as exc:
                logger.warning(
                    "终端快捷命令启动失败 owner=%s action=%s shell=%s cwd=%s: %s",
                    owner_id,
                    action.id,
                    shell_type,
                    action.resolved_cwd,
                    exc,
                )
                raise self._terminal_launch_error(exc) from exc
            started_terminal = True
        await self._terminal_manager.write_input(auth.user_id, owner_id, f"{action.command}\r\n".encode("utf-8"))
        return _json(
            {
                "ok": True,
                "data": {
                    "actionId": action.id,
                    "command": action.command,
                    "cwd": action.resolved_cwd,
                    "startedTerminal": started_terminal,
                    "snapshot": snapshot,
                },
            }
        )

    async def terminal_ws(self, request: web.Request) -> web.WebSocketResponse:
        logger.debug(
            "终端 WebSocket 请求到达 path=%s host=%s origin=%s forwarded_host=%s forwarded_proto=%s upgrade=%s has_token=%s remote=%s",
            self._request_log_path(request),
            request.headers.get("Host", ""),
            request.headers.get("Origin", ""),
            request.headers.get("X-Forwarded-Host", ""),
            request.headers.get("X-Forwarded-Proto", ""),
            request.headers.get("Upgrade", ""),
            bool(_extract_auth_token_info(request).token),
            request.remote or "",
        )
        auth = await self._with_websocket_capability(request, CAP_TERMINAL_EXEC)
        request_path = self._request_log_path(request)
        logger.debug(
            "终端 WebSocket 鉴权通过 path=%s user_id=%s account=%s capability=%s",
            request_path,
            auth.user_id,
            auth.account_id,
            CAP_TERMINAL_EXEC in auth.capabilities,
        )
        ws = web.WebSocketResponse(heartbeat=30.0)
        await ws.prepare(request)
        self._terminal_sockets.add(ws)
        current_task = asyncio.current_task()
        if current_task is not None:
            self._terminal_tasks.add(current_task)

        owner_id = ""
        queue = None
        tasks: list[asyncio.Task[Any]] = []
        try:
            try:
                init_message = await asyncio.wait_for(ws.receive(), timeout=10)
            except asyncio.TimeoutError:
                logger.warning(
                    "终端 WebSocket 初始化超时 path=%s user_id=%s",
                    request_path,
                    auth.user_id,
                )
                await ws.close(code=WSCloseCode.POLICY_VIOLATION, message=b"terminal init timeout")
                return ws
            if init_message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                logger.debug(
                    "终端 WebSocket 初始化前关闭 path=%s user_id=%s type=%s",
                    request_path,
                    auth.user_id,
                    init_message.type,
                )
                return ws
            init_data: dict[str, Any] = {}
            if init_message.type == WSMsgType.TEXT:
                try:
                    parsed = json.loads(init_message.data or "{}")
                    if isinstance(parsed, dict):
                        init_data = parsed
                except json.JSONDecodeError:
                    init_data = {}
            owner_id = self._resolve_terminal_owner_id(init_data.get("owner_id") or request.query.get("owner_id"))
            from_seq = int(init_data.get("from_seq") or request.query.get("from_seq") or 0)
            protocol_version = 2 if int(init_data.get("protocol_version") or init_data.get("version") or 1) >= 2 else 1
            logger.debug(
                "终端 WebSocket attach 开始 path=%s user_id=%s owner=%s from_seq=%s",
                request_path,
                auth.user_id,
                owner_id,
                from_seq,
            )
            queue, snapshot = await self._terminal_manager.attach(
                auth.user_id,
                owner_id,
                from_seq=from_seq,
                protocol_version=protocol_version,
            )
            try:
                await ws.send_json({
                    "pty_mode": snapshot.get("pty_mode"),
                    "connection_text": snapshot.get("connection_text"),
                    "stream_id": snapshot.get("stream_id"),
                    "last_seq": snapshot.get("last_seq"),
                    "protocol_version": protocol_version,
                })
            except _CLIENT_DISCONNECT_ERRORS:
                logger.debug("终端 WebSocket 客户端在初始化完成前断开: owner=%s", owner_id)
                return ws
            logger.debug(
                "终端 WebSocket attach 成功 user_id=%s owner=%s pty=%s last_seq=%s",
                auth.user_id,
                owner_id,
                snapshot.get("pty_mode"),
                snapshot.get("last_seq"),
            )

            async def forward_output() -> None:
                while True:
                    data = await queue.get()
                    if data is TERMINAL_CLIENT_EOF:
                        break
                    try:
                        if isinstance(data, TerminalDelivery):
                            if data.kind in {"gap", "eof"}:
                                await ws.send_json(
                                    {
                                        "type": "closed" if data.kind == "eof" else "gap",
                                        "stream_id": data.stream_id,
                                        "sequence": data.sequence,
                                        "gap_from": data.gap_from,
                                        "gap_to": data.gap_to,
                                        "snapshot_required": data.snapshot_required,
                                        "reason": data.reason,
                                    }
                                )
                            else:
                                await ws.send_bytes(encode_terminal_ws_v2(data))
                        elif isinstance(data, bytes):
                            await ws.send_bytes(data)
                    except _CLIENT_DISCONNECT_ERRORS:
                        logger.debug("终端 WebSocket 客户端已断开，停止转发输出: owner=%s", owner_id)
                        break

            async def forward_input() -> None:
                while not ws.closed:
                    transport = request.transport
                    if transport is None or transport.is_closing():
                        break
                    message = await ws.receive()
                    if message.type == WSMsgType.BINARY:
                        await self._terminal_manager.write_input(auth.user_id, owner_id, message.data)
                        continue

                    if message.type == WSMsgType.TEXT:
                        text = message.data or ""
                        if text.startswith("{"):
                            try:
                                payload = json.loads(text)
                            except json.JSONDecodeError:
                                payload = None
                            if isinstance(payload, dict):
                                if payload.get("type") == "ping":
                                    continue
                                if payload.get("type") == "resize":
                                    size = _parse_terminal_size(payload)
                                    if size is not None:
                                        await self._terminal_manager.resize(auth.user_id, owner_id, *size)
                                    continue
                        await self._terminal_manager.write_input(auth.user_id, owner_id, text.encode("utf-8"))
                        await asyncio.sleep(0)
                        continue

                    if message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                        break

            tasks = [
                asyncio.create_task(forward_output()),
                asyncio.create_task(forward_input()),
            ]
            output_task, input_task = tasks
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

            if output_task in done and output_task.exception() is not None:
                input_task.cancel()
                await asyncio.gather(input_task, return_exceptions=True)
                output_task.result()
            elif output_task in done:
                input_task.cancel()
                await asyncio.gather(input_task, return_exceptions=True)
                await ws.close(code=WSCloseCode.OK, message=b"terminal closed")
            else:
                await input_task
                if not output_task.done():
                    output_task.cancel()
                await asyncio.gather(output_task, return_exceptions=True)
        except TerminalNotRunningError as exc:
            logger.warning(
                "终端 WebSocket attach 失败，终端未启动 user_id=%s owner=%s path=%s: %s",
                auth.user_id,
                owner_id or request.query.get("owner_id", ""),
                request_path,
                exc,
            )
            if not ws.closed:
                try:
                    await ws.send_json({"error": str(exc)})
                except Exception:
                    pass
        except Exception as exc:
            logger.exception("终端 WebSocket 处理失败: %s", exc)
            if not ws.closed:
                try:
                    await ws.send_json({"error": str(exc)})
                except Exception:
                    pass
        finally:
            self._terminal_sockets.discard(ws)
            if current_task is not None:
                self._terminal_tasks.discard(current_task)
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            if queue is not None and owner_id:
                await self._terminal_manager.detach(auth.user_id, owner_id, queue)

        return ws

    async def notifications_ws(self, request: web.Request) -> web.WebSocketResponse:
        auth = await self._with_websocket_auth(request)
        ws = web.WebSocketResponse(heartbeat=30.0)
        await ws.prepare(request)
        current_task = asyncio.current_task()
        if current_task is not None:
            self._notification_tasks.add(current_task)
        can_read_chat = bool({CAP_VIEW_BOT_STATUS, CAP_VIEW_CHAT_HISTORY} & set(auth.capabilities))
        connection = self._notification_service.register(
            account_id=auth.account_id,
            user_id=auth.user_id,
            username=auth.username,
            ws=ws,
            # Permissions are re-read per hint (briefly cached), so a revoked Bot stops receiving them.
            can_view_bot=lambda alias: can_read_chat and self._can_operate_bot(auth, alias),
        )
        try:
            hello: dict[str, Any] = {
                "type": "hello",
                "accountId": auth.account_id,
                "userId": auth.user_id,
                "username": auth.username,
            }
            if getattr(self, "_chat_sync_loop", None) is not None:
                # Clients that see this feature sync chats on `chat_sync` hints and poll slowly.
                hello["features"] = [NOTIFICATION_FEATURE_CHAT_SYNC]
            await ws.send_json(hello)
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    if message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                        break
                    continue
                try:
                    payload = json.loads(message.data or "{}")
                except json.JSONDecodeError:
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                message_type = str(payload.get("type") or "").strip()
                if message_type in {"hello", "heartbeat", "presence_update"}:
                    presence = payload.get("presence") if isinstance(payload.get("presence"), dict) else payload
                    self._notification_service.heartbeat(connection, presence)
                    await ws.send_json({"type": "heartbeat_ack"})
        except _CLIENT_DISCONNECT_ERRORS:
            pass
        except Exception as exc:
            logger.warning("通知 WebSocket 处理失败 account=%s error=%s", auth.account_id, exc)
        finally:
            self._notification_service.unregister(connection)
            if current_task is not None:
                self._notification_tasks.discard(current_task)
        return ws

    async def get_notification_settings(self, request: web.Request) -> web.Response:
        await self._with_auth(request)
        pushplus = self._notification_service.pushplus
        return _json({
            "ok": True,
            "data": {
                "chat_completion_notify_enabled": self._notification_service.enabled,
                "pushplus_enabled": bool(getattr(pushplus, "enabled", False)),
                "pushplus_configured": bool(str(getattr(pushplus, "token", "") or "").strip()),
                "pushplus_topic_configured": bool(str(getattr(pushplus, "topic", "") or "").strip()),
            },
        })

    async def post_pushplus_test(self, request: web.Request) -> web.Response:
        await self._with_auth(request)
        pushplus = self._notification_service.pushplus
        if not bool(getattr(pushplus, "enabled", False)):
            raise WebApiError(409, "pushplus_disabled", "PushPlus 未启用")
        if not str(getattr(pushplus, "token", "") or "").strip():
            raise WebApiError(409, "pushplus_not_configured", "PushPlus token 未配置")

        public_url = self._public_tunnel_url() or "未配置或未获取"
        content = "\n".join([
            "### PushPlus 测试推送",
            "",
            "如果你收到这条消息，说明 PushPlus 已可用。",
            "",
            f"- 公网网址: {public_url}",
        ])
        sent = await pushplus.send("PushPlus 测试推送", content)
        if not sent:
            raise WebApiError(502, "pushplus_test_failed", "PushPlus 测试推送失败")
        return _json({"ok": True, "data": {"sent": True}})

    async def get_pwd(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_FILE_TREE)
        alias = self._manager_alias(request)
        data = await asyncio.to_thread(get_working_directory, self.manager, alias, self._chat_user_id(auth))
        return _json({"ok": True, "data": data})

    async def get_ls(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_FILE_TREE)
        alias = self._manager_alias(request)
        target_path = request.query.get("path") or None
        include_child_counts = str(request.query.get("include_child_counts", "")).strip().lower() in {"1", "true", "yes", "on"}
        if auth.role == ROLE_GUEST:
            base_dir = (await asyncio.to_thread(
                get_working_directory, self.manager, alias, self._chat_user_id(auth),
            ))["working_dir"]
            data = await asyncio.to_thread(
                get_directory_listing,
                self.manager,
                alias,
                self._chat_user_id(auth),
                path=target_path,
                base_dir=base_dir,
                restrict_to_base_dir=True,
                include_child_counts=include_child_counts,
            )
            return _json({"ok": True, "data": data})
        data = await asyncio.to_thread(
            get_directory_listing,
            self.manager,
            alias,
            self._chat_user_id(auth),
            path=target_path,
            include_child_counts=include_child_counts,
        )
        return _json({"ok": True, "data": data})

    def _workspace_file_root(self, alias: str, auth: WebAuthSession) -> str:
        if auth.role == ROLE_GUEST:
            return get_working_directory(self.manager, alias, self._chat_user_id(auth))["working_dir"]
        return get_file_browser_directory(self.manager, alias, self._chat_user_id(auth))["working_dir"]

    async def get_workspace_quick_open(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        workspace = self._workspace_file_root(alias, auth)
        query = request.query.get("q", "")
        limit = int(request.query.get("limit", "50"))
        loop = asyncio.get_running_loop()
        data = await loop.run_in_executor(
            None,
            functools.partial(quick_open_files, workspace, query, limit=limit),
        )
        return _json({"ok": True, "data": data})

    async def get_workspace_search(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        workspace = self._workspace_file_root(alias, auth)
        query = request.query.get("q", "")
        limit = int(request.query.get("limit", "100"))
        loop = asyncio.get_running_loop()
        data = await loop.run_in_executor(
            None,
            functools.partial(search_workspace_text, workspace, query, limit=limit),
        )
        return _json({"ok": True, "data": data})

    async def get_workspace_outline(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        workspace = self._workspace_file_root(alias, auth)
        path = request.query.get("path", "")
        data = await asyncio.to_thread(build_file_outline, workspace, path)
        return _json({"ok": True, "data": data})

    async def get_workspace_language_servers(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        workspace = self._workspace_file_root(alias, auth)
        provider_id = str(request.query.get("provider") or "").strip().lower()
        should_prewarm = str(request.query.get("prewarm") or "").strip().lower() in {"1", "true", "yes", "on"}
        provider_label = _LANGUAGE_SERVER_PROVIDER_LABELS.get(provider_id, "")
        prewarm_error = ""
        if should_prewarm and provider_label:
            try:
                await self.language_server_manager.prewarm(
                    bot_alias=alias,
                    user_id=self._chat_user_id(auth),
                    workspace_root=workspace,
                    provider_id=provider_id,
                )
            except Exception as exc:
                logger.exception(
                    "%s 语言服务预热失败: bot=%s user_id=%s",
                    provider_label,
                    alias,
                    self._chat_user_id(auth),
                )
                prewarm_error = f"{provider_label} 语言服务启动失败"
        # 仅做发现；LanguageServerCatalog 不会调用安装器的 install，打开文件
        # 或轮询状态均不会触发下载。
        data = await asyncio.to_thread(self.language_server_catalog.api_snapshot)
        if isinstance(data, dict):
            providers = data.get("providers")
            if isinstance(providers, list):
                clangd_configuration: dict[str, str] | None = None
                if any(
                    isinstance(item, dict)
                    and str(item.get("id") or item.get("provider") or "").strip().lower() == "clangd"
                    for item in providers
                ):
                    try:
                        clangd_configuration = await asyncio.to_thread(describe_clangd_configuration, workspace)
                    except OSError:
                        logger.warning("读取 clangd 工程配置状态失败: bot=%s", alias, exc_info=True)
                decorated: list[object] = []
                for item in providers:
                    if not isinstance(item, dict):
                        decorated.append(item)
                        continue
                    item_provider_id = str(item.get("id") or item.get("provider") or "").strip().lower()
                    item_provider_label = _LANGUAGE_SERVER_PROVIDER_LABELS.get(item_provider_id, "")
                    if not item_provider_label:
                        decorated.append(item)
                        continue
                    runtime_status = self.language_server_manager.runtime_status(
                        bot_alias=alias,
                        user_id=self._chat_user_id(auth),
                        workspace_root=workspace,
                        provider_id=item_provider_id,
                    )
                    item_prewarm_error = prewarm_error if item_provider_id == provider_id else ""
                    runtime_state = (
                        "error"
                        if item_prewarm_error
                        else _safe_language_server_runtime_state((runtime_status or {}).get("state"))
                    )
                    runtime_message = item_prewarm_error or _language_server_runtime_message(
                        item_provider_label,
                        runtime_state,
                    )
                    implementation_supported = (runtime_status or {}).get("implementation_supported")
                    decorated.append(
                        {
                            **item,
                            **({"runtimeState": runtime_state} if runtime_state else {}),
                            **({"runtimeMessage": runtime_message} if runtime_message else {}),
                            **(
                                {"implementationSupported": implementation_supported}
                                if isinstance(implementation_supported, bool)
                                else {}
                            ),
                            **(
                                {"configuration": clangd_configuration}
                                if item_provider_id == "clangd" and clangd_configuration is not None
                                else {}
                            ),
                        }
                    )
                data = {**data, "providers": decorated}
        return _json({"ok": True, "data": data})

    async def post_workspace_language_server_restart(self, request: web.Request) -> web.Response:
        """Restart one caller-scoped language server without restarting Web."""

        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        path_provider_id = str(request.match_info.get("provider_id") or "").strip().lower()
        requested_provider_id = str(
            body.get("provider")
            or body.get("provider_id")
            or request.query.get("provider")
            or request.query.get("provider_id")
            or ""
        ).strip().lower()
        if path_provider_id and requested_provider_id and path_provider_id != requested_provider_id:
            raise WebApiError(400, "invalid_language_server_provider", "语言服务器 provider 不一致")
        provider_id = path_provider_id or requested_provider_id
        provider_label = _LANGUAGE_SERVER_PROVIDER_LABELS.get(provider_id, "")
        if not provider_label:
            raise WebApiError(400, "invalid_language_server_provider", "语言服务器 provider 无效")
        workspace = self._workspace_file_root(alias, auth)
        restart = getattr(self.language_server_manager, "restart_runtime", None)
        if not callable(restart):
            restart = getattr(self.language_server_manager, "restart_language_server", None)
        if not callable(restart):
            raise WebApiError(503, "language_server_restart_unavailable", "语言服务暂不支持单实例重启")
        try:
            result = await restart(
                bot_alias=alias,
                user_id=self._chat_user_id(auth),
                workspace_root=workspace,
                provider_id=provider_id,
            )
        except ValueError as exc:
            logger.warning("语言服务单实例重启参数无效: bot=%s provider=%s", alias, provider_id, exc_info=exc)
            raise WebApiError(400, "invalid_language_server_restart", "语言服务重启参数无效") from exc
        except LanguageServerUnavailableError as exc:
            raise WebApiError(503, "language_server_restart_failed", "语言服务重启失败，请稍后重试") from exc
        except Exception as exc:
            logger.exception("语言服务单实例重启失败: bot=%s provider=%s", alias, provider_id)
            raise WebApiError(503, "language_server_restart_failed", "语言服务重启失败，请稍后重试") from exc

        result_payload = dict(result) if isinstance(result, Mapping) else {}
        runtime_status = result_payload if result_payload.get("state") else None
        if runtime_status is None:
            status = getattr(self.language_server_manager, "runtime_status", None)
            if callable(status):
                try:
                    candidate = status(
                        bot_alias=alias,
                        user_id=self._chat_user_id(auth),
                        workspace_root=workspace,
                        provider_id=provider_id,
                    )
                except Exception:
                    logger.exception("读取语言服务重启状态失败: bot=%s provider=%s", alias, provider_id)
                else:
                    if isinstance(candidate, Mapping):
                        runtime_status = dict(candidate)
        runtime_state = _safe_language_server_runtime_state(
            (runtime_status or {}).get("state"),
            default="starting",
        )
        payload = {
            "restarted": result_payload.get("restarted") is not False,
            "provider": provider_id,
            # Keep the historical state field while only returning normalized
            # lifecycle values; runtimeState is the newer UI-facing spelling.
            "state": runtime_state,
            "runtimeState": runtime_state,
            "runtimeMessage": _language_server_runtime_message(provider_label, runtime_state),
        }
        return _json({"ok": True, "data": payload})

    async def get_language_server_catalog(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_READ_FILE_CONTENT)
        data = await asyncio.to_thread(self.language_server_catalog.api_snapshot)
        return _json({"ok": True, "data": data})

    async def refresh_language_server_catalog(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_READ_FILE_CONTENT)
        data = await asyncio.to_thread(self.language_server_catalog.api_snapshot)
        return _json({"ok": True, "data": data})

    async def post_workspace_code_navigation_resolve(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        workspace = self._workspace_file_root(alias, auth)
        try:
            try:
                data = await self.language_server_manager.resolve_code_navigation(
                    bot_alias=alias,
                    user_id=self._chat_user_id(auth),
                    workspace_root=workspace,
                    request=body,
                )
            except LanguageServerUnavailableError:
                # 未启用或尚未安装时继续保留阶段 1 的 Python AST 语义能力；
                # 一旦 Pyright 可用，空结果不会退回文本/AST 搜索。
                data = await asyncio.to_thread(resolve_code_navigation, workspace, body)
        except ValueError as exc:
            raise WebApiError(400, "invalid_code_navigation_request", str(exc)) from exc
        except Exception as exc:
            logger.exception("语言服务代码导航失败: bot=%s", alias)
            raise WebApiError(
                503,
                "language_server_failed",
                "语言服务请求失败，请稍后重试",
            ) from exc
        return _json({"ok": True, "data": data})

    async def post_workspace_code_navigation_cancel(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        request_id = str(body.get("requestId") or body.get("request_id") or "").strip()
        if not request_id:
            raise web.HTTPBadRequest(reason="缺少代码导航请求 ID")
        workspace = self._workspace_file_root(alias, auth)
        try:
            cancelled = await self.language_server_manager.cancel_code_navigation(
                bot_alias=alias,
                user_id=self._chat_user_id(auth),
                workspace_root=workspace,
                request_id=request_id,
            )
        except ValueError as exc:
            raise WebApiError(400, "invalid_code_navigation_request", str(exc)) from exc
        except Exception as exc:
            logger.exception("取消语言服务代码导航失败: bot=%s", alias)
            raise WebApiError(
                503,
                "language_server_failed",
                "语言服务请求失败，请稍后重试",
            ) from exc
        return _json({"ok": True, "data": {"cancelled": cancelled}})

    async def post_workspace_code_intelligence_query(self, request: web.Request) -> web.Response:
        """Hover, references, document symbols, semantic tokens, completion and diagnostics."""

        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        workspace = self._workspace_file_root(alias, auth)
        try:
            try:
                data = await self.language_server_manager.query_code_intelligence(
                    bot_alias=alias,
                    user_id=self._chat_user_id(auth),
                    workspace_root=workspace,
                    request=body,
                )
            except LanguageServerUnavailableError:
                # 未启用或未安装语言服务不是错误：编辑器按“无数据”处理。
                data = code_intelligence_result(
                    normalize_code_intelligence_kind(body.get("kind")),
                    str(body.get("requestId") or body.get("request_id") or "").strip(),
                    available=False,
                    supported=False,
                )
        except ValueError as exc:
            raise WebApiError(400, "invalid_code_intelligence_request", str(exc)) from exc
        except DocumentRequestSuperseded as exc:
            raise WebApiError(409, "code_intelligence_superseded", "请求已被更新的文档版本取代") from exc
        except Exception as exc:
            logger.exception("语言服务代码智能查询失败: bot=%s", alias)
            raise WebApiError(
                503,
                "language_server_failed",
                "语言服务请求失败，请稍后重试",
            ) from exc
        return _json({"ok": True, "data": data})

    async def post_workspace_code_navigation_documents_sync(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        documents = body.get("documents")
        if not isinstance(documents, list):
            raise WebApiError(400, "invalid_language_documents", "文档同步批次必须是数组")
        workspace = self._workspace_file_root(alias, auth)
        try:
            data = await self.language_server_manager.sync_documents(
                bot_alias=alias,
                user_id=self._chat_user_id(auth),
                workspace_root=workspace,
                documents=documents,
            )
        except LanguageDocumentLimitError as exc:
            raise WebApiError(413, "language_document_too_large", str(exc)) from exc
        except ValueError as exc:
            raise WebApiError(400, "invalid_language_documents", str(exc)) from exc
        except Exception as exc:
            logger.exception("语言服务文档同步失败: bot=%s", alias)
            raise WebApiError(503, "language_document_sync_failed", "语言服务文档同步失败，请稍后重试") from exc
        return _json({"ok": True, "data": data})

    async def post_workspace_code_navigation_documents_close(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        documents = body.get("documents")
        if not isinstance(documents, list):
            raise WebApiError(400, "invalid_language_documents", "文档关闭批次必须是数组")
        workspace = self._workspace_file_root(alias, auth)
        try:
            data = await self.language_server_manager.close_documents(
                bot_alias=alias,
                user_id=self._chat_user_id(auth),
                workspace_root=workspace,
                documents=documents,
            )
        except LanguageDocumentLimitError as exc:
            raise WebApiError(413, "language_document_batch_too_large", str(exc)) from exc
        except ValueError as exc:
            raise WebApiError(400, "invalid_language_documents", str(exc)) from exc
        except Exception as exc:
            logger.exception("关闭语言服务文档失败: bot=%s", alias)
            raise WebApiError(503, "language_document_close_failed", "关闭语言服务文档失败，请稍后重试") from exc
        return _json({"ok": True, "data": data})

    async def get_workspace_inline_completion_config(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_INLINE_COMPLETION)
        _require_capability(auth, CAP_READ_FILE_CONTENT)
        return _json({"ok": True, "data": self.inline_completion_config_store.get_public_config()})

    async def post_workspace_inline_completion(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_INLINE_COMPLETION)
        _require_capability(auth, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        workspace = Path(self._workspace_file_root(alias, auth)).expanduser().resolve()
        try:
            data = await self.inline_completion_service.complete(
                account_id=auth.account_id,
                alias=alias,
                workspace_root=workspace,
                request=body,
            )
        except InlineCompletionServiceError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data})

    async def post_cd(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MUTATE_BROWSE_STATE)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            change_working_directory, self.manager, alias, self._chat_user_id(auth), body.get("path", ""),
        )
        return _json({"ok": True, "data": data})

    async def post_reset(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        return _json({
            "ok": True,
            "data": await reset_user_session(
                self.manager,
                alias,
                self._chat_user_id(auth),
                **scope,
            ),
        })

    async def post_kill(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        return _json({
            "ok": True,
            "data": await kill_user_process(
                self.manager,
                alias,
                self._chat_user_id(auth),
                **scope,
                execution_mode=execution_mode,
            ),
        })

    async def post_chat_translation_skip(self, request: web.Request) -> web.Response:
        return await self._input_translation_request(request, skip_user_input_translation)

    async def post_chat_translation_retry(self, request: web.Request) -> web.Response:
        return await self._input_translation_request(request, retry_user_input_translation)

    async def _input_translation_request(self, request: web.Request, action: Any) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        message_id = body.get("message_id", body.get("messageId"))
        return _json({
            "ok": True,
            "data": await action(
                self.manager,
                alias,
                self._chat_user_id(auth),
                **scope,
                message_id=message_id if isinstance(message_id, str) else "",
            ),
        })

    async def get_cli_params(self, request: web.Request) -> web.Response:
        auth = await self._with_bot_config_access(request)
        alias = self._manager_alias(request)
        cli_type = request.query.get("cli_type") or None
        scope = await self._chat_request_scope(request, alias, auth) if "session_id" in request.match_info else {}
        data = await asyncio.to_thread(get_cli_params_payload, self.manager, alias, cli_type, target=scope.get("target"))
        return _json({"ok": True, "data": data})

    async def patch_cli_params(self, request: web.Request) -> web.Response:
        auth = await self._with_bot_config_access(request)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        selection = body.get("selection")
        scope = await self._chat_request_scope(request, alias, auth, body) if "session_id" in request.match_info else {}
        target = scope.get("target")
        req_cli_type = str(body.get("cli_type") or "").strip().lower()
        if isinstance(selection, dict) and req_cli_type in {"deepseek", "opencode"}:
            selection_agent_id = selection.get("agent_id", selection.get("agentId"))
            if target and selection_agent_id not in (None, "", "main"):
                raise WebApiError(400, "invalid_agent_id", "独立 Agent 仅支持 main")
            updater = update_opencode_selection if req_cli_type == "opencode" else update_deepseek_selection
            data = await updater(
                self.manager,
                alias=alias,
                user_id=self._chat_user_id(auth),
                agent_id=self._request_agent_id(
                    request,
                    {**body, "agent_id": selection_agent_id} if selection_agent_id is not None else body,
                ),
                provider=selection.get("provider"),
                model=selection.get("model"),
                reasoning_effort=selection.get(
                    "reasoning_effort",
                    selection.get("reasoningEffort"),
                ),
                target=target,
            )
            return _json({"ok": True, "data": data})
        if isinstance(selection, dict) and req_cli_type in MANAGED_CLI_TYPES:
            data = await update_provider_selection(
                self.manager,
                alias=alias,
                cli_type=req_cli_type,
                provider=selection.get("provider"),
                model=selection.get("model"),
                reasoning_effort=selection.get("reasoning_effort", selection.get("reasoningEffort")),
                target=target,
            )
            return _json({"ok": True, "data": data})
        data = await update_cli_params(
            self.manager,
            alias=alias,
            cli_type=body.get("cli_type"),
            key=str(body.get("key", "")),
            value=body.get("value"),
            target=target,
        )
        return _json({"ok": True, "data": data})

    async def patch_deepseek_selection(self, request: web.Request) -> web.Response:
        auth = await self._with_bot_config_access(request)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await update_deepseek_selection(
            self.manager,
            alias=alias,
            user_id=self._chat_user_id(auth),
            agent_id=self._request_agent_id(request, body),
            provider=body.get("provider", body.get("selected_provider")),
            model=body.get("model", body.get("selected_model")),
            reasoning_effort=body.get(
                "reasoning_effort",
                body.get("reasoningEffort", body.get("selected_reasoning_effort")),
            ),
        )
        return _json({"ok": True, "data": data})

    async def post_cli_params_reset(self, request: web.Request) -> web.Response:
        await self._with_bot_config_access(request)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        data = await reset_cli_params(self.manager, alias, body.get("cli_type"))
        return _json({"ok": True, "data": data})

    async def get_history_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        limit = int(request.query.get("limit", "50"))
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        chat_user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            get_history,
            self.manager,
            alias,
            chat_user_id,
            limit=limit,
            **scope,
            execution_mode=execution_mode,
            write_key=self._chat_store_write_key(alias, chat_user_id, scope),
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def get_history_delta_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        limit = int(request.query.get("limit", "50"))
        after_id = request.query.get("after_id", "")
        revision = int(request.query.get("revision", "0")) if "revision" in request.query else None
        cursor = request.query.get("cursor", "")
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        chat_user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            get_history_delta,
            self.manager,
            alias,
            chat_user_id,
            after_id,
            limit=limit,
            **scope,
            execution_mode=execution_mode,
            revision=revision,
            cursor=cursor,
            write_key=self._chat_store_write_key(alias, chat_user_id, scope),
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def get_conversations_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        limit = int(request.query.get("limit", "50"))
        query = request.query.get("q", "")
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        data = await run_chat_store_io(
            list_conversations,
            self.manager,
            alias,
            self._chat_user_id(auth),
            limit=limit,
            query=query,
            **scope,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": data})

    async def get_conversation_export_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        data = await run_chat_store_io(
            export_conversation,
            self.manager,
            alias,
            self._chat_user_id(auth),
            request.match_info["conversation_id"],
            **scope,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def get_conversations_search_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        raw_limit = request.query.get("limit", "50")
        try:
            limit = int(raw_limit)
        except ValueError as exc:
            raise WebApiError(400, "invalid_limit", "limit 必须是整数") from exc
        query = request.query.get("q", "")
        session_id = request.query.get("session_id", "")
        data = await run_chat_store_io(
            search_bot_conversations,
            self.manager,
            alias,
            self._chat_user_id(auth),
            query=query,
            session_id=session_id,
            limit=limit,
        )
        return _json({"ok": True, "data": data})

    async def get_favorites_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        query = request.query.get("q", "")
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        data = await run_chat_store_io(
            list_favorite_answers,
            self.manager,
            alias,
            self._chat_user_id(auth),
            **scope,
            execution_mode=execution_mode,
            query=query,
        )
        return _json({"ok": True, "data": data})

    async def post_favorite_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            upsert_favorite_answer,
            self.manager,
            alias,
            user_id,
            body,
            **scope,
            execution_mode=execution_mode,
            write_key=self._chat_store_write_key(alias, user_id, scope),
        )
        return _json({"ok": True, "data": data})

    async def delete_favorite_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        favorite_id = request.match_info.get("favorite_id", "")
        scope = await self._chat_request_scope(request, alias, auth)
        execution_mode = self._request_execution_mode(request, include_body=False)
        user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            delete_favorite_answer,
            self.manager,
            alias,
            user_id,
            favorite_id,
            **scope,
            execution_mode=execution_mode,
            write_key=self._chat_store_write_key(alias, user_id, scope),
        )
        return _json({"ok": True, "data": data})

    async def post_conversation_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        chat_user_id = self._chat_user_id(auth)
        data = await create_conversation(
            self.manager,
            alias,
            chat_user_id,
            str(body.get("title") or ""),
            **scope,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def delete_conversations_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        delete_native = str(request.query.get("delete_native_session", "")).lower() in {"1", "true", "yes", "on"}
        execution_mode = self._request_execution_mode(request, body)
        chat_user_id = self._chat_user_id(auth)
        data = await delete_all_conversations_async(
            self.manager,
            alias,
            chat_user_id,
            **scope,
            execution_mode=execution_mode,
            delete_native_session=delete_native,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def post_plan_execute_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        data = await execute_plan(
            self.manager,
            alias,
            self._chat_user_id(auth),
            str(body.get("content") or ""),
            title=str(body.get("title") or ""),
            **scope,
            execution_mode=self._request_execution_mode(request, body, include_query=False),
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def post_conversation_select_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        conversation_id = request.match_info.get("conversation_id", "")
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        chat_user_id = self._chat_user_id(auth)
        data = await select_conversation(
            self.manager,
            alias,
            chat_user_id,
            conversation_id,
            **scope,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def delete_conversation_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        conversation_id = request.match_info.get("conversation_id", "")
        scope = await self._chat_request_scope(request, alias, auth)
        delete_native = str(request.query.get("delete_native_session", "")).lower() in {"1", "true", "yes", "on"}
        execution_mode = self._request_execution_mode(request, include_body=False)
        chat_user_id = self._chat_user_id(auth)
        data = await delete_conversation(
            self.manager,
            alias,
            chat_user_id,
            conversation_id,
            **scope,
            delete_native_session=delete_native,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def post_conversation_archive_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        conversation_id = request.match_info.get("conversation_id", "")
        body = await self._optional_chat_body(request)
        scope = await self._chat_request_scope(request, alias, auth, body)
        execution_mode = self._request_execution_mode(request, body, include_query=False)
        chat_user_id = self._chat_user_id(auth)
        data = await archive_conversation(
            self.manager,
            alias,
            chat_user_id,
            conversation_id,
            **scope,
            execution_mode=execution_mode,
        )
        return _json({"ok": True, "data": self._decorate_chat_authors(data, auth)})

    async def get_debug_profile(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": await self._debug_service.get_profile(alias, auth.user_id)})

    async def get_debug_state(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": await self._debug_service.get_state(alias, auth.user_id)})

    async def patch_debug_profile_overrides(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        return _json({"ok": True, "data": await self._debug_service.patch_profile_overrides(alias, auth.user_id, body)})

    async def post_debug_launch(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        return _json({"ok": True, "data": await self._debug_service.launch(alias, auth.user_id, body)})

    async def post_debug_stop(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": await self._debug_service.stop(alias, auth.user_id)})

    async def post_debug_command(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        action = str(body.get("action") or body.get("command") or body.get("type") or "").strip()
        payload = body.get("payload")
        payload_dict = payload if isinstance(payload, dict) else {
            key: value
            for key, value in body.items()
            if key not in {"action", "command", "type"}
        }
        return _json({"ok": True, "data": await self._debug_service.command(alias, auth.user_id, action, payload_dict)})

    async def post_debug_breakpoints(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        return _json({"ok": True, "data": await self._debug_service.set_breakpoints(alias, auth.user_id, body)})

    async def post_debug_evaluate(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_DEBUG_EXEC)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if (request.content_length or 0) > 0 else {}
        return _json({"ok": True, "data": await self._debug_service.evaluate(alias, auth.user_id, body)})

    async def debug_ws(self, request: web.Request) -> web.WebSocketResponse:
        auth = await self._with_websocket_capability(request, CAP_DEBUG_EXEC)
        alias = str(request.query.get("alias") or "").strip().lower()
        if not alias:
            raise WebApiError(400, "missing_alias", "缺少 Bot 别名")
        auth = self._bot_auth(auth, alias)
        request["auth"] = auth
        ws = web.WebSocketResponse(heartbeat=30.0)
        await ws.prepare(request)

        queue = await self._debug_service.subscribe(alias, auth.user_id)
        current_task = asyncio.current_task()
        self._debug_sockets.add(ws)
        if current_task is not None:
            self._debug_tasks.add(current_task)

        async def sender() -> None:
            initial_state = await self._debug_service.get_state(alias, auth.user_id)
            await ws.send_json({"type": "state", "payload": initial_state})
            while True:
                event = await queue.get()
                await ws.send_json(event)

        sender_task = asyncio.create_task(sender())
        try:
            async for message in ws:
                if message.type in {WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR}:
                    break
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    payload = json.loads(message.data or "{}")
                except json.JSONDecodeError:
                    await ws.send_json(
                        {
                            "type": "error",
                            "payload": {
                                "code": "invalid_json",
                                "message": "调试消息不是合法 JSON",
                            },
                        }
                    )
                    continue
                if not isinstance(payload, dict):
                    await ws.send_json(
                        {
                            "type": "error",
                            "payload": {
                                "code": "invalid_json",
                                "message": "调试消息必须是对象",
                            },
                        }
                    )
                    continue
                await self._debug_service.handle_ws_message(alias, auth.user_id, payload)
        finally:
            sender_task.cancel()
            await asyncio.gather(sender_task, return_exceptions=True)
            await self._debug_service.unsubscribe(alias, auth.user_id, queue)
            self._debug_sockets.discard(ws)
            if current_task is not None:
                self._debug_tasks.discard(current_task)
        return ws

    async def get_history_trace_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_TRACE)
        alias = self._manager_alias(request)
        message_id = request.match_info.get("message_id", "")
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        chat_user_id = self._chat_user_id(auth)
        # Clients that can read single events on demand ask for capped payloads.
        compact = str(request.query.get("payload") or "").strip().lower() == "compact"
        data = await run_chat_store_io(
            get_history_trace,
            self.manager,
            alias,
            chat_user_id,
            message_id,
            **scope,
            execution_mode=execution_mode,
            compact=compact,
            write_key=self._chat_store_write_key(alias, chat_user_id, scope),
        )
        return _json({"ok": True, "data": data})

    async def get_history_trace_event_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_TRACE)
        alias = self._manager_alias(request)
        message_id = request.match_info.get("message_id", "")
        scope = await self._chat_request_scope(request, alias, auth, child_view=True)
        execution_mode = self._request_execution_mode(request, include_body=False)
        chat_user_id = self._chat_user_id(auth)
        data = await run_chat_store_io(
            get_history_trace_event,
            self.manager,
            alias,
            chat_user_id,
            message_id,
            **scope,
            execution_mode=execution_mode,
            event_id=str(request.query.get("id") or ""),
            kind=str(request.query.get("kind") or ""),
            call_id=str(request.query.get("call_id") or ""),
        )
        return _json({"ok": True, "data": data})

    async def get_git_overview_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.overview)
        return _json({"ok": True, "data": data})

    async def get_git_capabilities_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.capabilities)
        return _json({"ok": True, "data": data})

    async def get_git_commit_graph_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(
            backend.graph,
            request.query.get("scope", "all"),
            request.query.get("limit", ""),
            request.query.get("cursor", ""),
        )
        return _json({"ok": True, "data": data})

    async def get_git_tree_status_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.tree_status)
        return _json({"ok": True, "data": data})

    async def get_git_branches_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.branches)
        return _json({"ok": True, "data": data})

    async def post_git_branch_create(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(
            backend.branch_create,
            str(body.get("name") or ""),
            str(body.get("start_point") or body.get("startPoint") or ""),
        )
        return _json({"ok": True, "data": data})

    async def post_git_branch_switch(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.branch_switch, str(body.get("name") or ""))
        return _json({"ok": True, "data": data})

    async def post_git_branch_reset(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(
            backend.branch_reset,
            str(body.get("commit") or ""),
            str(body.get("mode") or "mixed"),
        )
        return _json({"ok": True, "data": data})

    async def get_git_stashes_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.stashes)
        return _json({"ok": True, "data": data})

    async def post_git_stash_apply(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.stash_apply, str(body.get("ref") or ""))
        return _json({"ok": True, "data": {"message": "已应用 stash", "overview": overview}})

    async def post_git_stash_drop(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.stash_drop, str(body.get("ref") or ""))
        return _json({"ok": True, "data": {"message": "已删除 stash", "overview": overview}})

    async def get_git_identity_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.identity)
        return _json({"ok": True, "data": data})

    async def get_git_commit_message_config_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.commit_message_config)
        return _json({"ok": True, "data": data})

    async def patch_git_commit_message_config_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await backend.update_commit_message_config(
            method=body.get("method", body.get("provider")),
            cli_type=body.get("cli_type"),
            cli_path=body.get("cli_path"),
            params=body.get("params"),
            timeout_seconds=body.get("timeout_seconds"),
            key=body.get("key"),
            value=body.get("value"),
        )
        return _json({"ok": True, "data": data})

    async def post_git_commit_message_config_reset_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await backend.reset_commit_message_config()
        return _json({"ok": True, "data": data})

    async def post_git_commit_message_generate_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await backend.generate_commit_message()
        return _json({"ok": True, "data": data})

    async def post_git_smart_commit(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        _working_dir, repo_root = await asyncio.to_thread(backend.smart_commit_repo_hint)
        if repo_root and self._git_smart_commit_repo_locks.get(repo_root):
            raise WebApiError(409, "git_smart_commit_conflict", "当前仓库已有智能提交任务在运行")

        job = self._build_git_smart_commit_job(alias=alias, user_id=auth.user_id)
        if repo_root:
            job["repo_root"] = repo_root
            self._git_smart_commit_repo_locks[repo_root] = str(job["job_id"])
        task = asyncio.create_task(
            self._run_git_smart_commit_job(
                str(job["job_id"]),
                alias=alias,
                user_id=auth.user_id,
            )
        )
        self._git_smart_commit_task_by_job[str(job["job_id"])] = task
        return _json({"ok": True, "data": self._git_smart_commit_snapshot(job)})

    async def get_git_smart_commit_active(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        await asyncio.to_thread(backend.smart_commit_repo_hint)
        job_id = self._git_smart_commit_latest_by_alias.get(alias)
        if not job_id:
            return _json({"ok": True, "data": None})
        job = self._get_git_smart_commit_job_or_raise(alias, job_id)
        return _json({"ok": True, "data": self._git_smart_commit_snapshot(job)})

    async def get_git_smart_commit_job(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        await asyncio.to_thread(backend.smart_commit_repo_hint)
        job = self._get_git_smart_commit_job_or_raise(alias, request.match_info["job_id"])
        return _json({"ok": True, "data": self._git_smart_commit_snapshot(job)})

    async def put_git_identity_view(self, request: web.Request) -> web.Response:
        base_auth = await self._with_auth(request)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        scope = str(body.get("scope") or "").strip().lower()
        auth = base_auth if scope == "global" else self._bot_auth(base_auth, alias)
        if scope != "global" and self._allows_readonly_bot_capability(request, CAP_GIT_OPS, auth):
            auth = auth.with_capabilities({*auth.capabilities, CAP_GIT_OPS})
        _require_capability(auth, CAP_ADMIN_OPS if scope == "global" else CAP_GIT_OPS)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(
            backend.identity_update,
            scope=scope,
            name=body.get("name", ""),
            email=body.get("email", ""),
        )
        return _json({"ok": True, "data": data})

    async def post_git_init(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.init)
        return _json({"ok": True, "data": data})

    async def post_git_clone(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id, account_id=auth.account_id)
        overview = await asyncio.to_thread(
            backend.clone,
            body.get("name", "origin"),
            body.get("url", ""),
        )
        return _json({"ok": True, "data": {"message": "已绑定远端并拉取仓库", "overview": overview}})

    async def get_git_diff_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        path = request.query.get("path", "")
        staged = request.query.get("staged", "").strip().lower() in {"1", "true", "yes"}
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.diff, path, staged=staged)
        return _json({"ok": True, "data": data})

    async def post_git_stage(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.stage, body.get("paths", []))
        return _json({"ok": True, "data": {"message": "已暂存所选文件", "overview": overview}})

    async def post_git_unstage(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.unstage, body.get("paths", []))
        return _json({"ok": True, "data": {"message": "已取消暂存所选文件", "overview": overview}})

    async def post_git_discard(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.discard, body.get("paths", []))
        return _json({"ok": True, "data": {"message": "已丢弃所选文件改动", "overview": overview}})

    async def post_git_discard_all(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.discard_all)
        return _json({"ok": True, "data": {"message": "已丢弃全部改动", "overview": overview}})

    async def _git_operation_runner(self, auth: AuthContext, alias: str, kind: str, body: dict[str, Any]):
        """Resolve the backend now and return the coroutine factory that performs ``kind``."""
        notice = GIT_OPERATION_NOTICES[kind]
        if kind in GIT_SYNC_OPERATIONS:
            # Only network operations receive the account's GitHub credentials.
            backend = await self._get_git_backend(alias, auth.user_id, account_id=auth.account_id)
            action = getattr(backend, kind)

            async def run_sync() -> dict[str, Any]:
                return {"notice": notice, "overview": await asyncio.to_thread(action)}

            return run_sync
        backend = await self._get_git_backend(alias, auth.user_id)
        if kind == "commit":
            message = body.get("message", "")

            async def run_commit() -> dict[str, Any]:
                return {"notice": notice, "overview": await asyncio.to_thread(backend.commit, message)}

            return run_commit

        async def run_commit_message() -> dict[str, Any]:
            data = await backend.generate_commit_message()
            return {"notice": notice, "commit_message": str(data.get("message") or "")}

        return run_commit_message

    async def _run_git_action_now(self, request: web.Request, kind: str) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request) if kind == "commit" else {}
        run = await self._git_operation_runner(auth, alias, kind, body)
        result = await run()
        return _json({"ok": True, "data": {"message": result["notice"], "overview": result["overview"]}})

    async def post_git_commit(self, request: web.Request) -> web.Response:
        return await self._run_git_action_now(request, "commit")

    async def post_git_fetch(self, request: web.Request) -> web.Response:
        return await self._run_git_action_now(request, "fetch")

    async def post_git_pull(self, request: web.Request) -> web.Response:
        return await self._run_git_action_now(request, "pull")

    async def post_git_merge(self, request: web.Request) -> web.Response:
        return await self._run_git_action_now(request, "merge")

    async def post_git_push(self, request: web.Request) -> web.Response:
        return await self._run_git_action_now(request, "push")

    async def post_git_operation(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        kind = str(body.get("kind") or "").strip()
        if kind not in GIT_OPERATION_KINDS:
            raise WebApiError(400, "invalid_git_operation", "不支持的 Git 操作")
        run = await self._git_operation_runner(auth, alias, kind, body)
        return _json({"ok": True, "data": self._git_operations.start(alias, kind, run)})

    async def get_git_operation_active(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": self._git_operations.active(alias)})

    async def get_git_operation(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": self._git_operations.get(alias, request.match_info["operation_id"])})

    async def get_git_remotes_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.remotes)
        return _json({"ok": True, "data": data})

    async def post_git_remote_add(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.remote_add, body.get("name", ""), body.get("url", ""))
        return _json({"ok": True, "data": data})

    async def post_git_remote_update(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.remote_set_url, body.get("name", ""), body.get("url", ""))
        return _json({"ok": True, "data": data})

    async def post_git_remote_remove(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        data = await asyncio.to_thread(backend.remote_remove, body.get("name", ""))
        return _json({"ok": True, "data": data})

    async def post_git_publish(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        backend = await self._get_git_backend(alias, auth.user_id, account_id=auth.account_id)
        overview = await asyncio.to_thread(backend.publish, body.get("remote", ""))
        return _json({"ok": True, "data": {"message": "已发布当前分支并设置 upstream", "overview": overview}})

    async def post_git_stash(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.stash)
        return _json({"ok": True, "data": {"message": "已暂存当前工作区", "overview": overview}})

    async def post_git_stash_pop(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_GIT_OPS)
        alias = self._manager_alias(request)
        backend = await self._get_git_backend(alias, auth.user_id)
        overview = await asyncio.to_thread(backend.stash_pop)
        return _json({"ok": True, "data": {"message": "已恢复最近一次暂存", "overview": overview}})

    async def upload_file(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file":
            raise WebApiError(400, "missing_file", "请使用 multipart/form-data 并提供 file 字段")
        filename = field.filename or ""
        result = await save_uploaded_file_from_chunks(
            self.manager,
            alias,
            self._chat_user_id(auth),
            filename,
            _iter_field_chunks(field),
            parent_path=request.query.get("parent_path"),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": result})

    async def upload_chat_attachment(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file":
            raise WebApiError(400, "missing_file", "请使用 multipart/form-data 并提供 file 字段")
        filename = field.filename or ""
        result = await save_chat_attachment_from_chunks(self.manager, alias, self._chat_user_id(auth), filename, _iter_field_chunks(field))
        return _json({"ok": True, "data": result})

    async def delete_chat_attachment_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_CHAT_SEND)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        result = await asyncio.to_thread(
            delete_chat_attachment, self.manager, alias, self._chat_user_id(auth), body.get("saved_path", ""),
        )
        return _json({"ok": True, "data": result})

    async def read_chat_attachment_image_view(self, request: web.Request) -> web.StreamResponse:
        auth = await self._with_capability(request, CAP_VIEW_CHAT_HISTORY)
        alias = self._manager_alias(request)
        image = await asyncio.to_thread(
            get_chat_attachment_image,
            self.manager,
            alias,
            self._chat_user_id(auth),
            request.query.get("saved_path", ""),
        )
        # Saved attachment paths are never overwritten, so a private cache is safe.
        return web.FileResponse(
            path=image["path"],
            headers={
                "Content-Type": image["content_type"],
                "Content-Disposition": "inline",
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def create_directory_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            create_directory,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("name", ""),
            parent_path=body.get("parent_path"),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": data})

    async def create_workdir_directory_view(self, request: web.Request) -> web.Response:
        auth = await self._with_auth(request)
        alias = self._manager_alias(request)
        auth = self._bot_auth(auth, alias)
        request["auth"] = auth
        if CAP_CREATE_WORKDIR_DIRECTORY not in auth.capabilities and CAP_MANAGE_BOTS not in auth.capabilities:
            _require_capability(auth, CAP_CREATE_WORKDIR_DIRECTORY)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            create_workdir_directory,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("parent_path", ""),
            body.get("name", ""),
        )
        return _json({"ok": True, "data": data})

    async def open_workdir_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_ADMIN_OPS)
        if not self._is_local_admin(auth):
            raise WebApiError(403, "local_admin_required", "仅本地管理员可打开系统文件夹")
        if not _is_loopback_request(request):
            raise WebApiError(403, "loopback_required", "仅本机访问可打开系统文件夹")
        alias = self._manager_alias(request)
        working_dir = (await asyncio.to_thread(
            get_working_directory, self.manager, alias, self._chat_user_id(auth),
        ))["working_dir"]
        try:
            data = await asyncio.to_thread(open_directory_in_desktop, working_dir)
        except DesktopOpenError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data})

    async def post_files_reveal(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_FILE_TREE)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        return _json({
            "ok": True,
            "data": await asyncio.to_thread(
                reveal_directory_tree,
                self.manager,
                alias,
                self._chat_user_id(auth),
                str(body.get("path", "")),
                allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
            ),
        })

    async def write_file_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            write_file_content,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            body.get("content", ""),
            expected_mtime_ns=body.get("expected_mtime_ns"),
            encoding=body.get("encoding"),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
            workspace_relative=request.query.get("base") == "workspace",
            expected_directory=request.query.get("expected_directory"),
        )
        return _json({"ok": True, "data": _serialize_file_version_fields(data)})

    async def create_text_file_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            create_text_file,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("filename", ""),
            body.get("content", ""),
            parent_path=body.get("parent_path"),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": _serialize_file_version_fields(data)})

    async def rename_path_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            rename_path,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            body.get("new_name", ""),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": data})

    async def copy_path_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            copy_path,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": _serialize_file_version_fields(data)})

    async def compress_directory_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            compress_directory,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": _serialize_file_version_fields(data)})

    async def move_path_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            move_path,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            body.get("target_parent_path", ""),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
        )
        return _json({"ok": True, "data": data})

    async def delete_path_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_WRITE_FILES)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await asyncio.to_thread(
            delete_path,
            self.manager,
            alias,
            self._chat_user_id(auth),
            body.get("path", ""),
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
            confirm_readonly=body.get("confirm_readonly") is True,
        )
        return _json({"ok": True, "data": data})

    async def download_file(self, request: web.Request) -> web.StreamResponse:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        filename = request.query.get("filename", "")
        metadata = await asyncio.to_thread(
            get_file_metadata,
            self.manager,
            alias,
            self._chat_user_id(auth),
            filename,
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
            workspace_relative=request.query.get("base") == "workspace",
            expected_directory=request.query.get("expected_directory"),
        )
        content_type = str(metadata.get("content_type") or "application/octet-stream")
        inline = request.query.get("inline") == "1" and content_type.startswith(("audio/", "video/"))
        # The browser's download manager fetches this URL itself and resumes it with Range.
        return DownloadFileResponse(
            metadata["path"],
            headers={
                "Content-Type": content_type,
                "Content-Disposition": content_disposition(str(metadata["filename"]), inline=inline),
            },
        )

    async def read_file(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_READ_FILE_CONTENT)
        alias = self._manager_alias(request)
        filename = request.query.get("filename", "")
        mode = request.query.get("mode", "cat")
        lines = int(request.query.get("lines", "20"))
        data = await asyncio.to_thread(
            read_file_content,
            self.manager,
            alias,
            self._chat_user_id(auth),
            filename,
            mode=mode,
            lines=lines,
            allow_external_paths=CAP_ADMIN_OPS in auth.capabilities,
            workspace_relative=request.query.get("base") == "workspace",
            expected_directory=request.query.get("expected_directory"),
        )
        return _json({"ok": True, "data": _serialize_file_version_fields(data)})

    async def resolve_file_plugin_target(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_VIEW_PLUGINS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = resolve_plugin_file_target(self.manager, alias, auth, str(body.get("path", "")))
        return _json({"ok": True, "data": data})

    async def post_render_plugin_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        view_id = request.match_info.get("view_id", "").strip()
        body = await self._parse_json(request)
        input_payload = dict(body.get("input") or {})
        data = await render_plugin_view(self.manager, alias, auth, plugin_id, view_id, input_payload)
        return _json({"ok": True, "data": data})

    async def post_open_plugin_view(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        view_id = request.match_info.get("view_id", "").strip()
        body = await self._parse_json(request)
        input_payload = dict(body.get("input") or {})
        data = await open_plugin_view(
            self.manager, alias, auth, plugin_id, view_id, input_payload,
            isolated_session=body.get("isolated_session") is True,
        )
        return _json({"ok": True, "data": data})

    async def post_plugin_view_window(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        session_id = request.match_info.get("session_id", "").strip()
        body = await self._parse_json(request)
        request_payload = dict(body or {})
        data = await get_plugin_view_window(self.manager, alias, auth, plugin_id, session_id, request_payload)
        return _json({"ok": True, "data": data})

    async def delete_plugin_view_session(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        session_id = request.match_info.get("session_id", "").strip()
        data = await dispose_plugin_view(self.manager, alias, auth, plugin_id, session_id)
        return _json({"ok": True, "data": data})

    async def post_invoke_plugin_action(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        body = await self._parse_json(request)
        data = await invoke_plugin_action(self.manager, alias, auth, plugin_id, dict(body or {}))
        return _json({"ok": True, "data": data})

    async def post_install_plugin_runtime(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        plugin_id = request.match_info.get("plugin_id", "").strip()
        body = await self._parse_json(request)
        data = await install_plugin_runtime(self.manager, alias, auth, plugin_id, dict(body or {}))
        return _json({"ok": True, "data": data})

    async def download_plugin_artifact(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_RUN_PLUGINS)
        alias = self._manager_alias(request)
        artifact_id = request.match_info.get("artifact_id", "").strip()
        record = get_plugin_artifact(self.manager, alias, auth, artifact_id)
        return web.FileResponse(
            path=record.path,
            headers={
                "Content-Disposition": f'attachment; filename="{record.filename}"',
                "Content-Type": record.content_type,
            },
        )

    async def admin_bots(self, request: web.Request) -> web.Response:
        auth = await self._with_any_capability(request, {CAP_MANAGE_BOTS, CAP_ADMIN_OPS})
        items = await self._list_bots_for_auth(auth, include_archived=True)
        return _json({"ok": True, "data": items})

    async def admin_cli_error_stats(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            hours = int(str(request.query.get("hours", "24") or "24"))
            limit = int(str(request.query.get("limit", "200") or "200"))
        except ValueError as exc:
            raise WebApiError(400, "invalid_request", "hours 和 limit 必须是整数") from exc
        data = await asyncio.to_thread(
            collect_cli_error_stats,
            self.manager,
            hours=max(1, min(hours, 24 * 30)),
            alias=str(request.query.get("alias", "") or "").strip(),
            cli_type=str(request.query.get("cli_type", "") or "").strip(),
            category=str(request.query.get("category", "") or "").strip(),
            limit=max(1, min(limit, 1000)),
        )
        return _json({"ok": True, "data": data})

    async def admin_translation_error_stats(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            hours = int(str(request.query.get("hours", "24") or "24"))
            limit = int(str(request.query.get("limit", "200") or "200"))
        except ValueError as exc:
            raise WebApiError(400, "invalid_request", "hours 和 limit 必须是整数") from exc
        data = await asyncio.to_thread(get_translation_failure_log().collect, hours=hours, limit=limit)
        return _json({"ok": True, "data": data})

    async def admin_processing(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": get_processing_sessions(alias)})

    async def admin_add_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        body = await self._parse_json(request)
        raw_bypass = body.get("bypass_approval_and_sandbox")
        if raw_bypass is None and "bypassApprovalAndSandbox" in body:
            raw_bypass = body.get("bypassApprovalAndSandbox")
        bypass_approval_and_sandbox = _parse_optional_bool(
            raw_bypass,
            field_name="bypass_approval_and_sandbox",
            default=False,
        )
        if bypass_approval_and_sandbox and not ({CAP_RUN_UNSAFE_CLI, CAP_ADMIN_OPS} & auth.capabilities):
            raise WebApiError(403, "forbidden", "当前账号无权限默认绕过审批和沙箱")
        try:
            _BOT_PERMISSION_STORE.assert_can_create_bot(auth.account_id, is_local_admin=self._is_local_admin(auth))
        except ValueError as exc:
            raise WebApiError(403, "bot_quota_exceeded", str(exc)) from exc
        remote_workspace = None
        if body.get("remote_workspace") is not None:
            remote_workspace = await remote_routes.prepare_create(self, auth, body["remote_workspace"])
        data = await add_managed_bot(
            self.manager,
            alias=body.get("alias", ""),
            cli_type=body.get("cli_type"),
            cli_path=body.get("cli_path"),
            working_dir=body.get("working_dir"),
            bypass_approval_and_sandbox=bypass_approval_and_sandbox,
            remote_workspace=remote_workspace,
            display_name=body.get("display_name"),
        )
        alias = data["bot"]["alias"]
        if not self._is_local_admin(auth):
            _BOT_PERMISSION_STORE.set_bot_owner(alias, auth.account_id, grant_owner=True)
        data = {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}
        return _json({"ok": True, "data": data})

    async def admin_remove_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_archive_management_access(request)
        alias = self._manager_alias(request)
        delete_history = str(request.query.get("delete_history", "")).strip().lower() in {"1", "true", "yes", "on"}
        delete_workspace = str(request.query.get("delete_workspace", "")).strip().lower() in {"1", "true", "yes", "on"}
        if delete_workspace:
            _require_capability(auth, CAP_WRITE_FILES)
        async with self.benchmarks.changing_bot(alias):
            data = await remove_managed_bot_with_history(
                self.manager,
                alias,
                delete_history=delete_history,
                delete_workspace=delete_workspace,
            )
        _BOT_PERMISSION_STORE.remove_bot_owner(alias)
        _WEB_AUTH_STORE.remove_register_code_bot(alias)
        return _json({"ok": True, "data": data})

    async def admin_start_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        data = await start_managed_bot(self.manager, alias)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_stop_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        data = await stop_managed_bot(self.manager, alias)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_archive_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        async with self.benchmarks.changing_bot(alias):
            data = await archive_managed_bot(self.manager, alias)
        _BOT_PERMISSION_STORE.revoke_bot_grants(alias)
        _WEB_AUTH_STORE.remove_register_code_bot(alias)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_unarchive_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_archive_management_access(request)
        alias = self._manager_alias(request)
        data = await unarchive_managed_bot(self.manager, alias)
        # Older archives may still have grants on disk; never revive those grants.
        _BOT_PERMISSION_STORE.revoke_bot_grants(alias)
        owner = _BOT_PERMISSION_STORE.bot_owner(alias)
        if owner:
            _BOT_PERMISSION_STORE.grant_bot_to_account(owner, alias)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_cli(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await update_bot_cli(
            self.manager,
            alias=alias,
            cli_type=body.get("cli_type", ""),
            cli_path=body.get("cli_path", ""),
        )
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_execution(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        data = await update_bot_execution_config(self.manager, alias, body)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_rename_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_auth(request)
        _require_capability(auth, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        new_alias = str(body.get("new_alias", "")).strip().lower()
        ensure_bot_rename_ready(self.manager, alias)
        new_profile = self.manager.managed_profiles.get(new_alias)
        completed = alias not in self.manager.managed_profiles and getattr(new_profile, "last_renamed_from", "") == alias
        auth = self._bot_auth(auth, new_alias if completed else alias)
        async with self.benchmarks.changing_bot(alias):
            data = await rename_managed_bot(self.manager, alias, new_alias)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_workdir(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        remote_workspace = None
        if "remote_workspace" in body:
            remote_workspace = await remote_routes.prepare_create(self, auth, body["remote_workspace"])
        data = await update_bot_workdir(
            self.manager,
            alias,
            body.get("working_dir", ""),
            self._chat_user_id(auth),
            force_reset=bool(body.get("force_reset")),
            remote_workspace=remote_workspace,
        )
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_display_name(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        if "display_name" not in body:
            raise WebApiError(400, "invalid_bot_display_name", "缺少 display_name")
        data = await update_bot_display_name(self.manager, alias, body["display_name"], auth.user_id)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_prompt_presets(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_MANAGE_BOTS)
        alias = self._manager_alias(request)
        body = await self._parse_json(request)
        if "prompt_presets" in body:
            presets = body["prompt_presets"]
        elif "promptPresets" in body:
            presets = body["promptPresets"]
        else:
            raise WebApiError(400, "invalid_prompt_presets", "缺少 prompt_presets")
        data = await update_bot_prompt_presets(self.manager, alias, presets, auth.user_id)
        return _json({"ok": True, "data": {**data, "bot": self._decorate_bot_for_auth(auth, data["bot"])}})

    async def admin_update_global_prompt_presets(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        if "prompt_presets" in body:
            presets = body["prompt_presets"]
        elif "promptPresets" in body:
            presets = body["promptPresets"]
        else:
            raise WebApiError(400, "invalid_prompt_presets", "缺少 prompt_presets")
        data = await update_global_prompt_presets(self.manager, presets)
        return _json({"ok": True, "data": data})

    async def admin_get_update(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": await self._update_call(self.update_service.status)})

    @property
    def update_service(self):
        if self._update_service is None:
            self._update_service = get_update_service(_REPO_ROOT)
        return self._update_service

    async def _update_call(self, method, *args, **kwargs):
        try:
            return await asyncio.to_thread(method, *args, **kwargs)
        except UpdateServiceError as exc:
            raise WebApiError(exc.status, exc.code, str(exc)) from exc
        except UpdateConflict as exc:
            raise WebApiError(409, "update_conflict", str(exc)) from exc
        except ValueError as exc:
            raise WebApiError(400, "invalid_update", str(exc)) from exc

    def _guard_storage_update(self):
        if config.UPDATE_DRAINING or config.UPDATE_REQUESTED:
            raise StorageMigrationApiError(409, "update_busy", "宿主正在进行升级交接")
        job = self.update_service.store.read().get("job") or {}
        if job.get("phase") in ACTIVE_PHASES:
            raise StorageMigrationApiError(409, "update_busy", "请先完成或取消当前升级任务")

    def _update_idle_reason(self):
        if self._update_active_requests:
            return "宿主仍有执行中的变更请求"
        if self.benchmarks.is_busy():
            return "模型评测仍有排队或运行中的任务"
        if self.storage_migration_api.maintenance or self.storage_migration_api._begin_in_progress:
            return "存储迁移正在进行中"
        if any(task is not None and not task.done() for task in (
                self.storage_migration_api._preview_task, self.storage_migration_api._task)):
            return "存储迁移仍有运行中的任务"
        from bot.runtime_paths import get_storage_journal_path
        try:
            migration = json.loads(get_storage_journal_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            migration = {}
        except (OSError, ValueError):
            return "无法确认存储迁移状态"
        if migration.get("state") in {"stopping", "copying", "rewriting", "verifying", "committing", "awaiting_restart", "cleanup_pending"}:
            return "存储迁移尚未完成"
        from bot.sessions import sessions, sessions_lock
        from .api_service import _CLUSTER_RUNTIME
        with sessions_lock:
            if any(session.is_processing or getattr(session, "_lifecycle_operation", "")
                   or (session.process is not None and session.process.poll() is None)
                   for session in sessions.values()):
                return "智能体仍有运行中的任务"
        if any(task.status in {"queued", "running"} for run in _CLUSTER_RUNTIME._runs.values() for task in run.tasks.values()):
            return "集群仍有排队或运行中的任务"
        plugin_market_service = getattr(self, "_plugin_market_service", None)
        if plugin_market_service is not None and plugin_market_service.is_busy():
            return "插件市场仍有安装任务"
        agent_providers = getattr(self, "_agent_providers", None)
        if agent_providers is not None and agent_providers.installs.is_busy():
            return "仍在安装智能体"
        frontend_rebuild = getattr(self, "_frontend_rebuild", None)
        if frontend_rebuild is not None and frontend_rebuild.is_busy():
            return "前端正在重新构建"
        if config.RESTART_REQUESTED:
            return "宿主正在重启"
        return ""

    def _schedule_update_exit(self, job_id, state_file):
        self._update_exit_pending = True
        async def delayed_exit():
            await asyncio.sleep(RESTART_RESPONSE_DELAY_SECONDS)
            config.request_update(job_id, state_file)
        self._restart_task = asyncio.create_task(delayed_exit())

    async def admin_update_job_action(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        revision = body.get("revision")
        if type(revision) is not int or revision < 0:
            raise WebApiError(400, "invalid_update_revision", "revision 必须是非负整数")
        job_id, action = request.match_info["job_id"], request.match_info["action"]
        if action == "apply":
            # Hashing every original and staged file is slow: do it in a worker
            # thread while the host still serves requests. The executor re-verifies.
            try:
                await asyncio.to_thread(self.update_service.verify_apply, job_id, revision)
            except UpdateServiceError as exc:
                raise WebApiError(exc.status, exc.code, str(exc)) from exc
            except (UpdateConflict, ValueError) as exc:
                raise WebApiError(409, "update_conflict", str(exc)) from exc
            async with self.storage_migration_api._lock:
                if config.UPDATE_DRAINING or config.UPDATE_REQUESTED:
                    raise WebApiError(409, "update_restarting", "宿主正在进行升级交接")
                config.UPDATE_DRAINING = True
                # State validation and idle inspection execute on the event loop as one handoff.
                try:
                    data = self.update_service.request_apply(
                        job_id, revision, idle_check=self._update_idle_reason,
                        request_exit=self._schedule_update_exit, verify_files=False,
                        health={"host": self._host, "port": self._port, "base_path": self._web_base_path(),
                                "instance_id": self._instance_id, "node_id": TCB_NODE_ID})
                except UpdateServiceError as exc:
                    raise WebApiError(exc.status, exc.code, str(exc)) from exc
                except (UpdateConflict, ValueError) as exc:
                    raise WebApiError(409, "update_conflict", str(exc)) from exc
                finally:
                    if not self._update_exit_pending:
                        config.UPDATE_DRAINING = False
        elif action in {"cancel", "retry"}:
            if action == "retry":
                async with self.storage_migration_api._lock:
                    self._ensure_update_preparation_allowed()
                    data = await self._update_call(self.update_service.retry, job_id, revision)
            else:
                data = await self._update_call(self.update_service.cancel, job_id, revision)
        else:
            raise WebApiError(404, "update_action_not_found", "更新操作不存在")
        return _json({"ok": True, "data": data}, status=202)

    async def admin_update_job_events(self, request: web.Request) -> web.StreamResponse:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return await self._subscribe_update(request, request.match_info["job_id"])

    async def _subscribe_update(self, request, job_id):
        state = await self._update_call(self.update_service.status)
        await self._update_call(self.update_service._require_job, state, job_id)
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await response.prepare(request)
        try:
            async for event in self.update_service.events(job_id):
                await response.write(_format_sse(event["type"], event))
            await response.write_eof()
        except _CLIENT_DISCONNECT_ERRORS:
            pass
        return response

    async def admin_update_offline_upload(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        if self.storage_migration_api.maintenance:
            raise WebApiError(409, "storage_migration_busy", "存储迁移正在进行中")
        # Optional declared file size: early 413/507 and upload progress percent.
        size_text = request.query.get("size", "").strip()
        expected_bytes = None
        if size_text:
            if not size_text.isdigit():
                raise WebApiError(400, "invalid_update_size", "size 必须是非负整数")
            expected_bytes = int(size_text)
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file" or not field.filename:
            raise WebApiError(400, "missing_update_file", "需要 multipart file 更新包")
        async def chunks():
            while chunk := await field.read_chunk(1024 * 1024):
                yield chunk
        try:
            async with self.storage_migration_api._lock:
                self._ensure_update_preparation_allowed()
                data = await self.update_service.upload(field.filename, chunks(), expected_bytes=expected_bytes)
        except UpdateServiceError as exc:
            raise WebApiError(exc.status, exc.code, str(exc)) from exc
        except UpdateConflict as exc:
            raise WebApiError(409, "update_conflict", str(exc)) from exc
        return _json({"ok": True, "data": data}, status=202)

    async def admin_runtime_diagnostics(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        runtime = self._runtime_diagnostics.snapshot()
        components = runtime.get("components")
        if isinstance(components, Mapping):
            runtime = {
                **runtime,
                "components": {
                    **components,
                    "language_servers": _safe_language_server_diagnostics_summary(
                        components.get("language_servers")
                    ),
                },
            }
        return _json(
            {
                "ok": True,
                "data": {
                    **migration_diagnostics(_REPO_ROOT),
                    "runtime": runtime,
                },
            }
        )

    async def admin_patch_update(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        data = await self._update_call(self.update_service.set_enabled, body.get("update_enabled"))
        return _json({"ok": True, "data": data})

    async def admin_update_check(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        data = await self._update_call(self.update_service.check)
        return _json({"ok": True, "data": data})

    def _ensure_update_preparation_allowed(self):
        if self.storage_migration_api.maintenance:
            raise WebApiError(409, "storage_migration_busy", "存储迁移正在进行中")

    async def admin_update_download(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        async with self.storage_migration_api._lock:
            self._ensure_update_preparation_allowed()
            data = await self._update_call(self.update_service.start_online)
        return _json({"ok": True, "data": data}, status=202)

    async def admin_update_download_stream(self, request: web.Request) -> web.StreamResponse:
        await self._with_capability(request, CAP_ADMIN_OPS)
        async with self.storage_migration_api._lock:
            self._ensure_update_preparation_allowed()
            data = await self._update_call(self.update_service.start_online)
        return await self._subscribe_update(request, data["job"]["job_id"])

    async def admin_update_offline_packages(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        data = await asyncio.to_thread(list_offline_update_packages, _REPO_ROOT)
        return _json({"ok": True, "data": data})

    async def _start_offline_request(self, request):
        await self._with_capability(request, CAP_ADMIN_OPS)
        self._ensure_update_preparation_allowed()
        body = await self._parse_json(request)
        path = body.get("path") or body.get("package_path") or ""
        version = body.get("version", "")
        if not isinstance(path, str) or not isinstance(version, str):
            raise WebApiError(400, "invalid_update_package", "path 和 version 必须是字符串")
        async with self.storage_migration_api._lock:
            self._ensure_update_preparation_allowed()
            return await self._update_call(self.update_service.start_offline, path, version)

    async def admin_update_offline_prepare(self, request: web.Request) -> web.Response:
        data = await self._start_offline_request(request)
        return _json({"ok": True, "data": data}, status=202)

    async def admin_update_offline_prepare_stream(self, request: web.Request) -> web.StreamResponse:
        data = await self._start_offline_request(request)
        return await self._subscribe_update(request, data["job"]["job_id"])

    async def admin_env_get(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": self.env_config_service.snapshot()})

    async def admin_weixin_setup(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = await self.weixin_onboarding.start_setup()
        except WeixinOnboardingError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data}, status=202)

    async def admin_weixin_setup_status(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = await self.weixin_onboarding.get_setup(request.match_info.get("setup_id", ""))
        except WeixinOnboardingError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data})

    async def admin_weixin_setup_cancel(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = await self.weixin_onboarding.cancel_setup(request.match_info.get("setup_id", ""))
        except WeixinOnboardingError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data})

    async def admin_weixin_status(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": self.weixin_onboarding.status()})

    async def admin_inline_completion_config_get(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": self.inline_completion_config_store.get_public_config()})

    async def admin_inline_completion_config_patch(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = self.inline_completion_config_store.update(await self._parse_json(request))
        except InlineCompletionConfigError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data})

    async def admin_language_server_install(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body: dict[str, Any] = {}
        if request.content_length not in {None, 0}:
            body = await self._parse_json(request)
        return await self._admin_install_language_server(request, update=bool(body.get("update", False)))

    async def admin_language_server_update(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return await self._admin_install_language_server(request, update=True)

    async def admin_language_servers_redetect(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        data = await asyncio.to_thread(self.language_server_catalog.redetect)
        return _json({"ok": True, "data": data})

    async def _admin_install_language_server(self, request: web.Request, *, update: bool) -> web.Response:
        provider_id = str(request.match_info.get("provider_id", "")).strip().lower()
        try:
            installation = await asyncio.to_thread(
                self.language_server_installer.install,
                provider_id,
                update=update,
            )
        except LanguageServerInstallError as exc:
            if exc.code == "language_server_install_locked":
                status = 409
            elif exc.code in {"invalid_language_server_provider", "language_server_platform_unsupported"}:
                status = 400
            elif exc.code == "language_server_manifest_unavailable":
                status = 503
            else:
                status = 502
            raise WebApiError(status, exc.code, exc.message, exc.data) from exc
        catalog = await asyncio.to_thread(self.language_server_catalog.api_snapshot)
        return _json(
            {
                "ok": True,
                "data": {
                    "installation": installation,
                    **catalog,
                },
            }
        )

    async def admin_env_patch(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        try:
            data = self.env_config_service.patch(body)
        except EnvValidationError as exc:
            raise WebApiError(400, exc.code, exc.message, exc.data) from exc
        return _json({"ok": True, "data": data})

    async def admin_env_reload_preview(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        try:
            data = self.env_config_service.reload_preview(body)
        except EnvValidationError as exc:
            raise WebApiError(400, exc.code, exc.message, exc.data) from exc
        return _json({"ok": True, "data": data})

    def _apply_runtime_env_bindings(self) -> None:
        for name in _RUNTIME_ENV_BINDINGS:
            globals()[name] = getattr(config, name)

        self._notification_service.enabled = bool(config.CHAT_COMPLETION_NOTIFY_ENABLED)
        self._notification_service.preview_chars = max(0, int(config.PUSHPLUS_PREVIEW_CHARS or 0))
        self._notification_service.pushplus = PushPlusClient(
            enabled=config.PUSHPLUS_ENABLED,
            token=config.PUSHPLUS_TOKEN,
            topic=config.PUSHPLUS_TOPIC,
            template=config.PUSHPLUS_TEMPLATE,
            channel=config.PUSHPLUS_CHANNEL,
            api_url=config.PUSHPLUS_API_URL,
            timeout_seconds=config.PUSHPLUS_TIMEOUT_SECONDS,
        )

    async def admin_env_reload(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        keys: list[str] | None = None
        if request.body_exists:
            raw_keys = (await self._parse_json(request)).get("keys")
            if raw_keys is not None:
                if not isinstance(raw_keys, list) or not all(isinstance(key, str) for key in raw_keys):
                    raise WebApiError(400, "invalid_request", "keys 必须是字符串数组")
                keys = raw_keys
        try:
            data = self.env_config_service.reload_runtime(keys)
            self._apply_runtime_env_bindings()
        except EnvValidationError as exc:
            raise WebApiError(400, exc.code, exc.message, exc.data) from exc
        return _json({"ok": True, "data": data})

    async def admin_env_reload_system(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = self.env_config_service.reload_system_runtime()
            if data.get("systemEnvironmentSupported"):
                self._apply_runtime_env_bindings()
        except EnvValidationError as exc:
            raise WebApiError(400, exc.code, exc.message, exc.data) from exc
        return _json({"ok": True, "data": data})

    async def admin_restart(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        self._schedule_restart_request()
        return _json({"ok": True, "data": {"restart_requested": True}})

    async def admin_frontend_rebuild(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": self._frontend_rebuild.snapshot()})

    async def admin_frontend_rebuild_start(self, request: web.Request) -> web.Response:
        """Rebuild front/dist, then request an ordinary restart; poll the GET route for the outcome."""
        await self._with_capability(request, CAP_ADMIN_OPS)
        if not self._frontend_rebuild.is_busy():
            refusal = self.host_restart_refusal() or ("宿主正在重启" if config.RESTART_REQUESTED else "")
            if refusal:
                raise WebApiError(409, "restart_unavailable", refusal)
        try:
            data = self._frontend_rebuild.start(self.request_host_restart)
        except FrontendRebuildError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return _json({"ok": True, "data": data}, status=202)

    async def admin_tunnel(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": await self._fresh_tunnel_snapshot()})

    async def admin_tunnel_start(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        if self._exposure_service.is_fixed_public_forward():
            return _json({"ok": True, "data": await self._fixed_forward_service.start()})
        started_at = time.perf_counter()
        diag_log_event(logger, "tunnel_start_stage", stage="request")
        snapshot = await self._tunnel_service.start()
        diag_log_slow(
            logger,
            "tunnel_start",
            int(round((time.perf_counter() - started_at) * 1000)),
            stage=str(snapshot.get("status") or ""),
            public_url=str(snapshot.get("public_url") or ""),
        )
        await self._notify_or_schedule_tunnel_public_url(snapshot, reason="manual_tunnel_start")
        return _json({"ok": True, "data": snapshot})

    async def admin_tunnel_stop(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        if self._exposure_service.is_fixed_public_forward():
            return _json({"ok": True, "data": await self._fixed_forward_service.stop()})
        return _json({"ok": True, "data": await self._tunnel_service.stop()})

    async def admin_tunnel_restart(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        return _json({"ok": True, "data": await self.restart_public_exposure()})

    @staticmethod
    def _storage_migration_error(exc: StorageMigrationApiError) -> WebApiError:
        return WebApiError(exc.status, exc.code, exc.message, exc.data)

    async def admin_storage(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = await self.storage_migration_api.snapshot()
        except StorageMigrationApiError as exc:
            raise self._storage_migration_error(exc) from exc
        return _json({"ok": True, "data": data})

    async def admin_storage_preview(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        target_root = body.get("targetRoot", body.get("target_root", ""))
        if not isinstance(target_root, str):
            raise WebApiError(400, "invalid_target_root", "targetRoot 必须是字符串")
        try:
            data = await self.storage_migration_api.preview(target_root)
        except StorageMigrationApiError as exc:
            raise self._storage_migration_error(exc) from exc
        return _json({"ok": True, "data": data}, status=202)

    async def admin_storage_migrate(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        body = await self._parse_json(request)
        plan_id = body.get("planId", body.get("plan_id", ""))
        if not isinstance(plan_id, str) or not plan_id.strip():
            raise WebApiError(400, "invalid_plan_id", "planId 不能为空")
        confirmation = body.get("confirmStopAllAgents", body.get("confirm_stop_all_agents"))
        if type(confirmation) is not bool:
            raise WebApiError(400, "invalid_confirmation", "confirmStopAllAgents 必须是布尔值")
        try:
            data = await self.storage_migration_api.begin(
                plan_id,
                confirm_stop_all_agents=confirmation,
            )
        except StorageMigrationApiError as exc:
            raise self._storage_migration_error(exc) from exc
        return _json({"ok": True, "data": data}, status=202)

    async def admin_storage_cleanup_retry(self, request: web.Request) -> web.Response:
        await self._with_capability(request, CAP_ADMIN_OPS)
        try:
            data = await self.storage_migration_api.retry()
        except StorageMigrationApiError as exc:
            raise self._storage_migration_error(exc) from exc
        return _json({"ok": True, "data": data})

    async def admin_single_bot(self, request: web.Request) -> web.Response:
        auth = await self._with_capability(request, CAP_ADMIN_OPS)
        alias = self._manager_alias(request)
        return _json({"ok": True, "data": {"bot": self._decorate_bot_for_auth(auth, build_bot_summary(self.manager, alias))}})

    async def _auto_refresh_update_status(self) -> None:
        from scripts.update_package import compare_versions
        try:
            status = await asyncio.to_thread(self.update_service.status)
            if not status.get("update_enabled"):
                return
            checked = await asyncio.to_thread(self.update_service.check)
            if (checked["last_check"].get("ok") is not True or checked["last_check"].get("cached")
                    or not checked.get("update_enabled")):
                return
            latest = checked.get("last_available_version")
            if latest and compare_versions(latest, checked.get("current_version", "")) > 0:
                if await asyncio.to_thread(self.update_service.declined_release, latest):
                    return
                async with self.storage_migration_api._lock:
                    self._ensure_update_preparation_allowed()
                    await asyncio.to_thread(self.update_service.start_online, release=checked["last_check"]["release"])
        except Exception as exc:
            logger.warning("自动后台准备更新失败: %s", exc)

    async def _auto_update_loop(self) -> None:
        """Check (and prepare, never apply) updates at startup and then periodically."""
        while True:
            await self._auto_refresh_update_status()
            await asyncio.sleep(UPDATE_AUTO_CHECK_INTERVAL_SECONDS)

    def _update_maintenance_middleware(self):
        @web.middleware
        async def dispatch(request, handler):
            if (self._update_exit_pending or config.UPDATE_DRAINING or config.UPDATE_REQUESTED) and "/api/admin/update" not in request.path and not request.path.endswith("/api/health"):
                raise WebApiError(503, "update_restarting", "更新正在交接，请等待宿主重新启动")
            track = "/api/admin/update" not in request.path and request.method in {"POST", "PATCH", "PUT", "DELETE"}
            if track:
                self._update_active_requests += 1
            try:
                return await handler(request)
            finally:
                if track:
                    self._update_active_requests -= 1
        return dispatch

    def _build_app(self) -> web.Application:
        app = web.Application(
            middlewares=[cors_middleware, diag_slow_request_middleware, error_middleware, self._update_maintenance_middleware(), remote_routes.middleware(self)],
            client_max_size=0,
        )
        self._register_app_routes(app)
        immutable_assets = self._load_vite_immutable_assets()
        base_path = self._web_base_path()
        mount_paths = []
        if base_path:
            mount_paths.append(base_path)
        public_mount_path = self._configured_public_web_base_path()
        if public_mount_path and public_mount_path not in mount_paths:
            mount_paths.append(public_mount_path)
        for mount_path in mount_paths:
            subapp = web.Application(
                client_max_size=0,
            )
            self._register_app_routes(subapp)
            self._register_static_routes(subapp, immutable_assets=immutable_assets)
            self._register_spa_fallback(subapp)
            app.add_subapp(mount_path, subapp)
        self._register_static_routes(app, immutable_assets=immutable_assets)
        self._register_spa_fallback(app)
        return app

    def _register_app_routes(self, app: web.Application) -> None:
        for module in (
            auth_routes,
            announcement_routes,
            cluster_routes,
            codex_usage_routes,
            cost_stats_routes,
            chat_routes,
            chat_read_routes,
            terminal_routes,
            remote_routes,
            debug_routes,
            files_routes,
            html_preview_routes,
            plugin_routes,
            plugin_market_routes,
            git_routes,
            github_routes,
            admin_routes,
            bot_settings_routes,
            lan_chat_routes,
            translation_routes,
            theme_routes,
            schedule_routes,
            agent_provider_routes,
            benchmark_routes,
        ):
            module.register(app, self)
        app.router.add_get("/api/admin/update/jobs/current", self.admin_get_update)
        app.router.add_get("/api/admin/update/jobs/{job_id}/events", self.admin_update_job_events)
        app.router.add_post("/api/admin/update/jobs/{job_id}/{action:apply|cancel|retry}", self.admin_update_job_action)
        app.router.add_post("/api/admin/update/offline/upload", self.admin_update_offline_upload)
        app.router.add_get("/api/notifications/settings", self.get_notification_settings)
        app.router.add_post("/api/notifications/pushplus/test", self.post_pushplus_test)
        app.router.add_get("/api/notifications/ws", self.notifications_ws)

    def _load_vite_immutable_assets(self) -> frozenset[str]:
        manifest_path = Path(self._get_static_dir()) / ".vite" / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("读取 Vite manifest 失败，不启用长期静态缓存: %s", exc)
            return frozenset()
        if not isinstance(manifest, dict):
            logger.warning("Vite manifest 格式无效，不启用长期静态缓存")
            return frozenset()

        assets: set[str] = set()
        for entry in manifest.values():
            if not isinstance(entry, dict):
                continue
            candidates = [entry.get("file")]
            for key in ("css", "assets"):
                referenced = entry.get(key)
                if isinstance(referenced, list):
                    candidates.extend(referenced)
            for candidate in candidates:
                normalized = str(candidate or "").replace("\\", "/").lstrip("/")
                if _VITE_FINGERPRINTED_ASSET_RE.fullmatch(normalized):
                    assets.add(normalized)
        return frozenset(assets)

    @staticmethod
    async def _prepare_vite_static_response(
        request: web.Request,
        response: web.StreamResponse,
        *,
        immutable_assets: frozenset[str],
    ) -> None:
        if response.status not in {200, 206, 304}:
            return
        match_info = request.match_info
        route = getattr(match_info, "route", None)
        if not isinstance(getattr(route, "resource", None), web.StaticResource):
            return
        filename = match_info.get("filename")
        if not isinstance(filename, str):
            return
        normalized_filename = filename.replace("\\", "/").lstrip("/")
        asset_path = f"assets/{normalized_filename}"
        response.headers["Cache-Control"] = _static_asset_cache_control(asset_path, immutable_assets)
        fallback_type = _STATIC_CONTENT_TYPE_FALLBACKS.get(Path(normalized_filename).suffix.lower())
        if fallback_type and response.status != 304 and response.content_type in {"", "application/octet-stream"}:
            response.content_type = fallback_type
        # A precompressed .br/.gz sidecar may be served for this URL, and caches must
        # not hand a compressed body to a client that did not ask for it.
        vary = [item.strip() for item in response.headers.get("Vary", "").split(",") if item.strip()]
        if not any(item.lower() == "accept-encoding" for item in vary):
            vary.append("Accept-Encoding")
        response.headers["Vary"] = ", ".join(vary)

    def _register_static_routes(
        self,
        app: web.Application,
        *,
        immutable_assets: frozenset[str],
    ) -> None:
        assets_dir = Path(self._get_static_dir("assets"))
        if assets_dir.exists():
            app.router.add_static("/assets", path=str(assets_dir), name="assets")

            async def prepare_static_response(request: web.Request, response: web.StreamResponse) -> None:
                await self._prepare_vite_static_response(
                    request,
                    response,
                    immutable_assets=immutable_assets,
                )

            app.on_response_prepare.append(prepare_static_response)

    def _register_spa_fallback(self, app: web.Application) -> None:
        app.router.add_get("/{tail:.*}", self.serve_index, name="index")

    @staticmethod
    def _web_base_path() -> str:
        value = str(WEB_BASE_PATH or "").strip()
        if not value or value == "/":
            return ""
        return value.rstrip("/")

    def _configured_public_web_base_path(self) -> str:
        return _configured_public_web_base_path(self._web_base_path())

    def _public_web_base_path(self, request: web.Request | None = None) -> str:
        base_path = self._web_base_path()
        if request is None:
            return base_path
        return _request_public_web_base_path(request, base_path)

    def _rewrite_public_asset_paths(self, html: str, *, public_base_path: str) -> str:
        base_path = self._web_base_path()
        if not base_path or not public_base_path or public_base_path == base_path:
            return html

        for attribute in ("src", "href"):
            for quote_mark in ('"', "'"):
                for source_prefix in (f"{base_path}/assets/", "/assets/"):
                    html = html.replace(
                        f"{attribute}={quote_mark}{source_prefix}",
                        f"{attribute}={quote_mark}{public_base_path}/assets/",
                    )
        return html

    def _get_static_dir(self, subdir=None):
        """Get static directory path."""
        script_dir = Path(__file__).resolve().parent.parent.parent
        static_dir = script_dir / "front" / "dist"
        if subdir:
            static_dir = static_dir / subdir
        return str(static_dir)

    def _public_runtime_env_script(self, request: web.Request | None = None) -> str:
        base_path = self._web_base_path()
        public_base_path = self._public_web_base_path(request)
        payload = {
            "WEB_BASE_PATH": base_path,
            "VITE_BASE_PATH": public_base_path,
            "VITE_API_BASE_URL": public_base_path,
        }
        return f"<script>window.__TCB_PUBLIC_ENV__={json.dumps(payload, ensure_ascii=False)};</script>"

    def _inject_public_runtime_env(self, html: str, request: web.Request | None = None) -> str:
        public_base_path = self._public_web_base_path(request)
        html = self._rewrite_public_asset_paths(html, public_base_path=public_base_path)
        script = self._public_runtime_env_script(request)
        html_without_stale_env = _PUBLIC_RUNTIME_ENV_SCRIPT_RE.sub("", html)
        head_match = _HEAD_TAG_RE.search(html_without_stale_env)
        if head_match:
            return (
                f"{html_without_stale_env[:head_match.end()]}\n"
                f"    {script}{html_without_stale_env[head_match.end():]}"
            )
        return f"{script}\n{html_without_stale_env}"

    def _is_unmatched_terminal_ws_path(self, request: web.Request) -> bool:
        path = request.path.rstrip("/")
        terminal_paths = ("/terminal/ws", "/terminal/ws-probe")
        if not path.startswith("/node/") or not any(path.endswith(suffix) for suffix in terminal_paths):
            return False
        configured_path = self._web_base_path()
        return not configured_path or not any(path == f"{configured_path}{suffix}" for suffix in terminal_paths)

    async def serve_index(self, request):
        """Serve index.html for SPA routes."""
        if self._is_unmatched_terminal_ws_path(request):
            logger.warning(
                "终端 WebSocket 路径未匹配当前 WEB_BASE_PATH: path=%s configured_base=%s",
                request.path,
                self._web_base_path() or "/",
            )
            return web.Response(
                text=(
                    "Terminal WebSocket route not found for this WEB_BASE_PATH. "
                    f"path={request.path} configured_base={self._web_base_path() or '/'}"
                ),
                status=404,
                content_type="text/plain",
            )
        index_path = Path(self._get_static_dir()) / "index.html"
        if index_path.exists():
            html = index_path.read_text(encoding="utf-8")
            response = web.Response(text=self._inject_public_runtime_env(html, request), content_type="text/html")
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
            return response
        return web.Response(text="Not found", status=404)

    def _publish_chat_sync(self, alias: str, agent_id: str, reason: str) -> None:
        """Forward a session-changed hint to the notification sockets from any thread."""
        loop = getattr(self, "_chat_sync_loop", None)
        if loop is None or loop.is_closed():
            return
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is loop:
            self._notification_service.queue_chat_sync(alias, agent_id, reason)
        else:
            loop.call_soon_threadsafe(self._notification_service.queue_chat_sync, alias, agent_id, reason)

    def _enable_chat_sync(self) -> None:
        self._chat_sync_loop = asyncio.get_running_loop()
        set_chat_sync_publisher(self._publish_chat_sync)

    async def start(self):
        if self._runner is not None:
            return
        app = self._build_app()
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, host=self._host, port=self._port)
        await self._site.start()
        self._enable_chat_sync()
        self._start_chat_queue()
        self._start_loop_stall_watchdog()
        self._loop_lag_task = asyncio.create_task(self._watch_loop_lag(), name="web-loop-lag-watch")
        self._update_task = asyncio.create_task(self._auto_update_loop())
        try:
            self.plugin_market.start_background()
        except Exception as exc:
            logger.warning("插件市场后台刷新未启动: %s", exc)
        try:
            await self.agent_providers.start()
        except Exception as exc:
            logger.warning("智能体供应商服务未启动: %s", exc)
        try:
            if self._fixed_forward_service.should_autostart():
                fixed_snapshot = await self._fixed_forward_service.start()
                logger.debug("固定公网转发状态: %s %s", fixed_snapshot.get("status"), fixed_snapshot.get("public_url") or "")
            if self._tunnel_service.should_autostart():
                tunnel_snapshot = await self._tunnel_service.start()
                await self._notify_or_schedule_tunnel_public_url(tunnel_snapshot, reason="web_server_start")
                logger.debug("Web tunnel 状态: %s %s", tunnel_snapshot.get("status"), tunnel_snapshot.get("public_url") or "")
        except Exception:
            if not os.environ.get("TCB_UPDATE_JOB_ID"):
                raise
            logger.exception("升级启动期间公网隧道暂不可用，核心 Web 已启动")
        local_url = TunnelService._build_local_url(self._host, self._port)
        logger.debug(
            "Web API 已启动: %s (token=%s, allowed_origins=%s, node_id=%s, base_path=%s, public_url=%s, fixed_public_url=%s)",
            local_url,
            "account-auth",
            ",".join(WEB_ALLOWED_ORIGINS),
            TCB_NODE_ID or "",
            self._web_base_path() or "/",
            WEB_PUBLIC_URL or "",
            WEB_FIXED_PUBLIC_FORWARD_URL or "",
        )

    def _log_loop_stall(self, report: dict[str, object]) -> None:
        stall_ms = float(report.get("stall_ms") or 0.0)
        threshold_ms = int(float(report.get("threshold_ms") or diag_loop_lag_ms()))
        diag_log_slow(
            logger,
            "event_loop_stall",
            stall_ms,
            threshold_ms=threshold_ms,
            stall_ms=round(stall_ms, 3),
            detected_at_unix_ms=report.get("detected_at_unix_ms"),
            stack_available=report.get("stack_available"),
            stack=report.get("stack"),
        )

    def _start_loop_stall_watchdog(self) -> None:
        self._loop_stall_watchdog.start(loop_thread_id=threading.get_ident())

    async def _stop_loop_stall_watchdog(self) -> None:
        self._loop_stall_watchdog.stop()
        await asyncio.to_thread(self._loop_stall_watchdog.join, 1.0)

    async def _watch_loop_lag(self) -> None:
        loop = asyncio.get_running_loop()
        interval_seconds = _LOOP_LAG_WATCH_INTERVAL_SECONDS
        expected_at = loop.time() + interval_seconds
        self._loop_stall_watchdog.beat()
        while True:
            await asyncio.sleep(interval_seconds)
            self._loop_stall_watchdog.beat()
            now = loop.time()
            lag_ms = max(0, int(round((now - expected_at) * 1000)))
            expected_at = now + interval_seconds
            self._loop_lag_tracker.observe(lag_ms)
            threshold_ms = diag_loop_lag_ms()
            if lag_ms < threshold_ms or not diag_enabled():
                continue
            pending = [
                task
                for task in asyncio.all_tasks(loop)
                if task is not asyncio.current_task(loop) and not task.done()
            ]
            names: list[str] = []
            stacks: list[str] = []
            for task in pending[:8]:
                name = task.get_name()
                coro = task.get_coro()
                task_name = name or getattr(coro, "__qualname__", "") or type(coro).__name__
                names.append(task_name)
                stack = task.get_stack(limit=2)
                if stack:
                    frame = stack[-1]
                    stacks.append(f"{task_name}:{Path(frame.f_code.co_filename).name}:{frame.f_lineno}:{frame.f_code.co_name}")
            diag_log_slow(
                logger,
                "event_loop_lag",
                lag_ms,
                threshold_ms=threshold_ms,
                lag_ms=lag_ms,
                pending_count=len(pending),
                pending=",".join(names),
                stacks="|".join(stacks),
            )

    async def stop(self, *, preserve_tunnel: bool = False):
        try:
            await self.benchmarks.close()
        except Exception:
            # Sessions still have to be saved.
            logger.exception("停止模型评测失败")
        if self._runner is None:
            onboarding = getattr(self, "weixin_onboarding", None)
            if onboarding is not None:
                await onboarding.close()
            return
        onboarding = getattr(self, "weixin_onboarding", None)
        if onboarding is not None:
            await onboarding.close()
        if self._restart_task is not None and not self._restart_task.done():
            self._restart_task.cancel()
        if self._restart_task is not None:
            await asyncio.gather(self._restart_task, return_exceptions=True)
            self._restart_task = None
        if self._update_task is not None:
            self._update_task.cancel()
            await asyncio.gather(self._update_task, return_exceptions=True)
            self._update_task = None
        plugin_market_service = getattr(self, "_plugin_market_service", None)
        if plugin_market_service is not None:
            await plugin_market_service.shutdown()
        frontend_rebuild = getattr(self, "_frontend_rebuild", None)
        if frontend_rebuild is not None:
            await frontend_rebuild.shutdown()
        if self._agent_providers is not None:
            await self._agent_providers.aclose()
        await self._stop_loop_stall_watchdog()
        if self._loop_lag_task is not None:
            self._loop_lag_task.cancel()
            await asyncio.gather(self._loop_lag_task, return_exceptions=True)
            self._loop_lag_task = None
        if self._tunnel_ready_task is not None:
            self._tunnel_ready_task.cancel()
            await asyncio.gather(self._tunnel_ready_task, return_exceptions=True)
            self._tunnel_ready_task = None
        terminal_tasks = list(self._terminal_tasks)
        self._terminal_tasks.clear()
        for task in terminal_tasks:
            task.cancel()
        if terminal_tasks:
            await asyncio.gather(*terminal_tasks, return_exceptions=True)
        terminal_sockets = list(self._terminal_sockets)
        self._terminal_sockets.clear()
        for ws in terminal_sockets:
            try:
                await ws.close(code=WSCloseCode.GOING_AWAY, message=b"server shutdown")
            except Exception:
                pass
        await self._terminal_manager.shutdown()
        await asyncio.to_thread(remote_routes.get_remote_workspace_service().close_all)
        debug_tasks = list(self._debug_tasks)
        self._debug_tasks.clear()
        for task in debug_tasks:
            task.cancel()
        if debug_tasks:
            await asyncio.gather(*debug_tasks, return_exceptions=True)
        debug_sockets = list(self._debug_sockets)
        self._debug_sockets.clear()
        for ws in debug_sockets:
            try:
                await ws.close(code=WSCloseCode.GOING_AWAY, message=b"server shutdown")
            except Exception:
                pass
        await self._debug_service.shutdown()
        notification_tasks = list(self._notification_tasks)
        self._notification_tasks.clear()
        for task in notification_tasks:
            task.cancel()
        if notification_tasks:
            await asyncio.gather(*notification_tasks, return_exceptions=True)
        await self._stop_chat_queue()
        chat_stream_tasks = list(self._chat_stream_tasks)
        self._chat_stream_tasks.clear()
        for task in chat_stream_tasks:
            task.cancel()
        if chat_stream_tasks:
            await asyncio.gather(*chat_stream_tasks, return_exceptions=True)
        clear_chat_sync_publisher(self._publish_chat_sync)
        self._chat_sync_loop = None
        await self._notification_service.close()
        plugin_service = getattr(self.manager, "plugin_service", None)
        if plugin_service is not None:
            await plugin_service.shutdown()
        await self.lan_chat_service.close()
        await self.inline_completion_service.close()
        await get_translation_service().close()
        await self.language_server_manager.shutdown()
        self.external_source_registry.clear()
        if preserve_tunnel:
            self._tunnel_service.preserve_for_restart()
        else:
            await self._tunnel_service.stop()
        await self._fixed_forward_service.stop()
        await self._runner.cleanup()
        from bot.codex_server.runtime import get_codex_server_registry
        await get_codex_server_registry().aclose()
        await asyncio.to_thread(close_codex_usage_service_sync)
        await asyncio.to_thread(close_cost_stats_service_sync)
        await asyncio.to_thread(close_session_store)
        self._runner = None
        self._site = None
        logger.debug("Web API 已停止")
