"""Apply a Bot's choice of service to one launch of Codex or Claude Code.

A Bot without a choice follows the agent's own default, which is what terminals use too.
The key never appears in the arguments: Codex finds it in its configuration and Claude Code
in a private settings file.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bot import config
from bot.cli_params import (
    MODEL_OPTION_NONE,
    PROVIDER_CHOSEN_FOR_KEY,
    PROVIDER_MEMORY_KEY,
    get_cli_model_options,
    get_default_params,
    normalize_deepseek_value,
)

from .agents import (
    ADAPTER_TYPES,
    CLAUDE_PROVIDER_ENV,
    CODEX_ASSUMED_CONTEXT_WINDOW,
    AgentAdapter,
    AgentDefault,
    Documents,
    claude_environment,
)
from .catalog import (
    AGENT_BY_CLI_TYPE,
    AGENTS,
    CLAUDE_ROLES,
    DEFAULT_CONTEXT_WINDOW,
    MANAGED_CLI_TYPES,
    OFFICIAL,
    ProviderModel,
    describe_model,
    is_own_model,
)
from .codex_models import cached_codex_native_models, forget_codex_models_cache
from .documents import before_change, lost_documents, open_journal
from .store import Provider, ProviderError, ProviderStore, StoreState, get_provider_store, write_private_text


_adapters: dict[str, AgentAdapter] = {}
_adapters_lock = threading.Lock()
_executable_resolver: Callable[[str], str] | None = None
_DIGEST_LENGTH = 16
# Stands for whatever the agent's own configuration names, when Orbit does not manage it.
FOLLOW = "default"


def effort_key(agent_id: str) -> str:
    return "effort" if agent_id in ("claude", "antigravity") else "reasoning_effort"


@dataclass(frozen=True)
class Selection:
    """The service, model and depth that a Bot's parameters stand for."""

    agent_id: str
    # ``official``, the ID of a stored service or ``FOLLOW``.
    service: str
    # Only a stored service has one.
    provider: Provider | None
    model: ProviderModel
    effort: str | None
    default: AgentDefault
    # Chosen for this Bot instead of following the agent's default.
    explicit: bool


@dataclass(frozen=True)
class LaunchProvider:
    """The service one launch uses and how the CLI is told about it."""

    agent_id: str
    # ``official``, the ID of a stored service, or empty for one that Orbit does not manage.
    provider_id: str
    name: str
    model: str
    effort: str | None
    args: tuple[str, ...] = ()
    context_window: int | None = None
    # The vendor's own models at the vendor's own prices, through its API.
    first_party: bool = False

    @property
    def third_party(self) -> bool:
        return self.provider_id not in ("", OFFICIAL) and not self.first_party


def set_executable_resolver(resolver: Callable[[str], str] | None) -> None:
    """Let the host name the CLI its Bots use instead of the one on ``PATH``."""
    global _executable_resolver
    _executable_resolver = resolver


def agent_executable(agent_id: str) -> str:
    from bot.platform.executables import resolve_cli_executable

    configured = _executable_resolver(agent_id) if _executable_resolver is not None else ""
    command = config.CLI_COMMANDS[AGENTS[agent_id].cli_types[0]]
    for candidate in (configured, command):
        resolved = resolve_cli_executable(candidate, str(Path.home())) if candidate else None
        if resolved:
            return resolved
    raise ProviderError("agent_not_installed", f"未安装 {AGENTS[agent_id].name}", status=409)


def is_installed(agent_id: str) -> bool:
    try:
        agent_executable(agent_id)
    except ProviderError:
        return False
    return True


def get_adapter(agent_id: str) -> AgentAdapter:
    with _adapters_lock:
        adapter = _adapters.get(agent_id)
        if adapter is None:
            adapter = _adapters[agent_id] = ADAPTER_TYPES[agent_id](lambda: agent_executable(agent_id))
        return adapter


