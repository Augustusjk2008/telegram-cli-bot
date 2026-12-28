"""Bind a temporary benchmark choice to the Bot's trusted executable and provider."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from bot.agent_providers import choices, launch
from bot.agent_providers.catalog import OFFICIAL
from bot.agent_providers.store import get_provider_store
from bot.cli import resolve_cli_executable
from bot.cli_params import CliParamsConfig, coerce_param_value, normalize_deepseek_value
from bot.codex_usage.claude_rate_limits import claude_config_dir
from bot.codex_usage.provider import get_root_config_path
from bot.deepseek_cli import discover_deepseek_catalog
from bot.models import BotProfile
from bot.platform.executables import build_executable_invocation
from bot.web.chat_targets import trusted_cli_path

from .adapters.process import inspect_cli
from .contracts import digest
from .errors import BenchmarkError
from .records import TargetSnapshot
from .workspace import workspace

SUPPORTED = ("codex", "claude", "deepseek")


@dataclass(frozen=True)
class TargetChoice:
    cli_type: str
    provider: str | None = None
    model: str | None = None
    effort: str | None = None

    def __post_init__(self):
        if self.cli_type not in SUPPORTED:
            raise BenchmarkError("benchmark_cli_unsupported", "此工具尚不支持评测")
        for value in (self.provider, self.model, self.effort):
            if value is not None and (not isinstance(value, str) or not value.isprintable()
                                      or len(value) > 256 or value.startswith("-")):
                raise ValueError("invalid selection")


@dataclass(frozen=True)
class Target:
    choice: TargetChoice
    snapshot: TargetSnapshot
    profile: str
    executable: str = field(repr=False)
    params: CliParamsConfig = field(repr=False, compare=False)
    priced: bool
    disabled_rows: tuple[str, ...] = field(default=(), repr=False)
    catalog: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def kind(self) -> str:
        return self.choice.cli_type


def _stat(path: Path) -> tuple:
    try:
        info = path.stat()
    except FileNotFoundError:
        return (str(path),)
    return str(path.resolve()), info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino


@lru_cache(maxsize=64)
def _executable_digest(identity: tuple) -> str:
    hasher = hashlib.sha256()
    with Path(identity[0]).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return digest([identity, hasher.hexdigest()])


def _config_revision(kind: str) -> list[tuple]:
    if kind == "codex":
        paths = [get_root_config_path()]
    elif kind == "claude":
        paths = [claude_config_dir(None) / "settings.json"]
    else:
        home = Path(os.getenv("DSH_HOME") or Path.home() / ".dsh").expanduser()
        paths = [home / "cordis.patch.yml", home / ".env"]
        for name in ("headless", "desktop"):
            paths.extend(home / "profiles" / name / f for f in ("package.json", "cordis.yml", "cordis.patch.yml"))
    # Only the digest of file metadata goes into the launch fingerprint.
    return [_stat(path) for path in paths]


def _locate(bot: BotProfile, kind: str) -> str:
    path = resolve_cli_executable(trusted_cli_path(bot, kind), bot.working_dir)
    if not path:
        raise BenchmarkError("benchmark_cli_missing", f"未安装 {kind} 或无法找到可执行文件")
    return path


def _params(bot: BotProfile, choice: TargetChoice, catalog: dict) -> tuple[dict, str, str | None, str | None, bool]:
    kind = choice.cli_type
    original = bot.cli_params.get_params(kind)
    key = launch.effort_key(kind)
    params = deepcopy({k: original[k] for k in (
        "provider", "model", key, choices.PROVIDER_CHOSEN_FOR_KEY, choices.PROVIDER_MEMORY_KEY,
    ) if k in original})
    state = get_provider_store().snapshot()
    provider = original.get("provider") if choice.provider is None else choice.provider
    model = normalize_deepseek_value(choice.model)
    effort = normalize_deepseek_value(choice.effort)
    if kind == "deepseek":
        provider = normalize_deepseek_value(provider)
        current = normalize_deepseek_value(original.get("provider")) or catalog.get("selectedProvider")
        route = provider or catalog.get("selectedProvider")
        providers = {p["id"]: p for p in catalog.get("providers", [])}
        if route and route not in providers:
            raise BenchmarkError("benchmark_provider_unavailable", "Harness 供应商已不可用")
        if model is None and choice.model is None and current == route:
            model = normalize_deepseek_value(params.get("model"))
        if not model and route:
            default = catalog.get("selectedModel") if route == catalog.get("selectedProvider") else None
            model = default or providers[route].get("defaultModel")
        if provider and not model:
            raise BenchmarkError("benchmark_model_required", "请为该 Harness 供应商指定模型")
        if choice.effort is None and current == route and choice.model is None:
            effort = normalize_deepseek_value(params.get(key))
        params.update(provider=route, model=model, reasoning_effort=effort)
        return params, route or launch.FOLLOW, model, effort, route == choices.DSH_OFFICIAL_ROUTE

    if choice.provider is not None or choice.model is not None or choice.effort is not None:
        # Settle a new service on its own remembered pair before applying any overrides.
        choices.set_cli_param(kind, params, "provider", provider)
        if choice.model is not None:
            choices.set_cli_param(kind, params, "model", model)
        if choice.effort is not None:
            choices.set_cli_param(kind, params, key, coerce_param_value(kind, key, effort))
    selected = launch.select(kind, params)
    if selected:
        route = selected.service
        model = selected.model.id or None
        effort = selected.effort
    else:
        default = launch.read_default(kind, state)
        route = default.provider_id or launch.FOLLOW
        model = normalize_deepseek_value(params.get("model")) or default.model or None
        effort = normalize_deepseek_value(params.get(key))
    if model:
        params["model"] = model
    params[key] = coerce_param_value(kind, key, effort)
    return params, route, model, effort, route == OFFICIAL


def _bind(bot: BotProfile, choice: TargetChoice, profile: str, version: str, catalog: dict,
          disabled: tuple[str, ...]) -> Target:
    kind = choice.cli_type
    executable = _locate(bot, kind)
    revision = get_provider_store().snapshot().revision
    params, provider, model, effort, priced = _params(bot, choice, catalog)
    config = CliParamsConfig.from_dict({kind: params})
    config.set_param(kind, "yolo", False)
    config.set_param(kind, "extra_args", [])
    capabilities = ("text", "observed_tools", "native_image")
    if revision != get_provider_store().snapshot().revision:
        raise BenchmarkError("benchmark_target_changed", "供应商配置已变更，请重新检查")
    snapshot = TargetSnapshot(
        cli_type=kind, cli_version=version, executable_fingerprint=_executable_digest(_stat(Path(executable))),
        configuration_digest=digest([revision, _config_revision(kind), provider, model, effort, profile, disabled,
                                     bot.working_dir, "benchmark-cli-v1"]),
        provider_identity=provider, requested_model=normalize_deepseek_value(choice.model) or model,
        effective_model=model, requested_effort=normalize_deepseek_value(choice.effort) or effort,
        effective_effort=effort, capabilities=capabilities,
    )
    return Target(choice, snapshot, profile, executable, config, priced, disabled, catalog)


def revalidate(bot: BotProfile, target: Target) -> Target:
    """Reuse catalog metadata only while the executable, provider and profile revisions match."""
    try:
        current = _bind(bot, target.choice, target.profile, target.snapshot.cli_version,
                        target.catalog, target.disabled_rows)
    except (ValueError, OSError, BenchmarkError):
        current = None
    if current is None or current.snapshot != target.snapshot or current.executable != target.executable:
        raise BenchmarkError("benchmark_target_changed", "评测工具、供应商或模型配置已变更，请重新检查")
    return current


def _harness_rows(dump: str, standardized: bool) -> tuple[str, ...]:
    """Read only plugin identities in the Harness headless --dump-config projection."""
    if not standardized:
        return ()
    disabled = set()
    rows = re.split(r"(?m)^[ \t]*-[ \t]+id:[ \t]*", dump)[1:]
    for row in rows:
        key = row.partition("\n")[0].strip(" '\"")
        match = re.search(r"""(?m)^\s*name:\s*['"]?([^\s'"]+)""", row)
        package = match[1] if match else ""
        tool = (key.startswith("tool-") and not key.startswith(("tool-executor-", "tool-result-"))
                or "/dsh-tool-" in package and "/dsh-tool-executor-" not in package and key != "timeout-policy"
                or "/dsh-mcp-" in package or key in {"mcp-resources", "plan-mode", "skill-filesystem"})
        if tool or (standardized and key == "agent-instructions"):
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
                raise BenchmarkError("benchmark_policy_unavailable", "无法禁用 Harness 工具")
            disabled.add(key)
    if not rows or not any(s.startswith("tool-") for s in disabled):
        raise BenchmarkError("benchmark_policy_unavailable", "无法检查 Harness 工具配置")
    return tuple(sorted(disabled))


