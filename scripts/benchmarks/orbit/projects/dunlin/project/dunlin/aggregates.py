"""Functions of many rows: aggregates, and what only exists with OVER."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .errors import Overflow, TypeProblem
from .values import as_text, checked, compare

_UNIT = 2**1074


class Count:
    """COUNT(*) gets a value for every row."""

    def __init__(self) -> None:
        self._count = 0

    def add(self, value: Any) -> None:
        if value is not None:
            self._count += 1

    def result(self) -> int:
        return self._count


class Sum:
    """Adds up exactly and rounds once, so the order of the rows makes no difference."""

    def __init__(self) -> None:
        self._total = 0  # In units of 2 ** -1074. Every number is a multiple of that.
        self._count = 0
        self._real = False

    def add(self, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, str):
            raise TypeProblem("a text cannot be added up")
        numerator, denominator = value.as_integer_ratio()
        self._total += numerator * (_UNIT // denominator)
        self._count += 1
        self._real = self._real or isinstance(value, float)

    def result(self) -> Any:
        if not self._count:
            return None
        return self._divided(1) if self._real else checked(self._total // _UNIT)

    def _divided(self, count: int) -> float:
        try:
            return self._total / (_UNIT * count)
        except OverflowError:
            raise Overflow("real number out of range") from None


class Average(Sum):
    def result(self) -> float | None:
        return self._divided(self._count) if self._count else None


class Extreme:
    def __init__(self, sign: int) -> None:
        self._sign = sign
        self._best: Any = None

    def add(self, value: Any) -> None:
        if value is not None and (self._best is None or compare(value, self._best) == self._sign):
            self._best = value

    def result(self) -> Any:
        return self._best


class Concatenation:
    def __init__(self) -> None:
        self._parts: list[str] = []

    def add(self, value: Any, separator: Any = ",") -> None:
        if value is None:
            return
        if self._parts:
            self._parts.append(as_text(separator) or "")
        self._parts.append(as_text(value))

    def result(self) -> str | None:
        return "".join(self._parts) if self._parts else None


class Distinct:
    """Passes every value on once."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self._seen: set = set()

    def add(self, value: Any, *others: Any) -> None:
        if value not in self._seen:
            self._seen.add(value)
            self._inner.add(value, *others)

    def result(self) -> Any:
        return self._inner.result()


# Name: accumulator, smallest and largest number of arguments.
AGGREGATES: dict[str, tuple[Callable[[], Any], int, int]] = {
    "avg": (Average, 1, 1),
    "count": (Count, 1, 1),
    "group_concat": (Concatenation, 1, 2),
    "max": (lambda: Extreme(1), 1, 1),
    "min": (lambda: Extreme(-1), 1, 1),
    "sum": (Sum, 1, 1),
}

# These need OVER. Name: smallest and largest number of arguments.
WINDOW_ONLY = {
    "dense_rank": (0, 0),
    "first_value": (1, 1),
    "lag": (1, 3),
    "last_value": (1, 1),
    "lead": (1, 3),
    "rank": (0, 0),
    "row_number": (0, 0),
}


def accumulator(name: str, distinct: bool) -> Any:
    made = AGGREGATES[name][0]()
    return Distinct(made) if distinct else made
