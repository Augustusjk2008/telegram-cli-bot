"""全局配置、常量、日志初始化"""

import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, List, Optional, Set

from bot.cli_params import CLI_MODEL_OPTION_TYPES, normalize_cli_model_options

try:
    import winreg as _WINREG
except ImportError:
    _WINREG = None

_WINDOWS_SYSTEM_ENV_SUBKEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
_WINDOWS_ENV_REF_RE = re.compile(r"%([^%]+)%")

# 加载 .env 文件中的环境变量
_INITIAL_PROCESS_ENV = dict(os.environ)
_INITIAL_PROCESS_ENV_KEYS = {key.casefold() for key in _INITIAL_PROCESS_ENV}
_INITIAL_PROCESS_ENV_NAMES = {key.casefold(): key for key in _INITIAL_PROCESS_ENV}
_RUNTIME_SYSTEM_ENV_NAMES: dict[str, str] = {}
try:
    from dotenv import dotenv_values, load_dotenv
    _DOTENV_VALUES = {
        key: value
        for key, value in dotenv_values().items()
        if value is not None
    }
    load_dotenv()
except ImportError:
    dotenv_values = None
    _DOTENV_VALUES = {}
    pass  # python-dotenv 未安装时跳过

# ============ 环境变量读取 ============
def _split_csv_env(raw_value: str) -> List[str]:
    return [item.strip() for item in (raw_value or "").split(",") if item.strip()]


def _parse_cli_model_options(raw_value: str) -> list[str] | dict[str, list[str]]:
    """Parse the legacy CSV or the per-CLI JSON model table."""
    value = str(raw_value or "").strip()
    if not value:
        return normalize_cli_model_options([])

    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return normalize_cli_model_options(_split_csv_env(value))

    if isinstance(payload, list):
        return normalize_cli_model_options(payload)
    if not isinstance(payload, dict):
        logging.warning("忽略无效的 CLI_MODEL_OPTIONS：必须是 CSV 或 JSON object")
        return normalize_cli_model_options([])

    parsed: dict[str, list[str]] = {}
    for key, options in payload.items():
        cli_type = str(key or "").strip().lower()
        if cli_type not in CLI_MODEL_OPTION_TYPES:
            logging.warning("忽略无效的 CLI_MODEL_OPTIONS.%s：不支持的 CLI 类型", key)
            continue
        if not isinstance(options, list):
            logging.warning("忽略无效的 CLI_MODEL_OPTIONS.%s：必须是字符串数组", key)
            continue
        parsed[cli_type] = normalize_cli_model_options(options)
    return parsed


def _parse_cli_global_extra_args(raw_value: str) -> dict[str, list[str]]:
    value = (raw_value or "").strip()
    if not value:
        return {}
    try:
        payload: Any = json.loads(value)
    except json.JSONDecodeError as exc:
        logging.warning("忽略无效的 CLI_GLOBAL_EXTRA_ARGS JSON: %s", exc)
        return {}
    if not isinstance(payload, dict):
        logging.warning("忽略无效的 CLI_GLOBAL_EXTRA_ARGS：必须是 JSON object")
        return {}

    parsed: dict[str, list[str]] = {}
    for key, args in payload.items():
        cli_type = str(key or "").strip().lower()
        if cli_type not in SUPPORTED_CLI_TYPES:
            logging.warning("忽略无效的 CLI_GLOBAL_EXTRA_ARGS.%s：不支持的 CLI 类型", key)
            continue
        if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
            logging.warning("忽略无效的 CLI_GLOBAL_EXTRA_ARGS.%s：必须是字符串数组", key)
            return {}
        parsed[cli_type] = [item for item in args if item.strip()]
    return parsed


def _get_project_config(name: str, default: str = "") -> str:
    """读取项目配置，优先使用当前进程显式环境变量，其次回退到仓库 .env。"""
    env_value = os.environ.get(name)
    if env_value is not None and str(env_value).strip():
        return str(env_value)
    dotenv_value = _DOTENV_VALUES.get(name)
    if dotenv_value is not None and str(dotenv_value).strip():
        return str(dotenv_value)
    return default


def _get_project_bool(name: str, default: bool = False) -> bool:
    value = _get_project_config(name, "true" if default else "false").strip().lower()
    return value in {"1", "true", "yes", "on"}


SERVICE_MODE_ENV = "CLI_BRIDGE_SERVICE_MODE"


def is_service_mode() -> bool:
    """Return whether the host was launched by a background service manager."""
    raw_value = os.environ.get(SERVICE_MODE_ENV)
    if raw_value is None:
        raw_value = _DOTENV_VALUES.get(SERVICE_MODE_ENV, "")
    return str(raw_value or "").strip().lower() in {"1", "true", "yes", "on"}


