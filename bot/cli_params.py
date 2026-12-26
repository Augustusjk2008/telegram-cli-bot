"""CLI 参数配置管理模块

支持每个 Bot 独立配置 CLI 调用参数，实现参数的可查、可改。
"""

import copy
import json
import logging
import os
import re
from dataclasses import dataclass, field
from collections.abc import Mapping, Sequence
from typing import Any, Dict, List, Optional, Tuple

from bot.platform.executables import build_executable_invocation
from bot.deepseek_cli import build_deepseek_invocation
from bot.opencode_cli import (
    OPENCODE_DEFAULT_EFFORT_OPTIONS,
    extract_opencode_extra_args,
    format_opencode_model_spec,
    normalize_opencode_params,
    normalize_opencode_selection,
    normalize_opencode_value,
)

logger = logging.getLogger(__name__)

MODEL_OPTION_NONE = "none"
# Reasoning-effort names are embedded in a quoted CLI config value, so a custom one stays a plain word.
_CUSTOM_EFFORT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
REMOVED_CLI_MODEL_OPTIONS = {"gpt-5.2", "gpt-5.3"}
REQUIRED_CLI_MODEL_OPTIONS = [MODEL_OPTION_NONE]
CLI_MODEL_OPTION_TYPES = (
    "claude",
    "codex",
    "codex_server",
    "antigravity",
    "deepseek",
    "opencode",
)


@dataclass(frozen=True)
class CliOutputLimits:
    queue_max_chunks: int = 16
    max_line_bytes: int = 4 * 1024 * 1024
    # A turn may legitimately contain a large tool result, such as an image encoded
    # in a CLI event. Keep the line and retained-buffer limits, but do not impose a
    # cumulative output cap unless an operator explicitly configures one.
    max_total_bytes: int | None = None
    raw_tail_max_bytes: int = 64 * 1024
    final_text_max_bytes: int = 4 * 1024 * 1024


def _bounded_env_int(
    env: Mapping[str, str],
    name: str,
    default: int,
    *,
    minimum: int = 1,
) -> int:
    try:
        value = int(str(env.get(name, default)).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, value)


def get_cli_output_limits(env: Mapping[str, str] | None = None) -> CliOutputLimits:
    source = os.environ if env is None else env
    max_line_bytes = _bounded_env_int(
        source,
        "TCB_CLI_MAX_LINE_BYTES",
        CliOutputLimits.max_line_bytes,
    )
    configured_total = source.get("TCB_CLI_MAX_TOTAL_BYTES")
    max_total_bytes: int | None = None
    if configured_total is not None:
        try:
            parsed_total = int(str(configured_total).strip())
        except (TypeError, ValueError):
            parsed_total = 0
        if parsed_total > 0:
            max_total_bytes = max(max_line_bytes, parsed_total)

    return CliOutputLimits(
        queue_max_chunks=_bounded_env_int(
            source,
            "TCB_CLI_STDOUT_QUEUE_MAX_CHUNKS",
            CliOutputLimits.queue_max_chunks,
        ),
        max_line_bytes=max_line_bytes,
        max_total_bytes=max_total_bytes,
        raw_tail_max_bytes=_bounded_env_int(
            source,
            "TCB_CLI_RAW_TAIL_MAX_BYTES",
            CliOutputLimits.raw_tail_max_bytes,
        ),
        final_text_max_bytes=_bounded_env_int(
            source,
            "TCB_CLI_FINAL_TEXT_MAX_BYTES",
            CliOutputLimits.final_text_max_bytes,
        ),
    )


# ============ 各 CLI 的默认参数配置 ============

DEFAULT_CLAUDE_PARAMS = {
    "provider": None,                # 供应商，None 跟随 CLI 自身的默认配置
    # 基础参数
    "yolo": False,                   # --dangerously-skip-permissions
    "effort": "max",                 # --effort: max/xhigh/high/medium/low
    "disable_prompts": True,         # CLAUDE_CODE_DISABLE_PROMPTS=1
    "stream_json": True,             # --output-format stream-json --verbose --include-partial-messages
    # 可选参数
    "session_id": None,              # --session-id / -r: 会话ID
    "model": None,                   # --model: 模型选择
    # 高级参数
    "extra_args": [],                # 额外参数列表
}

DEFAULT_CODEX_PARAMS = {
    "provider": None,                # 供应商，None 跟随 CLI 自身的默认配置
    # 基础参数 (exec 子命令)
    "yolo": False,                   # --dangerously-bypass-approvals-and-sandbox
    "skip_git_check": True,          # --skip-git-repo-check
    "reasoning_effort": "xhigh",     # -c model_reasoning_effort
    # 可选参数
    "json_output": True,             # --json: JSON格式输出
    "model": None,                   # --model: 模型选择
    # 高级参数
    "extra_args": [],                # 额外参数列表
}

DEFAULT_ANTIGRAVITY_PARAMS = {
    "model": None,
    "effort": "low",
    "agent": None,
    "sandbox": False,
    "yolo": False,
    "print_timeout": 0,
    "extra_args": [],
}

