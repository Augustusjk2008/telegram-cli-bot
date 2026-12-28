"""Named answers of one final JSON object. The generator listed every accepted value beforehand."""

from __future__ import annotations

import json
import re
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, strict_json

_MARKER = re.compile(r"\bANSWER:", re.IGNORECASE | re.ASCII)


def _norm(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().casefold()
    if isinstance(value, list):
        return tuple(_norm(item) for item in value)
    # A bool equals 0 or 1 in Python. No question asks for one, nor for null or an object.
    return value if type(value) is int else object()


def _same(shape: str, value: Any, accepted: Any) -> bool:
    value, accepted = _norm(value), _norm(accepted)
    if shape == "set":
        return isinstance(value, tuple) and len(value) == len(accepted) and set(value) == set(accepted)
    return value == accepted


def fields(material: GradingMaterial, text: str) -> Result:
    """The last ANSWER counts. A missing or mistyped field is wrong by itself."""
    try:
        spec = json.loads(material.reference)["fields"]
        shapes = {name: (field["shape"], field["accept"]) for name, field in spec.items()}
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidReference("invalid_fields") from exc
    marker = None
    for marker in _MARKER.finditer(text):
        pass
    if marker is None:
        raise InvalidAnswer("expected_final_answer")
    # Bold type and code fences around the line change nothing about the answer.
    answer = strict_json(text[marker.end():].strip(" \t\n*`").removeprefix("json"))
    if not isinstance(answer, dict) or not shapes.keys() & answer.keys():
        raise InvalidAnswer("expected_answer_object")
    checks = {}
    for name, (shape, accept) in shapes.items():
        value = answer.get(name)
        if shape == "each":
            items = value if isinstance(value, list) and len(value) == len(accept[0]) else [None] * len(accept[0])
            checks.update({f"{name}.{i}": _same("value", item, right)
                           for i, (item, right) in enumerate(zip(items, accept[0], strict=True), 1)})
        else:
            checks[name] = any(_same(shape, value, right) for right in accept)
    return Result.checks(checks)


def model_answer(reference: bytes) -> str:
    """One accepted answer, to show and to test with."""
    spec = json.loads(reference)["fields"]
    return "ANSWER: " + json.dumps({name: field["accept"][0] for name, field in spec.items()}, ensure_ascii=False)
