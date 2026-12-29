from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

from bot.cli_params import CliParamsConfig

from .manifest import load_plugin_manifest
from .models import PluginManifest
from .paths import default_plugins_root

logger = logging.getLogger(__name__)

_KEY_SANITIZE_RE = re.compile(r"[^a-z0-9_]+")
_CODEX_CLI_TYPES = frozenset({"codex", "codex_server"})


def plugin_mcp_server_key(plugin_id: str, server_id: str) -> str:
    pid = _KEY_SANITIZE_RE.sub("_", str(plugin_id or "").strip().lower()).strip("_") or "plugin"
    sid = _KEY_SANITIZE_RE.sub("_", str(server_id or "").strip().lower()).strip("_") or "server"
    if pid == sid:
        return f"orbit_plugin_{pid}"
    return f"orbit_plugin_{pid}_{sid}"


def _iter_enabled_plugin_manifests(
    plugins_root: Path | None = None,
    plugin_service: Any = None,
) -> list[PluginManifest]:
    manifests: list[PluginManifest] = []
    if plugin_service is not None:
        try:
            candidates = list(plugin_service.registry.list_manifests())
        except Exception as exc:
            logger.warning("读取插件注册表 MCP 配置失败: %s", exc)
            return []
        for manifest in candidates:
            if manifest.plugin_id and manifest.enabled and manifest.mcp_servers:
                manifests.append(manifest)
    else:
        root = Path(plugins_root) if plugins_root is not None else default_plugins_root()
        if not root.exists():
            return []
        for manifest_path in sorted(root.glob("*/plugin.json")):
            try:
                manifest = load_plugin_manifest(manifest_path)
            except Exception as exc:
                logger.warning("跳过损坏的插件清单 %s: %s", manifest_path, exc)
                continue
            if manifest.plugin_id and manifest.enabled and manifest.mcp_servers:
                manifests.append(manifest)
    manifests.sort(key=lambda item: item.plugin_id)
    return manifests


def build_codex_plugin_mcp_arg_pairs(
    cli_type: str,
    *,
    plugins_root: Path | None = None,
    plugin_service: Any = None,
) -> list[tuple[str, str]]:
    normalized_cli = str(cli_type or "").strip().lower()
    if normalized_cli not in _CODEX_CLI_TYPES:
        return []
    pairs: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for manifest in _iter_enabled_plugin_manifests(plugins_root=plugins_root, plugin_service=plugin_service):
        root = manifest.root.resolve()
        manifest_path = (root / "plugin.json").resolve()
        for spec in manifest.mcp_servers:
            if normalized_cli not in spec.cli_types:
                continue
            try:
                entry_path = (root / spec.entry).resolve()
                entry_path.relative_to(root)
            except (OSError, ValueError):
                logger.warning("跳过越界的插件 MCP 入口: %s/%s (%s)", manifest.plugin_id, spec.id, spec.entry)
                continue
            if not entry_path.is_file():
                logger.warning("跳过缺失的插件 MCP 入口: %s/%s (%s)", manifest.plugin_id, spec.id, entry_path)
                continue
            server_key = plugin_mcp_server_key(manifest.plugin_id, spec.id)
            if server_key in seen_keys:
                logger.warning("跳过重复的插件 MCP 键: %s (%s/%s)", server_key, manifest.plugin_id, spec.id)
                continue
            seen_keys.add(server_key)
            args = ["-u", str(entry_path), "--manifest", str(manifest_path), *spec.args]
            prefix = f"mcp_servers.{server_key}"
            pairs.extend(
                [
                    ("-c", f"{prefix}.command={json.dumps(str(sys.executable), ensure_ascii=False)}"),
                    ("-c", f"{prefix}.args={json.dumps(args, ensure_ascii=False)}"),
                    ("-c", f"{prefix}.enabled=true"),
                    ("-c", f"{prefix}.startup_timeout_sec={spec.startup_timeout_sec}"),
                    ("-c", f"{prefix}.tool_timeout_sec={spec.tool_timeout_sec}"),
                ]
            )
            if spec.approval_mode == "approve":
                pairs.append(
                    ("-c", f"{prefix}.default_tools_approval_mode={json.dumps('approve', ensure_ascii=False)}")
                )
    return pairs


def _append_unique_arg_pairs(extra_args: list[str], pairs: list[tuple[str, str]]) -> list[str]:
    merged = list(extra_args)
    for flag, value in pairs:
        if any(
            merged[index] == flag and merged[index + 1] == value
            for index in range(len(merged) - 1)
        ):
            continue
        merged.extend([flag, value])
    return merged


def inject_plugin_mcp_params(
    params_config: CliParamsConfig,
    cli_type: str,
    *,
    plugins_root: Path | None = None,
    plugin_service: Any = None,
) -> CliParamsConfig:
    normalized_cli = str(cli_type or "").strip().lower()
    pairs = build_codex_plugin_mcp_arg_pairs(
        normalized_cli,
        plugins_root=plugins_root,
        plugin_service=plugin_service,
    )
    if not pairs:
        return params_config
    params = params_config.to_dict()
    cli_params = params.setdefault(normalized_cli, {})
    extra_args = [str(item) for item in cli_params.get("extra_args", []) if str(item).strip()]
    cli_params["extra_args"] = _append_unique_arg_pairs(extra_args, pairs)
    return CliParamsConfig.from_dict(params)
