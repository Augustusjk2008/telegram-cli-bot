"""What a transaction knows about tables. Nothing in here is ever changed: a new schema is a new catalog.

A row is stored as a tuple with one value for each slot. A column keeps its slot as long as it exists, and no other
column gets it afterwards.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from . import nodes as n
from . import render
from .errors import Dependent, NameTaken, UnknownName
from .parser import parse_expression
from .values import INTEGER


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    kind: str
    slot: int
    not_null: bool = False
    default: n.Expression | None = None
    filler: Any = None  # The value in rows that are older than the column.


@dataclass(frozen=True)
class IndexInfo:
    id: int
    name: str
    slots: tuple[int, ...]
    unique: bool
    where: n.Expression | None = None
    constraint: str | None = None  # "primary" or "unique", if it belongs to one


@dataclass(frozen=True)
class ReferenceInfo:
    slots: tuple[int, ...]
    table: int
    targets: tuple[int, ...]
    on_delete: str
    on_update: str


@dataclass(frozen=True)
class TableInfo:
    id: int
    name: str
    width: int  # The number of slots.
    columns: tuple[ColumnInfo, ...]
    indexes: tuple[IndexInfo, ...] = ()
    checks: tuple[n.Expression, ...] = ()
    references: tuple[ReferenceInfo, ...] = ()

    @cached_property
    def fillers(self) -> tuple:
        values = [None] * self.width
        for column in self.columns:
            values[column.slot] = column.filler
        return tuple(values)

    @cached_property
    def number_slot(self) -> int | None:
        """The slot of an INTEGER PRIMARY KEY, which gets a number by itself."""
        for index in self.indexes:
            if index.constraint == "primary" and len(index.slots) == 1:
                column = next(column for column in self.columns if column.slot == index.slots[0])
                return column.slot if column.kind == INTEGER else None
        return None

    def column(self, name: str) -> ColumnInfo:
        for column in self.columns:
            if column.name == name:
                return column
        raise UnknownName(f"table {self.name} has no column {name}")

    def slots(self, names: tuple[str, ...]) -> tuple[int, ...]:
        return tuple(self.column(name).slot for name in names)

    def names(self, slots: tuple[int, ...]) -> tuple[str, ...]:
        known = {column.slot: column.name for column in self.columns}
        return tuple(known[slot] for slot in slots)

    def complete(self, values: tuple) -> tuple:
        """A stored row with exactly the slots of this table."""
        if len(values) == self.width:
            return values
        return values[:self.width] + self.fillers[len(values):]


class Catalog:
    _versions = itertools.count(1)

    def __init__(self, tables: dict[int, TableInfo]) -> None:
        self.tables = tables
        self.version = next(self._versions)
        self._names = {table.name: table for table in tables.values()}
        self._indexes = {index.name: (table, index) for table in tables.values() for index in table.indexes
                         if index.constraint is None}

    def table(self, name: str) -> TableInfo:
        if name not in self._names:
            raise UnknownName(f"there is no table {name}")
        return self._names[name]

    def has(self, name: str) -> bool:
        return name in self._names

    def index(self, name: str) -> tuple[TableInfo, IndexInfo]:
        """An index that has been created as one."""
        if name not in self._indexes:
            raise UnknownName(f"there is no index {name}")
        return self._indexes[name]

    def has_index(self, name: str) -> bool:
        return name in self._indexes

    def with_table(self, table: TableInfo) -> Catalog:
        other = self._names.get(table.name)
        if other is not None and other.id != table.id:
            raise NameTaken(f"there is already a table {table.name}")
        return Catalog({**self.tables, table.id: table})

    def without_table(self, table: TableInfo) -> Catalog:
        for other, _ in self.references_to(table):
            if other.id != table.id:
                raise Dependent(f"table {other.name} references {table.name}")
        return Catalog({key: value for key, value in self.tables.items() if key != table.id})

    def references_to(self, table: TableInfo) -> list[tuple[TableInfo, ReferenceInfo]]:
        return [(other, reference) for other in self.tables.values() for reference in other.references
                if reference.table == table.id]


def renamed(node: n.Expression, old: str, new: str) -> n.Expression:
    """The expression after a column got a new name."""
    if isinstance(node, n.Column):
        return replace(node, name=new) if node.name == old else node
    return n.rebuild(node, lambda child: renamed(child, old, new))


def unqualified(node: n.Expression, table: str) -> n.Expression:
    """The expression without the name of its own table, which can change."""
    if isinstance(node, n.Column):
        return replace(node, table=None) if node.table == table else node
    return n.rebuild(node, lambda child: unqualified(child, table))


def column_names(node: n.Expression | None) -> set[str]:
    return set() if node is None else {part.name for part in n.walk(node) if isinstance(part, n.Column)}


# How a table is written into the log and the checkpoint


def _to_text(node: n.Expression | None) -> str | None:
    return None if node is None else render.expression(node)


def _to_node(text: str | None) -> n.Expression | None:
    return None if text is None else parse_expression(text)


def pack(table: TableInfo) -> dict[str, Any]:
    return {
        "id": table.id, "name": table.name, "width": table.width,
        "columns": [[column.name, column.kind, column.slot, column.not_null, _to_text(column.default), column.filler]
                    for column in table.columns],
        "indexes": [[index.id, index.name, index.slots, index.unique, _to_text(index.where), index.constraint]
                    for index in table.indexes],
        "checks": [_to_text(check) for check in table.checks],
        "references": [[item.slots, item.table, item.targets, item.on_delete, item.on_update]
                       for item in table.references],
    }


def unpack(data: dict[str, Any]) -> TableInfo:
    return TableInfo(
        id=data["id"], name=data["name"], width=data["width"],
        columns=tuple(ColumnInfo(name, kind, slot, not_null, _to_node(default), filler)
                      for name, kind, slot, not_null, default, filler in data["columns"]),
        indexes=tuple(IndexInfo(key, name, tuple(slots), unique, _to_node(where), constraint)
                      for key, name, slots, unique, where, constraint in data["indexes"]),
        checks=tuple(_to_node(check) for check in data["checks"]),
        references=tuple(ReferenceInfo(tuple(slots), table, tuple(targets), on_delete, on_update)
                         for slots, table, targets, on_delete, on_update in data["references"]),
    )
