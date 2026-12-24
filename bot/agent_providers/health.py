"""What the latest turns and tests say about each service: working, out of quota, refusing the key."""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .failures import KIND_BUSY, KIND_USAGE_LIMIT, CliFailure
from .store import ProviderStore, get_provider_store, write_private_text


logger = logging.getLogger(__name__)

STATE_OK = "ok"
# A test failed for a reason that is none of the known kinds.
STATE_ERROR = "error"
# A working service is noted again only this often; every change is noted at once.
_REFRESH_SECONDS = 600
# A limit whose end is unknown stops being shown after its longest usual window.
_UNKNOWN_LIMIT_HOURS = 24
_LIMIT_NAME_RE = re.compile(r"(?:hit|reached) your ([\w -]{1,30}?) limit", re.IGNORECASE)


class ProviderHealth:
    def __init__(self, store: ProviderStore) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._loaded: Path | None = None
        self._entries: dict[str, dict[str, dict[str, Any]]] = {}

    @property
    def path(self) -> Path:
        return self.store.root / "health.json"

    def _load(self) -> None:
        if self._loaded == self.path:
            return
        self._entries = {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        for agent_id, providers in payload.items() if isinstance(payload, dict) else ():
            if isinstance(providers, dict):
                self._entries[agent_id] = {pid: item for pid, item in providers.items() if isinstance(item, dict)}
        self._loaded = self.path

    def _save(self) -> None:
        try:
            write_private_text(self.path, json.dumps(self._entries, ensure_ascii=False, indent=2) + "\n")
        except OSError:
            # Only a hint for the page: never worth failing a turn.
            logger.warning("无法保存供应商状态", exc_info=True)

    def record(self, agent_id: str, provider_id: str, failure: CliFailure | None) -> None:
        """Note the outcome of a turn that reached the service; ``None`` means it worked."""
        if not agent_id or not provider_id or (failure is not None and failure.kind == KIND_BUSY):
            return
        now = datetime.now(timezone.utc)
        entry: dict[str, Any] = {"state": failure.kind if failure is not None else STATE_OK, "at": now.isoformat()}
        if failure is not None and failure.kind == KIND_USAGE_LIMIT:
            match = _LIMIT_NAME_RE.search(failure.excerpt)
            if match is not None:
                entry["limit"] = match.group(1).strip().lower()
            if failure.resets_at is not None:
                entry["resets_at"] = failure.resets_at.isoformat()
        with self._lock:
            self._load()
            providers = self._entries.setdefault(agent_id, {})
            previous = providers.get(provider_id)
            providers[provider_id] = entry
            if previous is not None and {**previous, "at": ""} == {**entry, "at": ""}:
                age = now - _parse_time(previous.get("at"), now)
                if age < timedelta(seconds=_REFRESH_SECONDS):
                    providers[provider_id] = previous
                    return
            self._save()

    def record_error(self, agent_id: str, provider_id: str, message: str) -> None:
        """Note a failed test. Ordinary turns never end here: their task may be the reason."""
        entry = {"state": STATE_ERROR, "at": datetime.now(timezone.utc).isoformat(), "message": message[:300]}
        with self._lock:
            self._load()
            self._entries.setdefault(agent_id, {})[provider_id] = entry
            self._save()

    def get(self, agent_id: str, provider_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._load()
            entry = (self._entries.get(agent_id) or {}).get(provider_id)
            if entry is None:
                return None
            entry = dict(entry)
        if entry.get("state") == KIND_USAGE_LIMIT:
            now = datetime.now(timezone.utc)
            fallback = _parse_time(entry.get("at"), now) + timedelta(hours=_UNKNOWN_LIMIT_HOURS)
            if _parse_time(entry.get("resets_at"), fallback) <= now:
                return None
        return entry

    def forget(self, provider_id: str, agent_id: str | None = None) -> None:
        """Drop what was known, after a new key, a new sign-in or the end of a service."""
        with self._lock:
            self._load()
            changed = False
            for current, providers in self._entries.items():
                if agent_id in (None, current):
                    changed = providers.pop(provider_id, None) is not None or changed
            if changed:
                self._save()


def _parse_time(value: Any, default: datetime) -> datetime:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return default
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


_health: ProviderHealth | None = None


def get_provider_health() -> ProviderHealth:
    global _health
    store = get_provider_store()
    if _health is None or _health.store is not store:
        _health = ProviderHealth(store)
    return _health
