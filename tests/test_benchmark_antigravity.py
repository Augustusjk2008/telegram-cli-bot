"""Antigravity answers evaluations as an agent without tools, over a fake CLI that keeps files like the real one."""

from __future__ import annotations

import json
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

import pytest

from bot.agent_providers.accounts import SIGNED_OUT, AccountStatus
from bot.benchmarks import preflight, targets
from bot.benchmarks.adapters import antigravity
from bot.benchmarks.adapters.commands import build_command
from bot.benchmarks.adapters.runner import CliAdapter
from bot.benchmarks.contracts import QuestionInput
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.sandbox.project import ToolServer
from bot.benchmarks.targets import TargetChoice, cli_options, resolve_target
from bot.benchmarks.workspace import clear_leftovers, workspace
from tests.benchmark_support import BANK
from tests.test_agent_providers import host, seed  # noqa: F401

TEXT = QuestionInput("What is shown?", ())
IMAGE = QuestionInput("What is shown?", (("image.png", b"png"),))
LISTED = "gemini-4-neon-high\tGemini 4 Neon (High)\ngemini-4-neon-low\tGemini 4 Neon (Low)\nopus-thinking\tOpus (Thinking)\n"
CHAT = "11111111-1111-4111-8111-111111111111"

AGY = '''#!/usr/bin/env python3
import json, sqlite3, sys, uuid
from pathlib import Path

args, data = sys.argv[1:], Path.home() / ".gemini" / "antigravity-cli"
log = open(__file__ + ".log", "a")

def note(*entry):
    log.write(json.dumps(entry) + "\\n")
    log.flush()

def say(event, **fields):
    print(json.dumps({"event": event, "conversation_id": identity, event: fields}), flush=True)

def value(flag):
    return args[args.index(flag) + 1] if flag in args else None

def keep():
    """What a conversation leaves behind."""
    for name in (f"conversations/{identity}.db", f"brain/{identity}/transcript", f"presence/{identity}.lock"):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text("x")
    with sqlite3.connect(data / "conversation_summaries.db") as db:
        db.execute("CREATE TABLE IF NOT EXISTS conversation_summaries (conversation_id, workspace_uris)")
        db.execute("INSERT INTO conversation_summaries VALUES (?, ?)", (identity, json.dumps([Path.cwd().as_uri()])))
    db.close()

identity = str(uuid.uuid4())
agent = value("--agent")
found = agent if CONFIG["finds_agent"] and Path(f".agents/agents/{agent}.md").is_file() else "default"
if "--version" in args:
    print("1.6.4")
elif args == ["models"]:
    print(CONFIG["listed"], end="")
elif args[0] == "acp":
    options = [{"id": name, "currentValue": now, "options": [{"name": v, "value": v} for v in (now, other)]}
               for name, now, other in (("model", "gemini-3", "gemini-4-neon"), ("thought_level", "low", "high"))]
    keep()
    for raw in sys.stdin:
        message = json.loads(raw)
        method, params, result = message["method"], message["params"], {}
        note(method)
        if method == "initialize":
            result = {"agentCapabilities": {"promptCapabilities": {"image": True}}}
        elif method == "session/new":
            result = {"sessionId": identity, "configOptions": options}
        elif method == "session/set_config_option":
            next(o for o in options if o["id"] == params["configId"])["currentValue"] = params["value"]
            result = {"configOptions": options}
        elif method == "session/prompt":
            for update in ({"sessionUpdate": "tool_call", "toolCallId": "1", "name": "manage_task"},
                           {"sessionUpdate": "agent_message_chunk", "messageId": "1", "content": {"type": "text", "text": "ANSWER: 1"}},
                           *({"sessionUpdate": "agent_message_chunk", "messageId": str(index), "content": {"type": "text", "text": text}}
                             for index, text in enumerate(CONFIG["later"], 2))):
                print(json.dumps({"method": "session/update", "params": {"update": update}}), flush=True)
            result = {"stopReason": "end_turn", "usage": {
                "inputTokens": 3, "outputTokens": 4, "cachedReadTokens": 1, "thoughtTokens": 2, "totalTokens": 7}}
        print(json.dumps({"id": message["id"], "result": result}), flush=True)
else:
    model = f"{value('--model')}-{value('--effort')}"
    if model not in CONFIG["listed"]:
        say("result", status="ERROR", error=f'invalid model selection "{model}"')
        sys.exit(1)
    keep()
    question = sys.stdin.readline()
    note("asked" if question else "checked", model)
    say("init", agent=found, model=value("--model"), tools=["run_command"])
    if question:
        for event, fields in CONFIG["events"]:
            say(event, **fields)
'''


