from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

from bot.benchmarks.adapters.commands import build_command
from bot.benchmarks.adapters.diagnostics import error_summary
from bot.benchmarks.adapters.protocol import Stream, identity_mismatch
from bot.benchmarks.adapters.runner import CliAdapter
from bot.benchmarks.contracts import QuestionInput
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import TargetSnapshot
from bot.benchmarks.sandbox.project import ToolServer
from bot.benchmarks.targets import Target, TargetChoice
from bot.benchmarks import workspace as workspaces
from bot.benchmarks.workspace import clear_leftovers, workspace
from bot.cli_params import CliParamsConfig
from tests.benchmark_fakes import acp_log, write_fake_acp_cli, write_fake_cli

TEXT = QuestionInput("What is shown?", ())
IMAGE = QuestionInput("What is shown?", (("image.png", b"png"),))


@pytest.fixture(autouse=True)
def harness_home(tmp_path, monkeypatch):
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh"))
    return tmp_path / "dsh"


def target(kind: str, cli="cli", *, profile="standardized", model="demo", **fields) -> Target:
    snapshot = TargetSnapshot(
        kind, "a"*64, "b"*64, "official", cli_version="1.0.0", requested_model=model, effective_model=model,
        requested_effort="high", effective_effort="high", capabilities=("text", "native_image", "observed_tools"),
    )
    return Target(TargetChoice(kind), snapshot, profile, str(cli), CliParamsConfig(), True, **{
        "priced": True, "route": ("official", model) if kind == "deepseek" else None,
        "disabled_rows": ("tool-bash", "tool-fs") if kind == "deepseek" else (), **fields,
    })


async def ask(tmp_path, t: Target, inputs=TEXT, timeout: float = 10, emit=lambda _: None):
    with workspace() as root:
        return await CliAdapter(t, emit).run_turn(build_command(t, inputs, root), root, "test.benchmark", timeout)


def finish(t: Target, events, code: int | None = 0, stderr="", least_input=0, **kwargs):
    stream = Stream(t, lambda _: None, least_input=least_input)
    for event in events:
        stream.consume(json.dumps(event))
    return stream.finish(code, stderr, **kwargs)


