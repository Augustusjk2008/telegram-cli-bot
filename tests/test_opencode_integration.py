from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from bot import opencode_cli
from bot.cli import (
    OpenCodeJsonStreamParser,
    build_cli_command,
    parse_opencode_json_output,
)
from bot.cli_params import CliParamsConfig, clamp_unsafe_cli_params, coerce_param_value
from bot.cluster.config import normalize_bot_cluster_config, resolve_cluster_execution
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.opencode_cli import (
    ORBIT_OPENCODE_ARCHIVED_FLAG,
    clear_opencode_caches_for_tests,
    estimate_opencode_catalog_cost,
    format_opencode_model_spec,
    get_opencode_model_context_window,
    parse_opencode_model_catalog_json,
    parse_opencode_models_list_text,
)
from bot.platform import executables
from bot.remote_workspace.chat import prepare_remote_chat
from bot.web import api_service
from bot.web.cli_prompt import parse_cli_prompt_output
from bot.web.native_history_adapter import consume_stream_trace_chunk, create_stream_trace_state


def _write_fake_cli(path: Path, version_output: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        script = path.with_suffix(".cmd")
        script.write_text(f"@echo off\r\necho {version_output}\r\n", encoding="utf-8")
        return script
    script = path
    script.write_text(f"#!/bin/sh\necho '{version_output}'\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


@pytest.mark.parametrize(("answer", "code", "chat", "default"), [
    ('{"data": {"id": "ses_1", "model": {"id": "vendor/one", "providerID": "gate"}}}', 0, ("gate", "vendor/one"), ("", "")),
    ('{"data": {"id": "ses_1", "model": {"id": "gate/own", "providerID": "gate"}}}', 0, ("gate", "gate/gate/own"), ("", "")),
    ('{"data": {"id": "ses_1"}}', 0, ("", ""), ("", "")),
    ('{"data": {"id": "one", "providerID": "gate"}}', 0, ("", ""), ("gate", "one")),
    ('{"data": {"id": "one", "providerID": "gate"}}', 1, None, ("", "")),
    ('{"data": null}', 0, None, ("", "")),
    ("not found", 0, None, ("", "")),
])
def test_opencode_says_which_model_a_chat_and_a_new_one_use(monkeypatch, answer, code, chat, default):
    asked = []

    def run(command, **_options):
        asked.append(command[command.index("api"):])
        return subprocess.CompletedProcess(command, code, answer.encode(), b"")

    monkeypatch.setattr(opencode_cli.subprocess, "run", run)
    monkeypatch.setattr(opencode_cli.time, "sleep", lambda _seconds: None)
    assert opencode_cli.opencode_chat_model("/fake/opencode", "ses_1", "/work") == chat
    assert opencode_cli.opencode_default_model("/fake/opencode", "/work") == default
    assert asked[:2] == [["api", "--standalone", "GET", "/api/session/ses_1"], ["api", "GET", "/api/model/default"]]


def test_the_default_of_opencode_counts_once_it_has_settled(monkeypatch):
    """A service that has just started names none, then for a moment one that the settings turned off."""
    named = [None, ("opencode", "free"), ("gate", "one"), ("gate", "one"), ("gate", "late")]
    answers = iter(named)

    def ask(*_args):
        found = next(answers)
        return json.dumps({"data": found and {"providerID": found[0], "id": found[1]}})

    monkeypatch.setattr(opencode_cli, "_ask_opencode", ask)
    monkeypatch.setattr(opencode_cli.time, "sleep", lambda _seconds: None)
    assert opencode_cli.opencode_default_model("/fake/opencode", "/work") == ("gate", "one")
    assert list(answers) == named[4:]


def test_executable_discovery_skips_opencode_v1_and_selects_v2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clear_opencode_caches_for_tests()
    v1_bin = _write_fake_cli(tmp_path / "v1" / "opencode", "1.15.13")
    v2_bin = _write_fake_cli(tmp_path / "v2" / "opencode-cli", "opencode v2.5.1")

    monkeypatch.setattr(executables.shutil, "which", lambda name: str(v1_bin) if "opencode" in name.lower() else None)
    if os.name == "nt":
        monkeypatch.setenv("APPDATA", str(tmp_path / "empty_appdata"))
        monkeypatch.setenv("USERPROFILE", str(tmp_path / "empty_profile"))
        monkeypatch.setattr(executables, "_iter_windows_opencode_candidates", lambda: [str(v2_bin)])
    else:
        monkeypatch.setattr(executables, "_iter_posix_user_bin_dirs", lambda: [])
        monkeypatch.setattr(executables, "_iter_posix_opencode_candidates", lambda: [str(v2_bin)])

    resolved = executables.resolve_cli_executable("opencode")
    assert resolved == str(v2_bin.resolve())

    # Explicit V1 path is rejected before launch by build_cli_command.
    with pytest.raises(ValueError, match="仅支持 OpenCode v2"):
        build_cli_command(
            cli_type="opencode",
            resolved_cli=str(v1_bin),
            user_text="hello",
            env={},
            params_config=CliParamsConfig(),
        )


def test_catalog_parser_whitelists_fields_strips_secrets_and_caches_limits_and_pricing() -> None:
    clear_opencode_caches_for_tests()
    raw_api_payload = json.dumps({
        "location": {"directory": "/workspace"},
        "data": [
            {
                "id": "gpt-6.2-sol",
                "modelID": "gpt-6.2-sol",
                "providerID": "openai",
                "type": "chat",
                "name": "GPT-6.2 Sol",
                "settings": {"apiKey": "sk-SUPER-SECRET-KEY", "baseURL": "https://secret.internal/v1"},
                "headers": {"Authorization": "Bearer TOP-SECRET"},
                "variants": [
                    {"id": "none", "settings": {"reasoningEffort": "none"}},
                    {"id": "low", "settings": {"reasoningEffort": "low"}},
                    {"id": "high", "settings": {"reasoningEffort": "high"}},
                ],
                "cost": [
                    {"input": 2, "output": 10, "cache": {"read": 0.1, "write": 2.5}},
                    {"tier": {"type": "context", "size": 272000}, "input": 4, "output": 15, "cache": {"read": 0.2, "write": 5}},
                ],
                "enabled": True,
                "limit": {"context": 1050000, "output": 128000},
            },
            {
                "id": "gpt-image-2",
                "providerID": "openai",
                "type": "image",
                "enabled": True,
            },
            {
                "id": "disabled-chat",
                "providerID": "openai",
                "type": "chat",
                "enabled": False,
            },
        ],
    })

    catalog = parse_opencode_model_catalog_json(raw_api_payload)
    serialized = json.dumps(catalog)
    assert "sk-SUPER-SECRET-KEY" not in serialized
    assert "TOP-SECRET" not in serialized
    assert "secret.internal" not in serialized

    assert catalog["catalog_status"] == "ready"
    assert [p["id"] for p in catalog["providers"]] == ["openai"]
    models = catalog["model_options_by_provider"]["openai"]
    assert len(models) == 1
    assert models[0]["id"] == "gpt-6.2-sol"
    assert models[0]["reasoning_efforts"] == ["low", "high"]

    assert get_opencode_model_context_window("gpt-6.2-sol", "openai") == 1050000
    priced = estimate_opencode_catalog_cost(
        {"input_tokens": 100_000, "output_tokens": 10_000, "cache_read_input_tokens": 50_000, "cache_creation_input_tokens": 0},
        model="openai/gpt-6.2-sol",
    )
    assert priced is not None
    assert priced["currency"] == "USD"
    assert priced["total"] == pytest.approx(0.305)

    fallback_list = parse_opencode_models_list_text(
        "openai/gpt-6.2-sol\nanthropic/claude-sonnet-4-6\nanthropic/claude-opus-4-6\n",
        params={"provider": "anthropic", "model": "claude-opus-4-6"},
    )
    assert fallback_list["catalog_status"] == "ready"
    assert [p["id"] for p in fallback_list["providers"]] == ["openai", "anthropic"]
    assert fallback_list["selected_provider"] == "anthropic"
    assert fallback_list["selected_model"] == "claude-opus-4-6"


def test_a_model_named_after_its_own_service_is_listed_by_its_full_name() -> None:
    clear_opencode_caches_for_tests()
    names = ("groq/compound", "compound", "vendor/one")
    models = [{"id": name, "providerID": "groq", "type": "chat", "limit": {"context": 1000 + at}} for at, name in enumerate(names)]
    for catalog in (
        parse_opencode_model_catalog_json(json.dumps({"data": models})),
        parse_opencode_models_list_text("".join(f"groq/{name}\n" for name in names)),
    ):
        listed = catalog["model_options_by_provider"]["groq"]
        assert [model["id"] for model in listed] == ["groq/groq/compound", "compound", "vendor/one"]
        assert [model["label"] for model in listed] == list(names)
    windows = [get_opencode_model_context_window(name, "groq") for name in ("groq/groq/compound", "compound", "groq/compound")]
    assert windows == [1000, 1001, 1001]
    clear_opencode_caches_for_tests()


def test_a_catalog_read_right_after_a_configuration_change_is_not_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clear_opencode_caches_for_tests()
    cli = _write_fake_cli(tmp_path / "bin" / "opencode", "opencode v2.5.1")
    settings = tmp_path / "config" / "opencode" / "opencode.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(opencode_cli, "require_opencode_v2_executable", lambda _path: None)
    listed = iter(["old/one", "new/one", "new/two", "new/three"])

    def run(command, **_kwargs):
        if command[-1] == "/api/model":
            return subprocess.CompletedProcess(command, 1, b"", b"")
        return subprocess.CompletedProcess(command, 0, next(listed).encode(), b"")

    monkeypatch.setattr(opencode_cli.subprocess, "run", run)
    long_ago = time.time() - 60
    os.utime(cli, (long_ago, long_ago))

    def models():
        catalog = opencode_cli.discover_opencode_catalog(str(cli), str(tmp_path))
        return [f"{name}/{item['id']}" for name, items in catalog["model_options_by_provider"].items() for item in items]

    # The background service may still answer with the configuration from before the change.
    assert [models(), models()] == [["old/one"], ["new/one"]]
    os.utime(settings, (long_ago, long_ago))
    assert [models(), models()] == [["new/two"], ["new/two"]]
    assert opencode_cli.known_opencode_models() == opencode_cli.known_opencode_models(current=True) == {"new": {"two"}}
    settings.write_text('{"model": "new/one"}', encoding="utf-8")
    assert [opencode_cli.known_opencode_models(current=current) for current in (False, True)] == [{"new": {"two"}}, {}]
    clear_opencode_caches_for_tests()


@pytest.mark.parametrize(("second", "depths"), [
    ([("opencode", "big-pickle", []), ("gate", "glm-5.4", ["low", "max"])], ["low", "max"]),
    # For a moment a service that has just started knows only OpenCode's own models. The names alone then say
    # nothing about depths.
    ([("opencode", "big-pickle", [])], None),
])
def test_a_service_that_has_just_started_is_asked_again_for_the_depths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, second, depths) -> None:
    clear_opencode_caches_for_tests()
    cli = _write_fake_cli(tmp_path / "bin" / "opencode", "opencode v2.5.1")
    monkeypatch.setattr(opencode_cli, "require_opencode_v2_executable", lambda _path: None)
    answers = iter([[], second])

    def run(command, **_kwargs):
        if command[-1] != "/api/model":
            return subprocess.CompletedProcess(command, 0, b"opencode/big-pickle\ngate/glm-5.4\n", b"")
        models = [
            {"providerID": provider, "id": model, "variants": [{"id": depth} for depth in variants]}
            for provider, model, variants in next(answers)
        ]
        return subprocess.CompletedProcess(command, 0, json.dumps({"data": models}).encode(), b"")

    monkeypatch.setattr(opencode_cli.subprocess, "run", run)
    catalog = opencode_cli.discover_opencode_catalog(str(cli), str(tmp_path))
    if depths is None:
        assert catalog["names_only"] and opencode_cli._fallback_opencode_catalog({"provider": "gate", "model": "glm-5.4"})["names_only"]
        depths = ["minimal", "low", "medium", "high", "xhigh", "max"]
    else:
        assert "names_only" not in catalog
    assert catalog["model_options_by_provider"]["gate"][0]["reasoning_efforts"] == depths
    clear_opencode_caches_for_tests()


def test_command_builder_permissions_and_unsafe_clamping(tmp_path: Path) -> None:
    clear_opencode_caches_for_tests()
    v2_bin = _write_fake_cli(tmp_path / "opencode-cli", "opencode v2.5.1")

    assert format_opencode_model_spec({"provider": "openai", "model": "gpt-6.2-sol", "reasoning_effort": "xhigh"}) == "openai/gpt-6.2-sol#xhigh"
    assert format_opencode_model_spec({"provider": "openai", "model": "openai/gpt-6.2-sol#high", "reasoning_effort": None}) == "openai/gpt-6.2-sol#high"
    # A name that begins with its service is a full one, also where the vendor calls its own model so.
    for model in ("openrouter/openai/gpt-6.2-sol", "openrouter/auto", "openrouter/openrouter/auto"):
        assert {format_opencode_model_spec({"provider": provider, "model": model}) for provider in ("openrouter", None)} == {model}

    with pytest.raises(ValueError, match="--orbit-"):
        coerce_param_value("opencode", "extra_args", ["--orbit-opencode-archived"])

    unsafe_cfg = CliParamsConfig.from_dict({
        "opencode": {
            "provider": "anthropic",
            "model": "claude-sonnet-4-6",
            "reasoning_effort": "high",
            "yolo": True,
            "extra_args": ["--auto", "--server=http://evil:1234", "--agent", "build"],
        }
    })
    clamped = clamp_unsafe_cli_params(unsafe_cfg, allow_unsafe_cli=False)
    assert clamped.opencode["yolo"] is False
    assert clamped.opencode["extra_args"] == ["--agent", "build"]

    safe_env: dict[str, str] = {}
    safe_cmd, use_stdin = build_cli_command(
        cli_type="opencode",
        resolved_cli=str(v2_bin),
        user_text="explain repo",
        env=safe_env,
        params_config=clamped,
        session_id="ses_existing123",
    )
    assert use_stdin is True
    assert "--standalone" in safe_cmd
    assert "--auto" not in safe_cmd
    assert ["--model", "anthropic/claude-sonnet-4-6#high"] == safe_cmd[safe_cmd.index("--model") : safe_cmd.index("--model") + 2]
    assert ["--session", "ses_existing123"] == safe_cmd[safe_cmd.index("--session") : safe_cmd.index("--session") + 2]

    safe_doc = json.loads(safe_env["OPENCODE_CONFIG_CONTENT"])
    perm_tuples = [(r["action"], r["resource"], r["effect"]) for r in safe_doc["permissions"]]
    assert ("edit", "*", "deny") in perm_tuples
    assert ("shell", "*", "deny") in perm_tuples
    assert ("question", "*", "deny") in perm_tuples
    assert ("tcb-cluster_*", "*", "allow") in perm_tuples
    assert ("tcb-remote_*", "*", "allow") in perm_tuples

    yolo_env: dict[str, str] = {}
    yolo_cfg = CliParamsConfig.from_dict({"opencode": {"yolo": True}})
    yolo_cmd, _ = build_cli_command(
        cli_type="opencode",
        resolved_cli=str(v2_bin),
        user_text="fix bug",
        env=yolo_env,
        params_config=yolo_cfg,
    )
    assert "--auto" in yolo_cmd
    yolo_doc = json.loads(yolo_env["OPENCODE_CONFIG_CONTENT"])
    yolo_perms = [(r["action"], r["effect"]) for r in yolo_doc["permissions"]]
    assert ("question", "deny") in yolo_perms
    assert ("edit", "deny") not in yolo_perms

    # A cluster child keeps both denials, even with yolo; the last matching rule wins.
    child_env: dict[str, str] = {}
    child_cfg = CliParamsConfig.from_dict({"opencode": {"extra_args": ["--orbit-opencode-no-subagents"]}})
    child_cmd, _ = build_cli_command(
        cli_type="opencode",
        resolved_cli=str(v2_bin),
        user_text="fix bug",
        env=child_env,
        params_config=child_cfg,
    )
    assert "--orbit-opencode-no-subagents" not in child_cmd
    child_perms = [(r["action"], r["effect"]) for r in json.loads(child_env["OPENCODE_CONFIG_CONTENT"])["permissions"]]
    assert ("subagent", "deny") in child_perms
    assert [effect for action, effect in child_perms if action == "tcb-cluster_*"][-1] == "deny"


def test_stream_parser_and_live_trace_adapter_handle_multistep_reasoning_and_tools() -> None:
    lines = [
        json.dumps({"type": "step_start", "sessionID": "ses_oc_1", "part": {"id": "prt_s1", "type": "step-start"}}),
        # Encrypted empty reasoning must not emit an empty trace card or retain encrypted blobs.
        json.dumps({
            "type": "reasoning",
            "sessionID": "ses_oc_1",
            "part": {"id": "prt_r_enc", "type": "reasoning", "text": "", "metadata": {"reasoningEncryptedContent": "SECRET_BLOB"}},
        }),
        json.dumps({
            "type": "reasoning",
            "sessionID": "ses_oc_1",
            "part": {"id": "prt_r_vis", "type": "reasoning", "text": "先读取配置文件确认端口。", "metadata": {"reasoningEncryptedContent": "SECRET_BLOB"}},
        }),
        json.dumps({"type": "text", "sessionID": "ses_oc_1", "part": {"id": "prt_t1", "type": "text", "text": "我来检查一下配置。"}}),
        json.dumps({
            "type": "tool_use",
            "sessionID": "ses_oc_1",
            "part": {
                "partID": "prt_tool1",
                "id": "call_read_1",
                "tool": "read",
                "type": "tool",
                "state": {"status": "completed", "title": "Read config.py", "input": {"path": "bot/config.py"}, "output": "WEB_PORT = 8765"},
            },
        }),
        json.dumps({
            "type": "step_finish",
            "sessionID": "ses_oc_1",
            "part": {
                "id": "prt_f1",
                "type": "step-finish",
                "reason": "tool-calls",
                "cost": 0.012,
                "tokens": {"input": 18000, "output": 80, "reasoning": 25, "cache": {"read": 2000, "write": 0}},
            },
        }),
        json.dumps({"type": "step_start", "sessionID": "ses_oc_1", "part": {"id": "prt_s2", "type": "step-start"}}),
        json.dumps({"type": "text", "sessionID": "ses_oc_1", "part": {"id": "prt_t2", "type": "text", "text": "默认端口为 8765。"}}),
        json.dumps({
            "type": "step_finish",
            "sessionID": "ses_oc_1",
            "part": {
                "id": "prt_f2",
                "type": "step-finish",
                "reason": "stop",
                "cost": 0.008,
                "tokens": {"input": 150, "output": 20, "reasoning": 5, "cache": {"read": 0, "write": 0}},
            },
        }),
    ]
    raw_stream = "\n".join(lines) + "\n"

    parser = OpenCodeJsonStreamParser(raw_tail_max_bytes=65536, final_text_max_bytes=65536)
    for ln in lines:
        parser.consume_line(ln)
    res = parser.result()

    assert res.session_id == "ses_oc_1"
    assert res.terminal_status == "completed"
    assert res.terminal_error is None
    # Final reply is step 2's answer without repeating step 1's commentary.
    assert res.final_text == "默认端口为 8765。"
    assert res.reported_cost == {"models": [], "total": 0.02, "currency": "USD"}
    assert res.terminal_usage is not None
    assert res.terminal_usage["input_tokens"] == 18150
    # OpenCode states the thinking apart, but it is billed as output.
    assert res.terminal_usage["output_tokens"] == 130
    assert res.terminal_usage["context_occupancy_tokens"] == 20105
    assert parse_cli_prompt_output(raw_stream, "opencode") == "默认端口为 8765。"
    assert parse_opencode_json_output(raw_stream).final_text == "默认端口为 8765。"

    trace_state = create_stream_trace_state("opencode")
    trace_events = consume_stream_trace_chunk("opencode", raw_stream, trace_state)
    assert "SECRET_BLOB" not in json.dumps(trace_events)
    kinds = [(ev["kind"], ev["summary"]) for ev in trace_events]
    assert kinds == [
        ("reasoning", "先读取配置文件确认端口。"),
        ("commentary", "我来检查一下配置。"),
        ("tool_call", "bot/config.py"),
        ("tool_result", "WEB_PORT = 8765"),
    ]


@pytest.mark.asyncio
async def test_cluster_and_remote_mcp_injection_and_git_commit_support(tmp_path: Path) -> None:
    clear_opencode_caches_for_tests()
    workspace = tmp_path / f"ws-{uuid.uuid4().hex}"
    workspace.mkdir(parents=True, exist_ok=True)
    v2_bin = _write_fake_cli(tmp_path / "opencode-cli", "opencode v2.5.1")

    profile = BotProfile(
        alias="main",
        cli_type="opencode",
        cli_path=str(v2_bin),
        working_dir=str(workspace),
        remote_workspace={"connection_id": "conn_1", "host": "10.0.0.2", "port": 22, "username": "dev", "root": "/srv/app"},
        cluster=normalize_bot_cluster_config({
            "enabled": True,
            "tier_configs": {
                "low": {"cli_type": "opencode", "provider": "openai", "model": "gpt-6.2-sol", "reasoning_effort": "low"},
            },
        }),
    )

    remote_cfg = prepare_remote_chat(profile, base_url="http://127.0.0.1:8765")
    injected_params = api_service._cluster_mcp_injected_params(profile, profile.cli_params)
    values = injected_params.to_dict()
    values["opencode"]["extra_args"] = [*values["opencode"]["extra_args"], *remote_cfg.cli_args("opencode")]
    combined_params = CliParamsConfig.from_dict(values)

    env: dict[str, str] = {}
    cmd, _ = build_cli_command(
        cli_type="opencode",
        resolved_cli=str(v2_bin),
        user_text="delegate work",
        env=env,
        params_config=combined_params,
    )
    assert "--orbit-opencode-mcp" not in cmd
    assert "--archived" not in cmd  # Main conversation stays visible in OpenCode Desktop.

    doc = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert doc["snapshots"] is False
    servers = doc["mcp"]["servers"]
    assert set(servers) == {"tcb-cluster", "tcb-remote"}
    assert servers["tcb-cluster"]["codemode"] is False
    assert servers["tcb-cluster"]["protocol"] == "legacy"
    assert servers["tcb-remote"]["codemode"] is False
    assert servers["tcb-remote"]["protocol"] == "legacy"

    # Cluster child execution automatically adds --archived so child worker sessions do not flood Desktop.
    child_exec = resolve_cluster_execution(profile, "low")
    child_profile = api_service._cluster_execution_profile(profile, child_exec)
    assert ORBIT_OPENCODE_ARCHIVED_FLAG in child_profile.cli_params.opencode["extra_args"]
    child_cmd, _ = build_cli_command(
        cli_type="opencode",
        resolved_cli=str(v2_bin),
        user_text="child task",
        env={},
        params_config=child_profile.cli_params,
    )
    assert "--archived" in child_cmd
    assert ["--model", "openai/gpt-6.2-sol#low"] == child_cmd[child_cmd.index("--model") : child_cmd.index("--model") + 2]

    # Git commit message CLI accepts OpenCode (unlike DeepSeek/Antigravity).
    local_profile = BotProfile(alias="main", cli_type="opencode", cli_path=str(v2_bin), working_dir=str(workspace))
    manager = MultiBotManager(local_profile, str(tmp_path / "bots.json"))
    git_cfg = await manager.set_git_commit_cli_config("main", method="cli", cli_type="opencode", cli_path=str(v2_bin))
    assert git_cfg.cli_type == "opencode"


@pytest.mark.asyncio
async def test_opencode_large_tool_trace_and_multi_turn_resume(tmp_path: Path) -> None:
    """Regression: large (>8KB) tool_use/error payloads must stay dicts and never crash on turn 2."""
    clear_opencode_caches_for_tests()
    huge_output = "A" * 12_000
    huge_input = {"path": "big.txt", "blob": "B" * 10_000}

    trace_state = create_stream_trace_state("opencode")
    raw_large_lines = "\n".join([
        json.dumps({"type": "step_start", "sessionID": "ses_oc_big", "part": {"id": "prt_s1", "type": "step-start"}}),
        json.dumps({
            "type": "tool_use",
            "sessionID": "ses_oc_big",
            "part": {
                "id": "prt_t1",
                "type": "tool",
                "tool": "read",
                "state": {"status": "completed", "title": "big.txt", "input": huge_input, "output": huge_output},
            },
        }),
        json.dumps({
            "type": "error",
            "sessionID": "ses_oc_big",
            "error": {"message": "E" * 9_000},
        }),
    ]) + "\n"
    large_events = consume_stream_trace_chunk("opencode", raw_large_lines, trace_state)
    assert [ev["kind"] for ev in large_events] == ["tool_call", "tool_result", "error"]
    assert isinstance(large_events[0]["payload"], dict)
    assert large_events[0]["payload"]["step"] == 1
    assert large_events[0]["payload"]["part_id"] == "prt_t1"
    assert isinstance(large_events[1]["payload"], dict)
    assert large_events[1]["payload"]["output"] == huge_output
    assert isinstance(large_events[2]["payload"], dict)

    # Full 2-turn stream_chat test verifying session resume (--session) and large tool output on turn 2.
    workspace = tmp_path / f"ws-resume-{uuid.uuid4().hex}"
    workspace.mkdir(parents=True, exist_ok=True)
    args_log = tmp_path / "opencode_invocations.jsonl"
    py_script = tmp_path / "fake_opencode_cli.py"
    py_script.write_text(
        "\n".join([
            "import json, sys",
            f"LOG = {str(args_log)!r}",
            "argv = sys.argv[1:]",
            "if '--version' in argv:",
            "    print('opencode v2.5.1')",
            "    sys.exit(0)",
            "prompt = sys.stdin.read().strip()",
            "with open(LOG, 'a', encoding='utf-8') as f:",
            "    f.write(json.dumps({'argv': argv, 'prompt': prompt}) + '\\n')",
            "if '--session' not in argv:",
            "    sid = 'ses_oc_resume_1'",
            "    events = [",
            "        {'type': 'step_start', 'sessionID': sid, 'part': {'id': 'p1', 'type': 'step-start'}},",
            "        {'type': 'text', 'sessionID': sid, 'part': {'id': 'p2', 'type': 'text', 'text': '第一轮回复'}},",
            "        {'type': 'step_finish', 'sessionID': sid, 'part': {'id': 'p3', 'type': 'step-finish', 'reason': 'stop', 'tokens': {'input': 100, 'output': 20, 'reasoning': 0, 'cache': {'read': 0, 'write': 0}}}},",
            "    ]",
            "else:",
            "    sid = argv[argv.index('--session') + 1]",
            "    events = [",
            "        {'type': 'step_start', 'sessionID': sid, 'part': {'id': 'p10', 'type': 'step-start'}},",
            "        {'type': 'tool_use', 'sessionID': sid, 'part': {'id': 'p11', 'type': 'tool', 'tool': 'read', 'state': {'status': 'completed', 'title': 'huge.log', 'input': {'path': 'huge.log'}, 'output': 'X' * 15000}}},",
            "        {'type': 'step_finish', 'sessionID': sid, 'part': {'id': 'p12', 'type': 'step-finish', 'reason': 'tool-calls', 'tokens': {'input': 500, 'output': 40, 'reasoning': 0, 'cache': {'read': 100, 'write': 0}}}},",
            "        {'type': 'step_start', 'sessionID': sid, 'part': {'id': 'p13', 'type': 'step-start'}},",
            "        {'type': 'text', 'sessionID': sid, 'part': {'id': 'p14', 'type': 'text', 'text': '第二轮回复完成'}},",
            "        {'type': 'step_finish', 'sessionID': sid, 'part': {'id': 'p15', 'type': 'step-finish', 'reason': 'stop', 'tokens': {'input': 600, 'output': 30, 'reasoning': 0, 'cache': {'read': 200, 'write': 0}}}},",
            "    ]",
            "for ev in events:",
            "    print(json.dumps(ev, ensure_ascii=False), flush=True)",
        ]) + "\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        cli_wrapper = tmp_path / "fake-opencode.cmd"
        cli_wrapper.write_text(f'@echo off\n"{sys.executable}" "{py_script}" %*\n', encoding="utf-8")
    else:
        cli_wrapper = tmp_path / "fake-opencode"
        cli_wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" "$@"\n', encoding="utf-8")
        cli_wrapper.chmod(0o755)

    profile = BotProfile(alias="main", cli_type="opencode", cli_path=str(cli_wrapper), working_dir=str(workspace))
    manager = MultiBotManager(profile, str(tmp_path / "bots-resume.json"))

    turn1_events = [
        ev async for ev in api_service.stream_chat(manager, "main", 1, "第一句")
    ]
    done1 = [ev for ev in turn1_events if ev.get("type") == "done"][-1]
    assert done1["message"]["state"] == "done"
    assert done1["message"]["meta"]["completion_state"] == "completed"
    assert done1["output"] == "第一轮回复"

    turn2_events = [
        ev async for ev in api_service.stream_chat(manager, "main", 1, "第二句")
    ]
    done2 = [ev for ev in turn2_events if ev.get("type") == "done"][-1]
    assert done2["message"]["state"] == "done"
    assert done2["message"]["meta"]["completion_state"] == "completed"
    assert done2["output"] == "第二轮回复完成"

    logged = [json.loads(line) for line in args_log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(logged) == 2
    assert "--session" not in logged[0]["argv"]
    assert ["--session", "ses_oc_resume_1"] == logged[1]["argv"][logged[1]["argv"].index("--session") : logged[1]["argv"].index("--session") + 2]
