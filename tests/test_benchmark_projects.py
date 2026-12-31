"""Projects to repair and pages to judge: the tools of the model, the hidden checks, and what becomes of its work."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot.benchmarks import coordinator as module
from bot.benchmarks import reports
from bot.benchmarks.adapters.protocol import Invocation
from bot.benchmarks.contracts import Grade
from bot.benchmarks.coordinator import RunCoordinator
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.graders import grade_worker_results
from bot.benchmarks.records import AttemptMetrics, RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.sandbox.project import PROJECT_TOOLS, ToolServer, changes, open_work, project_files, run_checks
from bot.benchmarks.sandbox.runner import run as run_all
from bot.benchmarks.sandbox.tools import ToolError, Tools, respond
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import CAPABILITIES, Target, TargetChoice
from bot.cli_params import CliParamsConfig
from scripts.benchmarks.orbit.projects.assemble import checks_source, correct, faulty
from tests.benchmark_support import BANK, OWNER, TARGET, permissions

SUITE = "projects@1.0"
PAGE = b"<!doctype html><title>x</title>"


def question(name: str):
    return BANK.question(SUITE, f"{name}-0")


def given(name: str) -> dict[str, bytes]:
    return project_files(BANK.inputs(question(name)).project)


def observed(name: str, *, left: int = 0, damaged: int = 0) -> bytes:
    """What the checks of a repaired project see, with so many faults left and new ones made."""
    checks = json.loads(BANK.grading(question(name)).reference)["checks"]
    faults = ([check["id"] for check in checks if check["broken"]][:left]
              + [check["id"] for check in checks if not check["broken"]][:damaged])
    return json.dumps({check["id"]: {"error": "wrong"} if check["id"] in faults else {"value": check["expected"]}
                       for check in checks}).encode()


@pytest.mark.parametrize("name", ["window", "wal", "dunlin"])
def test_the_packed_projects_are_the_ones_of_the_repository(name):
    assert {path: data.decode("utf-8") for path, data in given(name).items()} == faulty(name) != correct(name)
    assert BANK.grading(question(name)).parameters.decode("utf-8") == checks_source(name)


def test_repairs_count_and_damage_takes_them_back():
    material = BANK.grading(question("window"))

    def result(**faults):
        graded = grade_worker_results(material, observed("window", **faults))
        return graded.status, round(graded.score), graded.details["repaired"], len(graded.details["damaged"])
    # 17 checks fail in the given project, and 8 do not.
    assert result() == ("passed", 100, 17, 0)
    assert result(left=5) == ("partial", 71, 12, 0)
    assert result(left=5, damaged=2) == ("partial", 59, 12, 2)
    assert result(damaged=1) == ("partial", 94, 17, 1)
    assert result(left=17) == ("incorrect", 0, 0, 0) and result(left=17, damaged=8) == ("incorrect", 0, 0, 8)
    # Observations that say nothing are a fault of ours.
    assert grade_worker_results(material, b"{}").status == "grader_error"


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    return Tools(root, deadline=time.monotonic() + 60)


def test_the_tools_of_a_page_cannot_leave_its_folder(folder, tmp_path):
    (folder.root / "way").symlink_to(tmp_path, target_is_directory=True)
    for path in ("../secret.txt", str(tmp_path / "secret.txt"), "way/secret.txt", "a/../../secret.txt"):
        for name, more in (("read_file", {}), ("write_file", {"content": "x"}), ("edit_file", {"old_text": "s", "new_text": "x"})):
            with pytest.raises(ToolError, match="outside"):
                folder.call(name, {"path": path, **more})
    for path in ("..", str(tmp_path), "way"):
        with pytest.raises(ToolError, match="outside"):
            folder.call("list_files", {"path": path})
    with pytest.raises(ToolError, match="no tool"):
        folder.call("run_command", {"command": "id"})
    assert "run_command" not in [item["name"] for item in folder.listing()]
    assert (tmp_path / "secret.txt").read_text(encoding="utf-8") == "secret"


def test_the_tools_edit_exactly_what_was_asked_for(folder):
    folder.call("write_file", {"path": "css/a.css", "content": "a {}\nb {}\na {}\n"})
    for arguments, problem in (({"old_text": "c", "new_text": ""}, "does not occur"), ({"old_text": "a", "new_text": ""}, "2 times"),
                               ({"old_text": "a"}, "Missing"), ({"old_text": "", "new_text": "x"}, "empty"),
                               ({"old_text": "b", "new_text": 1}, "type string"), ({"old_text": "b", "new_text": "", "x": 1}, "Unknown")):
        with pytest.raises(ToolError, match=problem):
            folder.call("edit_file", {"path": "css/a.css", **arguments})
    # Some models send every optional argument.
    folder.call("edit_file", {"path": "css/a.css", "old_text": "b", "new_text": "鹈鹕", "replace_all": None})
    assert folder.call("read_file", {"path": "css/a.css", "start_line": 2, "line_count": 1}) == "鹈鹕 {}\n[lines 2-2 of 3]"
    assert folder.call("list_files", {}).split() == ["20", "css/a.css"]
    answer = respond(folder, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "read_file", "arguments": {"path": "b"}}})
    assert answer["result"]["isError"] and "no file" in answer["result"]["content"][0]["text"]
    assert respond(folder, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


@pytest.mark.skipif(sys.platform == "win32", reason="commands run in a Linux container")
def test_commands_go_on_after_the_deadline_and_say_what_it_costs(tmp_path):
    now = time.monotonic()
    for deadline, end, note in ((90, 180, "min left for the project"), (-90, 90, "2 min over time, which costs points")):
        tools = Tools(tmp_path, deadline=now + deadline, end=now + end, commands=True)
        text = tools.call("run_command", {"command": "sleep 1.2; echo done"})
        assert text.startswith("done\n[exit code 0") and note in text


@pytest.mark.skipif(sys.platform == "win32", reason="the checks run in a Linux container")
def test_a_check_only_reports_what_it_observed(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "thing.py").write_text("import sys\nprint('{\"value\": 1}')\ndef end(): sys.exit(3)\n", encoding="utf-8")
    source = tmp_path / "checks.py"
    source.write_text("""
