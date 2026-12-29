"""The steps of a query. Each one takes the rows of the steps below and gives rows to the one above."""

from __future__ import annotations

import itertools
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from .aggregates import AGGREGATES, accumulator
from .catalog import IndexInfo, TableInfo
from .errors import TypeProblem
from .expressions import Function, Run
from .heap import TableData
from .tree import TOP
from .values import sort_key


class Operator:
    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        raise NotImplementedError

    def describe(self) -> list[str]:
        """The plan for people, one line for each step."""
        parts = [part for part in vars(self).values() if isinstance(part, Operator)]
        return [type(self).__name__, *("  " + line for part in parts for line in part.describe())]


class OneRow(Operator):
    """What a SELECT without FROM reads."""

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        yield ()


@dataclass
class ValueRows(Operator):
    functions: list[list[Function]]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        for row in self.functions:
            yield tuple([function((), args, run) for function in row])


@dataclass
class Access:
    """A way through an index: equal values for its first columns, then perhaps a range of the next one."""

    index: IndexInfo
    equal: list[list[tuple[Function, bool]]]  # For each column the possible values, and whether NULL counts as one.
    low: tuple[Function, bool] | None = None  # The bound, and whether it belongs to the range.
    high: tuple[Function, bool] | None = None
    reverse: bool = False

    def entries(self, data: TableData, args: tuple, run: Run) -> Iterator[tuple[int, tuple]]:
        choices = []
        for alternatives in self.equal:
            values = [(function((), args, run), null) for function, null in alternatives]
            choices.append(sorted({sort_key(value) for value, null in values if value is not None or null}))
        for prefix in itertools.product(*choices):
            bounds = self._bounds(prefix, args, run)
            if bounds is not None:
                yield from data.search(self.index.id, *bounds, self.reverse, run.transaction, run.command)

    def _bounds(self, prefix: tuple, args: tuple, run: Run) -> tuple[tuple, tuple] | None:
        low, high = prefix, (*prefix, TOP)
        if self.high is not None:
            value = self.high[0]((), args, run)
            if value is None:
                return None
            high = (*prefix, sort_key(value), TOP) if self.high[1] else (*prefix, sort_key(value))
            low = (*prefix, sort_key(None), TOP)  # NULL is not less than anything.
        if self.low is not None:
            value = self.low[0]((), args, run)
            if value is None:
                return None
            low = (*prefix, sort_key(value)) if self.low[1] else (*prefix, sort_key(value), TOP)
        return low, high


@dataclass
class TableScan(Operator):
    table: TableInfo
    condition: Function | None = None
    access: Access | None = None

    def entries(self, args: tuple, run: Run) -> Iterator[tuple[int, tuple]]:
        """Numbers and values of the rows that fit."""
        table, condition = self.table, self.condition
        data = run.database.data[table.id]
        found = data.scan(run.transaction, run.command) if self.access is None else self.access.entries(data, args, run)
        for number, values in found:
            values = table.complete(values)
            if condition is None or condition(values, args, run):
                yield number, values

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        for _, values in self.entries(args, run):
            yield values

    def describe(self) -> list[str]:
        if self.access is None:
            return [f"TableScan {self.table.name}"]
        columns = self.table.names(self.access.index.slots)
        used = [f"{column}=" for column in columns[:len(self.access.equal)]]
        if self.access.low or self.access.high:
            used.append(f"{columns[len(used)]}{'>' * bool(self.access.low)}{'<' * bool(self.access.high)}")
        return [f"IndexScan {self.table.name} {self.access.index.name} ({', '.join(used)})"]


