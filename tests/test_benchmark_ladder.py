"""What enters the ladder, what it counts, and what it protects."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from bot.benchmarks import ladder, reports
from bot.benchmarks.bank.registry import LADDER
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import RunSettings
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import CAPABILITIES
from bot.web.auth_store import CAP_CHAT_SEND
from tests.benchmark_support import OWNER, SUITE, TARGET, permissions
from tests.test_agent_providers import host  # noqa: F401
from tests.test_benchmark_routes import api, bench  # noqa: F401

MODEL = replace(TARGET, effective_model="demo", effective_effort="high")


def finished(store: BenchmarkStore, *targets, key="one", suite=LADDER, status="passed", ended=1, **changes) -> list[str]:
    """A run that ended with this status for every question that was sent."""
    run = store.create_run(OWNER, suite, targets, request_key=key, settings=RunSettings(**changes))
    with store.database.transaction(write=True) as db:
        db.execute("UPDATE benchmark_instances SET status=? WHERE run_id=? AND skip_reason IS NULL", (status, run))
        db.execute("UPDATE benchmark_runs SET status='completed',finished_at=? WHERE id=?", (ended, run))
        return [row[0] for row in db.execute("SELECT id FROM benchmark_targets WHERE run_id=? ORDER BY ordinal", (run,))]


def change(store: BenchmarkStore, target: str, question: str, status: str, repetition: int = 1) -> None:
    with store.database.transaction(write=True) as db:
        assert db.execute("UPDATE benchmark_instances SET status=? WHERE target_id=? AND question_id=? AND repetition=?",
                          (status, target, question, repetition)).rowcount == 1


def refused(code: str, call, *args, **options) -> None:
    with pytest.raises(BenchmarkError) as caught:
        call(*args, **options)
    assert caught.value.code == code


def test_a_question_counts_when_solved_and_repetitions_share_it(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    assert ladder.read(store, OWNER)["results"] == [] and store.database.is_empty()
    target, = finished(store, MODEL, repetitions=2)
    for question, status, repetition in (("registers-0", "partial", 1), ("machine-0", "model_timeout", 1),
                                         ("machine-0", "format_error", 2), ("dials-0", "incorrect", 1)):
        change(store, target, question, status, repetition)
    ladder.enter(store, OWNER, target)
    ladder.enter(store, OWNER, target)
    state = ladder.read(store, OWNER)
    assert [(item["id"], item["questions"], item["weight"]) for item in state["abilities"]] == [
        ("reasoning", 18, 38), ("coding", 14, 24), ("seeing", 14, 19), ("instructions", 14, 14), ("efficiency", 46, 5)]
    result, = state["results"]
    assert result["solved"] == {"reasoning": 16.5, "coding": 14, "seeing": 13.5, "instructions": 14, "efficiency": 0}
    assert (result["model"], result["effort"], result["unanswered"]) == ("demo", "high", 0)


def test_a_late_solution_counts_for_what_overtime_has_left(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    target, = finished(store, MODEL)
    ladder.enter(store, OWNER, target)
    # Both have 70 points: one was right and late, the other one is only partly right.
    for question, worth in (("registers-0", 100), ("machine-0", 70)):
        change(store, target, question, "partial")
        with store.database.transaction(write=True) as db:
            db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at)
                          SELECT 'a-'||id,run_id,id,'main',1,'initial',status,1 FROM benchmark_instances WHERE question_id=?""", (question,))
            db.execute("""INSERT INTO benchmark_grades SELECT 'g-'||id,run_id,id,'a-'||id,grader_version,grader_digest,instance_digest,
                          status,70,?,100,0,'{}',1 FROM benchmark_instances WHERE question_id=?""", (worth, question))
    result, = ladder.read(store, OWNER)["results"]
    assert result["solved"]["reasoning"] == 16.7


