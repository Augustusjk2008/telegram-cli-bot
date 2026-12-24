"""The provider side of one chat turn: the service it uses, a Codex thread that service can
continue, and what the result says about the service afterwards.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from bot.opencode_cli import discover_opencode_catalog, opencode_chat_model, opencode_default_model

from .agents import AgentDefault
from .catalog import AGENT_BY_CLI_TYPE, AGENTS, DEFAULT_CONTEXT_WINDOW, MANAGED_CLI_TYPES, OFFICIAL
from .failures import KIND_MODEL, CliFailure
from .handover import history_items, latest_answers, must_move, start_thread
from .health import get_provider_health
from .launch import LaunchProvider, default_by_name, get_adapter, provider_of_route, read_default, resolve_launch
from .store import ProviderError, get_provider_store


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnService:
    agent_id: str
    # A stored service or ``official``; empty for one that Orbit does not manage.
    provider_id: str = ""
    # The name clients choose it by.
    choice: str = ""
    # ``None`` while Orbit manages no service for the agent.
    launch: LaunchProvider | None = None
    # Known for the listed models of a stored service.
    context_window: int | None = None

    @property
    def third_party(self) -> bool:
        """The vendor's prices and model sizes do not apply."""
        return self.launch is not None and self.launch.third_party

    @property
    def uses_account(self) -> bool:
        """Whether the turn may spend the quota of the vendor's own account."""
        return self.launch is None or self.launch.provider_id in ("", OFFICIAL)


def find_turn_service(cli_type: str, params: Mapping[str, Any], folder: str | None = None) -> TurnService:
    """The service of a turn in ``folder``; raises ``ProviderError`` when the chosen one is gone."""
    agent_id = AGENT_BY_CLI_TYPE.get(cli_type, "")
    if not agent_id:
        return TurnService("")
    state = get_provider_store().snapshot()
    if cli_type in MANAGED_CLI_TYPES:
        launch = resolve_launch(cli_type, params)
        provider_id = launch.provider_id if launch is not None else read_default(agent_id, state).provider_id
        return TurnService(agent_id, provider_id, provider_id, launch, launch.context_window if launch is not None else None)
    if not AGENTS[agent_id].protocols:
        return TurnService(agent_id, OFFICIAL, OFFICIAL)
    params = {**params, **default_by_name(cli_type, params, folder)}
    choice = str(params.get("provider") or "").strip()
    if not state.linked_providers(agent_id):
        return TurnService(agent_id, choice=choice)
    default = AgentDefault("") if choice or get_adapter(agent_id).sessions_keep_model else read_default(agent_id, state)
    provider = state.providers.get(provider_of_route(agent_id, state, choice) if choice else default.provider_id)
    if provider is None:
        return TurnService(agent_id, choice=choice)
    adapter, name = get_adapter(agent_id), str(params.get("model") or "").strip() or default.model
    route = choice or adapter.route_id(provider)
    model = next((item for item in provider.models if adapter.model_name(route, item.id) == name), None)
    window = (model.context or DEFAULT_CONTEXT_WINDOW) if model is not None else None
    return TurnService(agent_id, provider.id, route, context_window=window)


@lru_cache(maxsize=1024)
def _default_after_removal(
    executable: str, session_id: str, folder: str, arguments: tuple[str, ...], _revision: int,
) -> tuple[str, str, str | None] | None:
    """The service, model and depth for an open OpenCode chat, or ``None`` when it needs no other.

    Raises ``LookupError`` when OpenCode cannot tell, so that the next turn asks again. So does a
    turn after any change of the services, which has another ``_revision``.
    """
    adapter, reduced = get_adapter("opencode"), get_provider_store().snapshot().reduced_routes("opencode")
    documents = adapter.read()

    def is_there(route: str, model: str) -> bool:
        """Its own service can still show for a moment what has just gone."""
        if route not in reduced:
            return True
        named = (adapter.model_name(route, name) for name in adapter.named_models(documents, route))
        return route in adapter.definitions(documents) and (route in adapter.built_in or model in named)

    current = opencode_chat_model(executable, session_id, folder)
    if current is None:
        raise LookupError(session_id)
    if is_there(*current):
        return None
    named = adapter.workspace_default(folder, arguments)
    if named:
        return named["provider"], named["model"], named["reasoning_effort"]

    def usual_models() -> Iterator[tuple[str, str]]:
        """What a new chat gets, or else the first that OpenCode lists."""
        yield opencode_default_model(executable, folder)
        for item in discover_opencode_catalog(executable, folder)["providers"]:
            yield item["id"], item["default_model"]

    for route, model in usual_models():
        if model and is_there(route, model):
            return route, model, None
    raise LookupError(session_id)


