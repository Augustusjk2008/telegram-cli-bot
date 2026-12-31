import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from bot.benchmarks.contracts import Grade
from bot.benchmarks.database import Database
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import AttemptMetrics, RunSettings
from bot.benchmarks.reports import run_report
from bot.benchmarks.store import BenchmarkStore
from tests.benchmark_support import OWNER, SUITE, TARGET, one, permissions, result


def test_lazy_schema_migration_reopen_and_forward_guard(tmp_path):
    path = tmp_path / "评测 数据" / "benchmark.sqlite3"
    db = Database(path)
    assert not path.exists()
    with db.transaction() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    with Database(path).transaction(write=True) as conn:
        conn.execute("PRAGMA user_version=9")
    with pytest.raises(ValueError, match="unsupported benchmark schema"):
        with Database(path).transaction():
            pytest.fail("a newer schema cannot be used")


def test_matrix_is_idempotent_ordered_and_preserves_snapshots(tmp_path):
    access = permissions(tmp_path)
    store = BenchmarkStore(access)
    params = dict(request_key="request1", title="离线对比", question_ids=["dials-0", "lines-1"],
                  settings=RunSettings(repetitions=2, max_invocations=8, execution_profile="existing"))
    targets = [TARGET, replace(TARGET, requested_effort="low", provider_identity="other")]
    run_id = store.create_run(OWNER, SUITE, targets, **params)
    assert store.create_run(OWNER, SUITE, targets, **params) == run_id
    with pytest.raises(BenchmarkError, match="请求"):
        store.create_run(OWNER, SUITE, targets[::-1], **params)
    with pytest.raises(ValueError, match="budget"):
        store.create_run(OWNER, SUITE, targets, request_key="other", settings=RunSettings(max_invocations=1))
    snapshot = BenchmarkStore(access).get_run(OWNER, run_id)
    assert snapshot["execution_profile"] == "existing"
    assert len(snapshot["instances"]) == 8
    assert [t["requested_effort"] for t in snapshot["targets"]] == ["high", "low"]
    for n, row in enumerate(snapshot["instances"]):
        assert row["repetition"] == n // 4 + 1
        assert row["target_id"] == snapshot["targets"][n % 2]["id"]
        assert row["instance_digest"] == snapshot["seed_manifest"][n // 2 % 2]["instance_digest"]
    assert len(store.list_runs(OWNER)) == 1
    for private in ("anchor_identity", "owner_account_id", "request_key", "storage_key", str(tmp_path)):
        assert private not in json.dumps(snapshot)


def test_multiple_connections_cannot_duplicate_a_run_or_claim(tmp_path):
    access = permissions(tmp_path)
    stores = [BenchmarkStore(access) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=4) as workers:
        runs = list(workers.map(one, stores))
        assert len(set(runs)) == 1
        claims = list(workers.map(lambda store: store.claim_attempt(OWNER, *runs[0]), stores))
    assert sum(c is not None for c in claims) == 1
    s = stores[0]
    attempt = next(c for c in claims if c)
    with pytest.raises(ValueError, match="claimed instance"):
        s.finish_attempt(attempt, replace(result(), instance_digest="x"))
    s.finish_attempt(attempt, result(), metrics=AttemptMetrics(input_tokens=0, duration_ms=250))
    with pytest.raises(BenchmarkError, match="已结束"):
        s.finish_attempt(attempt, result(wrong=True))
    assert not s.claim_attempt(OWNER, *runs[0])
    data = s.get_instance(OWNER, runs[0][1])
    assert len(data["attempts"]) == len(data["grades"]) == 1
    metrics = data["attempts"][0]
    assert metrics["input_tokens"] == 0 and metrics["output_tokens"] is None
    assert metrics["cost_amount"] is None and not metrics["usage_complete"]
    assert data["grades"][0]["passed"]
    assert s.get_run(OWNER, runs[0][0])["status"] == "completed"
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with s.database.transaction(write=True) as db:
            db.execute("UPDATE benchmark_grades SET score=0")


def test_regrading_preserves_historical_outcomes(tmp_path):
    store = BenchmarkStore(permissions(tmp_path))
    run, instance = one(store)
    attempt = store.claim_attempt(OWNER, run, instance)
    # Simulate a previously installed grading version recorded in a historical run.
    old = replace(result(wrong=True), grader_version="1.0.0", grader_digest="c"*64, instance_digest="d"*64)
    with store.database.transaction(write=True) as db:
        db.execute("UPDATE benchmark_instances SET grader_version=?, grader_digest=?, instance_digest=?",
                   (old.grader_version, old.grader_digest, old.instance_digest))
    store.finish_attempt(attempt, old)
    store.append_regrade(OWNER, attempt, result())
    detail = store.get_instance(OWNER, instance)
    assert detail["status"] == "incorrect"
    assert [(g["grader_version"], g["score"]) for g in detail["grades"]] == [("1.0.0", 0), ("2.0.0", 100)]
    with pytest.raises(sqlite3.IntegrityError):
        store.append_regrade(OWNER, attempt, result())


def test_cancellation_and_interruption_never_replay_completed_or_busy_attempts(tmp_path):
    store = BenchmarkStore(permissions(tmp_path))
    run = store.create_run(OWNER, SUITE, [TARGET], request_key="one", question_ids=["dials-0", "lines-1"])
    first, second = [item["id"] for item in store.get_run(OWNER, run)["instances"]]
    store.finish_attempt(store.claim_attempt(OWNER, run, first), result())
    assert store.claim_attempt(OWNER, run, second)
    assert store.interrupt_unfinished() == 1
    assert store.interrupt_unfinished() == 0
    assert store.get_run(OWNER, run)["status"] == "interrupted"
    assert store.get_instance(OWNER, first)["grades"][0]["score"] == 100
    assert store.get_instance(OWNER, second)["attempts"][0]["status"] == "interrupted"
    assert store.claim_attempt(OWNER, run, second) is None
    run, instance = one(store, key="two")
    store.request_cancel(OWNER, run)
    assert store.get_run(OWNER, run)["status"] == "cancelled"
    assert store.claim_attempt(OWNER, run, instance) is None


def test_resuming_asks_again_only_what_has_no_answer(tmp_path):
    now = [1_000]
    store = BenchmarkStore(permissions(tmp_path), clock=lambda: now[0])
    names = ["registers-0", "lines-1", "dials-0", "gridpaths-0", "shapes-0", "tangle-0"]
    other = replace(TARGET, effective_model="other")
    run = store.create_run(OWNER, SUITE, [TARGET, other], request_key="one", question_ids=names)
    ends = ["passed", "incorrect", "provider_error", "model_timeout", "grader_error", "cancelled"]
    for item in store.get_run(OWNER, run)["instances"]:
        status = ends[names.index(item["question_id"])]
        if status != "cancelled":
            question = store.bank.question(SUITE, item["question_id"])
            points = {"passed": (100, True), "incorrect": (0, False)}.get(status)
            grade = Grade.unscored(question, status, "why")
            if points:
                grade = replace(grade, score=points[0], diagnostic_score=points[0], passed=points[1])
            store.finish_attempt(store.claim_attempt(OWNER, run, item["id"], cli_version="1"), grade)
    now[0] += 5_000
    store.request_cancel(OWNER, run)
    before = store.get_run(OWNER, run)
    now[0] += 10**9
    here, there = [target["id"] for target in before["targets"]]

    assert store.resume_run(OWNER, run, {here: TARGET.capabilities}, {there: "benchmark_cli_missing"})
    # A second click finds the run under way.
    assert not store.resume_run(OWNER, run, {here: TARGET.capabilities}, {})
    after = store.get_run(OWNER, run)
    statuses = {target: [item["status"] for item in after["instances"] if item["target_id"] == target] for target in (here, there)}
    assert statuses == {here: ["passed", "incorrect", "queued", "queued", "grader_error", "queued"], there: ends}
    assert (after["status"], after["finished_at"], after["cancel_requested"]) == ("running", None, False)
    assert [target["stop_reason"] for target in after["targets"]] == [None, "benchmark_cli_missing"]

    # What was tried before leaves its question, and its attempt stays on record.
    dials = next(item["id"] for item in after["instances"] if item["target_id"] == here and item["question_id"] == "dials-0")
    shown = next(item for item in run_report(store, OWNER, run)["instances"] if item["id"] == dials)
    assert (shown["status"], shown["started_at"], shown["error_code"]) == ("queued", None, None)
    store.finish_attempt(store.claim_attempt(OWNER, run, dials, cli_version="2"), result())
    detail = store.get_instance(OWNER, dials)
    assert [(a["attempt_number"], a["attempt_kind"], a["status"]) for a in detail["attempts"]] == [
        (1, "initial", "provider_error"), (2, "resumed", "passed")]
    now[0] += 2_000
    store.request_cancel(OWNER, run)
    after = store.get_run(OWNER, run)
    assert [target["cli_version"] for target in after["targets"]] == ["1 → 2", "1"]
    # The break before it was resumed does not count.
    assert after["finished_at"] - after["started_at"] == 7_000

    store.stop_pending(run, "x")
    for capabilities, code in (({}, "benchmark_nothing_to_resume"), ({"target_x": TARGET.capabilities}, "benchmark_nothing_to_resume")):
        with pytest.raises(BenchmarkError) as exc:
            store.resume_run(OWNER, run, capabilities, {})
        assert exc.value.code == code
    with store.database.transaction(write=True) as db:
        db.execute("UPDATE benchmark_instances SET grader_version='1.0.0' WHERE target_id=? AND status='cancelled'", (here,))
    with pytest.raises(BenchmarkError) as exc:
        store.resume_run(OWNER, run, {here: TARGET.capabilities}, {})
    assert exc.value.code == "benchmark_suite_changed"


def test_only_the_chosen_questions_are_asked_again(tmp_path):
    store = BenchmarkStore(permissions(tmp_path))
    run = store.create_run(OWNER, SUITE, [TARGET], request_key="one", question_ids=["registers-0", "lines-1", "dials-0"])
    failed, chosen, _ = [item["id"] for item in store.get_run(OWNER, run)["instances"]]
    question = store.bank.question(SUITE, store.get_instance(OWNER, failed)["question_id"])
    store.finish_attempt(store.claim_attempt(OWNER, run, failed), Grade.unscored(question, "cli_error", "cli_failed"))
    store.request_cancel(OWNER, run)
    (target,) = store.get_run(OWNER, run)["targets"]
    ready = {target["id"]: TARGET.capabilities}

    with pytest.raises(BenchmarkError) as exc:
        store.resume_run(OWNER, run, ready, {}, only={"instance_of_another_run"})
    assert exc.value.code == "benchmark_nothing_to_resume"
    assert store.resume_run(OWNER, run, ready, {}, only={chosen})
    assert [item["status"] for item in store.get_run(OWNER, run)["instances"]] == ["cli_error", "queued", "cancelled"]
    # The run ends without the others, which can still be asked later.
    store.request_cancel(OWNER, run)
    report = run_report(store, OWNER, run)
    assert report["finished_at"] and [item["status"] for item in report["instances"]] == ["cli_error", "cancelled", "cancelled"]
    assert store.resume_run(OWNER, run, ready, {})
    assert {item["status"] for item in store.get_run(OWNER, run)["instances"]} == {"queued"}


def test_snapshots_do_not_take_paths_credentials_or_arbitrary_launch_config():
    with pytest.raises(TypeError):
        replace(TARGET, api_key="sensitive")
    for key, value in [("provider_identity", "https://service"), ("executable_fingerprint", "/bin/agent"),
                       ("requested_model", "C:\\path"), ("requested_effort", 'bad"flag')]:
        with pytest.raises(ValueError):
            replace(TARGET, **{key: value})
    with pytest.raises(ValueError):
        AttemptMetrics(input_tokens=True)
    with pytest.raises(ValueError):
        AttemptMetrics(cost_amount="1.00")