def codex_events(answer="ANSWER: 1"):
    return [
        {"type": "thread.started", "thread_id": "t1"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ]


def claude_events(answer="ANSWER: 1", **result):
    usage = {"input_tokens": 3, "output_tokens": 4}
    return [
        {"type": "system", "subtype": "init", "session_id": "s1", "model": "demo"},
        {"type": "assistant", "message": {
            "id": "m1", "model": "demo", "content": [{"type": "text", "text": answer}], "usage": usage}},
        {"type": "result", "result_index": 0, "result": answer, "usage": usage, **result},
        {"type": "result", "result_index": 0, "result": answer, "usage": usage, **result},
    ]


def deepseek_events(answer="ANSWER: 1", reason="completed"):
    return [
        {"type": "orbit_model", "provider": "official", "model": "demo"},
        {"type": "session", "sessionId": "s1"},
        {"type": "status", "phase": "step_end", "turn": 1, "step": 1,
         "usage": {"inputTokens": 3, "outputTokens": 4}},
        {"type": "status", "phase": "turn_end", "reason": {"kind": reason}},
        {"type": "final", "text": answer},
    ]


def test_commands_reuse_orbit_builders_and_keep_input_out_of_argv(tmp_path):
    for kind, expected in (("codex", "--image"), ("claude", "--input-format"), ("deepseek", "acp")):
        with workspace() as root:
            command = build_command(target(kind), IMAGE, root)
            assert "What" not in " ".join(command.argv)
            assert expected in command.argv
            assert (root / "input" / "image.png").read_bytes() == b"png"
            if kind == "codex":
                assert "What" in command.payload
                assert "--sandbox" in command.argv and "read-only" in command.argv
            if kind == "claude":
                assert json.loads(command.payload)["message"]["content"][1]["type"] == "image"
            if kind == "deepseek":
                patch = json.loads((root / "no-tools.json").read_text())
                assert patch[0]["config"] == {"provider": "official", "model": "demo", "reasoningEffort": "high"}
                assert patch[1:] and all(row["disabled"] for row in patch[1:])
                assert command.prompt_blocks[1]["type"] == "image"
                assert command.prompt_blocks[1]["mimeType"] == "image/png"
                assert command.env["DSH_PERMISSION_MODE"] == "read-only"


def test_a_call_goes_on_in_its_session_without_the_question(tmp_path):
    ending = {
        "codex": ["resume", "s1", "-"], "claude": ["-r", "s1"], "deepseek": ["--session-id", "s1", "-"], "antigravity": ["--conversation", "s1"],
    }
    for kind, expected in ending.items():
        for server in (None, ToolServer("docker", ())):
            with workspace() as root:
                build_command(target(kind), IMAGE, root)
                command = build_command(target(kind), IMAGE, root, server, "s1")
                argv = " ".join(command.argv)
                assert f" {' '.join(expected)}" in argv and "--image" not in argv and command.prompt_blocks is None
                sent = json.loads(command.payload)["message"]["content"] if kind in ("claude", "antigravity") else command.payload
                assert (sent if isinstance(sent, str) else sent[0]["text"]).strip() == "Continue."
                # Nothing about the tools of the model may change with the session.
                assert ("docker" in argv + "".join(path.read_text() for path in root.rglob("*") if path.suffix in (".json", ".md"))) == bool(server)


def test_a_project_brings_its_own_tools_and_leaves_all_others_out(tmp_path):
    server = ToolServer("docker", ("exec", "orbit", "--seconds", "60"))
    for kind in ("codex", "claude", "deepseek"):
        with workspace() as root:
            command = build_command(target(kind), TEXT, root, server)
            argv = " ".join(command.argv)
            assert command.works and "What" not in argv
            if kind == "codex":
                assert 'mcp_servers.project.command="docker"' in argv
                assert 'mcp_servers.project.args=["exec", "orbit", "--seconds", "60"]' in argv
                assert "features.shell_tool=false" in argv and "--ignore-user-config" in argv
            if kind == "claude":
                # Safe mode would leave the server out as well.
                assert "--restricted" in command.argv and "--safe-mode" not in command.argv
                assert command.argv[command.argv.index("--tools") + 1] == ""
                assert command.argv[command.argv.index("--allowedTools") + 1] == "mcp__project"
                servers = json.loads((root / "tools.json").read_text())["mcpServers"]
                assert servers["project"]["args"] == list(server.arguments) and len(servers) == 1
            if kind == "deepseek":
                patch = json.loads((root / "no-tools.json").read_text())
                (added,), = [row["insert"] for row in patch if "insert" in row]
                assert (added["config"]["command"], added["config"]["serverName"]) == ("docker", "project")
                assert [row["id"] for row in patch if row.get("disabled")] == ["tool-bash", "tool-fs"]
    # A server of the user with this name would be switched off, and ours with it.
    with workspace() as root, pytest.raises(BenchmarkError) as caught:
        build_command(target("codex", profile="existing", disabled_rows=("project",)), TEXT, root, server)
    assert caught.value.code == "benchmark_policy_unavailable"


@pytest.mark.parametrize("profile", ["standardized", "existing"])
def test_harness_text_question_uses_the_reporting_cli_without_tools(tmp_path, profile):
    with workspace() as root:
        command = build_command(target("deepseek", profile=profile), TEXT, root)
        assert command.prompt_blocks is None and "headless" in command.argv
        patch = json.loads(open(command.argv[command.argv.index("--patch") + 1]).read())
        assert {row["id"] for row in patch if row["disabled"]} == {"tool-bash", "tool-fs"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "events"), [
    ("codex", codex_events()), ("claude", claude_events()), ("deepseek", deepseek_events()),
])
async def test_fake_cli_invocations_use_shared_stream_parsers(tmp_path, kind, events):
    result = await ask(tmp_path, target(kind, write_fake_cli(tmp_path, kind, events=events)))
    assert (result.status, result.answer) == ("completed", "ANSWER: 1")
    assert (result.metrics.input_tokens, result.metrics.output_tokens) == (3, 4)
    assert result.metrics.usage_complete and not result.metrics.identity_mismatch


def test_protocol_rejects_events_after_codex_terminal_and_requires_deepseek_end():
    with pytest.raises(BenchmarkError):
        finish(target("codex"), [*codex_events(), {"type": "item.completed", "item": {"type": "agent_message", "text": "late"}}])
    result = finish(target("deepseek"), deepseek_events()[:-1])
    assert (result.status, result.metrics.error_code) == ("cli_error", "incomplete_protocol")


