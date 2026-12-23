from __future__ import annotations

import asyncio
import copy
import hashlib
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from bot.cluster import ClusterToolError
from bot.cluster.config import MODEL_TIER_KEYS, ClusterExecutionSnapshot, ClusterLeader, resolve_cluster_execution
from bot.cluster.tier_selection import check_tier_revision
from bot.models import BotProfile


@dataclass(frozen=True)
class ClusterRunRequest:
    bot_alias: str
    user_id: int
    profile: BotProfile
    execution_mode: str = "cli"
    mentions: list[dict[str, Any]] = field(default_factory=list)
    allow_unsafe_cli: bool = False
    main_conversation_id: str = ""
    team_revision: int = 0
    team: dict[str, Any] | None = None
    # Account the run's cost statistics are attributed to; refreshed by every main turn.
    cost_user: str = ""
    # Named Web chat that owns the main conversation; empty for the default chat.
    parent_session_id: str = ""


@dataclass(frozen=True)
class AskAgentRequest:
    agent_id: str
    message: str
    model_tier: str
    timeout_seconds: int
    allow_write: bool
    role_name: str = ""
    responsibility: str = ""
    team_revision: int = 0
    assignment_revision: int = 0
    execution: ClusterExecutionSnapshot | None = None


@dataclass
class ClusterAgentTaskMessage:
    sequence: int
    task_id: str
    agent_id: str
    kind: str
    content: str
    created_at: str


@dataclass
class ClusterAgentTask:
    task_id: str
    agent_id: str
    message: str
    model_tier: str
    timeout_seconds: int
    allow_write: bool
    role_name: str
    responsibility: str
    team_revision: int
    assignment_revision: int
    execution_mode: str
    allow_unsafe_cli: bool
    profile: BotProfile
    status: str
    created_at: str
    started_at: str = ""
    completed_at: str = ""
    output: str = ""
    error: str = ""
    messages: list[ClusterAgentTaskMessage] = field(default_factory=list)
    execution: ClusterExecutionSnapshot | None = None
    parent_conversation_id: str = ""
    parent_turn_id: str = ""
    parent_generation: int = 0
    wakeup_pending: bool = False
    wakeup_sent: bool = False
    # The main agent already read this terminal result, so no completion notice is needed.
    result_observed: bool = False
    # Cost statistics account snapshotted from the run when the task was queued.
    cost_user: str = ""

    @property
    def execution_snapshot(self) -> ClusterExecutionSnapshot | None:
        return self.execution


@dataclass
class ClusterParentState:
    """Main-agent bookkeeping for one main conversation, shared by all of its run_ids."""

    generation: int = 0
    request_id: str = ""
    tier_editor: str = field(default="", repr=False)


@dataclass
class ClusterRun:
    run_id: str
    bot_alias: str
    user_id: int
    execution_mode: str
    status: str
    profile: BotProfile
    mentions: list[dict[str, Any]]
    allow_unsafe_cli: bool
    main_conversation_id: str
    team_revision: int
    team: dict[str, Any]
    started_at: str
    updated_at: str
    events: list[dict[str, Any]] = field(default_factory=list)
    tasks: dict[str, ClusterAgentTask] = field(default_factory=dict)
    _next_message_sequence: int = 1
    _agent_message_read_sequence: int = 0
    message_condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    pending_parent_wakeup_task_ids: set[str] = field(default_factory=set)
    parent_wakeup_task: asyncio.Task | None = None
    cost_user: str = ""
    # Named Web chat that owns the main conversation; empty for the default chat.
    parent_session_id: str = ""


def derive_cluster_run_id(main_conversation_id: str, team_revision: int) -> str:
    conversation_id = str(main_conversation_id or "").strip()
    if not conversation_id:
        raise ValueError("main_conversation_id 不能为空")
    revision = max(0, int(team_revision or 0))
    digest = hashlib.sha256(f"{conversation_id}\0{revision}".encode("utf-8")).hexdigest()
    return f"clr_{digest[:12]}"


def _bool(value: Any) -> bool:
    return bool(value)


