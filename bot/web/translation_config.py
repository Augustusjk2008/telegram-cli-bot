"""全局聊天翻译配置及每轮使用的不可变快照。"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.parse import urlsplit

from bot import config as app_config
from bot.agent_providers.choices import (
    leave_lost_services, leave_service, look_up_services, set_cli_param, settings_form,
)
from bot.agent_providers.codex_models import cached_codex_native_models, is_codex_official_default
from bot.cli import resolve_cli_executable, validate_cli_type
from bot.cli_params import (
    DEEPSEEK_MODEL_OPTIONS,
    MODEL_OPTION_NONE,
    SUPPORTED_CLI_TYPES,
    CliParamsConfig,
    coerce_param_value,
    get_cli_model_options,
    get_default_params,
    get_params_schema,
    normalize_cli_model_options,
)
from bot.platform.executables import MISSING_CLI_HINT
from bot.runtime_paths import get_translation_config_path
from bot.web.translation_prompt import (
    DEFAULT_ASSISTANT_TARGET_LANGUAGE,
    DEFAULT_USER_TARGET_LANGUAGE,
    is_target_language,
    target_language_options,
)


USER_FAILURE_ACTIONS = frozenset({"send_original", "wait"})


class TranslationConfigError(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.status = 400
        self.code = "invalid_translation_config"
        self.message = message


# The host owns the one-shot protocol: it never resumes a session and parses the
# CLI's JSON output, so these parameters are not offered in the settings form.
_HOST_CONTROLLED_CLI_PARAMS = ("session_id", "stream_json", "json_output")


def _cli_model_options(cli_type: str) -> list[str]:
    """Model choices for the settings form, from the same table the chat model picker uses."""
    if (
        cli_type in ("codex", "codex_server")
        and is_codex_official_default()
        and (native := cached_codex_native_models())
    ):
        return normalize_cli_model_options([model.id for model in native])
    table = app_config.CLI_MODEL_OPTIONS
    if cli_type in {"antigravity", "deepseek", "opencode"} and not isinstance(table, Mapping):
        # A legacy flat list only describes Codex and Claude models.
        options = None
    else:
        options = get_cli_model_options(table, cli_type)
    if options is None and cli_type == "deepseek":
        options = list(DEEPSEEK_MODEL_OPTIONS)
    return options or []


def _cli_options(cli_params: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Parameters, defaults and schema of every CLI, so the form can switch types before saving."""
    params_config = CliParamsConfig.from_dict(cli_params)
    options: dict[str, dict[str, Any]] = {}
    for cli_type in sorted(SUPPORTED_CLI_TYPES):
        schema = get_params_schema(cli_type)
        for key in _HOST_CONTROLLED_CLI_PARAMS:
            schema.pop(key, None)
        model_options = _cli_model_options(cli_type)
        # Without a configured model list the model stays a free-text field.
        if isinstance(schema.get("model"), dict) and any(
            option.lower() != MODEL_OPTION_NONE for option in model_options
        ):
            schema["model"]["enum"] = model_options
        options[cli_type] = {
            "params": settings_form(cli_type, params_config.get_params(cli_type), schema),
            "defaults": get_default_params(cli_type),
            "schema": schema,
        }
    return options


@dataclass(frozen=True)
class TranslationConfig:
    # ``llm`` calls the OpenAI-compatible API.  ``cli`` runs the CLI configured
    # below, independently of the chatting Bot's CLI, the same way the Git
    # commit-message CLI is configured.  Only the working directory follows the
    # Bot; ``in_working_dir`` attaches it to each turn's snapshot.
    translate_user_enabled: bool = False
    translate_assistant_enabled: bool = False
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    model: str = ""
    reasoning_effort: str = "none"
    # The prompt is built in (``translation_prompt``); only the target languages are configurable.
    user_target_language: str = DEFAULT_USER_TARGET_LANGUAGE
    assistant_target_language: str = DEFAULT_ASSISTANT_TARGET_LANGUAGE
    # What a Web question does when its translation fails (not when the model skips it):
    # ``send_original`` sends it untranslated, ``wait`` holds the turn until the user
    # sends the original or stops it.  Other channels always send the original.
    user_failure_action: str = "send_original"
    request_timeout_seconds: float = 15
    method: str = "llm"
    # Until an administrator saves a choice, start from the installation's default CLI.
    cli_type: str = field(default_factory=lambda: app_config.CLI_TYPE)
    cli_path: str = field(default_factory=lambda: app_config.CLI_PATH)
    cli_params: dict[str, Any] = field(default_factory=dict)
    cli_working_dir: str = ""

    @property
    def llm_configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    @property
    def cli_configured(self) -> bool:
        return bool(self.cli_type and self.cli_path)

    @property
    def configured(self) -> bool:
        return self.llm_configured if self.method == "llm" else self.cli_configured

    def target_language(self, direction: str) -> str:
        return self.user_target_language if direction == "user" else self.assistant_target_language

    def in_working_dir(self, working_dir: Any) -> "TranslationConfig":
        """Copy for one Bot turn: the CLI settings stay global, the CLI runs in the Bot's directory."""
        value = str(working_dir or "").strip()
        return replace(self, cli_working_dir=value) if value else self

    def to_public_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("api_key")
        data.pop("cli_working_dir", None)
        data["api_key_set"] = bool(self.api_key)
        data["api_key_configured"] = bool(self.api_key)
        data["llm_configured"] = self.llm_configured
        data["cli_configured"] = self.cli_configured
        cli_options = _cli_options(self.cli_params)
        selected = cli_options[self.cli_type]
        data["cli_params"] = selected["params"]
        data["cli_defaults"] = selected["defaults"]
        data["cli_schema"] = selected["schema"]
        data["cli_options"] = cli_options
        data["configured"] = self.configured
        data["target_languages"] = target_language_options()
        return data


