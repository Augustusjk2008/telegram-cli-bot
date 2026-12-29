"""Bounded artifact bytes in private, generated paths. Never resolve logical names on read."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from dataclasses import dataclass, field
from pathlib import Path

from bot.plugins.archive_safety import check_relative_parts

from .errors import BenchmarkError

MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
MAX_ATTEMPT_BYTES = 64 * 1024 * 1024
_TYPES = {
    ".txt": "text/plain", ".md": "text/markdown", ".py": "text/plain", ".obj": "text/plain",
    ".json": "application/json", ".csv": "text/csv", ".svg": "image/svg+xml", ".html": "text/html",
    ".diff": "text/plain",
    ".png": "image/png", ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".css": "text/css", ".js": "text/javascript",
}


def _unsafe() -> BenchmarkError:
    return BenchmarkError("benchmark_unsafe_path", "评测文件路径不安全")


def check_path(path: Path, *, directory: bool) -> None:
    """Reject links, junctions and hard-linked files before reading or deleting."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _unsafe()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise _unsafe()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise _unsafe()


def _read(path: Path, limit: int) -> bytes:
    check_path(path, directory=False)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.path.samestat(info, path.lstat()):
            raise _unsafe()
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise BenchmarkError("benchmark_artifact_too_large", "评测文件超过大小限制", status=413)
        return data


def _content_type(name: str) -> str:
    parts = check_relative_parts(name, is_dir=False, error=lambda _: _unsafe(), label="评测文件")
    extension = Path(name).suffix.lower()
    if len(parts) != 1 or len(name.encode("utf-8")) > 240 or extension not in _TYPES:
        raise BenchmarkError("benchmark_invalid_artifact", "不支持此评测文件名或类型", status=400)
    return _TYPES[extension]


@dataclass(frozen=True)
class Artifact:
    logical_name: str
    data: bytes = field(repr=False)
    content_type: str = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "content_type", _content_type(self.logical_name))
        if not isinstance(self.data, bytes) or len(self.data) > MAX_ARTIFACT_BYTES:
            raise BenchmarkError("benchmark_artifact_too_large", "评测文件超过大小限制", status=413)

    @classmethod
    def collect(cls, directory: Path, name: str) -> Artifact:
        """Collect one declared file from a stopped, disposable workspace."""
        _content_type(name)
        if directory.absolute() != directory.resolve():
            raise _unsafe()
        check_path(directory, directory=True)
        return cls(name, _read(directory / name, MAX_ARTIFACT_BYTES))


def check_artifacts(artifacts: tuple[Artifact, ...]) -> None:
    if len(artifacts) > 64 or sum(len(a.data) for a in artifacts) > MAX_ATTEMPT_BYTES:
        raise BenchmarkError("benchmark_artifact_too_large", "本次提交文件过大或过多", status=413)
    if len({a.logical_name.casefold() for a in artifacts}) != len(artifacts):
        raise BenchmarkError("benchmark_invalid_artifact", "评测文件名重复", status=400)


class ArtifactFiles:
    """Filesystem portion of the store. The caller holds the SQLite transaction."""

    def __init__(self, root: Path):
        self.root = root

    def _path(self, run_id: str, artifact_id: str, *, create: bool = False) -> Path:
        if not re.fullmatch(r"run_[0-9a-f]{32}", run_id) or not re.fullmatch(r"art_[0-9a-f]{32}", artifact_id):
            raise _unsafe()
        for directory in (self.root, self.root / run_id):
            if create:
                directory.mkdir(mode=0o700, exist_ok=True)
            check_path(directory, directory=True)
        return self.root / run_id / f"{artifact_id}.blob"

    def write(self, db: sqlite3.Connection, attempt: sqlite3.Row, artifact: Artifact, now: int, key: str) -> None:
        claimed = db.execute(
            "DELETE FROM benchmark_unlinks WHERE artifact_id=? AND run_id=? AND staging=1",
            (key, attempt["run_id"]),
        )
        if not claimed.rowcount:
            raise BenchmarkError("benchmark_staging_lost", "评测文件写入已中断")
        path = self._path(attempt["run_id"], key, create=True)
        with path.open("xb") as stream:
            stream.write(artifact.data)
            stream.flush()
            os.fsync(stream.fileno())
        db.execute(
            """INSERT INTO benchmark_artifacts
               (id,run_id,instance_id,attempt_id,logical_name,storage_key,content_type,byte_size,sha256,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (key, attempt["run_id"], attempt["instance_id"], attempt["id"], artifact.logical_name,
             path.relative_to(self.root).as_posix(), artifact.content_type, len(artifact.data),
             hashlib.sha256(artifact.data).hexdigest(), now),
        )

    def read(self, row: sqlite3.Row) -> bytes:
        try:
            path = self._path(row["run_id"], row["id"])
            if row["storage_key"] != path.relative_to(self.root).as_posix():
                raise _unsafe()
            data = _read(path, MAX_ARTIFACT_BYTES)
        except OSError as exc:
            raise BenchmarkError("benchmark_artifact_missing", "评测文件不可用") from exc
        if len(data) != row["byte_size"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise BenchmarkError("benchmark_artifact_changed", "评测文件校验失败")
        return data

    def unlink(self, run_id: str, artifact_id: str) -> None:
        try:
            path = self._path(run_id, artifact_id)
            check_path(path, directory=False)
            path.unlink()
        except FileNotFoundError:
            return
        try:
            path.parent.rmdir()  # only when empty
        except OSError:
            pass
