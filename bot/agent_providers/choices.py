"""What a Codex or Claude Bot can choose: a service, then one of its models and depths.

OpenCode and DeepSeek Harness describe their services themselves; the catalog here has the
same shape, so clients show all four alike. Both know a model only at its service, so for them
the two are always stored together.
"""

from __future__ import annotations

import contextlib
from collections.abc import Collection, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

from bot.cli_params import (
    DEEPSEEK_REASONING_EFFORT_OPTIONS, PROVIDER_CHOSEN_FOR_KEY, PROVIDER_MEMORY_KEY, CliParamsConfig,
    get_params_schema, visible_params,
)
from bot.opencode_cli import (
    discover_opencode_catalog, known_opencode_models, normalize_opencode_selection, opencode_name,
)

from .agents import DSH_OFFICIAL_ROUTE
from .catalog import AGENT_BY_CLI_TYPE, AGENTS, MANAGED_CLI_TYPES, OFFICIAL, ProviderModel, is_own_model
from .launch import (
    FOLLOW, Selection, agent_executable, chosen_for, configured_cli_models, default_by_name, effort_key,
    fitting_effort, get_adapter, normalize_provider_choice, official_default_model_and_effort,
    official_model_catalog, provider_of_route, read_default, remembered, route_in_use, select,
)
from .store import Provider, ProviderError, get_provider_store


# Accepted by nearly every service when it does not say which depths a model knows.
_COMMON_EFFORTS = ("high", "medium", "low")


def _effort_options(cli_type: str, agent_id: str) -> list[str]:
    return list(get_params_schema(cli_type)[effort_key(agent_id)]["enum"])


def _efforts_of(provider: Provider, model: ProviderModel | None, agent_id: str, official: list[str]) -> list[str]:
    if provider.first_party_agent != agent_id and model is not None and model.efforts:
        # Strongest first, like the agents' own lists.
        return list(reversed(model.efforts))
    # The agent knows its vendor's models, whoever offers them.
    own = provider.first_party_agent == agent_id or model is not None and is_own_model(agent_id, model.id)
    return official if own else list(_COMMON_EFFORTS)


def _usual_effort(efforts: list[str]) -> str | None:
    return "high" if "high" in efforts else next(iter(efforts), None)


def _start_values(
    cli_type: str, provider: Provider | None, params: Mapping[str, Any], service: str,
) -> tuple[str | None, str | None]:
    """The model and depth a Bot starts with at a service: the last used ones when still valid."""
    agent_id, last = AGENT_BY_CLI_TYPE[cli_type], remembered(params).get(service)
    model, effort = (last.get("model"), last.get("effort")) if last is not None else (None, None)
    if provider is None:
        if last is None and service == OFFICIAL:
            return official_default_model_and_effort(cli_type)
        # Otherwise the agent's own configuration names them.
        return model, effort
    listed = provider.model(model)
    if listed is None:
        model = provider.default_model_for(agent_id) or None
        listed, effort = provider.model(model), None
    return model, effort or _usual_effort(
        _efforts_of(provider, listed, agent_id, _effort_options(cli_type, agent_id)),
    )


