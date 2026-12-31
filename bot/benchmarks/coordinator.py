"""Send the queued questions of durable runs, in calls of their own. Never repeats one by itself or opens a chat."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path

from . import accounting
from .adapters.commands import build_command
from .adapters.diagnostics import error_summary
from .adapters.protocol import RUNNING_TOTALS, Invocation
from .adapters.runner import CliAdapter
from .artifacts import Artifact
from .contracts import PROGRAM_ANSWER, Grade, GradingMaterial, Question
from .errors import BenchmarkError
from .graders import grade, grade_worker_results, written_program
from .records import AttemptMetrics
from .sandbox.docker import DockerError
from .sandbox.project import FILE_TOOLS, PAGE, PROGRAM, PROJECT_TOOLS, Work, changes, open_work, run_checks
from .sessions import KeptSession
from .store import BenchmarkStore
from .targets import Target, renew
from .workspace import clear_leftovers, new_folder, remove_folder

logger = logging.getLogger(__name__)

# Every further question to this target would fail the same way.
_TARGET_FAILURES = {"cli_usage_limit", "cli_balance", "cli_auth", "cli_model"}
# A call may take this many times the limit of its question. From the limit on, its points fall evenly to nothing.
_OVERTIME = 2
# How a model ends its own work on a project early. What it has made by then counts.
_OWN_ENDS = {"model_token_limit"}
# The most that a vendor lets its model write for one answer, thinking included. The settings of a CLI can allow less.
_MOST_OUTPUT = {"deepseek-flash": 393_216, "deepseek-v4.1-flash": 393_216, "deepseek-v4-pro": 393_216}
# A call that ended like this, or by its service or the host, can go on in its session. After any other error the
# session lacks a part of the question or its tools.
_BROKEN_OFF = {"cli_failed", "incomplete_protocol", "model_token_limit"}
# However late a call goes on, it gets this long.
_LEAST_SECONDS = 60
# Each container may use two processors and two gigabytes.
_MAX_CONTAINERS = 2
# The work of an hour is worth another try when Docker does not answer.
_CHECK_AGAIN_SECONDS = (5, 30)
# Hidden checks can run for minutes after the last call. Whoever cancels does not have to wait for them.
_CANCEL_SECONDS = 20


def _kept(duration_ms: int | None, limit: float) -> float:
    """The share of its points that a result keeps after this time."""
    late = ((duration_ms or 0) / 1000 / limit - 1) / (_OVERTIME - 1)
    return round(1 - min(1.0, max(0.0, late)), 4)


def _failed(invocation: Invocation, status: str, reason: str, message: str | None = None) -> Invocation:
    """The call has cost what it has cost, but its result says nothing about the model."""
    return replace(invocation, status=status, metrics=replace(invocation.metrics, error_code=reason, error_summary=message))


def _used_up(target: Target, invocation: Invocation) -> bool:
    """The model wrote as much as it ever can and still had no answer. A limit that was set lower says nothing about it."""
    most = _MOST_OUTPUT.get((target.snapshot.effective_model or "").rsplit("/", 1)[-1].lower())
    metrics = invocation.metrics
    return metrics.error_code == "model_token_limit" and most is not None and (metrics.output_tokens or 0) >= most


def _broke_off(invocation: Invocation) -> bool:
    return invocation.status in {"provider_error", "cancelled", "interrupted"} or (
        invocation.status == "cli_error" and invocation.metrics.error_code in _BROKEN_OFF)


def _joined(before: dict, after: AttemptMetrics, kind: str) -> AttemptMetrics:
    """What a question took in all of its session. Unknown as soon as one part is."""
    tokens = {name: getattr(after, name) for name in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")}
    cost, currency = after.cost_amount, after.cost_currency
    complete = after.usage_complete
    if kind not in RUNNING_TOTALS:
        complete = complete and before["usage_complete"]
        tokens = {name: before[name] + value if complete and None not in (before[name], value) else None
                  for name, value in tokens.items()}
        if cost is not None and before["cost_amount"] is not None and before["cost_currency"] == currency:
            cost = format(Decimal(before["cost_amount"]) + Decimal(cost), "f")
        else:
            cost = currency = None
    return replace(
        after, **tokens, usage_complete=complete, cost_amount=cost, cost_currency=currency,
        first_response_at=before["first_response_at"] or after.first_response_at,
        duration_ms=(before["duration_ms"] or 0) + (after.duration_ms or 0),
        tool_count=(before["tool_count"] or 0) + (after.tool_count or 0),
        tool_categories=tuple(sorted({*before["tool_categories"], *after.tool_categories})),
        identity_mismatch=before["identity_mismatch"] or after.identity_mismatch,
    )


async def _enter(limit: asyncio.Semaphore, stopped: asyncio.Event) -> bool:
    """Wait for a place, but no longer than the run goes on."""
    place, stop = asyncio.ensure_future(limit.acquire()), asyncio.ensure_future(stopped.wait())
    try:
        await asyncio.wait((place, stop), return_when=asyncio.FIRST_COMPLETED)
        return place.done()
    finally:
        for waiting in (place, stop):
            waiting.cancel()  # Means nothing to the one that is done.


def _observed(material: GradingMaterial, project: bytes | None, work: dict[str, bytes]) -> bytes:
    for seconds in _CHECK_AGAIN_SECONDS:
        try:
            return run_checks(material, project, work)
        except DockerError:
            time.sleep(seconds)
    return run_checks(material, project, work)


@dataclass
class _Run:
    # Whoever started or resumed the run. Its calls need the rights of this account and count for it.
    account: str
    run_id: str
    targets: dict[str, Target]
    task: asyncio.Task | None = None
    suite_id: str = ""
    timeout: int | None = None
    user: str = ""
    queue: deque[dict] = field(default_factory=deque)
    dropped: set[str] = field(default_factory=set)
    calls: dict[str, tuple[str, CliAdapter]] = field(default_factory=dict)
    renewing: asyncio.Lock = field(default_factory=asyncio.Lock)
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    # Why the host ends the run. Empty when somebody cancelled it, which the store already knows.
    halt: tuple[str, str] | None = None
    again: bool = False
    # Whether questions continue in the sessions that they still have.
    goes_on: bool = False


class RunCoordinator:
    """One per host. ``max_concurrency`` bounds the calls of all runs together."""

    def __init__(self, store: BenchmarkStore, *, max_concurrency: int = 4):
        self.store = store
        self._admission = asyncio.Semaphore(max_concurrency)
        self._containers = asyncio.Semaphore(_MAX_CONTAINERS)
        # Projects that have a container or wait for one.
        self._projects = 0
        self._runs: dict[str, _Run] = {}

    def is_busy(self) -> bool:
        return bool(self._runs)

    def start(self, account: str, run_id: str, targets: dict[str, Target], *, goes_on: bool = False) -> asyncio.Task:
        """Work on a run until nothing is queued. Call it again once a paused run may go on."""
        run = self._runs.get(run_id)
        if run is not None:
            run.again = True
            return run.task
        run = self._runs[run_id] = _Run(account, run_id, dict(targets), goes_on=goes_on)
        run.task = asyncio.create_task(self._drain(run), name=f"benchmark-{run_id}")
        return run.task

    async def settle(self, run_id: str) -> None:
        """Wait for the end of the work on a run that has nothing left to do."""
        if run := self._runs.get(run_id):
            await asyncio.wait([run.task])

    async def cancel(self, account: str, run_id: str, *, target_id: str | None = None,
                     instance_id: str | None = None) -> None:
        """Stop a run, one target or one question, including calls in progress."""
        await asyncio.to_thread(self.store.request_cancel, account, run_id, target_id=target_id, instance_id=instance_id)
        run = self._runs.get(run_id)
        if run is None:
            return
        for instance, (target, adapter) in list(run.calls.items()):
            if instance_id in (None, instance) and target_id in (None, target):
                adapter.cancel()
        if target_id is None and instance_id is None:
            run.stopped.set()
            await asyncio.wait([run.task], timeout=_CANCEL_SECONDS)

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
                state = await asyncio.to_thread(self.store.get_run, run.account, run.run_id)
                run.queue = deque(item for item in state["instances"] if item["status"] == "queued")
                if state["status"] not in ("queued", "running") or not run.queue:
                    if run.again:
                        continue
                    break
                settings = state["settings"]
                run.suite_id, run.timeout = state["suite_id"], settings["timeout_seconds"]
                run.user = await asyncio.to_thread(self.store.permissions.accounts.username_of, run.account)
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
                    await asyncio.to_thread(self.store.stop_pending, run.run_id, reason, status=status, running=True)
            except Exception:
                # The next start of the host marks what is left as interrupted.
                logger.exception("无法记录模型评测的停止原因 %s", run.run_id)
            finally:
                self._runs.pop(run.run_id, None)
            await asyncio.to_thread(self.store.sessions.forget)
            await asyncio.to_thread(clear_leftovers)

    def _take(self, run: _Run) -> dict:
        """The next question in the stored order, which alternates between the targets.

        While all containers are in use, one that needs none goes first.
        """
        item = run.queue[0]
        if self._projects >= _MAX_CONTAINERS:
            item = next((other for other in run.queue if other["tool_policy"] != PROJECT_TOOLS), item)
        run.queue.remove(item)
        return item

    async def _work(self, run: _Run) -> None:
        while run.queue and not run.stopped.is_set():
            item = self._take(run)
            if item["target_id"] in run.dropped:
                continue
            try:
                await self._question(run, item)
            except BenchmarkError as exc:
                # The run may not continue: rights revoked or storage closing.
                self._halt(run, "interrupted", exc.code)
            except Exception:
                logger.exception("模型评测题目处理失败 %s", item["id"])
                self._halt(run, "interrupted", "coordinator_failed")

    async def _question(self, run: _Run, item: dict) -> None:
        needs_container = item["tool_policy"] == PROJECT_TOOLS
        entered: list[asyncio.Semaphore] = []
        self._projects += needs_container
        try:
            for limit in [self._containers, self._admission] if needs_container else [self._admission]:
                if not await _enter(limit, run.stopped):
                    return
                entered.append(limit)
            quota = await self._call(run, item)
        finally:
            self._projects -= needs_container
            for limit in entered:
                limit.release()
        if quota is not None and run.halt is None:
            await accounting.record_quota(*quota)

    async def _call(self, run: _Run, item: dict) -> tuple | None:
        """Claim one question and see it through to its result. Only its own answer can be wrong."""
        async with run.renewing:  # One after the other, so that a switched CLI is asked only once.
            if run.stopped.is_set() or item["target_id"] in run.dropped:
                return None
            try:
                target = run.targets[item["target_id"]] = await renew(run.targets[item["target_id"]])
            except BenchmarkError as exc:
                await self._drop(run, item["target_id"], "interrupted", exc.code)
                return None
        if run.stopped.is_set():
            return None
        adapter = CliAdapter(target, lambda _: None)
        run.calls[item["id"]] = item["target_id"], adapter
        try:
            kept = await asyncio.to_thread(self.store.sessions.find, item["id"]) if run.goes_on else None
            before = await asyncio.to_thread(self.store.last_attempt, item["id"]) if kept else None
            attempt = await asyncio.to_thread(self.store.claim_attempt, run.account, run.run_id, item["id"],
                                              cli_version=target.snapshot.cli_version, goes_on=kept is not None)
            if attempt is None:
                return None
            question = await asyncio.to_thread(self.store.bank.question, run.suite_id, item["question_id"])
            limit = run.timeout or question.timeout_seconds
            if kept is None:
                await asyncio.to_thread(self.store.sessions.forget, instance_id=item["id"])
            invocation, capture, work = await self._invoke(run, item, target, adapter, question, limit, kept, before)
        finally:
            del run.calls[item["id"]]
        await accounting.record_cost(target, invocation, attempt_id=attempt, run_id=run.run_id, user=run.user)
        result, artifacts = await asyncio.to_thread(self._grade, target, question, invocation, work, limit)
        if kept and kept.written and result.status == "format_error":
            # The model went on where its answer was cut, so only both parts together are one.
            whole = replace(invocation, answer=kept.written + invocation.answer)
            joined = await asyncio.to_thread(self._grade, target, question, whole, work, limit)
            if joined[0].status != "format_error":
                result, artifacts = joined
        await asyncio.to_thread(self.store.finish_attempt, attempt, result,
                                metrics=invocation.metrics, artifacts=artifacts)
        if invocation.metrics.error_code in _TARGET_FAILURES:
            await self._drop(run, item["target_id"], "provider_error", invocation.metrics.error_code)
        return target, capture, invocation

    async def _invoke(
        self, run: _Run, item: dict, target: Target, adapter: CliAdapter, question: Question, limit: float,
        kept: KeptSession | None, before: dict | None,
    ) -> tuple[Invocation, object, dict[str, bytes] | None]:
        """The call, and the files that the model has made if the question gave it tools.

        A call that broke off leaves its folder and session to the store, and with ``kept`` this one goes on there.
        """
        invocation = capture = files = work = root = None
        session, stays = kept.session_id if kept else "", False
        spent = (before["duration_ms"] or 0) / 1000 if before else 0
        limits = [max(_LEAST_SECONDS, seconds - spent) if kept else seconds for seconds in (limit, limit * _OVERTIME)]
        try:
            root = kept.root if kept else await asyncio.to_thread(new_folder)
            await asyncio.to_thread(self.store.sessions.release, item["id"])
            inputs = await asyncio.to_thread(self.store.bank.inputs, question)
            try:
                work = await asyncio.to_thread(open_work, question, inputs, root, *limits, kept is not None)
                command = await asyncio.to_thread(build_command, target, inputs, root, work and work.server,
                                                  kept.session_id if kept else "")
                capture = await accounting.start_quota(target, command)
                invocation = await adapter.run_turn(command, root, f"benchmark.{target.kind}", limits[1], keep=True)
                session = invocation.session_id or session
                timed_out = invocation.status == "model_timeout"
                if not work and _used_up(target, invocation):
                    invocation = replace(invocation, status="model_exhausted")
                if before:
                    invocation = replace(invocation, metrics=_joined(before, invocation.metrics, target.kind))
                if work and (invocation.status == "completed" or timed_out or invocation.metrics.error_code in _OWN_ENDS):
                    if not await asyncio.to_thread(work.was_opened):
                        invocation = _failed(invocation, "cli_error", "tools_unavailable")
                    elif not timed_out:  # Otherwise its work is worth nothing any more.
                        files = await asyncio.to_thread(work.collect)
                elif session and _broke_off(invocation):
                    stays = work is None or await asyncio.to_thread(self._saved, work, root)
            finally:
                if work:
                    await asyncio.to_thread(work.close)
        except (BenchmarkError, OSError, ValueError) as exc:
            logger.warning("模型评测调用未能完成 %s: %s", question.question_id, type(exc).__name__)
            code, message = (exc.code, exc.message) if isinstance(exc, BenchmarkError) else ("workspace_failed", error_summary(str(exc), {}))
            if invocation is None:
                metrics = AttemptMetrics(error_code=code, error_summary=message)
                if before:  # The model was not asked, so the session is as it was.
                    nothing = replace(metrics, input_tokens=0, cached_input_tokens=0, output_tokens=0, reasoning_tokens=0, usage_complete=True)
                    metrics, stays = _joined(before, nothing, target.kind), True
                invocation = Invocation("sandbox_error", "", metrics)
            elif work and files is None:
                invocation = _failed(invocation, "sandbox_error", code, message)
        finally:
            if root is not None:
                await asyncio.to_thread(self._leave, KeptSession(
                    run.run_id, item["id"], target.kind, session, str(root), target.executable,
                    (kept.written if kept else "") + (invocation.written if invocation else "")), stays)
        return invocation, capture, files

    @staticmethod
    def _saved(work: Work, root: Path) -> bool:
        try:
            work.save(root)
            return True
        except (BenchmarkError, OSError) as exc:
            logger.warning("无法保留项目的进度: %s", type(exc).__name__)
            return False

    def _leave(self, session: KeptSession, stays: bool) -> None:
        """Keep a session that broke off. Delete every other one with its folder."""
        if stays:
            try:
                self.store.sessions.keep(session)
                return
            except OSError as exc:
                logger.warning("无法保留模型评测的会话: %s", type(exc).__name__)
        session.forget()

    def _grade(self, target: Target, question: Question, invocation: Invocation,
               work: dict[str, bytes] | None, limit: float) -> tuple[Grade, list[Artifact]]:
        answer = invocation.answer.encode("utf-8", "replace")
        artifacts = []

        def keep(name: str, data: bytes) -> None:
            if data:
                try:
                    artifacts.append(Artifact(name, data))
                except BenchmarkError as exc:
                    logger.warning("模型评测回答未保存 %s: %s", question.question_id, exc.code)

        keep("response.txt", answer)
        if invocation.status in ("model_timeout", "model_exhausted"):
            return Grade.failed(question, invocation.metrics.error_code or "question_timeout"), artifacts
        if invocation.status != "completed" and not work:
            return Grade.unscored(question, invocation.status, invocation.metrics.error_code or invocation.status), artifacts
        kept = _kept(invocation.metrics.duration_ms, limit)

        def in_time(result: Grade) -> Grade:
            return result if kept == 1 else result.late(kept)

        try:
            material = self.store.bank.grading(question)
            if question.tool_policy == PROJECT_TOOLS:
                project = self.store.bank.inputs(question).project
                keep("changes.diff", changes(project, work))
                return in_time(grade_worker_results(material, _observed(material, project, work))), artifacts
            if question.tool_policy == FILE_TOOLS:
                page = work.get(PAGE, b"")
                keep(PAGE, page)
                return in_time(grade(material, page)), artifacts
            violation = bool(invocation.metrics.tool_count)
            if question.output_type == PROGRAM_ANSWER:
                program = written_program(invocation.answer)
                results = _observed(material, None, {PROGRAM: program}) if program else b"{}"
                return in_time(grade_worker_results(material, results, rule_violation=violation)), artifacts
            return in_time(grade(material, answer, rule_violation=violation)), artifacts
        except DockerError as exc:
            # The work is lost with its container, so the question has to be asked again.
            return Grade.unscored(question, "sandbox_error", exc.code), artifacts
        except Exception:
            logger.exception("模型评测评分失败 %s", question.question_id)
            return Grade.unscored(question, "grader_error", "grader_failed"), artifacts

    async def _drop(self, run: _Run, target_id: str, status: str, reason: str) -> None:
        """Leave out the rest of one target. The others continue."""
        run.dropped.add(target_id)
        await asyncio.to_thread(self.store.stop_pending, run.run_id, reason, status=status, target_id=target_id)
