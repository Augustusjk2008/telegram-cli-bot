"""CREATE, DROP and ALTER."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from . import nodes as n
from .binder import Level, Scope
from .catalog import (
    Catalog, ColumnInfo, IndexInfo, ReferenceInfo, TableInfo, column_names, renamed, unqualified,
)
from .errors import Dependent, NameTaken, NotNullViolation, SyntaxProblem, UniqueViolation, UnknownName
from .expressions import Run, compile_expression
from .planner import Planner, compile_condition
from .values import stored

if TYPE_CHECKING:
    from .database import Database
    from .transactions import Transaction


class SchemaChange:
    """One statement that changes the schema."""

    def __init__(self, database: Database, transaction: Transaction) -> None:
        self._database = database
        self._transaction = transaction

    @property
    def _catalog(self) -> Catalog:
        return self._transaction.catalog

    def execute(self, node: n.Node) -> None:
        change = {n.CreateTable: self._create_table, n.DropTable: self._drop_table, n.RenameTable: self._rename_table,
                  n.AddColumn: self._add_column, n.DropColumn: self._drop_column, n.RenameColumn: self._rename_column,
                  n.CreateIndex: self._create_index, n.DropIndex: self._drop_index}[type(node)]
        change(node)

    def _change(self, table: TableInfo) -> None:
        self._database.change_schema(self._transaction, self._catalog.with_table(table), table)

    # Tables

    def _create_table(self, node: n.CreateTable) -> None:
        if self._catalog.has(node.name):
            if node.if_not_exists:
                return
            raise NameTaken(f"there is already a table {node.name}")
        names = [column.name for column in node.columns]
        if len(set(names)) < len(names):
            raise NameTaken("two columns have the same name")
        columns = tuple(ColumnInfo(column.name, column.kind, slot, column.not_null or column.name in node.primary,
                                   self._default(column)) for slot, column in enumerate(node.columns))
        table = TableInfo(self._database.new_object(), node.name, len(columns), columns)
        keys = [("primary", node.primary)] if node.primary else []
        indexes: list[IndexInfo] = []
        for constraint, key in [*keys, *(("unique", unique) for unique in node.uniques)]:
            slots = table.slots(key)
            if len(set(slots)) < len(slots):
                raise SyntaxProblem("a column is named twice in a key")
            if all(index.slots != slots for index in indexes):
                name = f"{node.name}_{'_'.join(key)}_{constraint}"
                indexes.append(IndexInfo(self._database.new_object(), name, slots, True, constraint=constraint))
        checks = tuple(unqualified(check, node.name) for check in node.checks)
        for check in checks:
            compile_condition(check, table)
        table = replace(table, indexes=tuple(indexes), checks=checks)
        table = replace(table, references=tuple(self._reference(table, item) for item in node.references))
        self._change(table)

    def _default(self, column: n.ColumnDefinition) -> n.Expression | None:
        if column.default is not None:
            self._value(column)
        return column.default

    def _value(self, column: n.ColumnDefinition) -> Any:
        """The default value as the column holds it."""
        if column.default is None:
            return None
        bound = Planner(self._catalog).bind(column.default, Scope(Level(None), []))
        run = Run(self._database, self._transaction, (), self._transaction.command)
        return stored(compile_expression(bound)((), (), run), column.kind, column.name)

    def _reference(self, table: TableInfo, item: n.References) -> ReferenceInfo:
        parent = table if item.table == table.name else self._catalog.table(item.table)
        keys = [index for index in parent.indexes if index.unique and index.where is None]
        if item.targets:
            wanted = parent.slots(item.targets)
            key = next((index for index in keys if sorted(index.slots) == sorted(wanted)), None)
        else:
            key = next((index for index in keys if index.constraint == "primary"), None)
            wanted = key.slots if key else ()
        if key is None or len(item.columns) != len(wanted):
            raise UnknownName(f"table {parent.name} has no key like this")
        pairs = dict(zip(wanted, table.slots(item.columns)))
        return ReferenceInfo(tuple(pairs[slot] for slot in key.slots), parent.id, key.slots, item.on_delete,
                             item.on_update)

    def _drop_table(self, node: n.DropTable) -> None:
        if node.if_exists and not self._catalog.has(node.name):
            return
        table = self._catalog.table(node.name)
        self._database.change_schema(self._transaction, self._catalog.without_table(table), table, exists=False)

    def _rename_table(self, node: n.RenameTable) -> None:
        self._change(replace(self._catalog.table(node.table), name=node.name))

    # Columns

    def _add_column(self, node: n.AddColumn) -> None:
        table, column = self._catalog.table(node.table), node.column
        if any(other.name == column.name for other in table.columns):
            raise NameTaken(f"table {table.name} already has a column {column.name}")
        filler = self._value(column)
        if column.not_null and filler is None and self._rows(table):
            raise NotNullViolation(f"the rows of {table.name} need a value for {column.name}")
        info = ColumnInfo(column.name, column.kind, table.width, column.not_null, column.default, filler)
        self._change(replace(table, width=table.width + 1, columns=(*table.columns, info)))

    def _rows(self, table: TableInfo) -> bool:
        data = self._database.data[table.id]
        return any(True for _ in data.scan(self._transaction, self._transaction.command))

    def _drop_column(self, node: n.DropColumn) -> None:
        table = self._catalog.table(node.table)
        column = table.column(node.column)
        used = any(column.slot in index.slots or column.name in column_names(index.where) for index in table.indexes) \
            or any(column.name in column_names(check) for check in table.checks) \
            or any(column.slot in reference.slots for reference in table.references) \
            or any(column.slot in reference.targets for _, reference in self._catalog.references_to(table))
        if used:
            raise Dependent(f"column {column.name} is used by a key, an index, a CHECK or a reference")
        if len(table.columns) == 1:
            raise Dependent("a table needs a column")
        self._change(replace(table, columns=tuple(other for other in table.columns if other is not column)))

    def _rename_column(self, node: n.RenameColumn) -> None:
        table = self._catalog.table(node.table)
        column = table.column(node.column)
        if any(other.name == node.name for other in table.columns if other is not column):
            raise NameTaken(f"table {table.name} already has a column {node.name}")

        def changed(expression: n.Expression | None) -> n.Expression | None:
            return None if expression is None else renamed(expression, column.name, node.name)

        self._change(replace(
            table,
            columns=tuple(replace(other, name=node.name) if other is column else other for other in table.columns),
            indexes=tuple(replace(index, where=changed(index.where)) for index in table.indexes),
            checks=tuple(changed(check) for check in table.checks)))

    # Indexes

    def _create_index(self, node: n.CreateIndex) -> None:
        if self._catalog.has_index(node.name):
            if node.if_not_exists:
                return
            raise NameTaken(f"there is already an index {node.name}")
        table = self._catalog.table(node.table)
        slots = table.slots(node.columns)
        if len(set(slots)) < len(slots):
            raise SyntaxProblem("a column is named twice in an index")
        where = None if node.where is None else unqualified(node.where, table.name)
        if where is not None:
            compile_condition(where, table)
        info = IndexInfo(self._database.new_object(), node.name, slots, node.unique, where)
        self._change(replace(table, indexes=(*table.indexes, info)))
        if node.unique:
            self._check_unique(table, info)

    def _check_unique(self, table: TableInfo, info: IndexInfo) -> None:
        transaction, last = self._transaction, None
        rows = self._database.data[table.id].search(info.id, (), None, False, transaction, transaction.command)
        index = self._database.data[table.id].indexes[info.id]
        for _, values in rows:
            key = index.key(values)
            if key == last and (0,) not in key:
                raise UniqueViolation(f"the rows of {table.name} are not unique in {', '.join(table.names(info.slots))}")
            last = key

    def _drop_index(self, node: n.DropIndex) -> None:
        if node.if_exists and not self._catalog.has_index(node.name):
            return
        table, info = self._catalog.index(node.name)
        needed = any(reference.targets == info.slots for _, reference in self._catalog.references_to(table))
        if needed and info.unique:
            raise Dependent(f"index {node.name} is needed by a reference")
        self._change(replace(table, indexes=tuple(index for index in table.indexes if index is not info)))
