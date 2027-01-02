"""Discover native Codex models from ``models_cache.json`` or ``codex app-server``."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

from bot import config
from bot.codex_server.client import CodexServerClient, CodexServerError
from bot.codex_usage.provider import OFFICIAL_ACCOUNT_OVERRIDE, get_root_config_path

logger = logging.getLogger(__name__)

_SERVER_CACHE_TTL_SECONDS = 300.0
_SERVER_FAIL_TTL_SECONDS = 30.0
_SERVER_DISCOVERY_TIMEOUT_SECONDS = 8.0
_MAX_MODEL_LIST_PAGES = 5
_MODEL_LIST_PAGE_LIMIT = 200
_MISSING_PRIORITY = 10**9

_cache_lock = threading.Lock()
_file_cache: dict[str, tuple[int, int, tuple[CodexNativeModel, ...]]] = {}
_server_cache: dict[str, tuple[float, tuple[CodexNativeModel, ...]]] = {}


@dataclass(frozen=True)
class CodexNativeModel:
    """Native model entry reported by Codex, with ``efforts`` ordered weakest-first."""

    id: str
    name: str = ""
    context: int | None = None
    efforts: tuple[str, ...] = ()
    default_effort: str = ""
    is_default: bool = False


def _extract_efforts(raw_levels: Any) -> tuple[str, ...]:
    if not isinstance(raw_levels, (list, tuple)):
        return ()
    efforts: list[str] = []
    seen: set[str] = set()
    for entry in raw_levels:
        if isinstance(entry, str):
            effort = entry.strip()
        elif isinstance(entry, Mapping):
            effort = str(entry.get("effort") or entry.get("reasoningEffort") or "").strip()
        else:
            continue
        if effort and effort not in seen:
            seen.add(effort)
            efforts.append(effort)
    return tuple(efforts)


def _extract_context(item: Mapping[str, Any]) -> int | None:
    sizes = [
        size
        for size in (item.get("context_window"), item.get("max_context_window"))
        if type(size) is int and size > 0
    ]
    return max(sizes, default=None)


def _dedupe_models(entries: Sequence[tuple[tuple[int, int, int], CodexNativeModel]]) -> tuple[CodexNativeModel, ...]:
    ordered = sorted(entries, key=lambda pair: pair[0])
    result: list[CodexNativeModel] = []
    seen: set[str] = set()
    for _, model in ordered:
        if model.id in seen:
            continue
        seen.add(model.id)
        result.append(model)
    return tuple(result)


def parse_models_cache(data: Any) -> tuple[CodexNativeModel, ...]:
    """Parse Codex's ``models_cache.json`` payload into visible native models."""
    if not isinstance(data, Mapping):
        return ()
    raw_models = data.get("models")
    if not isinstance(raw_models, list):
        return ()
    entries: list[tuple[tuple[int, int, int], CodexNativeModel]] = []
    for index, item in enumerate(raw_models):
        if not isinstance(item, Mapping):
            continue
        if item.get("hidden") is True:
            continue
        visibility = item.get("visibility")
        if isinstance(visibility, str) and visibility.strip() and visibility.strip().lower() != "list":
            continue
        slug = str(item.get("slug") or item.get("model") or item.get("id") or "").strip()
        if not slug:
            continue
        display_name = str(item.get("display_name") or item.get("displayName") or "").strip()
        name = "" if display_name == slug else display_name
        efforts = _extract_efforts(item.get("supported_reasoning_levels"))
        default_effort = str(item.get("default_reasoning_level") or item.get("defaultReasoningEffort") or "").strip()
        is_default = bool(item.get("is_default") or item.get("isDefault"))
        priority = item.get("priority") if type(item.get("priority")) is int else _MISSING_PRIORITY
        model = CodexNativeModel(
            id=slug,
            name=name,
            context=_extract_context(item),
            efforts=efforts,
            default_effort=default_effort,
            is_default=is_default,
        )
        entries.append(((0 if is_default else 1, priority, index), model))
    return _dedupe_models(entries)


def parse_app_server_models(data: Any) -> tuple[CodexNativeModel, ...]:
    """Parse Codex app-server ``model/list`` response or model list into visible models."""
    if isinstance(data, Mapping):
        raw_models = data.get("data")
    elif isinstance(data, list):
        raw_models = data
    else:
        return ()
    if not isinstance(raw_models, list):
        return ()
    entries: list[tuple[tuple[int, int, int], CodexNativeModel]] = []
    for index, item in enumerate(raw_models):
        if not isinstance(item, Mapping):
            continue
        if item.get("hidden") is True:
            continue
        slug = str(item.get("model") or item.get("id") or "").strip()
        if not slug:
            continue
        display_name = str(item.get("displayName") or item.get("display_name") or "").strip()
        name = "" if display_name == slug else display_name
        efforts = _extract_efforts(item.get("supportedReasoningEfforts"))
        default_effort = str(item.get("defaultReasoningEffort") or "").strip()
        is_default = bool(item.get("isDefault"))
        model = CodexNativeModel(
            id=slug,
            name=name,
            context=_extract_context(item),
            efforts=efforts,
            default_effort=default_effort,
            is_default=is_default,
        )
        entries.append(((0 if is_default else 1, 0, index), model))
    return _dedupe_models(entries)


