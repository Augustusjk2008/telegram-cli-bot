"""What enters the ladder, what it counts, and what it protects."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bot.benchmarks import ladder, reports
from bot.benchmarks.bank.registry import BOARDS
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import RunSettings
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import CAPABILITIES
from bot.web.auth_store import CAP_CHAT_SEND
from tests.benchmark_support import OWNER, SUITE, TARGET, permissions
from tests.test_agent_providers import host  # noqa: F401
from tests.test_benchmark_routes import api, bench  # noqa: F401

FULL = "full@1.1"
MODEL = replace(TARGET, effective_model="demo", effective_effort="high", capabilities=CAPABILITIES)


def finished(store: BenchmarkStore, *targets, key="one", suite=FULL, status="passed", ended=1, questions=None, **changes) -> list[str]:
    """A run that ended with this status for every question that was sent."""
    run = store.create_run(OWNER, suite, targets, request_key=key, question_ids=questions, settings=RunSettings(**changes))
    with store.database.transaction(write=True) as db:
        db.execute("UPDATE benchmark_instances SET status=? WHERE run_id=? AND skip_reason IS NULL", (status, run))
        db.execute("UPDATE benchmark_runs SET status='completed',finished_at=? WHERE id=?", (ended, run))
        return [row[0] for row in db.execute("SELECT id FROM benchmark_targets WHERE run_id=? ORDER BY ordinal", (run,))]


def change(store: BenchmarkStore, target: str, question: str, status: str, repetition: int = 1) -> None:
    with store.database.transaction(write=True) as db:
        assert db.execute("UPDATE benchmark_instances SET status=? WHERE target_id=? AND question_id=? AND repetition=?",
                          (status, target, question, repetition)).rowcount == 1


def grade(store: BenchmarkStore, target: str, question: str, status: str, score: float | None, worth: float | None = None,
          tokens: int | None = None) -> None:
    """``worth`` is what the answer had before overtime."""
    change(store, target, question, status)
    with store.database.transaction(write=True) as db:
        instance, run = db.execute("SELECT id,run_id FROM benchmark_instances WHERE target_id=? AND question_id=?", (target, question)).fetchone()
        attempt = f"a-{instance}"
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,output_tokens)
                      VALUES (?,?,?,'main',1,'initial',?,1,?)""", (attempt, run, instance, status, tokens))
        db.execute("""INSERT INTO benchmark_grades (id,run_id,instance_id,attempt_id,grader_version,grader_digest,instance_digest,status,
                      score,diagnostic_score,max_score,details_json,created_at) VALUES (?,?,?,?,'1','x','x',?,?,?,100,'{}',1)""",
                   (f"g-{attempt}", run, instance, attempt, status, score, score if worth is None else worth))


def model(store: BenchmarkStore) -> dict:
    found, = ladder.read(store, OWNER)["models"]
    return found


def points(store: BenchmarkStore) -> dict[str, float]:
    return {name: board["points"] for name, board in model(store)["boards"].items()}


def refused(code: str, call, *args, **options) -> None:
    with pytest.raises(BenchmarkError) as caught:
        call(*args, **options)
    assert caught.value.code == code


