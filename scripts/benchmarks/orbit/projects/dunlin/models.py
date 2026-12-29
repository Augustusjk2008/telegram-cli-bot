"""Plain models of what the documents promise, for the random checks. They keep everything in lists and look at all of it."""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from collections.abc import Iterable
from typing import Any

from . import checks

Row = list


class _Refused(Exception):
    pass


def _short(results: list) -> str:
    return hashlib.sha256(json.dumps(results).encode()).hexdigest()[:8]


def answers_of_sqlite(theme: str, blocks: int) -> list[str]:
    def opened(_: int):
        connection = sqlite3.connect(":memory:")

        def execute(kind: str, sql: str) -> list[Row]:
            return [] if kind == "index" else [list(row) for row in connection.execute(sql)]

        return execute

    return checks._answers(theme, blocks, opened)


# Changes of several rows


class Tables:
    """The tables of random_changes: {row number: [id, reference or unique value, number]} for each."""

    def __init__(self, on_delete: str, on_update: str) -> None:
        self.rows: dict[str, dict[int, Row]] = {"p": {}, "c": {}, "tree": {}}
        self._actions = on_delete, on_update
        self._next = 0

    def apply(self, kind: str, table: str, details: Any) -> int:
        """How many rows have changed. Nothing has, if the change is refused."""
        before = copy.deepcopy(self.rows)
        try:
            count = self._insert(kind, table, details) if kind in ("insert", "keep", "merge", "copy") \
                else self._change(kind, table, *details)
            self._follow(before)
            self._check()
        except _Refused:
            self.rows = before
            raise
        return count

    def _occurs(self, table: str, row: list) -> bool:
        """Whether a row has the values of this one that may occur only once besides the ID."""
        if row[1] is None:
            return False
        others = [own[1:] if table == "c" else own[1] for own in self.rows[table].values()]
        return table in ("p", "c") and (row[1:] if table == "c" else row[1]) in others

    def _insert(self, kind: str, table: str, details: Any) -> int:
        rows, count = self.rows[table], 0
        new = [[row[0] + details, None, row[2]] for row in rows.values() if row[0] < 5] if kind == "copy" else details
        for row in new:
            same = [own for own in rows.values() if own[0] == row[0]]
            if kind == "merge" and same:
                same[0][1:] = [row[1], None if same[0][2] is None else same[0][2] + 1]
            elif kind == "keep" and (same or self._occurs(table, row)):
                continue
            else:
                self._next += 1
                rows[self._next] = list(row)
            count += 1
        return count

    def _change(self, kind: str, table: str, place: int, value: int | None, low: int, high: int) -> int:
        rows = self.rows[table]
        chosen = [number for number, row in rows.items() if low <= row[0] <= high]
        for number in chosen:
            row = rows[number]
            if kind == "delete":
                del rows[number]
            elif kind == "set":
                row[place] = value
            elif row[place] is not None:
                row[place] = row[place] + value if kind == "shift" else value + 5 - row[place]
        return len(chosen)

    def _follow(self, before: dict[str, dict[int, Row]]) -> None:
        """References follow their rows, except for those that the statement itself has changed."""
        gone_before: set[tuple[str, int]] = set()
        while True:
            again = False
            for parent, child in (("p", "c"), ("tree", "tree")):
                for number, old in before[parent].items():
                    new = self.rows[parent].get(number)
                    if (parent, number) in gone_before or new is not None and new[0] == old[0]:
                        continue
                    gone_before.add((parent, number))
                    action = self._actions[0 if new is None else 1]
                    if action == "NO ACTION":
                        continue
                    for own in [own for own, row in before[child].items() if row[1] == old[0]]:
                        row = self.rows[child].get(own)
                        if row is None or row[1] != old[0]:
                            continue
                        if action == "CASCADE" and new is None:
                            del self.rows[child][own]
                            again = True
                        else:
                            row[1] = ("moved", new[0]) if action == "CASCADE" else None
            for rows in self.rows.values():
                for row in rows.values():
                    if isinstance(row[1], tuple):
                        row[1] = row[1][1]
            if not again:
                return

    def _check(self) -> None:
        p, c, tree = (list(self.rows[name].values()) for name in ("p", "c", "tree"))
        for rows in (p, c, tree):
            ids = [row[0] for row in rows]
            if None in ids or len(set(ids)) < len(ids):
                raise _Refused
        for keys in ([row[1] for row in p if row[1] is not None], [(row[1], row[2]) for row in c if None not in row[1:]]):
            if len(set(keys)) < len(keys):
                raise _Refused
        if any(row[2] is not None and row[2] >= 9 for row in p):
            raise _Refused
        for rows, targets in ((c, p), (tree, tree)):
            if {row[1] for row in rows} - {None} - {row[0] for row in targets}:
                raise _Refused