def test_efficiency_is_the_solved_text_questions_at_the_price_of_their_tokens(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    target, = finished(store, MODEL)
    ladder.enter(store, OWNER, target)
    change(store, target, "registers-0", "incorrect")
    with store.database.transaction(write=True) as db:
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,duration_ms)
                      SELECT 'a-'||id,run_id,id,'main',1,'initial',status,1,3000 FROM benchmark_instances WHERE target_id=?""", (target,))

    def efficiency(tokens: int) -> tuple[float, int]:
        """A picture's tokens must not matter, and one question took three times as many as the others."""
        with store.database.transaction(write=True) as db:
            db.execute("""UPDATE benchmark_attempts SET output_tokens=CASE (SELECT question_id FROM benchmark_instances WHERE id=instance_id)
                          WHEN 'dials-0' THEN 9000000 WHEN 'machine-0' THEN ?*3 WHEN 'machine-3' THEN NULL ELSE ? END""", (tokens, tokens))
        result, = ladder.read(store, OWNER)["results"]
        assert result["ms_per_question"] == 3000
        return round(result["solved"]["efficiency"], 2), result["tokens_per_question"]

    # 45 questions report tokens, so the mean is 47/45 of the usual number. One of the 46 was not solved.
    assert [efficiency(tokens)[1] for tokens in (4500, 45000)] == [4700, 47000]
    assert efficiency(100)[0] == 45
    assert efficiency(4000 * 45 // 47)[0] == 45
    assert efficiency(16000 * 45 // 47)[0] == 22.5
    assert efficiency(64000)[0] == 0


def test_weights_from_before_efficiency_keep_their_proportions(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    finished(store, MODEL)
    for old, new in (([35, 25, 25, 15], [33, 24, 24, 14, 5]), ([100, 0, 0, 0], [95, 0, 0, 0, 5]), ([40, 25, 20, 15], [38, 24, 19, 14, 5])):
        with store.database.transaction(write=True) as db:
            db.execute("INSERT OR REPLACE INTO benchmark_ladder_weights VALUES (?,?)",
                       (OWNER, json.dumps(dict(zip(("reasoning", "coding", "seeing", "instructions"), old)))))
        assert [item["weight"] for item in ladder.read(store, OWNER)["abilities"]] == new


def test_what_says_nothing_about_the_model_has_to_be_accepted(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    blind = replace(MODEL, capabilities=("text",))
    vendor, harness, other = finished(store, blind, replace(blind, cli_type="deepseek", provider_identity="x"), replace(MODEL, effective_effort="low"))
    # Codex knows that its own model reads no pictures. The Harness may be wrong about it.
    ladder.enter(store, OWNER, vendor)
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, harness)
    ladder.enter(store, OWNER, harness, accept_unanswered=True)
    change(store, other, "registers-0", "provider_error")
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, other)
    assert {(item["cli_type"], item["solved"]["seeing"], item["unanswered"]) for item in ladder.read(store, OWNER)["results"]} == {
        ("codex", 0, 0), ("deepseek", 0, 14)}

    # An answer of another model is none of this one.
    change(store, other, "registers-0", "passed")
    with store.database.transaction(write=True) as db:
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,identity_mismatch)
                      SELECT 'a',run_id,id,'main',1,'initial',status,1,1 FROM benchmark_instances WHERE target_id=? LIMIT 1""", (other,))
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, other)


def test_only_finished_full_runs_of_a_known_model_enter_and_stay_protected(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    running, = finished(store, MODEL, key="running", ended=None)
    older, = finished(store, MODEL, key="older", suite=SUITE)
    unnamed, = finished(store, TARGET, key="unnamed")
    for code, target in (("benchmark_run_busy", running), ("benchmark_ladder_suite", older),
                         ("benchmark_ladder_model", unnamed), ("benchmark_not_found", "target_x")):
        refused(code, ladder.enter, store, OWNER, target, accept_unanswered=True)

    target, = finished(store, MODEL, retention_days=0)
    ladder.enter(store, OWNER, target)
    run = next(item for item in reports.list_runs(store, OWNER)["runs"] if item["targets"][0]["on_ladder"])
    refused("benchmark_run_protected", store.delete_run, OWNER, run["id"])
    ladder.leave(store, OWNER, target)
    assert ladder.read(store, OWNER)["results"] == []
    store.delete_run(OWNER, run["id"])


def test_advanced_suites_add_points_of_their_own(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")

    def grade(target: str, question: str, status: str, score: float | None) -> None:
        change(store, target, question, status)
        with store.database.transaction(write=True) as db:
            instance = db.execute("SELECT id,run_id FROM benchmark_instances WHERE target_id=? AND question_id=?", (target, question)).fetchone()
            attempt = f"a-{instance[0]}"
            db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at)
                          VALUES (?,?,?,'main',1,'initial',?,1)""", (attempt, instance[1], instance[0], status))
            db.execute("""INSERT INTO benchmark_grades (id,run_id,instance_id,attempt_id,grader_version,grader_digest,instance_digest,status,score,max_score,details_json,created_at)
                          VALUES (?,?,?,?,'1','x','x',?,?,100,'{}',1)""", (f"g-{attempt}", instance[1], instance[0], attempt, status, score))

    def parts(target: str) -> tuple[dict, float]:
        result = next(item for item in ladder.read(store, OWNER)["results"] if item["id"] == target)
        assert result["suite_id"] != LADDER and "solved" not in result
        return {item["id"]: (item["points"], item["of"]) for item in result["parts"]}, result["points"]

    full = replace(MODEL, capabilities=CAPABILITIES)
    target, = finished(store, full, suite="space-facts@1.0", status="incorrect")
    space, facts = ([item.question_id for item in store.bank.suite("space-facts@1.0") if item.dimensions[0] == name]
                    for name in ("spatial", "knowledge"))
    grade(target, space[0], "passed", 100)
    # Half of a body is not a body, but five known facts of ten are five known facts.
    grade(target, space[1], "partial", 90)
    grade(target, facts[0], "partial", 50)
    grade(target, facts[1], "passed", 80)
    ladder.enter(store, OWNER, target)
    assert parts(target) == ({"spatial": (125, 2500), "knowledge": (162.5, 2500)}, 287.5)

    target, = finished(store, full, suite="projects@1.0", status="incorrect", key="projects")
    grade(target, "dunlin-0", "partial", 60)
    grade(target, "window-0", "passed", 100)
    grade(target, "landing-0", "submitted", None)
    grade(target, "pelican-0", "submitted", None)
    # Waiting for a score is no reason to stay out. The points follow.
    ladder.enter(store, OWNER, target)
    pages = {item["question_id"]: item["id"] for item in reports.run_report(store, OWNER, next(
        run["id"] for run in reports.list_runs(store, OWNER)["runs"] if run["suite_id"] == "projects@1.0"))["instances"]}
    store.rate(OWNER, pages["landing-0"], 80)
    assert parts(target) == ({"window": (750, 750), "wal": (0, 750), "dunlin": (1200, 2000), "landing": (600, 750),
                              "pelican": (0, 750)}, 2550)
    assert [part["id"] for item in ladder.read(store, OWNER)["results"] for part in item["parts"] if part["waiting"]] == ["pelican"]