@pytest.mark.parametrize(("kind", "events"), [
    ("deepseek", deepseek_events(reason="max-tokens")), ("claude", claude_events(stop_reason="max_tokens")),
])
def test_answer_cut_off_by_the_model_limit_is_not_graded(kind, events):
    result = finish(target(kind), events)
    assert (result.status, result.metrics.error_code) == ("cli_error", "model_token_limit")
    assert result.metrics.output_truncated


@pytest.mark.parametrize(("kind", "events", "code", "stderr", "message"), [
    ("codex", [*codex_events()[:1], {"type": "turn.failed", "error": {"message": "stream disconnected"}}], 1, "noise", "stream disconnected"),
    ("codex", codex_events()[:1], 1, "start\n\nerror: unexpected argument\n", "start\nerror: unexpected argument"),
    ("codex", codex_events()[:1], 3, "", "退出代码 3"),
    # The reason says it all, and an answer needs none.
    ("claude", claude_events(stop_reason="max_tokens"), 0, "noise", ""),
    ("codex", codex_events(), 0, "noise", ""),
])
def test_a_failed_call_says_why_in_the_words_of_the_cli(kind, events, code, stderr, message):
    assert finish(target(kind), events, code, stderr).message == message


def test_a_stored_failure_holds_no_credentials_and_is_never_long():
    env = {"SOME_API_KEY": "plainvalue", "HOME": "/home/someone"}
    text = ("\x1b[31m401\x1b[0m plainvalue at /home/someone\nIncorrect API key provided: ab12cd34ef56.xy, see sk-proj-abcdefgh1234\n"
            "Authorization: Bearer abcdefgh.ijkl\nhttps://user:pass@host/v1?api_key=short1 {\"apiKey\": \"q1w2e3r4t5\"}\nlimit 200000 tokens: 215,000")
    kept = error_summary(text, env)
    for secret in ("plainvalue", "ab12cd34", "abcdefgh", "ijkl", "user:pass", "short1", "q1w2e3", "\x1b"):
        assert secret not in kept
    assert "401" in kept and "at /home/someone" in kept and "limit 200000 tokens: 215,000" in kept
    long = error_summary("first " + "x" * 9_000 + " last", {})
    assert len(long) < 2_100 and long.startswith("first") and long.endswith("last")
    assert error_summary(" \n", {}) is None


@pytest.mark.asyncio
async def test_what_the_cli_said_goes_with_the_measurements(tmp_path):
    failed = [*codex_events()[:1], {"type": "turn.failed", "error": {"message": "refused key sk-abcdefgh1234"}}]
    assert (await ask(tmp_path, target("codex", write_fake_cli(tmp_path, "codex", events=failed)))).metrics.error_summary == "refused key [REDACTED]"
    missing = await ask(tmp_path, target("codex", tmp_path / "gone"))
    assert missing.metrics.error_code == "cli_launch_failed" and "gone" in missing.metrics.error_summary


def test_harness_output_counts_as_cut_off_only_when_its_answer_is():
    events = deepseek_events()
    # The Harness prints at most a part of a long reasoning.
    events.insert(2, {"type": "thinking", "text": "First", "truncated": True})
    result = finish(target("deepseek"), events)
    assert (result.status, result.answer, result.metrics.output_truncated) == ("completed", "ANSWER: 1", False)
    events[-1]["truncated"] = True
    cut = finish(target("deepseek"), events)
    assert (cut.status, cut.metrics.error_code) == ("cli_error", "benchmark_output_limit")
    assert cut.metrics.output_truncated