def step(kind: str, name: str | None = None, index: int = 1, state: str = "DONE", **fields):
    return "step_update", {"step_index": index, "state": state, "step_type": kind, **({"tool_name": name} if name else {}), **fields}


def ended(error: str = ""):
    usage = {"input_tokens": 3, "output_tokens": 4, "cache_read_tokens": 1, "thinking_tokens": 2}
    return "result", {"status": "ERROR" if error else "SUCCESS", "usage": usage, "num_turns": 1,
                      **({"error": error} if error else {"response": "ANSWER: 1"})}


ANSWER = step("agent_response", text_delta="ANSWER: 1", index=9)


@pytest.fixture
def agy(host, tmp_path, monkeypatch):  # noqa: F811
    """Installs the fake. Its home belongs to somebody who also chats with Antigravity."""
    path = tmp_path / "bin" / "agy"
    path.parent.mkdir()
    data = host.home / ".gemini" / "antigravity-cli"
    seed(host.home, {f".gemini/antigravity-cli/brain/{CHAT}/transcript": "x", f".gemini/antigravity-cli/conversations/{CHAT}.db": "x"})
    with closing(sqlite3.connect(data / "conversation_summaries.db")) as db, db:
        db.execute("CREATE TABLE conversation_summaries (conversation_id, workspace_uris)")
        db.execute("INSERT INTO conversation_summaries VALUES (?, ?)", (CHAT, '["file:///home/me/project"]'))

    def install(*events, listed=LISTED, finds_agent=True, later=()):
        config = {"events": events or (ANSWER, ended()), "listed": listed, "finds_agent": finds_agent, "later": later}
        path.write_text(AGY.replace("args, data", f"CONFIG = {config!r}\nargs, data", 1), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def asked():
        file = Path(f"{path}.log")
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def left():
        with closing(sqlite3.connect(data / "conversation_summaries.db")) as db:
            rows = [name for name, in db.execute("SELECT conversation_id FROM conversation_summaries")]
        return {*rows, *(file.name.split(".")[0] for name in ("conversations", "brain", "presence") for file in (data / name).glob("*"))}

    install()
    monkeypatch.setattr(targets, "_locate", lambda _kind: str(path))
    host.install, host.asked_agy, host.left = install, asked, left
    return host


async def ask(inputs=TEXT):
    target = await resolve_target(TargetChoice("antigravity", None, "gemini-4-neon", "high"), "standardized")
    with workspace() as root:
        return await CliAdapter(target, lambda _: None).run_turn(build_command(target, inputs, root), root, "test", 10)


@pytest.mark.asyncio
async def test_a_question_goes_to_an_agent_that_has_nothing_but_what_it_names(agy):
    seed(agy.home, {".gemini/config/hooks.json": '{"mine": {}}', ".gemini/config/plugins/x/hooks.json": '{"plugin": {}}'})
    server = ToolServer("docker", ("exec", "orbit"))

    async def launched(profile, server=None):
        target = await resolve_target(TargetChoice("antigravity"), profile)
        with workspace() as root:
            command = build_command(target, TEXT, root, server)
            assert "What" not in " ".join(command.argv) and "What" in command.payload
            folder = root / "work" / ".agents"
            head = (folder / "agents" / "orbit-benchmark.md").read_text(encoding="utf-8").split("---\n")[1]
            hooks, settings = folder / "hooks.json", root / "agy-settings.json"
            return (command, {key: json.loads(value) for key, value in (line.split(": ", 1) for line in head.splitlines())},
                    json.loads(hooks.read_text()) if hooks.exists() else None,
                    json.loads(settings.read_text()) if settings.exists() else None)

    command, agent, hooks, settings = await launched("standardized")
    assert command.argv[-4:] == ["--model", "gemini-4-neon", "--effort", "high"] and not command.works
    assert agent["tools"] == [] and agent["excludeDefaultComponents"] is True
    # Without a server of its own it would get those of the user.
    assert [(item["name"], item["disabled"]) for item in agent["mcpServers"]] == [("none", True)]
    assert hooks == {"mine": {"enabled": False}, "plugin": {"enabled": False}} and settings is None
    # The other profile brings the user's own rules and hooks, and still no tools.
    _, agent, hooks, _ = await launched("existing")
    assert (agent["tools"], agent["excludeDefaultComponents"], hooks) == ([], False, None)

    command, agent, _, settings = await launched("standardized", server)
    (given,) = agent["mcpServers"]
    assert command.works and (given["command"], given["args"]) == ("docker", ["exec", "orbit"])
    assert "run_command" in given["tools"] and settings == {"permissions": {"allow": ["mcp(project/*)"]}}


@pytest.mark.asyncio
@pytest.mark.parametrize(("inputs", "start"), [(TEXT, []), (IMAGE, [["checked", "gemini-4-neon-high"], ["initialize"]])])
async def test_an_answer_is_read_and_its_conversation_forgotten(agy, inputs, start):
    # Every agent has this tool, and here it finds nothing.
    agy.install(step("tool", "manage_task"), ANSWER, ended())
    result = await ask(inputs)
    metrics = result.metrics
    assert (result.status, result.answer, metrics.tool_count) == ("completed", "ANSWER: 1", 0)
    assert (metrics.input_tokens, metrics.output_tokens, metrics.cached_input_tokens, metrics.reasoning_tokens) == (3, 4, 1, 2)
    assert metrics.usage_complete and metrics.reported_model == "gemini-4-neon" and not metrics.identity_mismatch
    assert metrics.cost_amount is None
    assert agy.asked_agy()[:len(start)] == start and agy.left() == {CHAT}


@pytest.mark.asyncio
@pytest.mark.parametrize(("events", "expected"), [
    ((step("tool", "run_command"), ANSWER, ended()), ("completed", None, 1)),
    ((step("tool", "mcp_project_read_file", state="ACTIVE"), step("tool", "mcp_project_read_file"), ANSWER, ended()), ("completed", None, 1)),
    ((ended("The response exceeded the output token limit\nOutput retries exhausted after 4 attempts"),), ("cli_error", "model_token_limit", 0)),
    ((ended("Error 403, Message: no access, Status: PERMISSION_DENIED"),), ("provider_error", "cli_auth", 0)),
    ((ended("something else"),), ("cli_error", "cli_failed", 0)),
    ((ANSWER,), ("cli_error", "incomplete_protocol", 0)),
])
async def test_tools_are_counted_and_failures_are_told_apart(agy, events, expected):
    agy.install(*events)
    result = await ask()
    assert (result.status, result.metrics.error_code, result.metrics.tool_count) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("later", "expected"), [
    # What agy 1.6 sends before it ends the turn like any other.
    (["\n⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 22m16s.\n"],
     ("provider_error", "cli_usage_limit", "")),
    (["\n⚠ There was a network issue connecting to the server, please try again.\n"], ("cli_error", "cli_failed", "")),
    (["\n⚠ The response exceeded the output token limit\nOutput retries exhausted after 4 attempts\n"],
     ("cli_error", "model_token_limit", "")),
    # An answer may talk about it, and may follow a failure that the CLI got over.
    (["The sign reads ⚠ quota reached.\nANSWER: 2"], ("completed", None, "The sign reads ⚠ quota reached.\nANSWER: 2")),
    (["\n⚠ Individual quota reached.\n", "ANSWER: 2"], ("completed", None, "ANSWER: 2")),
])
async def test_a_failure_told_in_a_message_is_no_answer(agy, later, expected):
    agy.install(later=later)
    result = await ask(IMAGE)
    assert (result.status, result.metrics.error_code, result.answer) == expected
    assert result.metrics.output_tokens == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("inputs", [TEXT, IMAGE])
