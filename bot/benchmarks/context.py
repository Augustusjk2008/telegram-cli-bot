"""Questions with a long text: whether a model can take one, and whether all of it arrived."""

from __future__ import annotations

import json
import re

from bot.agent_providers import launch
from bot.agent_providers.catalog import AGENT_BY_CLI_TYPE, DEFAULT_CONTEXT_WINDOW, describe_model, is_own_model
from bot.agent_providers.store import ProviderError, get_provider_store
from bot.codex_usage.provider import get_root_config_path
from bot.opencode_cli import get_opencode_model_context_window
from bot.web.cli_context_usage import known_claude_context_window

# The tokens that a question of each length takes, with room to think and to answer.
ROOM = {"context_64k": 96_000, "context_200k": 240_000, "context_400k": 460_000}
# From so many characters on, a CLI or a service could shorten a text or replace it by a summary.
LONG_TEXT = 100_000
# What a CLI is told about the window for such a text. The service decides whether it fits.
WINDOW = 1_000_000
# No tokenizer comes near so few. Those of GPT and DeepSeek need 0.36 and 0.37 for the programs.
_LEAST_TOKENS_PER_CHARACTER = 0.28


def least_tokens(text: str) -> int:
    """With fewer input tokens than this, a part of a long text is missing. 0 for a short one, which nobody cuts."""
    return int(len(text) * _LEAST_TOKENS_PER_CHARACTER) if len(text) > LONG_TEXT else 0


def published_window(model: str | None) -> int | None:
    """What the vendor says that its model takes, whoever serves it."""
    name = str(model or "").rsplit("/", 1)[-1]
    return known_claude_context_window(name) if is_own_model("claude", name) else describe_model(name).context


def too_long_for(model: str | None, requirement: str) -> bool:
    """Whether the model itself is too small, so that no service and no CLI could help it."""
    window = published_window(model)
    return requirement in ROOM and window is not None and window < ROOM[requirement]


def _codex_window(model: str) -> int | None:
    """Codex keeps a list of the models that the account can use. Another version may have none, or another one."""
    try:
        listed = json.loads(get_root_config_path(None).with_name("models_cache.json").read_text(encoding="utf-8"))["models"]
        entry = next(item for item in listed if item["slug"] == model)
        return max(size for size in (entry.get("context_window"), entry.get("max_context_window")) if type(size) is int)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None


def _stated(kind: str, provider: str, model: str) -> tuple[int | None, bool]:
    """What the service of the user says about the size of a model, and whether the CLI only knows one from Orbit.

    Orbit assumes a size where nobody states one, and writes it into the settings of the CLI. It says nothing
    about the model.
    """
    agent_id, state = AGENT_BY_CLI_TYPE[kind], get_provider_store().snapshot()
    try:
        adapter = launch.get_adapter(agent_id)
        written = adapter.context_of(adapter.read(), provider, model)
        service = state.providers.get(launch.provider_of_route(agent_id, state, provider))
    except (ProviderError, KeyError):
        return None, False
    if service is None:
        return written, False
    linked = next((item.context for item in service.models if adapter.model_name(provider, item.id) == model), None)
    if not linked and written in (None, DEFAULT_CONTEXT_WINDOW):
        return None, True
    # The user can have changed the size there since, or have set up the service before Orbit.
    return min(size for size in (linked, written) if size), False


def is_assumed(kind: str, provider: str, model: str | None) -> bool:
    return bool(model) and _stated(kind, provider, model)[1]


def window_of(kind: str, provider: str, model: str | None) -> int | None:
    """The tokens that this model takes at this service, or ``None`` while nobody says so."""
    if not model:
        return None
    stated, assumed = _stated(kind, provider, model)
    if stated is None and not assumed:
        if kind == "opencode":
            stated = get_opencode_model_context_window(model, provider)
        elif kind == "codex":
            stated = _codex_window(re.sub(r"\[1m\]$", "", model))
    sizes = [size for size in (stated, published_window(model)) if type(size) is int and size > 0]
    return min(sizes, default=None)
