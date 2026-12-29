"""The rows of a table and its indexes, in memory.

A row is a list of versions, the newest one last. Which of them a transaction sees depends on who has written it. An
index has an entry for every key that some version of a row has, so whoever finds a row through an index has to look
whether the version it sees really has this key.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

from .catalog import IndexInfo, TableInfo
from .tree import Tree
from .values import sort_key

if TYPE_CHECKING:
    from .transactions import Transaction


class Version:
    __slots__ = ("command", "values", "writer")

    def __init__(self, values: tuple | None, writer: Transaction, command: int) -> None:
        self.values = values  # None: the row has been deleted.
        self.writer = writer
        self.command = command


class Row:
    __slots__ = ("referrers", "referred", "versions")

    def __init__(self) -> None:
        self.versions: list[Version] = []
        self.referrers: set[Transaction] = set()  # Open transactions that rely on the row as the target of a reference.
        self.referred = 0  # The last commit of such a transaction.

    def possible(self) -> list[Version]:
        """Every version that can turn out to be the valid one, depending on how the open transactions end."""
        found = []
        for version in reversed(self.versions):
            found.append(version)
            if version.writer.commit is not None:
                break
        return found

    def seen(self, transaction: Transaction, command: int) -> tuple | None:
        """What the transaction sees, of its own changes only those before the command."""
        for version in reversed(self.versions):
            if version.writer is transaction:
                if version.command < command:
                    return version.values
            elif transaction.sees(version.writer):
                return version.values
        return None


class Index:
    def __init__(self, info: IndexInfo, table: TableInfo, holds: Callable[[tuple], bool] | None) -> None:
        self.info = info
        self.tree = Tree()
        self._fillers = table.fillers
        self._holds = holds  # The condition of a partial index.

    def key(self, values: tuple | None) -> tuple | None:
        """The key of a row, or None if the index does not contain it."""
        if values is None:
            return None
        if len(values) < len(self._fillers):
            values = values + self._fillers[len(values):]
        if self._holds is not None and not self._holds(values):
            return None
        return tuple([sort_key(values[slot]) for slot in self.info.slots])


class TableData:
    def __init__(self) -> None:
        self.rows: dict[int, Row] = {}
        self.indexes: dict[int, Index] = {}
        self.next_row = 1
        self.next_number = 1  # For an INTEGER PRIMARY KEY.
        self.changed = 0  # The last commit that has changed the table.

    def add_index(self, index: Index) -> None:
        for number, row in self.rows.items():
            for version in row.versions:
                key = index.key(version.values)
                if key is not None:
                    index.tree.add(key, number)
        self.indexes[index.info.id] = index

    def write(self, number: int, values: tuple | None, writer: Transaction, command: int) -> None:
        row = self.rows.get(number)
        if row is None:
            row = self.rows[number] = Row()
            self.next_row = max(self.next_row, number + 1)
        row.versions.append(Version(values, writer, command))
        for index in self.indexes.values():
            key = index.key(values)
            if key is not None:
                index.tree.add(key, number)

    def undo(self, number: int) -> None:
        """Take back the newest version of a row."""
        row = self.rows[number]
        version = row.versions.pop()
        self._forget(number, row, version)

    def prune(self, number: int, horizon: int) -> None:
        """Remove the versions that nobody can see who sees everything up to this commit."""
        row = self.rows.get(number)
        if row is None:
            return
        kept = next((position for position in range(len(row.versions) - 1, -1, -1)
                     if row.versions[position].writer.commit is not None
                     and row.versions[position].writer.commit <= horizon), 0)
        old, row.versions = row.versions[:kept], row.versions[kept:]
        if len(row.versions) == 1 and row.versions[0].values is None and row.versions[0].writer.commit is not None \
                and row.versions[0].writer.commit <= horizon:
            old, row.versions = [*old, *row.versions], []
        for version in old:
            self._forget(number, row, version)

    def _forget(self, number: int, row: Row, version: Version) -> None:
        for index in self.indexes.values():
            key = index.key(version.values)
            if key is not None and all(index.key(other.values) != key for other in row.versions):
                index.tree.remove(key, number)
        if not row.versions:
            self.rows.pop(number, None)

    def scan(self, transaction: Transaction, command: int) -> Iterator[tuple[int, tuple]]:
        for number, row in list(self.rows.items()):
            values = row.seen(transaction, command)
            if values is not None:
                yield number, values

    def search(self, index: int, low: tuple, high: tuple | None, reverse: bool, transaction: Transaction,
               command: int) -> Iterator[tuple[int, tuple]]:
        """The rows with a key from low up to high, in the order of the index."""
        chosen = self.indexes[index]
        for key, number in chosen.tree.scan(low, high, reverse):
            values = self.rows[number].seen(transaction, command)
            if values is not None and chosen.key(values) == key:
                yield number, values

    def statistics(self) -> dict[str, Any]:
        return {"rows": sum(row.versions[-1].values is not None for row in self.rows.values()),
                "versions": sum(len(row.versions) for row in self.rows.values()),
                "entries": sum(len(index.tree) for index in self.indexes.values())}
