"""Encrypted storage of third-party services and of who uses them.

``providers.json`` holds no readable key: keys, and the values that were replaced in an
agent's own configuration, are encrypted with a key file next to it. Clients only ever get
the last characters of a key.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import os
import re
import tempfile
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from cryptography.fernet import Fernet, InvalidToken

from bot.runtime_paths import get_agent_providers_dir

from .catalog import (
    AGENTS,
    CLAUDE_ROLES,
    OFFICIAL,
    PRESETS,
    PROTOCOLS,
    ProviderModel,
    ProviderPreset,
    newest_of_family,
    protocol_for_agent,
    suggest_model,
)


_Result = TypeVar("_Result")

SCHEMA = "agent_providers_v1"
MAX_PROVIDERS = 64
MAX_MODELS = 400

# Names an agent or Orbit already uses for something else.
RESERVED_PROVIDER_IDS = frozenset({
    OFFICIAL, "default", "none", "auto", "custom", "agents", "check",
    "openai", "ollama", "lmstudio", "oss", "amazon-bedrock", "anthropic",
    "opencode", "deepseek-official", "deepseek-account",
})
_API_KEY_RE = re.compile(r"[A-Za-z0-9._\-:+/=~|@]{1,1024}")
_MODEL_ID_RE = re.compile(r"[^\s\x00-\x1f\x7f\"'\\]{1,200}")
_EFFORT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class ProviderError(ValueError):
    """A provider request that cannot be carried out; ``code`` is stable for clients."""

    def __init__(self, code: str, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    preset: str = ""
    endpoints: Mapping[str, str] = field(default_factory=dict)
    models: tuple[ProviderModel, ...] = ()
    # agent id -> the model chosen for it here; an agent without one gets a suggestion.
    agent_models: Mapping[str, str] = field(default_factory=dict)
    key_enc: str = ""
    key_hint: str = ""
    created_at: str = ""
    updated_at: str = ""

    @property
    def preset_info(self) -> ProviderPreset | None:
        return PRESETS.get(self.preset)

    @property
    def first_party_agent(self) -> str:
        preset = self.preset_info
        return preset.first_party_agent if preset is not None else ""

    def model(self, model_id: str | None) -> ProviderModel | None:
        return next((item for item in self.models if item.id == model_id), None)

    def protocol_for(self, agent_id: str) -> str:
        return protocol_for_agent(agent_id, self.endpoints, self.preset)

    def endpoint_for(self, agent_id: str) -> str:
        return str(self.endpoints.get(self.protocol_for(agent_id)) or "")

    def supports(self, agent_id: str) -> bool:
        return bool(self.protocol_for(agent_id))

    def default_model_for(self, agent_id: str) -> str:
        """The model used when nothing else was chosen for this agent."""
        chosen = self.agent_models.get(agent_id, "")
        if chosen and self.model(chosen) is not None:
            return chosen
        return suggest_model(agent_id, self.models, self.preset)

    def claude_role_models(self, main_model: str) -> dict[str, str]:
        """Claude Code asks for models by role; every role must name one the service has."""
        preset = self.preset_info
        roles = preset.claude_roles if preset is not None else {}
        result = {}
        for role in CLAUDE_ROLES:
            candidate = roles.get(role, "")
            if not candidate and "claude-" in main_model:
                candidate = newest_of_family(self.models, re.compile(rf"claude-(?:[\d.-]+-)?{role}\b"))
            result[role] = candidate if candidate and self.model(candidate) is not None else main_model
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "preset": self.preset,
            "endpoints": dict(self.endpoints),
            "models": [model_to_dict(model) for model in self.models],
            "agent_models": dict(self.agent_models),
            "key_enc": self.key_enc,
            "key_hint": self.key_hint,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Provider":
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or data.get("id") or ""),
            preset=str(data.get("preset") or ""),
            endpoints={
                protocol: str(url) for protocol, url in dict(data.get("endpoints") or {}).items()
                if protocol in PROTOCOLS and url
            },
            models=tuple(model_from_dict(item) for item in data.get("models") or () if isinstance(item, Mapping)),
            agent_models={
                agent_id: str(name) for agent_id, name in dict(data.get("agent_models") or {}).items()
                if agent_id in AGENTS and name
            },
            key_enc=str(data.get("key_enc") or ""),
            key_hint=str(data.get("key_hint") or ""),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
        )


def model_to_dict(model: ProviderModel) -> dict[str, Any]:
    payload: dict[str, Any] = {"id": model.id}
    if model.name:
        payload["name"] = model.name
    if model.context:
        payload["context"] = model.context
    if model.efforts:
        payload["efforts"] = list(model.efforts)
    return payload


def model_from_dict(data: Mapping[str, Any]) -> ProviderModel:
    context = data.get("context")
    return ProviderModel(
        id=str(data.get("id") or ""),
        name=str(data.get("name") or ""),
        context=context if isinstance(context, int) and not isinstance(context, bool) and context > 0 else None,
        efforts=tuple(str(item) for item in data.get("efforts") or () if str(item).strip()),
    )


@dataclass(frozen=True)
class StoreState:
    revision: int = 0
    providers: Mapping[str, Provider] = field(default_factory=dict)
    # agent id -> {"links": {provider id: {...}}, "default": {...} | None, "reduced": [name there]}
    agents: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def links(self, agent_id: str) -> dict[str, dict[str, Any]]:
        links = (self.agents.get(agent_id) or {}).get("links") or {}
        return {pid: dict(link) for pid, link in links.items() if pid in self.providers}

    def is_linked(self, agent_id: str, provider_id: str) -> bool:
        return provider_id in self.links(agent_id)

    def linked_providers(self, agent_id: str) -> list[Provider]:
        links = self.links(agent_id)
        return [provider for pid, provider in self.providers.items() if pid in links]

    def default_entry(self, agent_id: str) -> dict[str, Any]:
        """What was stored when Orbit last changed the agent's default; empty when it did not."""
        return dict((self.agents.get(agent_id) or {}).get("default") or {})

    def reduced_routes(self, agent_id: str) -> frozenset[str]:
        """The services, by their name there, that Orbit once took out of an agent's configuration, or models of theirs."""
        return frozenset((self.agents.get(agent_id) or {}).get("reduced") or ())


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_api_key(value: Any) -> str:
    """Accept a key the way people paste it: with spaces, quotes or a ``Bearer`` prefix."""
    key = str(value or "").strip().strip("\"'").strip()
    if key[:7].lower() == "bearer ":
        key = key[7:].strip()
    if not key:
        raise ProviderError("provider_key_required", "请填写 API Key")
    if not _API_KEY_RE.fullmatch(key):
        raise ProviderError("provider_key_invalid", "API Key 格式不正确，请检查是否复制完整")
    return key


