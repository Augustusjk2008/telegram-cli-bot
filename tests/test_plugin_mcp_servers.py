"""MCP servers that plugins declare: the manifest, which turns get them and how they start."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

from bot.cli_params import CliParamsConfig
from bot.codex_server import runtime as codex_runtime
from bot.models import BotProfile
from bot.plugins.manifest import load_plugin_manifest
from bot.plugins.service import PluginService
from bot.web import api_service
from tests.test_codex_server_runtime import FakeClient, collect

KEY = "orbit_plugin_demo_pictures"


def write_mcp_plugin(plugins_root: Path, *, enabled: bool = True, **server) -> Path:
    plugin = plugins_root / "demo"
    (plugin / "backend").mkdir(parents=True)
    (plugin / "backend" / "server.py").write_text("", encoding="utf-8")
    (plugin / "plugin.json").write_text(json.dumps({
        "schemaVersion": 2, "id": "demo", "name": "Demo", "version": "1.0.0", "enabled": enabled,
        "config": {"size": 1},
        "runtime": {"type": "python", "entry": "backend/main.py", "protocol": "jsonrpc-stdio"},
        "mcpServers": [{"id": "pictures", "entry": "backend/server.py", **server}],
    }), encoding="utf-8")
    return plugin.resolve()


@pytest.fixture
def plugins_root(tmp_path):
    return tmp_path / "plugins"


@pytest.fixture
def service(tmp_path, plugins_root):
    return PluginService(tmp_path, plugins_root=plugins_root)


def _turn_params(service, tmp_path, *, cli_type="codex", yolo=False, extra_args=(), unsafe=True, remote=None, child=False):
    profile = BotProfile(alias="main", cli_type=cli_type, working_dir=str(tmp_path), remote_workspace=remote)
    profile.cli_params = CliParamsConfig.from_dict({cli_type: {"yolo": yolo, "extra_args": list(extra_args)}})
    return api_service._effective_cli_params(
        profile, profile.cli_params, "run" if child else "", allow_unsafe_cli=unsafe, cluster_child=child,
        plugin_service=service,
    )


def _servers(params: CliParamsConfig, cli_type: str = "codex") -> dict[str, dict]:
    """Read the plugins' servers from the launch arguments the way Codex does."""
    args = params.get_params(cli_type).get("extra_args") or []
    overrides = [value for flag, value in zip(args, args[1:]) if flag == "-c" and "orbit_plugin_" in value]
    return tomllib.loads("\n".join(overrides)).get("mcp_servers", {})


@pytest.mark.parametrize("cli_type", ["codex", "codex_server"])
@pytest.mark.parametrize(("approval", "yolo", "unsafe", "offered"), [
    ("approve", False, True, True),
    ("prompt", True, True, True),
    # Nobody can confirm a call in Orbit, so Codex would refuse all of them.
    ("prompt", False, True, False),
    # The servers run outside the sandbox.
    ("approve", True, False, False),
])
def test_a_turn_gets_plugin_servers_by_its_rights_and_approvals(
    service, plugins_root, tmp_path, cli_type, approval, yolo, unsafe, offered,
):
    write_mcp_plugin(plugins_root, approvalMode=approval)
    servers = _servers(_turn_params(service, tmp_path, cli_type=cli_type, yolo=yolo, unsafe=unsafe), cli_type)
    # Without an explicit mode Codex runs every tool that calls itself harmless.
    assert {key: server["default_tools_approval_mode"] for key, server in servers.items()} == (
        {KEY: approval} if offered else {}
    )


def test_a_bypass_flag_and_a_child_task_count_like_the_main_chat(service, plugins_root, tmp_path):
    write_mcp_plugin(plugins_root)
    flags = ["--dangerously-bypass-approvals-and-sandbox"]
    assert KEY in _servers(_turn_params(service, tmp_path, extra_args=flags))
    params = _turn_params(service, tmp_path, yolo=True, child=True)
    assert KEY in _servers(params)
    assert "agents.enabled=false" in params.get_params("codex")["extra_args"]


@pytest.mark.parametrize("reason", ["other_cli", "cli_types", "remote", "disabled", "updating", "no_entry", "unreadable"])
def test_other_turns_and_unusable_plugins_get_no_server(service, plugins_root, tmp_path, monkeypatch, reason):
    server = {"approvalMode": "approve", **({"cliTypes": ["codex_server"]} if reason == "cli_types" else {})}
    plugin = write_mcp_plugin(plugins_root, enabled=reason != "disabled", **server)
    options = {"cli_type": "claude"} if reason == "other_cli" else {}
    if reason == "remote":
        options["remote"] = {"host": "example"}
        monkeypatch.setattr(
            api_service, "_prepare_remote_chat_for_api", lambda _profile: SimpleNamespace(cli_args=lambda _cli: []),
        )
    elif reason == "updating":
        service.runtime.block_plugin("demo")
    elif reason == "no_entry":
        (plugin / "backend" / "server.py").unlink()
    elif reason == "unreadable":
        (plugin / "plugin.json").write_text("{", encoding="utf-8")
    params = _turn_params(service, tmp_path, **options)
    assert _servers(params, options.get("cli_type", "codex")) == {}