async def test_an_agent_with_tools_never_answers(agy, inputs):
    agy.install(finds_agent=False)
    result = await ask(inputs)
    assert (result.status, result.answer, result.metrics.error_code) == ("cli_error", "", "benchmark_policy_unavailable")
    # Over ACP it would not say which agent answers.
    assert ["session/prompt"] not in agy.asked_agy() and agy.left() == {CHAT}


def test_only_what_evaluations_left_is_forgotten(agy, tmp_path, monkeypatch):
    # An empty name would be the folder of all transcripts.
    antigravity.forget_conversations(["", ".", f"../brain/{CHAT}"])
    assert (agy.home / ".gemini/antigravity-cli/brain" / CHAT / "transcript").exists()
    # A parallel process can list a conversation again after its files are gone.
    index = agy.home / ".gemini/antigravity-cli/conversation_summaries.db"
    with closing(sqlite3.connect(index)) as db, db:
        db.execute("INSERT INTO conversation_summaries VALUES (?, ?)", (CHAT.replace("1", "2"), '["file:///tmp/orbit-benchmark-gone/work"]'))
    monkeypatch.setattr("bot.benchmarks.workspace.get_benchmark_root", lambda: tmp_path / "app")
    running = tmp_path / "orbit-benchmark-running" / "work"
    running.mkdir(parents=True)
    seed(agy.home, {".gemini/antigravity-cli/cache/last_conversations.json": json.dumps(
        {"/tmp/orbit-benchmark-gone/work": "a", str(running): "b", "/home/me/removed": CHAT})})
    clear_leftovers()
    assert agy.left() == {CHAT}
    last = json.loads((agy.home / ".gemini/antigravity-cli/cache/last_conversations.json").read_text())
    assert last == {str(running): "b", "/home/me/removed": CHAT}


