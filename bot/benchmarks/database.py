"""Short-lived SQLite transactions and the storage migration barrier."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from bot import runtime_paths

from .artifacts import ArtifactFiles, check_path
from .errors import BenchmarkError
from .migrations import migrate

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, path: Path | None = None, *, blocked: Callable[[], bool] | None = None):
        self.path = path or runtime_paths.get_benchmark_db_path()
        self.files = ArtifactFiles(
            self.path.parent / "artifacts" if path else runtime_paths.get_benchmark_artifacts_dir()
        )
        self._blocked = blocked
        self._lock = threading.Lock()
        self._closed = False
        self._ready = False
        self._pending: frozenset[str] = frozenset()

    def is_busy(self) -> bool:
        """No SQLite I/O in the host's update idle check."""
        return not self._closed and (self._lock.locked() or bool(self._pending))

    def is_empty(self) -> bool:
        """Whether no run has ever been stored. Asking creates no database."""
        return not self._ready and not self.path.exists()

    def bot_busy(self, alias: str) -> bool:
        # Wait for any admission already past its permissions check to commit.
        with self._lock:
            return alias in self._pending

    def close(self) -> None:
        """Drain transactions, including artifact I/O, before storage moves."""
        with self._lock:
            self._closed = True

    @contextmanager
    def transaction(self, *, write: bool = False, finishing: bool = False) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._closed or (not finishing and self._blocked and self._blocked()):
                raise BenchmarkError("benchmark_storage_busy", "评测存储暂不可用")
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            check_path(self.path.parent, directory=True)
            try:
                check_path(self.path, directory=False)
            except FileNotFoundError:
                if self._ready:
                    raise BenchmarkError("benchmark_storage_missing", "评测数据库已移除") from None
            db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE" if write or not self._ready else "BEGIN")
                if not self._ready:
                    migrate(db)
                yield db
                pending = self._pending
                if write or not self._ready:
                    pending = frozenset(row[0] for row in db.execute(
                        """SELECT DISTINCT anchor_bot_alias FROM benchmark_runs
                           WHERE status IN ('queued','running','paused','cancelling')"""
                    ))
                db.commit()
                self._pending = pending
                self._ready = True
            finally:
                db.close()  # rolls back on any error

    def retry_unlinks(self, *, abandoned: tuple[str, ...] = ()) -> int:
        """Retry committed deletions after a crash or a temporary filesystem error."""
        with self.transaction(write=True) as db:
            db.executemany("UPDATE benchmark_unlinks SET staging=0 WHERE artifact_id=?", ((k,) for k in abandoned))
            pending = db.execute("SELECT * FROM benchmark_unlinks WHERE staging=0").fetchall()
            removed = 0
            for row in pending:
                try:
                    self.files.unlink(row["run_id"], row["artifact_id"])
                except (OSError, BenchmarkError):
                    # One locked or unsafe file must not block other accounts' history.
                    logger.warning("评测文件暂不能清理，将重试 %s", row["artifact_id"])
                    continue
                db.execute("DELETE FROM benchmark_unlinks WHERE artifact_id=?", (row["artifact_id"],))
                removed += 1
            return removed