DEFAULT_DEEPSEEK_PARAMS = {
    "provider": None,
    "model": None,
    "reasoning_effort": None,
    "yolo": False,                   # DSH_PERMISSION_MODE=danger-full-access, otherwise read-only
    "extra_args": [],
}
DEEPSEEK_MODEL_OPTIONS = ["none", "deepseek-flash", "deepseek-v4-pro"]
DEEPSEEK_REASONING_EFFORT_OPTIONS = ["none", "off", "low", "high", "max"]

DEFAULT_OPENCODE_PARAMS = {
    "provider": None,
    "model": None,
    "reasoning_effort": None,
    "yolo": False,                   # --auto when True, otherwise read-only permissions via OPENCODE_CONFIG_CONTENT
    "extra_args": [],
}

ANTIGRAVITY_EFFORT_OPTIONS = ["low", "medium", "high", "xhigh", "max"]

# CLI 类型到默认参数的映射
DEFAULT_PARAMS_MAP = {
    "claude": DEFAULT_CLAUDE_PARAMS,
    "codex": DEFAULT_CODEX_PARAMS,
    "codex_server": DEFAULT_CODEX_PARAMS,
    "antigravity": DEFAULT_ANTIGRAVITY_PARAMS,
    "deepseek": DEFAULT_DEEPSEEK_PARAMS,
    "opencode": DEFAULT_OPENCODE_PARAMS,
}

# 支持的 CLI 类型
SUPPORTED_CLI_TYPES = set(DEFAULT_PARAMS_MAP.keys())

PARAM_SCHEMA_MAP = {
    "opencode": {
        "provider": {
            "type": "string",
            "description": "Provider 选择，留空使用 OpenCode 默认配置",
            "nullable": True,
        },
        "model": {"type": "string", "description": "模型选择，留空使用 OpenCode 默认模型", "nullable": True},
        "reasoning_effort": {
            "type": "string",
            "description": "思考深度（#variant），留空使用模型默认",
            "nullable": True,
            "allow_custom": True,
            "enum": OPENCODE_DEFAULT_EFFORT_OPTIONS,
        },
        "yolo": {"type": "boolean", "description": "跳过权限确认"},
        "extra_args": {
            "type": "string_list",
            "description": "额外运行参数（如 --agent build）",
        },
    },
    "deepseek": {
        "provider": {
            "type": "string",
            "description": "Provider 选择，none 使用 Harness 默认 Provider",
            "nullable": True,
        },
        "model": {"type": "string", "description": "模型选择，none 使用 Harness 配置", "nullable": True},
        "reasoning_effort": {
            "type": "string",
            "description": "思考深度，none 使用 Harness 配置，off 关闭思考",
            "nullable": True,
            "enum": DEEPSEEK_REASONING_EFFORT_OPTIONS,
        },
        "yolo": {"type": "boolean", "description": "跳过权限确认"},
        "extra_args": {
            "type": "string_list",
            "description": "Harness 配置覆盖，仅支持 --patch <文件路径>",
        },
    },
    "claude": {
        "provider": {"type": "string", "description": "供应商，留空使用 Claude Code 的默认配置", "nullable": True},
        "yolo": {"type": "boolean", "description": "跳过权限确认"},
        "effort": {
            "type": "string",
            "description": "努力程度",
            "nullable": True,
            "allow_custom": True,
            "enum": ["max", "xhigh", "high", "medium", "low"],
        },
        "disable_prompts": {"type": "boolean", "description": "禁用交互式提示"},
        "stream_json": {"type": "boolean", "description": "启用 stream-json 流式输出"},
        "session_id": {"type": "string", "description": "会话 ID", "nullable": True},
        "model": {"type": "string", "description": "模型选择", "nullable": True},
        "extra_args": {"type": "string_list", "description": "额外参数"},
    },
    "codex": {
        "provider": {"type": "string", "description": "供应商，留空使用 Codex 的默认配置", "nullable": True},
        "yolo": {"type": "boolean", "description": "绕过审批和沙箱"},
        "skip_git_check": {"type": "boolean", "description": "跳过 Git 仓库检查"},
        "reasoning_effort": {
            "type": "string",
            "description": "推理努力程度",
            "nullable": True,
            "allow_custom": True,
            "enum": ["ultra", "max", "xhigh", "high", "medium", "low"],
        },
        "json_output": {"type": "boolean", "description": "JSON 格式输出"},
        "model": {"type": "string", "description": "模型选择", "nullable": True},
        "extra_args": {"type": "string_list", "description": "额外参数"},
    },
    "antigravity": {
        "model": {"type": "string", "description": "模型选择", "nullable": True},
        "effort": {
            "type": "string",
            "description": "推理努力程度",
            "nullable": True,
            "allow_custom": True,
            "enum": ANTIGRAVITY_EFFORT_OPTIONS,
        },
        "agent": {"type": "string", "description": "Agent", "nullable": True},
        "sandbox": {"type": "boolean", "description": "启用终端沙箱"},
        "yolo": {"type": "boolean", "description": "跳过权限确认"},
        "print_timeout": {
            "type": "number",
            "description": "打印模式超时时间（秒）",
            "integer": True,
        },
        "extra_args": {"type": "string_list", "description": "额外参数"},
    },
}


