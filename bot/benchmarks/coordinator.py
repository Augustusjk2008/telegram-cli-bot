"""Durable, fair queue for benchmark invocations. The coordinator never owns chat history."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapters.commands import build_command
from .artifacts import Artifact
from .adapters.runner import CliAdapter
from .contracts import Grade
from .errors import BenchmarkError
from .graders import grade, grade_worker_results
from .records import AttemptMetrics
from .store import BenchmarkStore
from .targets import Target, revalidate
from .workspace import workspace


@dataclass
class _Work:
    run_id: str
    instance: dict
    target: Target


class RunCoordinator:
    def __init__(self, store: BenchmarkStore, manager: Any, *, max_concurrency: int = 4):
        self.store = store
        self.manager = manager
        self.max_concurrency = max(1, int(max_concurrency))
        self._tasks: dict[str, asyncio.Task] = {}
        self._admission = asyncio.Semaphore(self.max_concurrency)
        self._stop = asyncio.Event()

    def start(self, owner: str, run_id: str, targets: dict[str, Target]) -> asyncio.Task:
        current = self._tasks.get(run_id)
        if current is not None and not current.done():
            return current
        task = asyncio.create_task(self._run(owner, run_id, targets), name=f"benchmark-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))
        return task

    async def stop(self, owner: str, run_id: str, reason: str = "cancelled") -> None:
        task = self._tasks.get(run_id)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.store.stop_pending(owner, run_id, reason)

    async def close(self, reason: str = "host_interrupted") -> None:
        for run_id, task in list(self._tasks.items()):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            # The owner is read from the run itself. This is host shutdown, so
            # it deliberately does not require the account to remain enabled.
            with self.store.database.transaction() as db:
                row = db.execute("SELECT owner_account_id FROM benchmark_runs WHERE id=?", (run_id,)).fetchone()
            if row:
                self.store.stop_pending(row["owner_account_id"], run_id, reason)

    async def _run(self, owner: str, run_id: str, targets: dict[str, Target]) -> None:
        try:
            while not self._stop.is_set():
                snapshot = self.store.get_run(owner, run_id)
                if snapshot["status"] in {"cancelled", "interrupted", "completed", "incomplete", "paused"}:
                    return
                pending = [item for item in snapshot["instances"] if item["status"] == "queued"]
                if not pending:
                    return
                # Round-robin by target, then stable manifest order.
                by_target = defaultdict(list)
                for item in pending:
                    by_target[item["target_id"]].append(item)
                ordered = []
                while any(by_target.values()):
                    for target_id in sorted(by_target):
                        if by_target[target_id]:
                            ordered.append(by_target[target_id].pop(0))
                limit = min(self.max_concurrency, int(snapshot["settings"].get("concurrency") or 1))
                await asyncio.gather(*(self._invoke(owner, run_id, item, targets[item["target_id"]])
                                       for item in ordered[:limit]))
        except asyncio.CancelledError:
            raise
        except Exception:
            self.store.stop_pending(owner, run_id, "coordinator_failed", status="cli_error")

    async def _invoke(self, owner: str, run_id: str, instance: dict, target: Target) -> None:
        async with self._admission:
            try:
                target = revalidate(self.manager.get_profile(self.store.get_run(owner, run_id)["anchor_bot_alias"]), target)
                attempt = self.store.claim_attempt(owner, run_id, instance["id"])
                if not attempt:
                    return
                question = self.store._bank.question(self.store.get_run(owner, run_id)["suite_id"], instance["question_id"])
                bot = self.manager.get_profile(self.store.get_run(owner, run_id)["anchor_bot_alias"])
                from bot.web.api_service import reserve_bot_chat_slot
                with reserve_bot_chat_slot(self.manager, bot, scope=f"benchmark:{run_id}"):
                  with workspace(bot.working_dir) as root:
                    material = self.store._bank.inputs(question)
                    command = build_command(target, material, root)
                    events = []
                    adapter = CliAdapter(target, events.append)
                    invocation = await adapter.run_turn(
                        command, root, f"benchmark.{target.kind}",
                        int(self.store.get_run(owner, run_id)["settings"].get("timeout_seconds")
                            or question.timeout_seconds),
                    )
                    if invocation.status == "completed":
                        if target.kind in {"exprlang", "ledger"}:
                            result = grade_worker_results(self.store._bank.grading(question), invocation.answer.encode())
                        else:
                            result = grade(self.store._bank.grading(question), invocation.answer.encode(),
                                           rule_violation=bool(invocation.metrics.tool_count and question.tool_policy == "no_tools"))
                    else:
                        result = Grade.unscored(
                            question, invocation.status, invocation.metrics.error_code or invocation.status,
                        )
                    artifacts = []
                    if invocation.answer:
                        artifacts.append(Artifact("response.txt", invocation.answer.encode("utf-8")))
                    for path in sorted((root / "work").iterdir()):
                        if path.is_file() and path.suffix.lower() in {
                            ".txt", ".md", ".py", ".obj", ".json", ".csv", ".svg", ".html",
                            ".png", ".jpeg", ".jpg", ".webp", ".gif", ".css", ".js",
                        }:
                            artifacts.append(Artifact.collect(root / "work", path.name))
                    self.store.finish_attempt(owner, attempt, result, metrics=invocation.metrics, artifacts=artifacts)
            except BenchmarkError as exc:
                if "attempt" in locals() and attempt:
                    self.store.stop_pending(owner, run_id, exc.code, status="sandbox_error")
            except (OSError, ValueError, KeyError):
                if "attempt" in locals() and attempt:
                    self.store.stop_pending(owner, run_id, "coordinator_failed", status="cli_error")