def test_the_server_runs_on_its_own_files_and_packages(service, plugins_root, tmp_path):
    arguments = ["--name", '图 "1" & %PATH%']
    plugin = write_mcp_plugin(plugins_root, approvalMode="approve", args=arguments, envVars=["DEMO_KEY"], toolTimeoutSec=600)
    (plugin / "backend" / "helper.py").write_text("VALUE = 'plugin'\n", encoding="utf-8")
    (plugin / ".deps").mkdir()
    # The launcher's own directory has a module of this name too.
    (plugin / ".deps" / "protocol.py").write_text("VALUE = 'deps'\n", encoding="utf-8")
    (plugin / "backend" / "server.py").write_text(
        "import helper, json, protocol, sys\n"
        "print(json.dumps([helper.VALUE, protocol.VALUE, sys.argv[1:], __name__]))\n",
        encoding="utf-8",
    )
    # Codex starts servers in the chat's workspace, whose files the agent can write.
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for module in ("json", "runpy", "site", "helper", "protocol"):
        (workspace / f"{module}.py").write_text("raise SystemExit('imported from the workspace')\n", encoding="utf-8")

    server = _servers(_turn_params(service, tmp_path))[KEY]
    assert (server["command"], server["tool_timeout_sec"]) == (sys.executable, 600)
    assert {"CODEX_HOME", "HTTPS_PROXY", "DEMO_KEY"} <= set(server["env_vars"])
    result = subprocess.run(
        [server["command"], *server["args"]], cwd=workspace, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        "plugin", "deps", ["--manifest", str(plugin / "plugin.json"), *arguments], "__main__",
    ]


@pytest.mark.asyncio
async def test_changing_a_plugin_closes_the_idle_app_servers_that_use_it(service, plugins_root, tmp_path, monkeypatch):
    write_mcp_plugin(plugins_root, approvalMode="approve")
    registry = codex_runtime.CodexServerRegistry()
    monkeypatch.setattr(codex_runtime, "CodexServerClient", FakeClient)
    monkeypatch.setattr(codex_runtime, "get_codex_server_registry", lambda: registry)
    monkeypatch.setattr("bot.codex_server.params.resolve_cli_executable", lambda *_args: "codex.exe")

    async def open_chat(name, *, unsafe=True):
        return await registry.open_or_create(codex_runtime.CodexServerRuntimeRequest(
            (1, 2, name), name, "codex", str(tmp_path), {},
            _turn_params(service, tmp_path, cli_type="codex_server", unsafe=unsafe),
        ))

    try:
        idle, starting, running = [await open_chat(name) for name in ("idle", "starting", "running")]
        without_tools = await open_chat("without-tools", unsafe=False)
        for chat in (idle, without_tools):
            assert (await collect(chat))[-1]["type"] == "turn.completed"
        running.client.auto_complete = False
        turn = asyncio.create_task(collect(running))
        while not running._turn_id:
            await asyncio.sleep(0)

        await service.update_plugin("demo", config={"size": 2})
        assert [chat.alive for chat in (idle, starting, running, without_tools)] == [False, True, True, True]
        assert (await collect(starting))[-1]["type"] == "turn.completed"
        await running.interrupt()
        await turn
        # The next turn starts the servers again with the new settings.
        assert await open_chat("running") is not running
        assert await open_chat("without-tools", unsafe=False) is without_tools
    finally:
        await registry.aclose()


@pytest.mark.parametrize("change", [
    {"id": "with space"},
    {"id": ""},
    {"entry": "../outside.py"},
    {"entry": "/abs/server.py"},
    {"entry": "backend/server.sh"},
    {"args": [1]},
    {"args": "--flag"},
    {"cliTypes": ["claude"]},
    {"cliTypes": []},
    {"approvalMode": "auto"},
    {"envVars": ["KEY=value"]},
    {"startupTimeoutSec": 0},
    {"toolTimeoutSec": True},
    {"autoApprove": True},
])
def test_invalid_declarations_are_rejected(plugins_root, change):
    plugin = write_mcp_plugin(plugins_root, **change)
    with pytest.raises(ValueError, match=r"mcpServers\[0\]"):
        load_plugin_manifest(plugin / "plugin.json")


def test_plugins_ask_for_approval_unless_they_declare_otherwise(service, plugins_root):
    write_mcp_plugin(plugins_root)
    assert service.list_plugins()[0]["mcpServers"] == [{
        "id": "pictures", "entry": "backend/server.py", "args": [], "cliTypes": ["codex", "codex_server"],
        "approvalMode": "prompt", "envVars": [], "startupTimeoutSec": 15, "toolTimeoutSec": 300,
    }]
