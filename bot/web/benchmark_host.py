"""Web host lifetime for the private benchmark store. No work on import or startup."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.permissions import BenchmarkPermissions
from bot.web.api_common import WebApiError

if TYPE_CHECKING:
    from bot.benchmarks.coordinator import RunCoordinator
    from bot.benchmarks.preflight import Plan
    from bot.benchmarks.records import RunSettings
    from bot.benchmarks.store import BenchmarkStore
    from bot.benchmarks.targets import Target, TargetChoice

_REVISION_SECONDS = 600
_MAX_REVISIONS = 32


@dataclass(frozen=True)
class _Checked:
    owner: str
    alias: str
    identity: str
    plan: Plan
    expires: float


class BenchmarkHost:
    def __init__(self, permissions: BenchmarkPermissions, *, blocked: Callable[[], bool]):
        self.permissions = permissions
        self._blocked = blocked
        self._lock = asyncio.Lock()
        self._store: BenchmarkStore | None = None
        self._coordinator: RunCoordinator | None = None
        self._checking = asyncio.Lock()
        # Plans that passed their check, by the revision that starts them. Lost with the host, on purpose.
        self._checked: dict[str, _Checked] = {}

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
            self._checked.clear()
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

    async def preflight(self, owner: str, alias: str, suite_id: str, question_ids: Sequence[str] | None,
                        chosen: Sequence[TargetChoice], settings: RunSettings) -> dict:
        """Check a plan without sending a prompt or creating the database. Only a ready plan gets a revision."""
        from bot.benchmarks.preflight import check

        identity = self.permissions.require_run(owner, alias)
        store = await self.store()
        async with self._checking:  # Each check starts several programs.
            plan = await check(self.permissions.manager.get_profile(alias), store.bank, suite_id, question_ids, chosen, settings)
        self.permissions.require_run(owner, alias, expected_identity=identity)
        result = {**plan.payload(), "revision": None, "expires_in_seconds": None}
        if plan.ready:
            now = time.monotonic()
            for revision, item in list(self._checked.items()):
                if item.expires <= now or len(self._checked) >= _MAX_REVISIONS:
                    del self._checked[revision]
            revision = secrets.token_urlsafe(24)
            self._checked[revision] = _Checked(owner, alias, identity, plan, now + _REVISION_SECONDS)
            result.update(revision=revision, expires_in_seconds=_REVISION_SECONDS)
        return result

    async def start_checked(self, owner: str, alias: str, revision: str) -> str:
        """Start exactly what was checked, once. Asking again returns the run that was started."""
        from bot.benchmarks.targets import revalidate

        checked = self._checked.get(revision)
        if checked is None or (checked.owner, checked.alias) != (owner, alias) or checked.expires <= time.monotonic():
            raise BenchmarkError("benchmark_preflight_expired", "检查结果已失效，请重新检查")
        self.permissions.require_run(owner, alias, expected_identity=checked.identity)
        store, plan = await self.store(), checked.plan
        bot = self.permissions.manager.get_profile(alias)
        try:
            for target in plan.targets:
                await asyncio.to_thread(revalidate, bot, target)
        except BenchmarkError:
            self._checked.pop(revision, None)
            raise
        run_id = await asyncio.to_thread(
            store.create_run, owner, alias, plan.suite_id, [target.snapshot for target in plan.targets],
            request_key=revision, question_ids=[question.question_id for question in plan.questions],
            settings=plan.settings, expected_identity=checked.identity,
        )
        rows = (await asyncio.to_thread(store.get_run, owner, run_id))["targets"]
        await self.start(owner, run_id, {row["id"]: target for row, target in zip(rows, plan.targets)})
        return run_id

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
