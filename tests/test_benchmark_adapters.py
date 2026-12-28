from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest

from bot.benchmarks.adapters.commands import build_command
from bot.benchmarks.adapters.fakes import write_fake_acp_cli, write_fake_cli
from bot.benchmarks.adapters.protocol import Stream
from bot.benchmarks.adapters.runner import CliAdapter
from bot.benchmarks.contracts import Asset, QuestionInput
from bot.benchmarks.records import TargetSnapshot
from bot.benchmarks.targets import Target, TargetChoice
from bot.benchmarks.workspace import workspace


def target(tmp_path, kind: str, *, profile="standardized", events=()):
    cli = write_fake_acp_cli(tmp_path) if kind == "deepseek" else write_fake_cli(tmp_path, kind, events=list(events))
    snap = TargetSnapshot(
        kind, "a"*64, "b"*64, "official", cli_version="1.0.0",
        requested_model="demo", effective_model="demo", requested_effort="high",
        effective_effort="high", capabilities=("text", "native_image", "observed_tools"),
    )
    from bot.cli_params import CliParamsConfig
    return Target(TargetChoice(kind), snap, profile, str(cli), CliParamsConfig(), True,
                  ("tool-bash", "tool-fs") if kind == "deepseek" else ())


def codex_events(answer="ANSWER: 1"):
    return [
        {"type": "thread.started", "thread_id": "t1"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ]


def claude_events(answer="ANSWER: 1"):
    return [
        {"type": "system", "subtype": "init", "session_id": "s1", "model": "demo"},
        {"type": "assistant", "message": {"id": "m1", "model": "demo", "content": [{"type": "text", "text": answer}]}},
        {"type": "result", "result_index": 0, "result": answer, "usage": {"input_tokens": 3, "output_tokens": 4}},
        {"type": "result", "result_index": 0, "result": answer, "usage": {"input_tokens": 3, "output_tokens": 4}},
    ]


def deepseek_events(answer="ANSWER: 1"):
    return [
        {"type": "session", "sessionId": "s1"},
        {"type": "status", "phase": "step_end", "turn": 1, "step": 1,
         "usage": {"inputTokens": 3, "outputTokens": 4}},
        {"type": "status", "phase": "turn_end", "reason": {"kind": "completed"}},
        {"type": "final", "text": answer},
    ]


def test_commands_reuse_orbit_builders_and_keep_input_out_of_argv(tmp_path):
    image = QuestionInput("What is shown?", (("image.png", b"png"),))
    for kind, expected in (("codex", "--image"), ("claude", "--input-format"), ("deepseek", "--profile")):
        t = target(tmp_path, kind)
        with workspace(str(tmp_path)) as root:
            command = build_command(t, image, root)
            assert "What" in command.payload
            assert "What" not in " ".join(command.argv)
            assert expected in command.argv
            assert (root / "input" / "image.png").read_bytes() == b"png"
            if kind == "codex":
                assert "--sandbox" in command.argv and "read-only" in command.argv
            if kind == "claude":
                structured = json.loads(command.payload)
                assert structured["message"]["content"][1]["type"] == "image"
            if kind == "deepseek":
                patch = json.loads((root / "no-tools.json").read_text())
                assert patch[0]["id"] == "acp"
                assert patch[1:] and all(row["disabled"] for row in patch[1:])


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "events"), [
    ("codex", codex_events()),
    ("claude", claude_events()),
    ("deepseek", deepseek_events()),
])
async def test_fake_cli_invocations_use_shared_stream_parsers(tmp_path, kind, events):
    t = target(tmp_path, kind, events=events)
    # Replace the target executable with the event-producing fake selected above.
    with workspace(str(tmp_path)) as root:
        inputs = QuestionInput("ANSWER: 1", ())
        command = build_command(t, inputs, root)
        adapter = CliAdapter(t, lambda _: None)
        result = await adapter.run_turn(command, root, f"test.{kind}", 10)
    assert result.status == "completed"
    assert result.answer == "ANSWER: 1"
    if kind != "deepseek":
        assert result.metrics.input_tokens == 3
        assert result.metrics.output_tokens == 4
    assert result.metrics.tool_policy_status == "observed"


def test_protocol_rejects_events_after_codex_terminal_and_requires_deepseek_end():
    t = target(__import__("pathlib").Path("/tmp"), "codex")
    stream = Stream(t, lambda _: None)
    stream.consume(json.dumps(codex_events()[0]))
    stream.consume(json.dumps(codex_events()[1]))
    stream.consume(json.dumps(codex_events()[2]))
    with pytest.raises(Exception):
        stream.consume(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "late"}}))

    d = target(__import__("pathlib").Path("/tmp"), "deepseek")
    stream = Stream(d, lambda _: None)
    for event in deepseek_events()[:-1]:
        stream.consume(json.dumps(event))
    result = stream.finish(0)
    assert result.status == "cli_error"
    assert result.metrics.error_code == "incomplete_protocol"


@pytest.mark.asyncio
async def test_timeout_cancels_only_owned_adapter_process(tmp_path):
    events = [{"type": "thread.started", "thread_id": "t1"}]
    cli = write_fake_cli(tmp_path, "codex", events=events, sleep=30)
    from bot.cli_params import CliParamsConfig
    snap = TargetSnapshot("codex", "a"*64, "b"*64, "official", effective_model="demo")
    t = Target(TargetChoice("codex"), snap, "standardized", str(cli), CliParamsConfig(), True)
    with workspace(str(tmp_path)) as root:
        command = build_command(t, QuestionInput("test", ()), root)
        adapter = CliAdapter(t, lambda _: None)
        result = await adapter.run_turn(command, root, "test.timeout", .1)
    assert result.status == "model_timeout"


def test_workspace_falls_back_to_app_data_when_system_temp_is_the_bot_workspace(tmp_path, monkeypatch):
    import tempfile
    from bot.benchmarks.workspace import workspace
    bot_dir = tmp_path / "bot"
    bot_dir.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(bot_dir))
    monkeypatch.setattr("bot.benchmarks.workspace.get_benchmark_root", lambda: tmp_path / "app" / "benchmarks")
    with workspace(str(bot_dir)) as root:
        assert root.parent == (tmp_path / "app" / "benchmarks" / "work").resolve()
