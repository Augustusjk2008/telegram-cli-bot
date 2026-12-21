"""The Bot each Web account last opened.

The Web UI reopens that Bot after a reload or sign-in, on any device of the account.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.atomic_files import write_json_atomic
from bot.runtime_paths import get_current_bots_path


class CurrentBotStore:
    """JSON-backed ``account_id -> alias`` of the last opened Bot."""

    def __init__(self, path: Path | str | Callable[[], Path] | None = None) -> None:
        if path is None:
            self._path_provider: Callable[[], Path] = get_current_bots_path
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

    def get(self, account_id: str) -> str:
        account_key = str(account_id or "").strip()
        if not account_key:
            return ""
        with self._lock:
            entry = self._load().get(account_key)
        alias = entry.get("alias") if isinstance(entry, dict) else None
        return alias if isinstance(alias, str) else ""

    def set(self, account_id: str, alias: str) -> None:
        account_key = str(account_id or "").strip()
        if not account_key or not alias:
            raise ValueError("账号 ID 和 Bot 不能为空")
        with self._lock:
            accounts = self._load()
            entry = accounts.get(account_key)
            if isinstance(entry, dict) and entry.get("alias") == alias:
                return
            accounts[account_key] = {"alias": alias, "updated_at": datetime.now(timezone.utc).isoformat()}
            write_json_atomic(self.path, {"version": 1, "accounts": accounts})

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
