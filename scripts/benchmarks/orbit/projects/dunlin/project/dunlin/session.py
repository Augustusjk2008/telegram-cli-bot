"""Sessions execute statements, one after another."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import nodes as n
from .binder import Level
from .errors import Closed, SyntaxProblem, TransactionProblem
from .expressions import Plan, Run
from .lexer import statements
from .planner import Planner
from .schema import SchemaChange
from .transactions import Transaction
from .values import adopted

if TYPE_CHECKING:
    from .database import Database


@dataclass(frozen=True)
class Result:
    columns: tuple[str, ...] = ()
    rows: tuple[tuple, ...] | list[tuple] = ()
    count: int = 0  # The number of rows that the statement has changed.


class Session:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._transaction: Transaction | None = None  # Between BEGIN and COMMIT or ROLLBACK.
        self._closed = False

    @property
    def in_transaction(self) -> bool:
        return self._transaction is not None

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> Result:
        """Execute one statement. If it fails, it has changed nothing, and the transaction goes on."""
        self._database.check_open()
        if self._closed:
            raise Closed("the session is closed")
        statement, wanted = self._database.parse(sql)
        if len(parameters) != wanted:
            raise SyntaxProblem(f"the statement has {wanted} parameters, not {len(parameters)}")
        if isinstance(statement, (n.Begin, n.Commit, n.Rollback, n.Savepoint, n.Release)):
            self._control(statement)
            return Result()
        if isinstance(statement, n.Checkpoint):
            self._database.checkpoint()
            return Result()
        if isinstance(statement, n.Vacuum):
            self._database.vacuum()
            return Result()
        transaction = self._transaction or self._database.begin()
        mark = self._database.mark(transaction)
        transaction.command += 1
        try:
            result = self._run(transaction, sql, statement, tuple(map(adopted, parameters)))
        except BaseException:
            if self._transaction is None:
                self._database.rollback(transaction)
            else:
                self._database.return_to(transaction, mark)
            raise
        if self._transaction is None:
            self._database.commit(transaction)
        return result

    def script(self, sql: str) -> list[Result]:
        """Execute statements that are separated by semicolons, up to the first one that fails."""
        return [self.execute(statement) for statement in statements(sql)]

    def _run(self, transaction: Transaction, sql: str, statement: n.Node, parameters: tuple) -> Result:
        run = Run(self._database, transaction, parameters, transaction.command)
        if isinstance(statement, n.Explain):
            plan = Planner(transaction.catalog).query(statement.query, Level(None), {})
            return Result(("plan",), [(line,) for line in plan.operator.describe()])
        if not isinstance(statement, (n.Query, n.Insert, n.Update, n.Delete)):
            SchemaChange(self._database, transaction).execute(statement)
            return Result()
        plan, tables = self._database.plan(sql, statement, transaction.catalog)
        transaction.read |= tables
        if isinstance(plan, Plan):
            return Result(plan.names, list(plan.operator.rows((), run)))
        changed = plan.execute(run)
        return Result(plan.returning.names, changed.rows, changed.count)

    # Transactions

    def _control(self, statement: n.Node) -> None:
        if isinstance(statement, n.Begin):
            if self._transaction is not None:
                raise TransactionProblem("there is already a transaction")
            self._transaction = self._database.begin(statement.serializable)
            return
        transaction = self._transaction
        if transaction is None:
            raise TransactionProblem("there is no transaction")
        if isinstance(statement, n.Commit):
            self._transaction = None
            self._database.commit(transaction)
        elif isinstance(statement, n.Savepoint):
            transaction.savepoints.append((statement.name, self._database.mark(transaction)))
        elif isinstance(statement, n.Release):
            del transaction.savepoints[self._savepoint(transaction, statement.name):]
        elif statement.savepoint is None:
            self._transaction = None
            self._database.rollback(transaction)
        else:
            # The savepoint itself stays, those after it are gone.
            place = self._savepoint(transaction, statement.savepoint)
            del transaction.savepoints[place + 1:]
            self._database.return_to(transaction, transaction.savepoints[place][1])

    @staticmethod
    def _savepoint(transaction: Transaction, name: str) -> int:
        """The position of the last savepoint with this name."""
        for place in reversed(range(len(transaction.savepoints))):
            if transaction.savepoints[place][0] == name:
                return place
        raise TransactionProblem(f"there is no savepoint {name}")

    def close(self) -> None:
        """Roll back what is open."""
        if self._transaction is not None:
            self._database.rollback(self._transaction)
            self._transaction = None
        self._closed = True
