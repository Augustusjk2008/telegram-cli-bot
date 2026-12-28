"""Host-side checking of isolated worker results. Never execute a submitted program."""

from __future__ import annotations

import json

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, strict_json


def _ledger_shape(value: object, count: int) -> bool:
    return (
        isinstance(value, dict) and set(value) == {"ok", "balances"}
        and isinstance(value["ok"], list) and len(value["ok"]) == count
        and all(type(flag) is bool for flag in value["ok"])
        and isinstance(value["balances"], dict)
        and all(type(amount) is int for amount in value["balances"].values())
    )


def check_outputs(material: GradingMaterial, text: str) -> Result:
    """Check the entire returned JSON vector before assigning any case credit."""
    if not material.parameters:
        raise InvalidReference("missing_cases")
    cases = json.loads(material.parameters)
    if not cases:
        raise InvalidReference("empty_cases")
    outputs = strict_json(text)
    if not isinstance(outputs, list) or len(outputs) != len(cases):
        raise InvalidAnswer("wrong_case_count")
    failed = []
    for i, ((argument, expected), result) in enumerate(zip(cases, outputs, strict=True), 1):
        if material.question.family == "ledger":
            if not _ledger_shape(result, len(argument)):
                raise InvalidAnswer("invalid_ledger_result")
        elif result is not None and type(result) is not int:
            raise InvalidAnswer("invalid_expression_result")
        if result != expected:
            failed.append(i)
    return Result(
        (len(cases) - len(failed)) / len(cases), not failed,
        {"case_count": len(cases), "failed_cases": failed},
    )
