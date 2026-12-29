"""Turns bound expressions into Python functions.

Such a function gets the row of its query, the arguments of the query and the run. The binder has replaced every
column by a Slot, which is a place in the row, or an Argument, which is a value from the surrounding query.
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import nodes as n
from .errors import Cardinality
from .functions import FUNCTIONS
from .values import arithmetic, as_text, cast, compare, like, negated, truth

if TYPE_CHECKING:
    from .database import Database
    from .operators import Operator
    from .transactions import Transaction

Function = Callable[[tuple, tuple, "Run"], Any]

_TESTS = {"=": operator.eq, "<>": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt,
          ">=": operator.ge}


@dataclass(frozen=True)
class Slot(n.Expression):
    index: int


@dataclass(frozen=True)
class Argument(n.Expression):
    index: int


@dataclass(frozen=True, eq=False)
class Plan:
    """A planned query. Its arguments are values of the surrounding query."""

    operator: Operator
    names: tuple[str, ...]


@dataclass(frozen=True)
class Nested(n.Expression):
    """A planned subquery inside of an expression."""

    form: str  # scalar, exists or in
    plan: Plan
    arguments: tuple[n.Expression, ...]
    operand: n.Expression | None = None
    negated: bool = False


@dataclass(eq=False)
class Run:
    """One execution of a statement."""

    database: Database
    transaction: Transaction
    parameters: tuple
    command: int  # Of its own changes, the statement sees those before this command.
    memo: dict = field(default_factory=dict)  # Results of subqueries.
    commons: dict = field(default_factory=dict)  # Rows of common table expressions.


def compile_expression(node: n.Expression) -> Function:
    return _COMPILERS[type(node)](node)


def compile_test(node: n.Expression) -> Callable[[tuple, tuple, Run], bool]:
    """Whether the condition is true, and not false or NULL."""
    function = compile_expression(node)
    return lambda row, args, run: truth(function(row, args, run)) is True


def _literal(node: n.Literal) -> Function:
    value = node.value
    return lambda row, args, run: value


def _parameter(node: n.Parameter) -> Function:
    index = node.index
    return lambda row, args, run: run.parameters[index]


def _slot(node: Slot) -> Function:
    index = node.index
    return lambda row, args, run: row[index]


def _argument(node: Argument) -> Function:
    index = node.index
    return lambda row, args, run: args[index]


def _unary(node: n.Unary) -> Function:
    operand = compile_expression(node.operand)
    if node.operator == "-":
        return lambda row, args, run: negated(operand(row, args, run))

    def invert(row: tuple, args: tuple, run: Run) -> int | None:
        value = truth(operand(row, args, run))
        return None if value is None else int(not value)

    return invert


def _binary(node: n.Binary) -> Function:
    left, right, symbol = compile_expression(node.left), compile_expression(node.right), node.operator
    if symbol in ("and", "or"):
        decisive = symbol == "or"

        def connect(row: tuple, args: tuple, run: Run) -> int | None:
            first = truth(left(row, args, run))
            if first is decisive:
                return int(decisive)
            second = truth(right(row, args, run))
            if second is decisive:
                return int(decisive)
            return None if first is None or second is None else int(not decisive)

        return connect
    if symbol == "||":
        def join(row: tuple, args: tuple, run: Run) -> str | None:
            first, second = left(row, args, run), right(row, args, run)
            return None if first is None or second is None else as_text(first) + as_text(second)

        return join
    if symbol not in _TESTS:
        return lambda row, args, run: arithmetic(symbol, left(row, args, run), right(row, args, run))
    test = _TESTS[symbol]

    def comparison(row: tuple, args: tuple, run: Run) -> int | None:
        order = compare(left(row, args, run), right(row, args, run))
        return None if order is None else int(test(order, 0))

    return comparison


def _is(node: n.Is) -> Function:
    left, right, inverted = compile_expression(node.left), compile_expression(node.right), node.negated

    def same(row: tuple, args: tuple, run: Run) -> int:
        a, b = left(row, args, run), right(row, args, run)
        equal = a is b if a is None or b is None else compare(a, b) == 0
        return int(equal is not inverted)

    return same


def _between(node: n.Between) -> Function:
    operand, inverted = compile_expression(node.operand), node.negated
    low, high = compile_expression(node.low), compile_expression(node.high)

    def inside(row: tuple, args: tuple, run: Run) -> int | None:
        value = operand(row, args, run)
        above, below = compare(value, low(row, args, run)), compare(value, high(row, args, run))
        if above == -1 or below == 1:  # That decides, whatever the other bound is.
            return int(inverted)
        return None if above is None or below is None else int(not inverted)

    return inside


def _like(node: n.Like) -> Function:
    operand, pattern = compile_expression(node.operand), compile_expression(node.pattern)
    escape = compile_expression(node.escape) if node.escape else lambda row, args, run: None
    inverted = node.negated

    def match(row: tuple, args: tuple, run: Run) -> int | None:
        result = like(operand(row, args, run), pattern(row, args, run), escape(row, args, run))
        return None if result is None else int(result is not inverted)

    return match


def _membership(found: bool, missing: bool, inverted: bool) -> int | None:
    if found:
        return int(not inverted)
    return None if missing else int(inverted)


def _in_list(node: n.InList) -> Function:
    operand, items, inverted = compile_expression(node.operand), [*map(compile_expression, node.items)], node.negated

    def contains(row: tuple, args: tuple, run: Run) -> int | None:
        value = operand(row, args, run)
        results = [compare(value, item(row, args, run)) for item in items]
        return _membership(0 in results, None in results, inverted)

    return contains


def _case(node: n.Case) -> Function:
    branches = [(compile_expression(condition), compile_expression(result)) for condition, result in node.branches]
    otherwise = compile_expression(node.otherwise) if node.otherwise else lambda row, args, run: None
    if node.operand is None:
        def search(row: tuple, args: tuple, run: Run) -> Any:
            for condition, result in branches:
                if truth(condition(row, args, run)):
                    return result(row, args, run)
            return otherwise(row, args, run)

        return search
    operand = compile_expression(node.operand)

    def choose(row: tuple, args: tuple, run: Run) -> Any:
        value = operand(row, args, run)
        for candidate, result in branches:
            if compare(value, candidate(row, args, run)) == 0:
                return result(row, args, run)
        return otherwise(row, args, run)

    return choose


def _cast(node: n.Cast) -> Function:
    operand, kind = compile_expression(node.operand), node.kind
    return lambda row, args, run: cast(operand(row, args, run), kind)


def _call(node: n.Call) -> Function:
    function, arguments = FUNCTIONS[node.name], [*map(compile_expression, node.arguments)]

    def call(row: tuple, args: tuple, run: Run) -> Any:
        values = [argument(row, args, run) for argument in arguments]
        if function.strict and None in values:
            return None
        return function.call(*values)

    return call


def _nested(node: Nested) -> Function:
    arguments, plan = [*map(compile_expression, node.arguments)], node.plan
    result = {"scalar": _scalar, "exists": _exists, "in": _members}[node.form]

    def remembered(row: tuple, args: tuple, run: Run) -> Any:
        """The same arguments give the same result while the statement runs."""
        values = tuple([argument(row, args, run) for argument in arguments])
        key = (plan, values, tuple(map(type, values)))
        if key not in run.memo:
            run.memo[key] = result(plan.operator.rows(values, run))
        return run.memo[key]

    if node.form != "in":
        return remembered
    operand, inverted = compile_expression(node.operand), node.negated

    def contains(row: tuple, args: tuple, run: Run) -> int | None:
        value, members = operand(row, args, run), remembered(row, args, run)
        return _membership(value is not None and value in members, bool(members) and (value is None or None in members),
                           inverted)

    return contains


def _scalar(rows: Any) -> Any:
    first = next(rows, None)
    if next(rows, None) is not None:
        raise Cardinality("a subquery that is used as a value has more than one row")
    return None if first is None else first[0]


def _exists(rows: Any) -> int:
    return int(next(rows, None) is not None)


def _members(rows: Any) -> set:
    return {row[0] for row in rows}


_COMPILERS: dict[type, Callable[[Any], Function]] = {
    n.Literal: _literal, n.Parameter: _parameter, Slot: _slot, Argument: _argument, n.Unary: _unary,
    n.Binary: _binary, n.Is: _is, n.Between: _between, n.Like: _like, n.InList: _in_list, n.Case: _case,
    n.Cast: _cast, n.Call: _call, Nested: _nested,
}