@dataclass
class CliParamsConfig:
    """CLI 参数配置类"""
    
    claude: Dict[str, Any] = field(default_factory=lambda: get_default_params("claude"))
    codex: Dict[str, Any] = field(default_factory=lambda: get_default_params("codex"))
    codex_server: Dict[str, Any] = field(default_factory=lambda: get_default_params("codex_server"))
    antigravity: Dict[str, Any] = field(default_factory=lambda: get_default_params("antigravity"))
    deepseek: Dict[str, Any] = field(default_factory=lambda: get_default_params("deepseek"))
    opencode: Dict[str, Any] = field(default_factory=lambda: get_default_params("opencode"))
    
    def to_dict(self) -> Dict[str, Dict[str, Any]]:
        """转换为字典格式用于序列化"""
        return {
            "claude": copy.deepcopy(self.claude),
            "codex": copy.deepcopy(self.codex),
            "codex_server": copy.deepcopy(self.codex_server),
            "antigravity": copy.deepcopy(self.antigravity),
            "deepseek": copy.deepcopy(self.deepseek),
            "opencode": copy.deepcopy(self.opencode),
        }
    
    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "CliParamsConfig":
        """从字典加载配置，支持部分更新"""
        config = cls()
        if not isinstance(data, dict):
            return config
        
        for cli_type in SUPPORTED_CLI_TYPES:
            cli_data = data.get(cli_type)
            if isinstance(cli_data, dict):
                if cli_type == "deepseek":
                    cli_data = _migrate_deepseek_permission_mode(cli_data)
                # 合并配置，保留默认值中不存在的键
                default = config.get_params(cli_type)
                default.update(cli_data)
                if cli_type == "deepseek":
                    default.update(normalize_deepseek_params(default))
                elif cli_type == "opencode":
                    default.update(normalize_opencode_params(default))
                setattr(config, cli_type, default)
        
        return config
    
    def get_params(self, cli_type: str) -> Dict[str, Any]:
        """获取指定 CLI 类型的参数"""
        cli_type = cli_type.lower().strip()
        if cli_type not in SUPPORTED_CLI_TYPES:
            raise ValueError(f"不支持的 CLI 类型: {cli_type} (支持: {', '.join(SUPPORTED_CLI_TYPES)})")
        return getattr(self, cli_type)
    
    def set_param(self, cli_type: str, key: str, value: Any) -> None:
        """设置指定参数"""
        params = self.get_params(cli_type)
        params[key] = value
    
    def get_param(self, cli_type: str, key: str, default: Any = None) -> Any:
        """获取指定参数"""
        params = self.get_params(cli_type)
        return params.get(key, default)
    
    def reset_to_default(self, cli_type: Optional[str] = None) -> None:
        """重置为默认配置"""
        if cli_type is None:
            # 重置所有
            self.claude = get_default_params("claude")
            self.codex = get_default_params("codex")
            self.codex_server = get_default_params("codex_server")
            self.antigravity = get_default_params("antigravity")
            self.deepseek = get_default_params("deepseek")
            self.opencode = get_default_params("opencode")
        else:
            cli_type = cli_type.lower().strip()
            if cli_type not in SUPPORTED_CLI_TYPES:
                raise ValueError(f"不支持的 CLI 类型: {cli_type}")
            setattr(self, cli_type, get_default_params(cli_type))


def get_cli_model_options(options: Any, cli_type: str) -> Optional[List[str]]:
    """Return a type-specific model list, or ``None`` when no table row exists."""
    normalized_cli_type = _normalize_cli_type(cli_type)
    if isinstance(options, Mapping):
        if normalized_cli_type not in options:
            return None
        raw_options = options.get(normalized_cli_type)
        if not isinstance(raw_options, (list, tuple)):
            return normalize_cli_model_options([])
        return normalize_cli_model_options(list(raw_options))
    if isinstance(options, (list, tuple)):
        return normalize_cli_model_options(list(options))
    return normalize_cli_model_options([])


def get_default_params(cli_type: str) -> Dict[str, Any]:
    """获取指定 CLI 类型的默认参数。"""
    # 延迟导入，避免 config 加载模型选项时的循环依赖。
    from bot.config import CLI_MODEL_OPTIONS

    cli_type = cli_type.lower().strip()
    if cli_type not in SUPPORTED_CLI_TYPES:
        raise ValueError(f"不支持的 CLI 类型: {cli_type}")
    params = copy.deepcopy(DEFAULT_PARAMS_MAP[cli_type])
    if cli_type in {"antigravity", "deepseek", "opencode"}:
        return params
    model_options = get_cli_model_options(CLI_MODEL_OPTIONS, cli_type) or normalize_cli_model_options([])
    model = model_options[0]
    params["model"] = None if model.lower() == MODEL_OPTION_NONE else model
    return params


def get_params_schema(cli_type: str) -> Dict[str, Dict[str, Any]]:
    """获取指定 CLI 类型的参数 schema。"""
    cli_type = cli_type.lower().strip()
    if cli_type not in SUPPORTED_CLI_TYPES:
        raise ValueError(f"不支持的 CLI 类型: {cli_type}")
    return copy.deepcopy(PARAM_SCHEMA_MAP["codex" if cli_type == "codex_server" else cli_type])


