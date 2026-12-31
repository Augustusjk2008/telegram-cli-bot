"""Web host lifetime for the benchmark store that all accounts share. No work on import or startup."""

from __future__ import annotations

import asyncio
import logging
import secrets
import threading
import time
from collections.abc import Callable, Collection, Sequence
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

logger = logging.getLogger(__name__)

_REVISION_SECONDS = 600
_MAX_REVISIONS = 32


@dataclass(frozen=True)
class _Checked:
    account: str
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
        self._download: asyncio.Task | None = None
        self._download_stopped = threading.Event()
        self._download_error: str | None = None

    def _open(self) -> BenchmarkStore:
        from bot.benchmarks.sandbox import docker
        from bot.benchmarks.store import BenchmarkStore

        store = BenchmarkStore(self.permissions, blocked=self._blocked)
        if store.database.path.exists():
            if store.interrupt_unfinished():
                docker.remove_leftovers()
            store.expire_artifacts()
        store.sessions.forget()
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
            self._download_stopped.set()
            try:
                if self._download is not None:
                    await self._download
                if self._coordinator is not None:
                    await self._coordinator.close()
            finally:
                self._download, self._download_stopped = None, threading.Event()
                self._coordinator = None
                if self._store is not None:
                    await asyncio.to_thread(self._store.database.close)
                    self._store = None

    async def coordinator(self) -> RunCoordinator:
        from bot.benchmarks.coordinator import RunCoordinator

        store = await self.store()
        if self._coordinator is None or self._coordinator.store is not store:
            self._coordinator = RunCoordinator(store)
        return self._coordinator

    async def cli_options(self, account: str) -> dict[str, dict | None]:
        """What each CLI of this computer offers. None for one that cannot tell, so that the others still can."""
        from bot.benchmarks.targets import SUPPORTED, cli_options

        await asyncio.to_thread(self.permissions.require_run, account)
        return dict(zip(SUPPORTED, await asyncio.gather(*(asyncio.to_thread(cli_options, kind) for kind in SUPPORTED))))

    async def sandbox(self, account: str) -> dict:
        """Whether projects can run on this computer, and how the download of what they need is going."""
        from bot.benchmarks.sandbox import docker

        await asyncio.to_thread(self.permissions.require_run, account)
        downloading = self._download is not None and not self._download.done()
        state = "no_image" if downloading else (await asyncio.to_thread(docker.inspect)).state
        return {"state": state, "downloading": downloading, "error": self._download_error}

    async def download_sandbox(self, account: str) -> dict:
        """Goes on without the page. A second request joins the first one."""
        await asyncio.to_thread(self.permissions.require_run, account)
        if self._download is None or self._download.done():
            self._download_error = None
            self._download = asyncio.create_task(self._pull(), name="benchmark-sandbox")
        return await self.sandbox(account)

    async def _pull(self) -> None:
        from bot.benchmarks.sandbox import docker

        try:
            await asyncio.to_thread(docker.pull, self._download_stopped)
        except BenchmarkError as exc:
            self._download_error = exc.message
        except OSError:
            logger.exception("无法下载项目题的运行环境")
            self._download_error = "运行环境下载失败"

    async def preflight(self, account: str, suite_id: str, question_ids: Sequence[str] | None,
                        chosen: Sequence[TargetChoice], settings: RunSettings) -> dict:
        """Check a plan without sending a prompt or creating the database. Only a ready plan gets a revision."""
        from bot.benchmarks.preflight import check

        self.permissions.require_run(account)
        store = await self.store()
        async with self._checking:  # Each check starts several programs.
            plan = await check(store.bank, suite_id, question_ids, chosen, settings)
        self.permissions.require_run(account)
        result = {**plan.payload(), "revision": None, "expires_in_seconds": None}
        if plan.ready:
            now = time.monotonic()
            for revision, item in list(self._checked.items()):
                if item.expires <= now or len(self._checked) >= _MAX_REVISIONS:
                    del self._checked[revision]
            revision = secrets.token_urlsafe(24)
            self._checked[revision] = _Checked(account, plan, now + _REVISION_SECONDS)
            result.update(revision=revision, expires_in_seconds=_REVISION_SECONDS)
        return result

    async def start_checked(self, account: str, revision: str) -> str:
        """Start exactly what was checked, once. Asking again returns the run that was started."""
        from bot.benchmarks.targets import renew

        checked = self._checked.get(revision)
        if checked is None or checked.account != account or checked.expires <= time.monotonic():
            raise BenchmarkError("benchmark_preflight_expired", "检查结果已失效，请重新检查")
        self.permissions.require_run(account)
        store, plan = await self.store(), checked.plan
        try:
            targets = [await renew(target) for target in plan.targets]
        except BenchmarkError:
            self._checked.pop(revision, None)
            raise
        run_id = await asyncio.to_thread(
            store.create_run, account, plan.suite_id, [target.snapshot for target in targets],
            request_key=revision, question_ids=[question.question_id for question in plan.questions],
            settings=plan.settings,
        )
        rows = (await asyncio.to_thread(store.get_run, account, run_id))["targets"]
        await self.start(account, run_id, {row["id"]: target for row, target in zip(rows, targets)})
        return run_id

    async def resume(self, account: str, run_id: str, *, goes_on: bool = False, concurrency: int | None = None,
                     only: Collection[str] | None = None) -> None:
        """Ask again what a finished run has no answer to. Every answer stays, right or wrong.

        ``only`` names the questions to ask, by their IDs in the run. The others can wait for another time.
        With ``goes_on``, a question whose session is still there continues in it. The others start over.
        A target that cannot run now keeps its questions for later, and the others go on.
        """
        from bot.benchmarks.bank.registry import RESUMABLE
        from bot.benchmarks.preflight import Issue, check
        from bot.benchmarks.records import RunSettings
        from bot.benchmarks.store import RESUMED
        from bot.benchmarks.targets import stored_target

        await asyncio.to_thread(self.permissions.require_run, account)
        store = await self.store()
        run = await asyncio.to_thread(store.get_run, account, run_id)
        if run["finished_at"] is None:
            return
        if run["suite_id"] not in RESUMABLE:
            raise BenchmarkError("benchmark_suite_retired", "旧题集的评测不能继续")
        open_questions = [item for item in run["instances"] if item["status"] in RESUMED and (only is None or item["id"] in only)]
        if not open_questions:
            raise BenchmarkError("benchmark_nothing_to_resume", "没有可以继续的题目")
        waiting = {item["target_id"] for item in open_questions}
        stored = {row["id"]: stored_target(row) for row in run["targets"] if row["id"] in waiting}
        async with self._checking:
            plan = await check(
                store.bank, run["suite_id"], list(dict.fromkeys(item["question_id"] for item in open_questions)),
                list(dict.fromkeys(choice for choice, _ in stored.values())), RunSettings(**run["settings"]),
            )
        if plan.problems:
            raise BenchmarkError(plan.problems[0].code, plan.problems[0].message)
        reports = {report.choice: report for report in plan.reports}
        ready, refused = {}, {}
        for target_id, (choice, fingerprint) in stored.items():
            report = reports[choice]
            if report.problems:
                refused[target_id] = report.problems[0]
            elif report.target.snapshot.fingerprint != fingerprint:
                refused[target_id] = Issue("benchmark_target_changed", "服务、模型或配置已变更")
            else:
                ready[target_id] = report.target
        if not ready:
            messages = dict.fromkeys(issue.message for issue in refused.values())
            raise BenchmarkError(next(iter(refused.values())).code, "；".join(messages))
        await (await self.coordinator()).settle(run_id)
        if await asyncio.to_thread(
            store.resume_run, account, run_id, {key: target.snapshot.capabilities for key, target in ready.items()},
            {key: issue.code for key, issue in refused.items()}, concurrency=concurrency, only=only,
        ):
            await self.start(account, run_id, ready, goes_on=goes_on)

    async def start(self, account: str, run_id: str, targets: dict[str, Target], *, goes_on: bool = False) -> asyncio.Task:
        return (await self.coordinator()).start(account, run_id, targets, goes_on=goes_on)

    async def cancel(self, account: str, run_id: str, *, target_id: str | None = None,
                     instance_id: str | None = None) -> None:
        await (await self.coordinator()).cancel(account, run_id, target_id=target_id, instance_id=instance_id)
