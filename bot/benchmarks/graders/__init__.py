"""Corrected grading entry points. A model reply can never stand in for worker output."""

from __future__ import annotations

from ..contracts import Grade, GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, read_text
from .definitions import OBJ_LIMIT, TEXT_LIMIT, WORKER_LIMIT, corrected_grader
from .facts import facts
from .fields import fields
from .geometry import solid
from .part import part
from .programming import check_outputs
from .spatial import chain, cubes, outlines, pieces, turn
from .text import dials, lines, numbers, relevance

_DIRECT = {
    "exact": numbers, "tangle": numbers, "dials": dials,
    "lines": lines, "relevance": relevance, "solid": solid, "fields": fields,
    "pieces": pieces, "chain": chain, "outlines": outlines, "cubes": cubes, "turn": turn, "part": part, "facts": facts,
}
_PROGRAMS = {"exprlang", "ledger"}


def _assess(material: GradingMaterial, raw: str | bytes, *, worker: bool, rule_violation: bool) -> Grade:
    question = material.question
    kind = question.grader.kind
    if kind not in _DIRECT and kind not in _PROGRAMS or question.grader != corrected_grader(kind):
        return Grade.unscored(question, "grader_error", "unknown_grader")
    if kind in _PROGRAMS and not worker:
        return Grade.unscored(question, "unsupported", "isolated_python_required")
    if worker and kind not in _PROGRAMS:
        raise ValueError("worker results require a programming question")

    limit = WORKER_LIMIT if worker else OBJ_LIMIT if kind == "solid" else TEXT_LIMIT
    try:
        check = check_outputs if worker else _DIRECT[kind]
        result = check(material, read_text(raw, limit))
        status = "passed" if result.passed else "partial" if result.fraction else "incorrect"
    except InvalidAnswer as exc:
        result = Result(0, False, {"reason": str(exc)})
        status = "format_error"
    except InvalidReference as exc:
        return Grade.unscored(question, "grader_error", str(exc))
    diagnostic = round(question.max_points * result.fraction, 6)
    return Grade(
        question.question_id, question.instance_digest, question.grader.version, question.grader.digest,
        "rule_violation" if rule_violation else status, question.max_points,
        0.0 if rule_violation else diagnostic, diagnostic, result.passed and not rule_violation, result.details,
    )


def grade(material: GradingMaterial, submission: str | bytes, *, rule_violation: bool = False) -> Grade:
    """Grade the answer text, or the bounded out.obj contents for a modeling task."""
    return _assess(material, submission, worker=False, rule_violation=rule_violation)


def grade_worker_results(material: GradingMaterial, results: bytes, *, rule_violation: bool = False) -> Grade:
    """Host-only. Use a successful isolated worker's JSON vector, never a model answer."""
    return _assess(material, results, worker=True, rule_violation=rule_violation)


__all__ = ["grade", "grade_worker_results"]