def normalize_cli_model_options(options: Optional[List[str]]) -> List[str]:
    """标准化模型选项列表。"""
    normalized: List[str] = []
    seen: set[str] = set()

    def add_option(value: Any) -> None:
        candidate = str(value or "").strip()
        if not candidate or candidate in REMOVED_CLI_MODEL_OPTIONS or candidate in seen:
            return
        seen.add(candidate)
        normalized.append(candidate)

    for option in options or []:
        add_option(option)
    for option in REQUIRED_CLI_MODEL_OPTIONS:
        add_option(option)

    return normalized


# Orbit's own notes next to a Codex or Claude selection: the model and depth last used with
# each provider, and the provider the current ones were chosen for.
PROVIDER_MEMORY_KEY = "provider_selections"
PROVIDER_CHOSEN_FOR_KEY = "provider_chosen_for"


def visible_params(params: Mapping[str, Any]) -> Dict[str, Any]:
    """A copy of the parameters for a client, without the notes."""
    return copy.deepcopy({
        key: value for key, value in params.items() if key not in (PROVIDER_MEMORY_KEY, PROVIDER_CHOSEN_FOR_KEY)
    })


def normalize_deepseek_value(value: Any) -> Optional[str]:
    """Normalize the nullable DeepSeek selection values."""
    if value is None:
        return None
    normalized = str(value).strip()
    if not normalized or normalized.casefold() == MODEL_OPTION_NONE:
        return None
    return normalized


def normalize_deepseek_selection(
    provider: Any = None,
    model: Any = None,
    reasoning_effort: Any = None,
) -> Dict[str, Optional[str]]:
    """Normalize the three user-selectable DeepSeek fields as one selection."""
    return {
        "provider": normalize_deepseek_value(provider),
        "model": normalize_deepseek_value(model),
        "reasoning_effort": normalize_deepseek_value(reasoning_effort),
    }


def deepseek_permission_mode(params: Mapping[str, Any]) -> str:
    """Map the shared skip-permission flag onto the Harness sandbox mode."""
    return "danger-full-access" if params.get("yolo") else "read-only"


def _migrate_deepseek_permission_mode(params: Mapping[str, Any]) -> Dict[str, Any]:
    """Load a saved three-way ``permission_mode`` as the shared ``yolo`` flag.

    Only ``danger-full-access`` keeps full access; ``workspace-write`` and
    ``read-only`` both become read-only, which is what an unchecked box means.
    """
    migrated = dict(params)
    legacy = migrated.pop("permission_mode", None)
    if legacy is not None and "yolo" not in migrated:
        migrated["yolo"] = str(legacy).strip().lower() == "danger-full-access"
    return migrated


def normalize_deepseek_params(params: Mapping[str, Any]) -> Dict[str, Any]:
    """Return normalized DeepSeek selection fields without dropping other options."""
    normalized = dict(params)
    normalized.update(
        normalize_deepseek_selection(
            provider=normalized.get("provider"),
            model=normalized.get("model"),
            reasoning_effort=normalized.get("reasoning_effort"),
        )
    )
    return normalized


def _normalize_cli_type(cli_type: str) -> str:
    return (cli_type or "").strip().lower()


def with_global_extra_args(
    params_config: CliParamsConfig,
    global_extra_args: Mapping[str, Sequence[str]] | None,
) -> CliParamsConfig:
    """Return a copy with global extra args appended per CLI type."""
    merged = CliParamsConfig.from_dict(params_config.to_dict())
    for cli_type, args in (global_extra_args or {}).items():
        params = getattr(merged, _normalize_cli_type(str(cli_type)), None)
        if isinstance(params, dict):
            params["extra_args"] = [
                *[str(x) for x in params.get("extra_args", []) if str(x).strip()],
                *[str(x) for x in args if str(x).strip()],
            ]
    return merged


def clamp_unsafe_cli_params(params_config: CliParamsConfig, *, allow_unsafe_cli: bool) -> CliParamsConfig:
    """Return a copy with unsafe flags disabled unless the caller may run them."""
    data = params_config.to_dict()
    if not allow_unsafe_cli:
        for cli_type, params in data.items():
            if isinstance(params, dict):
                params["yolo"] = False
                params["extra_args"] = _filter_unsafe_extra_args(cli_type, params.get("extra_args", []))
    return CliParamsConfig.from_dict(data)


def chat_cli_params(params_config: CliParamsConfig, bot_cli_type: str, cli_type: str) -> Dict[str, Any]:
    """Return the parameters a Bot's chat runs ``cli_type`` with.

    A chat keeps that CLI's own parameters but takes the approval bypass of the Bot's
    current CLI, so a named chat that pins another CLI, and the child tasks that inherit
    its CLI, follow the default chat. Each turn still clamps it to the requester's
    unsafe-CLI permission.
    """
    params = copy.deepcopy(params_config.get_params(cli_type))
    params["yolo"] = bool(params_config.get_param(bot_cli_type, "yolo"))
    return params


