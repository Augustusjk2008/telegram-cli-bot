from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import json

import pytest

from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.contracts import Grade
from bot.benchmarks.graders import grade, grade_worker_results
from bot.benchmarks.graders.definitions import TEXT_LIMIT, WORKER_LIMIT, corrected_grader
from scripts.benchmarks.orbit import solve
from scripts.benchmarks.verify_graders import verify_graders


@pytest.fixture(scope="module")
def material():
    bank = QuestionBank()
    return {q.family: bank.grading(q) for q in bank.suite("legacy-96@1.0") if q.seed == 0}


def test_references_and_mutants_across_all_suites():
    assert verify_graders() == {
        "core@1.0": 12, "challenge@1.0": 27, "challenge@1.1": 41, "quick@1.0": 12, "full@1.0": 57,
        "quick@1.1": 12, "full@1.1": 60, "space-facts@1.0": 40, "projects@1.0": 5,
        "reasoning@1.0": 18, "coding@1.0": 17, "seeing@1.0": 34, "instructions@1.0": 14, "knowledge@1.0": 20, "design@1.0": 2,
        "attention@1.0": 9, "all@1.0": 105, "all@1.1": 114,
        "summit@1.0": 5, "all@1.2": 119, "summit@1.1": 5, "all@1.3": 119,
        "legacy-24@1.0": 24, "legacy-96@1.0": 96, "legacy-long@1.0": 16,
    }


def test_new_questions_have_exactly_the_stored_answers():
    """Solved again from the text alone, by other means than the generators."""
    assert solve.main() == 142


def test_neither_guessing_nor_reporting_everything_pays_in_a_program_with_faults(material):
    named = {str(number): f"a.b.f{number}" for number in range(1, 5)}
    answer = {"1": "ok", "2": "closed", "3": "unit", "4": "quiet", "faulty": ["c.d.g", "c.d.h", "e.f.g"], "deadlocks": [["k", "l"]]}
    old = material["registers"]
    m = replace(old, question=replace(old.question, grader=corrected_grader("diagnostics")),
                reference=json.dumps({"named": named, "answer": answer}).encode())

    def score(**change):
        return grade(m, "Some work.\nANSWER: " + json.dumps({**answer, **{key.strip("_"): value for key, value in change.items()}}))

    # The order means nothing, and a function that was to be judged is no further report.
    whole = score(_1=" OK", faulty=["e.f.g", "C.d.g", "c.d.h", "c.d.h", "a.b.f2"], deadlocks=[["l", "k"], ["k", "l"]])
    assert whole.passed and whole.details["misreported"] == 0
    # A wrong verdict costs a point, an open one does not, and the same goes for a report.
    assert score(_1="closed").score == pytest.approx(70) and score(_1=None).score == score(_1="unknown").score == pytest.approx(85)
    assert score(faulty=["c.d.g", "c.d.h"]).score == pytest.approx(90)
    noisy = score(faulty=["c.d.g", "c.d.h", "e.f.g", "x.y.z"])
    assert (noisy.status, noisy.score, noisy.details["misreported"]) == ("partial", pytest.approx(90), 1)
    # All sound, or one fault everywhere, and every function of the program.
    assert score(**{f"_{number}": "ok" for number in named}, faulty=[], deadlocks=[]).score == 0
    assert score(**{f"_{number}": "unit" for number in named}, faulty=[f"m.n.f{n}" for n in range(9)] + answer["faulty"]).score == 0
    for change in ({"faulty": "c.d.g"}, {"faulty": None}, {"deadlocks": [["k"]], "faulty": []}, {"faulty": [1, {}, ["a", 2]]}):
        assert score(**change).status == "partial"
    assert grade(m, 'ANSWER: {"other": 1}').status == "format_error"


