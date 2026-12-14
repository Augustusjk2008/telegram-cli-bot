from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.cluster import mcp_stdio
from bot.cluster.setup import CLUSTER_MCP_TOOL_NAMES


_CLUSTER_TOOL_NAMES = {
    "configure_team",
    "cluster_status",
    "get_agent_tiers",
    "update_agent_tier",
    "list_agents",
    "new_agent_session",
    "ask_agent",
    "cancel_agent_task",
    "poll_agent_tasks",
    "wait_agent_messages",
}


def test_python_mcp_registers_tools_with_required_run_id() -> None:
    tools = {tool["name"]: tool for tool in mcp_stdio._tools_for_environment()}

    assert set(tools) == _CLUSTER_TOOL_NAMES
    assert set(CLUSTER_MCP_TOOL_NAMES) == set(tools)
    for tool in tools.values():
        assert "run_id" in tool["inputSchema"]["required"]


def test_python_mcp_registers_explicit_tool_safety_annotations() -> None:
    tools = {tool["name"]: tool for tool in mcp_stdio._tools_for_environment()}

    assert tools["cluster_status"]["annotations"] == {
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
        "idempotentHint": True,
    }
    assert tools["ask_agent"]["annotations"]["readOnlyHint"] is False
    assert tools["ask_agent"]["annotations"]["destructiveHint"] is False
    assert tools["cancel_agent_task"]["annotations"]["readOnlyHint"] is False
    assert tools["cancel_agent_task"]["annotations"]["idempotentHint"] is True
    assert tools["cancel_agent_task"]["inputSchema"]["required"] == ["run_id", "task_id"]
    assert tools["get_agent_tiers"]["annotations"]["readOnlyHint"] is True
    edit = tools["update_agent_tier"]
    assert edit["annotations"]["readOnlyHint"] is False
    assert set(edit["inputSchema"]["properties"]) == {
        "run_id", "model_tier", "expected_revision", "cli_type", "model", "reasoning_effort",
    }
    assert edit["inputSchema"]["additionalProperties"] is False


def test_ask_agent_selects_cli_by_bot_tier_only() -> None:
    tools = {tool["name"]: tool for tool in mcp_stdio._tools_for_environment()}

    assert tools["ask_agent"]["inputSchema"]["properties"]["model_tier"]["enum"] == ["low", "medium", "high", "professional"]
    assert "cli_type" not in tools["ask_agent"]["inputSchema"]["properties"]
    assert "cli_path" not in tools["ask_agent"]["inputSchema"]["properties"]


def test_python_mcp_forwards_each_call_run_id_without_caching(monkeypatch, tmp_path: Path) -> None:
    seen_run_ids: list[str] = []

    monkeypatch.setattr(mcp_stdio, "load_mcp_bridge_config", lambda _path: object())

    def record_call(_config, _name, _arguments, *, run_id: str):
        seen_run_ids.append(run_id)
        return {"ok": True}

    monkeypatch.setattr(mcp_stdio, "post_mcp_tool", record_call)

    for request_id, run_id in enumerate(("run-1", "run-2"), start=1):
        response = mcp_stdio.handle_request(
            tmp_path / "bridge.json",
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {
                    "name": "cluster_status",
                    "arguments": {"run_id": run_id},
                },
            },
        )
        assert response is not None
        assert response["result"].get("isError") is not True

    assert seen_run_ids == ["run-1", "run-2"]


def test_python_mcp_rejects_missing_run_id_before_loading_bridge_config(monkeypatch, tmp_path: Path) -> None:
    config_loaded = False

    def fail_if_loaded(_path: Path):
        nonlocal config_loaded
        config_loaded = True
        raise AssertionError("missing run_id must fail before config loading")

    monkeypatch.setenv("TCB_CLUSTER_RUN_ID", "legacy-env-run")
    monkeypatch.setattr(mcp_stdio, "load_mcp_bridge_config", fail_if_loaded)

    response = mcp_stdio.handle_request(
        tmp_path / "missing.json",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "cluster_status", "arguments": {}},
        },
    )

    assert response is not None
    assert response["result"]["isError"] is True
    error = json.loads(response["result"]["content"][0]["text"])
    assert error["error"] == "run_id is required"
    assert error["error_type"] == "ValueError"
    assert config_loaded is False


def test_python_mcp_gives_a_child_agent_no_tools(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TCB_CLUSTER_CHILD", "1")
    monkeypatch.setattr(mcp_stdio, "post_mcp_tool", lambda *_args, **_kwargs: pytest.fail("child call reached the host"))

    listed = mcp_stdio.handle_request(tmp_path / "bridge.json", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    called = mcp_stdio.handle_request(
        tmp_path / "bridge.json",
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "ask_agent", "arguments": {"run_id": "run-1"}}},
    )

    assert listed is not None and called is not None
    assert listed["result"]["tools"] == []
    assert called["result"]["isError"] is True
