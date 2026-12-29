"""Checkpoints and recovery. docs/STORAGE.md describes the files."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import log
from .catalog import Catalog, TableInfo, pack, unpack
from .errors import Corrupt
from .heap import TableData
from .transactions import Transaction

if TYPE_CHECKING:
    from .database import Database

MAGIC = b"DUNLIN-CHECKPOINT-1\n"
_HEADER = struct.Struct("<QI")  # Length of the content and checksum.


class State:
    """Everything that is committed."""

    def __init__(self) -> None:
        self.record = 0  # The last record that is part of the checkpoint.
        self.transaction = 1  # The next number for a transaction.
        self.object = 1  # The next number for a table or an index.
        self.tables: dict[int, TableInfo] = {}
        self.rows: dict[int, dict[int, tuple]] = {}
        self.next_rows: dict[int, int] = {}
        self.next_numbers: dict[int, int] = {}

    def add_table(self, table: TableInfo) -> None:
        self.tables[table.id] = table
        self.rows.setdefault(table.id, {})
        self.next_rows.setdefault(table.id, 1)
        self.next_numbers.setdefault(table.id, 1)
        self.object = max(self.object, table.id + 1, *(index.id + 1 for index in table.indexes))

    def drop_table(self, key: int) -> None:
        for part in (self.tables, self.rows, self.next_rows, self.next_numbers):
            part.pop(key, None)

    def change(self, key: int, number: int, values: tuple | None) -> None:
        if values is None:
            self.rows[key].pop(number, None)
        else:
            self.rows[key][number] = values
            slot = self.tables[key].number_slot
            if slot is not None and values[slot] is not None:
                self.next_numbers[key] = max(self.next_numbers[key], values[slot] + 1)
        self.next_rows[key] = max(self.next_rows[key], number + 1)


def write_checkpoint(path: Path, database: Database) -> None:
    tables = []
    for key, table in database.catalog.tables.items():
        data = database.data[key]
        reader = Transaction(0, database.commits, database.catalog)
        tables.append({"table": pack(table), "next_row": data.next_row, "next_number": data.next_number,
                       "rows": [[number, *values] for number, values in data.scan(reader, 0)]})
    content = json.dumps({"record": database.log.last, "transaction": database.next_transaction,
                          "object": database.next_object, "tables": tables},
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    log.replace(path, MAGIC + _HEADER.pack(len(content), zlib.crc32(content)) + content)


def _read_checkpoint(path: Path) -> State:
    state = State()
    if not path.exists():
        return state
    data = path.read_bytes()
    start = len(MAGIC) + _HEADER.size
    if data[:len(MAGIC)] != MAGIC or len(data) < start:
        raise Corrupt("this is not a checkpoint")
    length, checksum = _HEADER.unpack_from(data, len(MAGIC))
    if len(data) != start + length or zlib.crc32(data[start:]) != checksum:
        raise Corrupt("the checkpoint is damaged")
    content = json.loads(data[start:])
    for item in content["tables"]:
        table = unpack(item["table"])
        state.add_table(table)
        state.rows[table.id] = {number: tuple(values) for number, *values in item["rows"]}
        state.next_rows[table.id] = item["next_row"]
        state.next_numbers[table.id] = item["next_number"]
    state.record, state.transaction, state.object = content["record"], content["transaction"], content["object"]
    return state


def recover(checkpoint: Path, path: Path) -> tuple[State, int, int]:
    """The committed state, the number of the last record and the length of the sound part of the log."""
    state = _read_checkpoint(checkpoint)
    last, size = state.record, 0
    if not path.exists():
        return state, last, size
    data = path.read_bytes()
    size = min(len(data), len(log.MAGIC))
    pending: dict[int, list[log.Record]] = {}
    for record in log.read(data):
        content = record.content
        number, kind = content["transaction"], content["kind"]
        state.transaction = max(state.transaction, number + 1)
        last, size = max(last, record.number), record.stop
        changes = pending.setdefault(number, [])
        if kind == "undo":
            while changes and changes[-1].number > content["to"]:
                changes.pop()
        elif kind == "commit":
            # The checkpoint contains what was committed before it.
            if record.number > state.record:
                for change in changes:
                    _apply(state, change.content)
            del pending[number]
        elif kind == "abort":
            del pending[number]
        else:
            changes.append(record)
    return state, last, size


def _apply(state: State, content: dict[str, Any]) -> None:
    if content["kind"] == "table":
        state.add_table(unpack(content["table"]))
    elif content["kind"] == "drop":
        state.drop_table(content["table"])
    else:
        values = content["values"]
        state.change(content["table"], content["row"], None if values is None else tuple(values))


def load(state: State) -> tuple[Catalog, dict[int, TableData]]:
    """The tables without their indexes."""
    origin = Transaction(0, 0, Catalog({}))
    origin.commit = 0
    data = {}
    for key, rows in state.rows.items():
        table = data[key] = TableData()
        for number, values in rows.items():
            table.write(number, values, origin, 0)
        table.next_row, table.next_number = state.next_rows[key], state.next_numbers[key]
    return Catalog(state.tables), data