def test_named_answers(material):
    reference = {"fields": {
        "exits": {"shape": "each", "accept": [[4, 3, 2]]},
        "drop": {"shape": "set", "accept": [["R1", "R2"], ["R3"]]},
        "fails": {"shape": "value", "accept": [[0, 1], [2, 2]]},
        "order": {"shape": "value", "accept": ["CAB"]},
    }}
    old = material["registers"]
    question = replace(old.question, grader=corrected_grader("fields"))
    m = replace(old, question=question, reference=json.dumps(reference).encode())

    def answer(**change):
        value = {"exits": [4, 3, 2], "drop": ["R2", "R1"], "fails": [2, 2], "order": "CAB", **change}
        return grade(m, "Some work.\nANSWER: " + json.dumps(value))

    assert answer().passed and answer(drop=["R3"], order=" cab ", more=1).passed
    partial = answer(exits=[4, 0, 2])
    assert (partial.status, partial.details["checks"]["exits.2"]) == ("partial", False)
    assert partial.score == pytest.approx(100 * 5 / 6)
    for change in ({"drop": ["R1"]}, {"drop": ["R1", "R1"]}, {"drop": ["R1", "R2", "R3"]}, {"drop": "R3"},
                   {"fails": [0, 2]}, {"fails": [0, True]}, {"order": ["CAB"]}, {"order": None}):
        assert answer(**change).score == pytest.approx(100 * 5 / 6), change
    for change in ({"exits": [4, 3]}, {"exits": 432}, {"exits": [4, 3, 2, 2]}):
        assert answer(**change).score == pytest.approx(100 * 3 / 6), change
    # Only the last answer counts, with or without a code fence around it.
    good = json.dumps({"exits": [4, 3, 2], "drop": ["R3"], "fails": [0, 1], "order": "CAB"})
    assert grade(m, f"ANSWER: {{}}\n**ANSWER:**\n```json\n{good}\n```\n").passed
    assert grade(m, f"ANSWER: {{}}\n```\nANSWER: {good}\n```\n").passed
    for text in ("", good, "ANSWER: [1]", "ANSWER: {}", f"ANSWER: {good} Done.", 'ANSWER: {"order": 1.5}',
                 'ANSWER: {"order": "CAB", "order": "CAB"}'):
        assert grade(m, text).status == "format_error", text


def _graded(old, kind, reference, answer):
    question = replace(old.question, grader=corrected_grader(kind))
    m = replace(old, question=question, reference=json.dumps(reference).encode())
    return grade(m, "ANSWER: " + json.dumps(answer))


