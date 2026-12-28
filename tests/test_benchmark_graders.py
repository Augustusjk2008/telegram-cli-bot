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
        "quick@1.1": 12, "full@1.1": 60,
        "legacy-24@1.0": 24, "legacy-96@1.0": 96, "legacy-long@1.0": 16,
    }


def test_new_questions_have_exactly_the_stored_answers():
    """Solved again from the text alone, by other means than the generators."""
    assert solve.main() == 87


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