@pytest.mark.asyncio
async def test_a_model_and_its_depth_are_told_apart(agy):
    async def chosen(*choice):
        target = await resolve_target(TargetChoice("antigravity", None, *choice), "standardized")
        assert not target.priced and not target.uses_account
        return target.snapshot.effective_model, target.snapshot.effective_effort, target.snapshot.fingerprint

    first = await chosen()
    assert first == await chosen("gemini-4-neon", "high") == await chosen("gemini-4-neon-high", None)
    assert first[2] != (await chosen("gemini-4-neon", "low"))[2]
    assert (await chosen("opus-thinking", None))[:2] == ("opus-thinking", None)
    # What the user has set in Antigravity is the usual choice.
    seed(agy.home, {".gemini/antigravity-cli/settings.json": '{"model": "Gemini 4 Neon (Low)"}'})
    assert (await chosen())[:2] == ("gemini-4-neon", "low")

    offered = cli_options("antigravity")
    assert (offered["params"]["model"], offered["params"]["effort"]) == ("gemini-4-neon", "low")
    assert offered["model_options_by_provider"] == {"official": [
        {"id": "gemini-4-neon", "reasoning_efforts": ["high", "low"]}, {"id": "opus-thinking", "reasoning_efforts": []}]}


@pytest.mark.asyncio
async def test_the_check_starts_the_agent_and_asks_nothing(agy, monkeypatch):
    monkeypatch.setattr(docker, "inspect", lambda: docker.Docker("ready"))

    async def check(suite, *models):
        chosen = [TargetChoice("antigravity", None, model, "high") for model in models]
        return [(report.status, [item.code for item in report.problems])
                for report in (await preflight.check(BANK, suite, None, chosen, RunSettings())).reports]

    assert await check("quick@1.1", "gemini-4-neon", "gemini-9") == [
        ("ready", []), ("blocked", ["benchmark_model_unavailable"])]
    assert await check("projects@1.0", "gemini-4-neon") == [("ready", [])]
    assert {entry[0] for entry in agy.asked_agy()} == {"checked"} and agy.left() == {CHAT}
    agy.install(finds_agent=False)
    assert await check("quick@1.1", "gemini-4-neon") == [("blocked", ["benchmark_policy_unavailable"])]
    agy.install(listed="")
    agy.account = AccountStatus(SIGNED_OUT)
    assert await check("quick@1.1", "gemini-4-neon") == [("blocked", ["account_signed_out"])]