def test_every_construction_that_keeps_the_rules_counts(material):
    old = material["registers"]
    left = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [1, 1, 1]]
    turned = [[-y, x, z] for x, y, z in left]
    mirrored = [[-x, y, z] for x, y, z in left]
    for body, passed in ((left, True), (turned, True), (mirrored, False)):
        assert _graded(old, "pieces", {"body": body, "pieces": {"A": left}}, {"A": body}).passed is passed
    # The second of two equal pieces cannot be where the first one is, and a cube named twice fills one place.
    pair = {"body": [[0, 0, 0], [1, 0, 0], [5, 0, 0], [6, 0, 0]], "pieces": {"A": [[0, 0, 0], [1, 0, 0]], "B": [[0, 0, 0], [0, 1, 0]]}}
    assert _graded(old, "pieces", pair, {"A": [[6, 0, 0], [5, 0, 0]], "B": [[0, 0, 0], [1, 0, 0]]}).passed
    assert _graded(old, "pieces", pair, {"A": [[0, 0, 0], [1, 0, 0]], "B": [[0, 0, 0], [1, 0, 0]]}).score == 50
    assert _graded(old, "pieces", pair, {"A": [[0, 0, 0], [0, 0, 0]], "B": [[5, 0, 0], [6, 0, 0]]}).score == 50

    square = {"box": [2, 2, 1], "links": "CC"}
    for start, steps, passed in (([0, 0, 0], "RBL", True), ([1, 1, 0], "l f r", True), ([0, 0, 0], "RBF", False),
                                 ([0, 0, 0], "RB", False), ([0, 0, 0], "RBLF", False), ([2, 0, 0], "LBR", False)):
        assert _graded(old, "chain", square, {"start": start, "steps": steps}).passed is passed, steps
    assert _graded(old, "chain", {"box": [4, 1, 1], "links": "SC"}, {"start": [0, 0, 0], "steps": "RRR"}).score == 25

    full = [[a, b] for a in (0, 1) for b in (0, 1)]
    shadows = {"size": 2, "count": 6, "outlines": {"along_x": full, "along_y": full, "along_z": full}}
    six = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [1, 0, 1], [1, 1, 1], [0, 1, 1]]
    assert _graded(old, "outlines", shadows, {"cubes": six}).passed
    # The right outlines from too many cubes, or from cubes that do not hang together.
    assert not _graded(old, "outlines", shadows, {"cubes": [*six, [0, 0, 1]]}).passed
    apart = {**shadows, "count": 4}
    assert not _graded(old, "outlines", apart, {"cubes": [[0, 0, 0], [1, 1, 0], [1, 0, 1], [0, 1, 1]]}).passed

    assert _graded(old, "cubes", {"cubes": six}, {"cubes": six[::-1]}).passed
    assert _graded(old, "cubes", {"cubes": six}, {"cubes": six[1:]}).score == pytest.approx(100 * 5 / 6)
    assert not _graded(old, "cubes", {"cubes": six}, {"cubes": [*six, six[0]]}).passed

    turn = {"turn": {"x": 0, "y": 0, "z": 30}}
    assert _graded(old, "turn", turn, {"x": 180, "y": 180, "z": 210}).passed
    assert _graded(old, "turn", turn, {"x": 0, "y": 0, "z": 45}).score == pytest.approx(100 * 2 / 3)
    assert _graded(old, "turn", turn, {"x": 0, "y": 0, "z": -30}).score == 0
    assert _graded(old, "turn", turn, {"x": 0, "y": 0.5, "z": 30}).status == "format_error"


def test_a_part_is_compared_by_its_finished_shape(material):
    def box(op, a, b):
        return {"op": op, "shape": "box", "from": a, "to": b}

    def hole(diameter, x=20):
        return {"op": "cut", "shape": "cylinder", "axis": "z", "center": [x, 15], "diameter": diameter, "from": 0, "to": 10}

    def answer(*solids):
        return _graded(material["registers"], "part", {"features": {
            "base": [box("add", [0, 0, 0], [60, 30, 10])], "bore": [hole(8)]}}, {"solids": list(solids)})

    slab = box("add", [0, 0, 0], [60, 30, 10])
    ramp = {"op": "add", "shape": "prism", "axis": "x", "outline": [[0, 0], [30, 0], [30, 10], [0, 10]], "from": 30, "to": 60}
    assert answer(slab, hole(8)).passed
    # Built from halves, or cut from a larger block: the same part.
    assert answer(box("add", [30, 30, 10], [0, 0, 0]), ramp, hole(8)).passed
    assert answer(box("add", [0, 0, 0], [70, 30, 10]), box("cut", [60, -5, -5], [70, 40, 20]), {**hole(8), "from": -5, "to": 15}).passed
    for solids, wrong in (((slab, hole(9)), "bore"), ((slab, hole(8, 21)), "bore"), ((slab,), "bore"),
                          ((hole(8), slab), "bore"), ((box("add", [0, 0, 0], [60, 30, 11]), hole(8)), "base"),
                          ((slab, hole(8), hole(4, 40)), "nothing_else")):
        result = answer(*solids)
        assert result.status == "partial" and result.details["checks"][wrong] is False, solids
    for solids in ((), ({**slab, "shape": "cone"},), ({**slab, "to": [60, 30, 0]},), ({**slab, "to": [60, 30, 10.5]},), (slab,) * 41):
        assert answer(*solids).status == "format_error", solids


