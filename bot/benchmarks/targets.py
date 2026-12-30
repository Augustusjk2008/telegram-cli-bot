"""Bind a temporary benchmark choice to an installed CLI and its service."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from bot import config
from bot.agent_providers import choices, launch
from bot.agent_providers.agents import dsh_home
from bot.agent_providers.catalog import AGENT_BY_CLI_TYPE, OFFICIAL
from bot.agent_providers.store import ProviderError, get_provider_store
from bot.agent_providers.turns import find_turn_service
from bot.cli import parse_antigravity_model_options
from bot.cli_params import MODEL_OPTION_NONE, CliParamsConfig, coerce_param_value, normalize_deepseek_value
from bot.codex_usage.claude_rate_limits import claude_config_dir
from bot.deepseek_cli import discover_deepseek_catalog
from bot.models import BotProfile
from bot.opencode_cli import discover_opencode_catalog, opencode_reads_images
from bot.platform.executables import build_executable_invocation
from bot.web.api_common import WebApiError
from bot.web.api_service import cli_params_payload, get_antigravity_model_options, selectable_cli_params

from .adapters import antigravity, opencode
from .adapters.process import inspect_cli
from .context import ROOM, window_of
from .contracts import digest
from .errors import BenchmarkError
from .records import TargetSnapshot
from .workspace import shared_folder, workspace

SUPPORTED = ("codex", "claude", "deepseek", "antigravity", "opencode")
# The most that a target can have. A question that needs more is not asked yet.
CAPABILITIES = ("text", "observed_tools", "native_image", "project_tools", *ROOM)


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
    # Provider and model of a launch by the Harness, when both are known, or by OpenCode.
    route: tuple[str, str] | None = None
    disabled_rows: tuple[str, ...] = field(default=(), repr=False)
    catalog: dict = field(default_factory=dict, repr=False, compare=False)
    # Tokens that fit at once, once resolved. None while nobody says so.
    window: int | None = None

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


def _config_revision(kind: str, profile: str) -> list[str | None]:
    """Digests of the configuration that a launch reads. Rewriting the same content changes nothing."""
    if kind == "codex":
        # Codex adds every folder it is opened in, which says nothing about a launch elsewhere.
        document = launch.get_adapter("codex").read()["config"]
        return [digest(repr({key: value for key, value in document.items() if key != "projects"}))]
    if kind == "opencode":
        return opencode.revision(profile == "standardized")
    if kind == "claude":
        paths = [claude_config_dir(None) / "settings.json"]
    elif kind == "antigravity":
        paths = [antigravity.agent_home() / name for name in (
            "antigravity-cli/settings.json", "config/hooks.json", "config/AGENTS.md", "config/GEMINI.md", "GEMINI.md")]
    else:
        home = dsh_home()
        paths = [home / "cordis.patch.yml", home / ".env", *(
            home / "profiles" / name / file for name in ("headless", "acp", "desktop")
            for file in ("package.json", "cordis.yml", "cordis.patch.yml")
        )]
    return [hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None for path in paths]


def _locate(kind: str) -> str:
    try:
        return launch.agent_executable(AGENT_BY_CLI_TYPE[kind])
    except ProviderError:
        raise BenchmarkError("benchmark_cli_missing", f"未安装 {kind} 或无法找到可执行文件") from None


def _params(choice: TargetChoice, catalog: dict) -> tuple[dict, str, str | None, str | None]:
    """What was left open follows the CLI's own configuration."""
    kind = choice.cli_type
    key = launch.effort_key(kind)
    model = normalize_deepseek_value(choice.model)
    effort = normalize_deepseek_value(choice.effort)
    if kind == "deepseek":
        provider = normalize_deepseek_value(choice.provider)
        selected = catalog.get("selectedProvider")
        route = provider or selected
        providers = {p["id"]: p for p in catalog.get("providers", [])}
        if route and route not in providers:
            raise BenchmarkError("benchmark_provider_unavailable", "Harness 供应商已不可用")
        if not model and route:
            model = (catalog.get("selectedModel") if route == selected else None) or providers[route].get("defaultModel")
        if provider and not model:
            raise BenchmarkError("benchmark_model_required", "请为该 Harness 供应商指定模型")
        return {"provider": route, "model": model, key: effort}, route or launch.FOLLOW, model, effort
    if kind == "antigravity":
        # Its one service has nothing to choose. The same model at another depth has another name there.
        model, effort = antigravity.choose(model, effort, catalog)
        return {"model": model, key: effort}, OFFICIAL, model, effort
    if kind == "opencode":
        route, model, effort = opencode.choose(choice.provider, model, effort, catalog)
        return {"provider": route, "model": model, key: effort}, route, model, effort

    params = {"provider": None, "model": None, key: None}
    for name, value in (("provider", choice.provider), ("model", model), (key, coerce_param_value(kind, key, effort))):
        if value is not None:
            choices.set_cli_param(kind, params, name, value)
    default = launch.read_default(kind, get_provider_store().snapshot())
    usual = route = default.provider_id or launch.FOLLOW
    if selected := launch.select(kind, params):
        route, model, effort = selected.service, selected.model.id, selected.effort
    if not model and route == usual:
        model = default.model
    model = model or None
    return {**params, "model": model, key: coerce_param_value(kind, key, effort)}, route, model, effort


