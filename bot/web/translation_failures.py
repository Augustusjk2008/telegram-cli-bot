"""Persistent record of chat translation failures caused by the translation backend.

Only failures of an actual request to the LLM API or translation CLI are kept:
a model's deliberate skip, missing configuration, empty input, shutdown and
cancellation are not failures of the provider. Records hold fixed error codes
and non-sensitive context, never the text, the translation or credentials.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

RETENTION = timedelta(days=30)
MAX_RECORDS = 5000

_NON_PROVIDER_ERRORS = frozenset({
    "translation_skipped", "invalid_config", "empty_source", "service_closed",
    "cancelled", "user_skipped", "cli_not_found", "invalid_cli_config",
})

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS translation_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at_ms INTEGER NOT NULL,
    bot_alias TEXT NOT NULL,
    direction TEXT NOT NULL,
    method TEXT NOT NULL,
    backend TEXT NOT NULL,
    error_code TEXT NOT NULL,
    detail TEXT NOT NULL,
    elapsed_ms INTEGER,
    message_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_translation_failures_time ON translation_failures(occurred_at_ms);
"""


def is_provider_failure(error: str) -> bool:
    return bool(error) and error not in _NON_PROVIDER_ERRORS


@dataclass(frozen=True)
class TranslationOrigin:
    """Where a translation came from, for the failure record."""

    bot_alias: str = ""
    message_id: str = ""


@dataclass(frozen=True)
class TranslationFailure:
    direction: str
    method: str
    backend: str
    error_code: str
    detail: str = ""
    elapsed_ms: int | None = None
    origin: TranslationOrigin = TranslationOrigin()


def _ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


class TranslationFailureLog:
    """Synchronous store; each call opens a short-lived connection so storage
    migration and root changes never see a held database handle."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else None
        self._write_lock = threading.Lock()

    @property
    def db_path(self) -> Path:
        if self._db_path is not None:
            return self._db_path
        from bot.runtime_paths import get_translation_failures_db_path

        return get_translation_failures_db_path()

    def record(self, failure: TranslationFailure, *, now: datetime | None = None) -> None:
        """Best effort: a storage problem is logged and never reaches the chat."""
        at = now or datetime.now(timezone.utc)
        try:
            path = self.db_path
            with self._write_lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(path, timeout=5.0)) as conn, conn:
                    conn.executescript(_SCHEMA_SQL)
                    conn.execute(
                        """
                        INSERT INTO translation_failures (
                            occurred_at_ms, bot_alias, direction, method, backend,
                            error_code, detail, elapsed_ms, message_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            _ms(at), failure.origin.bot_alias, failure.direction, failure.method,
                            failure.backend, failure.error_code, failure.detail, failure.elapsed_ms,
                            failure.origin.message_id,
                        ),
                    )
                    conn.execute(
                        "DELETE FROM translation_failures WHERE occurred_at_ms < ?",
                        (_ms(at - RETENTION),),
                    )
                    conn.execute(
                        """
                        DELETE FROM translation_failures WHERE id <= (
                            SELECT id FROM translation_failures ORDER BY id DESC LIMIT 1 OFFSET ?
                        )
                        """,
                        (MAX_RECORDS,),
                    )
        except Exception as exc:
            logger.warning("记录翻译失败失败: %s", type(exc).__name__)

    def collect(self, *, hours: int = 24, limit: int = 200, now: datetime | None = None) -> dict[str, Any]:
        hours = max(1, min(int(hours or 24), 24 * 30))
        limit = max(1, min(int(limit or 200), 1000))
        since_ms = _ms((now or datetime.now(timezone.utc)) - timedelta(hours=hours))
        result: dict[str, Any] = {
            "summary": {"total": 0, "by_error": {}, "by_direction": {}, "by_bot": {}, "latest_at": ""},
            "items": [],
        }
        path = self.db_path
        if not path.exists():
            return result
        uri = f"{path.resolve().as_uri()}?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as conn:
                conn.row_factory = sqlite3.Row
                summary = result["summary"]
                for column, key in (("error_code", "by_error"), ("direction", "by_direction"), ("bot_alias", "by_bot")):
                    rows = conn.execute(
                        f"SELECT {column} AS name, COUNT(*) AS count FROM translation_failures "
                        f"WHERE occurred_at_ms >= ? GROUP BY {column} ORDER BY {column}",
                        (since_ms,),
                    ).fetchall()
                    summary[key] = {str(row["name"] or "unknown"): int(row["count"]) for row in rows}
                summary["total"] = sum(summary["by_error"].values())
                rows = conn.execute(
                    """
                    SELECT * FROM translation_failures WHERE occurred_at_ms >= ?
                    ORDER BY occurred_at_ms DESC, id DESC LIMIT ?
                    """,
                    (since_ms, limit),
                ).fetchall()
        except sqlite3.OperationalError as exc:
            # A file without the table yet (or an interrupted first write) reads as empty.
            if "no such table" in str(exc):
                return result
            raise
        result["items"] = [
            {
                "id": int(row["id"]),
                "occurred_at": _iso(int(row["occurred_at_ms"])),
                "bot_alias": row["bot_alias"],
                "direction": row["direction"],
                "method": row["method"],
                "backend": row["backend"],
                "error_code": row["error_code"],
                "detail": row["detail"],
                "elapsed_ms": row["elapsed_ms"],
                "message_id": row["message_id"],
            }
            for row in rows
        ]
        if result["items"]:
            result["summary"]["latest_at"] = result["items"][0]["occurred_at"]
        return result


_failure_log: TranslationFailureLog | None = None


def get_translation_failure_log() -> TranslationFailureLog:
    global _failure_log
    if _failure_log is None:
        _failure_log = TranslationFailureLog()
    return _failure_log
