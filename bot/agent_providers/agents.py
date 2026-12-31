"""How each agent stores services in its own configuration.

An adapter reads which service an agent uses by default and describes the edits that add a
service or make it the default. `documents.apply_change` carries them out and can undo them.
"""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from bot.cli_params import DEEPSEEK_REASONING_EFFORT_OPTIONS
from bot.codex_usage.claude_rate_limits import claude_config_dir
from bot.codex_usage.provider import get_root_config_path
from bot.deepseek_cli import resolve_dsh_runtime
from bot.opencode_cli import opencode_name

from .catalog import (
    CLAUDE_ROLES,
    DEFAULT_CONTEXT_WINDOW,
    OFFICIAL,
    PRESETS,
    PROTOCOL_ANTHROPIC,
    PROTOCOL_CHAT,
    PROTOCOL_RESPONSES,
    ProviderModel,
    is_own_model,
    most_output,
)
from .documents import (
    MISSING,
    CodexTomlDocument,
    ConfigDocument,
    DotenvDocument,
    DshPatchDocument,
    Edit,
    JournalEntry,
    JsoncDocument,
    assign,
    before_change,
    lookup,
)
from .store import Provider, ProviderError, StoreState, fingerprint, get_provider_store


Documents = Mapping[str, dict[str, Any]]

# What Codex assumes for a model it does not know, and close to its own models.
CODEX_ASSUMED_CONTEXT_WINDOW = 272_000


@dataclass(frozen=True)
class AgentDefault:
    """The service an agent uses when a Bot or terminal chooses nothing."""

    # ``official``, the ID of a stored service, or empty for one Orbit does not manage.
    provider_id: str
    label: str = ""
    model: str = ""


@dataclass(frozen=True)
class Definition:
    """A service as an agent's own configuration describes it."""

    base_url: str = ""
    models: tuple[str, ...] = ()


def same_address(left: str, right: str) -> bool:
    """Whether two addresses name the same host, port and path."""
    def parts(value: str) -> tuple[str, int | None, str]:
        parsed = urlsplit(value.strip())
        port = parsed.port or {"https": 443, "http": 80}.get(parsed.scheme)
        return (parsed.hostname or "").lower(), port, parsed.path.rstrip("/")

    try:
        return bool(left and right) and parts(left) == parts(right)
    except ValueError:
        return False


def origin(url: str) -> tuple[str, str, int | None] | None:
    """The scheme, host and port that a key was entered for, or ``None`` when this is no address."""
    try:
        parsed = urlsplit(url.strip())
        port = parsed.port or {"https": 443, "http": 80}.get(parsed.scheme)
        return (parsed.scheme, parsed.hostname, port) if parsed.hostname else None
    except ValueError:
        return None


def same_origin(left: str, right: str) -> bool:
    first = origin(left)
    return first is not None and first == origin(right)


def same_host(left: str, right: str) -> bool:
    try:
        first, second = urlsplit(left.strip()).hostname, urlsplit(right.strip()).hostname
    except ValueError:
        return False
    return bool(first) and first == second


def address_label(url: str) -> str:
    try:
        return urlsplit(url.strip()).hostname or ""
    except ValueError:
        return ""


