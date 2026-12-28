"""Send the queued questions of durable runs, each once, in calls of their own. Never opens a chat."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from bot.web.api_common import WebApiError
from bot.web.api_service import reserve_bot_chat_slot

from . import accounting
from .adapters.commands import build_command
from .adapters.protocol import Invocation
from .adapters.runner import CliAdapter
from .artifacts import Artifact
from .contracts import Grade, Question
from .errors import BenchmarkError
from .graders import grade
from .records import AttemptMetrics
from .store import BenchmarkStore
from .targets import Target, revalidate
from .workspace import workspace

if TYPE_CHECKING:
    from bot.manager import MultiBotManager
    from bot.models import BotProfile

logger = logging.getLogger(__name__)

_SLOT_BUSY = {"bot_chat_capacity", "chat_catalog_busy"}
_SLOT_RETRY_SECONDS = 2.0
# Every further question to this target would fail the same way.
_TARGET_FAILURES = {"cli_usage_limit", "cli_balance", "cli_auth", "cli_model"}


@dataclass
class _Run:
    owner: str
    run_id: str
    targets: dict[str, Target]
    task: asyncio.Task | None = None
    alias: str = ""
    suite_id: str = ""
    timeout: int | None = None
    user: str = ""
    queue: deque[dict] = field(default_factory=deque)
    dropped: set[str] = field(default_factory=set)
    calls: dict[str, tuple[str, CliAdapter]] = field(default_factory=dict)
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    # Why the host ends the run. Empty when its owner cancelled it, which the store already knows.
    halt: tuple[str, str] | None = None
    again: bool = False


class RunCoordinator:
    """One per host. ``max_concurrency`` bounds the calls of all runs together."""

    def __init__(self, store: BenchmarkStore, manager: MultiBotManager, *, max_concurrency: int = 4):
        self.store = store
        self.manager = manager
        self._admission = asyncio.Semaphore(max_concurrency)
        self._runs: dict[str, _Run] = {}

    def is_busy(self) -> bool:
        return bool(self._runs)

    def start(self, owner: str, run_id: str, targets: dict[str, Target]) -> asyncio.Task:
        """Work on a run until nothing is queued. Call it again to resume a paused run."""
        run = self._runs.get(run_id)
        if run is not None:
            run.again = True
            return run.task
        run = self._runs[run_id] = _Run(owner, run_id, dict(targets))
        run.task = asyncio.create_task(self._drain(run), name=f"benchmark-{run_id}")
        return run.task

    async def cancel(self, owner: str, run_id: str, *, target_id: str | None = None,
                     instance_id: str | None = None) -> None:
        """Stop a run, one target or one question, including calls in progress."""
        await asyncio.to_thread(self.store.request_cancel, owner, run_id, target_id=target_id, instance_id=instance_id)
        run = self._runs.get(run_id)
        if run is None:
            return
        for instance, (target, adapter) in list(run.calls.items()):
            if instance_id in (None, instance) and target_id in (None, target):
                adapter.cancel()
        if target_id is None and instance_id is None:
            run.stopped.set()
            await asyncio.wait([run.task])

    async def close(self) -> None:
        """Host shutdown or storage migration: end every call and record what happened to it."""
        runs = list(self._runs.values())
        for run in runs:
            self._halt(run, "interrupted", "host_interrupted")
        if runs:
            await asyncio.wait([run.task for run in runs])

    def _halt(self, run: _Run, status: str, reason: str) -> None:
        if run.halt is None:
            run.halt = status, reason
        run.stopped.set()
        for _, adapter in list(run.calls.values()):
            adapter.cancel(status, reason)

    async def _drain(self, run: _Run) -> None:
        timer = None
        try:
            while not run.stopped.is_set():
                run.again = False
                state = await asyncio.to_thread(self.store.get_run, run.owner, run.run_id)
                run.queue = deque(item for item in state["instances"] if item["status"] == "queued")
                if state["status"] not in ("queued", "running") or not run.queue:
                    if run.again:
                        continue
                    break
                settings = state["settings"]
                run.alias, run.suite_id, run.timeout = state["anchor_bot_alias"], state["suite_id"], settings["timeout_seconds"]
                run.user = await asyncio.to_thread(self.store.permissions.accounts.username_of, run.owner)
                if timer is None and settings["run_timeout_seconds"]:
                    timer = asyncio.get_running_loop().call_later(
                        settings["run_timeout_seconds"], self._halt, run, "interrupted", "run_timeout",
                    )
                await asyncio.gather(*(self._work(run) for _ in range(settings["concurrency"])))
                # A pause leaves questions queued. Only a new start asks for them again.
                if not run.again:
                    break
        except BenchmarkError as exc:
            self._halt(run, "interrupted", exc.code)
        except Exception:
            logger.exception("模型评测调度失败 %s", run.run_id)
            self._halt(run, "interrupted", "coordinator_failed")
        finally:
            if timer is not None:
                timer.cancel()
            try:
                if run.halt is not None:
                    status, reason = run.halt
                    await asyncio.to_thread(self.store.stop_pending, run.owner, run.run_id, reason, status=status, running=True)
            except Exception:
                # The next start of the host marks what is left as interrupted.
                logger.exception("无法记录模型评测的停止原因 %s", run.run_id)
            finally:
                self._runs.pop(run.run_id, None)

    async def _work(self, run: _Run) -> None:
        """Take questions in their stored order, which alternates between the targets."""
        while run.queue and not run.stopped.is_set():
            item = run.queue.popleft()
            if item["target_id"] in run.dropped:
                continue
            try:
                await self._question(run, item)
            except BenchmarkError as exc:
                # The run may not continue: rights revoked, Bot changed or storage closing.
                self._halt(run, "interrupted", exc.code)
            except Exception:
                logger.exception("模型评测题目处理失败 %s", item["id"])
                self._halt(run, "interrupted", "coordinator_failed")

    def _bot(self, run: _Run) -> BotProfile:
        try:
            return self.manager.get_profile(run.alias)
        except KeyError:
            raise BenchmarkError("benchmark_bot_unavailable", "评测 Bot 已不可用") from None

    async def _question(self, run: _Run, item: dict) -> None:
        """Wait for a place on the host and on the Bot. Nothing is claimed while the Bot is busy."""
        while not run.stopped.is_set():
            async with self._admission:
                with ExitStack() as held:
                    try:
                        held.enter_context(reserve_bot_chat_slot(self.manager, self._bot(run), f"benchmark:{run.run_id}"))
                    except WebApiError as exc:
                        if exc.code not in _SLOT_BUSY:
                            raise BenchmarkError(exc.code, exc.message) from exc
                    else:
                        quota = await self._call(run, item)
                        break
            try:
                await asyncio.wait_for(run.stopped.wait(), _SLOT_RETRY_SECONDS)
            except asyncio.TimeoutError:
                pass
        else:
            return
        if quota is not None and run.halt is None:
            await accounting.record_quota(*quota)

    async def _call(self, run: _Run, item: dict) -> tuple | None:
        """Claim one question and see it through to its result. Only its own answer can be wrong."""
        if run.stopped.is_set() or item["target_id"] in run.dropped:
            return None
        bot = self._bot(run)
        target = run.targets.get(item["target_id"])
        try:
            if target is None:
                raise BenchmarkError("benchmark_target_changed", "评测工具未解析")
            target = await asyncio.to_thread(revalidate, bot, target)
        except BenchmarkError as exc:
            await self._drop(run, item["target_id"], "interrupted", exc.code)
            return None
        if run.stopped.is_set():
            return None
        adapter = CliAdapter(target, lambda _: None)
        run.calls[item["id"]] = item["target_id"], adapter
        try:
            attempt = await asyncio.to_thread(self.store.claim_attempt, run.owner, run.run_id, item["id"])
            if attempt is None:
                return None
            question = await asyncio.to_thread(self.store.bank.question, run.suite_id, item["question_id"])
            invocation, capture = await self._invoke(bot, target, adapter, question, run.timeout or question.timeout_seconds)
        finally:
            del run.calls[item["id"]]
        await accounting.record_cost(target, invocation, attempt_id=attempt, run_id=run.run_id, alias=run.alias, user=run.user)
        result, artifacts = await asyncio.to_thread(self._grade, question, invocation)
        await asyncio.to_thread(self.store.finish_attempt, run.owner, attempt, result,
                                metrics=invocation.metrics, artifacts=artifacts)
        if invocation.metrics.error_code in _TARGET_FAILURES:
            await self._drop(run, item["target_id"], "provider_error", invocation.metrics.error_code)
        return target, capture, invocation

    async def _invoke(self, bot: BotProfile, target: Target, adapter: CliAdapter, question: Question,
                      timeout: float) -> tuple[Invocation, object]:
        invocation = capture = None
        try:
            with workspace(bot.working_dir) as root:
                inputs = await asyncio.to_thread(self.store.bank.inputs, question)
                command = await asyncio.to_thread(build_command, target, inputs, root)
                capture = await accounting.start_quota(target, command)
                invocation = await adapter.run_turn(command, root, f"benchmark.{target.kind}", timeout)
        except (BenchmarkError, OSError, ValueError) as exc:
            logger.warning("模型评测调用未能启动 %s: %s", question.question_id, type(exc).__name__)
            code = exc.code if isinstance(exc, BenchmarkError) else "workspace_failed"
            invocation = invocation or Invocation("sandbox_error", "", AttemptMetrics(error_code=code))
        return invocation, capture

    def _grade(self, question: Question, invocation: Invocation) -> tuple[Grade, list[Artifact]]:
        answer = invocation.answer.encode("utf-8", "replace")
        artifacts = []
        if answer:
            try:
                artifacts.append(Artifact("response.txt", answer))
            except BenchmarkError as exc:
                logger.warning("模型评测回答未保存 %s: %s", question.question_id, exc.code)
        if invocation.status != "completed":
            return Grade.unscored(question, invocation.status, invocation.metrics.error_code or invocation.status), artifacts
        try:
            used_tools = bool(invocation.metrics.tool_count) and question.tool_policy == "no_tools"
            return grade(self.store.bank.grading(question), answer, rule_violation=used_tools), artifacts
        except Exception:
            logger.exception("模型评测评分失败 %s", question.question_id)
            return Grade.unscored(question, "grader_error", "grader_failed"), artifacts

    async def _drop(self, run: _Run, target_id: str, status: str, reason: str) -> None:
        """Leave out the rest of one target. The others continue."""
        run.dropped.add(target_id)
        await asyncio.to_thread(self.store.stop_pending, run.owner, run.run_id, reason, status=status, target_id=target_id)