def provider_catalog(cli_type: str, params: Mapping[str, Any]) -> dict[str, Any] | None:
    """The services a Bot can choose, or ``None`` while the agent has only its own account."""
    cli_type = str(cli_type or "").strip().lower()
    if cli_type not in MANAGED_CLI_TYPES:
        return None
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    state = get_provider_store().snapshot()
    linked = state.linked_providers(agent_id)
    choice = normalize_provider_choice(params.get("provider"))
    if not linked and choice is None:
        return None
    default = read_default(agent_id, state)
    official_efforts = _effort_options(cli_type, agent_id)
    own_catalog = official_model_catalog(cli_type)
    follow_models = [ProviderModel(name) for name in configured_cli_models(cli_type)]

    options: list[dict[str, Any]] = []
    rich: dict[str, list[dict[str, Any]]] = {}
    model_efforts: dict[str, dict[str, list[str]]] = {}

    if any(model.efforts for model in own_catalog):
        model_efforts[OFFICIAL] = {
            model.id: (list(reversed(model.efforts)) if model.efforts else list(official_efforts))
            for model in own_catalog
        }
        official_shared_efforts = list(dict.fromkeys(
            effort for efforts in model_efforts[OFFICIAL].values() for effort in efforts
        )) or list(official_efforts)
    else:
        official_shared_efforts = list(official_efforts)

    def add(key: str, label: str, models: list[ProviderModel], efforts: list[str], provider: Provider | None) -> None:
        model, effort = _start_values(cli_type, provider, params, key)
        options.append({
            "id": key, "label": label, "model_options": [item.id for item in models], "reasoning_efforts": efforts,
            "default_model": model, "default_reasoning_effort": effort,
        })
        rich[key] = [
            {"id": item.id, "label": item.name or item.id, "reasoning_efforts": model_efforts.get(key, {}).get(item.id, efforts)}
            for item in models
        ]

    if not default.provider_id:
        add(FOLLOW, default.label or "当前配置", follow_models, official_efforts, None)
    add(OFFICIAL, AGENTS[agent_id].account, own_catalog, official_shared_efforts, None)
    for provider in linked:
        model_efforts[provider.id] = {
            model.id: _efforts_of(provider, model, agent_id, official_efforts) for model in provider.models
        }
        shared = [
            effort for effort in official_efforts
            if any(effort in efforts for efforts in model_efforts[provider.id].values())
        ] or list(_COMMON_EFFORTS)
        add(provider.id, provider.name, list(provider.models), shared, provider)

    selected = choice or default.provider_id or FOLLOW
    problem = None
    model: str | None = str(params.get("model") or "").strip() or None
    effort: str | None = str(params.get(effort_key(agent_id)) or "").strip() or None
    try:
        selection = select(cli_type, params)
    except ProviderError as exc:
        problem = exc.message
        options.append({
            "id": selected, "label": selected, "model_options": [], "reasoning_efforts": [],
            "default_model": None, "default_reasoning_effort": None,
        })
        rich[selected] = []
    else:
        if selection is not None:
            model, effort = selection.model.id or None, selection.effort
    return {
        "provider_options": options,
        "model_options_by_provider": {item["id"]: item["model_options"] for item in options},
        "reasoning_efforts_by_provider": {item["id"]: item["reasoning_efforts"] for item in options},
        "selected_provider": selected,
        "selected_model": model,
        "selected_effort": effort,
        "catalog_status": "ready",
        "catalog_diagnostic": problem,
        "_catalog_provider_ids": [item["id"] for item in options],
        "_model_efforts_by_provider": model_efforts,
        "_default_models_by_provider": {item["id"]: item["default_model"] or "" for item in options},
        "_rich_model_options_by_provider": rich,
    }