def _get_project_float(name: str, default: float) -> float:
    raw_value = _get_project_config(name, str(default)).strip()
    try:
        value = float(raw_value)
    except ValueError:
        logging.warning("忽略无效的浮点配置 %s=%s，使用默认值 %s", name, raw_value, default)
        return default
    if not math.isfinite(value):
        logging.warning("忽略非有限浮点配置 %s=%s，使用默认值 %s", name, raw_value, default)
        return default
    return value


def _get_project_int(name: str, default: int) -> int:
    raw_value = _get_project_config(name, str(default)).strip()
    try:
        return int(raw_value)
    except ValueError:
        logging.warning("忽略无效的整数配置 %s=%s，使用默认值 %s", name, raw_value, default)
        return default


def _get_project_optional_int(name: str, default: int = 0) -> int:
    raw_value = _get_project_config(name, "").strip()
    if not raw_value:
        return default
    try:
        return int(raw_value)
    except ValueError:
        logging.warning("忽略无效的整数配置 %s=%s，使用默认值 %s", name, raw_value, default)
        return default


_NODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _normalize_node_id(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        return ""
    if not _NODE_ID_RE.fullmatch(normalized):
        logging.warning("忽略无效的 TCB_NODE_ID=%s", normalized)
        return ""
    return normalized


def _normalize_base_path(value: str, node_id: str) -> str:
    normalized = str(value or "").strip()
    if not normalized or normalized == "/":
        return ""
    normalized = normalized.rstrip("/")
    expected = f"/node/{node_id}" if node_id else ""
    if expected and normalized == expected:
        return normalized
    logging.warning("忽略无效的 WEB_BASE_PATH=%s，必须为空或等于 %s", normalized, expected or "/node/<TCB_NODE_ID>")
    return ""


def _effective_frontend_base_path(name: str, web_base_path: str) -> str:
    raw_value = _get_project_config(name, "").strip()
    if not raw_value:
        return web_base_path
    normalized = raw_value.rstrip("/") if raw_value != "/" else ""
    if normalized == web_base_path:
        return web_base_path
    logging.warning("忽略无效的 %s=%s，必须为空或等于 WEB_BASE_PATH=%s", name, raw_value, web_base_path)
    return web_base_path


DEFAULT_APP_UPDATE_REPOSITORY = "https://github.com/Augustusjk2008/telegram-cli-bot"
DEFAULT_PLUGIN_MARKET_URL = "https://www.rnncode.cn/plugin-market/v1/"

# ============ 常量定义 ============
CLI_COMMANDS = {
    "codex": "codex",
    "codex_server": "codex",
    "claude": "claude",
    "antigravity": "agy",
    "deepseek": "dsh",
    "opencode": "opencode",
}
SUPPORTED_CLI_TYPES = set(CLI_COMMANDS)
CLI_ENV_EXCLUDED_NAMES = frozenset({
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_BASE_URL",
})


def build_cli_environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build a child environment without unsupported Claude overrides."""
    environment = dict(os.environ if source is None else source)
    for name in CLI_ENV_EXCLUDED_NAMES:
        environment.pop(name, None)
    return environment


def _refresh_environment_config() -> None:
    """Refresh values derived from the current process environment."""
    global ALLOWED_USER_IDS, CLI_TYPE, CLI_PATH, TCB_CODEX_SERVER_VOICE_ENABLED
    global TELEGRAM_ENABLED, TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER_IDS, TELEGRAM_BROADCAST_COMPLETIONS
    global WEIXIN_ENABLED, WEIXIN_ACCOUNT_ID, WEIXIN_TOKEN, WEIXIN_BASE_URL, WEIXIN_ALLOWED_USER_IDS
    global CLI_MODEL_OPTIONS
    global CLI_GLOBAL_EXTRA_ARGS, MODEL_PRICES_FILE, WORKING_DIR, CLAUDE_DONE_DETECTOR_ENABLED
    global CLAUDE_DONE_QUIET_SECONDS, CLAUDE_DONE_SENTINEL_MODE, MANAGED_BOTS_FILE, WEB_ENABLED
    global WEB_HOST, WEB_PORT, WEB_PUBLIC_URL, WEB_ALLOWED_ORIGINS, WEB_DEFAULT_USER_ID
    global ENDLESS_CONTINUE_DELAY_SECONDS
    global TCB_GIT_LOCAL_TIMEOUT_SECONDS, TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS, TCB_GIT_REMOTE_TIMEOUT_SECONDS
    global WEB_TERMINAL_SHELL_PATH, TCB_NODE_ID, WEB_BASE_PATH, EFFECTIVE_VITE_BASE_PATH
    global EFFECTIVE_VITE_API_BASE_URL, WEB_FIXED_PUBLIC_FORWARD_ENABLED, WEB_FIXED_PUBLIC_FORWARD_URL
    global TCB_HUB_FRPS_PORT, TCB_HUB_NODE_TOKEN, TCB_HUB_FRPS_TOKEN, TCB_HUB_FRPC_PATH
    global TCB_HUB_FRPC_AUTOSTART, WEB_TUNNEL_MODE, WEB_TUNNEL_AUTOSTART
    global WEB_TUNNEL_CLOUDFLARED_PATH, WEB_TUNNEL_STATE_FILE, APP_UPDATE_REPOSITORY, GITHUB_OAUTH_CLIENT_ID
    global TCB_STORAGE_MIGRATION_WORKERS
    global TCB_LSP_ENABLED, TCB_LSP_PYRIGHT_COMMAND, TCB_LSP_TYPESCRIPT_COMMAND
    global TCB_LSP_CLANGD_COMMAND, TCB_LSP_REQUEST_TIMEOUT_SECONDS, TCB_LSP_IDLE_TIMEOUT_SECONDS
    global TCB_LSP_MAX_RUNTIMES, TCB_LSP_EXTERNAL_SOURCES_ENABLED, CHAT_COMPLETION_NOTIFY_ENABLED
    global PUSHPLUS_ENABLED, PUSHPLUS_TOKEN, PUSHPLUS_TOPIC, PUSHPLUS_TEMPLATE, PUSHPLUS_CHANNEL
    global PUSHPLUS_API_URL, PUSHPLUS_TIMEOUT_SECONDS, PUSHPLUS_PREVIEW_CHARS
    global WEB_AUTO_OPEN_BROWSER, TCB_KEEP_AWAKE
    global SERVICE_LOG_ENABLED, SERVICE_LOG_MAX_BYTES, SERVICE_LOG_BACKUP_COUNT
    global PLUGIN_MARKET_ENABLED, PLUGIN_MARKET_URL, PLUGIN_MARKET_PIP_INDEX_URL

    allowed_user_ids: list[int] = []
    allowed_raw = os.environ.get("ALLOWED_USER_IDS", "")
    for uid in allowed_raw.split(","):
        uid = uid.strip()
        if uid:
            try:
                allowed_user_ids.append(int(uid))
            except ValueError:
                logging.warning("忽略无效的用户ID: %s", uid)
    ALLOWED_USER_IDS = allowed_user_ids

    TELEGRAM_ENABLED = _get_project_bool("TELEGRAM_ENABLED", False)
    TELEGRAM_BOT_TOKEN = _get_project_config("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_ALLOWED_USER_IDS = set()
    for uid in _split_csv_env(_get_project_config("TELEGRAM_ALLOWED_USER_IDS", "")):
        if uid.isascii() and uid.isdigit() and int(uid) > 0:
            TELEGRAM_ALLOWED_USER_IDS.add(int(uid))
        else:
            logging.warning("忽略无效的 TELEGRAM_ALLOWED_USER_IDS 项：需要正整数用户 ID")
    TELEGRAM_BROADCAST_COMPLETIONS = _get_project_bool("TELEGRAM_BROADCAST_COMPLETIONS", False)

    WEIXIN_ENABLED = _get_project_bool("WEIXIN_ENABLED", False)
    WEIXIN_ACCOUNT_ID = _get_project_config("WEIXIN_ACCOUNT_ID", "").strip()
    WEIXIN_TOKEN = _get_project_config("WEIXIN_TOKEN", "").strip()
    WEIXIN_BASE_URL = _get_project_config("WEIXIN_BASE_URL", "https://ilinkai.weixin.qq.com").strip() or "https://ilinkai.weixin.qq.com"
    WEIXIN_ALLOWED_USER_IDS = set(_split_csv_env(_get_project_config("WEIXIN_ALLOWED_USER_IDS", "")))

    CLI_TYPE = _get_project_config("CLI_TYPE", "codex").strip().lower()
    configured_cli_path = _get_project_config("CLI_PATH", "").strip()
    CLI_PATH = configured_cli_path or CLI_COMMANDS.get(CLI_TYPE, "codex")
    TCB_CODEX_SERVER_VOICE_ENABLED = _get_project_bool("TCB_CODEX_SERVER_VOICE_ENABLED", False)
    CLI_MODEL_OPTIONS = _parse_cli_model_options(_get_project_config("CLI_MODEL_OPTIONS", ""))
    CLI_GLOBAL_EXTRA_ARGS = _parse_cli_global_extra_args(_get_project_config("CLI_GLOBAL_EXTRA_ARGS", "{}"))
    MODEL_PRICES_FILE = _get_project_config("MODEL_PRICES_FILE", "").strip()
    WORKING_DIR = os.path.abspath(os.path.expanduser(os.environ.get("WORKING_DIR", os.getcwd())))
    CLAUDE_DONE_DETECTOR_ENABLED = os.environ.get("CLAUDE_DONE_DETECTOR_ENABLED", "false").lower() == "true"
    CLAUDE_DONE_QUIET_SECONDS = float(os.environ.get("CLAUDE_DONE_QUIET_SECONDS", "2"))
    CLAUDE_DONE_SENTINEL_MODE = os.environ.get("CLAUDE_DONE_SENTINEL_MODE", "nonce").strip().lower()
    MANAGED_BOTS_FILE = os.environ.get("MANAGED_BOTS_FILE", "managed_bots.json")
    TCB_STORAGE_MIGRATION_WORKERS = min(4, max(1, _get_project_int("TCB_STORAGE_MIGRATION_WORKERS", 2)))

    WEB_ENABLED = os.environ.get("WEB_ENABLED", "false").lower() == "true"
    service_mode = is_service_mode()
    WEB_AUTO_OPEN_BROWSER = _get_project_bool("WEB_AUTO_OPEN_BROWSER", not service_mode)
    TCB_KEEP_AWAKE = _get_project_bool("TCB_KEEP_AWAKE", not service_mode)
    SERVICE_LOG_ENABLED = service_mode and (
        _get_project_bool("TCB_SERVICE_LOG_ENABLED", False)
        or bool(_get_project_config("TCB_SERVICE_LOG_PATH", "").strip())
    )
    SERVICE_LOG_MAX_BYTES = max(64 * 1024, _get_project_int("TCB_SERVICE_LOG_MAX_BYTES", 5 * 1024 * 1024))
    SERVICE_LOG_BACKUP_COUNT = min(20, max(1, _get_project_int("TCB_SERVICE_LOG_BACKUP_COUNT", 5)))
    WEB_HOST = _get_project_config("WEB_HOST", "0.0.0.0").strip() or "0.0.0.0"
    WEB_PORT = int(_get_project_config("WEB_PORT", "8765"))
    ENDLESS_CONTINUE_DELAY_SECONDS = max(0.0, _get_project_float("ENDLESS_CONTINUE_DELAY_SECONDS", 120.0))
    # Web Git command time limits. Local covers every command that neither writes the
    # index nor talks to a remote (status/diff/log/ls-files/...); the index-write limit
    # never drops below it.
    TCB_GIT_LOCAL_TIMEOUT_SECONDS = max(0.1, _get_project_float("TCB_GIT_LOCAL_TIMEOUT_SECONDS", 10.0))
    TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS = max(
        TCB_GIT_LOCAL_TIMEOUT_SECONDS,
        _get_project_float("TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS", 300.0),
    )
    TCB_GIT_REMOTE_TIMEOUT_SECONDS = max(1.0, _get_project_float("TCB_GIT_REMOTE_TIMEOUT_SECONDS", 300.0))
    WEB_PUBLIC_URL = os.environ.get("WEB_PUBLIC_URL", "").strip()
    WEB_ALLOWED_ORIGINS = _split_csv_env(os.environ.get("WEB_ALLOWED_ORIGINS", ""))
    WEB_DEFAULT_USER_ID = ALLOWED_USER_IDS[0] if ALLOWED_USER_IDS else 1
    WEB_TERMINAL_SHELL_PATH = _get_project_config("WEB_TERMINAL_SHELL_PATH", "").strip()
    TCB_NODE_ID = _normalize_node_id(_get_project_config("TCB_NODE_ID", ""))
    WEB_BASE_PATH = _normalize_base_path(_get_project_config("WEB_BASE_PATH", ""), TCB_NODE_ID)
    EFFECTIVE_VITE_BASE_PATH = _effective_frontend_base_path("VITE_BASE_PATH", WEB_BASE_PATH)
    EFFECTIVE_VITE_API_BASE_URL = _effective_frontend_base_path("VITE_API_BASE_URL", WEB_BASE_PATH)
    WEB_FIXED_PUBLIC_FORWARD_ENABLED = _get_project_bool("WEB_FIXED_PUBLIC_FORWARD_ENABLED", False)
    WEB_FIXED_PUBLIC_FORWARD_URL = _get_project_config("WEB_FIXED_PUBLIC_FORWARD_URL", "").strip()
    TCB_HUB_FRPS_PORT = _get_project_optional_int("TCB_HUB_FRPS_PORT", 0)
    TCB_HUB_NODE_TOKEN = _get_project_config("TCB_HUB_NODE_TOKEN", "").strip()
    TCB_HUB_FRPS_TOKEN = _get_project_config("TCB_HUB_FRPS_TOKEN", "").strip()
    TCB_HUB_FRPC_PATH = _get_project_config("TCB_HUB_FRPC_PATH", "").strip()
    TCB_HUB_FRPC_AUTOSTART = _get_project_bool("TCB_HUB_FRPC_AUTOSTART", True)
    WEB_TUNNEL_MODE = os.environ.get("WEB_TUNNEL_MODE", "disabled").strip().lower() or "disabled"
    WEB_TUNNEL_AUTOSTART = os.environ.get("WEB_TUNNEL_AUTOSTART", "true").lower() == "true"
    WEB_TUNNEL_CLOUDFLARED_PATH = os.environ.get("WEB_TUNNEL_CLOUDFLARED_PATH", "").strip()
    WEB_TUNNEL_STATE_FILE = os.environ.get("WEB_TUNNEL_STATE_FILE", ".web_tunnel_state.json").strip() or ".web_tunnel_state.json"
    APP_UPDATE_REPOSITORY = _get_project_config("APP_UPDATE_REPOSITORY", DEFAULT_APP_UPDATE_REPOSITORY).strip()
    # Public client ID of a GitHub OAuth App with device flow enabled; empty
    # keeps GitHub sign-in to personal access tokens.
    GITHUB_OAUTH_CLIENT_ID = _get_project_config("GITHUB_OAUTH_CLIENT_ID", "").strip()
    # Official plugin market: a base directory holding index.json, or the index URL itself.
    PLUGIN_MARKET_ENABLED = _get_project_bool("PLUGIN_MARKET_ENABLED", True)
    PLUGIN_MARKET_URL = _get_project_config("PLUGIN_MARKET_URL", DEFAULT_PLUGIN_MARKET_URL).strip()
    PLUGIN_MARKET_PIP_INDEX_URL = _get_project_config("PLUGIN_MARKET_PIP_INDEX_URL", "").strip()

    TCB_LSP_ENABLED = _get_project_bool("TCB_LSP_ENABLED", False)
    TCB_LSP_PYRIGHT_COMMAND = _get_project_config("TCB_LSP_PYRIGHT_COMMAND", "").strip()
    TCB_LSP_TYPESCRIPT_COMMAND = _get_project_config("TCB_LSP_TYPESCRIPT_COMMAND", "").strip()
    TCB_LSP_CLANGD_COMMAND = _get_project_config("TCB_LSP_CLANGD_COMMAND", "").strip()
    TCB_LSP_REQUEST_TIMEOUT_SECONDS = max(1.0, _get_project_float("TCB_LSP_REQUEST_TIMEOUT_SECONDS", 10.0))
    TCB_LSP_IDLE_TIMEOUT_SECONDS = max(30.0, _get_project_float("TCB_LSP_IDLE_TIMEOUT_SECONDS", 300.0))
    TCB_LSP_MAX_RUNTIMES = min(128, max(1, _get_project_int("TCB_LSP_MAX_RUNTIMES", 8)))
    TCB_LSP_EXTERNAL_SOURCES_ENABLED = _get_project_bool("TCB_LSP_EXTERNAL_SOURCES_ENABLED", False)

    CHAT_COMPLETION_NOTIFY_ENABLED = _get_project_bool("CHAT_COMPLETION_NOTIFY_ENABLED", True)
    PUSHPLUS_ENABLED = _get_project_bool("PUSHPLUS_ENABLED", False)
    PUSHPLUS_TOKEN = _get_project_config("PUSHPLUS_TOKEN", "").strip()
    PUSHPLUS_TOPIC = _get_project_config("PUSHPLUS_TOPIC", "").strip()
    PUSHPLUS_TEMPLATE = _get_project_config("PUSHPLUS_TEMPLATE", "markdown").strip() or "markdown"
    PUSHPLUS_CHANNEL = _get_project_config("PUSHPLUS_CHANNEL", "wechat").strip() or "wechat"
    PUSHPLUS_API_URL = _get_project_config("PUSHPLUS_API_URL", "https://www.pushplus.plus/send").strip() or "https://www.pushplus.plus/send"
    PUSHPLUS_TIMEOUT_SECONDS = _get_project_float("PUSHPLUS_TIMEOUT_SECONDS", 5.0)
    PUSHPLUS_PREVIEW_CHARS = _get_project_int("PUSHPLUS_PREVIEW_CHARS", 300)

    if CLI_TYPE not in SUPPORTED_CLI_TYPES:
        logging.warning("CLI_TYPE=%s 已不再受支持，自动回退为 codex", CLI_TYPE)
        CLI_TYPE = "codex"
        if not CLI_PATH:
            CLI_PATH = CLI_TYPE


_refresh_environment_config()


def _read_windows_registry_values(registry: Any, root: Any, subkey: str) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        with registry.OpenKey(root, subkey) as key:
            value_count = registry.QueryInfoKey(key)[1]
            for index in range(value_count):
                name, value, _value_kind = registry.EnumValue(key, index)
                if not isinstance(name, str):
                    continue
                if isinstance(value, bytes):
                    value = value.decode(errors="replace")
                if isinstance(value, (str, int, float)):
                    values[name] = str(value)
    except FileNotFoundError:
        return {}
    return values


def _expand_windows_environment_values(values: dict[str, str]) -> dict[str, str]:
    by_key = {key.casefold(): value for key, value in os.environ.items()}
    by_key.update({key.casefold(): value for key, value in values.items()})
    expanded = dict(values)
    for _ in range(10):
        changed = False
        for key, value in expanded.items():
            next_value = _WINDOWS_ENV_REF_RE.sub(
                lambda match: by_key.get(match.group(1).casefold(), match.group(0)),
                value,
            )
            if next_value != value:
                expanded[key] = next_value
                by_key[key.casefold()] = next_value
                changed = True
        if not changed:
            break
    return expanded


def _read_windows_environment(registry: Any | None = None) -> dict[str, str] | None:
    registry = registry or _WINREG
    if registry is None:
        return None

    system_values = _read_windows_registry_values(
        registry,
        registry.HKEY_LOCAL_MACHINE,
        _WINDOWS_SYSTEM_ENV_SUBKEY,
    )
    user_values = _read_windows_registry_values(
        registry,
        registry.HKEY_CURRENT_USER,
        "Environment",
    )
    merged: dict[str, str] = {}
    merged_by_key: dict[str, str] = {}
    for name, value in system_values.items():
        merged[name] = value
        merged_by_key[name.casefold()] = name
    for name, value in user_values.items():
        normalized_name = name.casefold()
        previous_name = merged_by_key.get(normalized_name)
        if normalized_name == "path" and previous_name:
            system_path = merged[previous_name].strip()
            user_path = value.strip()
            value = os.pathsep.join(item for item in (system_path, user_path) if item)
        if previous_name and previous_name != name:
            merged.pop(previous_name, None)
        merged[name] = value
        merged_by_key[normalized_name] = name
    return _expand_windows_environment_values(merged)


def reload_project_env(
    env_path: str | os.PathLike[str] | None = None,
    keys: Optional[Set[str]] = None,
) -> dict[str, list[str]]:
    """Reload project dotenv values while preserving startup process overrides.

    A running process has its own environment block. Values inherited from the
    launcher are kept authoritative; values previously loaded from `.env` are
    refreshed so future child processes can see edits without a process restart.
    When `keys` is given, only those keys are refreshed; other `.env` edits stay
    unapplied until a full reload.
    """
    global _DOTENV_VALUES
    if dotenv_values is None:
        return {"changed_keys": []}

    path = os.fspath(env_path) if env_path is not None else None
    parsed_values = {
        key: value
        for key, value in dotenv_values(path).items()
        if value is not None
    }
    previous_dotenv_values = dict(_DOTENV_VALUES)
    if keys is not None:
        parsed_values = {
            **{key: value for key, value in previous_dotenv_values.items() if key not in keys},
            **{key: value for key, value in parsed_values.items() if key in keys},
        }
    managed_keys = {
        key
        for key in (set(previous_dotenv_values) | set(parsed_values))
        if (keys is None or key in keys)
        and key.casefold() not in _INITIAL_PROCESS_ENV_KEYS
        and key.casefold() not in _RUNTIME_SYSTEM_ENV_NAMES
    }
    before_values = {key: os.environ.get(key) for key in managed_keys}
    try:
        for key in managed_keys:
            if key in parsed_values:
                os.environ[key] = str(parsed_values[key])
            else:
                os.environ.pop(key, None)
        _DOTENV_VALUES = parsed_values
        _refresh_environment_config()
    except Exception:
        for key, value in before_values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _DOTENV_VALUES = previous_dotenv_values
        _refresh_environment_config()
        raise

    changed_keys = [
        key
        for key in managed_keys
        if before_values.get(key) != os.environ.get(key)
    ]
    return {"changed_keys": sorted(changed_keys)}


def project_env_for_restart(env_path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """Return this process's environment with `.env` values re-read from the file.

    Saving `.env` leaves the running environment alone, but the host started by the
    next restart reads the file afresh. Build steps that must agree with that host,
    such as a frontend rebuild, use this instead of `os.environ`. Launcher-provided
    values stay authoritative, as in `reload_project_env`.
    """
    environment = dict(os.environ)
    if dotenv_values is None:
        return environment
    path = os.fspath(env_path) if env_path is not None else None
    parsed_values = {key: value for key, value in dotenv_values(path).items() if value is not None}
    names = {key.casefold(): key for key in environment} if os.name == "nt" else {}
    for key in set(_DOTENV_VALUES) | set(parsed_values):
        folded = key.casefold()
        if folded in _INITIAL_PROCESS_ENV_KEYS or folded in _RUNTIME_SYSTEM_ENV_NAMES:
            continue
        environment.pop(names.get(folded, key), None)
        if key in parsed_values:
            environment[key] = str(parsed_values[key])
    return environment


def reload_system_environment(env_path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Reload Windows user/system environment values into this process."""
    global _RUNTIME_SYSTEM_ENV_NAMES
    registry_values = _read_windows_environment()
    if registry_values is None:
        return {"supported": False, "changed_keys": []}

    previous_names = dict(_RUNTIME_SYSTEM_ENV_NAMES)
    next_names = {key.casefold(): key for key in registry_values}
    all_keys = set(previous_names) | set(next_names)
    before_values = {
        key: os.environ.get(previous_names.get(key) or next_names.get(key) or key)
        for key in all_keys
    }
    try:
        _RUNTIME_SYSTEM_ENV_NAMES = next_names
        for name, value in registry_values.items():
            os.environ[name] = value
        for key, name in previous_names.items():
            if key in next_names:
                continue
            initial_name = _INITIAL_PROCESS_ENV_NAMES.get(key)
            if initial_name is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = _INITIAL_PROCESS_ENV[initial_name]
        project_result = reload_project_env(env_path)
    except Exception:
        for key in all_keys:
            name = previous_names.get(key) or next_names.get(key) or key
            previous_value = before_values.get(key)
            if previous_value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = previous_value
        _RUNTIME_SYSTEM_ENV_NAMES = previous_names
        _refresh_environment_config()
        raise

    changed_keys = [
        next_names.get(key) or previous_names.get(key) or key
        for key in all_keys
        if before_values.get(key) != os.environ.get(next_names.get(key) or previous_names.get(key) or key)
    ]
    changed_keys.extend(project_result.get("changed_keys", []))
    return {
        "supported": True,
        "changed_keys": sorted(set(changed_keys)),
    }


def default_cli_path(cli_type: str) -> str:
    if cli_type == CLI_TYPE:
        return CLI_PATH
    return CLI_COMMANDS.get(cli_type, "codex")


DANGEROUS_COMMANDS: Set[str] = {
    "dd",
    "mkfs",
    "format",
    "del",
    "erase",
    ":(){:|:&};:",
    "shutdown",
    "reboot",
    "halt",
    "poweroff",
    "init",
    "systemctl",
    "service",
    "kill",
    "pkill",
    "killall",
}

MAIN_LOOP_RETRY_DELAY = 5

RESERVED_ALIASES = {"main"}


BOT_ALIAS_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,31}$")

