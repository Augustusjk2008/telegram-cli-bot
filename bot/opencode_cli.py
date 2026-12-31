"""OpenCode V2 CLI executable discovery, runtime config injection and model catalog."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from bot.platform.executables import build_executable_invocation
from bot.platform.processes import build_hidden_process_kwargs

ORBIT_OPENCODE_MCP_FLAG = "--orbit-opencode-mcp"
ORBIT_OPENCODE_ARCHIVED_FLAG = "--orbit-opencode-archived"
ORBIT_OPENCODE_NO_SNAPSHOTS_FLAG = "--orbit-opencode-no-snapshots"
ORBIT_OPENCODE_NO_SUBAGENTS_FLAG = "--orbit-opencode-no-subagents"

OPENCODE_DEFAULT_EFFORT_OPTIONS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]

_OPENCODE_VERSION_RE = re.compile(r"\b(?:opencode\s+)?v?(\d+)\.(\d+)(?:\.(\d+))?\b", re.IGNORECASE)
_DISALLOWED_USER_FLAGS = frozenset({
    "--format",
    "-s",
    "--session",
    "-c",
    "--continue",
    "-m",
    "--model",
    "--variant",
    "--wizard",
    "-i",
    "--interactive",
})

_VERSION_CACHE_LOCK = threading.Lock()
_VERSION_CACHE: dict[tuple[str, int, int], tuple[int | None, str]] = {}

_CATALOG_CACHE_LOCK = threading.Lock()
_CATALOG_CACHE: dict[tuple[str, str, tuple[tuple[str, int, int], ...]], tuple[float, dict[str, Any]]] = {}
_CATALOG_CACHE_TTL_SECONDS = 60.0
# The background service reads a changed configuration a moment later; a list read before
# that still shows the old one and must not be kept.
_CONFIG_SETTLE_SECONDS = 3.0
# How long to wait before each question about its default, until two answers in a row are the same.
_DEFAULT_MODEL_PAUSES = (0.0, 0.5, 0.5, 0.5, 1.0)
_CATALOG_TIMEOUT_SECONDS = 12.0
_CATALOG_MAX_OUTPUT_BYTES = 6 * 1024 * 1024

_MODEL_META_LOCK = threading.Lock()
# Keyed by "provider/model" and bare "model" -> {"context_window": int, "cost_tiers": list[dict], "reads_images": bool}
_MODEL_META_CACHE: dict[str, dict[str, Any]] = {}


def clear_opencode_caches_for_tests() -> None:
    with _VERSION_CACHE_LOCK:
        _VERSION_CACHE.clear()
    with _CATALOG_CACHE_LOCK:
        _CATALOG_CACHE.clear()
    with _MODEL_META_LOCK:
        _MODEL_META_CACHE.clear()


def known_opencode_models(*, current: bool = False) -> dict[str, set[str]]:
    """The models that OpenCode listed lately, by service, whatever the folder.

    With ``current`` only by the lists that its settings have not changed since.
    """
    known: dict[str, set[str]] = {}
    with _CATALOG_CACHE_LOCK:
        for (executable, folder, settings), (_read_at, catalog) in _CATALOG_CACHE.items():
            if current and settings != _opencode_catalog_fingerprint(executable, folder):
                continue
            for provider, models in catalog["model_options_by_provider"].items():
                known.setdefault(provider, set()).update(model["id"] for model in models)
    return known


def normalize_opencode_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "none":
        return None
    return text


def opencode_name(provider: str, model: str) -> str:
    """The name of a model beside its service, as lists offer it and settings keep it.

    There a name that begins with its service is a full one. Some services put themselves in front of
    their own models, such as OpenRouter in ``openrouter/auto``, so these need their full name.
    """
    return f"{provider}/{model}" if model.startswith(f"{provider}/") else model


def normalize_opencode_selection(
    provider: Any = None,
    model: Any = None,
    reasoning_effort: Any = None,
) -> dict[str, str | None]:
    norm_provider = normalize_opencode_value(provider)
    norm_model = normalize_opencode_value(model)
    norm_effort = normalize_opencode_value(reasoning_effort)

    if norm_model and "#" in norm_model:
        base_model, _, inline_variant = norm_model.partition("#")
        norm_model = normalize_opencode_value(base_model)
        if not norm_effort:
            norm_effort = normalize_opencode_value(inline_variant)

    if norm_model and "/" in norm_model:
        if not norm_provider:
            cand_provider, _, rest_model = norm_model.partition("/")
            if cand_provider.strip() and rest_model.strip():
                norm_provider = cand_provider.strip()
                norm_model = opencode_name(norm_provider, rest_model.strip())
        elif norm_model.startswith(f"{norm_provider}/"):
            stripped = norm_model[len(norm_provider) + 1 :].strip()
            if stripped:
                norm_model = opencode_name(norm_provider, stripped)

    return {
        "provider": norm_provider,
        "model": norm_model,
        "reasoning_effort": norm_effort,
    }


def normalize_opencode_params(params: Mapping[str, Any]) -> dict[str, Any]:
    normalized = dict(params)
    normalized.update(
        normalize_opencode_selection(
            provider=params.get("provider"),
            model=params.get("model"),
            reasoning_effort=params.get("reasoning_effort"),
        )
    )
    return normalized


def format_opencode_model_spec(params: Mapping[str, Any]) -> str | None:
    selection = normalize_opencode_selection(
        provider=params.get("provider"),
        model=params.get("model"),
        reasoning_effort=params.get("reasoning_effort"),
    )
    provider = selection["provider"]
    model = selection["model"]
    effort = selection["reasoning_effort"]
    if not model:
        return None
    spec = f"{provider}/{model}" if (provider and not model.startswith(f"{provider}/")) else model
    if effort:
        spec = f"{spec}#{effort}"
    return spec


def _file_stat_key(path_str: str) -> tuple[str, int, int] | None:
    try:
        st = os.stat(path_str)
    except OSError:
        return None
    return (os.path.abspath(path_str), int(st.st_mtime_ns), int(st.st_size))


def probe_opencode_major_version(resolved_cli: str) -> tuple[int | None, str]:
    """Return (major_version, raw_version_str). major_version is None if unparseable."""
    stat_key = _file_stat_key(resolved_cli)
    if stat_key is not None:
        with _VERSION_CACHE_LOCK:
            cached = _VERSION_CACHE.get(stat_key)
            if cached is not None:
                return cached

    try:
        completed = subprocess.run(
            [*build_executable_invocation(resolved_cli), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3.0,
            **build_hidden_process_kwargs(),
        )
        combined = f"{completed.stdout or ''}\n{completed.stderr or ''}".strip()
    except (OSError, subprocess.SubprocessError):
        return (None, "")

    matched = _OPENCODE_VERSION_RE.search(combined)
    if not matched:
        result: tuple[int | None, str] = (None, "")
    else:
        major = int(matched.group(1))
        minor = matched.group(2)
        patch = matched.group(3)
        ver_str = f"{major}.{minor}" + (f".{patch}" if patch is not None else "")
        result = (major, ver_str)

    if stat_key is not None:
        with _VERSION_CACHE_LOCK:
            _VERSION_CACHE[stat_key] = result
    return result


def is_usable_opencode_v2_candidate(candidate_path: str) -> bool:
    """Reject known V1 (< 2.0) shims so auto-discovery prefers OpenCode V2."""
    if not os.path.isfile(candidate_path):
        return False
    major, _ver = probe_opencode_major_version(candidate_path)
    if major is not None and major < 2:
        return False
    return True


def require_opencode_v2_executable(resolved_cli: str) -> None:
    major, ver = probe_opencode_major_version(resolved_cli)
    if major is not None and major < 2:
        raise ValueError(
            f"检测到旧版 OpenCode v{ver}（{resolved_cli}），当前仅支持 OpenCode v2 及以上版本"
        )


def build_opencode_mcp_server_entry(script_path: str | Path, config_path: str | Path) -> dict[str, Any]:
    return {
        "type": "local",
        "command": [sys.executable, str(script_path), "--config", str(config_path)],
        "codemode": False,
        "protocol": "legacy",
        "disabled": False,
    }


def extract_opencode_extra_args(
    raw_extra_args: Sequence[Any] | None,
) -> tuple[list[str], list[str], bool, bool]:
    """Split extra_args into (user_args, mcp_json_files, archived, disable_snapshots)."""
    if not raw_extra_args:
        return [], [], False, False
    if not isinstance(raw_extra_args, (list, tuple)):
        raise ValueError("OpenCode 额外参数必须为字符串列表")

    user_args: list[str] = []
    mcp_files: list[str] = []
    archived = False
    disable_snapshots = False

    index = 0
    while index < len(raw_extra_args):
        arg = str(raw_extra_args[index] or "").strip()
        if not arg:
            index += 1
            continue
        if arg == ORBIT_OPENCODE_MCP_FLAG:
            index += 1
            if index >= len(raw_extra_args):
                raise ValueError("内部 OpenCode MCP 参数缺少文件路径")
            mcp_files.append(str(raw_extra_args[index]).strip())
            index += 1
            continue
        if arg.startswith(f"{ORBIT_OPENCODE_MCP_FLAG}="):
            mcp_files.append(arg.partition("=")[2].strip())
            index += 1
            continue
        if arg == ORBIT_OPENCODE_ARCHIVED_FLAG:
            archived = True
            index += 1
            continue
        if arg == ORBIT_OPENCODE_NO_SNAPSHOTS_FLAG:
            disable_snapshots = True
            index += 1
            continue
        if arg == ORBIT_OPENCODE_NO_SUBAGENTS_FLAG:
            # Applied to the permission rules by apply_opencode_runtime_env.
            index += 1
            continue

        flag_name = arg.partition("=")[0].strip()
        if flag_name in _DISALLOWED_USER_FLAGS:
            raise ValueError(f"OpenCode 额外参数不支持覆盖宿主托管选项: {flag_name}")
        if flag_name == "--archived":
            archived = True
            index += 1
            continue
        user_args.append(arg)
        index += 1

    return user_args, [path for path in mcp_files if path], archived, disable_snapshots


def _full_answers() -> dict[str, Any]:
    # These modules need this one.
    from bot.agent_providers import launch
    from bot.agent_providers.store import ProviderError

    try:
        adapter = launch.get_adapter("opencode")
        return adapter.full_answers(adapter.read())
    except ProviderError:
        # OpenCode itself says what is wrong with its configuration.
        return {}


def apply_opencode_runtime_env(
    env: dict[str, str],
    params: Mapping[str, Any],
    *,
    resolved_cli: str,
) -> None:
    """Populate OPENCODE_CONFIG_CONTENT with per-turn MCP servers and headless permissions."""
    require_opencode_v2_executable(resolved_cli)
    _user_args, mcp_files, _archived, disable_snapshots = extract_opencode_extra_args(
        params.get("extra_args") or []
    )

    existing_raw = env.get("OPENCODE_CONFIG_CONTENT", "").strip()
    config_doc: dict[str, Any] = {}
    if existing_raw:
        try:
            parsed_existing = json.loads(existing_raw)
            if isinstance(parsed_existing, dict):
                config_doc = dict(parsed_existing)
        except json.JSONDecodeError:
            config_doc = {}

    mcp_servers: dict[str, Any] = {}
    raw_mcp = config_doc.get("mcp")
    if isinstance(raw_mcp, dict) and isinstance(raw_mcp.get("servers"), dict):
        mcp_servers.update(raw_mcp["servers"])

    for mcp_file in mcp_files:
        try:
            loaded = json.loads(Path(mcp_file).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"无法读取 OpenCode MCP 配置文件: {mcp_file}") from exc
        if isinstance(loaded, dict):
            for server_name, server_cfg in loaded.items():
                if isinstance(server_name, str) and server_name.strip() and isinstance(server_cfg, dict):
                    mcp_servers[server_name.strip()] = dict(server_cfg)

    if mcp_servers:
        config_doc["mcp"] = {
            **(raw_mcp if isinstance(raw_mcp, dict) else {}),
            "servers": mcp_servers,
        }

    if disable_snapshots or "tcb-remote" in mcp_servers:
        config_doc["snapshots"] = False

    if raised := _full_answers():
        services = dict(config_doc.get("providers") or {})
        # Whatever the environment already says about a service stays.
        config_doc["providers"] = {**raised, **services}

    existing_permissions = config_doc.get("permissions")
    permissions: list[dict[str, str]] = [
        dict(rule)
        for rule in (existing_permissions if isinstance(existing_permissions, list) else [])
        if isinstance(rule, dict)
    ]

    yolo = bool(params.get("yolo"))
    if not yolo:
        # Read-only local boundary while keeping Orbit's controlled MCP bridges callable.
        permissions.extend([
            {"action": "edit", "resource": "*", "effect": "deny"},
            {"action": "shell", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*.env", "effect": "deny"},
            {"action": "read", "resource": "*.env.*", "effect": "deny"},
            {"action": "read", "resource": "*.env.example", "effect": "allow"},
            {"action": "tcb-cluster_*", "resource": "*", "effect": "allow"},
            {"action": "tcb-remote_*", "resource": "*", "effect": "allow"},
        ])
    # Headless turns cannot answer interactive question forms.
    permissions.append({"action": "question", "resource": "*", "effect": "deny"})
    if ORBIT_OPENCODE_NO_SUBAGENTS_FLAG in (params.get("extra_args") or []):
        # Later rules win, so these override the tcb-cluster allowance above.
        permissions.extend([
            {"action": "subagent", "resource": "*", "effect": "deny"},
            {"action": "tcb-cluster_*", "resource": "*", "effect": "deny"},
        ])
    config_doc["permissions"] = permissions

    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config_doc, ensure_ascii=False)


def _opencode_catalog_fingerprint(
    resolved_cli: str,
    working_dir: str | None,
) -> tuple[tuple[str, int, int], ...]:
    candidates: list[Path] = [Path(resolved_cli)]
    home = Path.home()
    xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
    config_roots = [Path(xdg_config) / "opencode" if xdg_config else home / ".config" / "opencode"]
    if working_dir:
        wd = Path(working_dir)
        config_roots.extend([wd, wd / ".opencode"])
    for root in config_roots:
        candidates.extend([root / "opencode.json", root / "opencode.jsonc"])

    fingerprints: list[tuple[str, int, int]] = []
    for path in candidates:
        key = _file_stat_key(str(path))
        if key is not None:
            fingerprints.append(key)
    return tuple(fingerprints)


def _sanitize_cost_tiers(raw_cost: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_cost, list):
        return []
    tiers: list[dict[str, Any]] = []
    for entry in raw_cost:
        if not isinstance(entry, dict):
            continue
        try:
            inp = float(entry.get("input", 0) or 0)
            out = float(entry.get("output", 0) or 0)
            cache = entry.get("cache") if isinstance(entry.get("cache"), dict) else {}
            cache_read = float(cache.get("read", 0) or 0)
            cache_write = float(cache.get("write", 0) or 0)
        except (TypeError, ValueError):
            continue
        tier_info = entry.get("tier")
        min_context = 0
        if isinstance(tier_info, dict) and tier_info.get("type") == "context":
            try:
                min_context = max(0, int(tier_info.get("size", 0) or 0))
            except (TypeError, ValueError):
                min_context = 0
        tiers.append({
            "min_context": min_context,
            "input": inp,
            "output": out,
            "cache_read": cache_read,
            "cache_write": cache_write,
        })
    tiers.sort(key=lambda item: item["min_context"])
    return tiers


def _record_model_metadata(
    provider_id: str,
    model_id: str,
    *,
    context_window: int | None,
    cost_tiers: list[dict[str, Any]],
    reads_images: bool | None = None,
) -> None:
    if not provider_id or not model_id:
        return
    meta: dict[str, Any] = {}
    if isinstance(context_window, int) and context_window > 0:
        meta["context_window"] = context_window
    if cost_tiers:
        meta["cost_tiers"] = cost_tiers
    if reads_images is not None:
        meta["reads_images"] = reads_images
    if not meta:
        return
    with _MODEL_META_LOCK:
        _MODEL_META_CACHE[f"{provider_id}/{model_id}"] = meta
        _MODEL_META_CACHE.setdefault(model_id, meta)


def get_opencode_model_context_window(model: str | None, provider: str | None = None) -> int | None:
    norm_selection = normalize_opencode_selection(provider=provider, model=model)
    norm_provider = norm_selection["provider"]
    norm_model = norm_selection["model"]
    if not norm_model:
        return None
    with _MODEL_META_LOCK:
        if norm_provider:
            entry = _MODEL_META_CACHE.get(f"{norm_provider}/{norm_model}")
            if entry and isinstance(entry.get("context_window"), int):
                return int(entry["context_window"])
        entry = _MODEL_META_CACHE.get(norm_model)
        if entry and isinstance(entry.get("context_window"), int):
            return int(entry["context_window"])
    return None


def opencode_reads_images(provider: str, model: str) -> bool | None:
    """Whether OpenCode sends pictures to a model, or ``None`` when no list of it has told yet."""
    with _MODEL_META_LOCK:
        return _MODEL_META_CACHE.get(f"{provider}/{model}", {}).get("reads_images")


def estimate_opencode_catalog_cost(
    usage: Mapping[str, Any] | None,
    *,
    model: str | None,
    provider: str | None = None,
) -> dict[str, Any] | None:
    if not isinstance(usage, Mapping):
        return None
    norm_selection = normalize_opencode_selection(provider=provider, model=model)
    norm_provider = norm_selection["provider"]
    norm_model = norm_selection["model"]
    if not norm_model:
        return None
    full_key = f"{norm_provider}/{norm_model}" if norm_provider else norm_model
    with _MODEL_META_LOCK:
        entry = _MODEL_META_CACHE.get(full_key) or _MODEL_META_CACHE.get(norm_model)
    tiers = entry.get("cost_tiers") if isinstance(entry, dict) else None
    if not isinstance(tiers, list) or not tiers:
        return None

    try:
        inp = max(0, int(usage.get("input_tokens", 0) or 0))
        out = max(0, int(usage.get("output_tokens", 0) or 0))
        c_read = max(0, int(usage.get("cache_read_input_tokens", 0) or 0))
        c_write = max(0, int(usage.get("cache_creation_input_tokens", 0) or 0))
    except (TypeError, ValueError):
        return None

    prompt_size = inp + c_read + c_write
    chosen = tiers[0]
    for tier in tiers:
        if prompt_size >= int(tier.get("min_context", 0) or 0):
            chosen = tier

    total = (
        inp * float(chosen["input"])
        + out * float(chosen["output"])
        + c_read * float(chosen["cache_read"])
        + c_write * float(chosen["cache_write"])
    ) / 1_000_000.0
    if total <= 0:
        return None
    return {
        "total": round(total, 6),
        "currency": "USD",
        "model": full_key,
        "basis": "turn",
        "scope": "turn",
        "is_partial": False,
    }


def _fallback_opencode_catalog(
    params: Mapping[str, Any] | None = None,
    diagnostic: str = "",
) -> dict[str, Any]:
    selection = normalize_opencode_selection(
        provider=(params or {}).get("provider"),
        model=(params or {}).get("model"),
        reasoning_effort=(params or {}).get("reasoning_effort"),
    )
    selected_provider = selection["provider"] or ""
    selected_model = selection["model"] or ""
    providers: list[dict[str, Any]] = []
    models_by_provider: dict[str, list[dict[str, Any]]] = {}
    efforts_by_provider: dict[str, list[str]] = {}
    if selected_provider:
        providers.append({
            "id": selected_provider,
            "label": selected_provider,
            "default_model": selected_model,
            "reasoning_efforts": list(OPENCODE_DEFAULT_EFFORT_OPTIONS[1:]),
        })
        models_by_provider[selected_provider] = (
            [{"id": selected_model, "label": selected_model, "reasoning_efforts": list(OPENCODE_DEFAULT_EFFORT_OPTIONS[1:])}]
            if selected_model
            else []
        )
        efforts_by_provider[selected_provider] = list(OPENCODE_DEFAULT_EFFORT_OPTIONS[1:])
    return {
        "catalog_status": "fallback",
        "catalog_diagnostic": diagnostic,
        "providers": providers,
        "model_options_by_provider": models_by_provider,
        "reasoning_efforts_by_provider": efforts_by_provider,
        "selected_provider": selected_provider or None,
        "selected_model": selected_model or None,
        "names_only": True,
    }


def parse_opencode_model_catalog_json(
    raw_json: str,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Whitelist-only parser for `opencode api --standalone GET /api/model` output.

    Never copies `settings`, `headers`, `body`, API keys or raw provider records.
    """
    loaded = json.loads(raw_json)
    raw_items = loaded.get("data") if isinstance(loaded, dict) else loaded
    if not isinstance(raw_items, list):
        raise ValueError("OpenCode 模型目录格式无效")

    providers_order: list[str] = []
    models_by_provider: dict[str, list[dict[str, Any]]] = {}
    efforts_by_provider: dict[str, list[str]] = {}

    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        if entry.get("enabled") is False:
            continue
        model_type = str(entry.get("type") or "chat").strip().lower()
        if model_type and model_type != "chat":
            continue
        provider_id = str(entry.get("providerID") or entry.get("provider") or "").strip()
        model_id = str(entry.get("id") or entry.get("modelID") or "").strip()
        if not provider_id or not model_id:
            continue
        display_name = str(entry.get("name") or model_id).strip() or model_id

        variants_raw = entry.get("variants")
        efforts: list[str] = []
        if isinstance(variants_raw, list):
            for variant in variants_raw:
                vid = str(variant.get("id") or "").strip() if isinstance(variant, dict) else str(variant or "").strip()
                if vid and vid.lower() != "none" and vid not in efforts:
                    efforts.append(vid)

        capabilities = entry.get("capabilities")
        inputs = capabilities.get("input") if isinstance(capabilities, dict) else None
        limit_raw = entry.get("limit")
        context_window: int | None = None
        if isinstance(limit_raw, dict):
            try:
                cand_ctx = int(limit_raw.get("context", 0) or 0)
                if cand_ctx > 0:
                    context_window = cand_ctx
            except (TypeError, ValueError):
                context_window = None
        _record_model_metadata(
            provider_id,
            model_id,
            context_window=context_window,
            cost_tiers=_sanitize_cost_tiers(entry.get("cost")),
            reads_images="image" in inputs if isinstance(inputs, list) else None,
        )

        if provider_id not in models_by_provider:
            providers_order.append(provider_id)
            models_by_provider[provider_id] = []
            efforts_by_provider[provider_id] = []

        name = opencode_name(provider_id, model_id)
        if any(existing["id"] == name for existing in models_by_provider[provider_id]):
            continue

        model_record: dict[str, Any] = {
            "id": name,
            "label": f"{display_name} ({model_id})" if display_name != model_id else model_id,
            "reasoning_efforts": efforts,
        }
        models_by_provider[provider_id].append(model_record)
        prov_efforts = efforts_by_provider[provider_id]
        for eff in efforts:
            if eff not in prov_efforts:
                prov_efforts.append(eff)

    selection = normalize_opencode_selection(
        provider=(params or {}).get("provider"),
        model=(params or {}).get("model"),
        reasoning_effort=(params or {}).get("reasoning_effort"),
    )
    selected_provider = selection["provider"]
    if not selected_provider and providers_order:
        selected_provider = providers_order[0]
    selected_model = selection["model"]

    provider_items: list[dict[str, Any]] = []
    for pid in providers_order:
        p_models = models_by_provider.get(pid, [])
        provider_items.append({
            "id": pid,
            "label": pid,
            "default_model": p_models[0]["id"] if p_models else "",
            "reasoning_efforts": efforts_by_provider.get(pid, []),
        })

    return {
        "catalog_status": "ready" if provider_items else "fallback",
        "catalog_diagnostic": "" if provider_items else "OpenCode 未返回可用聊天模型",
        "providers": provider_items,
        "model_options_by_provider": models_by_provider,
        "reasoning_efforts_by_provider": efforts_by_provider,
        "selected_provider": selected_provider,
        "selected_model": selected_model,
    }