def _filter_unsafe_extra_args(cli_type: str, extra_args: Any) -> list[str]:
    if not isinstance(extra_args, list):
        return []
    cli_type = str(cli_type or "").strip().lower()
    if cli_type == "codex_server":
        cli_type = "codex"
    deny_single = {
        "claude": {"--dangerously-skip-permissions"},
        "codex": {"--dangerously-bypass-approvals-and-sandbox", "--yolo", "--full-auto"},
        "antigravity": {"--dangerously-skip-permissions"},
        "opencode": {"--auto", "--dangerously-skip-permissions"},
    }.get(cli_type, set())
    deny_value_flags = {
        "claude": {"--permission-mode"},
        "antigravity": {"--mode"},
        "opencode": {"--server"},
        "codex": {
            "-a", "--ask-for-approval", "--approval-policy", "-s", "--sandbox", "--add-dir",
            "-c", "--config",  # All config overrides require permission, regardless of key.
        },
    }.get(cli_type, set())
    short_value_flags = {flag for flag in deny_value_flags if len(flag) == 2}
    unsafe_config_keys = ("approval_policy", "sandbox_mode", "trust_level")
    filtered: list[str] = []
    skip_next = False
    for item in extra_args:
        arg = str(item).strip()
        if not arg:
            continue
        if skip_next:
            skip_next = False
            continue
        flag, has_equals, _ = arg.partition("=")
        if flag in deny_single:
            continue
        if flag in deny_value_flags:
            skip_next = not has_equals
            continue
        if any(arg.startswith(short_flag) for short_flag in short_value_flags):
            continue
        if any(key in arg.lower() for key in unsafe_config_keys):
            continue
        filtered.append(arg)
    return filtered


def normalize_codex_project_path(working_dir: Optional[str]) -> Optional[str]:
    """Return the path key format Codex stores under [projects]."""
    value = str(working_dir or "").strip()
    if not value:
        return None
    normalized = os.path.abspath(os.path.expanduser(value))
    if os.name == "nt":
        normalized = normalized.replace("/", "\\").lower()
    return normalized


def build_codex_project_trust_config_arg(
    working_dir: Optional[str],
    *additional_working_dirs: str,
) -> Optional[str]:
    project_paths = dict.fromkeys(map(normalize_codex_project_path, (working_dir, *additional_working_dirs)))
    entries = [
        f'{json.dumps(path, ensure_ascii=False)} = {{ trust_level = "trusted" }}'
        for path in project_paths
        if path
    ]
    if not entries:
        return None
    # Keep literal project paths on the TOML value side. Codex's CLI key
    # validation splits on dots even inside quoted path segments.
    return "projects={" + ", ".join(entries) + "}"


def coerce_param_value(cli_type: str, key: str, value: Any) -> Any:
    """根据 schema 将外部输入转换为内部参数值。"""
    cli_type = cli_type.lower().strip()
    schema = get_params_schema(cli_type)
    if key not in schema:
        raise ValueError(f"未知参数: {key}")

    field = schema[key]
    field_type = field["type"]
    nullable = bool(field.get("nullable", False))

    if cli_type == "deepseek" and key in {"provider", "model", "reasoning_effort"}:
        return normalize_deepseek_value(value)
    if cli_type == "opencode" and key in {"provider", "model", "reasoning_effort"}:
        coerced_val = normalize_opencode_value(value)
        if key == "reasoning_effort" and coerced_val is not None and not _CUSTOM_EFFORT_PATTERN.fullmatch(coerced_val):
            raise ValueError(f"参数 {key} 只能包含字母、数字、点、下划线和连字符")
        return coerced_val

    if nullable and (value is None or (isinstance(value, str) and not value.strip())):
        return None

    if field_type == "boolean":
        if isinstance(value, bool):
            coerced = value
        elif isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                coerced = True
            elif normalized in {"false", "0", "no", "off"}:
                coerced = False
            else:
                raise ValueError(f"参数 {key} 需要布尔值")
        else:
            coerced = bool(value)
    elif field_type == "number":
        try:
            coerced = int(value) if field.get("integer") else float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"参数 {key} 需要数字") from exc
        if cli_type == "antigravity" and key == "print_timeout" and coerced < 0:
            raise ValueError("打印模式超时时间必须大于或等于 0")
    elif field_type == "string_list":
        if value is None:
            coerced = []
        elif isinstance(value, list):
            coerced = [str(item).strip() for item in value if str(item).strip()]
        elif isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                coerced = []
            else:
                parsed = None
                if stripped.startswith("["):
                    try:
                        loaded = json.loads(stripped)
                    except json.JSONDecodeError:
                        loaded = None
                    if isinstance(loaded, list):
                        parsed = loaded
                if parsed is not None:
                    coerced = [str(item).strip() for item in parsed if str(item).strip()]
                elif "\n" in stripped:
                    coerced = [item.strip() for item in stripped.splitlines() if item.strip()]
                else:
                    coerced = [item.strip() for item in stripped.split(",") if item.strip()]
        else:
            raise ValueError(f"参数 {key} 需要字符串列表")
        if any(str(item).strip().startswith("--orbit-") for item in coerced):
            raise ValueError("额外参数不能使用宿主保留前缀 --orbit-")
        if cli_type == "opencode":
            extract_opencode_extra_args(coerced)
    else:
        coerced = str(value).strip()
        if nullable and not coerced:
            coerced = None

    enum_values = field.get("enum")
    if field.get("allow_custom"):
        # The enum only lists suggestions; the user may type any other name.
        if coerced is not None and not _CUSTOM_EFFORT_PATTERN.fullmatch(coerced):
            raise ValueError(f"参数 {key} 只能包含字母、数字、点、下划线和连字符")
    elif enum_values and coerced is not None and coerced not in enum_values:
        raise ValueError(f"参数 {key} 的可选值为: {', '.join(enum_values)}")

    return coerced


