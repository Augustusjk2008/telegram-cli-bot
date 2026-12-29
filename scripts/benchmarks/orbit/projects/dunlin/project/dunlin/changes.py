"""INSERT, UPDATE and DELETE."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple

from . import nodes as n
from .binder import Level, Name, Scope, conjuncts, without_aggregates
from .catalog import Catalog, IndexInfo, TableInfo
from .errors import SyntaxProblem, UnknownName
from .expressions import Function, Run, compile_expression, compile_test
from .operators import Operator, TableScan
from .planner import table_names
from .tree import TOP
from .values import stored
from .writer import Writer

if TYPE_CHECKING:
    from .planner import Planner


class Changed(NamedTuple):
    count: int
    rows: list[tuple]  # What RETURNING wants.


@dataclass
class Returning:
    names: tuple[str, ...] = ()
    functions: list[Function] = field(default_factory=list)

    def row(self, values: tuple, run: Run) -> list[tuple]:
        return [tuple([function(values, (), run) for function in self.functions])] if self.functions else []


@dataclass
class InsertPlan:
    table: TableInfo
    slots: tuple[int, ...]  # Where the values go.
    source: Operator | None
    defaults: list[tuple[int, Function]]  # For the columns that are not given.
    target: list[IndexInfo] | None  # The indexes that ON CONFLICT means.
    assignments: list[tuple[int, Function]] | None
    where: Function | None
    returning: Returning

    def execute(self, run: Run) -> Changed:
        table, kinds = self.table, {column.slot: column for column in self.table.columns}
        given = [()] if self.source is None else list(self.source.rows((), run))
        writer = Writer(run.database, run.transaction)
        count, returned = 0, []
        for row in given:
            values: list[Any] = [None] * table.width
            for slot, value in [*((slot, function((), (), run)) for slot, function in self.defaults),
                                *zip(self.slots, row)]:
                values[slot] = stored(value, kinds[slot].kind, kinds[slot].name)
            other = None if self.target is None else self._other(tuple(values), run)
            if other is None:
                new = writer.insert(table, values)
            elif self.assignments is None:
                continue
            else:
                number, old = other
                both = old + tuple(values)
                if self.where is not None and not self.where(both, (), run):
                    continue
                new = assigned(table, old, [(slot, function(both, (), run)) for slot, function in self.assignments])
                writer.update(table, number, old, new)
            count += 1
            returned += self.returning.row(new, run)
        writer.finish()
        return Changed(count, returned)

    def _other(self, values: tuple, run: Run) -> tuple[int, tuple] | None:
        """The row that is in the way, also if this statement has just inserted it."""
        data = run.database.data[self.table.id]
        for info in self.target:
            key = data.indexes[info.id].key(values)
            if key is None or (0,) in key:
                continue
            for number, found in data.search(info.id, key, (*key, TOP), False, run.transaction, run.command + 1):
                return number, self.table.complete(found)
        return None


@dataclass
class UpdatePlan:
    scan: TableScan
    assignments: list[tuple[int, Function]]
    returning: Returning

    def execute(self, run: Run) -> Changed:
        table = self.scan.table
        changes = [
            (number, old, assigned(table, old, [(slot, function(old, (), run)) for slot, function in self.assignments]))
            for number, old in self.scan.entries((), run)
        ]
        writer = Writer(run.database, run.transaction)
        for number, old, new in changes:
            writer.update(table, number, old, new)
        returned = [row for _, _, new in changes for row in self.returning.row(new, run)]
        writer.finish()
        return Changed(len(changes), returned)


@dataclass
class DeletePlan:
    scan: TableScan
    returning: Returning

    def execute(self, run: Run) -> Changed:
        found = list(self.scan.entries((), run))
        returned = [row for _, old in found for row in self.returning.row(old, run)]
        writer = Writer(run.database, run.transaction)
        for number, old in found:
            writer.delete(self.scan.table, number, old)
        writer.finish()
        return Changed(len(found), returned)


def assigned(table: TableInfo, old: tuple, assignments: list[tuple[int, Any]]) -> tuple:
    kinds, values = {column.slot: column for column in table.columns}, list(old)
    for slot, value in assignments:
        values[slot] = stored(value, kinds[slot].kind, kinds[slot].name)
    return tuple(values)


def plan_change(planner: Planner, catalog: Catalog, node: Any) -> InsertPlan | UpdatePlan | DeletePlan:
    table = catalog.table(node.table)
    if isinstance(node, n.Insert):
        return _plan_insert(planner, table, node)
    planner.tables.add(table.id)
    scope = Scope(Level(None), table_names(table, node.alias))
    where = [] if node.where is None else conjuncts(without_aggregates(planner.bind(node.where, scope), "WHERE"))
    scan, returning = planner.scan(table, where), _returning(planner, scope, node.returning)
    if isinstance(node, n.Delete):
        return DeletePlan(scan, returning)
    return UpdatePlan(scan, _assignments(planner, table, scope, node.assignments), returning)


def _plan_insert(planner: Planner, table: TableInfo, node: n.Insert) -> InsertPlan:
    names = node.columns or tuple(column.name for column in table.columns)
    if len(set(names)) < len(names):
        raise SyntaxProblem("a column is named twice")
    slots = table.slots(names)
    source = None
    if node.source is None:
        slots = ()
    else:
        plan = planner.query(node.source, Level(None), {})
        source = plan.operator
        if len(plan.names) != len(slots):
            raise SyntaxProblem(f"{len(slots)} columns need {len(slots)} values, not {len(plan.names)}")
    defaults = [(column.slot, compile_expression(planner.bind(column.default, Scope(Level(None), []))))
                for column in table.columns if column.default is not None and column.slot not in slots]
    scope = Scope(Level(None), table_names(table, node.table))
    target = assignments = where = None
    if node.conflict is not None:
        planner.tables.add(table.id)
        target = _target(table, node.conflict.columns)
        excluded = [Name("excluded", name.column, qualified=True) for name in table_names(table, node.table)]
        both = Scope(Level(None), [*scope.names, *excluded])
        if node.conflict.assignments is not None:
            assignments = _assignments(planner, table, both, node.conflict.assignments)
        if node.conflict.where is not None:
            where = compile_test(without_aggregates(planner.bind(node.conflict.where, both), "WHERE"))
    return InsertPlan(table, slots, source, defaults, target, assignments, where,
                      _returning(planner, scope, node.returning))


def _target(table: TableInfo, columns: tuple[str, ...]) -> list[IndexInfo]:
    unique = [index for index in table.indexes if index.unique]
    if not columns:
        return unique
    wanted = sorted(table.slots(columns))
    found = [index for index in unique if index.where is None and sorted(index.slots) == wanted]
    if not found:
        raise UnknownName("ON CONFLICT needs the columns of a primary key or of a unique index")
    return found[:1]


def _assignments(planner: Planner, table: TableInfo, scope: Scope, given: tuple) -> list[tuple[int, Function]]:
    slots = table.slots(tuple(name for name, _ in given))
    if len(set(slots)) < len(slots):
        raise SyntaxProblem("a column is set twice")
    return [(slot, compile_expression(without_aggregates(planner.bind(expression, scope), "SET")))
            for slot, (_, expression) in zip(slots, given)]


def _returning(planner: Planner, scope: Scope, items: tuple[n.Node, ...]) -> Returning:
    if not items:
        return Returning()
    names, expressions = planner.outputs(items, scope)
    return Returning(names, [compile_expression(without_aggregates(expression, "RETURNING"))
                             for expression in expressions])