def _updated_config(
    config: TranslationConfig, payload: dict[str, Any], *, stored: bool = False,
) -> TranslationConfig:
    """Apply an update request, or with ``stored`` the configuration file written by ``_save``."""
    if not isinstance(payload, dict):
        raise TranslationConfigError("翻译配置必须是 JSON 对象")
    values: dict[str, Any] = {}
    method = payload.get("method", payload.get("provider"))
    if method is not None:
        if not isinstance(method, str) or method.strip().lower() not in {"llm", "cli"}:
            raise TranslationConfigError("翻译实现方式必须是 llm 或 cli")
        values["method"] = method.strip().lower()
    if "reasoning_effort" in payload:
        effort = payload["reasoning_effort"]
        if not isinstance(effort, str) or effort not in ("none", "low", "medium", "high"):
            raise TranslationConfigError("翻译推理深度必须是 none、low、medium 或 high")
        values["reasoning_effort"] = effort
    for name in ("translate_user_enabled", "translate_assistant_enabled", "clear_api_key"):
        if name in payload:
            if not isinstance(payload[name], bool):
                raise TranslationConfigError(f"{name} 必须是布尔值")
            if name != "clear_api_key":
                values[name] = payload[name]
    for name in ("base_url", "model"):
        if name in payload:
            if not isinstance(payload[name], str):
                raise TranslationConfigError(f"{name} 必须是文本")
            values[name] = payload[name].strip()
    # Saved files and older clients may still carry user_prompt/assistant_prompt;
    # the prompt is built in now, so those keys are ignored and dropped on the next save.
    if "user_failure_action" in payload:
        action = payload["user_failure_action"]
        if action in USER_FAILURE_ACTIONS:
            values["user_failure_action"] = action
        elif not stored:
            raise TranslationConfigError("提问翻译失败时的处理方式必须是 send_original 或 wait")
    for name in ("user_target_language", "assistant_target_language"):
        if name in payload:
            if is_target_language(payload[name]):
                values[name] = payload[name]
            elif not stored:
                raise TranslationConfigError("不支持的翻译目标语言")
    if payload.get("clear_api_key"):
        values["api_key"] = ""
    elif "api_key" in payload and payload["api_key"] is not None:
        if not isinstance(payload["api_key"], str):
            raise TranslationConfigError("API Key 必须是文本")
        if payload["api_key"].strip():
            values["api_key"] = payload["api_key"].strip()
    if "request_timeout_seconds" in payload:
        raw_timeout = payload["request_timeout_seconds"]
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (float, int)):
            raise TranslationConfigError("请求超时必须是正数")
        try:
            timeout = float(raw_timeout)
        except (ValueError, OverflowError):
            raise TranslationConfigError("请求超时必须是有限正数") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise TranslationConfigError("请求超时必须是有限正数")
        values["request_timeout_seconds"] = timeout
    if "cli_type" in payload:
        if not isinstance(payload["cli_type"], str):
            raise TranslationConfigError("翻译 CLI 类型必须是文本")
        try:
            values["cli_type"] = validate_cli_type(payload["cli_type"])
        except ValueError as exc:
            raise TranslationConfigError(str(exc)) from None
    if "cli_path" in payload:
        if not isinstance(payload["cli_path"], str):
            raise TranslationConfigError("翻译 CLI 路径必须是文本")
        values["cli_path"] = payload["cli_path"].strip()
    if "cli_working_dir" in payload:
        if not isinstance(payload["cli_working_dir"], str):
            raise TranslationConfigError("翻译 CLI 工作目录必须是文本")
        values["cli_working_dir"] = payload["cli_working_dir"].strip()
    if "cli_params" in payload:
        if not isinstance(payload["cli_params"], dict):
            raise TranslationConfigError("翻译 CLI 参数必须是 JSON 对象")
        if stored:
            # The file keeps one parameter block per CLI type; a request carries
            # only the selected type's parameters.
            values["cli_params"] = CliParamsConfig.from_dict(payload["cli_params"]).to_dict()
        else:
            cli_type = str(values.get("cli_type", config.cli_type) or "codex").strip().lower()
            next_params = CliParamsConfig.from_dict(config.cli_params)
            for key, raw_value in payload["cli_params"].items():
                key_text = str(key or "").strip()
                if not key_text:
                    continue
                try:
                    value = coerce_param_value(cli_type, key_text, raw_value)
                    if key_text == "model" and str(value or "").strip().lower() == MODEL_OPTION_NONE:
                        # The model list offers "none" for the CLI's own default model.
                        value = None
                    set_cli_param(cli_type, next_params.get_params(cli_type), key_text, value)
                except ValueError as exc:
                    raise TranslationConfigError(str(exc)) from None
            values["cli_params"] = next_params.to_dict()
    if "cli_type" in values and "cli_params" not in values:
        values["cli_params"] = CliParamsConfig.from_dict(config.cli_params).to_dict()
    candidate = replace(config, **values)
    if candidate.base_url:
        try:
            parsed = urlsplit(candidate.base_url)
            valid = (
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                and not parsed.query
                and not parsed.fragment
                and not any(char.isspace() for char in candidate.base_url)
            )
            parsed.port
        except ValueError:
            valid = False
        if not valid:
            raise TranslationConfigError("Base URL 必须是无凭据、查询参数和片段的 HTTP/HTTPS 地址")
    if candidate.translate_user_enabled or candidate.translate_assistant_enabled:
        if not candidate.configured:
            if candidate.method == "llm":
                raise TranslationConfigError("开启翻译需要填写 Base URL、API Key 和模型")
            raise TranslationConfigError("开启 CLI 翻译需要配置 CLI 类型和路径")
    return candidate


