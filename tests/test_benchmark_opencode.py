"""OpenCode answers evaluations as an agent without tools, over a fake CLI that keeps sessions like the real one."""

from __future__ import annotations

import json
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from bot.benchmarks import accounting, preflight, targets
from bot.benchmarks.adapters import opencode, protocol
from bot.benchmarks.adapters.commands import build_command
from bot.benchmarks.adapters.runner import CliAdapter
from bot.benchmarks.contracts import QuestionInput
from bot.benchmarks.records import RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.sandbox.project import ToolServer
from bot.benchmarks.targets import TargetChoice, resolve_target
from bot.benchmarks.workspace import clear_leftovers, workspace
from bot.opencode_cli import clear_opencode_caches_for_tests
from tests.benchmark_support import BANK
from tests.test_agent_providers import host, seed  # noqa: F401

TEXT = QuestionInput("What is shown?", ())
IMAGE = QuestionInput("What is shown?", (("image.png", b"png"),))
GATE = "@opencode/ai/providers/openai-compatible"
CONFIG = {
    "model": "gate/flash", "plugin": ["mine"], "permissions": [{"action": "*", "resource": "*", "effect": "allow"}],
    "mcp": {"servers": {"mine": {"type": "local", "command": ["mine"]}}},
    "providers": {"gate": {"package": GATE, "settings": {"baseURL": "https://gate.example/v1", "apiKey": "{file:orbit-keys/gate}"},
                           "models": {"flash": {"limit": {"context": 200_000, "output": 32_000}},
                                      "claude-opus-5-6": {"limit": {"context": 1_000_000, "output": 32_000}},
                                      "own": {"limit": {"output": 8_000}, "capabilities": {"input": ["text"]}}}}},
}
LISTED = {"data": [
    {"providerID": "gate", "id": "flash", "variants": [{"id": "high"}, {"id": "max"}], "capabilities": {"input": ["text", "image"]}},
    {"providerID": "gate", "id": "claude-opus-5-6", "variants": [{"id": "high"}], "capabilities": {"input": ["text", "image"]}},
    {"providerID": "gate", "id": "own", "variants": [], "capabilities": {"input": ["text"]}},
    {"providerID": "opencode", "id": "free", "variants": [], "capabilities": {"input": ["text", "image"]},
     "cost": [{"input": 1, "output": 2, "cache": {"read": 0, "write": 0}}]},
]}

OPENCODE = '''#!/usr/bin/env python3
import json, os, sqlite3, sys, time
from pathlib import Path

args = sys.argv[1:]
data = Path.home() / ".local" / "share" / "opencode"
data.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(data / "opencode.db", isolation_level=None)
db.execute("CREATE TABLE IF NOT EXISTS session_v2 (id, directory, time_created)")

def value(flag):
    return args[args.index(flag) + 1] if flag in args else None

if "--version" in args:
    print("opencode v2.5.1")
elif "--help" in args:
    print("--standalone --format --thinking --archived --model --session --agent --title --file")
elif args[0] == "api":
    print(json.dumps(LISTED))
elif args[0] == "models":
    print("\\n".join(f"{item['providerID']}/{item['id']}" for item in LISTED["data"]))
elif args[:2] == ["session", "delete"]:
    db.execute("DELETE FROM session_v2 WHERE id = ?", (args[2],))
elif args[0] == "run":
    session = value("--session")
    db.execute("INSERT INTO session_v2 VALUES (?, ?, ?)", (session, os.getcwd(), int(time.time() * 1000)))
    Path(__file__ + ".log").write_text(json.dumps([args, sys.stdin.read(), os.getcwd()]))
    for event in EVENTS:
        print(json.dumps({"sessionID": session, **event}), flush=True)
    if EVENTS[-1]["type"] == "retry":
        time.sleep(30)
    sys.exit(EVENTS[-1]["type"] == "error")
'''


def text(value: str) -> dict:
    return {"type": "text", "part": {"text": value}}


def step(reason: str = "stop", cost: float = 0) -> dict:
    tokens = {"input": 3, "output": 4, "reasoning": 2, "cache": {"read": 1, "write": 0}}
    return {"type": "step_finish", "part": {"reason": reason, "cost": cost, "tokens": tokens}}