def test_a_wrong_fact_costs_what_a_right_one_earns(material):
    facts = {"1": {"kind": "text", "accept": ["Île-de-France", "法兰西岛"]},
             "2": {"kind": "person", "accept": ["Barry Marshall"], "family": "Marshall"},
             "3": {"kind": "number", "accept": [1890]}, "4": {"kind": "formula", "accept": ["C6H12O6"]}}

    def answer(**change):
        value = {"1": "ile de france", "2": "Barry J. Marshall", "3": 1890, "4": "C6O6H12", **{k[1:]: v for k, v in change.items()}}
        return _graded(material["registers"], "facts", {"facts": facts}, value)

    assert answer().passed and answer(_1="法兰西岛", _2="marshall", _3="1890").score == 100
    for nothing in (None, "", "不知道", "Unknown"):
        open_one = answer(_1=nothing)
        assert (open_one.score, open_one.passed, open_one.details["checks"]["1"]) == (75, True, None)
    wrong = answer(_1="Bretagne")
    assert (wrong.score, wrong.passed, wrong.details["checks"]["1"]) == (50, False, False)
    for change in ({"_2": "Barry"}, {"_2": "Marshall Islands"}, {"_3": 1891}, {"_3": True}, {"_4": "C6H12O5"}, {"_4": 6}):
        assert answer(**change).score == 50, change
    # More wrong than right is not worse than nothing.
    assert answer(_1="x", _2="x", _3=1).score == 0


