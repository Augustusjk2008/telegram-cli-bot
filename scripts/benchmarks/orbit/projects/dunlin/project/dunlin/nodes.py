"""The syntax tree. Nodes cannot be changed, and two equal expressions compare equal."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields, replace
from functools import lru_cache
from typing import Any


class Node:
    pass


class Expression(Node):
    """Has a value for every row."""


class Part(Node):
    """Belongs to an expression without being one."""


# Expressions


@dataclass(frozen=True)
class Literal(Expression):
    value: Any
    kind: str  # Python takes 1 and 1.0 for equal.


@dataclass(frozen=True)
class Parameter(Expression):
    index: int


@dataclass(frozen=True)
class Column(Expression):
    table: str | None
    name: str


@dataclass(frozen=True)
class Unary(Expression):
    operator: str  # - or NOT
    operand: Expression


@dataclass(frozen=True)
class Binary(Expression):
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class Is(Expression):
    left: Expression
    right: Expression
    negated: bool


@dataclass(frozen=True)
class Between(Expression):
    operand: Expression
    low: Expression
    high: Expression
    negated: bool


@dataclass(frozen=True)
class Like(Expression):
    operand: Expression
    pattern: Expression
    escape: Expression | None
    negated: bool


@dataclass(frozen=True)
class InList(Expression):
    operand: Expression
    items: tuple[Expression, ...]
    negated: bool


@dataclass(frozen=True)
class InQuery(Expression):
    operand: Expression
    query: Query
    negated: bool


@dataclass(frozen=True)
class Exists(Expression):
    query: Query


@dataclass(frozen=True)
class Scalar(Expression):
    query: Query


@dataclass(frozen=True)
class Case(Expression):
    operand: Expression | None
    branches: tuple[tuple[Expression, Expression], ...]
    otherwise: Expression | None


@dataclass(frozen=True)
class Cast(Expression):
    operand: Expression
    kind: str


@dataclass(frozen=True)
class Order(Part):
    expression: Expression
    descending: bool = False
    nulls_first: bool | None = None  # None: NULL is the smallest value


@dataclass(frozen=True)
class Frame(Part):
    """Rows from start to end, counted from the current one. None is the edge of the partition."""

    unit: str  # rows or range
    start: int | None
    end: int | None


@dataclass(frozen=True)
class Window(Part):
    partition: tuple[Expression, ...]
    order: tuple[Order, ...]
    frame: Frame


@dataclass(frozen=True)
class Call(Expression):
    name: str
    arguments: tuple[Expression, ...]
    star: bool = False
    distinct: bool = False
    filter: Expression | None = None
    window: Window | None = None


# Queries


@dataclass(frozen=True)
class Item(Node):
    expression: Expression
    alias: str | None


@dataclass(frozen=True)
class Star(Node):
    table: str | None


@dataclass(frozen=True)
class TableSource(Node):
    name: str
    alias: str


@dataclass(frozen=True)
class QuerySource(Node):
    query: Query
    alias: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class Join(Node):
    kind: str  # inner, left, right, full or cross
    left: Node
    right: Node
    condition: Expression | None


@dataclass(frozen=True)
class Select(Node):
    items: tuple[Node, ...]
    source: Node | None
    where: Expression | None
    group: tuple[Expression, ...]
    having: Expression | None
    distinct: bool


@dataclass(frozen=True)
class Values(Node):
    rows: tuple[tuple[Expression, ...], ...]


@dataclass(frozen=True)
class Compound(Node):
    operator: str  # union, union all, intersect or except
    left: Node
    right: Node


@dataclass(frozen=True)
class Common(Node):
    name: str
    columns: tuple[str, ...]
    query: Query


@dataclass(frozen=True)
class Query(Node):
    body: Node
    order: tuple[Order, ...] = ()
    limit: Expression | None = None
    offset: Expression | None = None
    commons: tuple[Common, ...] = ()
    recursive: bool = False


# Statements


@dataclass(frozen=True)
class OnConflict(Node):
    columns: tuple[str, ...]
    assignments: tuple[tuple[str, Expression], ...] | None  # None: do nothing
    where: Expression | None


@dataclass(frozen=True)
class Insert(Node):
    table: str
    columns: tuple[str, ...]
    source: Query | None  # None: DEFAULT VALUES
    conflict: OnConflict | None
    returning: tuple[Node, ...]


@dataclass(frozen=True)
class Update(Node):
    table: str
    alias: str
    assignments: tuple[tuple[str, Expression], ...]
    where: Expression | None
    returning: tuple[Node, ...]


@dataclass(frozen=True)
class Delete(Node):
    table: str
    alias: str
    where: Expression | None
    returning: tuple[Node, ...]


@dataclass(frozen=True)
class References(Node):
    columns: tuple[str, ...]
    table: str
    targets: tuple[str, ...]  # empty: the primary key
    on_delete: str
    on_update: str


@dataclass(frozen=True)
class ColumnDefinition(Node):
    name: str
    kind: str
    not_null: bool
    default: Expression | None


@dataclass(frozen=True)
class CreateTable(Node):
    name: str
    columns: tuple[ColumnDefinition, ...]
    primary: tuple[str, ...]
    uniques: tuple[tuple[str, ...], ...]
    checks: tuple[Expression, ...]
    references: tuple[References, ...]
    if_not_exists: bool


@dataclass(frozen=True)
class DropTable(Node):
    name: str
    if_exists: bool


@dataclass(frozen=True)
class CreateIndex(Node):
    name: str
    table: str
    columns: tuple[str, ...]
    unique: bool
    where: Expression | None
    if_not_exists: bool


@dataclass(frozen=True)
class DropIndex(Node):
    name: str
    if_exists: bool


@dataclass(frozen=True)
class AddColumn(Node):
    table: str
    column: ColumnDefinition


@dataclass(frozen=True)
class DropColumn(Node):
    table: str
    column: str


@dataclass(frozen=True)
class RenameColumn(Node):
    table: str
    column: str
    name: str


@dataclass(frozen=True)
class RenameTable(Node):
    table: str
    name: str


@dataclass(frozen=True)
class Begin(Node):
    serializable: bool


@dataclass(frozen=True)
class Commit(Node):
    pass


@dataclass(frozen=True)
class Rollback(Node):
    savepoint: str | None


@dataclass(frozen=True)
class Savepoint(Node):
    name: str


@dataclass(frozen=True)
class Release(Node):
    name: str


@dataclass(frozen=True)
class Checkpoint(Node):
    pass


@dataclass(frozen=True)
class Vacuum(Node):
    pass


@dataclass(frozen=True)
class Explain(Node):
    query: Query


# Walking through expressions


@lru_cache(maxsize=None)
def _names(kind: type) -> tuple[str, ...]:
    return tuple(field.name for field in fields(kind))


def _mapped(value: Any, function: Callable[[Expression], Expression]) -> Any:
    if isinstance(value, Expression):
        return function(value)
    if isinstance(value, Part):
        return rebuild(value, function)
    if isinstance(value, tuple):
        return tuple(_mapped(item, function) for item in value)
    return value


def rebuild(node: Any, function: Callable[[Expression], Expression]) -> Any:
    """The node with the function applied to the expressions directly below it. Subqueries stay as they are."""
    changes = {name: _mapped(getattr(node, name), function) for name in _names(type(node))}
    return replace(node, **changes) if changes else node


def _below(value: Any) -> Iterator[Expression]:
    if isinstance(value, Expression):
        yield from walk(value)
    elif isinstance(value, Part):
        for name in _names(type(value)):
            yield from _below(getattr(value, name))
    elif isinstance(value, tuple):
        for item in value:
            yield from _below(item)


def walk(node: Expression) -> Iterator[Expression]:
    """The expression and everything in it, without subqueries."""
    yield node
    for name in _names(type(node)):
        yield from _below(getattr(node, name))