# ============ Logging 初始化 ============
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)


_SERVICE_LOG_HANDLER_MARKER = "_tcb_service_log_handler"
_SERVICE_LOG_SECRET_NAMES = (
    "TELEGRAM_BOT_TOKEN",
    "WEIXIN_TOKEN",
    "TCB_HUB_NODE_TOKEN",
    "TCB_HUB_FRPS_TOKEN",
    "PUSHPLUS_TOKEN",
    "CLI_BRIDGE_UPDATE_HANDOFF_TOKEN",
    "TCB_UPDATE_HEALTH_TOKEN",
)


def get_service_log_path() -> Path:
    """Return the service log path outside the program installation."""
    configured = _get_project_config("TCB_SERVICE_LOG_PATH", "").strip()
    if configured:
        return Path(os.path.expandvars(os.path.expanduser(configured))).absolute()
    from bot.runtime_paths import get_app_data_root
    return get_app_data_root() / "logs" / "orbit-safe-claw-service.log"


def service_log_status() -> dict[str, Any]:
    """Return non-sensitive service logging status for diagnostics and launchers."""
    if not SERVICE_LOG_ENABLED:
        return {"enabled": False, "path": ""}
    return {"enabled": True, "path": str(get_service_log_path())}


def _redact_log_text(value: str) -> str:
    text = str(value)
    for name in _SERVICE_LOG_SECRET_NAMES:
        secret = os.environ.get(name, "") or _DOTENV_VALUES.get(name, "") or ""
        if len(str(secret)) >= 4:
            text = text.replace(str(secret), "[REDACTED]")
    # Also cover common header and query-string forms that may be assembled at
    # runtime rather than read directly from the environment.
    text = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)((?:token|api[_-]?key|secret|password)\s*[=:]\s*)[^\s,;]+", r"\1[REDACTED]", text)
    return text