def build_cli_args_from_config(
    cli_type: str,
    resolved_cli: str,
    params_config: CliParamsConfig,
    user_text: str,
    session_id: Optional[str] = None,
    resume_session: bool = False,
    working_dir: Optional[str] = None,
    task_mode: str = "standard",
) -> Tuple[List[str], bool]:
    """根据配置构建 CLI 命令行参数
    
    Returns:
        Tuple[List[str], bool]: (命令列表, 是否使用 stdin)
    """
    # 延迟导入：供应商模块依赖本模块的参数定义。
    from bot.agent_providers.launch import launch_params

    cli_type = cli_type.lower().strip()
    params = launch_params(cli_type, params_config.get_params(cli_type), session_id=session_id, folder=working_dir)
    
    # 检测 CLI 原生子命令（以 / 开头且为单个词）
    is_cli_subcommand = user_text.startswith("/") and len(user_text.split()) == 1

    if cli_type == "claude":
        return _build_claude_args(
            resolved_cli,
            params,
            user_text,
            is_cli_subcommand,
            session_id,
            resume_session,
            task_mode=task_mode,
        )

    if cli_type == "codex":
        return _build_codex_args(resolved_cli, params, user_text, is_cli_subcommand, session_id, working_dir)

    if cli_type == "antigravity":
        return _build_antigravity_args(resolved_cli, params, user_text, session_id)

    if cli_type == "deepseek":
        return _build_deepseek_args(resolved_cli, params, session_id)

    if cli_type == "opencode":
        return _build_opencode_args(resolved_cli, params, session_id)

    raise ValueError(f"不支持的 CLI 类型: {cli_type}")


def _build_opencode_args(
    resolved_cli: str,
    params: Dict[str, Any],
    session_id: Optional[str],
) -> Tuple[List[str], bool]:
    """Build OpenCode V2 headless standalone JSON run command; user text travels via stdin."""
    user_extra_args, _mcp_files, archived, _disable_snapshots = extract_opencode_extra_args(
        params.get("extra_args") or []
    )
    cmd = [
        *build_executable_invocation(resolved_cli),
        "run",
        "--standalone",
        "--format",
        "json",
        "--thinking",
    ]
    if params.get("yolo"):
        cmd.append("--auto")
    if archived:
        cmd.append("--archived")
    model_spec = format_opencode_model_spec(params)
    if model_spec:
        cmd.extend(["--model", model_spec])
    if session_id:
        cmd.extend(["--session", session_id])
    cmd.extend(user_extra_args)
    return cmd, True


def _build_deepseek_args(
    resolved_cli: str,
    params: Dict[str, Any],
    session_id: Optional[str],
) -> Tuple[List[str], bool]:
    """Keep the one-shot protocol and task input under the host's control."""
    extra_args = params.get("extra_args") or []
    if not isinstance(extra_args, (list, tuple)):
        raise ValueError("DeepSeek Harness 额外参数必须为列表，仅支持 --patch <文件路径>")
    patches: List[str] = []
    index = 0
    while index < len(extra_args):
        arg = str(extra_args[index])
        if arg == "--patch":
            index += 1
            path = str(extra_args[index]) if index < len(extra_args) else ""
        elif arg.startswith("--patch="):
            path = arg.partition("=")[2]
        else:
            raise ValueError("DeepSeek Harness 额外参数仅支持 --patch <文件路径>")
        if not path.strip() or path.startswith("-"):
            raise ValueError("DeepSeek Harness --patch 缺少有效的文件路径")
        patches.extend(["--patch", path])
        index += 1
    cmd = [*build_deepseek_invocation(resolved_cli, params), "--profile", "headless", *patches, "--json"]
    if session_id:
        cmd.extend(["--session-id", session_id])
    return [*cmd, "-"], True


def _build_antigravity_args(
    resolved_cli: str,
    params: Dict[str, Any],
    user_text: str,
    session_id: Optional[str],
) -> Tuple[List[str], bool]:
    """构建 Antigravity print/stream-json 命令。"""
    cli_invocation = build_executable_invocation(resolved_cli)
    cmd = [*cli_invocation, "-p", user_text, "--output-format", "stream-json"]

    model = str(params.get("model") or "").strip()
    configured_effort = str(params.get("effort") or "").strip().lower()
    if model:
        cmd.extend(["--model", model])
    model_effort = antigravity_model_effort(model)
    effective_effort = model_effort if model else configured_effort
    if effective_effort:
        cmd.extend(["--effort", effective_effort])
    if params.get("agent"):
        cmd.extend(["--agent", str(params["agent"])])
    if params.get("sandbox"):
        cmd.append("--sandbox")
    if params.get("yolo"):
        cmd.append("--dangerously-skip-permissions")
    if params.get("print_timeout") is not None:
        cmd.extend(["--print-timeout", _format_antigravity_print_timeout(params["print_timeout"])])
    if session_id:
        cmd.extend(["--conversation", session_id])
    cmd.extend(_filter_antigravity_extra_args(params.get("extra_args") or []))
    return cmd, False


