"""The very hard questions: what an answer that is not perfect is worth, and programs that are checked in a container."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from math import log2

import pytest

from bot.benchmarks import coordinator as module
from bot.benchmarks import reports
from bot.benchmarks.adapters.protocol import Invocation
from bot.benchmarks.coordinator import RunCoordinator
from bot.benchmarks.graders import grade, grade_worker_results, written_program
from bot.benchmarks.records import AttemptMetrics, RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.sandbox.project import run_checks
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import Target, TargetChoice
from bot.cli_params import CliParamsConfig
from tests.benchmark_support import BANK, OWNER, TARGET, permissions

SUITE, HARDER = "summit@1.0", "summit@1.1"


def material(family: str, seed: int = 0):
    return BANK.grading(BANK.question(SUITE if seed == 0 and family != "crossword" else HARDER, f"{family}-{seed}"))


def test_an_order_is_worth_as_much_as_it_is_close_to_the_best_one():
    asked = material("kiln")
    best = json.loads(asked.reference)["answer"]

    def score(order=best["order"], cost=best["cost"]):
        return grade(asked, "ANSWER: " + json.dumps({"order": order, "cost": cost}))

    assert (score().status, score().score) == ("passed", 100)
    assert score(" ".join(best["order"].lower())).passed
    # The same order with a wrong sum is still the best order.
    assert [(score(cost=wrong).status, score(cost=wrong).score) for wrong in (1, True, None)] == [("partial", 90)] * 3
    order = best["order"][:-2] + best["order"][:-3:-1]
    found = score(order)
    cost = found.details["value"]
    assert cost > best["cost"] and found.status == "partial" and found.details["checks"] == {"order": True, "cost": False}
    assert found.score == pytest.approx(10 + 80 * max(0, 1 - 2.5 * (1 - best["cost"] / cost)), abs=1e-4)
    assert score(order, cost).score == pytest.approx(found.score + 10)
    # The newer question is the same one, and a detour costs more there.
    harder = grade(material("kiln", 1), "ANSWER: " + json.dumps({"order": order, "cost": None}))
    assert harder.details["value"] == cost and harder.score == pytest.approx(10 + 80 * max(0, 1 - 4 * (1 - best["cost"] / cost)), abs=1e-4)
    # A batch twice, one missing, and one before the batch that it has to wait for.
    first, then = json.loads(asked.reference)["plan"]["before"][0]
    swapped = best["order"].translate(str.maketrans(first + then, then + first))
    for wrong in (best["order"] + "A", best["order"][1:], swapped, ""):
        assert (score(wrong).status, score(wrong).score) == ("incorrect", 0)
    assert score(None).status == grade(asked, "C, G, Q").status == "format_error"


def test_very_hard_questions_have_an_hour_before_they_lose_points():
    for suite in (HARDER, "all@1.3"):
        asked = [BANK.question(suite, name) for name in ("kiln-1", "scales-1", "mosaic-0", "crossword-0", "news-0")]
        assert [question.timeout_seconds for question in asked] == [3600] * 5
    assert [module._kept(minutes * 60_000, 3600) for minutes in (60, 90, 120)] == [1, 0.5, 0]


def test_a_text_is_counted_as_it_was_given():
    asked = material("census")
    lines = json.loads(asked.reference)["answer"]["lines"]

    def score(given):
        return grade(asked, "ANSWER: " + json.dumps({"lines": given}))

    assert (score(lines).status, score(lines).score) == ("passed", 100)
    assert score([f" {line.upper()} " for line in lines]).passed
    # Another number has other letters, so others are wrong with it. A line is still one if it has as many letters as before.
    letter, _number, *words = lines[0].split()
    changed = score([" ".join((letter, "sixty-one", *words)), *lines[1:]])
    checks = changed.details["checks"]
    assert changed.status == "partial" and not checks[f"number.{letter}"] and all(checks[f"line.{line[0]}"] for line in lines)
    assert changed.score == 12 * 3 + 16 + 3 * sum(checks[f"number.{line[0]}"] for line in lines)
    # A word that is used twice counts once, and what is missing is wrong.
    twice = score([*lines[:-1], " ".join((*lines[-1].split()[:2], *lines[0].split()[2:]))])
    assert twice.details["checks"][f"line.{lines[0][0]}"] and not twice.details["checks"][f"line.{lines[-1][0]}"]
    assert score([]).score == 0 and 0 < score(lines[:4]).score < 40
    for broken in (None, "e forty-one", [1], [*lines, lines[0]]):
        assert score(broken).status == "format_error"


def test_loadings_are_measured_against_the_reference_program():
    asked = material("scales")
    spec = json.loads(asked.reference)

    def score(loading):
        return grade_worker_results(asked, json.dumps({
            check["id"]: loading(case) for check, case in zip(spec["checks"], spec["cases"], strict=True)}).encode())

    def even(case):
        load, trucks = [0.0] * len(case["shares"]), [0] * len(case["weights"])
        for i in sorted(range(len(trucks)), key=lambda i: -case["weights"][i]):
            trucks[i] = min(range(len(load)), key=lambda t: load[t] / case["shares"][t])
            load[trucks[i]] += case["weights"][i]
        return {"value": trucks}

    # Whoever knew the weights would do far better than any program that has to weigh.
    best, one = score(even), score(lambda case: {"value": [0] * len(case["weights"])})
    assert best.status == "passed" and 80 < best.score < 100 and one.status == "partial" and one.score < 10
    for wrong in ({"value": [0]}, {"value": None}, {"value": [99] * 200}, {"value": [True] * 200}):
        found = score(lambda case: wrong)
        assert (found.status, found.score) == ("incorrect", 0) and found.details["reason"].startswith("invalid loading (")
    found = score(lambda case: {"error": "too many weighings"} if case is not spec["cases"][0] else even(case))
    assert found.status == "partial" and found.details["reason"] == f"too many weighings ({len(spec['cases']) - 1}/{len(spec['cases'])})"
    assert (grade_worker_results(asked, b"{}").status, grade(asked, "text").status) == ("format_error", "unsupported")
    # The newer question has the same cases and a better program to compare with, and a doubling costs 10 points instead of 15.
    old, asked = spec, material("scales", 1)
    new = json.loads(asked.reference)
    assert [{**case, "reference": 0} for case in new["cases"]] == [{**case, "reference": 0} for case in old["cases"]]
    assert all(case["reference"] < before["reference"] for case, before in zip(new["cases"], old["cases"]))
    found = score(lambda case: {"value": [i % len(case["shares"]) for i in range(len(case["weights"]))]})
    for name, case in zip(found.details["cases"], new["cases"]):
        total, load = sum(case["weights"]), [sum(case["weights"][t::len(case["shares"])]) for t in range(len(case["shares"]))]
        off = sum(abs(own - total * part / sum(case["shares"])) for own, part in zip(load, case["shares"])) / total
        assert found.details["cases"][name] == pytest.approx(max(0, 0.6 - 0.1 * log2(off * 1e6 / case["reference"])), abs=1e-4)


def test_a_crossword_is_worth_its_crossings_and_less_for_every_mistake():
    asked = material("crossword")
    reference = json.loads(asked.reference)
    grid, best = reference["answer"]["grid"], reference["best"]

    def score(rows):
        return grade(asked, "ANSWER: " + json.dumps({"grid": rows}))

    full = score(grid)
    assert (full.status, full.score, full.details["crossings"], full.details["mistakes"]) == ("passed", 100, best, 0)
    assert score([row.upper().replace(".", " ") for row in grid]).passed
    # Without one of the four words, its crossings are gone as well.
    assert grid[3] == "..velvet..i.n"
    fewer = score([*grid[:3], "..v.l..t..i.n", *grid[4:]])
    crossings = fewer.details["crossings"]
    assert fewer.details["checks"]["runs"] and not fewer.details["checks"]["needed"] and crossings < best
    rules = sum(value for name, value in fewer.details["checks"].items() if name != "runs")
    assert fewer.status == "partial" and fewer.score == pytest.approx(5 * rules + 70 * (1.5 * crossings / best - 0.5), abs=1e-4)
    # A wrong letter spoils the words that it belongs to, and a row that is too long is one mistake.
    y, x = next((y, x) for y, row in enumerate(grid) for x, c in enumerate(row) if c != "." and x < 12 and row[x + 1] != "."
                and y < 12 and grid[y + 1][x] != ".")
    wrong = score([*grid[:y], grid[y][:x] + "x" + grid[y][x + 1:], *grid[y + 1:]])
    assert wrong.details["mistakes"] == 2 and not wrong.details["checks"]["runs"] and wrong.score < 100 - 2 * 5
    longer = score([grid[0] + ".", *grid[1:]])
    assert (longer.details["mistakes"], longer.score) == (1, 95)
    # A few words are right without earning the points of the rules.
    small = score(["needle" + "." * 7, *["." * 13] * 12])
    assert small.details["mistakes"] == 0 and (small.status, small.score) == ("incorrect", 0)
    assert small.details["checks"] == {"runs": True, **dict.fromkeys(("connected", "needed", "apart", "initials", "long", "balance"), False)}
    twice = score(["needle.needle", *["." * 13] * 12])
    assert twice.details["mistakes"] == 1 and score([]).status == "format_error"
    for broken in (None, "needle", [1], [*grid, grid[0]]):
        assert score(broken).status == "format_error"


def test_every_rule_of_a_crossword_can_be_broken_alone():
    """Five words across and five down that all cross each other, in a question of their own."""
    asked = material("crossword")
    lattice = {(y, x): "abcde"[y // 2] if not x else "fghijklmn"[x - 1] if not y else "pqrstuvwxyz"[(3 * y + x) % 11]
               for y in range(9) for x in range(10) if y % 2 == 0 or x % 2}

    def broken(more=(), needed=(), apart=("none",)):
        cells = lattice | dict(more)
        rows = ["".join(cells.get((y, x), ".") for x in range(13)) for y in range(13)]
        words = [word for line in (*rows, *map("".join, zip(*rows))) for word in line.split(".") if len(word) > 1]
        rules = {"answer": {"grid": rows}, "words": words, "needed": needed, "apart": apart, "best": 25}
        found = grade(replace(asked, reference=json.dumps(rules).encode()), "ANSWER: " + json.dumps({"grid": rows}))
        assert found.details["mistakes"] == 0
        return [name for name, kept in found.details["checks"].items() if not kept]

    def word(y, x, letters):
        return {(y, x + i): c for i, c in enumerate(letters)}

    longer = {(y, 9): "o" for y in range(9, 13)}
    first = "".join(lattice[0, x] for x in range(10))
    assert broken() == []
    assert broken(word(12, 0, "zoo")) == ["connected"]
    assert broken(needed=["none"]) == ["needed"]
    assert broken(apart=[first, "".join(lattice[y, 1] for y in range(9))]) == ["apart"] and broken(apart=[first, "none"]) == []
    assert broken({(0, 1): "a"}) == ["initials"]
    assert broken({(9, 9): "o"} | word(10, 6, "zebroid")) == ["long"]
    assert broken(longer | word(10, 8, "zoo") | word(12, 8, "yon")) == ["balance"]


def test_the_last_block_of_code_is_the_program():
    assert written_program("First:\n```python\na = 1\n```\nBetter:\r\n```py\r\nb = 2\r\n```\r\nDone.") == b"b = 2\n"
    assert written_program("```\nc = 3\n```") == b"c = 3\n"
    for nothing in ("", "def solve(): ...", "```python\nnever closed", "```json\n{}\n```"):
        assert written_program(nothing) is None


@pytest.mark.asyncio
async def test_a_program_is_checked_in_a_container_and_never_here(tmp_path, monkeypatch):
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "bench" / "benchmark.sqlite3")
    spec = json.loads(material("scales").reference)
    checked = []

    class Adapter:
        def __init__(self, *_args): ...

        async def run_turn(self, *_args, **_options):
            return Invocation("completed", answer, AttemptMetrics(tool_count=0), session_id="s1")

    def observe(_material, project, work):
        checked.append((project, work))
        if gone:
            raise docker.DockerError()
        return json.dumps({check["id"]: {"value": [0] * len(case["weights"])} for check, case in zip(spec["checks"], spec["cases"])}).encode()

    async def nothing(*_args, **_fields):
        return None

    async def unchanged(target):
        return target

    monkeypatch.setattr(module, "CliAdapter", Adapter)
    monkeypatch.setattr(module, "build_command", lambda *_args: ["codex"])
    monkeypatch.setattr(module, "renew", unchanged)
    monkeypatch.setattr(module, "run_checks", observe)
    monkeypatch.setattr(module, "_CHECK_AGAIN_SECONDS", (0,))
    for name in ("record_cost", "record_quota", "start_quota"):
        monkeypatch.setattr(module.accounting, name, nothing)

    async def ask():
        run = store.create_run(OWNER, SUITE, [TARGET], request_key=f"run-{gone}-{len(checked)}", question_ids=["scales-0"], settings=RunSettings())
        target = Target(TargetChoice("codex"), TARGET, "standardized", "codex", CliParamsConfig(), True)
        await asyncio.wait_for(RunCoordinator(store).start(OWNER, run, {store.get_run(OWNER, run)["targets"][0]["id"]: target}), 10)
        result, = reports.run_report(store, OWNER, run)["instances"]
        return result["status"], reports.instance_report(store, OWNER, result["id"])

    gone, answer = False, "Here it is.\n```python\ndef solve(n, shares, limit, weigh): return [0] * n\n```"
    status, report = await ask()
    assert status == "partial" and checked == [(None, {"answer.py": b"def solve(n, shares, limit, weigh): return [0] * n\n"})]
    assert len(report["checks"]) == len(spec["cases"]) and answer in report["answer"]
    # An answer without a program needs no container, and without Docker nothing says that the program is wrong.
    answer = "It cannot be done."
    status, report = await ask()
    assert (status, report["reason"], len(checked)) == ("format_error", "expected_program", 1)
    gone, answer = True, "```python\nx = 1\n```"
    assert (await ask())[0] == "sandbox_error"


def test_programs_in_a_real_container():
    """One that works, and those that a model can get wrong without spoiling the check itself."""
    if docker.inspect().state != "ready":
        pytest.skip("Docker with the grading image is not there")
    asked = material("scales")

    def score(source):
        return grade_worker_results(asked, run_checks(asked, None, {"answer.py": source.encode()}))

    works = score("print('hello')\ndef solve(n, shares, limit, weigh):\n    weigh([0], [1])\n    return [i % len(shares) for i in range(n)]\n")
    assert works.status == "partial" and 0 < works.score < 30 and "reason" not in works.details
    broken = score("def solve(n, shares, limit, weigh):\n    if n % 2: weigh([0], [0])\n    while True: weigh([0], [1])\n")
    assert (broken.status, broken.score) == ("incorrect", 0) and "weighing" in broken.details["reason"]
