"""Per-account read watermarks for Bot chats.

The Web UI marks a Bot unread when its latest terminal answer is newer than the
time the account last read that Bot. Keeping the watermark here instead of in
browser storage lets every device of one account share the same unread state.
Watermarks only move forward, so a stale device can never make a read Bot unread.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.runtime_paths import get_chat_reads_path

MAX_ALIAS_LENGTH = 64
MAX_TIMESTAMP_LENGTH = 64
MAX_READS_PER_REQUEST = 256
MAX_READS_PER_ACCOUNT = 512


def _parse_timestamp(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def is_later_timestamp(candidate: str, previous: str) -> bool:
    """Mirror the Web client's ordering: parsed instants first, plain text as fallback."""
    if not candidate or candidate == previous:
        return False
    if not previous:
        return True
    candidate_time = _parse_timestamp(candidate)
    previous_time = _parse_timestamp(previous)
    if candidate_time is not None and previous_time is not None:
        return candidate_time > previous_time
    return candidate > previous


def _valid_alias(alias: str) -> bool:
    # Aliases are only keys here; old browser data may hold names outside today's alias rules.
    return 0 < len(alias) <= MAX_ALIAS_LENGTH and alias.isprintable() and not any(char.isspace() for char in alias)


def normalize_read_updates(raw: Any) -> dict[str, str]:
    """Keep the usable ``{alias: terminal_at}`` entries; raise ``ValueError`` for a malformed request.

    Single unusable entries are skipped rather than rejected, so one bad watermark kept by
    a browser cannot block the rest of its uploads.
    """
    if not isinstance(raw, Mapping):
        raise ValueError("reads 必须是对象")
    if len(raw) > MAX_READS_PER_REQUEST:
        raise ValueError(f"一次最多提交 {MAX_READS_PER_REQUEST} 个已读水位")
    updates: dict[str, str] = {}
    for raw_alias, raw_value in raw.items():
        alias = str(raw_alias or "").strip()
        value = raw_value.strip() if isinstance(raw_value, str) else ""
        if not _valid_alias(alias):
            continue
        if not value or len(value) > MAX_TIMESTAMP_LENGTH or _parse_timestamp(value) is None:
            continue
        if is_later_timestamp(value, updates.get(alias, "")):
            updates[alias] = value
    return updates


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


class ChatReadStore:
    """JSON-backed ``account_id -> {alias: read_through_at}`` watermarks."""

    def __init__(self, path: Path | str | Callable[[], Path] | None = None) -> None:
        if path is None:
            self._path_provider: Callable[[], Path] = get_chat_reads_path
        elif callable(path):
            self._path_provider = path
        else:
            fixed = Path(path)
            self._path_provider = lambda: fixed
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        # Resolved per access so a storage-root change is honoured without a new store.
        return Path(self._path_provider())

    def get(self, account_id: str) -> dict[str, Any]:
        account_key = self._account_key(account_id)
        with self._lock:
            account = self._load().get(account_key)
        return self._public_state(account)

    def mark_read(self, account_id: str, reads: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
        """Advance watermarks and return the account state plus the entries that moved."""
        account_key = self._account_key(account_id)
        updates = normalize_read_updates(reads)
        with self._lock:
            accounts = self._load()
            account = accounts.get(account_key)
            existing = dict(account.get("bots") or {}) if isinstance(account, dict) else {}
            changed = {
                alias: value
                for alias, value in updates.items()
                if is_later_timestamp(value, str(existing.get(alias) or ""))
            }
            initialized = isinstance(account, dict) and bool(account.get("initialized_at"))
            if changed or not initialized:
                existing.update(changed)
                if len(existing) > MAX_READS_PER_ACCOUNT:
                    # Drop the oldest watermarks; a Bot without one just shows its next answer as unread.
                    keep = sorted(
                        existing.items(),
                        key=lambda item: _parse_timestamp(item[1]) or datetime.min.replace(tzinfo=timezone.utc),
                        reverse=True,
                    )[:MAX_READS_PER_ACCOUNT]
                    existing = dict(keep)
                now = datetime.now(timezone.utc).isoformat()
                account = {
                    "initialized_at": (account or {}).get("initialized_at") if initialized else now,
                    "updated_at": now,
                    "bots": existing,
                }
                accounts[account_key] = account
                self._save(accounts)
        return self._public_state(account), changed

    @staticmethod
    def _account_key(account_id: str) -> str:
        account_key = str(account_id or "").strip()
        if not account_key:
            raise ValueError("账号 ID 不能为空")
        return account_key

    @staticmethod
    def _public_state(account: Any) -> dict[str, Any]:
        if not isinstance(account, dict):
            return {"initialized": False, "reads": {}}
        bots = account.get("bots")
        reads = {
            str(alias): str(value)
            for alias, value in (bots.items() if isinstance(bots, dict) else ())
            if isinstance(value, str) and value
        }
        return {"initialized": bool(account.get("initialized_at")), "reads": reads}

    def _load(self) -> dict[str, Any]:
        path = self.path
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        accounts = data.get("accounts") if isinstance(data, dict) else None
        return dict(accounts) if isinstance(accounts, dict) else {}

    def _save(self, accounts: dict[str, Any]) -> None:
        _write_json_atomic(self.path, {"version": 1, "accounts": accounts})
