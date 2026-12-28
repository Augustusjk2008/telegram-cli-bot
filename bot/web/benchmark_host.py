"""Web host lifetime for the private benchmark store. No work on import or startup."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from bot.benchmarks.permissions import BenchmarkPermissions
from bot.web.api_common import WebApiError

if TYPE_CHECKING:
    from bot.benchmarks.store import BenchmarkStore


class BenchmarkHost:
    def __init__(self, permissions: BenchmarkPermissions, *, blocked: Callable[[], bool]):
        self.permissions = permissions
        self._blocked = blocked
        self._lock = asyncio.Lock()
        self._store: BenchmarkStore | None = None

    def _open(self) -> BenchmarkStore:
        from bot.benchmarks.store import BenchmarkStore

        store = BenchmarkStore(self.permissions, blocked=self._blocked)
        if store.database.path.exists():
            store.interrupt_unfinished()
            store.expire_artifacts()
        return store

    async def store(self) -> BenchmarkStore:
        async with self._lock:
            if self._blocked():
                raise WebApiError(409, "benchmark_storage_busy", "评测存储暂不可用")
            if self._store is None:
                self._store = await asyncio.to_thread(self._open)
            return self._store

    def is_busy(self) -> bool:
        return self._lock.locked() or (self._store is not None and self._store.database.is_busy())

    async def close(self) -> None:
        async with self._lock:
            if self._store is not None:
                await asyncio.to_thread(self._store.database.close)
                self._store = None

    @asynccontextmanager
    async def changing_bot(self, alias: str) -> AsyncIterator[None]:
        """Reserve the alias before removal can touch any history or workspace."""
        alias = alias.strip().lower()
        changing = self.permissions.changing_bots
        if alias in changing:
            raise WebApiError(409, "benchmark_bot_changed", "此 Bot 正在变更")
        changing.add(alias)
        try:
            store = self._store
            if store is not None and await asyncio.to_thread(store.database.bot_busy, alias):
                raise WebApiError(409, "benchmark_run_busy", "此 Bot 有排队或运行中的评测，请先停止或等待完成")
            yield
        finally:
            changing.discard(alias)