def _require_cli_executable(config: TranslationConfig) -> None:
    """Reject an enabled CLI translation whose command cannot be found, as the Git commit-message CLI does."""
    if config.method != "cli" or not (config.translate_user_enabled or config.translate_assistant_enabled):
        return
    if resolve_cli_executable(config.cli_path, config.cli_working_dir or None) is None:
        raise TranslationConfigError(
            f"未找到 CLI 可执行文件: {config.cli_path} "
            f"({MISSING_CLI_HINT})"
        )


class TranslationConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_translation_config_path()
        self._lock = RLock()
        self._config = TranslationConfig()
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeError):
                raise TranslationConfigError("翻译配置文件不是有效 JSON") from None
            self._config = _updated_config(self._config, payload, stored=True)
            params = CliParamsConfig.from_dict(self._config.cli_params)
            if leave_lost_services(params):
                self._config = replace(self._config, cli_params=params.to_dict())

    def get_config(self) -> TranslationConfig:
        with self._lock:
            return self._config

    def get_public_config(self) -> dict[str, Any]:
        return self.get_config().to_public_dict()

    def update(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Save an update request. This can start a CLI, so never call it on the event loop."""
        if isinstance(payload, dict) and payload.get("cli_params"):
            # Every turn waits for the lock, so this comes before it.
            look_up_services(str(payload.get("cli_type") or self.get_config().cli_type))
        with self._lock:
            candidate = _updated_config(self._config, payload)
            _require_cli_executable(candidate)
            self._save(candidate)
            self._config = candidate
            return candidate.to_public_dict()

    def leave_service(
        self, cli_types: Sequence[str], route: str, models: Collection[str] = (), *,
        service_stays: bool = False, instead: str = "",
    ) -> None:
        """Take a service that goes away out of the stored CLI parameters, even when they cannot be saved."""
        with self._lock:
            params = CliParamsConfig.from_dict(self._config.cli_params)
            if leave_service(cli_types, params, route, models, service_stays=service_stays, instead=instead):
                self._config = replace(self._config, cli_params=params.to_dict())
                self._save(self._config)

    def _save(self, config: TranslationConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent,
                prefix=f".{self.path.name}.", suffix=".tmp", delete=False,
            ) as handle:
                temporary_path = Path(handle.name)
                json.dump(asdict(config), handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