def read_codex_models_cache(env: Mapping[str, str] | None = None) -> tuple[CodexNativeModel, ...]:
    """Read and cache Codex's local ``models_cache.json`` keyed by ``(mtime_ns, size)``."""
    cache_path = get_root_config_path(env).with_name("models_cache.json")
    cache_key = str(cache_path)
    try:
        stat = cache_path.stat()
    except OSError:
        with _cache_lock:
            _file_cache.pop(cache_key, None)
        return ()
    signature = (stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        cached = _file_cache.get(cache_key)
        if cached is not None and cached[0] == signature[0] and cached[1] == signature[1]:
            return cached[2]
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if not isinstance(payload, dict):
        return ()
    models = parse_models_cache(payload)
    with _cache_lock:
        _file_cache[cache_key] = (signature[0], signature[1], models)
    return models


def is_codex_official_default(env: Mapping[str, str] | None = None) -> bool:
    """Return whether Codex's user-root ``config.toml`` selects OpenAI's official provider."""
    config_path = get_root_config_path(env)
    try:
        raw = config_path.read_bytes()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    try:
        parsed = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    if not isinstance(parsed, Mapping):
        return False
    profile_name = str(parsed.get("profile") or "").strip() if isinstance(parsed.get("profile"), str) else ""
    profiles = parsed.get("profiles")
    active_profile = profiles.get(profile_name) if profile_name and isinstance(profiles, Mapping) else None
    provider = ""
    if isinstance(active_profile, Mapping) and isinstance(active_profile.get("model_provider"), str):
        provider = active_profile["model_provider"].strip()
    if not provider and isinstance(parsed.get("model_provider"), str):
        provider = parsed["model_provider"].strip()
    return not provider or provider == "openai"


def _server_cache_key(env: Mapping[str, str] | None = None) -> str:
    return str(get_root_config_path(env).parent)


def _fresh_server_entry(env: Mapping[str, str] | None = None) -> tuple[CodexNativeModel, ...] | None:
    key = _server_cache_key(env)
    now = time.monotonic()
    with _cache_lock:
        entry = _server_cache.get(key)
        if entry is None:
            return None
        timestamp, models = entry
        ttl = _SERVER_CACHE_TTL_SECONDS if models else _SERVER_FAIL_TTL_SECONDS
        if now - timestamp < ttl:
            return models
        return None


def remember_codex_server_models(
    models: Sequence[CodexNativeModel],
    env: Mapping[str, str] | None = None,
) -> tuple[CodexNativeModel, ...]:
    """Store models discovered from ``codex app-server`` in the in-memory cache."""
    stored = tuple(models)
    with _cache_lock:
        _server_cache[_server_cache_key(env)] = (time.monotonic(), stored)
    return stored


def forget_codex_models_cache() -> None:
    """Clear both the ``models_cache.json`` and app-server model caches."""
    with _cache_lock:
        _file_cache.clear()
        _server_cache.clear()


def cached_codex_native_models(env: Mapping[str, str] | None = None) -> tuple[CodexNativeModel, ...]:
    """Return cached native Codex models without spawning any subprocess."""
    file_models = read_codex_models_cache(env)
    if file_models:
        return file_models
    cached = _fresh_server_entry(env)
    return cached if cached else ()


async def query_codex_server_models(
    client: CodexServerClient,
    env: Mapping[str, str] | None = None,
) -> tuple[CodexNativeModel, ...]:
    """Query ``model/list`` from an open Codex app-server client and cache the result."""
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(_MAX_MODEL_LIST_PAGES):
        params: dict[str, Any] = {"limit": _MODEL_LIST_PAGE_LIMIT}
        if cursor:
            params["cursor"] = cursor
        response = await client.request("model/list", params)
        if isinstance(response, Mapping):
            rows = response.get("data")
            if isinstance(rows, list):
                collected.extend(row for row in rows if isinstance(row, dict))
            next_cursor = response.get("nextCursor")
            cursor = next_cursor.strip() if isinstance(next_cursor, str) and next_cursor.strip() else None
        else:
            cursor = None
        if not cursor:
            break
    models = parse_app_server_models(collected)
    return remember_codex_server_models(models, env)


async def _probe_app_server(resolved: str, cwd: str) -> tuple[CodexNativeModel, ...]:
    from bot.platform import executables

    argv = [
        *executables.build_executable_invocation(resolved),
        "app-server",
        "--stdio",
        "-c",
        OFFICIAL_ACCOUNT_OVERRIDE,
    ]
    client = await CodexServerClient.start(
        argv,
        cwd=cwd,
        env=config.build_cli_environment(),
        timeout=_SERVER_DISCOVERY_TIMEOUT_SECONDS,
    )
    try:
        return await query_codex_server_models(client)
    finally:
        await client.close()


def discover_codex_native_models(
    executable: str | None = None,
    cwd: str | None = None,
    *,
    force: bool = False,
) -> tuple[CodexNativeModel, ...]:
    """Return native Codex models, probing ``codex app-server`` when no cache exists."""
    if not force:
        file_models = read_codex_models_cache()
        if file_models:
            return file_models
        cached = _fresh_server_entry()
        if cached is not None:
            return cached
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        return ()

    from bot.platform import executables

    effective_cwd = str(cwd or "").strip() or str(Path.home())
    resolved = executables.resolve_cli_executable(executable or "codex", effective_cwd)
    if not resolved or not Path(resolved).is_file():
        return ()
    try:
        return asyncio.run(_probe_app_server(resolved, effective_cwd))
    except (OSError, CodexServerError, asyncio.TimeoutError, ValueError, KeyError, TypeError) as exc:
        logger.debug("无法通过 codex app-server 获取模型列表: %s", exc)
        remember_codex_server_models(())
        return ()