def default_for_open_chat(
    params: Mapping[str, Any], *, session_id: str | None, executable: str, folder: str,
) -> dict[str, Any]:
    """The parameters that let an open OpenCode chat follow the default after its service or model went.

    OpenCode keeps the model that a chat was started with and has no way to forget it. Empty when
    the chat needs nothing; asks OpenCode only while a chat could still have such a model, and
    once for each chat until something changes here.
    """
    state = get_provider_store().snapshot()
    if not session_id or not state.reduced_routes("opencode") or params.get("provider") or params.get("model"):
        return {}
    if default_by_name("opencode", params, folder):
        # The launch names it.
        return {}
    arguments = tuple(str(item) for item in params.get("extra_args") or ())
    try:
        found = _default_after_removal(executable, session_id, folder, arguments, state.revision)
    except (LookupError, ProviderError):
        return {}
    return dict(zip(("provider", "model", "reasoning_effort"), found)) if found else {}


class ConversationReader(Protocol):
    def list_conversation_texts(self, conversation_id: str, *, skip_turn_id: str = "") -> list[dict[str, Any]]: ...

    def get_message_trace(self, message_id: str, *, compact: bool = False) -> dict[str, Any]: ...


def _steps_of(store: ConversationReader, answer: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """What the agent did for an answer, without the answer itself and without its attempts to reach the service."""
    return [
        step for step in store.get_message_trace(str(answer["id"]), compact=True)["trace"]
        if step.get("kind") != "commentary"
        or step.get("raw_type") != "retry" and str(step.get("summary") or "").strip() not in str(answer.get("content") or "")
    ]


def _read_conversation(
    store: ConversationReader, conversation_id: str, skip_turn_id: str,
) -> tuple[list[dict[str, Any]], list[list[Mapping[str, Any]]]]:
    messages = store.list_conversation_texts(conversation_id, skip_turn_id=skip_turn_id)
    return messages, [_steps_of(store, answer) for answer in latest_answers(messages)]


async def move_codex_thread(
    store: ConversationReader, launch: LaunchProvider | None, *, thread_id: str | None, conversation_id: str,
    skip_turn_id: str, executable: str, env: Mapping[str, str], cwd: str, agent_label: str,
) -> str | None:
    """Continue a chat in a thread at the service of ``launch``.

    Returns the new thread, or ``None`` when the chat can keep the one it has.
    ``skip_turn_id`` is the turn that is about to run and sends its own message.
    """
    if not thread_id or not await asyncio.to_thread(must_move, thread_id, launch):
        return None
    messages, steps = await asyncio.to_thread(_read_conversation, store, conversation_id, skip_turn_id)
    items = history_items(messages, steps, launch.context_window if launch is not None else None)
    moved = await start_thread(
        executable=executable, env=env, cwd=cwd, launch=launch, items=items, agent_label=agent_label,
    )
    logger.info("Codex 会话换供应商继续: %s -> %s", thread_id, moved)
    return moved


def note_turn_result(service: TurnService, completion_state: str, failure: CliFailure | None) -> None:
    """Remember what a finished turn says about its service; never fails the turn."""
    if not service.provider_id or (completion_state != "completed" and failure is None):
        return
    if failure is not None and failure.kind == KIND_MODEL:
        # The name was this Bot's choice; the service may work with every other model.
        return
    try:
        get_provider_health().record(service.agent_id, service.provider_id, failure)
    except Exception:
        logger.warning("无法记录供应商状态", exc_info=True)
