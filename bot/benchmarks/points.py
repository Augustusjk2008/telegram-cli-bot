"""What the results of an advanced suite are worth. The base of the ladder has weights instead, in ``ladder.py``."""

from __future__ import annotations

from collections.abc import Iterable

from .bank import QuestionBank
from .bank.registry import LADDER, POINTS

# The model answered, or took too long. Whatever else ended a call says nothing about the model.
_ANSWERED = {"passed", "partial", "incorrect", "format_error", "rule_violation", "submitted", "model_timeout"}
# The large project is worth more than each of the other tasks of its suite.
_WORTH = {"dunlin": 2_000, "window": 750, "wal": 750, "landing": 750, "pelican": 750}


def is_advanced(suite_id: str) -> bool:
    return suite_id in POINTS and suite_id != LADDER


def is_answered(target: dict, result: dict) -> bool:
    if result["skip_reason"] == "requires_native_image":
        # A vendor knows whether its models read images. The Harness and other services may be wrong about it.
        return target["cli_type"] != "deepseek" and target["provider"] == "official"
    return result["status"] in _ANSWERED and not result["identity_mismatch"]


def solved(result: dict) -> float:
    """1 once the answer is right, less if it came late. Partial credit is not a solution."""
    if result["status"] == "passed":
        return 1.0
    late = result["status"] == "partial" and result["diagnostic_score"] == result["max_score"]
    return result["score"] / result["max_score"] if late else 0.0


def by_question(results: Iterable[dict]) -> dict[tuple[str, str], list[dict]]:
    found: dict[tuple[str, str], list[dict]] = {}
    for result in results:
        found.setdefault((result["question_id"], result["comparison_key"]), []).append(result)
    return found


def advanced(bank: QuestionBank, suite_id: str, target: dict, results: Iterable[dict]) -> dict:
    """The points of a target, by the parts of the suite. A question about space counts once it is solved, everything
    else by its score. A work has no points as long as it waits for the account."""
    questions, own = bank.suite(suite_id), by_question(results)
    parts: dict[str, dict] = {}
    unanswered = 0
    for question in questions:
        asked = own.get((question.question_id, question.instance_digest), [])
        valid = [item for item in asked if is_answered(target, item)]
        unanswered += not asked or len(valid) < len(asked)
        spatial = question.dimensions[0] == "spatial"
        shares = (solved(item) if spatial else (item["score"] or 0) / item["max_score"] for item in valid)
        worth = _WORTH.get(question.family) or POINTS[suite_id] / len(questions)
        name = question.family if question.family in _WORTH else question.dimensions[0]
        part = parts.setdefault(name, {"id": name, "points": 0.0, "of": 0.0, "waiting": False})
        part["points"] += worth * sum(shares) / max(1, len(asked))
        part["of"] += worth
        part["waiting"] |= any(item["status"] == "submitted" for item in valid)
    return {
        "parts": [{**part, "points": round(part["points"], 2), "of": round(part["of"], 2)} for part in parts.values()],
        "points": round(sum(part["points"] for part in parts.values()), 2), "unanswered": unanswered,
    }
