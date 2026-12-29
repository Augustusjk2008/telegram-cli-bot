"""Transactions: what they see, and what they have to take back."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, NamedTuple

from .catalog import Catalog

if TYPE_CHECKING:
    from .heap import Row


class Change(NamedTuple):
    undo: Callable[[], None]
    table: int | None = None  # None: no table is different afterwards.
    row: int | None = None


class Mark(NamedTuple):
    """A point to which a transaction can return."""

    changes: int
    record: int  # The last record of the log.
    catalog: Catalog


class Transaction:
    def __init__(self, number: int, snapshot: int, catalog: Catalog, serializable: bool = False) -> None:
        self.number = number
        self.snapshot = snapshot  # The last commit that it sees.
        self.commit: int | None = None  # Its own commit.
        self.command = 1  # Counts its statements.
        self.catalog = catalog
        self.base = catalog  # The schema at its beginning.
        self.serializable = serializable
        self.read: set[int] = set()  # The tables that its statements have read.
        self.changes: list[Change] = []
        self.targets: list[Row] = []  # The rows that it relies on as targets of references.
        self.savepoints: list[tuple[str, Mark]] = []

    def sees(self, other: Transaction) -> bool:
        return other is self or other.commit is not None and other.commit <= self.snapshot

    def mark(self, record: int) -> Mark:
        return Mark(len(self.changes), record, self.catalog)