def key_hint(key: str) -> str:
    return key[-4:] if len(key) >= 12 else ""


def fingerprint(value: Any) -> str:
    """Tells later whether something is still this value, without keeping the value readable."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("ascii")).hexdigest()


def normalize_model_id(value: Any) -> str:
    model_id = str(value or "").strip()
    if not _MODEL_ID_RE.fullmatch(model_id):
        raise ProviderError("provider_model_invalid", f"模型名称无效: {model_id[:80] or '（空）'}")
    return model_id


def normalize_models(values: Any) -> tuple[ProviderModel, ...]:
    models: dict[str, ProviderModel] = {}
    for raw in values or ():
        data = {"id": raw} if isinstance(raw, str) else raw
        if not isinstance(data, Mapping):
            raise ProviderError("provider_model_invalid", "模型列表格式不正确")
        parsed = model_from_dict({**data, "id": normalize_model_id(data.get("id"))})
        efforts = tuple(item for item in parsed.efforts if _EFFORT_RE.fullmatch(item))
        models.setdefault(parsed.id, replace(parsed, name=parsed.name.strip()[:80], efforts=efforts))
    if len(models) > MAX_MODELS:
        raise ProviderError("provider_too_many_models", f"最多保存 {MAX_MODELS} 个模型")
    return tuple(models.values())


def suggest_provider_id(name: str, taken: Any) -> str:
    """Derive a short stable ID from a display name in any language."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").strip().lower()).strip("-")[:24].strip("-") or "provider"
    candidate, index = slug, 2
    while candidate in taken or candidate in RESERVED_PROVIDER_IDS:
        candidate, index = f"{slug}-{index}", index + 1
    return candidate


def write_private_text(path: Path, text: str, *, mode: int = 0o600) -> None:
    """Replace a file atomically without ever exposing it more widely than ``mode``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, mode)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def _store_error(action: str, path: Path, exc: OSError) -> ProviderError:
    return ProviderError("provider_store_unavailable", f"无法{action} {path}：{exc.strerror or exc}", status=500)


class ChangeGuard:
    """Services change one at a time, and never while somebody's choice from a list of them is being saved."""

    def __init__(self) -> None:
        self._lock, self._idle, self._saving = asyncio.Lock(), asyncio.Event(), 0
        self._idle.set()

    @contextlib.asynccontextmanager
    async def changing(self) -> AsyncIterator[None]:
        async with self._lock:
            await self._idle.wait()
            yield

    @contextlib.asynccontextmanager
    async def saving(self) -> AsyncIterator[None]:
        """Several choices can be saved at the same time; not to be nested."""
        async with self._lock:
            self._saving += 1
            self._idle.clear()
        try:
            yield
        finally:
            self._saving -= 1
            if not self._saving:
                self._idle.set()