class _SecretRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = _redact_log_text(record.getMessage())
            record.args = ()
        except Exception:
            # Logging must never break the host while handling an unusual
            # object whose string conversion raises.
            pass
        return True


def configure_service_logging() -> Path | None:
    """Install an opt-in rotating file handler for service-mode diagnostics."""
    if not SERVICE_LOG_ENABLED:
        return None
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if getattr(handler, _SERVICE_LOG_HANDLER_MARKER, False):
            return get_service_log_path()
    path = get_service_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        redactor = _SecretRedactingFilter()
        for existing_handler in root_logger.handlers:
            if not any(isinstance(item, _SecretRedactingFilter) for item in existing_handler.filters):
                existing_handler.addFilter(redactor)
        handler = RotatingFileHandler(
            path,
            maxBytes=SERVICE_LOG_MAX_BYTES,
            backupCount=SERVICE_LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
        handler.addFilter(redactor)
        setattr(handler, _SERVICE_LOG_HANDLER_MARKER, True)
        root_logger.addHandler(handler)
        logger.info("服务日志已启用: %s", path)
        return path
    except OSError as exc:
        logger.warning("无法启用服务日志 %s: %s", path, exc)
        return None

# ============ 全局可变状态 ============
RESTART_REQUESTED = False
RESTART_EVENT: Optional[asyncio.Event] = None
SHUTDOWN_REQUESTED = False
SHUTDOWN_EVENT: Optional[asyncio.Event] = None
RESTART_EXIT_CODE = 75
UPDATE_EXIT_CODE = 76
UPDATE_REQUESTED = False
UPDATE_DRAINING = False
UPDATE_JOB_ID = ""
MIGRATIONS_READY = False
RESTART_SUPERVISOR_ENV = "CLI_BRIDGE_SUPERVISOR"

configure_service_logging()


# ============ 重启相关函数 ============
def build_reexec_args() -> tuple[str, list[str]]:
    """构建当前进程的重启命令，优先保留原始调用方式。"""
    python_exe = sys.executable
    orig_argv = getattr(sys, "orig_argv", None) or []
    if len(orig_argv) >= 2:
        return python_exe, [python_exe, *orig_argv[1:]]

    script = sys.argv[0] if sys.argv else "bot_advanced.py"
    if script and script != "-m":
        script = os.path.abspath(script)
    return python_exe, [python_exe, script, *sys.argv[1:]]


def is_supervised_restart() -> bool:
    """当前进程是否由外部启动器托管。"""
    return os.environ.get(RESTART_SUPERVISOR_ENV, "").strip() == "1"


def reexec_current_process() -> None:
    """用当前解释器和参数重启整个进程（可重新加载代码）。"""
    python_exe, args = build_reexec_args()

    logger.warning("正在执行进程级重启: %s", args)
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os.execv(python_exe, args)


def request_restart():
    """请求主循环重启"""
    global RESTART_REQUESTED
    RESTART_REQUESTED = True
    if RESTART_EVENT is not None:
        RESTART_EVENT.set()
    logger.info("重启请求已发出")


def request_shutdown() -> None:
    """Request a graceful host shutdown without changing restart state."""
    global SHUTDOWN_REQUESTED
    if SHUTDOWN_REQUESTED:
        return
    SHUTDOWN_REQUESTED = True
    if SHUTDOWN_EVENT is not None:
        SHUTDOWN_EVENT.set()
    logger.info("收到优雅关闭请求")


def is_keep_awake_enabled() -> bool:
    """Return whether this process should inhibit desktop sleep."""
    return bool(TCB_KEEP_AWAKE)


def is_sleep_inhibition_enabled() -> bool:
    """Compatibility name for callers that describe the power policy directly."""
    return is_keep_awake_enabled()


def should_keep_awake() -> bool:
    """Return the effective sleep-inhibition setting."""
    return is_keep_awake_enabled()


def request_update(job_id: str, state_file: str) -> None:
    """Request the supervised upgrade handoff after the host has flushed sessions."""
    global UPDATE_REQUESTED, UPDATE_JOB_ID, UPDATE_DRAINING
    if os.environ.get("CLI_BRIDGE_UPDATE_PROTOCOL", "").strip() != "1":
        raise RuntimeError("当前启动器不支持升级交接")
    from bot.update_state import write_host_handoff
    write_host_handoff(state_file, job_id)
    UPDATE_REQUESTED = True
    UPDATE_DRAINING = True
    UPDATE_JOB_ID = job_id
    os.environ["CLI_BRIDGE_UPDATE_STATE_FILE"] = state_file
    os.environ["CLI_BRIDGE_UPDATE_JOB_ID"] = job_id
    if RESTART_EVENT is not None:
        RESTART_EVENT.set()
