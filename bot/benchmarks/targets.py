"""Bind a temporary benchmark choice to the Bot's trusted executable and provider."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from bot.agent_providers import choices, launch
from bot.agent_providers.agents import dsh_home
from bot.agent_providers.catalog import OFFICIAL
from bot.agent_providers.store import ProviderError, get_provider_store
from bot.agent_providers.turns import find_turn_service
from bot.cli import resolve_cli_executable
from bot.cli_params import CliParamsConfig, coerce_param_value, normalize_deepseek_value
from bot.codex_usage.claude_rate_limits import claude_config_dir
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
# The most that a target can have. A question that needs more is not asked yet.
CAPABILITIES = ("text", "observed_tools", "native_image")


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
    # The vendor's own service, so an isolated launch needs nothing from the user's configuration.
    official: bool
    # The same rules as a chat turn: the vendor's prices apply, and the call spends the account's quota.
    priced: bool = False
    uses_account: bool = False
    # Provider and model of a Harness launch, when both are known.
    route: tuple[str, str] | None = None
    disabled_rows: tuple[str, ...] = field(default=(), repr=False)
    catalog: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def kind(self) -> str:
        return self.choice.cli_type


@lru_cache(maxsize=64)
def _file_digest(path: str, _size: int, _changed: int, _inode: int) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _executable_digest(executable: str) -> str:
    """What would run, by content. An npm launcher changes only in the package beside it."""
    path = Path(executable).resolve()
    manifests = (parent / "package.json" for parent in path.parents[:2])
    files = [path, *(item for item in manifests if item.is_file())]
    return digest([_file_digest(str(item), info.st_size, info.st_ctime_ns, info.st_ino)
                   for item in files for info in (item.stat(),)])


def _config_revision(kind: str) -> list[str | None]:
    """Digests of the configuration that a launch reads. Rewriting the same content changes nothing."""
    if kind == "codex":
        # Codex adds every folder it is opened in, which says nothing about a launch elsewhere.
        document = launch.get_adapter("codex").read()["config"]
        return [digest(repr({key: value for key, value in document.items() if key != "projects"}))]
    if kind == "claude":
        paths = [claude_config_dir(None) / "settings.json"]
    else:
        home = dsh_home()
        paths = [home / "cordis.patch.yml", home / ".env", *(
            home / "profiles" / name / file for name in ("headless", "acp", "desktop")
            for file in ("package.json", "cordis.yml", "cordis.patch.yml")
        )]
    return [hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None for path in paths]


def _locate(bot: BotProfile, kind: str) -> str:
    path = resolve_cli_executable(trusted_cli_path(bot, kind), bot.working_dir)
    if not path:
        raise BenchmarkError("benchmark_cli_missing", f"未安装 {kind} 或无法找到可执行文件")
    return path


def _params(bot: BotProfile, choice: TargetChoice, catalog: dict) -> tuple[dict, str, str | None, str | None]:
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
        return params, route or launch.FOLLOW, model, effort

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
    return params, route, model, effort


def _bind(bot: BotProfile, choice: TargetChoice, profile: str, version: str, catalog: dict,
          disabled: tuple[str, ...], capabilities: tuple[str, ...]) -> Target:
    kind = choice.cli_type
    executable = _locate(bot, kind)
    services = get_provider_store().snapshot()
    params, provider, model, effort = _params(bot, choice, catalog)
    if kind == "deepseek":
        official = priced = provider == choices.DSH_OFFICIAL_ROUTE
        uses_account = False
        route = (provider, model) if model and provider != launch.FOLLOW else None
    else:
        turn = find_turn_service(kind, params, bot.working_dir)
        official, priced, uses_account, route = provider == OFFICIAL, not turn.third_party, turn.uses_account, None
    config = CliParamsConfig.from_dict({kind: params})
    config.set_param(kind, "yolo", False)
    config.set_param(kind, "extra_args", [])
    # Only what this launch reads counts, so another service or Bot can change during a run.
    service = services.providers.get(provider)
    isolated = kind != "deepseek" and official and profile == "standardized"
    configuration = digest([
        service.to_dict() if service else None, None if isolated else _config_revision(kind),
        provider, model, effort, profile, disabled, "benchmark-cli-v2",
    ])
    if services.revision != get_provider_store().snapshot().revision:
        raise BenchmarkError("benchmark_target_changed", "供应商配置已变更，请重新检查")
    snapshot = TargetSnapshot(
        cli_type=kind, cli_version=version, executable_fingerprint=_executable_digest(executable),
        configuration_digest=configuration,
        provider_identity=provider, requested_model=normalize_deepseek_value(choice.model) or model,
        effective_model=model, requested_effort=normalize_deepseek_value(choice.effort) or effort,
        effective_effort=effort, capabilities=capabilities,
    )
    return Target(choice, snapshot, profile, executable, config, official, priced, uses_account, route, disabled, catalog)


def revalidate(bot: BotProfile, target: Target) -> Target:
    """Reuse catalog metadata only while the executable, provider and profile revisions match."""
    try:
        current = _bind(bot, target.choice, target.profile, target.snapshot.cli_version,
                        target.catalog, target.disabled_rows, target.snapshot.capabilities)
    except (ValueError, OSError, BenchmarkError):
        current = None
    if current is None or current.snapshot != target.snapshot or current.executable != target.executable:
        raise BenchmarkError("benchmark_target_changed", "评测工具、供应商或模型配置已变更，请重新检查")
    return current


def _harness_rows(dump: str, standardized: bool) -> tuple[str, ...]:
    """What a Harness launch leaves out, by the plugin identities in its --dump-config projection.

    Both profiles run without tools. The title of a session would cost another model call.
    """
    disabled = set()
    rows = re.split(r"(?m)^[ \t]*-[ \t]+id:[ \t]*", dump)[1:]
    for row in rows:
        key = row.partition("\n")[0].strip(" '\"")
        match = re.search(r"""(?m)^\s*name:\s*['"]?([^\s'"]+)""", row)
        package = match[1] if match else ""
        tool = (key.startswith("tool-") and not key.startswith(("tool-executor-", "tool-result-"))
                or "/dsh-tool-" in package and "/dsh-tool-executor-" not in package and key != "timeout-policy"
                or "/dsh-mcp-" in package or key in {"mcp-resources", "plan-mode", "skill-filesystem"})
        if tool or key == "session-title-llm" or (standardized and key == "agent-instructions"):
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