def _codex_servers() -> tuple[str, ...]:
    document = launch.get_adapter("codex").read()["config"]
    configs = [document, *(document.get("profiles") or {}).values()]
    names = {name for cfg in configs for name in cfg.get("mcp_servers", {})}
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in names):
        raise BenchmarkError("benchmark_policy_unavailable", "无法禁用 Codex MCP 服务")
    return tuple(sorted(names))


async def resolve_target(bot: BotProfile, choice: TargetChoice, profile: str) -> Target:
    """Read-only preflight. No prompts, user arguments, extra patches or shell commands."""
    kind = choice.cli_type
    try:
        path = await asyncio.to_thread(_locate, bot, kind)
        command = build_executable_invocation(path)
        with workspace(bot.working_dir) as root:
            raw = await inspect_cli([*command, "--version"], kind, root)
            match = re.search(r"\b\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.-]+)?", raw)
            if not match:
                raise BenchmarkError("benchmark_version_unknown", "无法确认评测工具版本")
            catalog, disabled = {}, ()
            if kind == "deepseek":
                dump = await inspect_cli([*command, "--profile", "acp", "--dump-config"], kind, root)
                disabled = _harness_rows(dump, profile == "standardized")
                catalog = await asyncio.to_thread(discover_deepseek_catalog, path, str(root / "work"), force=True)
                if catalog.get("status") != "ready":
                    catalog = {}
            elif kind == "codex":
                disabled = await asyncio.to_thread(_codex_servers)
            return await asyncio.to_thread(_bind, bot, choice, profile, match[0], catalog, disabled)
    except (ValueError, OSError) as exc:
        raise BenchmarkError("benchmark_invalid_target", f"请检查 {kind} 配置、供应商和模型") from exc