@pytest.mark.asyncio
async def test_each_account_has_its_own_ladder_and_weights(bench, api):  # noqa: F811
    store = await bench.benchmarks.store()
    target, = finished(store, MODEL)
    path, weights = f"/api/benchmarks/ladder/targets/{target}", {"reasoning": 10, "coding": 68, "seeing": 0, "instructions": 19, "efficiency": 3}
    for body in ({}, {"accept_unanswered": 1}, {"accept_unanswered": True, "score": 100}):
        assert await api.call("PUT", path, body) == (400, "benchmark_invalid_selection")
    # The right to start evaluations is not needed for one's own results.
    api.auth = api.auth.with_capabilities({CAP_CHAT_SEND})
    assert (await api.call("PUT", path, {"accept_unanswered": False}))[0] == 200
    for body in ({**weights, "coding": 71}, {**weights, "coding": 68.0}, {**weights, "seeing": -10, "coding": 78}, {"reasoning": 100}):
        assert await api.call("PUT", "/api/benchmarks/ladder/weights", body) == (400, "benchmark_invalid_selection")
    status, state = await api.call("PUT", "/api/benchmarks/ladder/weights", weights)
    assert status == 200 and {item["id"]: item["weight"] for item in state["abilities"]} == weights
    assert state["suite_id"] == LADDER and [item["id"] for item in state["results"]] == [target]

    mine = api.auth
    other = bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    api.auth = type(mine)(user_id=2, token_used=True, account_id=other, is_local_admin=True, capabilities=mine.capabilities)
    state = (await api.call("GET", "/api/benchmarks/ladder"))[1]
    assert state["results"] == [] and [item["weight"] for item in state["abilities"]] == [38, 24, 19, 14, 5]
    assert await api.call("PUT", path, {"accept_unanswered": True}) == (404, "benchmark_not_found")
    assert await api.call("DELETE", path) == (404, "benchmark_not_found")
    api.auth = mine
    assert (await api.call("DELETE", path))[0] == 200