def tool(name: str, error: str = "") -> dict:
    state = {"status": "error", "error": error} if error else {"status": "completed"}
    return {"type": "tool_use", "part": {"id": name, "tool": name, "state": state}}


def failed(kind: str, message: str = "something") -> dict:
    return {"type": "error", "error": {"type": kind, "message": message}}


def retry(seconds: float, kind: str = "provider.transport", message: str = "ECONNREFUSED") -> dict:
    return {"type": "retry", "attempt": 2, "nextRetryAt": int((time.time() + seconds) * 1000), "error": {"type": kind, "message": message}}


START = {"type": "step_start"}


@pytest.fixture
def cli(host, tmp_path, monkeypatch):  # noqa: F811
    """Installs the fake. Its home belongs to somebody who also chats with OpenCode."""
    for name in ("XDG_DATA_HOME", "OPENCODE_DB", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"):
        monkeypatch.delenv(name, raising=False)
    seed(host.home, {".config/opencode/opencode.json": json.dumps(CONFIG), ".config/opencode/orbit-keys/gate": "secret",
                     ".config/opencode/AGENTS.md": "Speak like a pirate"})
    path = tmp_path / "bin" / "opencode"
    path.parent.mkdir()

    def install(*events, listed=LISTED):
        clear_opencode_caches_for_tests()
        events = events or (START, text("ANSWER: 1"), step())
        path.write_text(OPENCODE.replace("args = ", f"EVENTS, LISTED = {list(events)!r}, {listed!r}\nargs = ", 1), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def sessions(*new):
        with closing(sqlite3.connect(host.home / ".local/share/opencode/opencode.db")) as db, db:
            db.executemany("INSERT INTO session_v2 VALUES (?, '/x', ?)", new)
            return {name for name, in db.execute("SELECT id FROM session_v2")}

    install()
    monkeypatch.setattr(targets, "_locate", lambda _kind: str(path))
    monkeypatch.setattr("bot.agent_providers.launch.agent_executable", lambda _agent: str(path))
    monkeypatch.setattr("bot.benchmarks.workspace._parents", lambda: (tmp_path / "temp",) * 2)
    host.install, host.sessions, host.log = install, sessions, Path(f"{path}.log")
    yield host
    clear_opencode_caches_for_tests()


async def ask(inputs=TEXT, server=None, model="flash", provider="gate"):
    target = await resolve_target(TargetChoice("opencode", provider, model), "standardized")
    assert target.snapshot.cli_version == "2.5.1"
    with workspace() as root:
        return await CliAdapter(target, lambda _: None).run_turn(build_command(target, inputs, root, server), root, "test", 10)


@pytest.mark.asyncio
async def test_a_question_goes_to_an_agent_that_has_nothing_but_its_service(cli, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG", "/mine.json")

    async def launched(profile, server=None, model="flash"):
        target = await resolve_target(TargetChoice("opencode", "gate", model, "high"), profile)
        with workspace() as root:
            command = build_command(target, TEXT, root, server)
            folder = command.env.get("OPENCODE_CONFIG_DIR")
            return command, json.loads(command.env["OPENCODE_CONFIG_CONTENT"]), folder and json.loads((Path(folder) / "opencode.json").read_text())

    command, settings, own = await launched("standardized")
    assert "What" not in " ".join(command.argv) and command.payload == TEXT.prompt and not command.works
    assert command.argv[command.argv.index("--model") + 1] == "gate/flash#high" and "OPENCODE_CONFIG" not in command.env
    # Not even the exceptions that a chat makes: whatever stands after it could allow a tool again.
    assert settings["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}] and "mcp" not in settings
    # The user's services alone, with a key that is still found from another folder.
    assert set(own) == {"providers"}
    assert own["providers"]["gate"]["settings"]["apiKey"] == f"{{file:{(cli.home / '.config/opencode/orbit-keys/gate').as_posix()}}}"
    # Orbit sets no limit of its own: a model may write all it can, and one that nobody knows as much as OpenCode allows.
    assert settings["providers"] == {"gate": {"models": {"flash": {"limit": {"output": 256_000}}}}}
    known = (await launched("standardized", model="claude-opus-5-6"))[1]
    assert known["providers"]["gate"]["models"]["claude-opus-5-6"]["limit"]["output"] == 128_000
    # One that the user has set stays.
    assert "providers" not in (await launched("standardized", model="own"))[1]

    # The other profile brings the user's own rules, and still no tools.
    _, settings, own = await launched("existing")
    assert own is None and settings["permissions"][-1]["effect"] == "deny"

    command, settings, _ = await launched("standardized", ToolServer("docker", ("exec", "orbit")))
    (name, server), = settings["mcp"]["servers"].items()
    assert command.works and (name, server["command"]) == ("project", ["docker", "exec", "orbit"])
    assert [(rule["action"], rule["effect"]) for rule in settings["permissions"]] == [("*", "deny"), ("project_*", "allow")]


@pytest.mark.asyncio
async def test_no_account_of_another_cli_is_asked_for_its_quota(cli, monkeypatch):
    for name in ("codex", "claude"):
        monkeypatch.setattr(accounting, f"start_{name}_rate_limit_capture", AsyncMock(side_effect=AssertionError(name)))
    target = await resolve_target(TargetChoice("opencode", "gate", "flash"), "standardized")
    with workspace() as root:
        assert await accounting.start_quota(target, build_command(target, TEXT, root)) is None


@pytest.mark.asyncio
async def test_an_answer_is_read_and_its_session_forgotten(cli):
    result = await ask(IMAGE)
    metrics = result.metrics
    assert (result.status, result.answer, metrics.tool_count) == ("completed", "ANSWER: 1", 0)
    # The service bills what the model thinks as output. What it had in its cache is a part of the input.
    assert (metrics.input_tokens, metrics.output_tokens, metrics.cached_input_tokens, metrics.reasoning_tokens) == (4, 6, 1, 2)
    argv, prompt, folder = json.loads(cli.log.read_text())
    assert prompt == IMAGE.prompt and argv[argv.index("--file") + 1].endswith("image.png")
    # Without a title it would ask the model for one, and every folder becomes a project of the user.
    assert "--title" in argv and "--archived" in argv and Path(folder).name == "orbit-benchmark-opencode"
    assert cli.sessions() == set()

    assert (await ask(model="free", provider="opencode")).metrics.cost_amount == "0.000015000000"
    cli.install(START, step("tool-calls", 0.25), START, text("ANSWER: 1"), step(cost=0.5))
    assert (await ask()).metrics.cost_amount == "0.750000000000"


@pytest.mark.asyncio
async def test_the_parts_of_a_cut_answer_keep_their_spaces(cli):
    cli.install(START, text("def f():\n"), step("length"), START, text("    if"), step("length"), failed("output-limit"))
    cut = await ask()
    assert (cut.answer, cut.written) == ("", "def f():\n    if")
    cli.install(START, text("    return 1\n"), step())
    rest = await ask()
    assert (rest.answer, rest.written) == ("    return 1", "")


@pytest.mark.asyncio
@pytest.mark.parametrize(("events", "expected"), [
    # It lets an answer go on that reached the limit, and tells the rest alone.
    ((START, text("ANS"), step("length"), START, text("WER: 1"), step()), ("completed", None, "ANSWER: 1", 0)),
    ((START, text("ANS"), step("length"), failed("output-limit")), ("cli_error", "model_token_limit", "", 0)),
    # What it said before a tool is no part of the answer.
    ((START, text("Let me see."), tool("shell", "No tool named \"shell\""), step("tool-calls"), START, text("ANSWER: 1"), step()),
     ("completed", None, "ANSWER: 1", 1)),
    ((failed("provider.auth"),), ("provider_error", "cli_auth", "", 0)),
    ((failed("provider.no-route", "Variant unavailable for gate/flash: ultra"),), ("provider_error", "cli_model", "", 0)),
    ((failed("provider.free-limit"),), ("provider_error", "cli_usage_limit", "", 0)),
    ((failed("provider.unknown"),), ("cli_error", "cli_failed", "", 0)),
    ((START, text("ANSWER: 1")), ("cli_error", "incomplete_protocol", "", 0)),
    # It got over the first failure.
    ((retry(2), START, text("ANSWER: 1"), step()), ("completed", None, "ANSWER: 1", 0)),
    # It would go on for a day, and the model would seem too slow.
    ((retry(600),), ("cli_error", "cli_failed", "", 0)),
    ((retry(2, "provider.rate-limit"), retry(900, "provider.rate-limit")), ("provider_error", "cli_busy", "", 0)),
])
async def test_failures_are_told_apart(cli, events, expected):
    cli.install(*events)
    result = await ask()
    assert (result.status, result.metrics.error_code, result.answer, result.metrics.tool_count) == expected
    assert result.metrics.duration_ms < 9_000  # Nobody waits for a service that will not come back.
    assert cli.sessions() == set()


@pytest.mark.asyncio
async def test_waiting_for_the_service_until_the_end_is_no_timeout_of_the_model(cli):
    cli.install(retry(60, "provider.rate-limit"))
    target = await resolve_target(TargetChoice("opencode", "gate", "flash"), "standardized")
    with workspace() as root:
        result = await CliAdapter(target, lambda _: None).run_turn(build_command(target, TEXT, root), root, "test", 1.5)
    assert (result.status, result.metrics.error_code) == ("provider_error", "cli_busy") and protocol.WAIT_SECONDS > 60


@pytest.mark.asyncio
@pytest.mark.parametrize(("events", "expected"), [
    ((START, tool("project_write_file"), step("tool-calls"), START, step()), ("completed", None)),
    ((START, tool("project_read_file", "missing.txt does not exist"), step("tool-calls"), START, step()), ("completed", None)),
    # It does not wait for a slow server, so the model had nothing to work with.
    ((START, tool("project_read_file", "No tool named \"project_read_file\" is currently available."), step("tool-calls"), START, text("Sorry"), step()),
     ("cli_error", "tools_unavailable")),
    ((START, text("I have no tools."), step()), ("cli_error", "tools_unavailable")),
])
async def test_a_work_counts_only_with_the_tools_for_it(cli, events, expected):
    cli.install(*events)
    result = await ask(server=ToolServer("docker", ()))
    assert (result.status, result.metrics.error_code) == expected


@pytest.mark.asyncio
async def test_the_check_knows_what_opencode_has(cli, monkeypatch):
    monkeypatch.setattr(docker, "inspect", lambda: docker.Docker("ready"))

    async def check(*choice, suite="quick@1.1"):
        report, = (await preflight.check(BANK, suite, None, [TargetChoice("opencode", *choice)], RunSettings())).reports
        used = report.target and (*report.target.route, report.target.snapshot.effective_effort)
        return report.status, [item.code for item in (*report.problems, *report.warnings)], used

    # What was left open follows the user's configuration. Nothing says that this model reads pictures.
    assert await check() == ("ready", ["image_unverified"], ("gate", "flash", None))
    assert await check("gate", "flash", "max", suite="projects@1.0") == ("ready", [], ("gate", "flash", "max"))
    assert await check("opencode") == ("ready", [], ("opencode", "free", None))
    # It would answer about a picture that it never got.
    assert (await check("gate", "own"))[0] == "limited"
    for choice, problem in ((("gate", "flash", "ultra"), "model_unavailable"), (("gate", "gone"), "model_unavailable"), (("gone",), "model_required")):
        status, problems, _ = await check(*choice)
        assert status == "blocked" and f"benchmark_{problem}" in problems
    assert not cli.log.exists()


@pytest.mark.asyncio
async def test_a_run_goes_on_unless_something_changed_that_its_launches_read(cli):
    async def configuration(profile):
        return (await resolve_target(TargetChoice("opencode", "gate", "flash"), profile)).snapshot.configuration_digest

    first = await configuration("standardized"), await configuration("existing")
    seed(cli.home, {".config/opencode/opencode.json": json.dumps({**CONFIG, "model": "gate/own"}), ".config/opencode/AGENTS.md": "Speak up"})
    second = await configuration("standardized"), await configuration("existing")
    assert first[0] == second[0] and first[1] != second[1]
    moved = json.dumps(CONFIG).replace("gate.example", "other.example")
    seed(cli.home, {".config/opencode/opencode.json": moved})
    assert await configuration("standardized") != first[0]


@pytest.mark.asyncio
async def test_only_old_sessions_of_evaluations_are_forgotten(cli):
    clear_leftovers()  # Nobody has used OpenCode yet.
    await ask()
    now = int(time.time() * 1000)
    cli.sessions(("ses_orbitbenchmark1", now - 8 * 86_400_000), ("ses_orbitbenchmark2", now), ("ses_mine", 0))
    clear_leftovers()
    assert cli.sessions() == {"ses_orbitbenchmark2", "ses_mine"}
    assert opencode.find_sessions(0) == []