class Common(Operator):
    """A common table expression. Its rows are found once in a run."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.names: tuple[str, ...] = ()
        self.source: Operator = OneRow()

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        if self not in run.commons:
            run.commons[self] = list(self.source.rows((), run))
        yield from run.commons[self]

    def describe(self) -> list[str]:
        return [f"Common {self.name}"]


class Recursion(Operator):
    """Repeats a step on the rows that the last one has found, until there are none."""

    def __init__(self, common: Common, start: Operator, step: Operator, distinct: bool) -> None:
        self._common = common
        self.start = start
        self.step = step
        self._distinct = distinct

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        seen: set[tuple] = set()
        found = self._new(self.start.rows((), run), seen)
        while found:
            yield from found
            run.commons[self._common] = found
            found = self._new(self.step.rows((), run), seen)

    def _new(self, rows: Iterator[tuple], seen: set[tuple]) -> list[tuple]:
        if not self._distinct:
            return list(rows)
        return [row for row in rows if not (row in seen or seen.add(row))]


@dataclass
class Filter(Operator):
    child: Operator
    condition: Function

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        condition = self.condition
        return (row for row in self.child.rows(args, run) if condition(row, args, run))


@dataclass
class Project(Operator):
    child: Operator
    functions: list[Function]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        functions = self.functions
        for row in self.child.rows(args, run):
            yield tuple([function(row, args, run) for function in functions])


@dataclass
class Join(Operator):
    """left and full keep every row of the left side, right and full every row of the right side."""

    kind: str
    left: Operator
    right: Operator
    widths: tuple[int, int]
    condition: Function | None  # For a row of both sides.
    left_key: list[Function]
    right_key: list[Function]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        right = list(self.right.rows(args, run))
        buckets = self._buckets(right, args, run)
        condition, matched = self.condition, set()
        nothing = (None,) * self.widths[1]
        for row in self.left.rows(args, run):
            found = False
            for position in self._candidates(buckets, row, args, run):
                both = row + right[position]
                if condition is None or condition(both, args, run):
                    found = True
                    matched.add(position)
                    yield both
            if not found and self.kind in ("left", "full"):
                yield row + nothing
        if self.kind in ("right", "full"):
            nothing = (None,) * self.widths[0]
            for position, row in enumerate(right):
                if position not in matched:
                    yield nothing + row

    def _buckets(self, right: list[tuple], args: tuple, run: Run) -> Any:
        if not self.right_key:
            return range(len(right))
        buckets: dict[tuple, list[int]] = {}
        for position, row in enumerate(right):
            buckets.setdefault(tuple([function(row, args, run) for function in self.right_key]), []).append(position)
        return buckets

    def _candidates(self, buckets: Any, row: tuple, args: tuple, run: Run) -> Any:
        if not self.left_key:
            return buckets
        key = tuple([function(row, args, run) for function in self.left_key])
        return () if None in key else buckets.get(key, ())

    def describe(self) -> list[str]:
        name, *below = super().describe()
        return [f"{name} {self.kind} ({'hash' if self.left_key else 'loop'})", *below]


@dataclass
class Aggregate:
    name: str
    distinct: bool
    arguments: list[Function]
    condition: Function | None

    def feed(self, target: Any, row: tuple, args: tuple, run: Run) -> None:
        if self.condition is None or self.condition(row, args, run):
            target.add(*[argument(row, args, run) for argument in self.arguments])


@dataclass
class Group(Operator):
    child: Operator
    keys: list[Function]
    aggregates: list[Aggregate]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        """A row for each group: its key, then the results."""
        groups: dict[tuple, list] = {} if self.keys else {(): self._start()}
        for row in self.child.rows(args, run):
            key = tuple([function(row, args, run) for function in self.keys])
            group = groups.get(key)
            if group is None:
                group = groups[key] = self._start()
            for aggregate, target in zip(self.aggregates, group):
                aggregate.feed(target, row, args, run)
        for key, group in groups.items():
            yield (*key, *(target.result() for target in group))

    def _start(self) -> list:
        return [accumulator(aggregate.name, aggregate.distinct) for aggregate in self.aggregates]


@dataclass
class SortTerm:
    function: Function
    descending: bool
    nulls_first: bool | None

    def key(self, row: tuple, args: tuple, run: Run) -> tuple:
        value = self.function(row, args, run)
        if value is None and self.nulls_first is not None and self.nulls_first is self.descending:
            return TOP  # The opposite of where NULL would be.
        return sort_key(value)


def ordered(rows: list[tuple], terms: list[SortTerm], args: tuple, run: Run) -> list[int]:
    """The positions of the rows in this order. Equal rows keep theirs."""
    positions = list(range(len(rows)))
    for term in reversed(terms):
        keys = [term.key(row, args, run) for row in rows]
        positions.sort(key=keys.__getitem__, reverse=term.descending)
    return positions


@dataclass
class Sort(Operator):
    child: Operator
    terms: list[SortTerm]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        rows = list(self.child.rows(args, run))
        return (rows[position] for position in ordered(rows, self.terms, args, run))


@dataclass
class WindowCall:
    name: str
    arguments: list[Function]
    condition: Function | None
    partition: list[Function]
    order: list[SortTerm]
    unit: str
    start: int | None
    end: int | None

    def results(self, rows: list[tuple], args: tuple, run: Run) -> list:
        found: list[Any] = [None] * len(rows)
        partitions: dict[tuple, list[int]] = {}
        for position in ordered(rows, self.order, args, run):
            key = tuple([function(rows[position], args, run) for function in self.partition])
            partitions.setdefault(key, []).append(position)
        for positions in partitions.values():
            part = [rows[position] for position in positions]
            for position, value in zip(positions, self._partition(part, args, run)):
                found[position] = value
        return found

    def _partition(self, rows: list[tuple], args: tuple, run: Run) -> Iterator[Any]:
        firsts, lasts = self._peers(rows, args, run)
        if self.name in ("row_number", "rank", "dense_rank"):
            dense = 0
            for position, first in enumerate(firsts):
                dense += first == position
                yield {"row_number": position + 1, "rank": first + 1, "dense_rank": dense}[self.name]
        elif self.name in ("lag", "lead"):
            for position, row in enumerate(rows):
                yield self._distant(rows, position, row, args, run)
        else:
            frames = [self._frame(position, len(rows), firsts, lasts) for position in range(len(rows))]
            if self.name in AGGREGATES:
                yield from self._aggregated(rows, frames, args, run)
            else:
                for start, end in frames:
                    chosen = start if self.name == "first_value" else end
                    yield self.arguments[0](rows[chosen], args, run) if start <= end else None

    def _peers(self, rows: list[tuple], args: tuple, run: Run) -> tuple[list[int], list[int]]:
        """For every row the first and the last one that are equal to it in the order."""
        keys = [tuple([term.key(row, args, run) for term in self.order]) for row in rows]
        firsts, lasts = [], [0] * len(rows)
        for position, key in enumerate(keys):
            firsts.append(firsts[-1] if position and keys[position - 1] == key else position)
        for position in reversed(range(len(rows))):
            following = position + 1
            lasts[position] = lasts[following] if following < len(rows) and keys[following] == keys[position] \
                else position
        return firsts, lasts

    def _frame(self, position: int, count: int, firsts: list[int], lasts: list[int]) -> tuple[int, int]:
        """The first and the last row of the frame. It is empty if the first one comes after the last one."""
        if self.unit == "range":
            return 0 if self.start is None else firsts[position], count - 1 if self.end is None else lasts[position]
        start = 0 if self.start is None else max(position + self.start, 0)
        end = count - 1 if self.end is None else min(position + self.end, count - 1)
        return start, end

    def _aggregated(self, rows: list[tuple], frames: list[tuple[int, int]], args: tuple, run: Run) -> Iterator[Any]:
        aggregate = Aggregate(self.name, False, self.arguments, self.condition)
        target, done, result = accumulator(self.name, False), 0, None
        for start, end in frames:
            if self.start is not None:
                target, done = accumulator(self.name, False), start
            # A frame that begins with the partition only grows.
            fresh = done <= end or done == start
            while done <= end:
                aggregate.feed(target, rows[done], args, run)
                done += 1
            if fresh:
                result = target.result()
            yield result

    def _distant(self, rows: list[tuple], position: int, row: tuple, args: tuple, run: Run) -> Any:
        distance = self.arguments[1](row, args, run) if len(self.arguments) > 1 else 1
        if not isinstance(distance, int) or distance < 0:
            raise TypeProblem(f"{self.name.upper()} needs a distance of 0 or more rows")
        other = position + (distance if self.name == "lead" else -distance)
        if 0 <= other < len(rows):
            return self.arguments[0](rows[other], args, run)
        return self.arguments[2](row, args, run) if len(self.arguments) > 2 else None


@dataclass
class Windows(Operator):
    child: Operator
    calls: list[WindowCall]

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        """The rows with one more value for each call."""
        rows = list(self.child.rows(args, run))
        columns = [call.results(rows, args, run) for call in self.calls]
        for position, row in enumerate(rows):
            yield (*row, *(column[position] for column in columns))


@dataclass
class Distinct(Operator):
    child: Operator

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        seen: set[tuple] = set()
        for row in self.child.rows(args, run):
            if row not in seen:
                seen.add(row)
                yield row


@dataclass
class Combination(Operator):
    kind: str  # union, union all, intersect or except
    left: Operator
    right: Operator

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        if self.kind == "union all":
            yield from self.left.rows(args, run)
            yield from self.right.rows(args, run)
            return
        if self.kind == "union":
            yield from Distinct(_Chain(self.left, self.right)).rows(args, run)
            return
        others = set(self.right.rows(args, run))
        for row in Distinct(self.left).rows(args, run):
            if (row in others) is (self.kind == "intersect"):
                yield row

    def describe(self) -> list[str]:
        name, *below = super().describe()
        return [f"{name} {self.kind}", *below]


@dataclass
class _Chain(Operator):
    left: Operator
    right: Operator

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        return itertools.chain(self.left.rows(args, run), self.right.rows(args, run))


@dataclass
class Limit(Operator):
    child: Operator
    limit: Function | None
    offset: Function | None

    def rows(self, args: tuple, run: Run) -> Iterator[tuple]:
        limit, offset = self._count(self.limit, args, run), self._count(self.offset, args, run)
        start = min(max(offset or 0, 0), sys.maxsize)
        stop = None if limit is None or limit < 0 else min(start + limit, sys.maxsize)
        return itertools.islice(self.child.rows(args, run), start, stop)

    @staticmethod
    def _count(function: Function | None, args: tuple, run: Run) -> int | None:
        if function is None:
            return None
        value = function((), args, run)
        if not isinstance(value, int):
            raise TypeProblem("LIMIT and OFFSET need an integer")
        return value