def _table(data: Any) -> dict[str, Any]:
    return data if isinstance(data, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _size(value: Any) -> int | None:
    return value if type(value) is int and value > 0 else None


class AgentAdapter:
    id = ""
    # Services live side by side in the agent's configuration.
    stores_definitions = True
    # A continued session asks for its last model again unless the launch names another one.
    sessions_keep_model = False
    # Services the agent knows by the same name, with models that its configuration need not list.
    built_in: frozenset[str] = frozenset()

    def __init__(self, executable: Callable[[], str]) -> None:
        # Resolves the installed CLI, or raises ``ProviderError``.
        self.executable = executable
        self._documents: dict[tuple[str, str], ConfigDocument] = {}

    def _document(self, name: str, path: Path, build: Callable[[Path], ConfigDocument]) -> ConfigDocument:
        # Kept between calls, so an unchanged file is parsed once.
        key = (name, str(path))
        document = self._documents.get(key)
        if document is None:
            document = self._documents[key] = build(path)
        return document

    def documents(self, provider: Provider | None = None) -> dict[str, ConfigDocument]:
        return {}

    def read(self, provider: Provider | None = None) -> Documents:
        return {name: document.read() for name, document in self.documents(provider).items()}

    def route_id(self, provider: Provider) -> str:
        """The name of a service inside this agent."""
        return provider.id

    def model_name(self, route: str, model: str) -> str:
        """The name of a model as a Bot's settings keep it, beside its service."""
        return model

    def context_of(self, documents: Documents, route: str, model: str) -> int | None:
        """The context size that the agent's own configuration gives a model, by ``model_name``."""
        return None

    def depths(self, documents: Documents, route: str) -> dict[str, list[str]]:
        """The depths that the models of a service have by the agent's own configuration, by ``model_name``.

        A model is missing when only the agent itself can tell.
        """
        return {}

    def named_models(self, documents: Documents, route: str) -> frozenset[str]:
        """The models of a service that the agent would not know without its configuration."""
        return frozenset(self.definitions(documents).get(route, Definition()).models)

    def current_default(
        self, documents: Documents, providers: Sequence[Provider], written: Mapping[str, Any] | None = None,
    ) -> AgentDefault:
        """The service that the configuration names, one of ``providers`` when it is one of them.

        ``written`` is what was stored when Orbit last changed the default.
        """
        return AgentDefault(OFFICIAL)

    def default_now(self, state: StoreState) -> AgentDefault:
        return self.current_default(self.read(), state.linked_providers(self.id), state.default_entry(self.id))

    def keeps_default(self, state: StoreState) -> bool:
        """Whether the agent still uses the service that Orbit made its default."""
        return self.default_now(state).provider_id == state.default_entry(self.id).get("provider")

    def fitting_journal(
        self, documents: Documents, journal: list[JournalEntry], written: Mapping[str, Any],
    ) -> list[JournalEntry]:
        """The journal of a default that the user has left since, without what must not come back alone.

        ``written`` is what was stored with it.
        """
        return journal

    def workspace_default(self, folder: str, arguments: Sequence[str]) -> dict[str, Any]:
        """The ``provider`` and ``model`` of a chat in ``folder`` that names none, as a Bot's settings would.

        Empty when nobody but the agent can tell, and for Codex and Claude Code, whose Bots know
        a service by the name it has in Orbit.
        """
        return {}

    def definitions(self, documents: Documents) -> dict[str, Definition]:
        return {}

    def link_edits(self, documents: Documents, provider: Provider, key: str) -> list[Edit]:
        return []

    def default_edits(self, documents: Documents, provider: Provider, key: str, model: ProviderModel) -> list[Edit]:
        raise ProviderError("agent_provider_unsupported", "该智能体不支持更换供应商")

    def clear_default_edits(self, documents: Documents) -> list[Edit]:
        """Take a service out that the user made the default by hand; an account serves the agent again."""
        return []


# ---- Codex -----------------------------------------------------------------------------------


class CodexAdapter(AgentAdapter):
    id = "codex"

    def documents(self, provider: Provider | None = None) -> dict[str, ConfigDocument]:
        path = get_root_config_path(None)
        return {"config": self._document("config", path, lambda item: CodexTomlDocument(item, self.executable))}

    @staticmethod
    def _active_profile(config: Mapping[str, Any]) -> dict[str, Any]:
        return _table(_table(config.get("profiles")).get(_text(config.get("profile"))))

    def current_default(
        self, documents: Documents, providers: Sequence[Provider], written: Mapping[str, Any] | None = None,
    ) -> AgentDefault:
        config = documents["config"]
        profile = self._active_profile(config)
        route = _text(profile.get("model_provider")) or _text(config.get("model_provider")) or "openai"
        model = _text(profile.get("model")) or _text(config.get("model"))
        if route == "openai":
            return AgentDefault(OFFICIAL, model=model)
        if any(provider.id == route for provider in providers):
            return AgentDefault(route, model=model)
        entry = _table(_table(config.get("model_providers")).get(route))
        return AgentDefault("", _text(entry.get("name")) or route, model)

    def definitions(self, documents: Documents) -> dict[str, Definition]:
        return {
            route: Definition(_text(_table(entry).get("base_url")))
            for route, entry in _table(documents["config"].get("model_providers")).items()
        }

    def link_edits(self, documents: Documents, provider: Provider, key: str) -> list[Edit]:
        root = ("model_providers", provider.id)
        existing = _table(_table(documents["config"].get("model_providers")).get(provider.id))
        if not existing:
            return [Edit("config", root, {
                "name": provider.name,
                "base_url": provider.endpoint_for(self.id),
                "wire_api": "responses",
                "experimental_bearer_token": key,
            }, key_path=("experimental_bearer_token",))]
        # The user's own entry for this service: only its key changes, and its address when the
        # service has moved. Codex would prefer a key from the environment or from a command, so
        # those give way.
        address = provider.endpoint_for(self.id)
        return [
            Edit("config", (*root, "experimental_bearer_token"), key),
            *([] if same_origin(_text(existing.get("base_url")), address) else [Edit("config", (*root, "base_url"), address)]),
            *(Edit("config", (*root, name)) for name in ("env_key", "auth") if name in existing),
        ]

    def _check_profile(self, config: Mapping[str, Any]) -> None:
        if any(name in self._active_profile(config) for name in ("model_provider", "model")):
            raise ProviderError(
                "agent_config_profile", "Codex 的 config.toml 启用了 profile，请先移除 profile 设置", status=409,
            )

    def clear_default_edits(self, documents: Documents) -> list[Edit]:
        config = documents["config"]
        self._check_profile(config)
        if _text(config.get("model_provider")) in ("", "openai"):
            return []
        names, model = ["model_provider"], _text(config.get("model"))
        if model and not is_own_model(self.id, model):
            # The model and its sizes belong to the service that is taken out.
            names += ["model", "model_context_window", "model_auto_compact_token_limit"]
        return [Edit("config", (name,), bound=True) for name in names if name in config]

    def default_edits(self, documents: Documents, provider: Provider, key: str, model: ProviderModel) -> list[Edit]:
        config = documents["config"]
        self._check_profile(config)
        values: dict[str, Any] = {"model_provider": provider.id, "model": model.id}
        if provider.first_party_agent != self.id:
            context = model.context or DEFAULT_CONTEXT_WINDOW
            if context < CODEX_ASSUMED_CONTEXT_WINDOW or "model_context_window" in config:
                # A larger window stays unstated: this setting would apply to every other model too.
                values["model_context_window"] = context
            limit = config.get("model_auto_compact_token_limit")
            if isinstance(limit, int) and limit > context * 9 // 10:
                values["model_auto_compact_token_limit"] = context * 9 // 10
            effort = _text(config.get("model_reasoning_effort"))
            if effort and effort not in (model.efforts or ("low", "medium", "high")):
                values["model_reasoning_effort"] = "high"
        return [Edit("config", (name,), value, bound=True) for name, value in values.items()]


# ---- Claude Code -----------------------------------------------------------------------------

_ANTHROPIC_API = "https://api.anthropic.com"
_CLAUDE_CLOUD_FLAGS = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
_CLAUDE_MODEL_NAMES = (
    "ANTHROPIC_MODEL",
    "ANTHROPIC_SMALL_FAST_MODEL",
    *(f"ANTHROPIC_DEFAULT_{role.upper()}_MODEL" for role in CLAUDE_ROLES),
    "CLAUDE_CODE_SUBAGENT_MODEL",
)
# Everything that decides where Claude Code sends a request and how it sizes it. A launch or
# a default that leaves one of these from another service in place would mix the two.
CLAUDE_PROVIDER_ENV = (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_CUSTOM_HEADERS",
    *_CLAUDE_MODEL_NAMES,
    "CLAUDE_CODE_MAX_CONTEXT_TOKENS",
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW",
    "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS",
    "API_TIMEOUT_MS",
    *_CLAUDE_CLOUD_FLAGS,
)


def claude_environment(provider: Provider, key: str, model: ProviderModel) -> dict[str, str]:
    """The variables that point Claude Code at a service. The key is among them."""
    if provider.first_party_agent == "claude":
        return {"ANTHROPIC_API_KEY": key, "ANTHROPIC_MODEL": model.id}
    context = str(model.context or DEFAULT_CONTEXT_WINDOW)
    preset = provider.preset_info
    return {
        "ANTHROPIC_BASE_URL": provider.endpoint_for("claude"),
        "ANTHROPIC_AUTH_TOKEN": key,
        "ANTHROPIC_MODEL": model.id,
        **{
            f"ANTHROPIC_DEFAULT_{role.upper()}_MODEL": name
            for role, name in provider.claude_role_models(model.id).items()
        },
        # Claude Code assumes a million tokens for a name it does not know.
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS": context,
        "CLAUDE_CODE_AUTO_COMPACT_WINDOW": context,
        # Other services reject beta fields that only Anthropic's API understands.
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        **(dict(preset.claude_env) if preset is not None else {}),
    }


class ClaudeAdapter(AgentAdapter):
    id = "claude"
    # Claude Code knows one service at a time: its settings hold only the default.
    stores_definitions = False

    def documents(self, provider: Provider | None = None) -> dict[str, ConfigDocument]:
        return {"settings": self._document("settings", claude_config_dir(None) / "settings.json", JsoncDocument)}

    @staticmethod
    def settings_env(documents: Documents) -> dict[str, str]:
        env = _table(documents["settings"].get("env"))
        return {str(name): str(value) for name, value in env.items() if value is not None}

    def _address_and_key(self, documents: Documents) -> tuple[str, str]:
        """Where Claude Code sends its requests and with which key; no address for its account.

        The command of a helper stands for the key that it prints.
        """
        env = {name: value.strip() for name, value in self.settings_env(documents).items()}
        address = env.get("ANTHROPIC_BASE_URL", "")
        key = env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_API_KEY") or _text(documents["settings"].get("apiKeyHelper"))
        if not address or same_host(address, _ANTHROPIC_API):
            address = _ANTHROPIC_API if key else ""
        return address, key

    @staticmethod
    def _owner(providers: Sequence[Provider], address: str, key: str, written: Mapping[str, Any]) -> Provider | None:
        """The stored service that the settings are about.

        Several accounts can share an address, so the key tells them apart, and an unknown one is
        the user's own. What Orbit wrote is compared with what it wrote then: the store may have a
        new key, or a new address, that has not reached the settings yet.
        """
        chosen_first = sorted(providers, key=lambda item: item.id != written.get("provider"))
        if chosen_first and chosen_first[0].id == written.get("provider") and same_address(address, _text(written.get("address"))):
            if not key or fingerprint(key) == written.get("key_fingerprint"):
                return chosen_first[0]
        store = get_provider_store()
        for provider in chosen_first if key else ():
            with contextlib.suppress(ProviderError):
                if same_address(provider.endpoints.get(PROTOCOL_ANTHROPIC, ""), address) and store.api_key(provider) == key:
                    return provider
        return None

    def current_default(
        self, documents: Documents, providers: Sequence[Provider], written: Mapping[str, Any] | None = None,
    ) -> AgentDefault:
        env = self.settings_env(documents)
        model = env.get("ANTHROPIC_MODEL", "").strip() or _text(documents["settings"].get("model"))
        if any(env.get(flag, "").strip() not in ("", "0", "false") for flag in _CLAUDE_CLOUD_FLAGS):
            return AgentDefault("", "云平台", model)
        address, key = self._address_and_key(documents)
        if not address:
            return AgentDefault(OFFICIAL, model=model)
        owner = self._owner(providers, address, key, written or {})
        if owner is not None:
            return AgentDefault(owner.id, model=model)
        return AgentDefault("", "Anthropic API Key" if address == _ANTHROPIC_API else address_label(address), model)

    def keeps_default(self, state: StoreState) -> bool:
        written = state.default_entry(self.id)
        address, key = self._address_and_key(self.read())
        if not same_address(address, _text(written.get("address"))):
            return super().keeps_default(state)
        # At the address that Orbit wrote, every key that it knows is still about its services.
        return self._owner(state.linked_providers(self.id), address, key, written) is not None

    def fitting_journal(
        self, documents: Documents, journal: list[JournalEntry], written: Mapping[str, Any],
    ) -> list[JournalEntry]:
        """An address, a key and a model make sense only together, so they come back only to the address they had."""
        if same_address(self._address_and_key(documents)[0], _text(written.get("address"))):
            # With a key of the user's own the settings are the user's as a whole.
            return []
        earlier: dict[str, Any] = {}
        for entry in journal:
            assign(earlier, entry.path, entry.before)
        addresses = [
            self._address_and_key(settings)[0] for settings in ({"settings": earlier}, before_change(documents, journal))
        ]
        if same_address(*addresses) or addresses == ["", ""]:
            return journal
        return [replace(entry, before=MISSING) if entry.before != entry.after else entry for entry in journal]

    def default_edits(self, documents: Documents, provider: Provider, key: str, model: ProviderModel) -> list[Edit]:
        settings, wanted = documents["settings"], claude_environment(provider, key, model)
        return [
            *(Edit("settings", ("env", name), value, bound=True) for name, value in wanted.items()),
            # The user's own values for another service would mix with these, so they go until
            # the default changes back.
            *(edit for edit in self.clear_default_edits(documents) if edit.path[-1] not in wanted),
            # Claude Code stores what somebody picks with ``/model`` here, by the names of this service.
            Edit("settings", ("model",), settings.get("model", MISSING), bound=True),
        ]

    def clear_default_edits(self, documents: Documents) -> list[Edit]:
        present = self.settings_env(documents)
        paths = [("env", name) for name in CLAUDE_PROVIDER_ENV if name in present]
        if "apiKeyHelper" in documents["settings"]:
            paths.append(("apiKeyHelper",))
        return [Edit("settings", path, bound=True) for path in paths]


# ---- OpenCode --------------------------------------------------------------------------------

_OPENCODE_PACKAGES = {
    PROTOCOL_CHAT: "@opencode/ai/providers/openai-compatible",
    PROTOCOL_RESPONSES: "@opencode/ai/providers/openai-compatible-responses",
    PROTOCOL_ANTHROPIC: "@opencode/ai/providers/anthropic-compatible",
}
# These two take the depth of any model by the same setting; the vendors' own packages know their models.
_OPENCODE_GENERAL_PACKAGES = frozenset({_OPENCODE_PACKAGES[PROTOCOL_CHAT], _OPENCODE_PACKAGES[PROTOCOL_RESPONSES]})
_OPENCODE_KEY_DIR = "orbit-keys"
# Written for a model whose own limit Orbit does not know. OpenCode assumes the same without any.
OPENCODE_OUTPUT_TOKENS = 32_000


def opencode_config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(base) if base else Path.home() / ".config") / "opencode"