@dataclass(frozen=True)
class CliProbe:
    """What an installed CLI says about itself. Every target of one check can share it."""

    version: str
    disabled_rows: tuple[str, ...] = ()
    catalog: dict = field(default_factory=dict, repr=False)


@contextmanager
def _reading_configuration(kind: str) -> Iterator[None]:
    """Name what is wrong with a service, but no file of the user."""
    try:
        yield
    except (ValueError, OSError) as exc:
        if isinstance(exc, ProviderError) and exc.code in ("provider_unavailable", "provider_model_required"):
            raise BenchmarkError(exc.code, exc.message) from exc
        raise BenchmarkError("benchmark_invalid_target", f"请检查 {kind} 配置、供应商和模型") from exc


async def probe_cli(bot: BotProfile, kind: str, profile: str) -> CliProbe:
    """Read-only. No prompts, user arguments, extra patches or shell commands."""
    with _reading_configuration(kind), workspace(bot.working_dir) as root:
        path = await asyncio.to_thread(_locate, bot, kind)
        command = build_executable_invocation(path)
        raw = await inspect_cli([*command, "--version"], kind, root)
        match = re.search(r"\b\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.-]+)?", raw)
        if not match:
            raise BenchmarkError("benchmark_version_unknown", "无法确认评测工具版本")
        if kind == "codex":
            return CliProbe(match[0], await asyncio.to_thread(_codex_servers))
        if kind != "deepseek":
            return CliProbe(match[0])
        dumps = [await inspect_cli([*command, "--profile", name, "--dump-config"], kind, root)
                 for name in ("headless", "acp")]
        disabled = {row for dump in dumps for row in _harness_rows(dump, profile == "standardized")}
        catalog = await asyncio.to_thread(discover_deepseek_catalog, path, str(root / "work"), force=True)
        return CliProbe(match[0], tuple(sorted(disabled)), catalog if catalog.get("status") == "ready" else {})


def without_images(target: Target) -> Target:
    capabilities = tuple(name for name in target.snapshot.capabilities if name != "native_image")
    return replace(target, snapshot=replace(target.snapshot, capabilities=capabilities))


async def resolve_target(bot: BotProfile, choice: TargetChoice, profile: str, probe: CliProbe | None = None) -> Target:
    kind = choice.cli_type
    probe = probe or await probe_cli(bot, kind, profile)
    with _reading_configuration(kind):
        target = await asyncio.to_thread(
            _bind, bot, choice, profile, probe.version, probe.catalog, probe.disabled_rows, CAPABILITIES,
        )
        if kind == "deepseek":
            from .adapters.deepseek_acp import supports_images

            # The Harness knows which of its models read images.
            with workspace(bot.working_dir) as root:
                if not await supports_images(target, root):
                    target = without_images(target)
        return target