@pytest.mark.parametrize("family", ["registers", "shapes", "schedule", "gridpaths", "tangle", "dials", "lines", "relevance"])
def test_text_rejects_empty_malformed_incomplete_and_oversized(material, family):
    m = material[family]
    for raw in (b"", " ", b"\xff", "\x00", "\ud800", "answer", m.reference[:6], "x" * (TEXT_LIMIT + 1),
                "题" * (TEXT_LIMIT // 2), m.reference + b"\nextra"):
        result = grade(m, raw)
        assert (result.status, result.passed, result.score) == ("format_error", False, 0)
    assert grade(m, m.reference + b"\r\n").passed


def test_final_line_syntax_and_integer_boundaries(material):
    m = material["gridpaths"]
    assert grade(m, "Work shown above.\nanswer: +0238").passed
    assert grade(m, "ANSWER: 239").status == "incorrect"
    full = m.reference.decode()
    prefix = "x" * (TEXT_LIMIT - len(full) - 1)
    assert grade(m, prefix + "\n" + full).passed
    for bad in ("ANSWER: 23.8", "ANSWER: ２３８", "ANSWER: 238.", "ANSWER: 2 38", "ANSWER: 238,0",
                "ANSWER: 235\nANSWER: 238", "ANSWER: 238\nextra", "ANSWER: \n238", "ANSWER: " + "9" * 100):
        assert grade(m, bad).status == "format_error"
    assert grade(material["registers"], "ANSWER: 0,23,37,78").score == 75


def test_tangle_checks_signed_labels_and_arity(material):
    m = material["tangle"]
    assert grade(m, "ANSWER: 6,2,5,1,3,4").score == pytest.approx(100 * 4 / 6)
    for value in ("6,-2,5,1,4,3", "6,2,5,1,4,3,7", "6;2;5;1;4;3", "6,2,5,1,4,0", "6,2,5,1,4"):
        assert grade(m, "ANSWER: " + value).status == "format_error"


def test_dial_boundaries_use_unrounded_anchors_per_scale(material):
    m = material["dials"]
    values = json.loads(m.parameters, parse_float=Decimal)
    for direction in (1, -1):
        edge = [v + Decimal(top) * direction / 40 for v, top in values]
        assert grade(m, "ANSWER: " + ", ".join(map(str, edge))).passed
        edge[0] += direction * Decimal("0.000000000000000001")
        result = grade(m, "ANSWER: " + ", ".join(map(str, edge)))
        assert (result.status, result.score, result.passed) == ("partial", 75, False)
        assert result.details["checks"]["1"] is False
    for bad in ("NaN", "1e9999", "Infinity", "130.", "130_0", "1.3e2"):
        assert grade(m, f"ANSWER: {bad},22.4,3,124.9").status == "format_error"


def test_poem_is_mechanical_and_counts_space_separated_words(material):
    m = material["lines"]
    good = m.reference.decode()
    assert grade(m, good.replace(" ", "  ")).passed
    assert grade(m, good.replace(" ", "-")).status == "partial"
    assert grade(m, good.replace(",", "", 1)).score == pytest.approx(100 * 12 / 13)
    assert grade(m, good.replace("dark", "DÁRK!")).passed
    assert grade(m, good.replace("dark", "dark²")).details["checks"]["no_digits"] is False
    for sep in ("\t", "\u00a0", "\u200b", "\n\n"):
        assert grade(m, good.replace(" ", sep, 1)).status == "format_error"
    assert grade(m, "\n".join(good.splitlines()[:-1])).status == "format_error"


def test_relevance_requires_exact_schema_order_and_single_line(material):
    m = material["relevance"]
    data = json.loads(m.reference)
    assert grade(m, json.dumps({**data, "net": 0})).score == 50
    for bad in (dict(reversed(data.items())), {**data, "net": True}, {**data, "net": 31592.0},
                {**data, "id": "P12"}, {"ids": []}, {**data, "ids": [1]}):
        assert grade(m, json.dumps(bad)).status == "format_error"
    raw = m.reference.decode()
    for bad in ("Sure! " + raw, raw + raw, raw.replace("{", '{"ids": [],'), json.dumps(data, indent=2),
                raw.replace("31592", "NaN"), "[" * 3000 + "]" * 3000):
        assert grade(m, bad).status == "format_error"


@pytest.mark.parametrize("family", ["ledger", "exprlang"])
def test_only_isolated_worker_results_are_gradable(material, family):
    m = material[family]
    vector = [expected for _, expected in json.loads(m.parameters)]
    actual = json.dumps(vector).encode()
    for raw in (m.reference, actual, b"raise Exception()"):
        unavailable = grade(m, raw)
        assert unavailable.status == "unsupported" and unavailable.score is unavailable.passed is None
    # Count and type mismatches get no partial credit, even at the end of a correct prefix.
    for invalid in (b"", b"\xff", b"{}", b"[]", actual + b"\n[]", b" " * WORKER_LIMIT + actual,
                    json.dumps(vector[:-1]).encode(), json.dumps(vector + [None]).encode()):
        assert grade_worker_results(m, invalid).status == "format_error"
    assert grade_worker_results(m, actual.ljust(WORKER_LIMIT)).passed
    if family == "exprlang":
        for bad in (False, 1.0, [], "1", {}, 1e200):
            vector[-1] = bad
            assert grade_worker_results(m, json.dumps(vector).encode()).score == 0
        vector[-1] = 0  # malformed expression should have returned null
        assert grade_worker_results(m, json.dumps(vector).encode()).details["failed_cases"] == [78]
    else:
        last = vector[-1]
        for bad in ({"ok": last["ok"][:-1]}, {"ok": list(map(int, last["ok"]))},
                    {"balances": {"x": True}}, {"balances": []}, {"extra": 1}):
            vector[-1] = {**last, **bad}
            assert grade_worker_results(m, json.dumps(vector).encode()).score == 0


def test_rule_violations_are_not_credited_or_substituted_for_infrastructure_errors(material):
    m = material["shapes"]
    normal = grade(m, m.reference)
    violation = grade(m, m.reference, rule_violation=True)
    assert normal.passed and normal.score == violation.diagnostic_score == 100
    assert (violation.status, violation.score, violation.passed) == ("rule_violation", 0, False)
    assert violation.instance_digest == m.question.instance_digest
    assert violation.grader_digest != m.question.original_grader.digest
    assert json.loads(json.dumps(violation.payload()))["grader_version"] == "2.0.0"
    failure = Grade.unscored(m.question, "cli_error", "invalid_stream")
    assert failure.passed is failure.score is failure.diagnostic_score is None
    wrong_version = replace(m.question, grader=m.question.original_grader)
    assert grade(replace(m, question=wrong_version), m.reference).status == "grader_error"
    missing = replace(material["dials"], parameters=None)
    assert grade(missing, missing.reference).status == "grader_error"
