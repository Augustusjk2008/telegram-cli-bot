"""Faults of a program. Some functions are to be judged, and the other faults to be found.

A wrong verdict and a false report cost a point each, so neither guessing nor reporting everything pays."""

from __future__ import annotations

import json
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, final_object

_OPEN = {"", "null", "none", "unknown"}
_VERDICTS, _REPORTS = 0.6, 0.4


def _word(value: Any) -> str | None:
    return value.strip().casefold() if isinstance(value, str) else None


def _verdict(right: str, given: Any) -> bool | None:
    """None if the model did not commit itself."""
    return None if given is None or _word(given) in _OPEN else _word(given) == right


def _reported(given: Any) -> set[str | None]:
    """Functions by name, deadlocks as two locks in any order. Whatever else is listed is a false report too."""
    if not isinstance(given, list):
        return set()
    return {_word(item) if isinstance(item, str) else " + ".join(sorted(map(_word, item)))
            if isinstance(item, list) and len(item) == 2 and all(isinstance(lock, str) for lock in item) else None
            for item in given}


def diagnostics(material: GradingMaterial, text: str) -> Result:
    try:
        key = json.loads(material.reference)
        named, spec = key["named"], key["answer"]
        verdicts = {number: spec[number] for number in named}
        hidden = _reported(spec["faulty"]) | _reported(spec["deadlocks"])
        if not verdicts or not hidden or None in hidden:
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidReference("invalid_diagnostics") from exc
    answer = final_object(text)
    if not spec.keys() & answer.keys():
        raise InvalidAnswer("expected_answer_object")
    checks = {number: _verdict(right, answer.get(number)) for number, right in verdicts.items()}
    right, wrong = (sum(value is outcome for value in checks.values()) for outcome in (True, False))
    # A function that was to be judged has its verdict already.
    reported = (_reported(answer.get("faulty")) | _reported(answer.get("deadlocks"))) - set(named.values())
    found, misreported = len(reported & hidden), len(reported - hidden)
    return Result(
        _VERDICTS * max(0, right - wrong) / len(verdicts) + _REPORTS * max(0, found - misreported) / len(hidden),
        right == len(verdicts) and found == len(hidden) and not misreported,
        {"checks": {**checks, **{name: name in reported for name in sorted(hidden)}},
         "right": right, "wrong": wrong, "found": found, "misreported": misreported})
