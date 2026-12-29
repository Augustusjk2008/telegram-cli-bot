"""The log file. docs/STORAGE.md describes the format."""

from __future__ import annotations

import json
import os
import struct
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from .errors import Corrupt

MAGIC = b"DUNLIN-LOG-1\n"
_HEADER = struct.Struct("<IIQ")  # Length of the content, checksum and number of the record.


class Record(NamedTuple):
    number: int
    content: dict[str, Any]
    start: int
    stop: int


def _checksum(number: int, content: bytes) -> int:
    return zlib.crc32(content, zlib.crc32(number.to_bytes(8, "little")))


def _encode(number: int, content: dict[str, Any]) -> bytes:
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _HEADER.pack(len(data), _checksum(number, data), number) + data


def _record(data: bytes, start: int, last: int) -> Record | None:
    """The record at this place, if it is whole and comes after the last one."""
    if start + _HEADER.size > len(data):
        return None
    length, checksum, number = _HEADER.unpack_from(data, start)
    stop = start + _HEADER.size + length
    if number <= last or stop > len(data):
        return None
    content = data[start + _HEADER.size:stop]
    if _checksum(number, content) != checksum:
        return None
    return Record(number, json.loads(content), start, stop)


def read(data: bytes) -> Iterator[Record]:
    """All records up to the end, which a crash may have damaged. Damage in the middle is an error."""
    if data[:len(MAGIC)] != MAGIC:
        if MAGIC.startswith(data):
            return
        raise Corrupt("this is not a log file")
    position, last = len(MAGIC), 0
    while position < len(data):
        record = _record(data, position, last)
        if record is None:
            if any(_record(data, later, last) for later in range(position + 1, len(data))):
                raise Corrupt(f"the log is damaged at {position}")
            return
        yield record
        position, last = record.stop, record.number


class Log:
    def __init__(self, path: Path) -> None:
        self._path = path
        self.last = 0  # The number of the last record.
        self._file = None

    def open(self, size: int) -> None:
        """Continue the file after its first bytes, which are sound."""
        if size < len(MAGIC):
            self._path.write_bytes(MAGIC)
            size = len(MAGIC)
        self._file = open(self._path, "r+b")
        self._file.truncate(size)
        self._file.seek(size)

    def append(self, **content: Any) -> int:
        self.last += 1
        self._file.write(_encode(self.last, content))
        return self.last

    def flush(self) -> None:
        self._file.flush()
        os.fsync(self._file.fileno())

    def shorten(self, keep: Callable[[dict[str, Any]], bool]) -> None:
        """Replace the file by one with only some of its records."""
        self.flush()
        data = self._path.read_bytes()
        kept = [data[record.start:record.stop] for record in read(data) if keep(record.content)]
        replace(self._path, MAGIC + b"".join(kept))
        self._file.close()
        self._file = open(self._path, "ab")

    def size(self) -> int:
        return self._file.tell()

    def close(self) -> None:
        self._file.close()


def replace(path: Path, data: bytes) -> None:
    """Write a file so that there is always either the old one or the new one."""
    new = path.with_name(path.name + ".new")
    with open(new, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, path)