class ProviderStore:
    """All services of this host in one file, cached by its signature."""

    def __init__(self, root: str | Path | None = None) -> None:
        self._root_override = Path(root) if root is not None else None
        self._lock = threading.RLock()
        self.guard = ChangeGuard()
        self._cached: tuple[Path, tuple[int, int] | None, StoreState] | None = None
        self._fernet_cache: tuple[Path, Fernet] | None = None

    @property
    def root(self) -> Path:
        # Resolved per call so a storage-root change is never served stale.
        return self._root_override or get_agent_providers_dir()

    @property
    def path(self) -> Path:
        return self.root / "providers.json"

    # ---- secrets -------------------------------------------------------------------------

    def _fernet(self) -> Fernet:
        path = self.root / "secret.key"
        with self._lock:
            if self._fernet_cache is not None and self._fernet_cache[0] == path:
                return self._fernet_cache[1]
            try:
                key = path.read_bytes().strip()
            except FileNotFoundError:
                key = self._create_key(path)
            except OSError as exc:
                raise _store_error("读取", path, exc) from exc
            try:
                fernet = Fernet(key)
            except ValueError as exc:
                raise ProviderError(
                    "provider_store_unavailable", f"{path} 已损坏，删除它后需要重新填写各供应商的 API Key", status=500,
                ) from exc
            self._fernet_cache = (path, fernet)
            return fernet

    @staticmethod
    def _create_key(path: Path) -> bytes:
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            key = Fernet.generate_key()
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            except FileExistsError:
                return path.read_bytes().strip()
            with os.fdopen(fd, "wb") as handle:
                handle.write(key)
            return key
        except OSError as exc:
            raise _store_error("写入", path, exc) from exc

    def encrypt(self, text: str) -> str:
        return self._fernet().encrypt(text.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet().decrypt(str(token or "").encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, UnicodeError) as exc:
            raise ProviderError(
                "provider_key_unreadable", "已保存的 API Key 无法读取，请重新填写", status=409,
            ) from exc

    def api_key(self, provider: Provider) -> str:
        return self.decrypt(provider.key_enc)

    # ---- state ---------------------------------------------------------------------------

    def _signature(self) -> tuple[int, int] | None:
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size

    def snapshot(self) -> StoreState:
        """The current state. Cheap enough to call for every launch."""
        path, signature = self.path, self._signature()
        with self._lock:
            if self._cached is not None and self._cached[0] == path and self._cached[1] == signature:
                return self._cached[2]
            state = self._load(path) if signature is not None else StoreState()
            self._cached = (path, signature, state)
            return state

    def _load(self, path: Path) -> StoreState:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderError("provider_store_unavailable", "供应商配置文件无法读取", status=500) from exc
        if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
            raise ProviderError("provider_store_unavailable", "供应商配置文件版本不受支持", status=500)
        providers: dict[str, Provider] = {}
        for raw in payload.get("providers") or ():
            if isinstance(raw, dict):
                provider = Provider.from_dict(raw)
                if provider.id:
                    providers[provider.id] = provider
        agents = {
            agent_id: raw for agent_id, raw in (payload.get("agents") or {}).items()
            if agent_id in AGENTS and isinstance(raw, dict)
        }
        return StoreState(int(payload.get("revision") or 0), providers, agents)

    def update(self, change: Callable[["StoreDraft"], None]) -> StoreState:
        """Apply one change to a private copy and save it as a whole."""
        with self._lock:
            current = self.snapshot()
            draft = StoreDraft(
                providers=dict(current.providers),
                agents={agent_id: deepcopy(dict(raw)) for agent_id, raw in current.agents.items()},
            )
            change(draft)
            if len(draft.providers) > MAX_PROVIDERS:
                raise ProviderError("provider_limit_reached", f"最多添加 {MAX_PROVIDERS} 个供应商")
            state = StoreState(current.revision + 1, draft.providers, draft.agents)
            try:
                write_private_text(self.path, json.dumps({
                    "schema": SCHEMA,
                    "revision": state.revision,
                    "providers": [provider.to_dict() for provider in state.providers.values()],
                    "agents": state.agents,
                }, ensure_ascii=False, indent=2) + "\n")
            except OSError as exc:
                raise _store_error("写入", self.path, exc) from exc
            self._cached = (self.path, self._signature(), state)
            return state


@dataclass
class StoreDraft:
    providers: dict[str, Provider]
    agents: dict[str, dict[str, Any]]

    def agent(self, agent_id: str) -> dict[str, Any]:
        entry = self.agents.setdefault(agent_id, {})
        entry.setdefault("links", {})
        return entry

    def note_reduced(self, agent_id: str, route: str) -> None:
        """Open chats of the agent can still ask for something that it does not know any more."""
        entry = self.agent(agent_id)
        entry["reduced"] = sorted({*(entry.get("reduced") or ()), route})


_store: ProviderStore | None = None
_store_lock = threading.Lock()


def get_provider_store() -> ProviderStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = ProviderStore()
        return _store


def saves_choice(function: Callable[..., Awaitable[_Result]]) -> Callable[..., Awaitable[_Result]]:
    """Keep the services as they are until ``function`` has saved what somebody chose from a list of them."""
    @functools.wraps(function)
    async def guarded(*args: Any, **kwargs: Any) -> _Result:
        async with get_provider_store().guard.saving():
            return await function(*args, **kwargs)

    return guarded


def set_provider_store_for_tests(store: ProviderStore | None) -> None:
    global _store
    with _store_lock:
        _store = store
