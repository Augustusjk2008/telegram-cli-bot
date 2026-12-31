from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from bot.benchmarks import coordinator as module
from bot.benchmarks import reports
from bot.benchmarks.adapters.protocol import Invocation
from bot.benchmarks.coordinator import RunCoordinator
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import AttemptMetrics, RunSettings, TargetSnapshot
from bot.benchmarks.sessions import forget_session
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import Target, TargetChoice
from bot.cli_params import CliParamsConfig
from bot.web.benchmark_host import BenchmarkHost
from tests.benchmark_fakes import write_fake_cli
from tests.benchmark_support import OWNER, permissions

QUESTIONS = ["registers-0", "registers-1", "dials-0"]


async def unchanged(target):
    return target


class Adapter:
    """Stands in for one CLI call. ``script`` maps a question, or everything, to how it ends."""

    def __init__(self, host, target):
        self.host, self.target = host, target
        self.stop = asyncio.get_running_loop().create_future()

    def cancel(self, status="cancelled", reason="cancelled"):
        if not self.stop.done():
            self.stop.set_result((status, reason))

    async def run_turn(self, question, root, _label, timeout, *, keep):
        self.host.roots.append(root)
        self.host.sent.append((self.target.snapshot.effective_model, question))
        self.host.timeouts.append(timeout)
        self.host.running += 1
        self.host.peak = max(self.host.peak, self.host.running)
        try:
            script = self.host.script.get(question, self.host.script.get("*"))
            if script == "hang":
                status, error = await self.stop
            else:
                await asyncio.sleep(0)
                status, error = script or ("completed", None)
        finally:
            self.host.running -= 1
        answer = self.host.answer if status == "completed" else ""
        cost = {"model": "demo", "currency": "USD", "total": 0.5, "is_partial": status != "completed"}
        return Invocation(status, answer, AttemptMetrics(error_code=error, error_summary=error and "as the CLI said", duration_ms=self.host.took, output_tokens=self.host.tokens, input_tokens=self.host.tokens, usage_complete=self.host.tokens is not None),
                          cost, session_id=self.host.session, written=self.host.written)


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A real store and coordinator over fake calls."""
    access = permissions(tmp_path)
    host = SimpleNamespace(sent=[], timeouts=[], script={}, answer="ANSWER: 1", running=0, peak=0, costs=[], quotas=[], took=None, tokens=None, roots=[], sessions=[], session="", written="",
                           access=access, blocked=False, store=None, coordinator=None)
    host.store = BenchmarkStore(access, path=tmp_path / "bench" / "benchmark.sqlite3", blocked=lambda: host.blocked)
    host.coordinator = RunCoordinator(host.store)

    async def cost(target, invocation, **fields):
        host.costs.append(fields)

    async def quota(target, capture, invocation):
        host.quotas.append(target.kind)

    async def no_capture(target, command):
        return None

    monkeypatch.setattr(module, "CliAdapter", lambda target, _emit: Adapter(host, target))
    def command(_target, inputs, _root, _server, session):
        host.sessions.append(session)
        return host.names[inputs.prompt, inputs.attachments]

    monkeypatch.setattr(module, "build_command", command)
    monkeypatch.setattr(module, "renew", unchanged)
    monkeypatch.setattr(module.accounting, "record_cost", cost)
    monkeypatch.setattr(module.accounting, "record_quota", quota)
    monkeypatch.setattr(module.accounting, "start_quota", no_capture)
    host.names = {}
    for name in [*QUESTIONS, "exprlang-0"]:
        question = host.store.bank.question("legacy-24@1.0", name)
        inputs = host.store.bank.inputs(question)
        host.names[inputs.prompt, inputs.attachments] = name

    def create(models=("a",), questions=QUESTIONS, key="run", **settings):
        targets = [Target(TargetChoice("codex"), TargetSnapshot(
            "codex", "a"*64, "b"*64, "official", effective_model=model, capabilities=("text", "native_image"),
        ), "standardized", "codex", CliParamsConfig(), True) for model in models]
        run = host.store.create_run(OWNER, "legacy-24@1.0", [t.snapshot for t in targets], request_key=key,
                                    question_ids=questions, settings=RunSettings(**settings))
        rows = host.store.get_run(OWNER, run)["targets"]
        return run, {row["id"]: target for row, target in zip(rows, targets)}

    async def drain(run, targets):
        await asyncio.wait_for(host.coordinator.start(OWNER, run, targets), 10)
        return host.store.get_run(OWNER, run)

    async def sent(count):
        async def arrive():
            while len(host.sent) < count:
                await asyncio.sleep(0.005)
        await asyncio.wait_for(arrive(), 5)

    host.create, host.drain, host.wait_sent = create, drain, sent
    return host


def statuses(state):
    return [item["status"] for item in state["instances"]]


@pytest.mark.asyncio
async def test_a_model_that_used_its_own_output_limit_has_failed(bench):
    bench.script = {"*": ("cli_error", "model_token_limit")}
    # The Harness allows 128,000 tokens unless it is told more, which says nothing about the model.
    for tokens, status in ((393_216, "incorrect"), (128_000, "cli_error"), (None, "cli_error")):
        bench.tokens = tokens
        run, targets = bench.create(("deepseek-v4.1-flash", "nobody-knows"), QUESTIONS[:1], key=f"run{tokens}")
        assert statuses(await bench.drain(run, targets)) == [status, "cli_error"]
        first = reports.run_report(bench.store, OWNER, run)["instances"][0]
        assert (first["score"], first["error_code"]) == (0 if status == "incorrect" else None, "model_token_limit")


@pytest.mark.asyncio
async def test_one_question_through_a_real_process_keeps_its_answer(tmp_path, monkeypatch):
    answer = "ANSWER: 130.0, 22.4, 3.0, 124.9"
    cli = write_fake_cli(tmp_path, "codex", events=[
        {"type": "thread.started", "thread_id": "fake"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ])
    snapshot = TargetSnapshot("codex", "a"*64, "b"*64, "official", cli_version="1", effective_model="demo",
                              capabilities=("text", "native_image", "observed_tools"))
    target = Target(TargetChoice("codex"), snapshot, "standardized", str(cli), CliParamsConfig(), True)
    access = permissions(tmp_path)
    store = BenchmarkStore(access, path=tmp_path / "benchmark.sqlite3")
    run = store.create_run(OWNER, "legacy-24@1.0", [snapshot], request_key="coord", question_ids=["dials-0"])
    monkeypatch.setattr(module, "renew", unchanged)
    await asyncio.wait_for(RunCoordinator(store).start(
        OWNER, run, {store.get_run(OWNER, run)["targets"][0]["id"]: target}), 10)
    detail = store.get_run(OWNER, run)
    assert (detail["status"], statuses(detail)) == ("completed", ["passed"])
    artifacts = store.get_instance(OWNER, detail["instances"][0]["id"])["artifacts"]
    assert [item["logical_name"] for item in artifacts] == ["response.txt"]
    assert store.read_artifact(OWNER, artifacts[0]["id"])[1].decode() == answer


@pytest.mark.asyncio
async def test_questions_alternate_between_targets(bench):
    state = await bench.drain(*bench.create(("a", "b", "c"), repetitions=2))
    assert [model for model, _ in bench.sent] == ["a", "b", "c"] * 6
    assert state["status"] == "completed" and bench.peak == 1
    assert len({fields["attempt_id"] for fields in bench.costs}) == 18 == len(bench.quotas)
    # The account's name, as its chats record it.
    assert {(fields["user"], fields["run_id"]) for fields in bench.costs} == {("127.0.0.1", state["id"])}


@pytest.mark.asyncio
async def test_runs_share_the_ceiling_of_the_host(bench):
    bench.coordinator = RunCoordinator(bench.store, max_concurrency=2)
    bench.script["*"] = "hang"
    for key in ("one", "two"):
        bench.coordinator.start(OWNER, *bench.create(key=key, concurrency=3))
    await bench.wait_sent(2)
    await asyncio.sleep(0.05)
    assert len(bench.sent) == 2 and bench.coordinator.is_busy()
    await asyncio.wait_for(bench.coordinator.close(), 5)
    assert not bench.coordinator.is_busy()


@pytest.mark.asyncio
async def test_question_that_cannot_be_graded_or_asked_never_costs_a_call(bench):
    state = await bench.drain(*bench.create(questions=["registers-0", "exprlang-0"]))
    assert [name for _, name in bench.sent] == ["registers-0"]
    assert [item["skip_reason"] for item in state["instances"]] == [None, "requires_isolated_python"]
    assert statuses(state)[1] == "unsupported" and state["status"] == "incomplete"


@pytest.mark.asyncio
async def test_changed_target_stops_alone_without_a_call(bench, monkeypatch):
    async def renew(target):
        if target.snapshot.effective_model == "a":
            raise BenchmarkError("benchmark_target_changed", "changed")
        return target
    monkeypatch.setattr(module, "renew", renew)
    state = await bench.drain(*bench.create(("a", "b")))
    assert {model for model, _ in bench.sent} == {"b"} and len(bench.sent) == 3
    assert [t["stop_reason"] for t in state["targets"]] == ["benchmark_target_changed", None]
    assert [t["status"] for t in state["targets"]] == ["interrupted", "completed"]


@pytest.mark.asyncio
async def test_a_cli_switched_during_a_run_goes_on_and_both_versions_are_on_record(bench, monkeypatch):
    async def renew(target):
        return replace(target, snapshot=replace(target.snapshot, cli_version="2" if bench.sent else "1"))
    monkeypatch.setattr(module, "renew", renew)
    state = await bench.drain(*bench.create())
    assert state["status"] == "completed" and len(bench.sent) == 3
    assert (state["targets"][0]["cli_version"], state["targets"][0]["stop_reason"]) == ("1 → 2", None)


@pytest.mark.asyncio
async def test_failing_service_stops_its_target_and_a_failing_question_only_itself(bench):
    bench.script["registers-0"] = ("provider_error", "cli_busy")
    bench.script["registers-1"] = ("provider_error", "cli_usage_limit")
    state = await bench.drain(*bench.create())
    assert [name for _, name in bench.sent] == ["registers-0", "registers-1"]
    assert statuses(state) == ["provider_error"] * 3
    assert state["targets"][0]["stop_reason"] == "cli_usage_limit"
    answers = [reports.instance_report(bench.store, OWNER, item["id"]) for item in state["instances"]]
    # The last one was never asked.
    assert [answer["error_message"] for answer in answers] == ["as the CLI said", "as the CLI said", None]


@pytest.mark.asyncio
async def test_whoever_resumes_a_run_pays_for_the_rest_of_it(bench):
    bench.script["registers-1"] = ("provider_error", "cli_busy")
    run, targets = bench.create()
    await bench.drain(run, targets)
    admin = bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    bench.script.clear()
    assert bench.store.resume_run(admin, run, {key: target.snapshot.capabilities for key, target in targets.items()}, {})
    await asyncio.wait_for(bench.coordinator.start(admin, run, targets), 10)
    assert [cost["user"] for cost in bench.costs] == [bench.access.accounts.username_of(OWNER)] * 3 + ["admin"]
    assert "provider_error" not in statuses(bench.store.get_run(OWNER, run))


@pytest.mark.asyncio
async def test_revoked_rights_end_the_run_without_another_call(bench, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise BenchmarkError("benchmark_forbidden", "revoked", status=403)
    run, targets = bench.create()
    monkeypatch.setattr(bench.access, "require_run", refuse)
    state = await bench.drain(run, targets)
    assert not bench.sent and statuses(state) == ["interrupted"] * 3
    assert (state["status"], state["stop_reason"]) == ("interrupted", "benchmark_forbidden")


@pytest.mark.asyncio
async def test_run_timeout_ends_the_run_and_its_call(bench):
    bench.script["*"] = "hang"
    state = await bench.drain(*bench.create(run_timeout_seconds=1, timeout_seconds=77))
    assert bench.timeouts == [2 * 77]
    assert statuses(state) == ["interrupted"] * 3 and state["stop_reason"] == "run_timeout"
    attempt = bench.store.get_instance(OWNER, state["instances"][0]["id"])["attempts"][0]
    assert attempt["error_code"] == "run_timeout" and attempt["finished_at"]


@pytest.mark.asyncio
async def test_overtime_costs_points_until_nothing_is_left_at_twice_the_limit(bench):
    async def ask(minutes, answer="ANSWER: 130.0, 22.4, 3.0, 124.9"):
        bench.took, bench.answer = int(minutes * 60_000), answer
        run, targets = bench.create(questions=["dials-0"], key=f"after-{len(bench.sent)}")
        await bench.drain(run, targets)
        result, = reports.run_report(bench.store, OWNER, run)["instances"]
        return result["status"], result["score"], result["kept"]

    assert await ask(15) == ("passed", 100, None)
    assert await ask(18) == ("partial", 80, 0.8)
    assert await ask(22.5) == ("partial", 50, 0.5)
    assert await ask(30) == ("incorrect", 0, 0)
    assert await ask(20, "none") == ("format_error", 0, 0.6667)
    assert set(bench.timeouts) == {1800}
    # The call that was stopped there has a result like any other wrong answer, and nobody asks again.
    bench.script["*"] = ("model_timeout", "question_timeout")
    run, targets = bench.create(key="stopped")
    await bench.drain(run, targets)
    report = reports.run_report(bench.store, OWNER, run)
    assert (report["status"], report["resumable"]) == ("completed", 0)
    assert {(item["status"], item["score"], item["error_code"]) for item in report["instances"]} == {("incorrect", 0, "question_timeout")}


@pytest.mark.asyncio
async def test_cancelling_a_question_a_target_and_the_run_ends_running_calls(bench):
    bench.script["*"] = "hang"
    run, targets = bench.create(("a", "b"))
    task = bench.coordinator.start(OWNER, run, targets)
    first, second = list(targets)
    await bench.wait_sent(1)
    instances = bench.store.get_run(OWNER, run)["instances"]
    await bench.coordinator.cancel(OWNER, run, instance_id=instances[0]["id"])
    await bench.wait_sent(2)
    assert bench.sent[1][0] == "b"
    await bench.coordinator.cancel(OWNER, run, target_id=second)
    await bench.wait_sent(3)
    state = bench.store.get_run(OWNER, run)
    assert state["status"] == "running" and state["targets"][1]["status"] == "cancelled"
    assert bench.sent[2] == ("a", QUESTIONS[1])
    await asyncio.wait_for(bench.coordinator.cancel(OWNER, run), 5)
    assert task.done()
    state = bench.store.get_run(OWNER, run)
    assert state["status"] == "cancelled" and set(statuses(state)) == {"cancelled"} and len(bench.sent) == 3


@pytest.mark.asyncio
async def test_resuming_during_the_last_call_of_a_paused_run_loses_no_question(bench):
    bench.script.update({QUESTIONS[0]: "hang", QUESTIONS[1]: "hang"})
    run, targets = bench.create(concurrency=2)
    task = bench.coordinator.start(OWNER, run, targets)
    await bench.wait_sent(2)
    calls = [adapter for _, adapter in bench.coordinator._runs[run].calls.values()]
    bench.store.set_paused(OWNER, run, True)
    calls[1].cancel("model_timeout", "question_timeout")
    # Its worker finds the run paused and leaves the third question queued.
    while len(bench.quotas) < 1 or bench.coordinator._runs[run].queue:
        await asyncio.sleep(0.005)
    await asyncio.sleep(0.05)
    assert statuses(bench.store.get_run(OWNER, run)) == ["running", "incorrect", "queued"]

    bench.store.set_paused(OWNER, run, False)
    assert bench.coordinator.start(OWNER, run, targets) is task
    calls[0].cancel("model_timeout", "question_timeout")
    await asyncio.wait_for(task, 10)
    assert len(bench.sent) == 3 and "queued" not in statuses(bench.store.get_run(OWNER, run))


@pytest.mark.asyncio
async def test_run_that_starts_paused_waits_for_its_resume(bench):
    run, targets = bench.create()
    bench.store.set_paused(OWNER, run, True)
    assert statuses(await bench.drain(run, targets)) == ["queued"] * 3
    bench.store.set_paused(OWNER, run, False)
    assert (await bench.drain(run, targets))["status"] == "completed"


@pytest.mark.asyncio
async def test_result_that_cannot_be_stored_ends_the_run_and_leaves_nothing_running(bench, monkeypatch):
    def full(*_args, **_kwargs):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(bench.store, "finish_attempt", full)
    state = await bench.drain(*bench.create())
    # No further call is paid for, and the one that was is on the Cost page.
    assert len(bench.sent) == len(bench.costs) == 1
    assert statuses(state) == ["interrupted"] * 3 and state["stop_reason"] == "coordinator_failed"


@pytest.mark.asyncio
async def test_grader_failure_and_unstorable_answer_stay_with_their_question(bench, monkeypatch):
    bench.answer = "ANSWER: \ud800"
    grade = module.grade
    monkeypatch.setattr(module, "grade", lambda material, answer, **kw: 1 / 0 if material.question.question_id == QUESTIONS[0]
                        else grade(material, answer, **kw))
    state = await bench.drain(*bench.create())
    assert statuses(state)[0] == "grader_error" and len(bench.sent) == 3
    assert "running" not in statuses(state) and "interrupted" not in statuses(state)


@pytest.mark.asyncio
async def test_shutdown_while_a_target_is_checked_starts_no_call(bench, monkeypatch):
    checking, release = asyncio.Event(), asyncio.Event()

    async def renew(target):
        checking.set()
        await release.wait()
        return target
    monkeypatch.setattr(module, "renew", renew)
    run, targets = bench.create()
    bench.coordinator.start(OWNER, run, targets)
    await asyncio.wait_for(checking.wait(), 5)
    closing = asyncio.create_task(bench.coordinator.close())
    await asyncio.sleep(0)
    release.set()
    await asyncio.wait_for(closing, 5)
    assert not bench.sent and statuses(bench.store.get_run(OWNER, run)) == ["interrupted"] * 3


@pytest.mark.asyncio
async def test_host_shutdown_records_every_run_while_storage_is_blocked(bench):
    host = BenchmarkHost(bench.access, blocked=lambda: bench.blocked)
    host._store, host._coordinator = bench.store, bench.coordinator
    bench.script["*"] = "hang"
    runs = []
    for key in ("one", "two"):
        run, targets = bench.create(key=key)
        await host.start(OWNER, run, targets)
        runs.append(run)
    await bench.wait_sent(2)
    assert host.is_busy()
    bench.blocked = True
    await asyncio.wait_for(host.close(), 5)
    assert bench.running == 0 and not bench.quotas and not host.is_busy()
    with pytest.raises(BenchmarkError):
        bench.store.get_run(OWNER, runs[0])
    after = BenchmarkStore(bench.access, path=bench.store.database.path)
    for run in runs:
        state = after.get_run(OWNER, run)
        assert statuses(state) == ["interrupted"] * 3 and state["stop_reason"] == "host_interrupted"


async def broken_off(bench, *, kind="claude", ends=("cli_error", "cli_failed"), key="run", questions=QUESTIONS[:1]):
    """A question whose call broke off, and what resumes its run."""
    bench.session, bench.script = "s1", {"*": ends}
    run, targets = bench.create(questions=questions, key=key)
    targets = {name: replace(target, choice=TargetChoice(kind)) for name, target in targets.items()}
    state = await bench.drain(run, targets)
    bench.script = {}

    async def resume(goes_on, **changes):
        assert bench.store.resume_run(OWNER, run, {name: target.snapshot.capabilities for name, target in targets.items()}, {}, **changes)
        await asyncio.wait_for(bench.coordinator.start(OWNER, run, targets, goes_on=goes_on), 10)
        return bench.store.last_attempt(state["instances"][0]["id"])

    return run, state["instances"][0]["id"], resume


@pytest.mark.asyncio
@pytest.mark.parametrize("kind, tokens", [("claude", 30), ("codex", 20)])
async def test_a_question_that_goes_on_counts_with_all_of_its_session(bench, kind, tokens):
    bench.took, bench.tokens = 400_000, 10
    run, instance, resume = await broken_off(bench, kind=kind)
    assert bench.roots[0].is_dir() and bench.store.sessions.counts() == {run: 1}
    bench.took, bench.tokens = 100_000, 20
    attempt = await resume(True)
    assert bench.sessions == ["", "s1"] and bench.roots[0] == bench.roots[1]
    # Codex tells the total of the thread by itself.
    assert (attempt["attempt_kind"], attempt["duration_ms"], attempt["output_tokens"]) == ("continued", 500_000, tokens)
    assert bench.timeouts[1] == bench.timeouts[0] - 400
    assert not bench.roots[0].exists() and not bench.store.sessions.counts()


@pytest.mark.asyncio
async def test_the_clock_of_a_question_that_goes_on_shows_the_time_of_its_session(bench):
    bench.took = 400_000
    run, _, resume = await broken_off(bench)
    for goes_on, spent in ((True, 400_000), (False, 0)):
        bench.script = {"*": ("cli_error", "cli_failed")}
        attempt = await resume(goes_on)
        shown = reports.run_report(bench.store, OWNER, run)["instances"][0]["started_at"]
        assert attempt["started_at"] - shown == spent


@pytest.mark.asyncio
async def test_a_run_goes_on_with_another_number_of_questions_at_the_same_time(bench):
    run, targets = bench.create(models=("a", "b"))
    bench.script = {"*": ("cli_error", "cli_failed")}
    await bench.drain(run, targets)
    assert bench.peak == 1
    bench.script, asked = {"*": "hang"}, len(bench.sent)
    assert bench.store.resume_run(OWNER, run, {name: target.snapshot.capabilities for name, target in targets.items()}, {}, concurrency=3)
    bench.coordinator.start(OWNER, run, targets)
    await bench.wait_sent(asked + 3)
    await asyncio.wait_for(bench.coordinator.close(), 5)
    assert bench.peak == 3 and bench.store.get_run(OWNER, run)["settings"]["concurrency"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("rest, status", [("2.4, 3.0, 124.9", "passed"), ("ANSWER: 1, 1, 1, 1", "incorrect")])
async def test_an_answer_that_was_cut_counts_with_its_second_part(bench, rest, status):
    bench.written = "ANSWER: 130.0, 2"
    _, _, resume = await broken_off(bench, questions=["dials-0"])
    bench.answer = rest
    assert (await resume(True))["status"] == status


@pytest.mark.asyncio
async def test_a_question_that_starts_over_leaves_nothing_of_its_session(bench):
    bench.took = 400_000
    _, _, resume = await broken_off(bench)
    bench.took = 100_000
    attempt = await resume(False)
    assert bench.sessions == ["", ""] and (attempt["attempt_kind"], attempt["duration_ms"]) == ("resumed", 100_000)
    assert not any(root.exists() for root in bench.roots) and not bench.store.sessions.counts()


@pytest.mark.asyncio
async def test_only_a_session_with_the_whole_question_is_kept(bench):
    for index, (ends, kept) in enumerate([
        (("provider_error", "cli_usage_limit"), True), (("cli_error", "model_token_limit"), True), (("cancelled", "cancelled"), True),
        (("cli_error", "context_shortened"), False), (("cli_error", "tools_unavailable"), False), (("model_timeout", "question_timeout"), False),
        (("completed", None), False),
    ]):
        run, _, _ = await broken_off(bench, ends=ends, key=f"run{index}")
        assert (bench.store.sessions.counts()[run], bench.roots[-1].exists()) == (kept, kept), ends
    # Deleting a run takes its session along, and an old one goes by itself.
    runs = list(bench.store.sessions.counts())
    bench.store.delete_run(OWNER, runs[0])
    assert len(bench.store.sessions.counts()) == 2 and sum(root.exists() for root in bench.roots) == 2
    left = [root for root in bench.roots if root.exists()]
    os.utime(left[0], (time.time() - 8 * 86_400,) * 2)
    bench.store.sessions.forget()
    assert not left[0].exists() and left[1].exists()
    bench.store.sessions.forget(run_id=next(iter(bench.store.sessions.counts())))
    assert not left[1].exists()


@pytest.mark.asyncio
async def test_a_session_survives_when_the_model_could_not_be_asked(bench, monkeypatch):
    bench.took = 400_000
    run, _, resume = await broken_off(bench)
    build = module.build_command
    monkeypatch.setattr(module, "build_command", lambda *_args: (_ for _ in ()).throw(BenchmarkError("benchmark_policy_unavailable", "no")))
    attempt = await resume(True)
    assert (attempt["status"], attempt["duration_ms"]) == ("sandbox_error", 400_000) and bench.store.sessions.counts() == {run: 1}
    monkeypatch.setattr(module, "build_command", build)
    assert (await resume(True))["duration_ms"] == 800_000 and bench.sessions[-1] == "s1"


def test_what_codex_and_claude_keep_of_a_call_is_deleted(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    root = tmp_path / "orbit-benchmark-a_b"
    root.mkdir()
    day = tmp_path / "codex" / "sessions" / time.strftime("%Y/%m/%d")
    day.mkdir(parents=True)
    own, other = (day / f"rollout-2026-12-31T00-00-00-{digit * 8}-0000-7000-8000-{digit * 12}.jsonl" for digit in "12")
    projects = [tmp_path / "claude" / "projects" / name for name in ("-tmp-orbit-benchmark-a-b-work", "-home-me")]
    for session_id in ("", own.stem[-36:], f"../{own.stem[-36:]}"):
        own.write_text(json.dumps({"cwd": str(root / "work")}) + "\n")
        other.write_text(json.dumps({"cwd": "/home/me"}) + "\n")
        forget_session("codex", root, session_id, "/nonexistent/codex")
        # A thread is found by its folder when nobody knows its name, and a strange name deletes nothing.
        assert own.exists() == session_id.startswith("..") and other.exists()
    for folder in projects:
        folder.mkdir(parents=True)
    forget_session("claude", root, "s1", "claude")
    assert [folder.exists() for folder in projects] == [False, True]