@pytest.mark.parametrize(("kind", "events", "thought"), [
    ("codex", codex_events, {"type": "item.completed", "item": {"type": "reasoning", "text": "Hm. " * 200}}),
    ("claude", claude_events, {"type": "stream_event", "event": {
        "type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "Hm. " * 200}}}),
])
def test_only_a_cut_in_the_answer_itself_voids_it_however_long_the_model_thinks(monkeypatch, kind, events, thought):
    monkeypatch.setattr("bot.benchmarks.adapters.protocol.MAX_KEPT", 2_000)
    first, *rest = events()
    result = finish(target(kind), [first, *[thought] * 10, *rest])
    assert (result.status, result.answer, result.metrics.output_truncated) == ("completed", "ANSWER: 1", False)
    cut = finish(target(kind), events("x" * 3_000))
    assert (cut.status, cut.metrics.error_code, cut.metrics.output_truncated) == ("cli_error", "benchmark_output_limit", True)


@pytest.mark.parametrize(("wanted", "actual", "differs"), [
    ("opus", "claude-opus-5-6", False), ("opus", "claude-sonnet-5-6", True), ("default", "claude-opus-5-6", False),
    ("claude-opus-5-6[1m]", "claude-opus-5-6", False), ("claude-haiku-5-5", "claude-haiku-5-5-20261101", False),
    ("claude-opus-5-6", "claude-opus-5-5", True), ("claude-opus-5", "claude-opus-5-6", True),
])
def test_reported_model_matches_aliases_and_dated_versions(wanted, actual, differs):
    assert identity_mismatch(target("claude", model=wanted), None, actual) is differs


def test_cost_follows_the_rules_of_a_chat_turn():
    codex = target("codex", model="gpt-6.3-astra")
    result = finish(codex, codex_events())
    assert result.cost["total"] > 0 and not result.cost.get("is_partial")
    assert float(result.metrics.cost_amount) == pytest.approx(result.cost["total"])
    # A third-party service has prices of its own.
    assert finish(replace(codex, priced=False), codex_events()).cost is None

    claude = target("claude", model="claude-haiku-4-5")
    reported = finish(claude, claude_events(model_usage_since_last_result={"claude-haiku-4-5": {"costUSD": 0.25}}))
    # The repeated result event counts once.
    assert (reported.cost["source"], reported.cost["total"]) == ("claude_reported", 0.25)
    assert not reported.cost.get("is_partial")
    failed = finish(claude, claude_events(is_error=True, model_usage_since_last_result={"claude-haiku-4-5": {"costUSD": 0.25}}))
    assert failed.status == "cli_error" and failed.cost["total"] == 0.25 and failed.cost["is_partial"]
    # The model that answered was paid for, whichever was asked for.
    assert reported.metrics.identity_mismatch
    events = claude_events()[:2]
    events[1]["message"]["model"] = "claude-haiku-4-5"
    stopped = finish(claude, events, None, status="model_timeout", error="question_timeout")
    assert stopped.cost["total"] > 0 and stopped.cost["is_partial"]


@pytest.mark.asyncio
async def test_image_question_over_acp_reports_the_model_the_harness_used(tmp_path):
    cli = write_fake_acp_cli(tmp_path, sleep=.5)
    before = time.time() * 1000
    result = await ask(tmp_path, target("deepseek", cli), IMAGE)
    assert (result.status, result.answer) == ("completed", "ANSWER: 1")
    assert (result.metrics.reported_provider, result.metrics.reported_model) == ("official", "demo")
    # Stamped when the first text arrived, not when the turn ended.
    assert result.metrics.first_response_at - before < result.metrics.duration_ms - 400
    methods = [message.get("method") for message in acp_log(cli)]
    assert methods == ["initialize", "session/new", "session/set_config_option", "session/set_config_option",
                       "session/prompt", "session/close"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("options", "expected"), [
    ({"stop": "max_tokens"}, ("cli_error", "model_token_limit")),
    ({"stop": "cancelled"}, ("cli_error", "incomplete_protocol")),
    ({"error": "turn failed: 402 Insufficient Balance"}, ("provider_error", "cli_balance")),
    ({"error": "turn failed: something else"}, ("cli_error", "cli_failed")),
    ({"image": False}, ("unsupported", "requires_native_image")),
])
async def test_acp_turn_that_did_not_end_well_is_never_graded(tmp_path, options, expected):
    cli = write_fake_acp_cli(tmp_path, **options)
    result = await ask(tmp_path, target("deepseek", cli), IMAGE)
    assert (result.status, result.metrics.error_code) == expected
    assert result.metrics.error_summary == options.get("error")
    if options == {"image": False}:
        assert "session/prompt" not in [message.get("method") for message in acp_log(cli)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("offered", "outcome"), [
    ([{"optionId": "yes", "kind": "allow_once"}, {"optionId": "no", "kind": "reject_once"}],
     {"outcome": "selected", "optionId": "no"}),
    ([{"optionId": "yes", "kind": "allow_always"}], {"outcome": "cancelled"}),
])
async def test_acp_permission_request_is_always_refused(tmp_path, offered, outcome):
    cli = write_fake_acp_cli(tmp_path, permission=offered)
    # Both profiles run without tools.
    await ask(tmp_path, target("deepseek", cli, profile="existing"), IMAGE)
    assert next(m for m in acp_log(cli) if m.get("id") == 900)["result"]["outcome"] == outcome


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "inputs"), [("codex", TEXT), ("deepseek", IMAGE)])
async def test_timeout_and_cancellation_end_the_call_with_their_own_status(tmp_path, monkeypatch, kind, inputs):
    monkeypatch.setattr("bot.benchmarks.adapters.acp._CLOSE_SECONDS", .1)
    cli = (write_fake_acp_cli(tmp_path, sleep=30) if kind == "deepseek" else
           write_fake_cli(tmp_path, kind, events=codex_events()[:1], sleep=30))
    t = target(kind, cli)
    result = await ask(tmp_path, t, inputs, timeout=1.5)
    assert (result.status, result.metrics.error_code) == ("model_timeout", "question_timeout")

    with workspace() as root:
        adapter, command = CliAdapter(t, lambda _: None), build_command(t, inputs, root)
        call = asyncio.create_task(adapter.run_turn(command, root, "test.cancel", 30))
        await asyncio.sleep(.5)
        adapter.cancel("interrupted", "host_interrupted")
        stopped = await asyncio.wait_for(call, 10)
        assert (stopped.status, stopped.metrics.error_code) == ("interrupted", "host_interrupted")
        # A stop that came first starts nothing.
        events = []
        early = CliAdapter(t, events.append)
        early.cancel()
        assert (await early.run_turn(command, root, "test.early", 30)).status == "cancelled"
        assert events == ["cancelled"]


def harness_session(home, folder: str, name: str):
    session = home / "sessions" / folder / name
    session.mkdir(parents=True)
    summary = home / "storages" / "session_projcache" / "sessions" / f"{name}.json"
    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_text("{}")
    return session, summary


@pytest.mark.asyncio
async def test_harness_history_keeps_only_other_sessions(tmp_path, harness_home):
    mine = harness_session(harness_home, "--home-user-project--", "mine")
    t = target("deepseek", write_fake_cli(tmp_path, "deepseek", events=deepseek_events()))
    with workspace() as root:
        asked = harness_session(harness_home, f"--tmp-{root.name}-work--", "asked")
        await CliAdapter(t, lambda _: None).run_turn(build_command(t, TEXT, root), root, "test.history", 10)
    assert all(path.exists() for path in mine) and not any(path.exists() for path in asked)


def test_only_old_leftovers_of_evaluations_are_removed(tmp_path, harness_home, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr("bot.benchmarks.workspace.get_benchmark_root", lambda: tmp_path / "app")
    old = [tmp_path / "orbit-benchmark-old", tmp_path / "app" / "work" / "orbit-benchmark-old"]
    kept = [tmp_path / "orbit-benchmark-new", tmp_path / "somebody-else"]
    for folder in (*old, *kept):
        (folder / "work").mkdir(parents=True)
    crashed = harness_session(harness_home, "--tmp-orbit-benchmark-old-work--", "crashed")
    running = harness_session(harness_home, "--tmp-orbit-benchmark-new-work--", "running")
    chat = harness_session(harness_home, "--home-user-project--", "chat")
    last_week = time.time() - 8 * 86_400
    for path in (*old, kept[1], crashed[0].parent, chat[0].parent):
        os.utime(path, (last_week, last_week))
    clear_leftovers()
    assert not any(path.exists() for path in (*old, *crashed))
    assert all(path.exists() for path in (*kept, *running, *chat))


def test_workspace_is_new_and_never_inside_the_program(tmp_path, monkeypatch):
    import tempfile

    with workspace() as root, workspace() as other:
        assert root != other and not list((root / "work").iterdir())
        (root / "work" / "left behind.txt").write_text("x", encoding="utf-8")
    assert not root.exists() and not other.exists()
    program = Path(workspaces.__file__).parents[2]
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(program / "tests"))
    monkeypatch.setattr("bot.benchmarks.workspace.get_benchmark_root", lambda: tmp_path / "app" / "benchmarks")
    with workspace() as root:
        assert root.parent == (tmp_path / "app" / "benchmarks" / "work").resolve()
