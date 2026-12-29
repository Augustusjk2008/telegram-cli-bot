"""A database: its schema, its rows, its log and the transactions that are open."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import storage
from .catalog import Catalog, IndexInfo, TableInfo, pack
from .errors import Closed, Conflict
from .heap import Index, TableData
from .log import Log
from .parser import parse
from .planner import Planner, compile_condition
from .transactions import Change, Mark, Transaction

if TYPE_CHECKING:
    from .session import Session

_CACHED = 256


class Database:
    def __init__(self, path: str | Path) -> None:
        self._folder = Path(path)
        self._folder.mkdir(parents=True, exist_ok=True)
        self._checkpoint = self._folder / "checkpoint"
        state, last, size = storage.recover(self._checkpoint, self._folder / "log")
        self.log = Log(self._folder / "log")
        self.log.last = last
        self.log.open(size)
        self.catalog, self.data = storage.load(state)
        self.next_transaction, self.next_object = state.transaction, state.object
        self.commits = 0
        self.active: set[Transaction] = set()
        self.schema_owner: Transaction | None = None  # The open transaction that has changed the schema.
        self._old: deque[tuple[int, Callable[[], None]]] = deque()  # What can go once nobody sees that commit's past.
        self._parsed: OrderedDict[str, tuple] = OrderedDict()
        self._planned: OrderedDict[tuple, Any] = OrderedDict()
        self._sessions: list[Session] = []
        self._closed = False
        for table in self.catalog.tables.values():
            for index in table.indexes:
                self.add_index(table, index)

    # Sessions

    def session(self) -> Session:
        from .session import Session

        self.check_open()
        session = Session(self)
        self._sessions.append(session)
        return session

    def check_open(self) -> None:
        if self._closed:
            raise Closed("the database is closed")

    def close(self) -> None:
        """Roll back what is open and close the files."""
        if self._closed:
            return
        for transaction in list(self.active):
            self.rollback(transaction)
        self.log.flush()
        self.log.close()
        self._closed = True

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # Statements

    def parse(self, sql: str) -> tuple:
        if sql not in self._parsed:
            self._parsed[sql] = parse(sql)
        return self._remembered(self._parsed, sql)

    def plan(self, sql: str, statement: Any, catalog: Catalog) -> tuple[Any, frozenset[int]]:
        """The plan and the tables that it reads. Both depend on the schema, not on the rows."""
        key = (sql, catalog.version)
        if key not in self._planned:
            planner = Planner(catalog)
            plan = planner.statement(statement)
            self._planned[key] = plan, frozenset(planner.tables)
        return self._remembered(self._planned, key)

    @staticmethod
    def _remembered(cache: OrderedDict, key: Any) -> Any:
        cache.move_to_end(key)
        if len(cache) > _CACHED:
            cache.popitem(last=False)
        return cache[key]

    # Transactions

    def begin(self, serializable: bool = False) -> Transaction:
        transaction = Transaction(self.next_transaction, self.commits, self.catalog, serializable)
        self.next_transaction += 1
        self.active.add(transaction)
        return transaction

    def mark(self, transaction: Transaction) -> Mark:
        return transaction.mark(self.log.last)

    def return_to(self, transaction: Transaction, mark: Mark) -> None:
        """Take back everything that the transaction has done since."""
        if len(transaction.changes) == mark.changes:
            return
        while len(transaction.changes) > mark.changes:
            transaction.changes.pop().undo()
        transaction.catalog = mark.catalog
        if self.schema_owner is transaction and transaction.catalog is transaction.base:
            self.schema_owner = None
        self.log.append(kind="undo", transaction=transaction.number, to=mark.record)

    def commit(self, transaction: Transaction) -> None:
        if transaction.serializable and transaction.changes:
            for key in transaction.read:
                if key not in self.catalog.tables or self.data[key].changed > transaction.snapshot:
                    self.rollback(transaction)
                    raise Conflict("a table that the transaction has read has been changed since")
        if transaction.changes:
            self.log.append(kind="commit", transaction=transaction.number)
            self.log.flush()
            self.commits += 1
            transaction.commit = self.commits
            for _, key, number in transaction.changes:
                if key is not None:
                    self.data[key].changed = self.commits
                if number is not None:
                    self._old.append((self.commits, lambda key=key, number=number: self._prune(key, number)))
            for row in transaction.targets:
                if transaction in row.referrers:
                    row.referred = self.commits
            if self.schema_owner is transaction:
                self._replace_catalog(transaction.catalog)
        self._end(transaction)

    def rollback(self, transaction: Transaction) -> None:
        if transaction.changes:
            while transaction.changes:
                transaction.changes.pop().undo()
            self.log.append(kind="abort", transaction=transaction.number)
        self._end(transaction)

    def _end(self, transaction: Transaction) -> None:
        for row in transaction.targets:
            row.referrers.discard(transaction)
        self.active.discard(transaction)
        if self.schema_owner is transaction:
            self.schema_owner = None
        self.vacuum()

    def horizon(self) -> int:
        """Every transaction sees at least the commits up to this one."""
        return min((transaction.snapshot for transaction in self.active), default=self.commits)

    def vacuum(self) -> None:
        horizon = self.horizon()
        while self._old and self._old[0][0] <= horizon:
            self._old.popleft()[1]()

    def _prune(self, key: int, number: int) -> None:
        if key in self.data:
            self.data[key].prune(number, self.horizon())

    # The schema

    def _replace_catalog(self, catalog: Catalog) -> None:
        for key, data in self.data.items():
            if key not in catalog.tables:
                self._old.append((self.commits, lambda key=key: self.data.pop(key, None)))
                continue
            kept = {index.id for index in catalog.tables[key].indexes}
            for index in data.indexes.keys() - kept:
                self._old.append((self.commits, lambda data=data, index=index: data.indexes.pop(index, None)))
        self.catalog = catalog

    def new_object(self) -> int:
        self.next_object += 1
        return self.next_object - 1

    def add_index(self, table: TableInfo, info: IndexInfo) -> None:
        holds = None if info.where is None else compile_condition(info.where, table)
        self.data[table.id].add_index(Index(info, table, holds))

    def change_schema(self, transaction: Transaction, catalog: Catalog, table: TableInfo, exists: bool = True) -> None:
        """Give the transaction a new schema, in which this table is different or no longer there."""
        others = [other for other in self.active if other is not transaction and other.changes]
        if others or self.schema_owner not in (None, transaction) or transaction.base is not self.catalog:
            raise Conflict("another transaction has made changes")
        self.schema_owner = transaction
        if exists:
            self.log.append(kind="table", transaction=transaction.number, table=pack(table))
        else:
            self.log.append(kind="drop", transaction=transaction.number, table=table.id)
        before = transaction.catalog
        transaction.changes.append(Change(lambda: setattr(transaction, "catalog", before)))
        transaction.catalog = catalog
        if table.id not in self.data:
            self.data[table.id] = TableData()
            transaction.changes.append(Change(lambda: self.data.pop(table.id)))
        transaction.changes.append(Change(lambda: None, table.id))
        known = self.data[table.id].indexes
        for index in table.indexes:
            if index.id not in known:
                transaction.changes.append(Change(lambda index=index: known.pop(index.id, None)))
                self.add_index(table, index)

    # Files

    def checkpoint(self) -> None:
        """Write everything that is committed into one file and shorten the log."""
        self.check_open()
        self.log.flush()
        storage.write_checkpoint(self._checkpoint, self)
        numbers = {transaction.number for transaction in self.active}
        self.log.shorten(lambda content: content["transaction"] in numbers)

    def dump(self) -> str:
        from .dump import dump

        self.check_open()
        return dump(self)

    def statistics(self) -> dict[str, int]:
        parts = [data.statistics() for data in self.data.values()]
        return {**{name: sum(part[name] for part in parts) for name in ("rows", "versions", "entries")},
                "log": self.log.size()}