def changes(count: int) -> list[str]:
    found = []
    for on_delete, on_update, course in checks._courses_of_changes(count):
        tables, results = Tables(on_delete, on_update), []
        for change in course:
            try:
                results.append(tables.apply(*change))
            except _Refused:
                results.append("error")
            results += [sorted(map(list, rows.values())) for rows in tables.rows.values()]
        found.append(_short(results))
    return found


# Transactions


class _Transaction:
    def __init__(self, snapshot: int) -> None:
        self.snapshot = snapshot
        self.own: dict[int, tuple[str, Row | None, list]] = {}  # Table, values now, and all that it has written.
        self.relies: set[int] = set()  # The parents that its children need.
        self.marks: list[tuple[str, tuple]] = []


class History:
    """Every version of every row of p (id, u unique, v) and c (id, p references p, w)."""

    def __init__(self, on_delete: str, on_update: str) -> None:
        self._on_delete, self._on_update = on_delete, on_update
        self._rows: dict[int, list[tuple[int, str, Row | None]]] = {}
        self._needed: dict[int, int] = {}  # The last commit that has relied on a parent.
        self._commit, self._next, self._open = 0, 1, []

    def begin(self) -> _Transaction:
        self._open.append(_Transaction(self._commit))
        return self._open[-1]

    def end(self, transaction: _Transaction, keep: bool) -> None:
        self._open.remove(transaction)
        if keep and transaction.own:
            self._commit += 1
            for number, (table, values, _) in transaction.own.items():
                if values is not None or number in self._rows:
                    self._rows.setdefault(number, []).append((self._commit, table, values))
            for number in transaction.relies:
                self._needed[number] = self._commit

    def view(self, transaction: _Transaction, table: str) -> dict[int, Row]:
        found = {}
        for number, versions in self._rows.items():
            seen = [values for commit, own, values in versions if commit <= transaction.snapshot and own == table]
            if seen and seen[-1] is not None:
                found[number] = seen[-1]
        for number, (own, values, _) in transaction.own.items():
            if own == table:
                found.pop(number, None)
                if values is not None:
                    found[number] = values
        return found

    def _hidden(self, transaction: _Transaction, number: int) -> list[Row | None]:
        """What the row can turn out to be, as far as the transaction does not see it."""
        found = [values for other in self._open if other is not transaction and number in other.own
                 for values in other.own[number][2]]
        if number in self._rows and self._rows[number][-1][0] > transaction.snapshot:
            found.append(self._rows[number][-1][2])
        return found

    def _write(self, transaction: _Transaction, table: str, number: int, values: Row | None) -> None:
        if any(other is not transaction and number in other.own for other in self._open) \
                or number in self._rows and self._rows[number][-1][0] > transaction.snapshot:
            raise _Refused
        old = self.view(transaction, table).get(number)
        if table == "p" and old is not None and (values is None or values[0] != old[0]) and (
                any(other is not transaction and number in other.relies for other in self._open)
                or self._needed.get(number, 0) > transaction.snapshot):
            raise _Refused
        written = transaction.own[number][2] if number in transaction.own else []
        transaction.own[number] = table, values, [*written, values]

    def _check_unique(self, transaction: _Transaction, table: str, number: int) -> None:
        mine = self.view(transaction, table)
        tables = {other: versions[0][1] for other, versions in self._rows.items()}
        for any_ in self._open:
            tables.update({other: own[0] for other, own in any_.own.items()})
        for place in (0, 1) if table == "p" else (0,):
            value = mine[number][place]
            if value is None:
                continue
            for other, own in tables.items():
                if other == number or own != table:
                    continue
                hidden = [values for values in self._hidden(transaction, other) if values is not None]
                if other in mine and mine[other][place] == value or any(values[place] == value for values in hidden):
                    raise _Refused

    def _rely(self, transaction: _Transaction, key: int | None) -> None:
        if key is None:
            return
        parent = next((number for number, values in self.view(transaction, "p").items() if values[0] == key), None)
        if parent is None or any(values is None or values[0] != key for values in self._hidden(transaction, parent)):
            raise _Refused
        transaction.relies.add(parent)

    def execute(self, transaction: _Transaction, kind: str, details: tuple) -> int:
        saved = copy.deepcopy((transaction.own, transaction.relies))
        try:
            return self._execute(transaction, kind, *details)
        except _Refused:
            transaction.own, transaction.relies = saved
            raise

    def _execute(self, transaction: _Transaction, kind: str, table: str, what: Any, place: int = 0,
                 value: int | None = None) -> int:
        if kind == "insert":
            number, self._next = self._next, self._next + 1
            transaction.own[number] = table, what, [what]
            self._check_unique(transaction, table, number)
            if table == "c":
                self._rely(transaction, what[1])
            return 1
        number = next((number for number, values in self.view(transaction, table).items() if values[0] == what), None)
        if number is None:
            return 0
        old = self.view(transaction, table)[number]
        new = None if kind == "delete" else [value if place == at else own for at, own in enumerate(old)]
        self._write(transaction, table, number, new)
        if table == "p" and (new is None or new[0] != old[0]):
            self._follow(transaction, old[0], new)
        if new is not None:
            self._check_unique(transaction, table, number)
            if table == "c" and new[1] != old[1]:
                self._rely(transaction, new[1])
        return 1

    def _follow(self, transaction: _Transaction, key: int, new: Row | None) -> None:
        action = self._on_delete if new is None else self._on_update
        children = [(number, values) for number, values in self.view(transaction, "c").items() if values[1] == key]
        if action == "NO ACTION":
            if children:
                raise _Refused
            return
        for number, values in children:
            if action == "CASCADE" and new is None:
                self._write(transaction, "c", number, None)
            else:
                self._write(transaction, "c", number, [values[0], new[0] if action == "CASCADE" else None, values[2]])
        if children and action == "CASCADE" and new is not None:
            self._rely(transaction, new[0])