def _bind(choice: TargetChoice, profile: str, version: str, catalog: dict,
          disabled: tuple[str, ...], capabilities: tuple[str, ...]) -> Target:
    kind = choice.cli_type
    executable = _locate(kind)
    services = get_provider_store().snapshot()
    params, provider, model, effort = _params(choice, catalog)
    if kind == "deepseek":
        official = priced = provider == choices.DSH_OFFICIAL_ROUTE
        uses_account = False
        route = (provider, model) if model and provider != launch.FOLLOW else None
    else:
        turn = find_turn_service(kind, params)
        official, route = provider == OFFICIAL, (provider, model) if kind == "opencode" else None
        # Orbit does not know the prices of Antigravity, and the quota only of these two.
        priced, uses_account = kind != "antigravity" and not turn.third_party, kind in ("codex", "claude") and turn.uses_account
    config = CliParamsConfig.from_dict({kind: params})
    config.set_param(kind, "yolo", False)
    config.set_param(kind, "extra_args", [])
    # Only what this launch reads counts, so another service can change during a run.
    service = services.providers.get(provider)
    isolated = kind != "deepseek" and official and profile == "standardized"
    configuration = digest([
        service.to_dict() if service else None, None if isolated else _config_revision(kind, profile),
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


def _changed() -> BenchmarkError:
    return BenchmarkError("benchmark_target_changed", "服务、模型或配置已变更，请重新检查")


async def renew(target: Target) -> Target:
    """The target as it would start now. Another version of its CLI is still the same target."""
    try:
        current = await asyncio.to_thread(
            _bind, target.choice, target.profile, target.snapshot.cli_version,
            target.catalog, target.disabled_rows, target.snapshot.capabilities,
        )
    except (ValueError, OSError, BenchmarkError):
        raise _changed() from None
    if current.snapshot == target.snapshot and current.executable == target.executable:
        return current
    if (current.snapshot.executable_fingerprint == target.snapshot.executable_fingerprint
            and current.executable == target.executable):
        raise _changed()
    # Another version can have other tools to turn off, so the CLI is asked again.
    current = await resolve_target(target.choice, target.profile)
    if "native_image" not in target.snapshot.capabilities:
        current = without_images(current)
    # It can also know the window of the model better. The run goes on with the questions that it has.
    if (current.snapshot.fingerprint != target.snapshot.fingerprint
            or not {*current.snapshot.capabilities} ^ {*target.snapshot.capabilities} <= {*ROOM}):
        raise _changed()
    return replace(current, window=target.window, snapshot=replace(
        current.snapshot, capabilities=target.snapshot.capabilities))


def stored_target(row: Mapping) -> tuple[TargetChoice, str]:
    """How to choose a recorded target again, and the fingerprint that it has to have then."""
    names = {name: row[name] for name in ("effective_model", "effective_effort")}
    snapshot = TargetSnapshot(row["cli_type"], row["executable_fingerprint"], row["configuration_digest"],
                              row["provider_identity"], **names)
    model, effort = names.values()
    # Without a model, the choice was left to the CLI, and so is its service.
    provider = row["provider_identity"] if model and row["provider_identity"] != launch.FOLLOW else None
    return TargetChoice(row["cli_type"], provider, model, effort), snapshot.fingerprint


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


async def probe_cli(kind: str, profile: str) -> CliProbe:
    """Read-only. No prompts, user arguments, extra patches or shell commands."""
    with _reading_configuration(kind), workspace() as root:
        path = await asyncio.to_thread(_locate, kind)
        command = build_executable_invocation(path)
        raw = await inspect_cli([*command, "--version"], kind, root)
        match = re.search(r"(?<![\w.])v?(\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.-]+)?)", raw)
        if not match:
            raise BenchmarkError("benchmark_version_unknown", "无法确认评测工具版本")
        if kind == "codex":
            return CliProbe(match[1], await asyncio.to_thread(_codex_servers))
        if kind == "antigravity":
            hooks = await asyncio.to_thread(antigravity.hook_names) if profile == "standardized" else ()
            # Without a sign-in it lists nothing, which the check of the account explains.
            listed = await inspect_cli([*command, "models"], kind, root, may_fail=True)
            return CliProbe(match[1], hooks, await asyncio.to_thread(
                antigravity.catalog, parse_antigravity_model_options(listed)))
        if kind == "opencode":
            if int(match[1].partition(".")[0]) < 2:
                raise BenchmarkError("benchmark_cli_unsupported", "评测需要 OpenCode 2.0 或更高版本")
            return CliProbe(match[1], (), await asyncio.to_thread(
                discover_opencode_catalog, path, str(shared_folder("opencode"))))
        if kind != "deepseek":
            return CliProbe(match[1])
        dumps = [await inspect_cli([*command, "--profile", name, "--dump-config"], kind, root)
                 for name in ("headless", "acp")]
        disabled = {row for dump in dumps for row in _harness_rows(dump, profile == "standardized")}
        catalog = await asyncio.to_thread(discover_deepseek_catalog, path, str(root / "work"), force=True)
        return CliProbe(match[1], tuple(sorted(disabled)), catalog if catalog.get("status") == "ready" else {})


def cli_options(kind: str) -> dict | None:
    """What an installed CLI lets one choose, with the usual choice. None when it cannot tell."""
    try:
        path = _locate(kind)
    except BenchmarkError:
        path = config.CLI_COMMANDS[kind]
    try:
        # A Bot that nobody has changed, and that exists only for this question.
        profile = BotProfile(alias="", cli_type=kind, cli_path=path)
        payload = selectable_cli_params(cli_params_payload(profile))
        return _split_depths(payload, get_antigravity_model_options(profile)) if kind == "antigravity" else payload
    except (WebApiError, ValueError, OSError):
        return None


def _split_depths(payload: dict, offered: list[str]) -> dict:
    """Antigravity offers every depth of a model as a model. An evaluation tells the two apart."""
    listed = antigravity.catalog(name for name in offered if name != MODEL_OPTION_NONE)
    model, effort = listed["default"]
    payload["params"].update(model=model, effort=effort)
    payload["schema"]["model"]["enum"] = list(listed["models"])
    payload["selected_provider"] = OFFICIAL
    payload["model_options_by_provider"] = {OFFICIAL: [
        {"id": name, "reasoning_efforts": efforts} for name, efforts in listed["models"].items()
    ]}
    return payload


def _without(target: Target, *lacking: str) -> Target:
    capabilities = tuple(name for name in target.snapshot.capabilities if name not in lacking)
    return replace(target, snapshot=replace(target.snapshot, capabilities=capabilities))


def without_images(target: Target) -> Target:
    return _without(target, "native_image")


def _with_window(target: Target) -> Target:
    """Long texts go only to a model that can take them. One that nobody knows is asked all the same."""
    snapshot = target.snapshot
    window = window_of(target.kind, snapshot.provider_identity, snapshot.effective_model)
    lacking = [name for name, room in ROOM.items() if window is not None and window < room]
    return replace(_without(target, *lacking), window=window)


async def resolve_target(choice: TargetChoice, profile: str, probe: CliProbe | None = None) -> Target:
    kind = choice.cli_type
    probe = probe or await probe_cli(kind, profile)
    with _reading_configuration(kind):
        target = await asyncio.to_thread(
            _bind, choice, profile, probe.version, probe.catalog, probe.disabled_rows, CAPABILITIES,
        )
        target = await asyncio.to_thread(_with_window, target)
        if kind == "deepseek":
            from .adapters.acp import supports_images

            # The Harness knows which of its models read images.
            with workspace() as root:
                if not await supports_images(target, root):
                    target = without_images(target)
        elif kind == "opencode" and opencode_reads_images(*target.route) is False:
            # It would put an error in the place of the picture and ask all the same.
            target = without_images(target)
        return target
