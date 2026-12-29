"""SQL values and what can be done with them.

NULL is None, INTEGER is int, REAL is float and TEXT is str. Truth values are the integers 1 and 0, or NULL.
"""

from __future__ import annotations

import math
import re
from decimal import ROUND_HALF_UP, Context, Decimal
from functools import lru_cache
from typing import Any

from .errors import Overflow, TypeProblem

INTEGER, REAL, TEXT = "INTEGER", "REAL", "TEXT"
KINDS = (INTEGER, REAL, TEXT)
SMALLEST, LARGEST = -(2**63), 2**63 - 1

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?P<rest>\.[0-9]*)?|(?P<point>\.[0-9]+))(?P<power>[eE][+-]?[0-9]+)?")
_EXACT = Context(prec=1200, rounding=ROUND_HALF_UP)


def kind_of(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, int):
        return INTEGER
    return REAL if isinstance(value, float) else TEXT


def checked(value: Any) -> Any:
    """The result of a calculation, if a column could hold it."""
    if isinstance(value, int):
        if not SMALLEST <= value <= LARGEST:
            raise Overflow("integer out of range")
    elif not math.isfinite(value):
        raise Overflow("real number out of range")
    return value


def adopted(value: Any) -> Any:
    """A parameter that comes from Python."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return checked(value)
    raise TypeProblem(f"a parameter cannot be a {type(value).__name__}")


def stored(value: Any, kind: str, column: str) -> Any:
    """The value as the column holds it."""
    if value is None:
        return None
    if kind == TEXT and isinstance(value, str):
        if not value.isascii() and any("\ud800" <= character <= "\udfff" for character in value):
            raise TypeProblem(f"the text for column {column} is not valid Unicode")
        return value
    if kind == REAL and not isinstance(value, str):
        return float(value)
    if kind == INTEGER and isinstance(value, int):
        return value
    if kind == INTEGER and isinstance(value, float) and value.is_integer():
        return checked(int(value))
    raise TypeProblem(f"column {column} is {kind}, the value is {kind_of(value)}")


def compare(a: Any, b: Any) -> int | None:
    """-1, 0 or 1, or None if one of them is NULL."""
    if a is None or b is None:
        return None
    if isinstance(a, str) != isinstance(b, str):
        return 1 if isinstance(a, str) else -1
    return (a > b) - (a < b)


def sort_key(value: Any) -> tuple:
    """Orders all values: NULL, then the numbers, then the texts."""
    if value is None:
        return (0,)
    return (2, value) if isinstance(value, str) else (1, value)


def truth(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, str):
        raise TypeProblem("a text is neither true nor false")
    return value != 0


def _numbers(*values: Any) -> None:
    if any(isinstance(value, str) for value in values):
        raise TypeProblem("a text is not a number")


def negated(value: Any) -> Any:
    if value is None:
        return None
    _numbers(value)
    return checked(-value)


def arithmetic(operator: str, a: Any, b: Any) -> Any:
    if a is None or b is None:
        return None
    _numbers(a, b)
    if operator == "+":
        return checked(a + b)
    if operator == "-":
        return checked(a - b)
    if operator == "*":
        return checked(a * b)
    whole = isinstance(a, int) and isinstance(b, int)
    if operator == "%" and not whole:
        raise TypeProblem("% needs integers")
    if b == 0:
        return None
    if operator == "%":
        rest = abs(a) % abs(b)
        return -rest if a < 0 else rest
    if whole:
        quotient = abs(a) // abs(b)
        return checked(quotient if (a < 0) == (b < 0) else -quotient)
    return checked(a / b)


def as_text(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return str(value) if isinstance(value, int) else repr(value)


def cast(value: Any, kind: str) -> Any:
    if value is None:
        return None
    if kind == TEXT:
        return as_text(value)
    if isinstance(value, str):
        match = _NUMBER.fullmatch(value.strip())
        if match is None:
            raise TypeProblem("the text is not a number")
        whole = match["rest"] is None and match["point"] is None and match["power"] is None
        value = checked(int(match[0]) if whole else float(match[0]))
    return checked(int(value)) if kind == INTEGER else float(value)


def rounded(value: Any, digits: int = 0) -> Any:
    """Halves go away from zero."""
    if value is None or digits is None:
        return None
    _numbers(value, digits)
    unit = Decimal(1).scaleb(-min(max(int(digits), 0), 15))
    return float(Decimal(value).quantize(unit, context=_EXACT))


@lru_cache(maxsize=256)
def _like(pattern: str, escape: str | None) -> re.Pattern:
    parts, characters = [], iter(pattern)
    for character in characters:
        if character == escape:
            following = next(characters, None)
            if following is None:
                raise TypeProblem("nothing follows the ESCAPE character")
            parts.append(re.escape(following))
        else:
            parts.append({"%": ".*", "_": "."}.get(character) or re.escape(character))
    return re.compile("".join(parts), re.IGNORECASE | re.ASCII | re.DOTALL)


def like(value: Any, pattern: Any, escape: Any = None) -> bool | None:
    if value is None or pattern is None:
        return None
    if escape is not None and (not isinstance(escape, str) or len(escape) != 1):
        raise TypeProblem("ESCAPE needs one character")
    return _like(as_text(pattern), escape).fullmatch(as_text(value)) is not None