def test_the_boards_add_up_to_the_overall_score(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    empty = ladder.read(store, OWNER)
    assert empty["models"] == [] and store.database.is_empty()
    assert [(board["id"], board["points"]) for board in empty["boards"]] == [
        ("reasoning", 10_000), ("coding", 10_000), ("seeing", 10_000), ("instructions", 10_000), ("knowledge", 10_000), ("attention", 10_000),
        ("design", 5_000), ("summit", 10_000)]
    # The page has no board for the very hard questions. Each counts in its area.
    assert [(area["id"], area["points"]) for area in empty["areas"]] == [
        ("reasoning", 12_000), ("coding", 12_000), ("seeing", 12_000), ("instructions", 12_000), ("knowledge", 12_000), ("attention", 10_000),
        ("design", 5_000)]
    target, = finished(store, MODEL, suite="all@1.0", status="incorrect")
    for question, status, score in (
        ("registers-0", "passed", 100), ("repair-0", "passed", 100), ("dunlin-0", "partial", 60), ("window-0", "passed", 100),
        # Half of a body is not a body, but five known facts of ten are five known facts.
        ("part-0", "partial", 90), ("dials-0", "passed", 100), ("facts-zh-0", "partial", 50), ("facts-en-0", "passed", 80),
        ("landing-0", "submitted", None), ("pelican-0", "submitted", None)):
        grade(store, target, question, status, score, tokens=2_000 if question == "registers-0" else 900_000 if question == "dunlin-0" else None)
    # Waiting for a score is no reason to stay out. The points follow.
    ladder.enter(store, OWNER, target)
    run = reports.list_runs(store, OWNER)["runs"][0]["id"]
    pages = {item["question_id"]: item["id"] for item in reports.run_report(store, OWNER, run)["instances"]}
    store.rate(OWNER, pages["landing-0"], 80)

    found = model(store)
    assert points(store) == {
        "reasoning": 555.56, "coding": 285.71 + 1_800 + 1_500, "seeing": 294.12, "instructions": 0, "knowledge": 650, "attention": 0,
        "design": 2_000, "summit": 0}
    # The tokens of a project do not matter.
    assert found["tokens_per_question"] == 2_000
    assert found["points"] == round(sum(points(store).values()), 2)
    assert [name for name, board in found["boards"].items() if board["waiting"]] == ["design"]
    # A run from before the long texts and the very hard questions were there leaves only these open.
    assert {name: len(board["missing"]) for name, board in found["boards"].items() if board["missing"]} == {"attention": 9, "summit": 5}


def test_longer_texts_are_worth_more_and_a_model_that_is_too_small_for_them_gets_nothing(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    target, = finished(store, MODEL, suite="attention@1.0", status="incorrect")
    for program, scores in enumerate(((100, 80, 40), (90, 60, 0), (80, 70, 20))):
        for length, score in zip((64, 200, 400), scores, strict=True):
            grade(store, target, f"tarn-{length}k-{program}", "passed" if score == 100 else "partial", score)
    ladder.enter(store, OWNER, target)
    board = model(store)["boards"]["attention"]
    assert board["points"] == 1_800 + 2_450 + 900 and not board["missing"]
    assert board["lengths"] == [{"tokens": 64, "points": 1_800, "full": 2_000}, {"tokens": 200, "points": 2_450, "full": 3_500},
                                {"tokens": 400, "points": 900, "full": 4_500}]
    assert model(store)["boards"]["design"]["lengths"] == []
    ladder.leave(store, OWNER, target)

    # The vendor says that this one takes 200,000 tokens. Of the other one, only its service says so.
    short = tuple(name for name in CAPABILITIES if name not in ("context_200k", "context_400k"))
    small, served = finished(store, *(replace(MODEL, cli_type="claude", effective_model=name, provider_identity=service, capabilities=short)
                                      for name, service in (("claude-haiku-4-5", "official"), ("deepseek-v4.1-flash", "gate"))),
                             key="small", suite="attention@1.0")
    for target in (small, served):
        for program in range(3):
            grade(store, target, f"tarn-64k-{program}", "passed", 100)
    ladder.enter(store, OWNER, small)
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, served)
    ladder.enter(store, OWNER, served, accept_unanswered=True)
    found = {item["model"]: item["boards"]["attention"] for item in ladder.read(store, OWNER)["models"]}
    assert {name: [row["points"] for row in item["lengths"]] for name, item in found.items()} == {
        "claude-haiku-4-5": [2_000, 0, 0], "deepseek-v4.1-flash": [2_000, None, None]}


def test_every_repetition_counts_for_its_share_and_a_late_solution_for_what_is_left(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    target, = finished(store, MODEL, repetitions=2, suite="reasoning@1.0")
    for question, status, repetition in (("registers-0", "partial", 1), ("machine-0", "model_timeout", 1), ("machine-0", "format_error", 2)):
        change(store, target, question, status, repetition)
    ladder.enter(store, OWNER, target)
    ladder.enter(store, OWNER, target)
    assert points(store)["reasoning"] == round(10_000 * 16.5 / 18, 2)

    ladder.leave(store, OWNER, target)
    late, = finished(store, MODEL, key="late", suite="reasoning@1.0")
    # Both have 70 points: one was right and late, the other one is only partly right.
    grade(store, late, "registers-0", "partial", 70, worth=100)
    grade(store, late, "machine-0", "partial", 70)
    ladder.enter(store, OWNER, late)
    assert points(store)["reasoning"] == round(10_000 * 16.7 / 18, 2)


def test_the_tokens_of_a_model_are_shown_and_do_not_change_its_score(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    target, = finished(store, MODEL, suite="all@1.3")
    ladder.enter(store, OWNER, target)
    with store.database.transaction(write=True) as db:
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at)
                      SELECT 'a-'||id,run_id,id,'main',1,'initial',status,1 FROM benchmark_instances WHERE target_id=?""", (target,))
    score = model(store)["points"]
    # A picture's tokens must not matter, one question took three times as many as the others, and one reports none.
    with store.database.transaction(write=True) as db:
        db.execute("""UPDATE benchmark_attempts SET output_tokens=CASE (SELECT question_id FROM benchmark_instances WHERE id=instance_id)
                      WHEN 'dials-0' THEN 9000000 WHEN 'machine-0' THEN 13500 WHEN 'machine-3' THEN NULL ELSE 4500 END""")
    found = model(store)
    assert (found["points"], found["tokens_per_question"]) == (score, 4_700)
    # Equal scores go by the tokens, which are only known once each answered question reports some.
    assert {name: found["areas"][name]["output_tokens"] for name in ("instructions", "reasoning", "coding")} == {
        "instructions": 15 * 4_500, "reasoning": None, "coding": 18 * 4_500}


def test_the_time_of_an_area_is_that_of_its_answered_questions(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")

    def entered(key: str, seconds: int, **options) -> str:
        target, = finished(store, MODEL, key=key, **options)
        with store.database.transaction(write=True) as db:
            db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,duration_ms)
                          SELECT 'a-'||id,run_id,id,'main',1,'initial',status,1,?*1000*repetition FROM benchmark_instances
                          WHERE target_id=?""", (seconds, target))
        ladder.enter(store, OWNER, target, accept_unanswered=True)
        return target

    def times() -> dict[str, int]:
        return {name: area["duration_ms"] for name, area in model(store)["areas"].items() if name in ("reasoning", "coding", "instructions", "design")}

    # Of two repetitions, the second one took twice as long. Three questions of the coding board were not asked.
    full = entered("full", 10, repetitions=2)
    assert times() == {"reasoning": 18 * 15_000, "coding": 14 * 15_000, "instructions": 14 * 15_000, "design": None}
    # The very hard questions belong to the areas.
    entered("summit", 20, suite="summit@1.1")
    assert times() == {
        "reasoning": 18 * 15_000 + 20_000, "coding": 14 * 15_000 + 20_000, "instructions": 14 * 15_000 + 20_000, "design": None}
    entered("projects", 100, suite="projects@1.0")
    assert times() == {
        "reasoning": 18 * 15_000 + 20_000, "coding": 14 * 15_000 + 320_000, "instructions": 14 * 15_000 + 20_000, "design": 200_000}
    # Of equally good results without tokens, the faster one counts, whichever is newer.
    entered("fast", 5, suite="instructions@1.0")
    entered("slow", 50, suite="instructions@1.0")
    assert times()["instructions"] == 14 * 5_000 + 20_000
    change(store, full, "registers-0", "provider_error")
    assert times()["reasoning"] == 17 * 15_000 + 20_000


def test_the_best_answer_to_each_question_counts_and_what_was_never_asked_is_missing(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    full, = finished(store, MODEL, key="full")
    change(store, full, "registers-0", "incorrect")
    projects, = finished(store, MODEL, key="projects", suite="projects@1.0", status="incorrect")
    grade(store, projects, "wal-0", "passed", 100)
    better, = finished(store, MODEL, key="better", suite="reasoning@1.0")
    # A run with a few questions leaves the others of the same part as they were. Of equal answers, the newest counts.
    few, = finished(store, MODEL, key="few", suite="coding@1.0", questions=["repair-0"])
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, few)
    for target in (full, projects, better, few):
        ladder.enter(store, OWNER, target, accept_unanswered=True)

    found = model(store)
    assert points(store) == {
        "reasoning": 10_000, "coding": 4_000 + 1_500, "seeing": round(10_000 * 14 / 34, 2), "instructions": 10_000, "knowledge": 0, "attention": 0,
        "design": 0, "summit": 0}
    assert {result["id"]: result["boards"] for result in found["results"]} == {
        full: ["coding", "seeing", "instructions"], projects: ["coding", "design"], better: ["reasoning"], few: ["coding"]}
    assert {result["id"]: result["questions"] for result in found["results"] if result["id"] in (better, few)} == {better: 18, few: 1}
    missing = {name: board["missing"] for name, board in found["boards"].items() if board["missing"]}
    assert {name: len(questions) for name, questions in missing.items()} == {"seeing": 20, "knowledge": 20, "attention": 9, "summit": 5}
    assert missing["seeing"][0] == "part-0"
    # Only another name is another model.
    other, = finished(store, replace(MODEL, effective_model="other"), key="other", suite="knowledge@1.0")
    ladder.enter(store, OWNER, other)
    assert len(ladder.read(store, OWNER)["models"]) == 2


def test_results_with_any_cli_and_thinking_depth_are_one_model_with_its_best_answers(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    asked = ("kiln-1", "scales-1", "mosaic-0", "crossword-0", "news-0")
    first, = finished(store, replace(MODEL, cli_type="opencode", provider_identity="anthropic-api", effective_effort="max"), key="first", suite="summit@1.1", status="incorrect")
    for question, score in zip(asked[1:], (100, 80, 70, 90), strict=True):
        grade(store, first, question, "passed" if score == 100 else "partial", score, tokens=1_000)
    change(store, first, "kiln-1", "cli_error")
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, first)
    ladder.enter(store, OWNER, first, accept_unanswered=True)
    board = model(store)["boards"]["summit"]
    assert (board["points"], board["missing"]) == (6_800, [])
    areas = model(store)["areas"]
    assert areas["reasoning"] == {"points": 0, "open": 12_000, "output_tokens": None, "duration_ms": None, "challenge": {"points": None, "full": 2_000}}
    assert areas["coding"] == {"points": 2_000, "open": 10_000, "output_tokens": 1_000, "duration_ms": None, "challenge": {"points": 2_000, "full": 2_000}}
    assert areas["design"] == {"points": 0, "open": 5_000, "output_tokens": None, "duration_ms": None, "challenge": None}

    # What the first result has answered already needs no consent. Only the better answers count, whichever result they are from.
    second, = finished(store, replace(MODEL, effective_effort="high"), key="second", suite="summit@1.1", questions=["kiln-1", "news-0", "mosaic-0"], ended=2)
    grade(store, second, "mosaic-0", "partial", 20, tokens=1)
    grade(store, second, "kiln-1", "partial", 88, tokens=500)
    grade(store, second, "news-0", "passed", 100, tokens=500)
    ladder.enter(store, OWNER, second)
    found = model(store)
    assert found["boards"]["summit"]["points"] == 8_760
    assert found["areas"]["reasoning"]["challenge"]["points"] == 1_760
    assert sum(area["points"] for area in found["areas"].values()) == found["points"]
    assert {(item["id"], item["cli_type"], item["provider"], item["effort"], item["questions"], *item["boards"]) for item in found["results"]} == {
        (first, "opencode", "anthropic-api", "max", 3, "summit"), (second, MODEL.cli_type, MODEL.provider_identity, "high", 2, "summit")}

    # The order of entry does not matter, and without its answer the question is open again.
    ladder.leave(store, OWNER, first)
    ladder.enter(store, OWNER, first)
    assert model(store)["boards"] == found["boards"]
    ladder.leave(store, OWNER, second)
    assert model(store)["boards"]["summit"] == board

    # Its area is complete with the answers to both suites.
    third, = finished(store, MODEL, key="third", suite="reasoning@1.0", ended=3)
    with store.database.transaction(write=True) as db:
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,output_tokens)
                      SELECT 'a-'||id,run_id,id,'main',1,'initial',status,1,100 FROM benchmark_instances WHERE target_id=?""", (third,))
    for target in (second, third):
        ladder.enter(store, OWNER, target)
    assert model(store)["areas"]["reasoning"] == {"points": 11_760, "open": 0, "output_tokens": 18 * 100 + 500, "duration_ms": None, "challenge": {"points": 1_760, "full": 2_000}}


def test_only_a_whole_board_shows_its_points_on_the_run_page(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    finished(store, MODEL, key="whole", suite="instructions@1.0")
    finished(store, MODEL, key="some", suite="instructions@1.0", questions=["lines-0"])
    finished(store, MODEL, key="former")
    finished(store, MODEL, key="older", suite=SUITE)
    runs = reports.list_runs(store, OWNER)["runs"]
    assert {(run["suite_id"], run["ranked"], run["targets"][0].get("points")) for run in runs} == {
        (FULL, True, None), ("instructions@1.0", True, 10_000), ("instructions@1.0", True, None), (SUITE, False, None)}
    for run in runs:
        report = reports.run_report(store, OWNER, run["id"])
        assert (report["ranked"], report["targets"][0].get("points")) == (run["ranked"], run["targets"][0].get("points"))


def test_what_says_nothing_about_the_model_has_to_be_accepted(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    blind = replace(MODEL, capabilities=("text",))
    vendor, harness, other = finished(
        store, blind, replace(blind, cli_type="deepseek", provider_identity="x", effective_model="served"), replace(MODEL, effective_model="other"))
    # Codex knows that its own model reads no pictures. The Harness may be wrong about it.
    ladder.enter(store, OWNER, vendor)
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, harness)
    ladder.enter(store, OWNER, harness, accept_unanswered=True)
    change(store, other, "registers-0", "provider_error")
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, other)
    assert {(item["cli_type"], item["boards"]["seeing"]["points"]) for item in ladder.read(store, OWNER)["models"]} == {("codex", 0), ("deepseek", 0)}

    # An answer of another model is none of this one.
    change(store, other, "registers-0", "passed")
    with store.database.transaction(write=True) as db:
        db.execute("""INSERT INTO benchmark_attempts (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at,identity_mismatch)
                      SELECT 'a',run_id,id,'main',1,'initial',status,1,1 FROM benchmark_instances WHERE target_id=? LIMIT 1""", (other,))
    refused("benchmark_ladder_unanswered", ladder.enter, store, OWNER, other)


def test_only_finished_runs_of_a_known_model_enter_and_stay_protected(tmp_path):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    running, = finished(store, MODEL, key="running", ended=None)
    older, = finished(store, MODEL, key="older", suite=SUITE)
    unnamed, = finished(store, TARGET, key="unnamed")
    for code, target in (("benchmark_run_busy", running), ("benchmark_ladder_suite", older),
                         ("benchmark_ladder_model", unnamed), ("benchmark_not_found", "target_x")):
        refused(code, ladder.enter, store, OWNER, target, accept_unanswered=True)

    target, = finished(store, MODEL, retention_days=0)
    ladder.enter(store, OWNER, target)
    # There is one ladder for everybody.
    admin = store.permissions.accounts.create_admin("admin", "demo-pw").account.account_id
    assert ladder.read(store, admin) == ladder.read(store, OWNER) and ladder.read(store, admin)["models"]
    run = next(item for item in reports.list_runs(store, OWNER)["runs"] if item["targets"][0]["on_ladder"])
    refused("benchmark_run_protected", store.delete_run, OWNER, run["id"])
    ladder.leave(store, OWNER, target)
    assert ladder.read(store, OWNER)["models"] == []
    store.delete_run(OWNER, run["id"])


@pytest.mark.asyncio
async def test_everybody_sees_the_ladder_and_changes_it_with_the_right_to_run_evaluations(bench, api):  # noqa: F811
    store = await bench.benchmarks.store()
    target, = finished(store, MODEL)
    path = f"/api/benchmarks/ladder/targets/{target}"
    for body in ({}, {"accept_unanswered": 1}, {"accept_unanswered": True, "score": 100}):
        assert await api.call("PUT", path, body) == (400, "benchmark_invalid_selection")
    mine = api.auth
    assert (await api.call("PUT", path, {"accept_unanswered": False}))[0] == 200
    status, state = await api.call("GET", "/api/benchmarks/ladder")
    assert status == 200 and [item["suite_id"] for item in state["boards"]] == list(BOARDS)
    assert [result["id"] for item in state["models"] for result in item["results"]] == [target]

    other = bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    api.auth = type(mine)(user_id=2, token_used=True, account_id=other, capabilities={CAP_CHAT_SEND})
    assert await api.call("GET", "/api/benchmarks/ladder") == (200, state)
    assert (await api.call("PUT", path, {"accept_unanswered": True}))[0] == (await api.call("DELETE", path))[0] == 403
    api.auth = api.auth.with_capabilities(mine.capabilities)
    assert (await api.call("DELETE", path))[0] == 200
    api.auth = mine
    assert (await api.call("GET", "/api/benchmarks/ladder"))[1]["models"] == []
