"""Input limits and primitive scoring shared by the corrected graders."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .definitions import TEXT_LIMIT


class InvalidAnswer(ValueError):
    """The submission does not conform to the required output format."""


class InvalidReference(ValueError):
    """Failure of the grading material, independent of the answer."""


@dataclass(frozen=True)
class Result:
    fraction: float
    passed: bool
    details: dict[str, Any]

    @classmethod
    def checks(cls, checks: dict[str, bool]) -> Result:
        return cls(sum(checks.values()) / len(checks), all(checks.values()), {"checks": checks})


def read_text(raw: str | bytes, limit: int = TEXT_LIMIT) -> str:
    if not isinstance(raw, (str, bytes)) or len(raw) > limit:
        raise InvalidAnswer("invalid_type_or_size")
    try:
        if isinstance(raw, bytes):
            text = raw.decode("utf-8")
        else:
            if len(raw.encode("utf-8")) > limit:
                raise InvalidAnswer("oversized")
            text = raw
    except UnicodeError as exc:
        raise InvalidAnswer("invalid_utf8") from exc
    text = text.replace("\r\n", "\n")
    if not text.strip() or "\x00" in text or "\r" in text:
        raise InvalidAnswer("empty_or_invalid_text")
    return text


def strict_json(text: str) -> Any:
    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise InvalidAnswer("duplicate_key")
            values[key] = value
        return values

    def invalid(_):
        raise InvalidAnswer("non_integer_number")

    def integer(token):
        if len(token) > 32:
            raise InvalidAnswer("integer_too_long")
        return int(token)

    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=invalid, parse_float=invalid, parse_int=integer)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise InvalidAnswer("invalid_json") from exc