import os, time
def value():
    import thing
    return [1, "ü", None]
def ends():
    import thing
    thing.end()
def dies(): os._exit(7)
def hangs(): time.sleep(60)
def much(): return "x" * 5000
def strange(): return {1, 2}
""", encoding="utf-8")
    names = ("value", "ends", "dies", "hangs", "much", "strange")
    outcomes = run_all(source, project, [{"id": name, "seconds": 1 if name == "hangs" else 20} for name in names])
    assert outcomes["value"]["value"] == [1, "ü", None]
    assert {name: outcomes[name].get("error") for name in names[1:]} == {
        "ends": "SystemExit: 3", "dies": "ended without a result, exit code 7", "hangs": "took too long",
        "much": "ValueError: the check returned too much", "strange": "TypeError: Object of type set is not JSON serializable",
    }


@pytest.fixture
def ready():
    if docker.inspect().state != "ready":
        pytest.skip("Docker or the image of the projects is missing")


def _tool(work, name, **arguments):
    """One call through the server of a project, started as a CLI would start it."""
    import subprocess

    requests = [{"id": 1, "method": "initialize"}, {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": name, "arguments": arguments}}]
    done = subprocess.run([work.server.command, *work.server.arguments], capture_output=True, timeout=60,
                          input="".join(json.dumps(item) + "\n" for item in requests).encode())
    return json.loads(done.stdout.splitlines()[-1])["result"]["content"][0]["text"]


def test_a_project_in_its_container(ready, tmp_path):
    inputs, material = BANK.inputs(question("window")), BANK.grading(question("window"))
    work = open_work(question("window"), inputs, tmp_path, 600, 1200)
    try:
        assert not work.was_opened()
        # Another user than the tools, nothing to write outside of the project, and no way out.
        text = _tool(work, "run_command", command="id -u; touch /orbit/x /usr/x; python3 -c \"import socket; "
                     "socket.create_connection(('1.1.1.1', 53), 3)\" 2>&1 | tail -1; cat /orbit/ready; sleep 300 & echo end")
        assert text.startswith("10001\n") and text.count("cannot touch") == 2 and "Network is unreachable" in text and "end\n" in text
        assert work.was_opened()
        for path, content in correct("window").items():
            if given("window")[path] != content.encode():
                assert _tool(work, "write_file", path=path, content=content).startswith("Wrote")
        _tool(work, "run_command", command="ln -s /etc/passwd link; mkdir -p __pycache__ && echo x > __pycache__/x; echo y > new.txt")
        files = work.collect()
    finally:
        work.close()
    assert set(files) == {*given("window"), "new.txt"}
    difference = changes(inputs.project, files).decode()
    assert "+++ b/new.txt" in difference and "-" in difference
    assert grade_worker_results(material, run_checks(material, inputs.project, files)).passed
    # Without the program there is nothing to earn.
    assert grade_worker_results(material, run_checks(material, inputs.project, {})).score == 0
    assert docker._run(["ps", "--all", "--quiet", "--filter", f"label={docker._label()}"]) == b""


class Work:
    """Stands in for a container."""

    server = ToolServer("tools", ())

    def __init__(self, bench):
        self.bench = bench
        bench.containers += 1

    def was_opened(self):
        return self.bench.opened

    def save(self, root):
        (root / "saved").write_text("half done", encoding="utf-8")

    def collect(self):
        return {"a.py": b"changed"}

    def close(self):
        self.bench.containers -= 1


class Adapter:
    """Stands in for one CLI call that works on a page, or on a project."""

    def __init__(self, bench):
        self.bench = bench
        self.stop = asyncio.get_running_loop().create_future()

    def cancel(self, status="cancelled", reason="cancelled"):
        if not self.stop.done():
            self.stop.set_result((status, reason))

    async def run_turn(self, server, root, _label, _timeout, *, keep):
        page = root / "project"
        self.bench.sent.append("page" if page.is_dir() else "project")
        if page.is_dir():
            self.bench.found = [path.name for path in page.iterdir()]
            if self.bench.page is not None:
                (page / "index.html").write_bytes(self.bench.page)
            if self.bench.opened:
                (root / "tools-ready").write_text("1", encoding="utf-8")
        elif self.bench.hang:
            status, reason = await self.stop
            return Invocation(status, "", AttemptMetrics(error_code=reason))
        status, reason = self.bench.ends
        return Invocation(status, "Done." if status == "completed" else "", AttemptMetrics(
            error_code=reason, tool_count=3, duration_ms=self.bench.took), session_id="s1")


@pytest.fixture
def bench(tmp_path, monkeypatch):
    state = SimpleNamespace(sent=[], page=PAGE, opened=True, hang=False, ends=("completed", None), containers=0, took=None,
                            observed=lambda: observed("window", left=1))
    state.store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "bench" / "benchmark.sqlite3")
    state.coordinator = RunCoordinator(state.store)

    async def nothing(*_args, **_fields):
        return None

    async def unchanged(target):
        return target

    real = module.open_work
    monkeypatch.setattr(module, "CliAdapter", lambda _target, _emit: Adapter(state))
    monkeypatch.setattr(module, "build_command", lambda _target, _inputs, _root, server, _session: server)
    monkeypatch.setattr(module, "renew", unchanged)
    monkeypatch.setattr(module, "open_work", lambda question, *more: (
        Work(state) if question.tool_policy == PROJECT_TOOLS else real(question, *more)))
    monkeypatch.setattr(module, "run_checks", lambda *_args: state.observed())
    monkeypatch.setattr(module, "_CHECK_AGAIN_SECONDS", (0,))
    for name in ("record_cost", "record_quota", "start_quota"):
        monkeypatch.setattr(module.accounting, name, nothing)

    def start(*names, suite=SUITE, models=1, key="run", **settings):
        snapshots = [replace(TARGET, effective_model=f"m{index}", capabilities=CAPABILITIES) for index in range(models)]
        run = state.store.create_run(OWNER, suite, snapshots, request_key=key, question_ids=[f"{name}-0" for name in names],
                                     settings=RunSettings(**settings))
        targets = {row["id"]: Target(TargetChoice("codex"), snapshot, "standardized", "codex", CliParamsConfig(), True)
                   for row, snapshot in zip(state.store.get_run(OWNER, run)["targets"], snapshots)}
        return run, state.coordinator.start(OWNER, run, targets)

    async def ask(*names, **options):
        run, task = start(*names, **options)
        await asyncio.wait_for(task, 10)
        return reports.run_report(state.store, OWNER, run)

    async def until(condition):
        async with asyncio.timeout(5) if sys.version_info >= (3, 11) else _Forever():
            while not condition():
                await asyncio.sleep(0.005)

    state.start, state.ask, state.until = start, ask, until
    return state


class _Forever:
    async def __aenter__(self): ...
    async def __aexit__(self, *_args): ...


@pytest.mark.asyncio
async def test_a_page_waits_for_the_score_of_the_account(bench):
    run = await bench.ask("landing", "window")
    page, project = run["instances"]
    assert (run["status"], run["resumable"]) == ("completed", 0)
    assert (page["status"], page["score"], project["status"], round(project["score"])) == ("submitted", None, "partial", 94)
    assert reports.read_work(bench.store, OWNER, page["id"]) == PAGE
    report = reports.instance_report(bench.store, OWNER, page["id"])
    assert (report["has_work"], report["checks"], report["changes"]) == (True, None, None)
    report = reports.instance_report(bench.store, OWNER, project["id"])
    assert not report["has_work"] and report["changes"].count("+changed") == 1 and sum(report["checks"].values()) == 24
    assert (report["repaired"], report["broken"], report["damaged"]) == (16, 17, [])
    work, = reports.works(bench.store, OWNER)["works"]
    assert (work["id"], work["family"], work["score"], work["model"]) == (page["id"], "landing", None, "m0")

    # Once it is scored, a page looks like every other graded question, on the sheet and in the list.
    for value, status in ((0, "incorrect"), (73, "partial"), (100, "passed"), (None, "submitted")):
        bench.store.rate(OWNER, page["id"], value)
        report, = reports.list_runs(bench.store, OWNER)["runs"]
        assert report["targets"][0]["results"] == ([["partial", 2]] if status == "partial" else [[status, 1], ["partial", 1]])
        whole = reports.run_report(bench.store, OWNER, run["id"])
        assert (whole["instances"][0]["status"], whole["instances"][0]["score"]) == (status, value)
        assert (whole["status"], whole["resumable"]) == ("completed", 0)
        assert reports.works(bench.store, OWNER)["works"][0]["score"] == value
    for value in (101, -1, 7.5, True, "7"):
        with pytest.raises(ValueError):
            bench.store.rate(OWNER, page["id"], value)
    # Nobody scores what the checks have graded.
    for call in (lambda: bench.store.rate(OWNER, project["id"], 100), lambda: reports.read_work(bench.store, OWNER, project["id"])):
        with pytest.raises(BenchmarkError) as caught:
            call()
        assert caught.value.status == 404


@pytest.mark.asyncio
async def test_a_late_page_keeps_its_score_and_loses_points(bench):
    bench.took = 54 * 60_000  # Of 45 minutes.
    run = await bench.ask("landing", "pelican", suite="design@1.0")
    page = run["instances"][0]
    assert (page["status"], page["score"], page["kept"]) == ("submitted", None, 0.8)
    for value, status, score in ((100, "partial", 80), (73, "partial", 58.4), (0, "incorrect", 0)):
        bench.store.rate(OWNER, page["id"], value)
        whole = reports.run_report(bench.store, OWNER, run["id"])
        assert (whole["instances"][0]["status"], whole["instances"][0]["score"]) == (status, score)
        # Of the 2,500 points that each page is worth on its board.
        assert whole["targets"][0]["points"] == round(25 * score, 2)
        report, = reports.list_runs(bench.store, OWNER)["runs"]
        assert report["targets"][0]["results"] == [[status, 1], ["submitted", 1]] and report["targets"][0]["points"] == whole["targets"][0]["points"]
        assert reports.works(bench.store, OWNER)["works"][0]["score"] == value


@pytest.mark.asyncio
async def test_work_counts_as_far_as_it_got_and_only_if_the_tools_were_there(bench):
    async def ask(name, **changes):
        before = {key: getattr(bench, key) for key in changes}
        vars(bench).update(changes)
        run = await bench.ask(name, key=f"{name}{len(bench.sent)}")
        vars(bench).update(before)
        item, = run["instances"]
        return item["status"], item["error_code"]

    def docker_is_gone():
        raise docker.DockerError()

    timeout, limit = ("model_timeout", "question_timeout"), ("cli_error", "model_token_limit")
    assert await ask("window", ends=timeout) == ("incorrect", "question_timeout")
    assert await ask("window", ends=limit) == ("partial", "model_token_limit")
    assert await ask("landing", ends=timeout) == ("incorrect", "question_timeout")
    assert reports.works(bench.store, OWNER)["works"] == []
    assert {run["resumable"] for run in reports.list_runs(bench.store, OWNER)["runs"]} == {0}
    assert await ask("landing", page=None) == ("format_error", None)
    # Neither of these says anything about the model, so they can be asked again.
    assert await ask("window", ends=("provider_error", "cli_failed")) == ("provider_error", "cli_failed")
    assert await ask("window", opened=False) == ("cli_error", "tools_unavailable")
    assert await ask("landing", opened=False) == ("cli_error", "tools_unavailable")
    assert await ask("landing", opened=False, ends=timeout) == ("cli_error", "tools_unavailable")
    assert await ask("window", observed=docker_is_gone) == ("sandbox_error", None)
    assert bench.containers == 0


@pytest.mark.asyncio
async def test_pages_go_first_while_the_containers_are_in_use_and_cancelling_waits_for_nobody(bench):
    bench.hang = True
    run, task = bench.start("window", "wal", "landing", "pelican", models=2, concurrency=4)
    await bench.until(lambda: bench.sent.count("page") == 4)
    assert bench.sent.count("project") == bench.containers == 2
    other, waiting = bench.start("window", key="other")
    await asyncio.sleep(0.05)
    await asyncio.wait_for(bench.coordinator.cancel(OWNER, other), 2)
    assert waiting.done() and bench.store.get_run(OWNER, other)["status"] == "cancelled"
    assert bench.sent.count("project") == 2 and not task.done()
    await asyncio.wait_for(bench.coordinator.cancel(OWNER, run), 2)
    assert task.done() and bench.containers == 0
    ends = [item["status"] for item in bench.store.get_run(OWNER, run)["instances"]]
    assert sorted(ends) == ["cancelled"] * 4 + ["submitted"] * 4
    # Every place is free again.
    bench.hang = False
    assert [item["status"] for item in (await bench.ask("window", "wal", key="last"))["instances"]] == ["partial", "grader_error"]


@pytest.mark.asyncio
async def test_a_page_that_broke_off_is_still_there_when_its_session_goes_on(bench):
    bench.ends = ("provider_error", "cli_failed")
    run = await bench.ask("landing", suite="design@1.0")
    page, = run["instances"]
    assert (run["resumable"], run["continuable"], page["status"], page["continuable"]) == (1, 1, "provider_error", True)
    bench.ends, bench.page = ("completed", None), None
    target, = run["targets"]
    assert bench.store.resume_run(OWNER, run["id"], {target["id"]: CAPABILITIES}, {})
    snapshot = replace(TARGET, effective_model="m0", capabilities=CAPABILITIES)
    await asyncio.wait_for(bench.coordinator.start(OWNER, run["id"], {
        target["id"]: Target(TargetChoice("codex"), snapshot, "standardized", "codex", CliParamsConfig(), True)}, goes_on=True), 10)
    assert bench.found == ["index.html"]
    assert reports.run_report(bench.store, OWNER, run["id"])["instances"][0]["status"] == "submitted"
    assert reports.read_work(bench.store, OWNER, page["id"]) == PAGE
    assert bench.store.last_attempt(page["id"])["tool_count"] == 6