class _KeyFile(ConfigDocument):
    """A file that holds one API key; OpenCode reads it through a ``{file:…}`` reference."""

    def parse(self, text: str) -> dict[str, Any]:
        return {"key": text.strip()} if text.strip() else {}

    def _change(self, edits: Sequence[Edit], backups: Path) -> None:
        if edits[-1].value is not MISSING:
            super()._change(edits, backups)
            return
        self.path.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            self.path.parent.rmdir()

    def change_text(self, text: str, edits: Sequence[Edit]) -> str:
        return f"{edits[-1].value}\n"


_OPENCODE_FILES = ("opencode.jsonc", "opencode.json")
# A path in a reference counts from the folder of the settings that name it.
_RELATIVE_FILE_RE = re.compile(r"\{file:(?![/~]|[A-Za-z]:)([^{}]+)\}")
_FRONT_MATTER_RE = re.compile(r"\A---\r?\n(.*?)^---", re.DOTALL | re.MULTILINE)
_FRONT_MATTER_MODEL_RE = re.compile(r"""^(model|variant):[ \t]*["']?([^\s"']+)""", re.MULTILINE)


class OpenCodeAdapter(AgentAdapter):
    id = "opencode"
    sessions_keep_model = True
    built_in = frozenset({"deepseek", "openrouter"})

    def documents(self, provider: Provider | None = None) -> dict[str, ConfigDocument]:
        folder = opencode_config_dir()
        documents: dict[str, ConfigDocument] = {
            name: self._document(name, folder / name, JsoncDocument) for name in _OPENCODE_FILES
        }
        if provider is not None:
            documents["key"] = self._document("key", folder / _OPENCODE_KEY_DIR / provider.id, _KeyFile)
        return documents

    @staticmethod
    def _target(path: tuple[str, ...], documents: Documents) -> str:
        """OpenCode merges both files and lets ``.jsonc`` win; edit the file that decides."""
        for name in _OPENCODE_FILES:
            if lookup(documents[name], path) is not MISSING:
                return name
        return "opencode.jsonc" if documents["opencode.jsonc"] else "opencode.json"

    @staticmethod
    def _merged(documents: Documents, key: str) -> Any:
        def merge(first: Any, second: Any) -> Any:
            if isinstance(first, dict) and isinstance(second, dict):
                return {name: merge(first.get(name), second.get(name)) for name in {**first, **second}}
            return first if second is None else second

        return merge(documents["opencode.json"].get(key), documents["opencode.jsonc"].get(key))

    @staticmethod
    def _route_and_model(selected: Any) -> tuple[str, str]:
        if isinstance(selected, dict):
            selected = f"{selected.get('providerID') or ''}/{selected.get('modelID') or selected.get('model') or ''}"
        route, _, model = _text(selected).partition("#")[0].partition("/")
        return route, model

    def current_default(
        self, documents: Documents, providers: Sequence[Provider], written: Mapping[str, Any] | None = None,
    ) -> AgentDefault:
        route, model = self._route_and_model(self._merged(documents, "model"))
        if not route:
            return AgentDefault("")
        if any(provider.id == route for provider in providers):
            return AgentDefault(route, model=model)
        return AgentDefault("", route, model)

    def workspace_default(self, folder: str, arguments: Sequence[str]) -> dict[str, Any]:
        """In OpenCode's own order: the model of the agent that answers comes before the general one.

        For both, the nearest ``.opencode`` folder decides, then the nearest project file, then the
        one that ``OPENCODE_CONFIG`` names, and last the user's own configuration. Only the model
        of an agent can name a depth; OpenCode ignores the one of the general model.
        """
        above = [Path(folder), *Path(folder).parents] if folder else []
        named = os.environ.get("OPENCODE_CONFIG", "").strip()
        with_agents = ("agent", "agents", *_OPENCODE_FILES)
        places = [
            *(item / ".opencode" / name for item in above for name in with_agents),
            *(item / name for item in above for name in _OPENCODE_FILES),
            *([Path(folder, named)] if named else []),
            *(opencode_config_dir() / name for name in with_agents),
        ]
        files = {path: self._document(str(path), path, JsoncDocument).read() for path in places if os.path.isfile(path)}
        agent = next(filter(None, (
            *(after if item == "--agent" else item.partition("--agent=")[2] for item, after in zip(arguments, [*arguments[1:], ""])),
            *(_text(data.get("default_agent")) for data in files.values()),
        )), "build")
        chosen = next((entry for path in places if (entry := self._agent_entry(path, files.get(path), agent)).get("model")), {})
        selected = chosen.get("model") or next(filter(None, (data.get("model") for data in files.values())), "")
        route, model = self._route_and_model(selected)
        if not route or not model or "{" in str(selected) and not isinstance(selected, dict):
            # A name that OpenCode still has to fill in, such as ``{env:MODEL}``, means nothing here.
            return {}
        depth = _text(chosen.get("variant")) or _text(chosen.get("model")).partition("#")[2]
        return {"provider": route, "model": opencode_name(route, model), "reasoning_effort": depth or None}

    @staticmethod
    def _agent_entry(path: Path, settings: Mapping[str, Any] | None, agent: str) -> dict[str, Any]:
        """What a settings file, or a folder of Markdown files, says about an agent and its model."""
        if settings is not None:
            entries = [_table(_table(settings.get(kind)).get(agent)) for kind in ("agent", "agents")]
            return next((entry for entry in entries if entry.get("model")), {})
        try:
            front_matter = _FRONT_MATTER_RE.match((path / f"{agent}.md").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return {}
        return dict(_FRONT_MATTER_MODEL_RE.findall(front_matter.group(1))) if front_matter else {}

    def definitions(self, documents: Documents) -> dict[str, Definition]:
        result = {}
        for route, item in _table(self._merged(documents, "providers")).items():
            entry = _table(item)
            address = _text(_table(entry.get("settings")).get("baseURL"))
            if not address and not entry.get("package") and route in self.built_in:
                # OpenCode knows this service itself and needs neither.
                address = PRESETS[route].endpoints[PROTOCOL_CHAT]
            result[route] = Definition(address, tuple(_table(entry.get("models"))))
        for route, item in _table(self._merged(documents, "provider")).items():
            # The format before OpenCode 2 still works, but an entry of this name in the new one would
            # hide it. Without an address it is no service that Orbit takes over.
            result.setdefault(route, Definition("", tuple(_table(_table(item).get("models")))))
        return result

    def portable_services(self, documents: Documents) -> dict[str, Any]:
        """The settings that define the services, as they have to stand in another folder."""
        kept = {name: self._merged(documents, name) for name in ("providers", "provider", "enabled_providers", "disabled_providers")}
        folder = opencode_config_dir().as_posix()

        def anywhere(value: Any) -> Any:
            if isinstance(value, dict):
                return {name: anywhere(item) for name, item in value.items()}
            if isinstance(value, list):
                return [anywhere(item) for item in value]
            return _RELATIVE_FILE_RE.sub(lambda path: f"{{file:{folder}/{path[1]}}}", value) if isinstance(value, str) else value

        return {name: anywhere(value) for name, value in kept.items() if value}

    def has_service(self, documents: Documents) -> bool:
        """Whether somebody set up a service in these files; OpenCode's own list of accounts leaves it out.

        Only OpenCode knows which services it can use without a key or models in their entry, so
        settings of any kind count.
        """
        return any(
            entry.get(settings) or entry.get(package) and entry.get("models")
            for name, package, settings in (("providers", "package", "settings"), ("provider", "npm", "options"))
            for entry in map(_table, _table(self._merged(documents, name)).values())
        )

    def model_name(self, route: str, model: str) -> str:
        return opencode_name(route, model)

    def named_models(self, documents: Documents, route: str) -> frozenset[str]:
        # OpenCode adds them to those that it knows there anyway.
        return frozenset() if route in self.built_in else super().named_models(documents, route)

    def context_of(self, documents: Documents, route: str, model: str) -> int | None:
        models = _table(_table(_table(self._merged(documents, "providers")).get(route)).get("models"))
        row = next((row for name, row in models.items() if opencode_name(route, name) == model), None)
        return _size(_table(_table(row).get("limit")).get("context"))

    def depths(self, documents: Documents, route: str) -> dict[str, list[str]]:
        entry = _table(_table(self._merged(documents, "providers")).get(route))
        # A list in a model's entry is all the model has; without one OpenCode finds some itself.
        return {
            opencode_name(route, name): [_text(_table(item).get("id")) for item in variants]
            for name, model in _table(entry.get("models")).items()
            if isinstance(variants := _table(model).get("variants"), list)
        }

    def full_answers(self, documents: Documents) -> dict[str, Any]:
        """Settings that let models write all they can where an earlier link had set a lower limit."""
        services = {
            route: {name: {"limit": {"output": most}} for name, model in _table(_table(entry).get("models")).items()
                    if _table(_table(model).get("limit")).get("output") == OPENCODE_OUTPUT_TOKENS
                    and (most := most_output(name) or 0) > OPENCODE_OUTPUT_TOKENS}
            for route, entry in _table(self._merged(documents, "providers")).items()
        }
        return {route: {"models": models} for route, models in services.items() if models}

    def _address(self, provider: Provider, package: str = "") -> str:
        """The address of a service for a package, which can be one of the user's own choice."""
        protocol = PROTOCOL_CHAT
        if "anthropic" in package:
            protocol = PROTOCOL_ANTHROPIC
        elif "responses" in package or package.endswith("/openai"):
            protocol = PROTOCOL_RESPONSES
        if protocol not in provider.endpoints:
            protocol = provider.protocol_for(self.id)
        return provider.endpoints[protocol] + ("/v1" if protocol == PROTOCOL_ANTHROPIC else "")

    @staticmethod
    def _models(models: Sequence[ProviderModel], package: str) -> dict[str, Any]:
        """The models as OpenCode stores them, with their depths where it would offer the usual ones only.

        Each one names the package again. If OpenCode knows a service of the same ID, it keeps the
        package that it knows for a model there, which speaks another protocol to the same address.
        """
        general = package in _OPENCODE_GENERAL_PACKAGES
        return {
            model.id: {
                "name": model.name or model.id,
                **({"package": package} if package else {}),
                "limit": {
                    "context": model.context or DEFAULT_CONTEXT_WINDOW, "output": most_output(model.id) or OPENCODE_OUTPUT_TOKENS,
                },
                **({"variants": [
                    {"id": effort, "settings": {"reasoningEffort": effort}} for effort in model.efforts
                ]} if general and model.efforts else {}),
            }
            for model in models
        }

    def link_edits(self, documents: Documents, provider: Provider, key: str) -> list[Edit]:
        root = ("providers", provider.id)
        target = self._target(root, documents)
        existing = _table(_table(self._merged(documents, "providers")).get(provider.id))
        reference = f"{{file:./{_OPENCODE_KEY_DIR}/{provider.id}}}"
        edits = [Edit("key", ("key",), key)]
        if existing:
            known, package = _table(existing.get("models")), _text(existing.get("package"))
            address = self._address(provider, package)
            edits.append(Edit(target, (*root, "settings", "apiKey"), reference))
            if not same_origin(self.definitions(documents)[provider.id].base_url, address):
                # The service has moved, and the key is only for its new address.
                edits.append(Edit(target, (*root, "settings", "baseURL"), address))
            edits += [
                Edit(target, (*root, "models", model_id), entry)
                for model_id, entry in self._models(provider.models, package).items() if model_id not in known
            ]
            return edits
        definition: dict[str, Any] = {"name": provider.name}
        if provider.first_party_agent == "codex":
            definition["package"] = "@opencode/ai/providers/openai"
        elif provider.id not in self.built_in or provider.preset != provider.id:
            definition["package"] = _OPENCODE_PACKAGES[provider.protocol_for(self.id)]
        package = definition.get("package", "")
        definition["settings"] = {"baseURL": self._address(provider, package), "apiKey": reference}
        definition["models"] = self._models(provider.models, package)
        edits.append(Edit(target, root, definition, key_path=("settings", "apiKey")))
        return edits

    def default_edits(self, documents: Documents, provider: Provider, key: str, model: ProviderModel) -> list[Edit]:
        return [Edit(self._target(("model",), documents), ("model",), f"{provider.id}/{model.id}", bound=True)]

    def clear_default_edits(self, documents: Documents) -> list[Edit]:
        route, _model = self._route_and_model(self._merged(documents, "model"))
        return [
            Edit(name, ("model",), bound=True) for name in ("opencode.json", "opencode.jsonc")
            if route and self._route_and_model(documents[name].get("model"))[0] == route
        ]


# ---- DeepSeek Harness ------------------------------------------------------------------------

DSH_OFFICIAL_ROUTE = "deepseek-official"
_DSH_OFFICIAL_KEY = "DEEPSEEK_API_KEY"
_DSH_APIS = {
    PROTOCOL_CHAT: "openai-completions",
    PROTOCOL_RESPONSES: "openai-responses",
    PROTOCOL_ANTHROPIC: "anthropic-messages",
}
# The Harness recognises these vendors' replies by their address only; behind a gateway, or
# for GLM and Kimi, it has to be told that thinking is returned as ``reasoning_content``.
_DSH_THINKING_COMPAT = {
    "thinkingFormat": "deepseek",
    "requiresReasoningContentOnAssistantMessages": True,
    "maxTokensField": "max_tokens",
    "supportsStore": False,
}
_DSH_THINKING_PRESETS = frozenset({"rnncode", "glm", "kimi"})


def dsh_home() -> Path:
    configured = os.environ.get("DSH_HOME", "").strip()
    return Path(configured).expanduser() if configured else Path.home() / ".dsh"


class DeepSeekAdapter(AgentAdapter):
    id = "deepseek"
    built_in = frozenset({"openrouter"})

    def _runtime(self) -> tuple[str, str]:
        runtime = resolve_dsh_runtime(self.executable())
        if runtime is None:
            raise ProviderError("agent_unsupported", "无法识别当前安装的 DeepSeek Harness", status=409)
        return runtime

    def _patch(self, name: str, path: Path) -> ConfigDocument:
        return self._document(name, path, lambda item: DshPatchDocument(item, self._runtime))

    def documents(self, provider: Provider | None = None) -> dict[str, ConfigDocument]:
        home = dsh_home()
        documents = {"home": self._patch("home", home / "cordis.patch.yml")}
        try:
            profiles = sorted(item for item in (home / "profiles").iterdir() if item.is_dir())
        except OSError:
            profiles = []
        for folder in profiles:
            name = f"profile:{folder.name}"
            documents[name] = self._patch(name, folder / "cordis.patch.yml")
        documents["env"] = self._document("env", home / ".env", DotenvDocument)
        return documents

    @staticmethod
    def _patch_names(documents: Documents) -> list[str]:
        """The patch files to edit.

        The home patch applies to every profile and replaces what a profile sets, so it is
        used only while no profile configures services itself.
        """
        profiles = [name for name in documents if name.startswith("profile:")]
        configured = [name for name in profiles if "llm-pi-ai" in documents[name]]
        if "llm-pi-ai" in documents["home"] or not configured:
            return ["home"]
        return [name for name in profiles if name in configured or name == "profile:headless"]

    def route_id(self, provider: Provider) -> str:
        # A second account of the vendor gets a route of its own.
        return DSH_OFFICIAL_ROUTE if provider.preset == provider.id == "deepseek" else provider.id

    @staticmethod
    def _key_name(provider: Provider) -> str:
        return f"ORBIT_{provider.id.upper().replace('-', '_')}_API_KEY"

    def _effective(self, documents: Documents, entry: str) -> dict[str, Any]:
        for name in ("home", "profile:headless", *documents):
            if name != "env" and entry in documents.get(name, {}):
                return _table(documents[name][entry])
        return {}

    def current_default(
        self, documents: Documents, providers: Sequence[Provider], written: Mapping[str, Any] | None = None,
    ) -> AgentDefault:
        selected = self._effective(documents, "agent-default-model")
        route, model = _text(selected.get("provider")) or DSH_OFFICIAL_ROUTE, _text(selected.get("model"))
        match = next((provider for provider in providers if self.route_id(provider) == route), None)
        if match is not None:
            return AgentDefault(match.id, model=model)
        entry = self.definitions(documents).get(route)
        if route == DSH_OFFICIAL_ROUTE:
            # Without a choice and without a key the Harness has nothing to work with yet.
            return AgentDefault("", "DeepSeek" if selected or entry is not None else "", model)
        return AgentDefault("", route if entry is None else address_label(entry.base_url) or route, model)

    def workspace_default(self, folder: str, arguments: Sequence[str]) -> dict[str, Any]:
        route, model = self.selected(self.read())
        return {"provider": route, "model": model}

    def selected(self, documents: Documents) -> tuple[str, str]:
        """The service and model that the Harness uses by itself.

        Without a word about them it uses DeepSeek itself, and only it knows with which model.
        """
        selected = self._effective(documents, "agent-default-model")
        return _text(selected.get("provider")) or DSH_OFFICIAL_ROUTE, _text(selected.get("model"))

    def _entries(self, documents: Documents) -> dict[str, Any]:
        return _table(self._effective(documents, "llm-pi-ai").get("providers"))

    @staticmethod
    def _rows(entry: Any) -> dict[str, dict[str, Any]]:
        """The models that the entry of a service lists, by ID."""
        rows = _table(entry).get("models")
        return {_text(row.get("id")): row for row in rows if isinstance(row, dict)} if isinstance(rows, list) else {}

    def context_of(self, documents: Documents, route: str, model: str) -> int | None:
        return _size(self._rows(self._entries(documents).get(route)).get(model, {}).get("contextWindow"))

    def depths(self, documents: Documents, route: str) -> dict[str, list[str]]:
        result = {}
        for name, row in self._rows(self._entries(documents).get(route)).items():
            levels = row.get("reasoningEfforts")
            if levels is not None or route not in self.built_in:
                # It refuses every depth that the row of a model does not name.
                result[name] = list(_table(levels))
        return result

    def resized(self, route: str, model: str, context: int) -> dict[str, Any] | None:
        """A patch for a launch that uses only this model, which then has another context size.

        ``None`` for a model that these files do not list.
        """
        services = self._effective(self.read(), "llm-pi-ai")
        entry = _table(_table(services.get("providers")).get(route))
        rows = self._rows(entry)
        if model not in rows:
            return None
        models = [{**row, "contextWindow": context} if name == model else row for name, row in rows.items()]
        # A patch replaces the whole entry of a plugin. This launch needs none of the other services.
        return {"id": "llm-pi-ai", "config": {**services, "providers": {route: {**entry, "models": models}}}}

    def depths_of(self, documents: Documents, route: str, model: str) -> Sequence[str] | None:
        """All depths that the Harness takes for a model, or ``None`` when its files do not tell."""
        return DEEPSEEK_REASONING_EFFORT_OPTIONS if route == DSH_OFFICIAL_ROUTE else self.depths(documents, route).get(model)

    def may_have(self, documents: Documents, route: str, model: str) -> bool:
        """Whether a service can have a model, as far as the files tell."""
        if route == DSH_OFFICIAL_ROUTE:
            return model.startswith("deepseek")
        # Without a list the entry offers every model that the Harness knows at the service.
        names = self.named_models(documents, route)
        return not names or model in names

    def definitions(self, documents: Documents) -> dict[str, Definition]:
        result = {
            route: Definition(_text(_table(entry).get("baseURL")), tuple(self._rows(entry)))
            for route, entry in self._entries(documents).items()
        }
        if DotenvDocument.has_value(documents["env"].get(_DSH_OFFICIAL_KEY)) or os.environ.get(_DSH_OFFICIAL_KEY):
            result[DSH_OFFICIAL_ROUTE] = Definition("https://api.deepseek.com")
        return result

    @staticmethod
    def _row(model: ProviderModel) -> dict[str, Any]:
        return {
            "id": model.id,
            "name": model.name or model.id,
            "contextWindow": model.context or DEFAULT_CONTEXT_WINDOW,
            **({"reasoningEfforts": {effort: effort for effort in model.efforts}} if model.efforts else {}),
        }

    def link_edits(self, documents: Documents, provider: Provider, key: str) -> list[Edit]:
        if self.route_id(provider) == DSH_OFFICIAL_ROUTE:
            return [Edit("env", (_DSH_OFFICIAL_KEY,), f"{_DSH_OFFICIAL_KEY}={key}")]
        root = ("llm-pi-ai", "providers", provider.id)
        key_name = self._key_name(provider)
        edits: list[Edit] = []
        for name in self._patch_names(documents):
            existing = _table(_table(_table(documents[name].get("llm-pi-ai")).get("providers")).get(provider.id))
            address = provider.endpoint_for(self.id)
            if existing:
                # A hand-made entry may be tuned per model. Its key changes, its address when the
                # service has moved, and models that it lacks are added.
                own = next((protocol for protocol, api in _DSH_APIS.items() if api == existing.get("api")), "")
                address = provider.endpoints.get(own) or address
                key_name = _text(existing.get("apiKeyEnv")) or key_name
                if not existing.get("apiKeyEnv"):
                    edits.append(Edit(name, (*root, "apiKeyEnv"), key_name))
                if not same_origin(_text(existing.get("baseURL")), address):
                    edits.append(Edit(name, (*root, "baseURL"), address))
                # Without a list the entry offers every model that the Harness knows at the service.
                if known := self._rows(existing):
                    edits += [
                        Edit(name, (*root, "models", model.id), self._row(model))
                        for model in provider.models if model.id not in known
                    ]
                continue
            protocol = provider.protocol_for(self.id)
            definition: dict[str, Any] = {
                "displayName": provider.name,
                "apiKeyEnv": key_name,
                "api": _DSH_APIS[protocol],
                "baseURL": address,
            }
            if protocol == PROTOCOL_CHAT and provider.preset in _DSH_THINKING_PRESETS:
                definition["compat"] = dict(_DSH_THINKING_COMPAT)
            definition["models"] = [self._row(model) for model in provider.models]
            edits.append(Edit(name, root, definition, key_path=("apiKeyEnv",)))
        edits.append(Edit("env", (key_name,), f"{key_name}={key}"))
        return edits

    def default_edits(self, documents: Documents, provider: Provider, key: str, model: ProviderModel) -> list[Edit]:
        edits: list[Edit] = []
        route = self.route_id(provider)
        depths = self.depths_of(documents, route, model.id) or ()
        for name in self._patch_names(documents):
            current = _table(documents[name].get("agent-default-model"))
            edits.append(Edit(name, ("agent-default-model", "provider"), route, bound=True))
            edits.append(Edit(name, ("agent-default-model", "model"), model.id, bound=True))
            if current.get("reasoningEffort") and current["reasoningEffort"] not in depths:
                edits.append(Edit(name, ("agent-default-model", "reasoningEffort"), bound=True))
        return edits

    def clear_default_edits(self, documents: Documents) -> list[Edit]:
        route = _text(self._effective(documents, "agent-default-model").get("provider"))
        if route in ("", DSH_OFFICIAL_ROUTE):
            return []
        return [
            Edit(name, ("agent-default-model", field), bound=True)
            for name, data in documents.items() if name != "env"
            for field in _table(data.get("agent-default-model"))
            if _text(_table(data.get("agent-default-model")).get("provider")) == route
        ]


class AntigravityAdapter(AgentAdapter):
    """Works with Google's models only, so there is nothing to choose."""

    id = "antigravity"
    stores_definitions = False


ADAPTER_TYPES: Mapping[str, type[AgentAdapter]] = {
    adapter.id: adapter
    for adapter in (ClaudeAdapter, CodexAdapter, OpenCodeAdapter, DeepSeekAdapter, AntigravityAdapter)
}