def transactions(theme: str, count: int) -> list[str]:
    return [_short(_results(*course)) for course in checks._courses(theme, count)]


def _results(on_delete: str, on_update: str, course: Iterable[tuple]) -> list:
    history, open_, results = History(on_delete, on_update), [None, None, None], []
    for who, kind, details in course:
        transaction = open_[who]
        if kind == "crash":
            results.append([True, True])
        elif kind == "BEGIN":
            open_[who] = history.begin()
            results.append(0)
        elif kind in ("COMMIT", "ROLLBACK"):
            history.end(transaction, kind == "COMMIT")
            open_[who] = None
            results.append(0)
        elif kind == "SAVEPOINT":
            transaction.marks.append((details, copy.deepcopy((transaction.own, transaction.relies))))
            results.append(0)
        elif kind in ("ROLLBACK TO", "RELEASE"):
            place = max(at for at, (name, _) in enumerate(transaction.marks) if name == details)
            if kind == "ROLLBACK TO":
                transaction.own, transaction.relies = copy.deepcopy(transaction.marks[place][1])
            del transaction.marks[place + (kind == "ROLLBACK TO"):]
            results.append(0)
        elif kind in ("CHECKPOINT", "VACUUM"):
            results.append(0)
        else:
            now = transaction or history.begin()
            if kind == "look":
                results.append([sorted(history.view(now, table).values(), key=lambda row: row[0]) for table in "pc"])
            else:
                try:
                    results.append(history.execute(now, kind, details))
                except _Refused:
                    results.append("error")
            if transaction is None:
                history.end(now, results[-1] != "error")
    return results
