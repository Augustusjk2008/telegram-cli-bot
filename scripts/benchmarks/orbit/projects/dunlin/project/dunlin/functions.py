"""The functions of one row."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

from .errors import TypeProblem
from .values import as_text, compare, kind_of, negated, rounded


class Function(NamedTuple):
    least: int  # The number of arguments.
    most: int
    call: Callable[..., Any]
    strict: bool = True  # NULL if an argument is NULL.


def _absolute(value: Any) -> Any:
    if isinstance(value, str):
        raise TypeProblem("a text is not a number")
    return negated(value) if value < 0 else value


def _sign(value: Any) -> int | None:
    if isinstance(value, str):
        raise TypeProblem("a text is not a number")
    return compare(value, 0)


def _whole(value: Any) -> int:
    if not isinstance(value, int):
        raise TypeProblem("a position in a text is an integer")
    return value


def _substring(value: Any, start: Any, count: Any = None) -> str:
    text, first = as_text(value), _whole(start)
    if first < 0:
        first += len(text) + 1
    last = len(text) if count is None else first + max(_whole(count), 0) - 1
    return text[max(first, 1) - 1:max(last, 0)]


def _trimmed(left: bool, right: bool) -> Callable[..., str]:
    def trim(value: Any, characters: Any = " ") -> str:
        text = as_text(value)
        if left:
            text = text.lstrip(as_text(characters))
        return text.rstrip(as_text(characters)) if right else text

    return trim


def _replaced(value: Any, old: Any, new: Any) -> str:
    text, part = as_text(value), as_text(old)
    return text.replace(part, as_text(new)) if part else text


def _ascii(change: Callable[[str], str]) -> Callable[[Any], str]:
    return lambda value: "".join(change(c) if c.isascii() else c for c in as_text(value))


def _extreme(sign: int) -> Callable[..., Any]:
    def extreme(*values: Any) -> Any:
        best = values[0]
        for value in values[1:]:
            if compare(value, best) == sign:
                best = value
        return best

    return extreme


def _coalesce(*values: Any) -> Any:
    return next((value for value in values if value is not None), None)


MANY = 100

FUNCTIONS = {
    "abs": Function(1, 1, _absolute),
    "coalesce": Function(2, MANY, _coalesce, strict=False),
    "ifnull": Function(2, 2, _coalesce, strict=False),
    "instr": Function(2, 2, lambda value, part: as_text(value).find(as_text(part)) + 1),
    "length": Function(1, 1, lambda value: len(as_text(value))),
    "lower": Function(1, 1, _ascii(str.lower)),
    "ltrim": Function(1, 2, _trimmed(True, False)),
    "max": Function(2, MANY, _extreme(1)),
    "min": Function(2, MANY, _extreme(-1)),
    "nullif": Function(2, 2, lambda a, b: None if compare(a, b) == 0 else a, strict=False),
    "replace": Function(3, 3, _replaced),
    "round": Function(1, 2, rounded),
    "rtrim": Function(1, 2, _trimmed(False, True)),
    "sign": Function(1, 1, _sign),
    "substr": Function(2, 3, _substring),
    "trim": Function(1, 2, _trimmed(True, True)),
    "typeof": Function(1, 1, lambda value: kind_of(value).lower(), strict=False),
    "upper": Function(1, 1, _ascii(str.upper)),
}
