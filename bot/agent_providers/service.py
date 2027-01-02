"""Everything the provider page shows and does.

Reading never waits for a CLI: sign-in states and tests run in the background and appear in
the next overview. Changes run one at a time, because several of them edit the same files.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from bot.cluster.config import MODEL_TIER_KEYS, ClusterTierConfig, configured_cluster_tier
from bot.manager import MultiBotManager
from bot.model_pricing import prompt_price
from bot.models import BotProfile

from .accounts import (
    SIGNED_OUT, TERMINAL_SIGN_IN_AGENTS, AccountStatuses, CodexSignIn, SignInTerminal, TerminalSignIn,
    opencode_own_keys,
)
from .agents import AgentDefault, origin, same_origin
from .catalog import (
    AGENT_BY_CLI_TYPE, AGENTS, MANAGED_CLI_TYPES, OFFICIAL, PRESETS, PROTOCOLS, describe_model, is_own_model,
    protocol_for_agent, suggest_model,
)
from .choices import names_provider, runs_at
from .codex_models import forget_codex_models_cache
from .documents import (
    ConfigDocument, JournalEntry, apply_change, before_change, forget_secret, lost_documents, open_journal, seal_journal,
)
from .failures import KIND_MODEL, classify_failure, error_text
from .health import get_provider_health
from .installs import AgentInstalls
from .launch import (
    agent_executable, clear_runtime_files, get_adapter, is_installed, model_for, official_models, provider_of_route,
    set_executable_resolver,
)
from .probe import ServiceOffer, check_service, normalize_address
from .store import (
    Provider, ProviderError, ProviderModel, StoreDraft, StoreState, fingerprint, get_provider_store, key_hint, model_to_dict,
    normalize_api_key, normalize_models, suggest_provider_id, utc_now,
)

if TYPE_CHECKING:
    from bot.web.translation_config import TranslationConfigStore


logger = logging.getLogger(__name__)

TEST_PROMPT = "Reply with the single word OK. Do not use any tools."
TEST_TIMEOUT_SECONDS = 180.0
# How old a sign-in state may be: when the page is opened, and while it stays open.
_FRESH_ACCOUNT_SECONDS = 5.0
_KNOWN_ACCOUNT_SECONDS = 300.0
_MAX_NAME = 40
# A model on the own network often needs no key; the agents still want to send one.
_NO_KEY = "none"


def _cheapest_model(provider: Provider, usual: ProviderModel | None) -> ProviderModel | None:
    """The model of a service with the lowest known price, or ``usual`` when none is known to be cheaper."""
    price = prompt_price(usual.id) if usual is not None else None
    if price is None:
        return usual
    priced = [(prompt_price(model.id), model) for model in provider.models]
    # Prices in another currency cannot be compared.
    cheaper = [(known[1], model) for known, model in priced if known and known[0] == price[0] and known[1] < price[1]]
    return min(cheaper, key=lambda item: item[0])[1] if cheaper else usual


@dataclass
class _AgentView:
    """One agent's own configuration, read once per overview."""

    installed: bool
    default: AgentDefault = field(default_factory=lambda: AgentDefault(""))
    # A service of the user's own that the default chosen here took the place of.
    replaced: AgentDefault | None = None
    problem: str = ""
    # For one that is missing: where it can come from, and how far that is.
    missing: Mapping[str, Any] = field(default_factory=dict)


def _text(body: Mapping[str, Any], name: str) -> str:
    value = body.get(name)
    return value.strip() if isinstance(value, str) else ""