def reset_adapters_for_tests() -> None:
    with _adapters_lock:
        _adapters.clear()
    forget_codex_models_cache()
    set_executable_resolver(None)


def normalize_provider_choice(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    return text if text and text not in {"none", "default"} else None


def read_default(agent_id: str, state: StoreState) -> AgentDefault:
    """The agent's own default; a file it cannot read counts as one Orbit does not manage."""
    try:
        return get_adapter(agent_id).default_now(state)
    except ProviderError:
        return AgentDefault("")


def provider_of_route(agent_id: str, state: StoreState, route: str) -> str:
    """The stored service behind a name in the agent's own configuration, or an empty string."""
    adapter = get_adapter(agent_id)
    return next((item.id for item in state.linked_providers(agent_id) if adapter.route_id(item) == route), "")


def configured_cli_models(cli_type: str) -> list[str]:
    options = get_cli_model_options(config.CLI_MODEL_OPTIONS, cli_type) or []
    return [item for item in options if item.lower() != MODEL_OPTION_NONE]


def official_model_catalog(cli_type: str) -> list[ProviderModel]:
    if cli_type in ("codex", "codex_server") and (native := cached_codex_native_models()):
        return [ProviderModel(model.id, model.name, model.context, model.efforts) for model in native]
    return [ProviderModel(name) for name in configured_cli_models(cli_type)]


def official_models(cli_type: str) -> list[str]:
    return [item.id for item in official_model_catalog(cli_type)]


def official_default_model_and_effort(cli_type: str) -> tuple[str | None, str | None]:
    usual = get_default_params(cli_type)
    usual_effort = usual[effort_key(AGENT_BY_CLI_TYPE[cli_type])]
    if cli_type in ("codex", "codex_server") and (native := cached_codex_native_models()):
        first = native[0]
        if not first.efforts or usual_effort in first.efforts:
            effort = usual_effort
        else:
            effort = first.default_effort or first.efforts[-1]
        return first.id, effort
    return usual["model"], usual_effort


def _claude_role(model: str) -> str:
    base = model.lower().removesuffix("[1m]")
    if base in {*CLAUDE_ROLES, "best", "default", "opusplan"}:
        return base if base in CLAUDE_ROLES else "opus"
    if base.startswith("claude-"):
        return next((role for role in CLAUDE_ROLES if role in base), "")
    return ""


def _earlier_settings(agent_id: str, state: StoreState) -> Documents:
    """The agent's configuration as it was before Orbit changed its default."""
    journal = open_journal(get_provider_store(), state.default_entry(agent_id))
    return before_change(get_adapter(agent_id).read(), journal, still_default=True)


def _earlier_service(agent_id: str, state: StoreState) -> str:
    entry = state.default_entry(agent_id)
    if entry.get("earlier_lost") or lost_documents(get_provider_store(), [entry]):
        # With the key file went the only record of it.
        return FOLLOW
    try:
        documents = _earlier_settings(agent_id, state)
    except ProviderError:
        return FOLLOW
    return get_adapter(agent_id).current_default(documents, state.linked_providers(agent_id)).provider_id or FOLLOW


def chosen_for(cli_type: str, params: Mapping[str, Any], service: str, state: StoreState) -> str:
    """The service whose model ``params`` name: the noted one, or what the name itself says.

    A cluster tier has an empty note. None at all means that nothing was chosen since the first
    service was linked.
    """
    noted = str(params.get(PROVIDER_CHOSEN_FOR_KEY) or "")
    if noted or service == FOLLOW:
        return noted or FOLLOW
    agent_id, name = AGENT_BY_CLI_TYPE[cli_type], normalize_deepseek_value(params.get("model"))
    provider = state.providers.get(service)
    if not name or name in official_models(cli_type) or is_own_model(agent_id, name):
        # The vendor's API takes the same names as its account.
        return service if provider is not None and provider.first_party_agent == agent_id else OFFICIAL
    if provider is not None and provider.model(name) is not None:
        return service
    listing = next((item.id for item in state.providers.values() if item.model(name) is not None), "")
    if listing or PROVIDER_CHOSEN_FOR_KEY in params:
        # An unlisted name of a tier was typed for the service in use.
        return listing or service
    # It is from before the first service, and so from what the agent used then.
    return _earlier_service(agent_id, state)


def remembered(params: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The model and depth that a Bot last used with each service."""
    stored = params.get(PROVIDER_MEMORY_KEY)
    return {
        str(key): dict(value) for key, value in stored.items() if isinstance(value, Mapping)
    } if isinstance(stored, Mapping) else {}


def model_for(provider: Provider, agent_id: str, name: str, fits: bool) -> ProviderModel:
    """The model ``name`` at a service, or the closest one when it was chosen for another."""
    listed = provider.model(name)
    if listed is not None:
        return listed
    role = _claude_role(name) if agent_id == "claude" else ""
    if provider.first_party_agent == agent_id:
        if name and (fits or is_own_model(agent_id, name)):
            # The vendor's own API takes every name and alias the agent knows.
            return ProviderModel(name)
    elif name and fits and (not role or name.lower().startswith("claude-")):
        # Typed by hand: the service may offer models it does not list. An alias is no model there.
        return describe_model(name)
    default = provider.default_model_for(agent_id)
    if role:
        default = provider.claude_role_models(default)[role]
    if not default:
        raise ProviderError("provider_model_required", f"请先为 {provider.name} 选择模型")
    return provider.model(default) or describe_model(default)


def fitting_effort(agent_id: str, model: ProviderModel, effort: str | None, fits: bool = False) -> str | None:
    """The thinking depth for a model at another service; one chosen for this service stays."""
    if agent_id == "codex" and effort is None:
        # Otherwise Codex sends the one its configuration names for OpenAI's models.
        return "high"
    if effort is None or fits or effort in model.efforts:
        return effort
    if model.efforts:
        strongest = effort in {"xhigh", "ultra", "max"} or "high" not in model.efforts
        return model.efforts[-1] if strongest else "high"
    if agent_id == "codex" and effort not in {"low", "medium"} and not is_own_model(agent_id, model.id):
        # Only the common depths are safe for a model that is not the vendor's own.
        return "high"
    return effort


def _claude_settings(store: ProviderStore, provider_id: str, env: Mapping[str, str], *, no_helper: bool) -> Path:
    """Write the settings of one launch; equal settings share a file."""
    settings: dict[str, Any] = {"env": dict(env)}
    if no_helper:
        # Claude Code would send the key from the user's own helper along, whatever the address.
        settings["apiKeyHelper"] = ""
    text = json.dumps(settings, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:_DIGEST_LENGTH]
    path = store.root / "runtime" / f"claude-{provider_id}-{digest}.json"
    try:
        # Keeps a file that is still in use out of the cleanup.
        os.utime(path)
    except FileNotFoundError:
        write_private_text(path, text)
    return path


def clear_runtime_files(store: ProviderStore, provider_id: str = "") -> None:
    """Remove the launch settings of a service whose key has gone, or old ones when the host starts.

    A recent file may belong to an agent that outlived the host and still reads it.
    """
    limit = time.time() - 86_400
    for path in (store.root / "runtime").glob(f"claude-{provider_id or '*'}-{'?' * _DIGEST_LENGTH}.json"):
        with contextlib.suppress(OSError):
            if provider_id or path.stat().st_mtime < limit:
                path.unlink()


def _account_settings(state: StoreState, agent_id: str) -> Documents:
    """The agent's configuration from when its account was the default; empty when it never was."""
    before = _earlier_settings(agent_id, state)
    if get_adapter(agent_id).current_default(before, state.linked_providers(agent_id)).provider_id == OFFICIAL:
        return before
    return {name: {} for name in before}


def official_claude_args(store: ProviderStore, state: StoreState) -> tuple[str, ...]:
    """Make Claude Code use its own account although its settings name another service."""
    adapter = get_adapter("claude")
    documents = adapter.read()
    own = adapter.settings_env(_account_settings(state, "claude"))
    # An empty value counts as not set and beats the one in the settings.
    env = {name: own.get(name, "") for name in adapter.settings_env(documents) if name in CLAUDE_PROVIDER_ENV}
    helper = bool(documents["settings"].get("apiKeyHelper"))
    return ("--settings", str(_claude_settings(store, OFFICIAL, env, no_helper=helper))) if env or helper else ()


def _model_and_effort(
    cli_type: str, params: Mapping[str, Any], service: str, provider: Provider | None, state: StoreState,
) -> tuple[ProviderModel, str | None]:
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    name = normalize_deepseek_value(params.get("model")) or ""
    effort = str(params.get(effort_key(agent_id)) or "").strip() or None
    fits = chosen_for(cli_type, params, service, state) == service
    last = remembered(params).get(service)
    if not fits and last is not None and (provider is None or provider.model(last.get("model")) is not None):
        name, effort, fits = last.get("model") or "", last.get("effort"), True
    vendors_own = service == OFFICIAL or (provider is not None and provider.first_party_agent == agent_id)
    if not fits and service == FOLLOW:
        # The agent's own configuration names a model for its service.
        name, effort = "", None
    elif not fits and vendors_own and not is_own_model(agent_id, name):
        usual_model, usual_effort = official_default_model_and_effort(cli_type)
        name, effort = (usual_model or "") if provider is None else "", usual_effort
    if provider is None:
        return ProviderModel(name), effort
    model = model_for(provider, agent_id, name, fits)
    return model, effort if vendors_own else fitting_effort(agent_id, model, effort, fits)


def select(cli_type: str, params: Mapping[str, Any]) -> Selection | None:
    """What a launch would use, or ``None`` while Orbit manages no service for the agent."""
    cli_type = str(cli_type or "").strip().lower()
    if cli_type not in MANAGED_CLI_TYPES:
        return None
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    choice = normalize_provider_choice(params.get("provider"))
    state = get_provider_store().snapshot()
    if choice is None and not state.links(agent_id) and not params.get(PROVIDER_CHOSEN_FOR_KEY):
        return None
    default = read_default(agent_id, state)
    service = choice or default.provider_id or FOLLOW
    provider = state.providers.get(service)
    if service not in (OFFICIAL, FOLLOW) and (provider is None or not state.is_linked(agent_id, service)):
        raise ProviderError("provider_unavailable", f"供应商 {service} 已不可用，请重新选择", status=409)
    model, effort = _model_and_effort(cli_type, params, service, provider, state)
    return Selection(agent_id, service, provider, model, effort, default, choice is not None)


def _official_args(store: ProviderStore, state: StoreState, selection: Selection) -> tuple[str, tuple[str, ...]]:
    """The model and arguments that undo another default for one launch."""
    model = selection.model.id
    if not selection.explicit or selection.default.provider_id == OFFICIAL:
        return model, ()
    if selection.agent_id == "claude":
        return model, official_claude_args(store, state)
    args: tuple[str, ...] = ("-c", 'model_provider="openai"')
    own = _account_settings(state, "codex")["config"]
    model = model or str(own.get("model") or "") or next(iter(official_models("codex")), "")
    if "model_context_window" in get_adapter("codex").read()["config"]:
        args += ("-c", f"model_context_window={own.get('model_context_window') or CODEX_ASSUMED_CONTEXT_WINDOW}")
    return model, args


def _service_args(store: ProviderStore, selection: Selection, context: int | None) -> tuple[str, ...]:
    provider = selection.provider
    if selection.agent_id == "claude":
        env = {name: "" for name in CLAUDE_PROVIDER_ENV}
        env.update(claude_environment(provider, store.api_key(provider), selection.model))
        return "--settings", str(_claude_settings(store, provider.id, env, no_helper=True))
    args: tuple[str, ...] = ("-c", f'model_provider="{provider.id}"')
    if context is not None:
        args += ("-c", f"model_context_window={context}")
    elif selection.default.provider_id != provider.id and "model_context_window" in get_adapter("codex").read()["config"]:
        args += ("-c", f"model_context_window={CODEX_ASSUMED_CONTEXT_WINDOW}")
    return args


def resolve_launch(cli_type: str, params: Mapping[str, Any]) -> LaunchProvider | None:
    """The service of a launch, or ``None`` while Orbit manages no service for the agent."""
    selection = select(cli_type, params)
    if selection is None:
        return None
    if selection.service == FOLLOW:
        return LaunchProvider(selection.agent_id, "", selection.default.label, selection.model.id, selection.effort)
    store = get_provider_store()
    if selection.provider is None:
        model, args = _official_args(store, store.snapshot(), selection)
        name = AGENTS[selection.agent_id].account
        return LaunchProvider(selection.agent_id, OFFICIAL, name, model, selection.effort, args)
    first_party = selection.provider.first_party_agent == selection.agent_id
    context = None if first_party else selection.model.context or DEFAULT_CONTEXT_WINDOW
    return LaunchProvider(
        selection.agent_id, selection.provider.id, selection.provider.name, selection.model.id, selection.effort,
        _service_args(store, selection, context), context, first_party,
    )


def names_by_route(agent_id: str) -> dict[str, str]:
    """The names that the user gave to the services of an agent, by what the agent calls them."""
    adapter = get_adapter(agent_id)
    return {adapter.route_id(item): item.name for item in get_provider_store().snapshot().linked_providers(agent_id)}


def default_by_name(cli_type: str, params: Mapping[str, Any], folder: str | None) -> dict[str, Any]:
    """The parameters that name what an OpenCode or Harness Bot which chose nothing uses in ``folder``.

    Empty while Orbit manages no service for the agent, and when only the agent can tell.
    """
    named = _configured_default(cli_type, params, folder)
    return named if named.get("model") else {}


def _configured_default(cli_type: str, params: Mapping[str, Any], folder: str | None) -> dict[str, Any]:
    """The same when the agent's configuration leaves the model open."""
    agent_id, state = AGENT_BY_CLI_TYPE.get(cli_type, ""), get_provider_store().snapshot()
    if any(normalize_provider_choice(params.get(name)) for name in ("provider", "model")) or not state.links(agent_id):
        return {}
    try:
        return get_adapter(agent_id).workspace_default(str(folder or ""), [str(item) for item in params.get("extra_args") or ()])
    except ProviderError:
        # The agent cannot read its settings either.
        return {}


def route_in_use(cli_type: str, params: Mapping[str, Any], folder: str | None) -> str:
    """The service of an OpenCode or Harness launch, by its name there; empty when only the agent can tell."""
    return params.get("provider") or _configured_default(cli_type, {**params, "model": None}, folder).get("provider") or ""


def launch_params(
    cli_type: str, params: dict[str, Any], *, session_id: str | None = None, folder: str | None = None,
) -> dict[str, Any]:
    """The parameters a launch really uses, with ``provider_args`` for the command line."""
    launch = resolve_launch(cli_type, params)
    if launch is None:
        # Only this function may add arguments that no permission check has seen.
        named = {name: value for name, value in params.items() if name != "provider_args"}
        agent_id = AGENT_BY_CLI_TYPE.get(cli_type, "")
        # A new chat finds the default by itself.
        if session_id and agent_id and get_adapter(agent_id).sessions_keep_model:
            named.update(default_by_name(cli_type, params, folder))
        return named
    return {
        **params,
        "model": launch.model or None,
        effort_key(launch.agent_id): launch.effort,
        "provider_args": list(launch.args),
    }