def settings_form(cli_type: str, params: Mapping[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The parameters for a form that offers no choice of service, as a launch uses them.

    ``schema`` gets the models and depths of the service in use.
    """
    shown = visible_params(params)
    if cli_type not in MANAGED_CLI_TYPES:
        return shown
    schema.pop("provider", None)
    catalog = provider_catalog(cli_type, params)
    if catalog is not None:
        key, service = effort_key(AGENT_BY_CLI_TYPE[cli_type]), catalog["selected_provider"]
        for name, value, options in (
            ("model", catalog["selected_model"], catalog["model_options_by_provider"][service]),
            (key, catalog["selected_effort"], catalog["reasoning_efforts_by_provider"][service]),
        ):
            shown[name] = value
            if options:
                schema[name]["enum"] = list(options)
    return shown


def _has_services(cli_type: str) -> bool:
    return bool(get_provider_store().snapshot().links(AGENT_BY_CLI_TYPE[cli_type]))


def _remember(cli_type: str, params: MutableMapping[str, Any], service: str) -> None:
    """Keep the model and depth that are about to be replaced; they were chosen for ``service``."""
    effort = params.get(effort_key(AGENT_BY_CLI_TYPE[cli_type]))
    params[PROVIDER_MEMORY_KEY] = {**remembered(params), service: {"model": params.get("model"), "effort": effort}}


def _change_service(cli_type: str, params: MutableMapping[str, Any], provider: Any) -> bool:
    """Point ``params`` to a service; returns whether they got another model and depth for it."""
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    state = get_provider_store().snapshot()
    default = read_default(agent_id, state)
    current = normalize_provider_choice(params.get("provider")) or default.provider_id or FOLLOW
    chosen = normalize_provider_choice(provider) or default.provider_id or FOLLOW
    service = state.providers.get(chosen)
    if chosen not in (FOLLOW, OFFICIAL) and (service is None or not state.is_linked(agent_id, chosen)):
        raise ProviderError("provider_unavailable", f"供应商 {chosen} 不可用", status=409)
    owner = chosen_for(cli_type, params, current, state)
    if owner != chosen:
        start = _start_values(cli_type, service, params, chosen)
        _remember(cli_type, params, owner)
        params["model"], params[effort_key(agent_id)] = start
    # A Bot on the agent's default keeps following it when the default changes.
    params["provider"] = None if chosen in (default.provider_id, FOLLOW) else chosen
    params[PROVIDER_CHOSEN_FOR_KEY] = chosen
    return owner != chosen


def _settle(cli_type: str, params: MutableMapping[str, Any]) -> Selection | None:
    """Store the model and depth that a launch uses now, for the service it uses."""
    selection = select(cli_type, params)
    if selection is not None:
        owner = chosen_for(cli_type, params, selection.service, get_provider_store().snapshot())
        if owner != selection.service:
            _remember(cli_type, params, owner)
            params["model"], params[effort_key(selection.agent_id)] = selection.model.id or None, selection.effort
        params[PROVIDER_CHOSEN_FOR_KEY] = selection.service
    return selection


def require_service(route: str | None) -> None:
    """Refuse an OpenCode service that went with its provider here; a page from before still offers it.

    OpenCode can know one of that name without Orbit, and then its list has it. Whoever calls this
    has just read that list, or calls ``look_up_services`` before.
    """
    adapter = get_adapter("opencode")
    if (
        route in get_provider_store().snapshot().reduced_routes(adapter.id)
        and route not in known_opencode_models(current=True) and route not in adapter.definitions(adapter.read())
    ):
        raise ProviderError("provider_unavailable", f"供应商 {route} 不可用", status=409)


def look_up_services(cli_type: str, folder: str = "") -> None:
    """Get OpenCode's present list, if ``require_service`` can need it, for settings that offer no list.

    This starts OpenCode, so never call it on the event loop.
    """
    if cli_type == "opencode" and get_provider_store().snapshot().reduced_routes(cli_type):
        with contextlib.suppress(ProviderError):
            discover_opencode_catalog(agent_executable(cli_type), folder or str(Path.home()))


def _service_in_name(name: str, route: str | None, *, chosen: bool, typed: bool) -> tuple[str | None, str]:
    """The service and model that an OpenCode name with a slash means, or no service for a full name.

    To OpenCode a name begins with its service, unless the Bot chose one. Some services also have names
    such as ``vendor/model``, so for a name that is ``typed`` now the lists decide, first that of
    ``route``, the service in use. They are unknown after a restart, and a stored name must not
    change with them.
    """
    front = name.partition("/")[0]
    if typed:
        listed, defined, adapter = known_opencode_models(), {}, get_adapter("opencode")
        with contextlib.suppress(ProviderError):
            defined = adapter.definitions(adapter.read())
        for service in filter(None, (route, front)):
            own = defined[service].models if service in defined else ()
            names = {*listed.get(service, ()), *(opencode_name(service, model) for model in own)}
            for wanted in (name, name.removeprefix(f"{service}/"), opencode_name(service, name)):
                if wanted in names:
                    return service, wanted
        if route in listed and front in {*listed, *defined}:
            return None, name
    # OpenCode's own online service has no such names.
    return route if chosen and "opencode" not in (front, route) else None, name


def _with_service(
    cli_type: str, params: Mapping[str, Any], model: str, folder: str | None, *, typed: bool = False,
    noted: Collection[str] = (), listing: str = "",
) -> dict[str, Any]:
    """The service and model that a model alone, stored in a tier or typed now, means to OpenCode or the Harness.

    It is one of the service in use: the Bot's, or the agent's default while the Bot chose nothing.
    OpenCode also takes a name that says its service, such as ``openrouter/vendor/model``. ``noted``
    are the names of the service that a tier's model was picked from, and ``listing`` is the service
    of OpenCode's in whose list the name stands now.
    """
    route = listing or route_in_use(cli_type, params, folder) or None
    if cli_type != "opencode":
        return {"provider": route, "model": model}
    name, _, depth = model.partition("#")
    if listing:
        pass
    elif "/" in name:
        route, name = _service_in_name(name, route, chosen=bool(params.get("provider")), typed=typed)
    else:
        # OpenCode refuses such a name alone, also when its Bot has left the service and nothing names another one.
        route = route or next(filter(None, noted), None)
    selection = normalize_opencode_selection(route, name, depth)
    # A name without a depth leaves the Bot's.
    return {key: value for key, value in selection.items() if value or key != "reasoning_effort"}


# By service and model, with the names that the agent uses.
Depths = Mapping[str, Mapping[str, Sequence[str]]]


def linked_depths(cli_type: str) -> dict[str, dict[str, list[str]]]:
    """The depths that the models of the linked services have by the agent's own configuration."""
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    adapter, linked = get_adapter(agent_id), get_provider_store().snapshot().linked_providers(agent_id)
    try:
        documents = adapter.read() if linked else {}
    except ProviderError:
        return {}
    return {route: adapter.depths(documents, route) for route in map(adapter.route_id, linked)}


def usual_models(cli_type: str) -> dict[str, str]:
    """The models that the linked services start with, by the names that a Bot's settings have."""
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    adapter, linked = get_adapter(agent_id), get_provider_store().snapshot().linked_providers(agent_id)
    return {
        route: adapter.model_name(route, provider.default_model_for(agent_id))
        for route, provider in zip(map(adapter.route_id, linked), linked)
    }


def fit_to_default(cli_type: str, params: MutableMapping[str, Any]) -> bool:
    """Take out what a Harness Bot set without a service when the agent's default lacks it.

    That is a depth, or a model from before the first linked service; OpenCode takes neither alone.
    Returns whether ``params`` changed.
    """
    if cli_type != "deepseek" or normalize_provider_choice(params.get("provider")):
        return False
    adapter, before = get_adapter(cli_type), dict(params)
    with contextlib.suppress(ProviderError):
        documents, state = adapter.read(), get_provider_store().snapshot()
        route, usual = adapter.selected(documents)
        model = params.get("model")
        if model and provider_of_route(cli_type, state, route) and not adapter.may_have(documents, route, model):
            params["model"] = model = None
        depths = adapter.depths_of(documents, route, model or usual)
        if depths is not None and params.get("reasoning_effort") not in depths:
            params["reasoning_effort"] = None
    return params != before


def leave_depth(cli_type: str, params: MutableMapping[str, Any], listed: Depths | None = None) -> None:
    """Take out a depth that came from another model when the one in ``params`` does not have it.

    OpenCode and the Harness refuse such a turn, and without a depth the model uses its own. ``listed``
    are the depths by the agent's own list, which also names the models that no configuration does.
    A depth goes along to a model whose depths nobody knows.
    """
    key, route, name = effort_key(AGENT_BY_CLI_TYPE[cli_type]), params.get("provider"), params.get("model")
    # DeepSeek's own models share a fixed set.
    fixed = {DSH_OFFICIAL_ROUTE: {name: DEEPSEEK_REASONING_EFFORT_OPTIONS}} if cli_type == "deepseek" else {}
    for known in (linked_depths(cli_type), listed or {}, fixed):
        if (depths := known.get(route, {}).get(name)) is not None:
            if params.get(key) not in depths:
                params[key] = None
            return


def _fit_depth(cli_type: str, params: MutableMapping[str, Any], shown: tuple[str, str] | None) -> None:
    """The same for Codex and Claude at a stored service, with the closest depth that the new model has.

    ``shown`` are the model and depth from before the change; a depth that is picked now stays.
    """
    key = effort_key(AGENT_BY_CLI_TYPE[cli_type])
    with contextlib.suppress(ProviderError):
        selection = select(cli_type, params)
        service = selection.provider if selection is not None else None
        if (
            service is not None and service.first_party_agent != selection.agent_id
            and shown is not None and selection.model.id != shown[0] and params.get(key) == shown[1]
        ):
            params[key] = fitting_effort(selection.agent_id, selection.model, shown[1])


def set_cli_param(
    cli_type: str, params: MutableMapping[str, Any], key: str, value: Any, folder: str | None = None,
    listed: Depths | None = None, listing: str = "",
) -> None:
    """Change one parameter; a model or depth is meant for the service that is in use.

    ``listed`` are the depths by the list of OpenCode or the Harness, see ``leave_depth``, and
    ``listing`` is the service of OpenCode's in whose list a model was picked.
    """
    if cli_type in MANAGED_CLI_TYPES:
        if key == "provider":
            _change_service(cli_type, params, value)
            return
        if key in ("model", effort_key(AGENT_BY_CLI_TYPE[cli_type])):
            # When the chosen service is gone there is nothing to compare with.
            with contextlib.suppress(ProviderError):
                _settle(cli_type, params)
        shown = used_model_and_effort(cli_type, params)
        params[key] = value
        if key == "model":
            _fit_depth(cli_type, params, shown)
        return
    if cli_type == "opencode" and key == "provider":
        require_service(value)
    if cli_type in ("opencode", "deepseek") and key == "model" and value:
        before = params.get("provider"), params.get("model")
        named = _with_service(cli_type, params, str(value), folder, typed=True, listing=listing)
        if cli_type == "opencode":
            require_service(named["provider"])
        params.update(named)
        if "reasoning_effort" not in named and before != (params["provider"], params["model"]):
            leave_depth(cli_type, params, listed)
        return
    if cli_type in ("opencode", "deepseek") and key == "model" and _has_services(cli_type):
        # The service came with a model, and nobody can take it back alone over a gateway. The
        # depth has to suit the default now.
        params.update({"provider": None, "model": None})
        used = {**params, **default_by_name(cli_type, params, folder)}
        leave_depth(cli_type, used, listed)
        params["reasoning_effort"] = used["reasoning_effort"]
        fit_to_default(cli_type, params)
        return
    if cli_type == "opencode" and key == "reasoning_effort" and value:
        # OpenCode takes a depth only as a part of the model's name.
        params.update(default_by_name(cli_type, params, folder))
    params[key] = value


def complete_selection(
    cli_type: str, params: Mapping[str, Any], chosen: MutableMapping[str, Any], folder: str | None,
    usual: Mapping[str, str], listed: Depths | None = None,
) -> None:
    """Fill in what a client left open in the service, model and depth ``chosen`` for an OpenCode or Harness Bot.

    ``params`` are the Bot's until now. ``usual`` are the models that services start with, and
    ``listed`` the depths by the agent's own list.
    """
    service, before = chosen["provider"], {name: params.get(name) for name in chosen}
    if cli_type == "opencode":
        require_service(service)
    if chosen["model"] is None and service and (service != before["provider"] or _has_services(cli_type)):
        # The agent would ignore the service, or look there for the model of its own default.
        own = default_by_name(cli_type, {**params, "provider": None, "model": None}, folder)
        chosen["model"] = (own["model"] if own.get("provider") == service else usual.get(service)) or None
    shown = {**before, **default_by_name(cli_type, params, folder)}
    if chosen != shown and chosen["reasoning_effort"] == shown["reasoning_effort"]:
        # With another model a client sends the depth along that it showed; one picked now stays as it is.
        leave_depth(cli_type, chosen, listed)


def apply_selection(
    cli_type: str, params: MutableMapping[str, Any], *, provider: Any, model: Any, effort: Any,
) -> None:
    """Store a Bot's choice in ``params``; an empty model or depth means the usual one there."""
    key = effort_key(AGENT_BY_CLI_TYPE[cli_type])
    shown = used_model_and_effort(cli_type, params)
    changed = _change_service(cli_type, params, provider)
    params["model"] = str(model or "").strip() or (params["model"] if changed else None)
    params[key] = str(effort or "").strip() or (params[key] if changed else None)
    # With another model a client sends the depth along that it showed.
    _fit_depth(cli_type, params, shown)


def apply_tier(
    cli_type: str, params: MutableMapping[str, Any], *, provider: str = "", model: str = "", effort: str = "",
    folder: str | None = None, model_efforts: Mapping[str, Sequence[str]] | None = None,
) -> None:
    """Put a cluster tier's settings over a copy of its Bot's parameters.

    The Bot's own model and depth stay only when the tier runs at the service they are for.
    ``model_efforts`` are the depths that ``model`` had when it was picked for the tier, by service.
    """
    agent_id = AGENT_BY_CLI_TYPE[cli_type]
    key = effort_key(agent_id)
    # A depth of the Bot has to suit the tier's own model, and one of the tier the Bot's model.
    inherited = cli_type in ("opencode", "deepseek") and bool(model) and not effort
    alone = cli_type in ("opencode", "deepseek") and bool(effort) and not model
    # Without a service of its own a tier goes along with its Bot to another one.
    movable = bool(model and effort and model_efforts) and not provider
    if cli_type in MANAGED_CLI_TYPES:
        if provider:
            _change_service(cli_type, params, provider)
        used = None
        with contextlib.suppress(ProviderError):
            # Without its service the launch fails and says so.
            used = _settle(cli_type, params)
        service = used.provider if used is not None else None
        if service is not None and service.first_party_agent != agent_id and bool(model) != bool(effort):
            # One of the two is the Bot's and has to suit the other.
            effort = fitting_effort(agent_id, service.model(model) or used.model, effort or used.effort) or ""
        if model and not provider:
            # Nobody noted for which service the tier's model was chosen, so its name has to tell.
            params.update({PROVIDER_CHOSEN_FOR_KEY: None, PROVIDER_MEMORY_KEY: {}})
    elif provider:
        usual = usual_models(cli_type)
        if provider in usual and params.get("provider") != provider:
            params["model"], params[key] = usual[provider] or None, None
        params["provider"] = provider
    elif cli_type in ("opencode", "deepseek") and model:
        named = _with_service(cli_type, params, model, folder, noted=model_efforts or ())
        params.update(named)
        model, inherited = "", inherited and key not in named
    elif cli_type == "opencode" and effort:
        params.update(default_by_name(cli_type, params, folder))
    if model:
        params["model"] = model
    if effort:
        params[key] = effort
    if alone:
        used = {**params, **default_by_name(cli_type, params, folder), key: effort}
        leave_depth(cli_type, used)
        params[key] = used[key]
    elif inherited:
        noted = (model_efforts or {}).get(params["provider"] or "")
        leave_depth(cli_type, params, {params["provider"]: {params["model"]: noted}})
    elif movable and (params["provider"] or "") not in model_efforts:
        leave_depth(cli_type, params)


def service_of_tier(
    cli_type: str, params: Mapping[str, Any], *, provider: str, model: str, folder: str | None = None,
    noted: Collection[str] = (),
) -> str | None:
    """The service that a cluster tier sets with its own ``provider`` or ``model``, over its Bot's ``params``.

    A model alone does so only for OpenCode and the Harness, which look for it at the service in use.
    """
    if provider or not model or cli_type in MANAGED_CLI_TYPES:
        return provider
    return _with_service(cli_type, params, model, folder, noted=noted)["provider"]


def runs_at(cli_type: str, params: Mapping[str, Any], route: str, **tier: Any) -> bool:
    """Whether such a tier, see ``service_of_tier``, is at a service."""
    return service_of_tier(cli_type, params, **tier) == route


def names_provider(
    cli_type: str, params: Mapping[str, Any], route: str, *, provider: str, model: str, folder: str | None = None,
    noted: Collection[str] = (),
) -> bool:
    """Whether such a tier names the service itself. OpenCode also takes it in front of the model."""
    if provider or cli_type != "opencode" or not model.startswith(f"{route}/"):
        return provider == route
    return runs_at(cli_type, params, route, provider=provider, model=model, folder=folder, noted=noted)


def used_model_and_effort(cli_type: str, params: Mapping[str, Any]) -> tuple[str, str] | None:
    """What a launch with ``params`` really uses, or ``None`` when they say it themselves."""
    try:
        selection = select(cli_type, params)
    except ProviderError:
        return None
    return (selection.model.id, selection.effort or "") if selection is not None else None


def leave_provider(cli_type: str, params: MutableMapping[str, Any], provider_id: str) -> bool:
    """Take a service that goes away out of a Bot's parameters; it then follows the agent's default."""
    before = dict(params)
    state = get_provider_store().snapshot()
    linked = bool(state.links(AGENT_BY_CLI_TYPE[cli_type]))
    if normalize_provider_choice(params.get("provider")) == provider_id:
        params[PROVIDER_CHOSEN_FOR_KEY] = chosen_for(cli_type, params, provider_id, state)
        params["provider"] = None
    noted = params.get(PROVIDER_CHOSEN_FOR_KEY)
    if noted and (noted == provider_id or not linked):
        with contextlib.suppress(ProviderError):
            _settle(cli_type, params)
    memory = {service: pair for service, pair in remembered(params).items() if service != provider_id}
    for name, value in ((PROVIDER_CHOSEN_FOR_KEY, params.get(PROVIDER_CHOSEN_FOR_KEY)), (PROVIDER_MEMORY_KEY, memory)):
        if linked and value:
            params[name] = value
        else:
            # Without any service the parameters are what they were before the first one.
            params.pop(name, None)
    return params != before


def left_with(cli_type: str, route: str, instead: str, effort: str | None) -> dict[str, Any]:
    """What an OpenCode or Harness choice becomes whose model went: the one ``instead`` of the service, or none."""
    if not instead:
        return dict.fromkeys(("provider", "model", "reasoning_effort"))
    # Nobody chose this model, so a depth stays only when it surely has it.
    known = linked_depths(cli_type).get(route, {}).get(instead, ())
    return {"provider": route, "model": instead, "reasoning_effort": effort if effort in known else None}


def leave_service(
    cli_types: Sequence[str], config: CliParamsConfig, route: str, models: Collection[str] = (), *,
    service_stays: bool = False, instead: str = "",
) -> bool:
    """Take a service that goes away out of stored parameters; returns whether they changed.

    With ``service_stays`` only ``models`` go, and ``instead`` is the one that takes their place.
    The agent can have another default by now, which has to suit whoever names no service.
    """
    changed = False
    for cli_type in cli_types:
        params = config.get_params(cli_type)
        if cli_type in MANAGED_CLI_TYPES:
            changed = leave_provider(cli_type, params, route) or changed
        elif params.get("provider") == route and (not service_stays or params.get("model") in models):
            params.update(left_with(cli_type, route, instead, params.get("reasoning_effort")))
            changed = True
        else:
            changed = fit_to_default(cli_type, params) or changed
    return changed


def leave_lost_services(config: CliParamsConfig) -> bool:
    """Take Codex and Claude services that do not exist any more out of loaded settings.

    For settings whose form has no field for the service, so nobody could choose another one there.
    """
    changed = False
    for cli_type in sorted(MANAGED_CLI_TYPES):
        params = config.get_params(cli_type)
        service = normalize_provider_choice(params.get("provider"))
        if service and service != OFFICIAL:
            with contextlib.suppress(ProviderError):
                if not get_provider_store().snapshot().is_linked(AGENT_BY_CLI_TYPE[cli_type], service):
                    changed = leave_provider(cli_type, params, service) or changed
    return changed
