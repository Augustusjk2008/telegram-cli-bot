"""Web host lifetime for the private benchmark store. No work on import or startup."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from bot.benchmarks.permissions import BenchmarkPermissions
from bot.web.api_common import WebApiError

if TYPE_CHECKING:
    from bot.benchmarks.coordinator import RunCoordinator
    from bot.benchmarks.store import BenchmarkStore
    from bot.benchmarks.targets import Target


class BenchmarkHost:
    def __init__(self, permissions: BenchmarkPermissions, *, blocked: Callable[[], bool]):
        self.permissions = permissions
        self._blocked = blocked
        self._lock = asyncio.Lock()
        self._store: BenchmarkStore | None = None
        self._coordinator: RunCoordinator | None = None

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
        return (self._lock.locked() or (self._coordinator is not None and self._coordinator.is_busy())
                or (self._store is not None and self._store.database.is_busy()))

    async def close(self) -> None:
        async with self._lock:
            try:
                if self._coordinator is not None:
                    await self._coordinator.close()
            finally:
                self._coordinator = None
                if self._store is not None:
                    await asyncio.to_thread(self._store.database.close)
                    self._store = None

    async def coordinator(self) -> RunCoordinator:
        from bot.benchmarks.coordinator import RunCoordinator

        store = await self.store()
        if self._coordinator is None or self._coordinator.store is not store:
            self._coordinator = RunCoordinator(store, self.permissions.manager)
        return self._coordinator

    async def start(self, owner: str, run_id: str, targets: dict[str, Target]) -> asyncio.Task:
        return (await self.coordinator()).start(owner, run_id, targets)

    async def cancel(self, owner: str, run_id: str, *, target_id: str | None = None,
                     instance_id: str | None = None) -> None:
        await (await self.coordinator()).cancel(owner, run_id, target_id=target_id, instance_id=instance_id)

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