def parse_opencode_models_list_text(
    raw_text: str,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Fallback parser for `opencode models --standalone` (`provider/model` lines).

    The names say nothing about depths, so every model gets the usual ones (`names_only`).
    """
    providers_order: list[str] = []
    models_by_provider: dict[str, list[dict[str, Any]]] = {}
    efforts_by_provider: dict[str, list[str]] = {}
    default_efforts = list(OPENCODE_DEFAULT_EFFORT_OPTIONS[1:])

    for raw_line in str(raw_text or "").splitlines():
        line = raw_line.strip()
        if not line or "/" not in line or line.startswith(("{", "[", "#")):
            continue
        provider_id, _, model_id = line.partition("/")
        provider_id = provider_id.strip()
        model_id = model_id.strip()
        if not provider_id or not model_id or " " in provider_id or " " in model_id:
            continue
        if provider_id not in models_by_provider:
            providers_order.append(provider_id)
            models_by_provider[provider_id] = []
            efforts_by_provider[provider_id] = list(default_efforts)
        name = opencode_name(provider_id, model_id)
        if not any(existing["id"] == name for existing in models_by_provider[provider_id]):
            models_by_provider[provider_id].append({
                "id": name,
                "label": model_id,
                "reasoning_efforts": list(default_efforts),
            })

    selection = normalize_opencode_selection(
        provider=(params or {}).get("provider"),
        model=(params or {}).get("model"),
        reasoning_effort=(params or {}).get("reasoning_effort"),
    )
    selected_provider = selection["provider"] or (providers_order[0] if providers_order else None)
    selected_model = selection["model"]

    provider_items = [
        {
            "id": pid,
            "label": pid,
            "default_model": models_by_provider[pid][0]["id"] if models_by_provider.get(pid) else "",
            "reasoning_efforts": efforts_by_provider.get(pid, []),
        }
        for pid in providers_order
    ]

    return {
        "catalog_status": "ready" if provider_items else "fallback",
        "catalog_diagnostic": "" if provider_items else "OpenCode 未返回可用聊天模型",
        "providers": provider_items,
        "model_options_by_provider": models_by_provider,
        "reasoning_efforts_by_provider": efforts_by_provider,
        "selected_provider": selected_provider,
        "selected_model": selected_model,
        "names_only": True,
    }


def _ask_opencode(invocation: list[str], cwd: str, path: str, *flags: str) -> str:
    """What OpenCode's own interface answers to a request, or an empty string."""
    try:
        completed = subprocess.run(
            [*invocation, "api", *flags, "GET", path],
            cwd=cwd,
            capture_output=True,
            timeout=_CATALOG_TIMEOUT_SECONDS,
            **build_hidden_process_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    output = completed.stdout or b""
    if completed.returncode != 0 or len(output) > _CATALOG_MAX_OUTPUT_BYTES:
        return ""
    return output.decode("utf-8", errors="replace").strip()


def _read_rich_catalog(invocation: list[str], cwd: str, params: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """What the background service says: per-model variants, context window and pricing.

    ``None`` without such a service. One that has just started answers with an empty list.
    """
    try:
        return parse_opencode_model_catalog_json(_ask_opencode(invocation, cwd, "/api/model"), params=params)
    except ValueError:
        return None


def _service_and_model(named: Mapping[str, Any] | None) -> tuple[str, str]:
    if not named:
        return "", ""
    provider = str(named["providerID"])
    return provider, opencode_name(provider, str(named["id"]))


def opencode_chat_model(resolved_cli: str, session_id: str, working_dir: str) -> tuple[str, str] | None:
    """The service and model that an open chat keeps; both empty when it follows the default.

    ``None`` when OpenCode cannot tell.
    """
    # A private server is enough: the answer comes from the stored chat.
    answer = _ask_opencode(
        build_executable_invocation(resolved_cli), working_dir, f"/api/session/{session_id}", "--standalone",
    )
    try:
        return _service_and_model(json.loads(answer)["data"].get("model"))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def opencode_default_model(resolved_cli: str, working_dir: str) -> tuple[str, str]:
    """The service and model of a new chat, from the background service; both empty when it cannot tell.

    For a moment after its start, and after a change of the settings, it names none or a wrong one.
    """
    invocation, last = build_executable_invocation(resolved_cli), ("", "")
    for pause in _DEFAULT_MODEL_PAUSES:
        time.sleep(pause)
        answer = _ask_opencode(invocation, working_dir, "/api/model/default")
        try:
            named = _service_and_model(json.loads(answer)["data"])
        except (KeyError, TypeError, ValueError):
            break
        if all(named) and named == last:
            return named
        last = named
    return "", ""


def discover_opencode_catalog(
    resolved_cli: str,
    working_dir: str | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if not resolved_cli or not os.path.isfile(resolved_cli):
        return _fallback_opencode_catalog(params, "未找到 OpenCode 可执行文件")
    try:
        require_opencode_v2_executable(resolved_cli)
    except ValueError as exc:
        return _fallback_opencode_catalog(params, str(exc))

    cwd = str(working_dir or os.getcwd()).strip() or os.getcwd()
    if not os.path.isdir(cwd):
        cwd = os.getcwd()
    fingerprint = _opencode_catalog_fingerprint(resolved_cli, cwd)
    cache_key = (os.path.abspath(resolved_cli), os.path.abspath(cwd), fingerprint)

    now = time.monotonic()
    with _CATALOG_CACHE_LOCK:
        cached = _CATALOG_CACHE.get(cache_key)
        if cached is not None and (now - cached[0]) < _CATALOG_CACHE_TTL_SECONDS:
            base = json.loads(json.dumps(cached[1]))
            selection = normalize_opencode_selection(
                provider=(params or {}).get("provider"),
                model=(params or {}).get("model"),
                reasoning_effort=(params or {}).get("reasoning_effort"),
            )
            if selection["provider"]:
                base["selected_provider"] = selection["provider"]
            if selection["model"]:
                base["selected_model"] = selection["model"]
            return base

    invocation = build_executable_invocation(resolved_cli)
    parsed = _read_rich_catalog(invocation, cwd, params)

    # Fallback when background service is disabled or returned an empty list before cold warmup:
    # `opencode models --standalone` awaits provider initialization and lists `provider/model` lines.
    if parsed is None or parsed["catalog_status"] != "ready":
        warming_up = parsed is not None
        try:
            models_completed = subprocess.run(
                [*invocation, "models", "--standalone"],
                cwd=cwd,
                capture_output=True,
                timeout=_CATALOG_TIMEOUT_SECONDS,
                **build_hidden_process_kwargs(),
            )
        except subprocess.TimeoutExpired:
            return _fallback_opencode_catalog(params, "读取 OpenCode 模型目录超时")
        except OSError as exc:
            return _fallback_opencode_catalog(params, f"无法启动 OpenCode 读取模型目录: {exc.__class__.__name__}")

        m_stdout = models_completed.stdout or b""
        if len(m_stdout) > _CATALOG_MAX_OUTPUT_BYTES:
            return _fallback_opencode_catalog(params, "OpenCode 模型目录输出超过大小限制")
        if models_completed.returncode != 0 or not m_stdout.strip():
            return _fallback_opencode_catalog(params, "OpenCode 模型目录读取失败，请检查工具配置或自定义输入模型")
        parsed = parse_opencode_models_list_text(
            m_stdout.decode("utf-8", errors="replace"),
            params=params,
        )
        # The service has had time to start; for a moment it knew only OpenCode's own models.
        rich = _read_rich_catalog(invocation, cwd, params) if warming_up else None
        if rich is not None and set(parsed["model_options_by_provider"]) <= set(rich["model_options_by_provider"]):
            parsed = rich

    changed_ns = max((modified_ns for _path, modified_ns, _size in fingerprint), default=0)
    if parsed.get("catalog_status") == "ready" and time.time() - changed_ns / 1e9 > _CONFIG_SETTLE_SECONDS:
        with _CATALOG_CACHE_LOCK:
            _CATALOG_CACHE[cache_key] = (time.monotonic(), json.loads(json.dumps(parsed)))
    return parsed