class AgentProviderService:
    def __init__(self, manager: MultiBotManager, translation: Callable[[], TranslationConfigStore] | None = None) -> None:
        self.manager = manager
        # Its CLI settings can name a service, as a Bot does.
        self._translation = translation
        self.store = get_provider_store()
        self.accounts = AccountStatuses()
        self.sign_ins: dict[str, CodexSignIn | TerminalSignIn] = {
            "codex": CodexSignIn(partial(self._account_changed, "codex")),
            **{
                agent_id: TerminalSignIn(agent_id, partial(self._account_changed, agent_id))
                for agent_id in TERMINAL_SIGN_IN_AGENTS
            },
        }
        self.installs = AgentInstalls(self.store.root / "install", self._account_changed)
        self._tests: dict[tuple[str, str], asyncio.Task[None]] = {}
        set_executable_resolver(lambda agent_id: manager._default_cli_path_for_type(AGENTS[agent_id].cli_types[0]))

    async def start(self) -> None:
        await asyncio.to_thread(clear_runtime_files, self.store)
        await asyncio.to_thread(self.installs.clear_leftovers)

    async def aclose(self) -> None:
        await self.installs.aclose()
        for sign_in in self.sign_ins.values():
            await sign_in.cancel()
        await self.accounts.aclose()
        for task in list(self._tests.values()):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def _account_changed(self, agent_id: str) -> None:
        """Somebody signed in, or the agent has only just been installed."""
        if agent_id == "codex":
            forget_codex_models_cache()
        self.accounts.forget(agent_id)
        get_provider_health().forget(OFFICIAL, agent_id)

    # ---- reading -------------------------------------------------------------------------

    def _view(self, agent_id: str, state: StoreState) -> _AgentView:
        # npm has the agent in place a moment before it is known to start.
        if self.installs.is_busy(agent_id) or not is_installed(agent_id):
            return _AgentView(False, missing=self.installs.payload(agent_id))
        adapter = get_adapter(agent_id)
        try:
            default = adapter.default_now(state)
            journal, still_default = self._default_journal(agent_id, state)
            documents = before_change(adapter.read(), journal, still_default=still_default)
        except ProviderError as exc:
            return _AgentView(True, problem=exc.message)
        replaced = None
        if journal and default.provider_id:
            before = adapter.current_default(documents, state.linked_providers(agent_id))
            replaced = before if not before.provider_id and (before.label or before.model) else None
        return _AgentView(True, default, replaced)

    @staticmethod
    def _service_of(cli_type: str, choice: Any, state: StoreState, views: Mapping[str, _AgentView]) -> tuple[str, str]:
        agent_id = AGENT_BY_CLI_TYPE.get(cli_type, "")
        if not agent_id:
            return "", ""
        name = str(choice or "").strip()
        if cli_type not in MANAGED_CLI_TYPES and name:
            # OpenCode and DeepSeek Harness store the name their own configuration uses.
            return agent_id, provider_of_route(agent_id, state, name)
        return agent_id, name or views[agent_id].default.provider_id

    @staticmethod
    def _check_tier(check: Callable[..., bool], profile: BotProfile, selection: ClusterTierConfig, route: str) -> bool:
        """``names_provider`` or ``runs_at`` for a cluster tier and what the agent's configuration calls ``route``."""
        cli_type = selection.cli_type or profile.cli_type
        return check(
            cli_type, profile.cli_params.get_params(cli_type), route,
            provider=selection.provider, model=selection.model, folder=profile.working_dir, noted=selection.model_efforts,
        )

    def _count_bots(self, state: StoreState, views: Mapping[str, _AgentView]) -> Counter[tuple[str, str]]:
        """How many Bots use each service through each agent, their cluster tiers included."""
        counts: Counter[tuple[str, str]] = Counter()
        for profile in (self.manager.main_profile, *self.manager.managed_profiles.values()):
            used = {self._service_of(
                profile.cli_type, profile.cli_params.get_params(profile.cli_type).get("provider"), state, views,
            )}
            if profile.cluster.enabled:
                for tier in MODEL_TIER_KEYS:
                    selection = configured_cluster_tier(profile.cluster, tier)
                    cli_type = selection.cli_type or profile.cli_type
                    named = selection.provider or next(
                        (route for route in state.links("opencode") if self._check_tier(names_provider, profile, selection, route)), "",
                    )
                    if selection.cli_type or named:
                        choice = named or profile.cli_params.get_params(cli_type).get("provider")
                        used.add(self._service_of(cli_type, choice, state, views))
            counts.update(used)
        return counts

    def _agent_payload(
        self, agent_id: str, view: _AgentView, state: StoreState, bots: Counter[tuple[str, str]], fresh: bool,
    ) -> dict[str, Any]:
        info, health = AGENTS[agent_id], get_provider_health()
        payload: dict[str, Any] = {
            "id": agent_id, "name": info.name, "cli_types": list(info.cli_types), "installed": view.installed,
            "account": None, "links": [],
        }
        if view.problem:
            payload["problem"] = view.problem
        if not view.installed:
            return {**payload, **view.missing}
        payload["default"] = {
            "provider": view.default.provider_id, "label": view.default.label, "model": view.default.model,
        }
        if not view.default.provider_id:
            # Neither an account nor a link stands for it, and those carry the numbers.
            payload["default"]["bots"] = bots[(agent_id, "")]
        if view.replaced is not None:
            payload["replaced"] = {"label": view.replaced.label, "model": view.replaced.model}
        if info.account:
            status, pending = self.accounts.get(
                agent_id, max_age=_FRESH_ACCOUNT_SECONDS if fresh else _KNOWN_ACCOUNT_SECONDS,
            )
            payload["account"] = {
                "name": info.account, "status": status.to_payload() if status is not None else None, "pending": pending,
                "health": health.get(agent_id, OFFICIAL), "bots": bots[(agent_id, OFFICIAL)],
                "sign_in": self.sign_ins[agent_id].payload(),
            }
        for provider in state.linked_providers(agent_id):
            payload["links"].append({
                "provider": provider.id,
                # The name chats of this agent know the service by.
                "route": get_adapter(agent_id).route_id(provider),
                "model": provider.default_model_for(agent_id),
                "health": health.get(agent_id, provider.id),
                "testing": (agent_id, provider.id) in self._tests,
                "bots": bots[(agent_id, provider.id)],
            })
        return payload

    @staticmethod
    def _provider_payload(provider: Provider) -> dict[str, Any]:
        agents = [agent_id for agent_id in AGENTS if provider.supports(agent_id)]
        return {
            "id": provider.id, "name": provider.name, "preset": provider.preset, "key_hint": provider.key_hint,
            "host": next((urlsplit(url).netloc for url in provider.endpoints.values()), ""),
            "endpoints": dict(provider.endpoints),
            "models": [model_to_dict(model) for model in provider.models],
            "agents": agents,
            "agent_models": {agent_id: provider.default_model_for(agent_id) for agent_id in agents},
        }

    async def overview(self, *, fresh: bool = False) -> dict[str, Any]:
        state = self.store.snapshot()
        views = await asyncio.to_thread(lambda: {agent_id: self._view(agent_id, state) for agent_id in AGENTS})
        bots = self._count_bots(state, views)
        return {
            "revision": state.revision,
            "agents": [self._agent_payload(agent_id, views[agent_id], state, bots, fresh) for agent_id in AGENTS],
            "providers": [self._provider_payload(provider) for provider in state.providers.values()],
            "presets": [
                {
                    "id": preset.id, "name": preset.name, "key_url": preset.key_url,
                    "host": next((urlsplit(url).netloc for url in preset.endpoints.values()), ""),
                    "agents": [agent_id for agent_id in AGENTS if protocol_for_agent(agent_id, preset.endpoints, preset.id)],
                }
                for preset in PRESETS.values()
            ],
        }

    # ---- services ------------------------------------------------------------------------

    def _provider(self, provider_id: str) -> Provider:
        provider = self.store.snapshot().providers.get(str(provider_id or ""))
        if provider is None:
            raise ProviderError("provider_not_found", "供应商不存在", status=404)
        return provider

    async def check(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Ask a service what it offers, before it is saved or to refresh its models."""
        saved = self._provider(_text(body, "provider")) if _text(body, "provider") else None
        preset_id = saved.preset if saved is not None else _text(body, "preset")
        address = "" if preset_id else _text(body, "address")
        if saved is not None and not preset_id:
            address = normalize_address(address or next(iter(saved.endpoints.values()), ""))
        raw_key = _text(body, "key")
        if raw_key or saved is None and preset_id:
            key = normalize_api_key(raw_key)
        else:
            key = self._saved_key(saved, [address] if address else []) if saved is not None else _NO_KEY
        preset = PRESETS.get(preset_id)
        preferred = official_models(AGENTS[preset.first_party_agent].cli_types[0]) if preset and preset.first_party_agent else ()
        offer = await check_service(key, preset_id=preset_id, address=address, preferred=preferred)
        return self._offer_payload(offer)

    def _saved_key(self, provider: Provider, addresses: Iterable[str]) -> str:
        """The key of a service, for the addresses that it was entered for and no others."""
        key, known = self.store.api_key(provider), {origin(url) for url in provider.endpoints.values()}
        if key != _NO_KEY and any(origin(url) not in known for url in addresses):
            raise ProviderError("provider_key_required", "地址变了，请重新填写 API Key")
        return key

    @staticmethod
    def _offer_payload(offer: ServiceOffer) -> dict[str, Any]:
        chosen = [model for model in offer.models if model.id in offer.selected]
        agents = [agent_id for agent_id in AGENTS if protocol_for_agent(agent_id, offer.endpoints, offer.preset)]
        preset = PRESETS.get(offer.preset)
        return {
            "preset": offer.preset,
            "name": preset.name if preset is not None else next(
                (urlsplit(url).hostname or "" for url in offer.endpoints.values()), "",
            ),
            "endpoints": offer.endpoints,
            "agents": agents,
            "models": [model_to_dict(model) for model in offer.models],
            "selected": list(offer.selected),
            "agent_models": {agent_id: suggest_model(agent_id, chosen, offer.preset) for agent_id in agents},
        }

    @staticmethod
    def _endpoints(value: Any) -> dict[str, str]:
        if not isinstance(value, Mapping):
            raise ProviderError("provider_address_required", "请填写接口地址")
        endpoints = {
            protocol: normalize_address(url) for protocol, url in value.items()
            if protocol in PROTOCOLS and str(url or "").strip()
        }
        if not endpoints:
            raise ProviderError("provider_address_required", "请填写接口地址")
        return endpoints

    @staticmethod
    def _unique_name(name: str, state: StoreState, own_id: str = "") -> str:
        name = " ".join(name.split())[:_MAX_NAME] or "供应商"
        taken = {provider.name for provider in state.providers.values() if provider.id != own_id}
        candidate, index = name, 2
        while candidate in taken:
            candidate, index = f"{name} {index}", index + 1
        return candidate

    @staticmethod
    def _agent_models(value: Any) -> dict[str, str]:
        return {
            agent_id: str(model).strip() for agent_id, model in value.items() if agent_id in AGENTS and str(model or "").strip()
        } if isinstance(value, Mapping) else {}

    @staticmethod
    def _other_services(agent_id: str, endpoints: Mapping[str, str]) -> set[str]:
        """The services of an agent's own configuration that are not at one of these addresses."""
        adapter = get_adapter(agent_id)
        return {
            route for route, definition in adapter.definitions(adapter.read()).items()
            if not any(same_origin(definition.base_url, url) for url in endpoints.values())
        }

    def _taken_ids(self, endpoints: Mapping[str, str], state: StoreState, known: bool) -> set[str]:
        """Names that belong to another service, here or in an agent's own configuration.

        One that Orbit does not know also leaves alone those that an agent has a service or a key for:
        OpenCode would send its own key to the address of this one.
        """
        taken = {*state.providers, *(() if known else opencode_own_keys() or ())}
        for agent_id in AGENTS:
            if not known:
                taken |= get_adapter(agent_id).built_in
            with contextlib.suppress(ProviderError):
                taken |= self._other_services(agent_id, endpoints)
        return taken

    async def create(self, body: Mapping[str, Any]) -> dict[str, Any]:
        preset = PRESETS.get(_text(body, "preset"))
        endpoints = dict(preset.endpoints) if preset is not None else self._endpoints(body.get("endpoints"))
        raw_key = _text(body, "key")
        key = normalize_api_key(raw_key) if raw_key or preset is not None else _NO_KEY
        models = normalize_models(body.get("models"))
        if not models:
            raise ProviderError("provider_model_required", "请至少选择一个模型")
        host = urlsplit(next(iter(endpoints.values()))).hostname or ""
        async with self.store.guard.changing():
            state = self.store.snapshot()
            name = self._unique_name(_text(body, "name") or (preset.name if preset is not None else host), state)
            taken = await asyncio.to_thread(self._taken_ids, endpoints, state, preset is not None)
            label = preset.id if preset is not None else name if any(ch.isascii() and ch.isalpha() for ch in name) else host
            now = utc_now()
            provider = Provider(
                id=suggest_provider_id(label, taken), name=name, preset=preset.id if preset is not None else "",
                endpoints=endpoints, models=models, agent_models=self._agent_models(body.get("agent_models")),
                key_enc=self.store.encrypt(key), key_hint=key_hint(key), created_at=now, updated_at=now,
            )
            self.store.update(lambda draft: draft.providers.__setitem__(provider.id, provider))
            wanted = [agent_id for agent_id in body.get("agents") or () if agent_id in AGENTS and provider.supports(agent_id)]
            problems = await self._link_all(provider, wanted)
        return await self._result(provider, problems)

    async def update(self, provider_id: str, body: Mapping[str, Any]) -> dict[str, Any]:
        async with self.store.guard.changing():
            state = self.store.snapshot()
            current = provider = self._provider(provider_id)
            if "name" in body:
                provider = replace(provider, name=self._unique_name(_text(body, "name") or provider.name, state, provider.id))
            if "endpoints" in body and not provider.preset:
                provider = replace(provider, endpoints=self._endpoints(body["endpoints"]))
            if _text(body, "key"):
                key = normalize_api_key(body["key"])
                provider = replace(provider, key_enc=self.store.encrypt(key), key_hint=key_hint(key))
            elif provider.endpoints != current.endpoints:
                self._saved_key(current, provider.endpoints.values())
            if "models" in body:
                models = normalize_models(body["models"])
                if not models:
                    raise ProviderError("provider_model_required", "请至少选择一个模型")
                provider = replace(provider, models=models)
            if "agent_models" in body:
                provider = replace(provider, agent_models=self._agent_models(body["agent_models"]))
            provider = replace(provider, updated_at=utc_now())
            self.store.update(lambda draft: draft.providers.__setitem__(provider.id, provider))
            changed_access = provider.key_enc != current.key_enc or provider.endpoints != current.endpoints
            if changed_access:
                get_provider_health().forget(provider.id)
            linked = self._linked_agents(provider)
            problems = await self._unlink_all(provider, [agent_id for agent_id in linked if not provider.supports(agent_id)])
            problems |= await self._link_all(
                provider, [agent_id for agent_id in linked if provider.supports(agent_id)], test=changed_access,
            )
            if provider.key_enc != current.key_enc:
                await asyncio.to_thread(self._forget_key, current)
        return await self._result(provider, problems)

    async def set_agents(self, provider_id: str, agent_ids: Any) -> dict[str, Any]:
        """Use a service with exactly these of the installed agents."""
        wanted = [agent_id for agent_id in agent_ids if agent_id in AGENTS] if isinstance(agent_ids, list) else []
        async with self.store.guard.changing():
            provider = self._provider(provider_id)
            linked = self._linked_agents(provider)
            problems = await self._unlink_all(
                provider, [agent_id for agent_id in linked if agent_id not in wanted and is_installed(agent_id)],
            )
            problems |= await self._link_all(
                provider, [agent_id for agent_id in wanted if agent_id not in linked and provider.supports(agent_id)],
            )
        return await self._result(provider, problems)

    async def delete(self, provider_id: str) -> dict[str, Any]:
        """Remove a service. It stays while an agent still has it, and ``problems`` says why."""
        async with self.store.guard.changing():
            provider = self._provider(provider_id)
            problems = await self._unlink_all(provider, self._linked_agents(provider))
            if not self._linked_agents(provider):
                self.store.update(lambda draft: draft.providers.pop(provider.id, None))
                get_provider_health().forget(provider.id)
                await asyncio.to_thread(self._forget_key, provider)
        return await self._result(provider, problems)

    def _forget_key(self, provider: Provider) -> None:
        """Take a key that was replaced or removed out of the files kept beside the store."""
        clear_runtime_files(self.store, provider.id)
        # A key without a hint is a stand-in such as ``none`` and may be part of any text.
        if provider.key_hint:
            with contextlib.suppress(ProviderError, OSError):
                forget_secret(self.store.root / "backups", self.store.api_key(provider))

    async def _result(self, provider: Provider, problems: Mapping[str, str]) -> dict[str, Any]:
        overview = await self.overview()
        return {**overview, "provider": provider.id, "problems": dict(problems)}

    # ---- agents --------------------------------------------------------------------------

    def _backups(self, agent_id: str) -> Path:
        return self.store.root / "backups" / agent_id

    def _linked_agents(self, provider: Provider) -> list[str]:
        state = self.store.snapshot()
        return [agent_id for agent_id in AGENTS if state.is_linked(agent_id, provider.id)]

    def _default_journal(self, agent_id: str, state: StoreState) -> tuple[list[JournalEntry], bool]:
        """What Orbit's last change of the default can take back, and whether the agent still uses that default."""
        adapter, entry = get_adapter(agent_id), state.default_entry(agent_id)
        journal, still_default = open_journal(self.store, entry), adapter.keeps_default(state)
        return journal if still_default else adapter.fitting_journal(adapter.read(), journal, entry), still_default

    def _lost_settings(self, agent_id: str, provider: Provider, state: StoreState) -> str:
        """Says so when what stood in the files before this service cannot come back; the key file was lost then."""
        records = [state.links(agent_id).get(provider.id) or {}]
        if state.default_entry(agent_id).get("provider") == provider.id:
            records.append(state.default_entry(agent_id))
        documents = get_adapter(agent_id).documents(provider)
        files = sorted(str(documents[name].path) for name in lost_documents(self.store, records) if name in documents)
        return f"{'、'.join(files)} 里接入前的设置无法恢复，备份在 {self._backups(agent_id)}" if files else ""

    async def _link_all(self, provider: Provider, agent_ids: list[str], *, test: bool = True) -> dict[str, str]:
        """Write a service into the agents' configuration; one failure does not stop the others."""
        problems = {}
        for agent_id in agent_ids:
            if AGENTS[agent_id].account:
                # Whether somebody is signed in decides about the default below.
                await self.accounts.first(agent_id)
            route = get_adapter(agent_id).route_id(provider)
            tiers = await self._tiers_at(route)
            try:
                gone, lost = await asyncio.to_thread(self._write_link, agent_id, provider)
            except ProviderError as exc:
                logger.warning("无法把供应商写入 %s 的配置: %s", agent_id, exc.message)
                problems[agent_id] = exc.message
                continue
            # A Harness Bot can have a model or a depth without a service, and the default may be another one now.
            unsaved = await self._leave(
                agent_id, route, gone, tiers, service_stays=True, instead=provider.default_model_for(agent_id),
            ) if gone or agent_id == "deepseek" else ""
            if lost or unsaved:
                problems[agent_id] = "；".join(filter(None, (lost, unsaved)))
            if test:
                self._start_test(agent_id, provider)
        return problems

    async def _leave(
        self, agent_id: str, route: str, gone: Collection[str],
        tiers: Mapping[tuple[str, str], tuple[ClusterTierConfig, bool]], *, service_stays: bool, instead: str = "",
    ) -> str:
        """Move everybody who chose a service, or a model of it, that went; see ``leave_agent_provider``.

        Returns what the user should know when a settings file cannot be written.
        """
        cli_types, name = AGENTS[agent_id].cli_types, partial(get_adapter(agent_id).model_name, route)
        gone, instead = {name(model) for model in gone}, name(instead)
        unsaved = await self.manager.leave_agent_provider(
            cli_types, route, gone, tiers, service_stays=service_stays, instead=instead,
        )
        if self._translation is not None:
            settings = None
            try:
                settings = self._translation()
                await asyncio.to_thread(
                    settings.leave_service, cli_types, route, gone, service_stays=service_stays, instead=instead,
                )
            except (OSError, ValueError):
                logger.warning("无法更新翻译设置里的供应商", exc_info=True)
                unsaved += [settings.path] if settings is not None else []
        return f"无法保存 {'、'.join(map(str, unsaved))}，重启后端后请检查其中选择的供应商" if unsaved else ""

    async def _tiers_at(self, route: str) -> dict[tuple[str, str], tuple[ClusterTierConfig, bool]]:
        """The cluster tiers at a service, by Bot and tier, and whether they name it themselves.

        After a change of the service nobody could tell what the name of a model was about.
        """
        return {
            (profile.alias, tier): (selection, self._check_tier(names_provider, profile, selection, route))
            for profile in await self.manager.settled_profiles()
            for tier in MODEL_TIER_KEYS
            if self._check_tier(runs_at, profile, selection := configured_cluster_tier(profile.cluster, tier), route)
        }

    def _write_link(self, agent_id: str, provider: Provider) -> tuple[frozenset[str], str]:
        """Write a service into an agent's configuration.

        Returns the models that the agent does not know there any more, and what the user should
        know about the change.
        """
        adapter, key, state = get_adapter(agent_id), self.store.api_key(provider), self.store.snapshot()
        agent_executable(agent_id)
        lost, route = self._lost_settings(agent_id, provider, state), adapter.route_id(provider)
        # OpenCode prefers its own key to the one that Orbit writes.
        own_key = (opencode_own_keys() or {}).get(route) if agent_id == "opencode" else ""
        if not state.is_linked(agent_id, provider.id):
            # Somebody can have used the name for another service since this one got it.
            way_out = ""
            if own_key and not provider.preset:
                way_out = f"{own_key} "
            elif route in self._other_services(agent_id, provider.endpoints):
                way_out = "将其改名或移除"
            if way_out:
                raise ProviderError(
                    "provider_name_taken", f"{AGENTS[agent_id].name} 里已有另一个 {route}，{way_out}后再接入", status=409,
                )
        named = adapter.named_models(adapter.read(), route)

        def save(journal: list[JournalEntry]) -> None:
            link = seal_journal(self.store, journal)
            self.store.update(lambda draft: draft.agent(agent_id)["links"].__setitem__(provider.id, link))

        apply_change(
            adapter.documents(provider), open_journal(self.store, state.links(agent_id).get(provider.id)),
            lambda documents: adapter.link_edits(documents, provider, key), self._backups(agent_id), save,
        )
        gone = named - adapter.named_models(adapter.read(), route)
        if gone and adapter.sessions_keep_model:
            self.store.update(lambda draft: draft.note_reduced(agent_id, route))
        state = self.store.snapshot()
        default = adapter.default_now(state)
        # Where the model of the default went, the usual one takes its place.
        usual = provider.default_model_for(agent_id) if default.model in gone else ""
        if self._needs_default(agent_id, default):
            self._write_default(agent_id, provider)
        elif default.provider_id == provider.id:
            if state.default_entry(agent_id).get("provider") == provider.id:
                self._write_default(agent_id, provider, usual)
            elif not adapter.stores_definitions:
                # Set by hand with the same key: from now on a new key reaches it, and the model stays.
                self._write_default(agent_id, provider, default.model)
            elif usual:
                self._change_own_default(agent_id, provider, usual)
        return gone, "；".join(filter(None, (lost, own_key and f"仍使用它自己的密钥，{own_key} 后改用这里的")))

    def _needs_default(self, agent_id: str, default: AgentDefault) -> bool:
        """Whether the agent cannot work without Orbit's services: none of its own, or nobody signed in."""
        if AGENTS[agent_id].account:
            status = self.accounts.known(agent_id)
            return default.provider_id == OFFICIAL and status is not None and status.state == SIGNED_OUT
        if default.provider_id or default.label or default.model:
            return False
        if agent_id != "opencode":
            return True
        adapter, state = get_adapter(agent_id), self.store.snapshot()
        documents = adapter.read()
        for link in state.links(agent_id).values():
            documents = before_change(documents, open_journal(self.store, link))
        return not adapter.has_service(documents) and opencode_own_keys() == {}

    def _store_default(self, agent_id: str, entry: Mapping[str, Any], journal: list[JournalEntry]) -> None:
        previous = self.store.snapshot().default_entry(agent_id)
        if previous.get("earlier_lost") or lost_documents(self.store, [previous]):
            # Nobody can say any more what the agent used before the first service.
            entry = {**entry, "earlier_lost": True}
        stored = {**entry, **seal_journal(self.store, journal)} if journal or entry.get("earlier_lost") else None
        self.store.update(lambda draft: draft.agent(agent_id).__setitem__("default", stored))

    def _write_default(self, agent_id: str, provider: Provider | None, model_id: str = "") -> None:
        """Make a service the agent's own default, or return to the agent's account."""
        adapter, state = get_adapter(agent_id), self.store.snapshot()
        previous, used = state.default_entry(agent_id), adapter.default_now(state)
        journal, still_default = self._default_journal(agent_id, state)
        if provider is None:
            edits, entry = adapter.clear_default_edits, {"provider": OFFICIAL}
        else:
            key, usual = self.store.api_key(provider), provider.default_model_for(agent_id)
            if used.provider_id == provider.id and (provider.id, usual) == (previous.get("provider"), previous.get("model")):
                # Nobody chose another model here since, so one that was picked in the agent stays.
                model_id = model_id or used.model
            model = model_for(provider, agent_id, model_id, True)
            edits, entry = partial(adapter.default_edits, provider=provider, key=key, model=model), {
                "provider": provider.id, "model": usual, "address": provider.endpoint_for(agent_id),
                "key_fingerprint": fingerprint(key),
            }
        apply_change(
            adapter.documents(provider), journal, edits, self._backups(agent_id),
            partial(self._store_default, agent_id, entry), still_default=still_default,
        )

    def _change_own_default(self, agent_id: str, provider: Provider, model: str) -> None:
        """Give a default that the user set another model of the service, or without one take it out.

        The one that it names is gone, so nothing is kept to undo this.
        """
        adapter = get_adapter(agent_id)
        edits = adapter.clear_default_edits if not model else partial(
            adapter.default_edits, provider=provider, key="", model=provider.model(model) or describe_model(model),
        )
        apply_change(adapter.documents(), [], edits, self._backups(agent_id), lambda _journal: None)

    def _undo_default(self, agent_id: str, documents: Mapping[str, ConfigDocument] | None = None) -> None:
        """Put back what the agent's configuration named before Orbit changed its default."""
        state = self.store.snapshot()
        try:
            journal, still_default = self._default_journal(agent_id, state)
        except ProviderError:
            journal, still_default = open_journal(self.store, state.default_entry(agent_id)), False
        apply_change(
            get_adapter(agent_id).documents() if documents is None else documents, journal, None,
            self._backups(agent_id), partial(self._store_default, agent_id, {}), still_default=still_default,
        )

    async def _unlink_all(self, provider: Provider, agent_ids: list[str]) -> dict[str, str]:
        """Take a service out of the agents; one failure does not stop the others.

        An agent whose configuration cannot be changed keeps the service. The result says so,
        and what is left for the user to remove.
        """
        problems = {}
        for agent_id in agent_ids:
            test = self._tests.pop((agent_id, provider.id), None)
            if test is not None:
                test.cancel()
            route = get_adapter(agent_id).route_id(provider)
            tiers = await self._tiers_at(route)
            try:
                gone, left = await asyncio.to_thread(self._remove_link, agent_id, provider)
            except ProviderError as exc:
                logger.warning("无法从 %s 的配置移除供应商: %s", agent_id, exc.message)
                problems[agent_id] = exc.message
                continue
            get_provider_health().forget(provider.id, agent_id)
            cli_types = AGENTS[agent_id].cli_types
            # Codex and Claude Bots choose a service that Orbit manages; the others name one of the
            # agent's own configuration, where an entry of the user's can have stayed.
            stays = gone is not None and cli_types[0] not in MANAGED_CLI_TYPES
            if not stays:
                others = {model.id for item in self.store.snapshot().linked_providers(agent_id) for model in item.models}
                gone = {model.id for model in provider.models if model.id not in others and not is_own_model(agent_id, model.id)}
            unsaved = await self._leave(agent_id, route, gone, tiers, service_stays=stays)
            if left or unsaved:
                problems[agent_id] = "；".join(filter(None, (left, unsaved)))
        return problems

    def _remove_link(self, agent_id: str, provider: Provider) -> tuple[frozenset[str] | None, str]:
        """Undo a link.

        Returns the models that went while an entry of the user's for the service stays, ``None``
        without such an entry, and what is left to do by hand.
        """
        adapter, state = get_adapter(agent_id), self.store.snapshot()
        link, default = state.links(agent_id)[provider.id], state.default_entry(agent_id)
        is_default, lost = default.get("provider") == provider.id, self._lost_settings(agent_id, provider, state)
        documents = within_reach = adapter.documents(provider)
        installed = is_installed(agent_id)
        if not installed:
            within_reach = {name: document for name, document in documents.items() if not document.needs_agent}
        named = adapter.named_models(adapter.read(), adapter.route_id(provider)) if installed else frozenset()
        left = self._out_of_reach(documents, within_reach, [link, *([default] if is_default else [])])
        if is_default:
            self._undo_default(agent_id, within_reach)

        def forget(draft: StoreDraft) -> None:
            draft.agent(agent_id)["links"].pop(provider.id, None)
            if adapter.sessions_keep_model:
                draft.note_reduced(agent_id, adapter.route_id(provider))

        apply_change(
            within_reach, open_journal(self.store, link), None, self._backups(agent_id),
            lambda _journal: self.store.update(forget),
        )
        problem = f"{'、'.join(left)} 里还有 {provider.name} 的设置，请手动移除" if left else lost
        if not installed:
            return None, f"未安装 {AGENTS[agent_id].name}，{problem}" if left else lost
        try:
            return self._settle_default(agent_id, provider, bool(left), named), problem
        except ProviderError as exc:
            # The link itself is gone.
            return None, exc.message

    def _out_of_reach(
        self, documents: Mapping[str, ConfigDocument], within_reach: Mapping[str, ConfigDocument],
        changes: list[Mapping[str, Any]],
    ) -> list[str]:
        """The files that keep settings of a service because Orbit cannot undo a change to them."""
        names = {entry.document for change in changes for entry in open_journal(self.store, change)} - set(within_reach)
        return sorted(
            str(document.path) for name, document in documents.items() if name in names and document.signature() is not None
        )

    def _settle_default(
        self, agent_id: str, provider: Provider, left: bool, named: frozenset[str],
    ) -> frozenset[str] | None:
        """Give an agent a working default after a link went that ``named`` these models.

        Returns those that went while an entry of the user's for the service stays, else ``None``.
        """
        adapter = get_adapter(agent_id)
        documents, route = adapter.read(), adapter.route_id(provider)
        # The user's own entry for the same service comes back and keeps working.
        own = adapter.definitions(documents).get(route) if adapter.stores_definitions else None
        gone = None if own is None else named - adapter.named_models(documents, route)
        if adapter.stores_definitions and not left:
            default = adapter.current_default(documents, [provider])
            if default.provider_id == provider.id and (gone is None or default.model in gone):
                # The user named it, and with it the agent would refuse to start or every turn.
                self._change_own_default(agent_id, provider, own.models[0] if own and own.models else "")
        state = self.store.snapshot()
        others, entry = state.linked_providers(agent_id), state.default_entry(agent_id)
        if others and self._needs_default(agent_id, adapter.default_now(state)):
            self._write_default(agent_id, others[0])
        elif entry and not others and not entry.get("journal"):
            # What the configuration says now is where the next service starts from.
            self.store.update(lambda draft: draft.agent(agent_id).__setitem__("default", None))
        return gone

    async def set_default(self, agent_id: str, provider_id: Any) -> dict[str, Any]:
        if agent_id not in AGENTS:
            raise ProviderError("agent_not_found", "未知的智能体", status=404)
        async with self.store.guard.changing():
            if provider_id == "":
                # Back to the service that the user's own configuration names.
                change = partial(self._undo_default, agent_id)
            elif provider_id == OFFICIAL:
                if not AGENTS[agent_id].account:
                    raise ProviderError("provider_unavailable", "该智能体没有官方账号")
                change = partial(self._write_default, agent_id, None)
            else:
                provider = self._provider(provider_id)
                if not self.store.snapshot().is_linked(agent_id, provider.id):
                    raise ProviderError("provider_unavailable", f"{provider.name} 还没有接入该智能体", status=409)
                change = partial(self._write_default, agent_id, provider)
            await asyncio.to_thread(change)
            # Nobody leaves a service, but what a Harness Bot chose without one has to suit the new default.
            unsaved = await self._leave(agent_id, "", (), {}, service_stays=True) if agent_id == "deepseek" else ""
        return {**await self.overview(), "problems": {agent_id: unsaved} if unsaved else {}}

    # ---- tests ---------------------------------------------------------------------------

    async def start_test(self, provider_id: str, agent_id: Any) -> dict[str, Any]:
        provider = self._provider(provider_id)
        if agent_id not in AGENTS or not self.store.snapshot().is_linked(agent_id, provider.id):
            raise ProviderError("provider_unavailable", f"{provider.name} 还没有接入该智能体", status=409)
        self._start_test(agent_id, provider)
        return await self.overview()

    def _start_test(self, agent_id: str, provider: Provider) -> None:
        key = (agent_id, provider.id)
        previous = self._tests.pop(key, None)
        if previous is not None:
            previous.cancel()
        self._tests[key] = asyncio.create_task(self._test(agent_id, provider), name=f"provider-test-{agent_id}-{provider.id}")

    async def _test(self, agent_id: str, provider: Provider) -> None:
        """Send one short question through the real agent and note what came back."""
        health = get_provider_health()
        try:
            succeeded, text = await self._ask_agent(agent_id, provider)
            failure = None if succeeded else classify_failure(text)
            if succeeded or failure is not None:
                health.record(agent_id, provider.id, failure)
            if not succeeded and (failure is None or health.get(agent_id, provider.id) is None):
                health.record_error(agent_id, provider.id, text)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("供应商测试失败 agent=%s: %s", agent_id, exc)
            health.record_error(agent_id, provider.id, str(exc) or exc.__class__.__name__)
        finally:
            if self._tests.get((agent_id, provider.id)) is asyncio.current_task():
                del self._tests[(agent_id, provider.id)]

    async def _ask_agent(self, agent_id: str, provider: Provider) -> tuple[bool, str]:
        """Ask the cheapest model, because the agent's own long prompt is paid for as well."""
        usual = provider.model(provider.default_model_for(agent_id))
        cheapest = _cheapest_model(provider, usual)
        succeeded, text = await self._ask_model(agent_id, provider, cheapest)
        if succeeded or cheapest == usual:
            return succeeded, text
        failure = classify_failure(text)
        if failure is not None and failure.kind != KIND_MODEL:
            return succeeded, text
        # Only this model may be out of order, or not on offer for this agent.
        return await self._ask_model(agent_id, provider, usual)

    async def _ask_model(self, agent_id: str, provider: Provider, model: ProviderModel | None) -> tuple[bool, str]:
        from bot.web.cli_prompt import parse_cli_prompt_output, run_cli_prompt_raw

        cli_type = AGENTS[agent_id].cli_types[0]
        efforts = model.efforts if model is not None else ()
        effort = "low" if not efforts or "low" in efforts else efforts[0]
        adapter = get_adapter(agent_id)
        route = adapter.route_id(provider)
        params: dict[str, Any] = {
            "provider": route, "model": adapter.model_name(route, model.id) if model is not None else None,
        }
        if agent_id == "claude":
            params.update(effort=effort, extra_args=["--no-session-persistence", "--strict-mcp-config"])
        elif agent_id == "codex":
            params.update(reasoning_effort=effort, extra_args=["--ephemeral", "--sandbox", "read-only"])
        # One fixed folder: agents remember every folder they ever ran in.
        folder = self.store.root / "test"
        folder.mkdir(parents=True, exist_ok=True)
        output, returncode = await run_cli_prompt_raw(
            cli_type=cli_type, cli_path=await asyncio.to_thread(agent_executable, agent_id), cli_params={cli_type: params},
            prompt_text=TEST_PROMPT, working_dir=str(folder), timeout_seconds=TEST_TIMEOUT_SECONDS,
            # Claude Code would try a refused key again for minutes.
            extra_env={"CLAUDE_CODE_MAX_RETRIES": "1"},
        )
        if returncode == 0 and parse_cli_prompt_output(output, cli_type).strip() not in ("", "(无输出)"):
            return True, ""
        return False, error_text(output) or "智能体没有返回内容"

    # ---- installing ----------------------------------------------------------------------

    async def start_install(self, agent_id: str, source: Any) -> dict[str, Any]:
        await self.installs.start(agent_id, source)
        return await self.overview()

    async def cancel_install(self, agent_id: str) -> dict[str, Any]:
        await self.installs.cancel(agent_id)
        return await self.overview()

    # ---- sign-in -------------------------------------------------------------------------

    def _sign_in(self, agent_id: str) -> CodexSignIn | TerminalSignIn:
        sign_in = self.sign_ins.get(agent_id)
        if sign_in is None:
            raise ProviderError("agent_sign_in_failed", "该智能体没有官方账号", status=404)
        return sign_in

    async def start_sign_in(self, agent_id: str, terminal: SignInTerminal | None = None) -> dict[str, Any]:
        """Sign an agent in with its vendor; all but Codex need a terminal for it."""
        await self._sign_in(agent_id).start(terminal)
        return await self.overview()

    async def cancel_sign_in(self, agent_id: str) -> dict[str, Any]:
        await self._sign_in(agent_id).cancel()
        return await self.overview()
