from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from bot.atomic_files import write_json_atomic
from bot.models import normalize_session_bot_alias
from bot.update_state import FileLock


logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_agent_id(agent_id: str | None) -> str:
    return str(agent_id or "main").strip().lower() or "main"


def _parse_session_key(key: str) -> tuple[int, int, str]:
    parts = str(key or "").split(":")
    if len(parts) == 2:
        return int(parts[0]), int(parts[1]), "main"
    if len(parts) == 3:
        return int(parts[0]), int(parts[1]), _normalize_agent_id(parts[2])
    raise ValueError(f"invalid session key: {key}")


def _make_session_key(bot_id: int, user_id: int, agent_id: str) -> str:
    normalized_agent_id = _normalize_agent_id(agent_id)
    if normalized_agent_id == "main":
        return f"{int(bot_id)}:{int(user_id)}"
    return f"{int(bot_id)}:{int(user_id)}:{normalized_agent_id}"


class SessionStoreSQLite:
    def __init__(
        self,
        path: Path | str,
        *,
        legacy_json_path: Path | str | None = None,
        flush_interval_seconds: float = 0.1,
    ) -> None:
        self.path = Path(path)
        self.legacy_json_path = (
            Path(legacy_json_path)
            if legacy_json_path is not None
            else self.path.with_suffix(".json")
        )
        self.marker_path = self.path.with_suffix(f"{self.path.suffix}.migration.json")
        self.flush_interval_seconds = max(0.01, float(flush_interval_seconds))
        self._lock = threading.RLock()
        self._pending_lock = threading.Lock()
        self._pending: dict[str, tuple[int, int, str, dict[str, Any] | None]] = {}
        self._worker_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._closing = False
        self._initialized = False
        self._write_batch_count = 0
        self._queued_write_count = 0

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_key TEXT PRIMARY KEY,
                bot_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                agent_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_identity
            ON sessions(bot_id, user_id, agent_id)
            """
        )
        return connection

    def ensure_ready(self) -> None:
        with self._lock:
            if self._initialized:
                return
            with FileLock(self.path.with_suffix(self.path.suffix + ".init.lock")):
                self._initialize()
            self._initialized = True

    def _initialize(self) -> None:
        database_existed = self.path.exists()
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("CREATE TABLE IF NOT EXISTS session_store_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                row = connection.execute("SELECT value FROM session_store_meta WHERE key='legacy_import'").fetchone()
                if row is None:
                    # Existing installations can predate the in-database marker.
                    # Their rows or completed import receipt are authoritative.
                    established = database_existed and (
                        self.marker_path.is_file() or connection.execute("SELECT 1 FROM sessions LIMIT 1").fetchone() is not None
                    )
                    receipt = None
                    if not established and self.legacy_json_path.is_file():
                        receipt = self._migrate_legacy_json(connection)
                    connection.execute("INSERT INTO session_store_meta VALUES ('legacy_import', ?)", (json.dumps(receipt),))
                else:
                    receipt = json.loads(row["value"])
        except Exception:
            if not database_existed:
                self.path.unlink(missing_ok=True)
                self.path.with_name(f"{self.path.name}-wal").unlink(missing_ok=True)
                self.path.with_name(f"{self.path.name}-shm").unlink(missing_ok=True)
            raise
        if receipt and not self.marker_path.is_file():
            try:
                write_json_atomic(self.marker_path, receipt)
            except OSError:
                logger.warning("Could not write the session migration receipt %s", self.marker_path, exc_info=True)

    def _migrate_legacy_json(self, connection: sqlite3.Connection) -> dict[str, Any]:
        raw = json.loads(self.legacy_json_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("legacy session store must be a JSON object")
        rows: list[tuple[str, int, int, str, str, str]] = []
        now = _utc_now()
        for key, payload in raw.items():
            if not isinstance(payload, dict):
                raise ValueError(f"invalid session payload: {key}")
            bot_id, user_id, agent_id = _parse_session_key(key)
            rows.append(
                (
                    str(key),
                    bot_id,
                    user_id,
                    agent_id,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                )
            )
        connection.executemany(
            """
            INSERT INTO sessions(
                session_key,
                bot_id,
                user_id,
                agent_id,
                payload_json,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        count_row = connection.execute(
            "SELECT COUNT(*) AS count FROM sessions"
        ).fetchone()
        imported_count = int(count_row["count"] or 0) if count_row is not None else 0
        if imported_count != len(rows):
            raise RuntimeError(
                f"session migration count mismatch: expected={len(rows)} actual={imported_count}"
            )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = self.legacy_json_path.with_name(
            f"{self.legacy_json_path.stem}.pre-sqlite-{timestamp}{self.legacy_json_path.suffix}"
        )
        shutil.copy2(self.legacy_json_path, backup_path)
        return {
            "migrated_at": _utc_now(),
            "legacy_json_path": str(self.legacy_json_path),
            "backup_path": str(backup_path),
            "sqlite_path": str(self.path),
            "record_count": len(rows),
        }

    def insert_session(
        self, key: str, bot_id: int, user_id: int, scope: str, payload: dict[str, Any],
    ) -> bool:
        """Publish a new session only after the insert commits."""
        self.ensure_ready()
        with self._lock:
            if key in self._pending:
                return False
            with closing(self._connect()) as connection, connection:
                row = connection.execute(
                    """
                    INSERT INTO sessions(session_key, bot_id, user_id, agent_id, payload_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_key) DO NOTHING
                    """,
                    (key, bot_id, user_id, scope, json.dumps(payload, ensure_ascii=False), _utc_now()),
                )
                return row.rowcount == 1

    def load_all(self) -> dict[str, dict[str, Any]]:
        return self._load_snapshots()

    def load_named(self, bot_id: int, user_id: int) -> dict[str, dict[str, Any]]:
        return self._load_snapshots(named_owner=(bot_id, user_id))

    def _load_snapshots(self, *, named_owner: tuple[int, int] | None = None) -> dict[str, dict[str, Any]]:
        self.ensure_ready()
        with self._lock:
            sql = "SELECT session_key, payload_json FROM sessions"
            if named_owner is not None:
                sql += " WHERE bot_id = ? AND user_id = ? AND agent_id GLOB '@ses_*'"
            with closing(self._connect()) as connection:
                rows = connection.execute(sql, named_owner or ()).fetchall()
            with self._pending_lock:
                pending = {
                    key: item for key, item in self._pending.items()
                    if named_owner is None or (item[:2] == named_owner and item[2].startswith("@ses_"))
                }
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            try:
                payload = json.loads(str(row["payload_json"] or "{}"))
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                result[str(row["session_key"])] = payload
        for key, (_bot_id, _user_id, _agent_id, payload) in pending.items():
            if payload is None:
                result.pop(key, None)
            else:
                result[key] = dict(payload)
        return result

    def get(self, key: str) -> dict[str, Any] | None:
        normalized = str(key or "").strip()
        self.ensure_ready()
        with self._lock:
            with self._pending_lock:
                pending = self._pending.get(normalized)
            if pending is not None:
                payload = pending[3]
                return dict(payload) if payload is not None else None
            with closing(self._connect()) as connection:
                row = connection.execute(
                    "SELECT payload_json FROM sessions WHERE session_key = ?",
                    (normalized,),
                ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(str(row["payload_json"] or "{}"))
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    def remove_bot(self, bot_id: int, bot_alias: str) -> None:
        with self._lock:
            self.flush()
            with closing(self._connect()) as conn, conn:
                conn.execute(
                    """DELETE FROM sessions WHERE bot_id = ? AND (
                        agent_id NOT GLOB '@*' OR (? != '' AND lower(trim(json_extract(payload_json, '$.bot_alias'))) = ?)
                    )""",
                    (bot_id, bot_alias, bot_alias),
                )

    def remove_session(self, key: str) -> bool:
        """Delete one snapshot synchronously, discarding any queued write for it."""
        normalized = str(key or "").strip()
        self.ensure_ready()
        with self._lock:
            self.flush()
            with closing(self._connect()) as conn, conn:
                return conn.execute("DELETE FROM sessions WHERE session_key = ?", (normalized,)).rowcount > 0

    def rename_bot(
        self, old_id: int, new_id: int, rename_payload: Callable[[str, dict, dict | None], dict | None],
    ) -> int:
        moved = 0
        with self._lock:
            self.flush()
            with closing(self._connect()) as conn, conn:
                rows = conn.execute(
                    "SELECT session_key, user_id, agent_id, payload_json FROM sessions WHERE bot_id = ?",
                    (old_id,),
                ).fetchall()
                for row in rows:
                    key = _make_session_key(new_id, row["user_id"], row["agent_id"])
                    target = None
                    if new_id != old_id:
                        target = conn.execute(
                            "SELECT payload_json FROM sessions WHERE session_key = ?", (key,),
                        ).fetchone()
                    renamed = rename_payload(
                        row["agent_id"], json.loads(row["payload_json"]),
                        json.loads(target["payload_json"]) if target is not None else None,
                    )
                    if renamed is None:
                        continue
                    if target is not None:
                        conn.execute("DELETE FROM sessions WHERE session_key = ?", (key,))
                    conn.execute(
                        "UPDATE sessions SET session_key = ?, bot_id = ?, payload_json = ?, updated_at = ? "
                        "WHERE session_key = ?",
                        (key, new_id, json.dumps(renamed, ensure_ascii=False), _utc_now(), row["session_key"]),
                    )
                    moved += 1
        return moved

    def migrate_sessions_to_shared(
        self,
        bot_id: int,
        shared_user_id: int,
        merge_payloads: Callable[
            [dict[str, Any] | None, dict[str, Any] | None],
            dict[str, Any],
        ],
    ) -> int:
        """Merge one bot's legacy user rows without scanning or replacing the store."""
        self.ensure_ready()
        normalized_bot_id = int(bot_id)
        normalized_shared_user_id = int(shared_user_id)

        with self._lock:
            # Include pending snapshots in the migration and keep new writes from
            # racing the read/merge/delete transaction.
            self.flush()
            with closing(self._connect()) as connection:
                rows = connection.execute(
                    """
                    SELECT session_key, user_id, agent_id, payload_json
                    FROM sessions
                    WHERE bot_id = ? AND agent_id NOT GLOB '@*'
                    ORDER BY session_key
                    """,
                    (normalized_bot_id,),
                ).fetchall()

                target_payloads: dict[str, dict[str, Any]] = {}
                source_rows: list[tuple[str, str, dict[str, Any]]] = []
                for row in rows:
                    try:
                        payload = json.loads(str(row["payload_json"] or "{}"))
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(payload, dict):
                        continue
                    agent_id = _normalize_agent_id(str(row["agent_id"] or "main"))
                    if int(row["user_id"]) == normalized_shared_user_id:
                        target_payloads[agent_id] = payload
                    else:
                        source_rows.append((str(row["session_key"]), agent_id, payload))

                if not source_rows:
                    return 0

                changed_agents: set[str] = set()
                for _source_key, agent_id, source_payload in source_rows:
                    target_payloads[agent_id] = merge_payloads(
                        source_payload,
                        target_payloads.get(agent_id),
                    )
                    changed_agents.add(agent_id)

                now = _utc_now()
                with connection:
                    connection.executemany(
                        "DELETE FROM sessions WHERE session_key = ?",
                        ((source_key,) for source_key, _agent_id, _payload in source_rows),
                    )
                    for agent_id in sorted(changed_agents):
                        target_key = _make_session_key(
                            normalized_bot_id,
                            normalized_shared_user_id,
                            agent_id,
                        )
                        connection.execute(
                            """
                            INSERT INTO sessions(
                                session_key,
                                bot_id,
                                user_id,
                                agent_id,
                                payload_json,
                                updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(session_key) DO UPDATE SET
                                bot_id = excluded.bot_id,
                                user_id = excluded.user_id,
                                agent_id = excluded.agent_id,
                                payload_json = excluded.payload_json,
                                updated_at = excluded.updated_at
                            """,
                            (
                                target_key,
                                normalized_bot_id,
                                normalized_shared_user_id,
                                agent_id,
                                json.dumps(target_payloads[agent_id], ensure_ascii=False),
                                now,
                            ),
                        )
            self._write_batch_count += 1
        return len(source_rows)

    def queue_upsert(
        self,
        key: str,
        *,
        bot_id: int,
        user_id: int,
        agent_id: str,
        payload: dict[str, Any] | None,
    ) -> None:
        self.ensure_ready()
        normalized = str(key or "").strip()
        item = (
            int(bot_id),
            int(user_id),
            _normalize_agent_id(agent_id),
            dict(payload) if payload is not None else None,
        )
        with self._lock:
            if item[2].startswith("@") and payload is not None:
                current = self.get(key)
                if not current or normalize_session_bot_alias(current.get("bot_alias")) != payload.get("bot_alias"):
                    raise KeyError(key)
            with self._pending_lock:
                self._pending[normalized] = item
                self._queued_write_count += 1
                self._ensure_worker_locked()
        self._worker_event.set()

    def _ensure_worker_locked(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._closing = False
        self._worker = threading.Thread(
            target=self._worker_loop,
            name=f"session-store-{self.path.stem}",
            daemon=True,
        )
        self._worker.start()

    def _worker_loop(self) -> None:
        while True:
            self._worker_event.wait()
            self._worker_event.clear()
            if self._closing:
                return
            deadline = time.monotonic() + self.flush_interval_seconds
            while not self._closing:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._worker_event.wait(timeout=remaining)
                self._worker_event.clear()
            if self._closing:
                return
            try:
                self.flush()
            except Exception:
                logger.exception("SQLite 会话存储后台 flush 失败: %s", self.path)

    def flush(self) -> int:
        self.ensure_ready()
        with self._lock:
            with self._pending_lock:
                if not self._pending:
                    return 0
                batch = self._pending
                self._pending = {}
            try:
                self._write_batch(batch)
            except Exception:
                with self._pending_lock:
                    for key, item in batch.items():
                        self._pending.setdefault(key, item)
                raise
        return len(batch)

    def _write_batch(
        self,
        batch: dict[str, tuple[int, int, str, dict[str, Any] | None]],
    ) -> None:
        now = _utc_now()
        with self._lock:
            with closing(self._connect()) as connection:
                with connection:
                    for key, (bot_id, user_id, agent_id, payload) in batch.items():
                        if payload is None:
                            connection.execute(
                                "DELETE FROM sessions WHERE session_key = ?",
                                (key,),
                            )
                            continue
                        connection.execute(
                            """
                            INSERT INTO sessions(
                                session_key,
                                bot_id,
                                user_id,
                                agent_id,
                                payload_json,
                                updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(session_key) DO UPDATE SET
                                bot_id = excluded.bot_id,
                                user_id = excluded.user_id,
                                agent_id = excluded.agent_id,
                                payload_json = excluded.payload_json,
                                updated_at = excluded.updated_at
                            """,
                            (
                                key,
                                bot_id,
                                user_id,
                                agent_id,
                                json.dumps(payload, ensure_ascii=False),
                                now,
                            ),
                        )
            self._write_batch_count += 1

    def replace_all(self, data: dict[str, dict[str, Any]]) -> None:
        with self._lock:
            self.flush()
            rows: dict[str, tuple[int, int, str, dict[str, Any] | None]] = {}
            for key, payload in data.items():
                bot_id, user_id, agent_id = _parse_session_key(key)
                rows[str(key)] = (bot_id, user_id, agent_id, dict(payload))
            with closing(self._connect()) as connection:
                with connection:
                    connection.execute("DELETE FROM sessions")
                    for key, item in rows.items():
                        bot_id, user_id, agent_id, payload = item
                        connection.execute(
                            """
                            INSERT INTO sessions(
                                session_key,
                                bot_id,
                                user_id,
                                agent_id,
                                payload_json,
                                updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                key,
                                bot_id,
                                user_id,
                                agent_id,
                                json.dumps(payload, ensure_ascii=False),
                                _utc_now(),
                            ),
                        )
            self._write_batch_count += 1

    def close(self) -> None:
        with self._pending_lock:
            self._closing = True
            worker = self._worker
        self._worker_event.set()
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=max(1.0, self.flush_interval_seconds * 4))
        self.flush()

    def diagnostics(self) -> dict[str, int | str]:
        with self._pending_lock:
            pending_count = len(self._pending)
            queued_write_count = self._queued_write_count
        return {
            "path": str(self.path),
            "pending_count": pending_count,
            "queued_write_count": queued_write_count,
            "write_batch_count": self._write_batch_count,
        }