def antigravity_model_effort(model: Any) -> Optional[str]:
    value = str(model or "").strip().lower()
    if not value:
        return None
    match = re.search(r"-(xhigh|max|high|medium|low)$", value)
    return match.group(1) if match else None


def _format_antigravity_print_timeout(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "0"
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        try:
            numeric = float(text)
        except ValueError:
            return text
        if numeric == 0:
            return "0"
        if numeric.is_integer():
            return f"{int(numeric)}s"
        return f"{numeric}s"
    return text


def _filter_antigravity_extra_args(extra_args: Sequence[Any]) -> List[str]:
    """Keep the host prompt, stream format and conversation binding authoritative."""
    reserved_value_flags = {
        "-p", "--print", "--prompt", "-i", "--prompt-interactive",
        "--output-format", "--input-format", "--conversation",
    }
    reserved_single_flags = {"-c", "--continue", "--remote-control"}
    filtered: List[str] = []
    skip_next = False
    for item in extra_args:
        arg = str(item).strip()
        if skip_next:
            skip_next = False
            continue
        if arg == "--":
            break
        flag, has_equals, _ = arg.partition("=")
        if flag in reserved_single_flags:
            continue
        if flag in reserved_value_flags:
            skip_next = not has_equals
            continue
        if arg:
            filtered.append(arg)
    return filtered


def _build_claude_args(
    resolved_cli: str,
    params: Dict[str, Any],
    user_text: str,
    is_cli_subcommand: bool,
    session_id: Optional[str],
    resume_session: bool,
    task_mode: str = "standard",
) -> Tuple[List[str], bool]:
    """构建 Claude CLI 参数
    
    Note: disable_prompts 通过环境变量设置，不在命令行中
    """
    cli_invocation = build_executable_invocation(resolved_cli)
    
    # 处理子命令
    if is_cli_subcommand:
        subcmd = user_text[1:]
        if subcmd in ("help", "usage"):
            return [*cli_invocation, "--help"], False
        return [*cli_invocation, subcmd], False
    
    cmd = [*cli_invocation, "-p"]
    
    # 添加基础参数
    if params.get("yolo"):
        cmd.append("--dangerously-skip-permissions")
    
    # effort 参数
    effort = params.get("effort")
    if effort:
        cmd.extend(["--effort", str(effort)])

    if params.get("stream_json"):
        cmd.extend(["--output-format", "stream-json", "--verbose", "--include-partial-messages"])

    # 模型参数
    if params.get("model"):
        cmd.extend(["--model", str(params["model"])])
    
    # 会话ID参数
    if session_id:
        if resume_session:
            cmd.extend(["-r", session_id])
        else:
            cmd.extend(["--session-id", session_id])
    
    cmd.extend(params.get("provider_args") or [])

    extra_args = params.get("extra_args", [])
    if extra_args:
        if task_mode == "plan":
            cmd.extend(_filter_claude_plan_mode_extra_args(extra_args))
        else:
            cmd.extend([str(arg) for arg in extra_args])

    if task_mode == "plan":
        cmd.extend(["--permission-mode", "bypassPermissions" if params.get("yolo") else "default"])
    
    # 从 stdin 读取提示。Variadic options such as --mcp-config, --add-dir and
    # --allowedTools take every following non-option value, so end option
    # parsing first; otherwise a trailing one reads "-" as another value.
    if "--" not in cmd[len(cli_invocation):]:
        cmd.append("--")
    cmd.append("-")

    return cmd, True


def _filter_claude_plan_mode_extra_args(extra_args: Sequence[Any]) -> List[str]:
    filtered: List[str] = []
    skip_next = False
    for item in extra_args:
        arg = str(item)
        if skip_next:
            skip_next = False
            continue
        if arg == "--permission-mode":
            skip_next = True
            continue
        if arg.startswith("--permission-mode="):
            continue
        filtered.append(arg)
    return filtered


def _build_codex_args(
    resolved_cli: str,
    params: Dict[str, Any],
    user_text: str,
    is_cli_subcommand: bool,
    session_id: Optional[str],
    working_dir: Optional[str],
) -> Tuple[List[str], bool]:
    """构建 Codex CLI 参数"""
    cli_invocation = build_executable_invocation(resolved_cli)
    
    # 处理子命令
    if is_cli_subcommand:
        subcmd = user_text[1:]
        if subcmd in ("help", "usage"):
            return [*cli_invocation, "--help"], False
        return [*cli_invocation, subcmd], False
    
    # 构建 exec 选项
    exec_options = []
    
    if params.get("yolo"):
        exec_options.append("--dangerously-bypass-approvals-and-sandbox")
    if params.get("skip_git_check"):
        exec_options.append("--skip-git-repo-check")

    trust_config_arg = build_codex_project_trust_config_arg(working_dir)
    if trust_config_arg:
        exec_options.extend(["-c", trust_config_arg])
    
    # reasoning_effort
    reasoning_effort = params.get("reasoning_effort")
    if reasoning_effort:
        exec_options.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
    
    # 模型参数
    if params.get("model"):
        exec_options.extend(["--model", str(params["model"])])
    
    # JSON 输出
    if params.get("json_output"):
        exec_options.append("--json")

    exec_options.extend(params.get("provider_args") or [])
    
    # Keep all options at the exec level: Codex replaces global -c values when
    # they also appear after resume, dropping earlier MCP configuration.
    extra_args = [str(arg) for arg in (params.get("extra_args") or [])]
    
    # 构建完整命令
    if session_id:
        cmd = [
            *cli_invocation,
            "exec",
            *exec_options,
            *extra_args,
            "resume",
            session_id,
            "-",
        ]
    else:
        cmd = [
            *cli_invocation,
            "exec",
            *exec_options,
            *extra_args,
            "-",
        ]
    
    return cmd, True


def get_params_help(cli_type: str) -> str:
    """获取指定 CLI 类型的参数说明"""

    help_texts = {
        "opencode": "OpenCode V2 支持 Provider、模型与思考深度（#variant）二级联动选择；yolo（跳过权限确认）开启时传 --auto，关闭时注入只读权限规则并放行 tcb-cluster/tcb-remote MCP 工具。",
        "deepseek": "DeepSeek Harness 支持模型和思考深度选择；yolo（跳过权限确认）开启时以 danger-full-access 运行，关闭时为 read-only：本地只读，tcb-remote 等 MCP 工具仍可调用。extra_args 仅支持 --patch <文件路径>。",
        "claude": """
<b>Claude CLI 可配置参数:</b>

<code>yolo</code> - 跳过权限确认 (布尔值)
  默认: True
  对应参数: --dangerously-skip-permissions

<code>effort</code> - 努力程度 (字符串)
  默认: "max"
  对应参数: --effort
  可选值: "max", "xhigh", "high", "medium", "low"

<code>disable_prompts</code> - 禁用交互式提示 (布尔值)
  默认: True
  对应环境变量: CLAUDE_CODE_DISABLE_PROMPTS=1

<code>stream_json</code> - 启用 stream-json 流式输出 (布尔值)
  默认: True
  对应参数: --output-format stream-json --verbose --include-partial-messages

<code>model</code> - 模型选择 (字符串)
  默认: None
  对应参数: --model

<code>extra_args</code> - 额外参数 (字符串列表)
  默认: []
  示例: ["--verbose"]
""",
        "codex": """
<b>Codex CLI 可配置参数:</b>

<code>yolo</code> - 绕过审批和沙箱 (布尔值)
  默认: True
  对应参数: --dangerously-bypass-approvals-and-sandbox

<code>skip_git_check</code> - 跳过 Git 仓库检查 (布尔值)
  默认: True
  对应参数: --skip-git-repo-check

<code>reasoning_effort</code> - 推理努力程度 (字符串)
  默认: "xhigh"
  对应参数: -c model_reasoning_effort="..."
  可选值: "ultra", "max", "xhigh", "high", "medium", "low"

<code>json_output</code> - JSON 格式输出 (布尔值)
  默认: True
  对应参数: --json

<code>model</code> - 模型选择 (字符串)
  默认: None
  对应参数: --model

<code>extra_args</code> - 额外参数 (字符串列表)
  默认: []
  示例: ["--timeout", "120"]
""",
        "antigravity": """
<b>Antigravity CLI 可配置参数:</b>

<code>model</code> - 模型选择 (字符串)
  默认: None
  对应参数: --model

<code>effort</code> - 推理努力程度 (字符串)
  默认: "low"
  对应参数: --effort
  可选值: "low", "medium", "high", "xhigh", "max"

<code>agent</code> - Agent (字符串)
  对应参数: --agent

<code>sandbox</code> - 启用终端沙箱 (布尔值)
  对应参数: --sandbox

<code>yolo</code> - 跳过权限确认 (布尔值)
  默认: False
  对应参数: --dangerously-skip-permissions

<code>print_timeout</code> - 打印模式超时时间（秒）
  默认: 0
  对应参数: --print-timeout

<code>extra_args</code> - 额外参数 (字符串列表)
  默认: []
""",
    }

    return help_texts.get(cli_type.lower(), "未知 CLI 类型")


def format_params_display(cli_type: str, params: Dict[str, Any]) -> str:
    """格式化参数显示"""
    lines = [f"<b>{cli_type.upper()} CLI 当前参数:</b>\n"]
    
    for key, value in sorted(params.items()):
        if key == "extra_args" and value:
            lines.append(f"  <code>{key}</code>: {value}")
        elif isinstance(value, bool):
            icon = "✅" if value else "❌"
            lines.append(f"  {icon} <code>{key}</code>: {value}")
        elif value is None:
            lines.append(f"  ⚪ <code>{key}</code>: (未设置)")
        else:
            lines.append(f"  🔹 <code>{key}</code>: <code>{value}</code>")
    
    return "\n".join(lines)
