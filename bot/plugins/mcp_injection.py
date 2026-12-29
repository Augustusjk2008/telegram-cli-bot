"""Offer the MCP servers of installed plugins to local Codex turns.

These servers run outside the Codex sandbox, so a turn gets them only when its requester may
run unsafe CLI commands. Nobody can confirm a tool call in Orbit: Codex refuses every call of
a ``prompt`` server unless the turn bypasses approvals, and such a server is offered only then.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from bot.cli_params import CliParamsConfig

from .manifest import PLUGIN_MCP_CLI_TYPES
from .models import PluginMcpServerSpec

logger = logging.getLogger(__name__)

MCP_LAUNCHER = Path(__file__).with_name("mcp_launcher.py")
_KEY_PREFIX = "orbit_plugin_"
_BYPASS_FLAGS = frozenset({"--dangerously-bypass-approvals-and-sandbox", "--yolo"})
# Codex gives an MCP server only a few basic variables. A plugin also needs these to find the
# Codex configuration, use the host's proxy and certificates and run like the host's Python.
_FORWARDED_ENV_VARS = (
    "CODEX_HOME",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR",
    "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE",
)


def _key_part(value: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_") or "plugin"


def plugin_mcp_server_key(plugin_id: str, server_id: str) -> str:
    """Name a plugin's server in the Codex configuration."""
    plugin, server = _key_part(plugin_id), _key_part(server_id)
    return f"{_KEY_PREFIX}{plugin}" if plugin == server else f"{_KEY_PREFIX}{plugin}_{server}"


def _offered_servers(
    plugin_service: Any, cli_type: str, *, bypasses_approvals: bool
) -> Iterator[tuple[str, Path, PluginMcpServerSpec]]:
    """Yield the key, manifest path and declaration of every server a turn gets."""
    seen: set[str] = set()
    for manifest in sorted(plugin_service.registry.list_manifests(), key=lambda item: item.plugin_id):
        if not manifest.enabled or plugin_service.runtime.is_blocked(manifest.plugin_id):
            continue
        for server in manifest.mcp_servers:
            if cli_type not in server.cli_types or not (bypasses_approvals or server.approval_mode == "approve"):
                continue
            key = plugin_mcp_server_key(manifest.plugin_id, server.id)
            if key in seen:
                logger.warning("跳过名称重复的插件 MCP 服务 plugin=%s server=%s", manifest.plugin_id, server.id)
                continue
            if not (manifest.root / server.entry).is_file():
                logger.warning("跳过缺少入口文件的插件 MCP 服务 plugin=%s server=%s", manifest.plugin_id, server.id)
                continue
            seen.add(key)
            yield key, manifest.root / "plugin.json", server


def _server_override(key: str, manifest_path: Path, server: PluginMcpServerSpec) -> str:
    """Describe a server as one ``-c`` value.

    The approval mode is always written out: without one, Codex runs every tool that calls
    itself harmless. Arguments of the plugin stay in its manifest, where the launcher reads them.
    """
    fields = {
        "command": sys.executable,
        "args": ["-u", "-X", "utf8", str(MCP_LAUNCHER), str(manifest_path), server.id],
        "env_vars": list(dict.fromkeys([*_FORWARDED_ENV_VARS, *server.env_vars])),
        "startup_timeout_sec": server.startup_timeout_sec,
        "tool_timeout_sec": server.tool_timeout_sec,
        "default_tools_approval_mode": server.approval_mode,
    }
    table = ", ".join(f"{name}={json.dumps(value, ensure_ascii=False)}" for name, value in fields.items())
    return f"mcp_servers.{key}={{{table}}}"


def with_plugin_mcp_servers(
    params_config: CliParamsConfig, cli_type: str, plugin_service: Any, *, allow_unsafe_cli: bool
) -> CliParamsConfig:
    """Return a local turn's parameters with the servers of the enabled plugins added.

    Plugins that cannot be read are logged and leave the turn without these tools.
    """
    if plugin_service is None or not allow_unsafe_cli or cli_type not in PLUGIN_MCP_CLI_TYPES:
        return params_config
    params = params_config.to_dict()
    cli_params = params.setdefault(cli_type, {})
    extra_args = [str(item) for item in cli_params.get("extra_args") or []]
    bypasses_approvals = bool(cli_params.get("yolo")) or not _BYPASS_FLAGS.isdisjoint(extra_args)
    try:
        overrides = [
            _server_override(*offer)
            for offer in _offered_servers(plugin_service, cli_type, bypasses_approvals=bypasses_approvals)
        ]
    except Exception:
        logger.warning("读取插件 MCP 服务失败，本轮不提供插件工具", exc_info=True)
        return params_config
    if not overrides:
        return params_config
    cli_params["extra_args"] = [*extra_args, *(part for override in overrides for part in ("-c", override))]
    return CliParamsConfig.from_dict(params)


def has_plugin_mcp_servers(params_config: CliParamsConfig, cli_type: str) -> bool:
    extra_args = params_config.get_params(cli_type).get("extra_args") or []
    return any(str(item).startswith(f"mcp_servers.{_KEY_PREFIX}") for item in extra_args)


async def close_idle_plugin_mcp_servers(plugin_id: str) -> None:
    """Stop the servers that idle Codex app-servers still run from a plugin being changed.

    Windows cannot replace a plugin while a process has libraries of it loaded. A running turn
    keeps its servers. The next turn of a closed app-server resumes its thread.
    """
    from bot.codex_server.runtime import get_codex_server_registry

    # Also matches a plugin whose ID starts the same, which costs it only a restart.
    prefix = f"mcp_servers.{_KEY_PREFIX}{_key_part(plugin_id)}"
    try:
        await get_codex_server_registry().close_idle(
            lambda argv: any(argument.startswith(prefix) for argument in argv)
        )
    except Exception:
        logger.warning("关闭使用插件工具的空闲 Codex app-server 失败 plugin=%s", plugin_id, exc_info=True)
