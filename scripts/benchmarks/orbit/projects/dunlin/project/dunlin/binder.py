"""Finds out what the names in an expression mean."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from . import nodes as n
from .aggregates import AGGREGATES, WINDOW_ONLY
from .errors import AmbiguousName, Grouping, SyntaxProblem, UnknownName, Unsupported
from .expressions import Argument, Nested, Slot
from .functions import FUNCTIONS


class Name(NamedTuple):
    """A column of the rows of a query. The column of a slot that is no longer used is None."""

    table: str | None
    column: str | None
    qualified: bool = False  # Only found together with the name of the table.


class Level:
    """A query with everything in it, except for the subqueries in its expressions."""

    def __init__(self, around: Scope | None) -> None:
        self.around = around
        self.arguments: list[n.Expression] = []  # What the query takes from the surrounding one.

    def resolve(self, table: str | None, name: str) -> Argument:
        if self.around is None:
            raise UnknownName(f"there is no column {name if table is None else f'{table}.{name}'}")
        expression = self.around.resolve(table, name)
        if expression not in self.arguments:
            self.arguments.append(expression)
        return Argument(self.arguments.index(expression))


class Scope:
    """The columns that an expression can use, and those of the queries around it."""

    def __init__(self, level: Level, names: list[Name], base: int = 0) -> None:
        self.level = level
        self.names = names
        self._base = base

    def find(self, table: str | None, name: str) -> Slot | None:
        places = [place for place, item in enumerate(self.names)
                  if item.column == name and (item.table == table if table is not None else not item.qualified)]
        if len(places) > 1:
            raise AmbiguousName(f"column {name} is ambiguous")
        return Slot(self._base + places[0]) if places else None

    def resolve(self, table: str | None, name: str) -> n.Expression:
        return self.find(table, name) or self.level.resolve(table, name)


class Binder:
    """Replaces names by places. The planner takes care of subqueries."""

    def __init__(self, scope: Scope, subquery: Callable[[n.Query, Scope], tuple]) -> None:
        self._scope = scope
        self._subquery = subquery

    def bind(self, node: n.Expression) -> n.Expression:
        if isinstance(node, n.Column):
            return self._scope.resolve(node.table, node.name)
        if isinstance(node, n.Exists):
            plan, arguments = self._subquery(node.query, self._scope)
            return Nested("exists", plan, arguments)
        if isinstance(node, (n.Scalar, n.InQuery)):
            plan, arguments = self._subquery(node.query, self._scope)
            if len(plan.names) != 1:
                raise SyntaxProblem("a subquery that is used as a value has one column")
            if isinstance(node, n.Scalar):
                return Nested("scalar", plan, arguments)
            return Nested("in", plan, arguments, self.bind(node.operand), node.negated)
        if isinstance(node, n.Call):
            check_call(node)
        return n.rebuild(node, self.bind)


def is_aggregate(node: Any) -> bool:
    return isinstance(node, n.Call) and node.window is None and _counts_rows(node)


def _counts_rows(node: n.Call) -> bool:
    """MIN and MAX with more than one argument are functions of one row."""
    return node.name in AGGREGATES and (node.star or len(node.arguments) <= AGGREGATES[node.name][2])


def check_call(node: n.Call) -> None:
    if _counts_rows(node):
        least, most = AGGREGATES[node.name][1:]
    elif node.name in WINDOW_ONLY:
        least, most = WINDOW_ONLY[node.name]
        if node.window is None:
            raise SyntaxProblem(f"{node.name} needs OVER")
    elif node.name in FUNCTIONS:
        least, most = FUNCTIONS[node.name][:2]
        if node.window is not None:
            raise SyntaxProblem(f"{node.name} cannot have OVER")
    else:
        raise UnknownName(f"there is no function {node.name}")
    if node.star:
        if node.name != "count":
            raise SyntaxProblem("only COUNT takes *")
    elif not least <= len(node.arguments) <= most:
        raise SyntaxProblem(f"wrong number of arguments for {node.name}")
    if (node.distinct or node.filter is not None) and not _counts_rows(node):
        raise SyntaxProblem(f"{node.name} cannot have DISTINCT or FILTER")
    if node.distinct and node.window is not None:
        raise Unsupported("DISTINCT together with OVER")


def without_aggregates(node: n.Expression, where: str) -> n.Expression:
    for part in n.walk(node):
        if is_aggregate(part) or isinstance(part, n.Call) and part.window is not None:
            raise Grouping(f"{part.name} cannot be used in {where}")
    return node


def slots(node: n.Expression) -> set[int]:
    """The places in the row on which the expression depends."""
    return {part.index for part in n.walk(node) if isinstance(part, Slot)}


def moved(node: n.Expression, distance: int) -> n.Expression:
    """The same expression for rows that begin somewhere else."""
    if isinstance(node, Slot):
        return Slot(node.index + distance)
    return n.rebuild(node, lambda child: moved(child, distance))


def conjuncts(node: n.Expression | None) -> list[n.Expression]:
    """The conditions that all have to be true."""
    if node is None:
        return []
    if isinstance(node, n.Binary) and node.operator == "and":
        return conjuncts(node.left) + conjuncts(node.right)
    return [node]


def conjunction(parts: Iterable[n.Expression]) -> n.Expression | None:
    whole = None
    for part in parts:
        whole = part if whole is None else n.Binary("and", whole, part)
    return whole
