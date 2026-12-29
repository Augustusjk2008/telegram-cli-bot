"""The changes of one statement. Constraints are checked when all of them are made."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, NamedTuple

from .catalog import ReferenceInfo, TableInfo
from .errors import CheckViolation, Conflict, ForeignKeyViolation, NotNullViolation, Overflow, UniqueViolation
from .heap import Row
from .planner import compile_condition
from .transactions import Change, Transaction
from .tree import TOP
from .values import LARGEST, sort_key

if TYPE_CHECKING:
    from .database import Database


class Step(NamedTuple):
    """A row that was there before, and what has become of it. None: it is gone."""

    table: TableInfo
    row: int
    old: tuple
    new: tuple | None


def _part(values: tuple, slots: tuple[int, ...]) -> tuple:
    return tuple([values[slot] for slot in slots])


class Writer:
    def __init__(self, database: Database, transaction: Transaction) -> None:
        self._database = database
        self._transaction = transaction
        self._steps: list[Step] = []
        self._before: dict[tuple[int, int], tuple | None] = {}  # The written rows as they were before the statement.
        self._abandoned: list[tuple[TableInfo, TableInfo, ReferenceInfo, set[tuple]]] = []
        self._checks: dict[int, list[Callable]] = {}
        self._referenced: dict[int, list[tuple[TableInfo, ReferenceInfo]]] = {}
        if database.schema_owner not in (None, transaction) or transaction.base is not database.catalog:
            raise Conflict("another transaction has changed the schema")

    # Changes

    def insert(self, table: TableInfo, values: list) -> tuple:
        data = self._database.data[table.id]
        slot = table.number_slot
        if slot is not None and values[slot] is None:
            if data.next_number > LARGEST:
                raise Overflow(f"table {table.name} has no numbers left")
            values[slot] = data.next_number
        row = tuple(values)
        number = data.next_row
        data.next_row += 1
        self._before[table.id, number] = None
        self._write(table, number, row)
        return row

    def update(self, table: TableInfo, number: int, old: tuple, new: tuple) -> None:
        self._note(table, number, old, new)
        self._write(table, number, new)

    def delete(self, table: TableInfo, number: int, old: tuple) -> None:
        self._note(table, number, old, None)
        self._write(table, number, None)

    def _note(self, table: TableInfo, number: int, old: tuple, new: tuple | None) -> None:
        if self._before.setdefault((table.id, number), old) is not None:  # Nothing refers to a new row yet.
            self._steps.append(Step(table, number, old, new))

    def _write(self, table: TableInfo, number: int, values: tuple | None) -> None:
        transaction, data = self._transaction, self._database.data[table.id]
        row = data.rows.get(number)
        if row is not None:
            if not transaction.sees(row.versions[-1].writer):
                raise Conflict(f"another transaction has changed the row of table {table.name}")
            if self._is_target(table, row, values) and self._is_relied_on(row):
                raise Conflict(f"another transaction references the row of table {table.name}")
        slot = table.number_slot
        if slot is not None and values is not None and values[slot] is not None:
            data.next_number = max(data.next_number, values[slot] + 1)
        self._database.log.append(kind="row", transaction=transaction.number, table=table.id, row=number,
                                  values=values)
        data.write(number, values, transaction, transaction.command)
        transaction.changes.append(Change(lambda: data.undo(number), table.id, number))

    def _is_target(self, table: TableInfo, row: Row, values: tuple | None) -> bool:
        """Whether the change takes away a key that another row may reference."""
        references = self._references_to(table)
        if not references or values is None:
            return bool(references)
        old = table.complete(row.versions[-1].values)
        return any(_part(old, reference.targets) != _part(values, reference.targets) for _, reference in references)

    def _references_to(self, table: TableInfo) -> list[tuple[TableInfo, ReferenceInfo]]:
        if table.id not in self._referenced:
            self._referenced[table.id] = self._transaction.catalog.references_to(table)
        return self._referenced[table.id]

    def _is_relied_on(self, row: Row) -> bool:
        return bool(row.referrers - {self._transaction}) or row.referred > self._transaction.snapshot

    # The end of the statement

    def finish(self) -> None:
        while self._steps:
            steps, self._steps = self._steps, []
            self._follow(steps)
        for (key, number), _ in self._before.items():
            table = self._transaction.catalog.tables[key]
            values = self._now(table, number)
            if values is not None:
                self._check_row(table, values)
                self._check_unique(table, number, values)
        self._check_references()

    def _now(self, table: TableInfo, number: int) -> tuple | None:
        """The row as the statement has left it so far."""
        row = self._database.data[table.id].rows.get(number)
        values = None if row is None else row.seen(self._transaction, self._transaction.command + 1)
        return None if values is None else table.complete(values)

    def _follow(self, steps: list[Step]) -> None:
        """Do what the references want for the rows that point to these."""
        by_table: dict[int, dict[int, Step]] = {}
        for step in steps:
            rows = by_table.setdefault(step.table.id, {})
            # What counts for a row that has changed more than once is its first and its last key.
            rows[step.row] = rows.get(step.row, step)._replace(new=step.new)
        for rows in by_table.values():
            parent = next(iter(rows.values())).table
            for child, reference in self._references_to(parent):
                moved: dict[tuple, tuple | None] = {}
                abandoned = set()
                for _, _, old, new in rows.values():
                    key = _part(old, reference.targets)
                    if new is not None and _part(new, reference.targets) == key or None in key:
                        continue
                    action = reference.on_delete if new is None else reference.on_update
                    if action == "no action":
                        abandoned.add(key)
                    elif action == "set null":
                        moved[key] = (None,) * len(key)
                    else:
                        moved[key] = None if new is None else _part(new, reference.targets)
                if abandoned:
                    self._abandoned.append((child, parent, reference, abandoned))
                if moved:
                    self._move(child, reference, moved)

    def _move(self, child: TableInfo, reference: ReferenceInfo, moved: dict[tuple, tuple | None]) -> None:
        for number, values in list(self._rows_with(child, reference.slots, moved)):
            before = self._before.get((child.id, number))
            if before is not None and _part(before, reference.slots) != _part(values, reference.slots):
                continue  # The statement itself has given it a new reference.
            key = moved[_part(values, reference.slots)]
            if key is None:
                self.delete(child, number, values)
            else:
                new = list(values)
                for slot, value in zip(reference.slots, key):
                    new[slot] = value
                self.update(child, number, values, tuple(new))

    def _rows_with(self, table: TableInfo, slots: tuple[int, ...], keys: Iterable[tuple]) -> Iterable[tuple[int, tuple]]:
        """The rows, as they are now, that have one of these keys."""
        data, transaction, command = self._database.data[table.id], self._transaction, self._transaction.command + 1
        index = next((index for index in table.indexes if index.slots[:len(slots)] == slots and index.where is None),
                     None)
        if index is None:
            for number, values in data.scan(transaction, command):
                values = table.complete(values)
                if _part(values, slots) in keys:
                    yield number, values
            return
        for key in keys:
            low = tuple(map(sort_key, key))
            for number, values in data.search(index.id, low, (*low, TOP), False, transaction, command):
                yield number, table.complete(values)

    # Constraints

    def _check_row(self, table: TableInfo, values: tuple) -> None:
        for column in table.columns:
            if column.not_null and values[column.slot] is None:
                raise NotNullViolation(f"column {table.name}.{column.name} cannot be NULL")
        for holds in self._conditions(table):
            if holds(values) is False:  # NULL is fine.
                raise CheckViolation(f"a CHECK of table {table.name} does not hold")

    def _conditions(self, table: TableInfo) -> list[Callable]:
        if table.id not in self._checks:
            self._checks[table.id] = [compile_condition(check, table) for check in table.checks]
        return self._checks[table.id]

    def _check_unique(self, table: TableInfo, number: int, values: tuple) -> None:
        data, transaction = self._database.data[table.id], self._transaction
        for info in table.indexes:
            if not info.unique:
                continue
            index = data.indexes[info.id]
            key = index.key(values)
            if key is None or (0,) in key:
                continue
            others = [data.rows[other] for _, other in index.tree.scan(key, (*key, TOP)) if other != number]
            if any(index.key(row.seen(transaction, transaction.command + 1)) == key for row in others):
                raise UniqueViolation(f"{', '.join(table.names(info.slots))} of table {table.name} must be unique")
            if any(not transaction.sees(version.writer) and index.key(version.values) == key
                   for row in others for version in row.possible()):
                raise Conflict(f"another transaction has used the key for table {table.name}")

    def _check_references(self) -> None:
        catalog = self._transaction.catalog
        for (key, number), before in self._before.items():
            table = catalog.tables[key]
            values = self._now(table, number) if table.references else None
            if values is None:
                continue
            for reference in table.references:
                wanted = _part(values, reference.slots)
                if None in wanted or before is not None and _part(before, reference.slots) == wanted:
                    continue
                self._rely_on(table, catalog.tables[reference.table], reference, wanted)
        for child, parent, reference, keys in self._abandoned:
            missing = {key for key in keys if self._target(parent, reference, key) is None}
            for _ in self._rows_with(child, reference.slots, missing) if missing else ():
                raise ForeignKeyViolation(f"table {child.name} still references the row of table {parent.name}")

    def _target(self, parent: TableInfo, reference: ReferenceInfo, key: tuple) -> Row | None:
        """The row to which a reference with this key points."""
        data = self._database.data[parent.id]
        index = data.indexes[next(index.id for index in parent.indexes
                                  if index.unique and index.where is None and index.slots == reference.targets)]
        wanted = tuple(map(sort_key, key))
        for _, number in index.tree.scan(wanted, (*wanted, TOP)):
            row = data.rows[number]
            if index.key(row.seen(self._transaction, self._transaction.command + 1)) == wanted:
                return row
        return None

    def _rely_on(self, child: TableInfo, parent: TableInfo, reference: ReferenceInfo, key: tuple) -> None:
        row, transaction = self._target(parent, reference, key), self._transaction
        if row is None:
            raise ForeignKeyViolation(f"table {parent.name} has no row that table {child.name} could reference")
        if any(not transaction.sees(version.writer) and (
                version.values is None or _part(parent.complete(version.values), reference.targets) != key)
               for version in row.possible()):
            raise Conflict(f"another transaction has changed the row of table {parent.name}")
        if transaction not in row.referrers:
            row.referrers.add(transaction)
            transaction.targets.append(row)
            transaction.changes.append(Change(lambda: row.referrers.discard(transaction)))