def _int(value: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


_task_change_listener: Callable[[str], None] | None = None


def set_task_change_listener(listener: Callable[[str], None] | None) -> None:
    """Register a callback that receives the Bot alias whenever a child task changes state."""
    global _task_change_listener
    _task_change_listener = listener


def _notify_task_changed(run: "ClusterRun") -> None:
    listener = _task_change_listener
    if listener is None:
        return
    try:
        listener(str(run.bot_alias or ""))
    except Exception:  # pragma: no cover - observers must not affect task bookkeeping
        pass


class ClusterRuntime:
    def __init__(self) -> None:
        self._runs: dict[str, ClusterRun] = {}
        # run_ids re-keyed in place by a team extend map to their live successor.
        self._run_aliases: dict[str, str] = {}
        self._parents: dict[str, ClusterParentState] = {}

    @staticmethod
    def _now_iso() -> str:
        return datetime.now().astimezone().isoformat()

    def start_run(self, request: ClusterRunRequest) -> ClusterRun:
        self.cleanup_finished_runs()
        return self._create_run(request, f"clr_{uuid.uuid4().hex[:12]}")

    def ensure_run(self, request: ClusterRunRequest, run_id: str) -> ClusterRun:
        normalized_run_id = str(run_id or "").strip()
        if not normalized_run_id:
            raise ValueError("run_id 不能为空")
        self.cleanup_finished_runs()
        run = self.get_run(normalized_run_id)
        if run is None:
            return self._create_run(request, normalized_run_id)
        expected_identity = (
            str(request.bot_alias or "").strip().lower(),
            int(request.user_id),
            str(request.main_conversation_id or "").strip(),
            max(0, int(request.team_revision or 0)),
            str(request.parent_session_id or "").strip(),
        )
        actual_identity = (
            str(run.bot_alias or "").strip().lower(),
            int(run.user_id),
            str(run.main_conversation_id or "").strip(),
            max(0, int(run.team_revision or 0)),
            str(run.parent_session_id or "").strip(),
        )
        if actual_identity != expected_identity:
            raise ClusterToolError("cluster_run_conflict", "run_id 与当前主会话或编组版本不匹配")

        run.execution_mode = str(request.execution_mode or "cli").strip().lower() or "cli"
        run.profile = copy.deepcopy(request.profile)
        run.mentions = [dict(item) for item in request.mentions]
        run.allow_unsafe_cli = bool(request.allow_unsafe_cli)
        run.team = copy.deepcopy(request.team) if isinstance(request.team, dict) else {"version": 1, "assignments": []}
        run.cost_user = str(request.cost_user or "").strip()
        run.status = "running"
        run.updated_at = self._now_iso()
        return run

    def _create_run(self, request: ClusterRunRequest, run_id: str) -> ClusterRun:
        now = self._now_iso()
        run = ClusterRun(
            run_id=run_id,
            bot_alias=request.bot_alias,
            user_id=request.user_id,
            execution_mode=str(request.execution_mode or "cli").strip().lower() or "cli",
            status="running",
            profile=copy.deepcopy(request.profile),
            mentions=[dict(item) for item in request.mentions],
            allow_unsafe_cli=bool(request.allow_unsafe_cli),
            main_conversation_id=str(request.main_conversation_id or "").strip(),
            team_revision=max(0, int(request.team_revision or 0)),
            team=copy.deepcopy(request.team) if isinstance(request.team, dict) else {"version": 1, "assignments": []},
            started_at=now,
            updated_at=now,
            events=[{"kind": "run_started", "created_at": now}],
            cost_user=str(request.cost_user or "").strip(),
            parent_session_id=str(request.parent_session_id or "").strip(),
        )
        self._runs[run.run_id] = run
        return run

    def resolve_run_id(self, run_id: str) -> str:
        """Return the live run_id, following in-place re-keys from older team revisions."""
        current = str(run_id or "").strip()
        seen: set[str] = set()
        while current not in self._runs and current in self._run_aliases and current not in seen:
            seen.add(current)
            current = self._run_aliases[current]
        return current

    def get_run(self, run_id: str) -> ClusterRun | None:
        return self._runs.get(self.resolve_run_id(run_id))

    def _run(self, run_id: str) -> ClusterRun:
        return self._runs[self.resolve_run_id(run_id)]

    def rekey_run(
        self,
        run_id: str,
        new_run_id: str,
        *,
        profile: BotProfile,
        team: dict[str, Any],
        team_revision: int,
    ) -> ClusterRun:
        """Move a live run to a new team revision without dropping its queued/running tasks.

        Running child tasks keep addressing the old run_id, which stays as an alias, so their
        progress, results and completion wakeups land in the run the main agent now polls.
        """
        run = self._run(run_id)
        target = str(new_run_id or "").strip()
        if not target:
            raise ValueError("run_id 不能为空")
        existing = self._runs.get(target)
        if existing is not None and existing is not run:
            raise ClusterToolError("cluster_run_conflict", "run_id 与当前主会话或编组版本不匹配")
        previous = run.run_id
        if previous != target:
            self._runs.pop(previous, None)
            self._runs[target] = run
            self._run_aliases.pop(target, None)
            for alias, successor in list(self._run_aliases.items()):
                if successor == previous:
                    self._run_aliases[alias] = target
            self._run_aliases[previous] = target
        run.run_id = target
        run.profile = copy.deepcopy(profile)
        run.team = copy.deepcopy(team) if isinstance(team, dict) else {"version": 1, "assignments": []}
        run.team_revision = max(0, int(team_revision or 0))
        run.status = "running"
        run.updated_at = self._now_iso()
        return run

    def rename_bot_alias(self, old_alias: str, new_alias: str) -> None:
        previous = str(old_alias or "").strip().lower()
        current = str(new_alias or "").strip().lower()
        if not previous or not current or previous == current:
            return
        for run in self._runs.values():
            if str(run.bot_alias or "").strip().lower() != previous:
                continue
            run.bot_alias = current
            run.profile.alias = current
            run.updated_at = self._now_iso()

    def get_team_assignment(self, run_id: str, agent_id: str) -> dict[str, Any] | None:
        run = self._run(run_id)
        assignment = self._team_assignment(run, str(agent_id or "").strip().lower())
        return copy.deepcopy(assignment) if assignment is not None else None

    def update_run_team(self, run_id: str, team: dict[str, Any], team_revision: int) -> ClusterRun:
        run = self._run(run_id)
        run.team = copy.deepcopy(team)
        run.team_revision = max(0, int(team_revision or 0))
        run.updated_at = self._now_iso()
        return run

    def has_pending_tasks(
        self,
        *,
        bot_alias: str,
        user_id: int | None = None,
        main_conversation_id: str = "",
        parent_session_id: str | None = None,
    ) -> bool:
        alias = str(bot_alias or "").strip()
        conversation_id = str(main_conversation_id or "").strip()
        # Chat store workers call this too; iterate snapshots the event loop cannot resize.
        return any(
            task.status in {"queued", "running"}
            for run in list(self._runs.values())
            if run.bot_alias == alias
            and (user_id is None or run.user_id == user_id)
            and (not conversation_id or run.main_conversation_id == conversation_id)
            and (parent_session_id is None or run.parent_session_id == parent_session_id)
            for task in list(run.tasks.values())
        )

    def tasks_snapshot(self, user_id: int) -> list[tuple[ClusterRun, ClusterAgentTask]]:
        """Every known task with its run; worker threads call this while the event loop adds tasks."""
        return [
            (run, task)
            for run in list(self._runs.values()) if run.user_id == user_id
            for task in list(run.tasks.values())
        ]

    def parent_session_runs(self, bot_alias: str, user_id: int, parent_session_id: str) -> list[ClusterRun]:
        """Runs whose main conversations belong to one named Web chat."""
        alias = str(bot_alias or "").strip()
        session_id = str(parent_session_id or "").strip()
        if not session_id:
            return []
        return [
            run
            for run in list(self._runs.values())
            if run.bot_alias == alias and run.user_id == user_id and run.parent_session_id == session_id
        ]

    def unload_bot_runs(self, bot_alias: str) -> list[str]:
        if self.has_pending_tasks(bot_alias=bot_alias):
            raise ValueError("当前 Bot 有集群任务运行中，先终止或等待完成后再归档")
        run_ids = [run.run_id for run in self._runs.values() if run.bot_alias == bot_alias]
        for run_id in run_ids:
            self._runs.pop(run_id, None)
        self._prune_parent_states()
        return run_ids

    def find_active_run(
        self,
        bot_alias: str,
        user_id: int,
        main_conversation_id: str = "",
    ) -> ClusterRun | None:
        self.cleanup_finished_runs()
        alias = str(bot_alias or "").strip()
        conversation_id = str(main_conversation_id or "").strip()
        active_runs = [
            run
            for run in self._runs.values()
            if run.bot_alias == alias
            and run.user_id == user_id
            and (not conversation_id or run.main_conversation_id == conversation_id)
            and (
                run.status == "running"
                or any(task.status in {"queued", "running"} for task in run.tasks.values())
            )
        ]
        active_runs.sort(key=lambda item: item.updated_at or item.started_at, reverse=True)
        return active_runs[0] if active_runs else None

    def append_event(self, run_id: str, event: dict[str, Any]) -> None:
        run = self._run(run_id)
        item = {"created_at": self._now_iso(), **dict(event)}
        run.events.append(item)
        run.updated_at = item["created_at"]
        if str(item.get("kind") or "").startswith("agent_task_"):
            _notify_task_changed(run)

    def finish_run(self, run_id: str, status: str = "completed") -> None:
        run = self.get_run(run_id)
        if run is None:
            return
        if run.status == "cancelled" and status != "cancelled":
            return
        now = self._now_iso()
        run.status = status
        run.updated_at = now
        run.events.append({"kind": "run_finished", "status": status, "created_at": now})

    def retire_run(self, run_id: str, status: str = "completed") -> None:
        self.finish_run(run_id, status)

    def cleanup_finished_runs(self, *, keep_latest: int = 50) -> None:
        finished = [
            run
            for run in self._runs.values()
            if run.status in {"completed", "failed", "error", "cancelled"}
            and all(task.status in {"completed", "failed", "cancelled"} for task in run.tasks.values())
        ]
        finished.sort(key=lambda item: item.updated_at, reverse=True)
        for run in finished[keep_latest:]:
            self._runs.pop(run.run_id, None)
        self._prune_parent_states()

    def _prune_parent_states(self) -> None:
        for alias in [alias for alias in self._run_aliases if self.resolve_run_id(alias) not in self._runs]:
            self._run_aliases.pop(alias, None)
        live_conversations = {str(run.main_conversation_id or "").strip() for run in self._runs.values()}
        for conversation_id in list(self._parents):
            if conversation_id not in live_conversations:
                self._parents.pop(conversation_id, None)

    def conversation_runs(self, main_conversation_id: str) -> list[ClusterRun]:
        conversation_id = str(main_conversation_id or "").strip()
        if not conversation_id:
            return []
        return [run for run in self._runs.values() if run.main_conversation_id == conversation_id]

    def parent_generation(self, main_conversation_id: str) -> int:
        state = self._parents.get(str(main_conversation_id or "").strip())
        return state.generation if state is not None else 0

    def tier_editor(self, run_id: str) -> str:
        run = self.get_run(run_id)
        parent = self._parents.get(run.main_conversation_id) if run else None
        return parent.tier_editor if parent else ""

    def begin_parent_request(
        self, main_conversation_id: str, request_id: str = "", *, allow_tier_edit: bool = False,
    ) -> int:
        """Start a new user request; children from earlier requests no longer wake the main agent.

        Endless-mode attempts share one request_id, so they stay in the same request.
        """
        conversation_id = str(main_conversation_id or "").strip()
        if not conversation_id:
            return 0
        state = self._parents.setdefault(conversation_id, ClusterParentState())
        if not allow_tier_edit:
            state.tier_editor = ""
        elif not state.tier_editor:
            state.tier_editor = secrets.token_urlsafe(32)
        normalized_request_id = str(request_id or "").strip()
        if normalized_request_id and normalized_request_id == state.request_id:
            return state.generation
        state.generation += 1
        state.request_id = normalized_request_id
        return state.generation

    def mark_results_observed(self, run_id: str, task_ids: Iterable[str]) -> None:
        """Record terminal results the main agent has read; they no longer need a completion notice."""
        run = self.get_run(run_id)
        if run is None:
            return
        for task_id in task_ids:
            task = run.tasks.get(str(task_id or "").strip())
            if task is not None and task.status in {"completed", "failed", "cancelled"}:
                task.result_observed = True

    def parent_wakeup_eligible(self, run: ClusterRun, task: ClusterAgentTask) -> bool:
        """A finished child of the latest request wakes the main agent until its result is read."""
        conversation_id = str(run.main_conversation_id or "").strip()
        return bool(
            conversation_id
            and not task.wakeup_sent
            and not task.result_observed
            and task.status in {"completed", "failed"}
            and str(task.parent_conversation_id or "").strip() == conversation_id
            and task.parent_generation == self.parent_generation(conversation_id)
        )

    def adopt_unfinished_tasks(self, run_id: str, task_ids: list[str] | None = None) -> None:
        """Move unfinished tasks the main agent checked on into its latest request."""
        run = self.get_run(run_id)
        if run is None:
            return
        generation = self.parent_generation(run.main_conversation_id)
        selected_ids = {str(item) for item in task_ids or [] if str(item).strip()}
        for task in run.tasks.values():
            if task.status in {"queued", "running"} and (not selected_ids or task.task_id in selected_ids):
                task.parent_generation = generation

    def create_agent_task(
        self,
        run_id: str,
        request: AskAgentRequest,
        *,
        execution_profile: BotProfile | None = None,
        leader: ClusterLeader | None = None,
        parent_conversation_id: str = "",
        parent_turn_id: str = "",
    ) -> ClusterAgentTask:
        run = self._run(run_id)
        now = self._now_iso()
        profile = execution_profile or run.profile
        execution = request.execution or resolve_cluster_execution(
            profile,
            request.model_tier,
            execution_mode=run.execution_mode,
            leader=leader,
        )
        task = ClusterAgentTask(
            task_id=f"clt_{uuid.uuid4().hex[:12]}",
            agent_id=request.agent_id,
            message=request.message,
            model_tier=request.model_tier,
            timeout_seconds=request.timeout_seconds,
            allow_write=request.allow_write,
            role_name=request.role_name,
            responsibility=request.responsibility,
            team_revision=request.team_revision,
            assignment_revision=request.assignment_revision,
            execution_mode=execution.execution_mode,
            allow_unsafe_cli=run.allow_unsafe_cli,
            profile=copy.deepcopy(profile),
            status="queued",
            created_at=now,
            execution=copy.deepcopy(execution),
            parent_conversation_id=str(parent_conversation_id or "").strip(),
            parent_turn_id=str(parent_turn_id or "").strip(),
            parent_generation=self.parent_generation(run.main_conversation_id),
            cost_user=run.cost_user,
        )
        run.tasks[task.task_id] = task
        run.events.append({
            "kind": "agent_task_created",
            "task_id": task.task_id,
            "agent_id": task.agent_id,
            "model_tier": task.model_tier,
            "cli_type": execution.cli_type,
            "execution_mode": execution.execution_mode,
            "message_preview": task.message[:120],
            "created_at": now,
        })
        run.updated_at = now
        _notify_task_changed(run)
        return task

    def mark_agent_task_running(self, run_id: str, task_id: str) -> ClusterAgentTask:
        task = self._run(run_id).tasks[str(task_id)]
        now = self._now_iso()
        task.status = "running"
        task.started_at = now
        self.append_event(run_id, {"kind": "agent_task_started", "task_id": task.task_id, "agent_id": task.agent_id})
        return task

    def append_agent_task_message(
        self,
        run_id: str,
        task_id: str,
        *,
        kind: str,
        content: str,
    ) -> ClusterAgentTaskMessage | None:
        run = self._run(run_id)
        task = run.tasks[str(task_id)]
        normalized_kind = str(kind or "").strip().lower()
        if normalized_kind not in {"progress", "final"}:
            return None
        normalized_content = str(content or "").strip()
        if not normalized_content:
            return None
        if (
            task.messages
            and task.messages[-1].kind == normalized_kind
            and task.messages[-1].content == normalized_content
        ):
            return None
        if normalized_kind == "final" and any(message.kind == "final" for message in task.messages):
            return None
        now = self._now_iso()
        message = ClusterAgentTaskMessage(
            sequence=run._next_message_sequence,
            task_id=task.task_id,
            agent_id=task.agent_id,
            kind=normalized_kind,
            content=normalized_content[:4000],
            created_at=now,
        )
        run._next_message_sequence += 1
        task.messages.append(message)
        if len(task.messages) > 100:
            del task.messages[: len(task.messages) - 100]
        self.append_event(
            run_id,
            {
                "kind": "agent_task_message",
                "task_id": task.task_id,
                "agent_id": task.agent_id,
                "message_kind": message.kind,
                "sequence": message.sequence,
                "summary": message.content[:200],
            },
        )
        return message

    async def notify_agent_task_message(self, run_id: str) -> None:
        run = self.get_run(run_id)
        if run is None:
            return
        async with run.message_condition:
            run.message_condition.notify_all()

    async def wait_for_task_change(self, run_id: str, task_ids: list[str] | None, wait_seconds: float) -> None:
        run = self._run(run_id)
        deadline = asyncio.get_running_loop().time() + max(0.0, wait_seconds)
        while True:
            if self.build_task_status(run_id, task_ids, include_output=False)["pending_count"] <= 0:
                return
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                return
            async with run.message_condition:
                if self.build_task_status(run_id, task_ids, include_output=False)["pending_count"] <= 0:
                    return
                try:
                    await asyncio.wait_for(run.message_condition.wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    return

    def complete_agent_task(self, run_id: str, task_id: str, output: str) -> ClusterAgentTask:
        task = self._run(run_id).tasks[str(task_id)]
        if task.status == "cancelled":
            return task
        now = self._now_iso()
        task.status = "completed"
        task.completed_at = now
        task.output = str(output or "")
        task.error = ""
        self.append_agent_task_message(run_id, task_id, kind="final", content=task.output)
        self.append_event(
            run_id,
            {"kind": "agent_task_completed", "task_id": task.task_id, "agent_id": task.agent_id, "summary": task.output[:200]},
        )
        return task

    def fail_agent_task(self, run_id: str, task_id: str, error: str) -> ClusterAgentTask:
        task = self._run(run_id).tasks[str(task_id)]
        if task.status == "cancelled":
            return task
        now = self._now_iso()
        task.status = "failed"
        task.completed_at = now
        task.error = str(error or "")
        self.append_agent_task_message(run_id, task_id, kind="final", content=task.error)
        self.append_event(
            run_id,
            {"kind": "agent_task_failed", "task_id": task.task_id, "agent_id": task.agent_id, "error": task.error[:200]},
        )
        return task

    def cancel_run_tasks(self, run_id: str, message: str = "已取消") -> list[ClusterAgentTask]:
        run = self.get_run(run_id)
        if run is None:
            return []
        cancelled: list[ClusterAgentTask] = []
        for task in run.tasks.values():
            if task.status not in {"queued", "running"}:
                continue
            cancelled.append(self.cancel_agent_task(run_id, task.task_id, message))
        return cancelled

    def cancel_agent_task(
        self,
        run_id: str,
        task_id: str,
        message: str = "已取消",
    ) -> ClusterAgentTask:
        """Cancel one queued or running child task without changing the run."""
        run = self._run(run_id)
        normalized_task_id = str(task_id or "").strip()
        if not normalized_task_id:
            raise ClusterToolError("cluster_task_required", "缺少子 agent task_id")
        task = run.tasks.get(normalized_task_id)
        if task is None:
            raise ClusterToolError("cluster_task_not_found", "未找到子 agent 任务")
        if task.status not in {"queued", "running"}:
            return task
        now = self._now_iso()
        task.status = "cancelled"
        task.completed_at = now
        task.error = (str(message or "已取消").strip() or "已取消")[:1000]
        self.append_agent_task_message(run_id, task.task_id, kind="final", content=task.error)
        self.append_event(
            run_id,
            {
                "kind": "agent_task_cancelled",
                "task_id": task.task_id,
                "agent_id": task.agent_id,
                "error": task.error[:200],
            },
        )
        return task

    def _task_deadline_exceeded(self, task: ClusterAgentTask) -> bool:
        if task.status != "running" or not task.started_at:
            return False
        if task.timeout_seconds <= 0:
            return True
        try:
            started_at = datetime.fromisoformat(task.started_at)
        except ValueError:
            return False
        elapsed_seconds = (datetime.now().astimezone() - started_at).total_seconds()
        return elapsed_seconds >= task.timeout_seconds

    def _serialize_task_message(self, message: ClusterAgentTaskMessage) -> dict[str, Any]:
        return {
            "sequence": message.sequence,
            "task_id": message.task_id,
            "agent_id": message.agent_id,
            "kind": message.kind,
            "content": message.content,
            "created_at": message.created_at,
        }

    def _serialize_task(
        self,
        task: ClusterAgentTask,
        *,
        include_output: bool,
        include_messages: bool = False,
        message_limit: int = 20,
    ) -> dict[str, Any]:
        item = {
            "task_id": task.task_id,
            "agent_id": task.agent_id,
            "status": task.status,
            "model_tier": task.model_tier,
            "cli_type": task.execution.cli_type if task.execution is not None else "",
            "execution_mode": task.execution.execution_mode if task.execution is not None else task.execution_mode,
            "model": task.execution.model if task.execution is not None else "",
            "provider": task.execution.provider if task.execution is not None else "",
            "reasoning_effort": task.execution.reasoning_effort if task.execution is not None else "",
            "timeout_seconds": task.timeout_seconds,
            "deadline_exceeded": self._task_deadline_exceeded(task),
            "allow_write": task.allow_write,
            "role_name": task.role_name,
            "responsibility": task.responsibility,
            "team_revision": task.team_revision,
            "assignment_revision": task.assignment_revision,
            "created_at": task.created_at,
            "started_at": task.started_at,
            "completed_at": task.completed_at,
            "error": task.error,
            "message_count": len(task.messages),
            "latest_message_sequence": task.messages[-1].sequence if task.messages else 0,
        }
        if include_output:
            item["output"] = task.output
        if include_messages:
            limit = max(1, min(100, int(message_limit or 20)))
            item["messages"] = [self._serialize_task_message(message) for message in task.messages[-limit:]]
        return item

    def build_task_status(
        self,
        run_id: str,
        task_ids: list[str] | None = None,
        *,
        include_output: bool = True,
        include_messages: bool = False,
        message_limit: int = 20,
    ) -> dict[str, Any]:
        run = self._run(run_id)
        selected_ids = {str(item) for item in task_ids or [] if str(item).strip()}
        tasks = [
            task
            for task in run.tasks.values()
            if not selected_ids or task.task_id in selected_ids
        ]
        return {
            "tasks": [
                self._serialize_task(
                    task,
                    include_output=include_output,
                    include_messages=include_messages,
                    message_limit=message_limit,
                )
                for task in tasks
            ],
            "queued_count": sum(1 for task in tasks if task.status == "queued"),
            "running_count": sum(1 for task in tasks if task.status == "running"),
            "completed_count": sum(1 for task in tasks if task.status == "completed"),
            "failed_count": sum(1 for task in tasks if task.status == "failed"),
            "pending_count": sum(1 for task in tasks if task.status in {"queued", "running"}),
        }

    def build_agent_messages(
        self,
        run_id: str,
        *,
        after_sequence: int = 0,
        include_progress: bool = True,
        include_final: bool = True,
        message_limit: int = 20,
    ) -> dict[str, Any]:
        run = self._run(run_id)
        allowed_kinds: set[str] = set()
        if include_progress:
            allowed_kinds.add("progress")
        if include_final:
            allowed_kinds.add("final")
        if not allowed_kinds:
            allowed_kinds = {"progress", "final"}
        limit = max(1, min(100, int(message_limit or 20)))
        messages = [
            message
            for task in run.tasks.values()
            for message in task.messages
            if message.sequence > after_sequence and message.kind in allowed_kinds
        ]
        messages.sort(key=lambda item: item.sequence)
        limited = messages[:limit]
        cursor = limited[-1].sequence if limited else max(0, run._next_message_sequence - 1)
        return {
            "timed_out": False,
            "cursor": cursor,
            "messages": [self._serialize_task_message(message) for message in limited],
        }

    def agent_message_read_sequence(self, run_id: str) -> int:
        run = self.get_run(run_id)
        if run is None:
            return 0
        return max(0, int(getattr(run, "_agent_message_read_sequence", 0)))

    def mark_agent_messages_read(self, run_id: str, cursor: int) -> None:
        run = self.get_run(run_id)
        if run is None:
            return
        run._agent_message_read_sequence = max(
            run._agent_message_read_sequence,
            max(0, int(cursor or 0)),
        )

    async def wait_agent_messages(
        self,
        run_id: str,
        *,
        after_sequence: int,
        wait_seconds: float,
        include_progress: bool = True,
        include_final: bool = True,
        message_limit: int = 20,
    ) -> dict[str, Any]:
        run = self._run(run_id)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(1.0, min(300.0, float(wait_seconds or 60.0)))
        while True:
            result = self.build_agent_messages(
                run_id,
                after_sequence=after_sequence,
                include_progress=include_progress,
                include_final=include_final,
                message_limit=message_limit,
            )
            if result["messages"]:
                return result
            remaining = deadline - loop.time()
            if remaining <= 0:
                result["timed_out"] = True
                return result
            async with run.message_condition:
                result = self.build_agent_messages(
                    run_id,
                    after_sequence=after_sequence,
                    include_progress=include_progress,
                    include_final=include_final,
                    message_limit=message_limit,
                )
                if result["messages"]:
                    return result
                try:
                    await asyncio.wait_for(run.message_condition.wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    result = self.build_agent_messages(
                        run_id,
                        after_sequence=after_sequence,
                        include_progress=include_progress,
                        include_final=include_final,
                        message_limit=message_limit,
                    )
                    result["timed_out"] = not bool(result["messages"])
                    return result

    def build_status(self, run_id: str) -> dict[str, Any]:
        run = self._run(run_id)
        capacity = max(1, int(run.profile.cluster.max_parallel_agents or 1))
        active_agents = [agent for agent in run.profile.normalized_agents() if agent.id != "main"][:capacity]
        assignments = {
            str(item.get("agent_id") or "").strip().lower(): item
            for item in list(run.team.get("assignments") or [])
            if isinstance(item, dict) and str(item.get("agent_id") or "").strip()
        }
        agents = []
        for agent in run.profile.normalized_agents():
            if agent.id == "main":
                continue
            assignment = assignments.get(agent.id)
            agents.append({
                "id": agent.id,
                "name": str((assignment or {}).get("name") or agent.name).strip(),
                "enabled": agent.enabled,
                "allow_cluster": agent.cluster.allow_cluster,
                "allow_write": agent.cluster.allow_write,
                "session_policy": agent.cluster.session_policy,
                "timeout_seconds": agent.cluster.timeout_seconds,
            })
        slots = []
        for agent in active_agents:
            assignment = assignments.get(agent.id)
            pending_statuses = [
                task.status
                for candidate_run in self._runs.values()
                if candidate_run.bot_alias == run.bot_alias and candidate_run.user_id == run.user_id
                for task in candidate_run.tasks.values()
                if task.agent_id == agent.id and task.status in {"queued", "running"}
            ]
            slot_status = "running" if "running" in pending_statuses else "queued" if pending_statuses else "idle"
            slots.append({
                "agent_id": agent.id,
                "assigned": assignment is not None,
                "role_name": str((assignment or {}).get("name") or "").strip(),
                "responsibility": str((assignment or {}).get("responsibility") or "").strip(),
                "assignment_revision": max(0, int((assignment or {}).get("assignment_revision") or 0)),
                "status": slot_status,
            })
        return {
            "run_id": run.run_id,
            "bot_alias": run.bot_alias,
            "execution_mode": run.execution_mode,
            "status": run.status,
            "main_conversation_id": run.main_conversation_id,
            "team_revision": run.team_revision,
            "team": copy.deepcopy(run.team),
            "capacity": capacity,
            "free_slots": max(0, capacity - len(assignments)),
            "slots": slots,
            "agents": agents,
            "events": list(run.events),
            "tasks": self.build_task_status(run_id, include_output=False),
        }

    def validate_new_agent_session(self, run_id: str, payload: dict[str, Any]) -> str:
        run = self._run(run_id)
        agent_id = str(payload.get("agent_id") or payload.get("agentId") or "").strip().lower()
        if not agent_id:
            raise ClusterToolError("cluster_agent_not_found", "未找到子 agent")
        if agent_id == "main":
            raise ClusterToolError("cluster_tool_forbidden", "不能为主 agent 新开子 agent 会话")
        assignment = self._team_assignment(run, agent_id)
        if run.main_conversation_id and assignment is None:
            raise ClusterToolError("cluster_agent_not_assigned", "该槽位不在当前编组中")
        try:
            agent = run.profile.get_agent(agent_id)
        except KeyError as exc:
            raise ClusterToolError("cluster_agent_not_found", "未找到子 agent") from exc
        if any(
            task.agent_id == agent_id and task.status in {"queued", "running"}
            for candidate_run in self._runs.values()
            if candidate_run.bot_alias == run.bot_alias and candidate_run.user_id == run.user_id
            for task in candidate_run.tasks.values()
        ):
            raise ClusterToolError("cluster_agent_busy", "子 agent 正在运行，请等待完成后再新开会话")
        return agent_id

    def validate_ask_agent(
        self, run_id: str, payload: dict[str, Any], *, execution_profile: BotProfile | None = None,
        leader: ClusterLeader | None = None,
    ) -> AskAgentRequest:
        run = self._run(run_id)
        agent_id = str(payload.get("agent_id") or payload.get("agentId") or "").strip().lower()
        message = str(payload.get("message") or "").strip()
        if not message:
            raise ClusterToolError("cluster_empty_message", "子 agent 消息不能为空")
        if not agent_id:
            raise ClusterToolError("cluster_agent_not_found", "未找到子 agent")
        if agent_id == "main":
            raise ClusterToolError("cluster_tool_forbidden", "不能通过 ask_agent 调用主 agent")
        assignment = self._team_assignment(run, agent_id)
        if run.main_conversation_id and assignment is None:
            raise ClusterToolError("cluster_agent_not_assigned", "该槽位不在当前编组中")
        try:
            agent = run.profile.get_agent(agent_id)
        except KeyError as exc:
            raise ClusterToolError("cluster_agent_not_found", "未找到子 agent") from exc
        allow_write = _bool(payload.get("allow_write", payload.get("allowWrite")))
        if payload.keys() - {"agent_id", "agentId", "message", "model_tier", "modelTier",
                             "timeout_seconds", "timeoutSeconds", "allow_write", "allowWrite", "expected_revision"}:
            raise ClusterToolError("cluster_task_invalid", "ask_agent takes a model_tier. Use update_agent_tier to edit its settings.")
        model_tier = payload.get("model_tier", payload.get("modelTier", "medium"))
        if not isinstance(model_tier, str) or model_tier not in MODEL_TIER_KEYS:
            raise ClusterToolError("cluster_tier_invalid", f"model_tier must be one of {', '.join(MODEL_TIER_KEYS)}.")
        if "expected_revision" in payload:
            check_tier_revision(execution_profile or run.profile, model_tier, payload["expected_revision"], leader=leader)
        if "timeout_seconds" in payload:
            timeout_source = payload.get("timeout_seconds")
        elif "timeoutSeconds" in payload:
            timeout_source = payload.get("timeoutSeconds")
        else:
            timeout_source = run.profile.cluster.default_timeout_seconds
        timeout_seconds = _int(
            timeout_source,
            run.profile.cluster.default_timeout_seconds,
            minimum=60,
            maximum=3600,
        )
        if allow_write and run.profile.cluster.write_policy == "main_only":
            raise ClusterToolError("cluster_tool_forbidden", "当前策略不允许子 agent 写文件")
        # Every chat's team maps its roles onto the Bot's physical slots. A task for a slot
        # that another chat is using stays queued; the host runs one task per slot at a time.
        try:
            execution = resolve_cluster_execution(
                execution_profile or run.profile,
                model_tier,
                execution_mode=run.execution_mode,
                leader=leader,
            )
        except ValueError as exc:
            raise ClusterToolError("cluster_execution_unsupported", str(exc)) from exc
        return AskAgentRequest(
            agent_id=agent_id,
            message=message,
            model_tier=model_tier,
            timeout_seconds=timeout_seconds,
            allow_write=allow_write,
            role_name=str((assignment or {}).get("name") or "").strip(),
            responsibility=str((assignment or {}).get("responsibility") or "").strip(),
            team_revision=run.team_revision,
            assignment_revision=max(0, int((assignment or {}).get("assignment_revision") or 0)),
            execution=execution,
        )

    @staticmethod
    def _team_assignment(run: ClusterRun, agent_id: str) -> dict[str, Any] | None:
        assignments = run.team.get("assignments") if isinstance(run.team, dict) else []
        if not isinstance(assignments, list):
            return None
        return next(
            (
                item
                for item in assignments
                if isinstance(item, dict) and str(item.get("agent_id") or "").strip().lower() == agent_id
            ),
            None,
        )
