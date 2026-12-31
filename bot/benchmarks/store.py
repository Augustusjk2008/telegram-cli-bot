"""Owner-scoped benchmark history, atomic invocation claims and result collection."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, replace
from pathlib import Path

from .artifacts import Artifact, check_artifacts
from .bank import QuestionBank
from .contracts import Grade, digest
from .database import Database
from .errors import BenchmarkError, not_found
from .permissions import BenchmarkPermissions
from .records import AttemptMetrics, RunSettings, TargetSnapshot
from .sessions import KeptSessions

_GRADED = {"passed", "incorrect", "partial", "format_error", "rule_violation"}
# A finished work that only the account can judge.
_SUBMITTED = "submitted"
_UNSCORED = {"model_timeout", "provider_error", "cli_error", "sandbox_error", "grader_error",
             "unsupported", "cancelled", "interrupted"}
_ACTIVE = {"queued", "running", "paused", "cancelling"}
# Ended without a final answer, so resuming the run asks again. ``unsupported`` was never asked, and what
# ended with ``grader_error`` has its answer.
RESUMED = _UNSCORED - {"unsupported", "grader_error"}
# Between the versions of a CLI that was switched during a run.
_THEN = " → "


def _now() -> int:
    return time.time_ns() // 1_000_000


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _payload(row: sqlite3.Row) -> dict:
    data = {}
    for key, value in dict(row).items():
        if key in {"owner_account_id", "anchor_bot_alias", "anchor_identity", "storage_key", "request_key", "request_digest"}:
            continue
        if key.endswith("_json"):
            data[key[:-5]] = json.loads(value)
        elif key in {"passed", "usage_complete", "cancel_requested", "pinned", "identity_mismatch", "output_truncated"} and value is not None:
            data[key] = bool(value)
        else:
            data[key] = value
    return data


def _run(db: sqlite3.Connection, run_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM benchmark_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise not_found()
    return row


class BenchmarkStore:
    """Everybody shares the runs. Reading takes a personal account, and changing something the right to run evaluations.

    Host callers supply the authenticated Web account ID, never the shared chat user ID.
    """

    def __init__(self, permissions: BenchmarkPermissions, *, path: Path | None = None,
                 blocked: Callable[[], bool] | None = None, clock: Callable[[], int] = _now):
        self.permissions = permissions
        self.database = Database(path, blocked=blocked)
        self.sessions = KeptSessions(self.database.path.parent / "sessions")
        self._clock = clock
        self.bank = QuestionBank()

    def create_run(
        self, owner: str, suite_id: str, targets: Sequence[TargetSnapshot], *,
        request_key: str, title: str = "", question_ids: Sequence[str] | None = None,
        settings: RunSettings = RunSettings(),
    ) -> str:
        """Materialize exactly one durable run for an account's idempotency key."""
        if (not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", request_key)
                or not isinstance(title, str) or len(title) > 160):
            raise ValueError("invalid run key or title")
        targets = tuple(targets)
        if type(settings) is not RunSettings or any(type(t) is not TargetSnapshot for t in targets):
            raise ValueError("expected normalized benchmark snapshots")
        questions = self.bank.select(suite_id, question_ids)
        if not targets:
            raise ValueError("expected a target")
        missing = {(position, q.question_id): q.missing(target.capabilities)
                   for position, target in enumerate(targets) for q in questions}
        # Questions that cannot be asked or graded are listed as unsupported and cost nothing.
        count = sum(name is None for name in missing.values()) * settings.repetitions
        if not count:
            raise BenchmarkError("benchmark_unsupported", "所选工具无法完成所选的任何题目")
        if (len(missing) * settings.repetitions > 100_000
                or (settings.max_invocations is not None and count > settings.max_invocations)):
            raise ValueError("invocation budget exceeded")
        seed_manifest = [q.payload() for q in questions]
        fingerprint = digest([title, suite_id, seed_manifest, [asdict(t) for t in targets], asdict(settings)])
        with self.database.transaction(write=True) as db:
            self.permissions.require_run(owner)
            existing = db.execute(
                "SELECT id,request_digest FROM benchmark_runs WHERE owner_account_id=? AND request_key=?",
                (owner, request_key),
            ).fetchone()
            if existing:
                if existing["request_digest"] != fingerprint:
                    raise BenchmarkError("benchmark_request_conflict", "该请求已用于其他评测设置")
                return existing["id"]
            run_id = _id("run")
            db.execute(
                """INSERT INTO benchmark_runs
                   (id,owner_account_id,anchor_bot_alias,anchor_identity,title,suite_id,suite_version,suite_digest,
                    execution_profile,seed_manifest_json,settings_json,request_key,request_digest,status,
                    created_at,retention_days)
                   VALUES (?,?,'','',?,?,?,?,?,?,?,?,?,'queued',?,?)""",
                (run_id, owner, title, suite_id, questions[0].suite_version, questions[0].suite_digest,
                 settings.execution_profile, _json(seed_manifest), _json(asdict(settings)), request_key, fingerprint,
                 self._clock(), settings.retention_days),
            )
            for position, target in enumerate(targets):
                target_id = _id("target")
                db.execute(
                    """INSERT INTO benchmark_targets
                       (id,run_id,ordinal,cli_type,cli_version,executable_fingerprint,provider_identity,requested_model,
                        effective_model,requested_effort,effective_effort,configuration_digest,target_fingerprint,
                        capabilities_json,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (target_id, run_id, position, target.cli_type, target.cli_version, target.executable_fingerprint,
                     target.provider_identity, target.requested_model, target.effective_model, target.requested_effort,
                     target.effective_effort, target.configuration_digest, target.fingerprint, _json(target.capabilities),
                     "queued" if any(missing[position, q.question_id] is None for q in questions) else "incomplete"),
                )
                db.executemany(
                    """INSERT INTO benchmark_instances
                       (id,run_id,target_id,ordinal,question_id,family,difficulty,seed,instance_digest,input_digest,
                        problem_digest,prompt_digest,attachment_digest,grader_version,grader_digest,max_score,
                        tool_policy,repetition,skip_reason,status)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        (_id("instance"), run_id, target_id, (n * len(questions) + index) * len(targets) + position,
                         q.question_id, q.family, q.difficulty, q.seed, q.instance_digest, q.input_digest, q.problem_digest,
                         q.prompt.sha256, digest([a.sha256 for a in q.attachments]), q.grader.version, q.grader.digest,
                         q.max_points, q.tool_policy, n + 1,
                         *((f"requires_{lacking}", "unsupported") if (lacking := missing[position, q.question_id])
                           else (None, "queued")))
                        for n in range(settings.repetitions) for index, q in enumerate(questions)
                    ),
                )
        return run_id

    def list_runs(self, account: str, *, limit: int = 100, offset: int = 0) -> list[dict]:
        self.permissions.account(account)
        if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 500 or offset < 0:
            raise ValueError("invalid history page")
        with self.database.transaction() as db:
            return [_payload(row) for row in db.execute(
                """SELECT id,title,suite_id,suite_version,suite_digest,execution_profile,
                          status,created_at,started_at,finished_at,revision,pinned,cancel_requested
                   FROM benchmark_runs ORDER BY created_at DESC,id LIMIT ? OFFSET ?""",
                (limit, offset),
            )]

    def get_run(self, account: str, run_id: str) -> dict:
        self.permissions.account(account)
        with self.database.transaction() as db:
            result = _payload(_run(db, run_id))
            for key in ("targets", "instances"):
                result[key] = [_payload(row) for row in db.execute(
                    f"SELECT * FROM benchmark_{key} WHERE run_id=? ORDER BY ordinal", (run_id,)
                )]
            return result

    def run_status(self, account: str, run_id: str) -> str:
        self.permissions.account(account)
        with self.database.transaction() as db:
            return _run(db, run_id)["status"]

    def get_instance(self, account: str, instance_id: str) -> dict:
        self.permissions.account(account)
        with self.database.transaction() as db:
            instance = db.execute("SELECT * FROM benchmark_instances WHERE id=?", (instance_id,)).fetchone()
            if instance is None:
                raise not_found()
            result = _payload(instance)
            for key in ("attempts", "grades", "artifacts"):
                result[key] = [_payload(row) for row in db.execute(
                    f"SELECT * FROM benchmark_{key} WHERE instance_id=? ORDER BY rowid", (instance_id,)
                )]
            return result

    def read_artifact(self, account: str, artifact_id: str) -> tuple[dict, bytes]:
        self.permissions.account(account)
        with self.database.transaction() as db:
            row = db.execute("SELECT * FROM benchmark_artifacts WHERE id=?", (artifact_id,)).fetchone()
            if row is None:
                raise not_found()
            return _payload(row), self.database.files.read(row)

    def last_attempt(self, instance_id: str) -> dict:
        with self.database.transaction() as db:
            row = db.execute("SELECT * FROM benchmark_attempts WHERE instance_id=? ORDER BY rowid DESC LIMIT 1", (instance_id,)).fetchone()
            if row is None:
                raise not_found()
            return _payload(row)

    def claim_attempt(self, account: str, run_id: str, instance_id: str, *, cli_version: str | None = None,
                      goes_on: bool = False) -> str | None:
        """Only one writer can change this scheduled invocation from queued to running.

        ``account`` is who started or resumed the run and pays for its calls. An attempt that ``goes_on`` does so in the
        session of the one before, and its measurements cover both.
        """
        with self.database.transaction(write=True) as db:
            run = _run(db, run_id)
            if run["status"] not in ("queued", "running") or run["cancel_requested"]:
                return None
            self.permissions.require_run(account)
            claimed = db.execute(
                """UPDATE benchmark_instances SET status='running'
                   WHERE run_id=? AND id=? AND status='queued'""", (run_id, instance_id),
            )
            if not claimed.rowcount:
                return None
            attempt_id, now = _id("attempt"), self._clock()
            db.execute(
                """INSERT INTO benchmark_attempts
                   (id,run_id,instance_id,stage_id,attempt_number,attempt_kind,status,started_at)
                   SELECT ?,?,?,'',count(*)+1,CASE count(*) WHEN 0 THEN 'initial' ELSE ? END,'running',?
                   FROM benchmark_attempts WHERE instance_id=?""", (attempt_id, run_id, instance_id,
                                                                              "continued" if goes_on else "resumed", now, instance_id),
            )
            db.execute(
                """UPDATE benchmark_runs SET status='running',started_at=coalesce(started_at,?),revision=revision+1
                   WHERE id=?""", (now, run_id),
            )
            target = db.execute(
                """SELECT id,cli_version FROM benchmark_targets
                   WHERE id=(SELECT target_id FROM benchmark_instances WHERE id=?)""", (instance_id,),
            ).fetchone()
            # Every version that answered stays on record, in its order.
            versions = target["cli_version"].split(_THEN) if target["cli_version"] else []
            if cli_version and versions[-1:] != [cli_version]:
                versions.append(cli_version)
            db.execute("UPDATE benchmark_targets SET status='running',cli_version=? WHERE id=?",
                       (_THEN.join(versions) or None, target["id"]))
            return attempt_id

    @staticmethod
    def _insert_grade(db: sqlite3.Connection, attempt: sqlite3.Row, grade: Grade, now: int) -> None:
        scored = grade.status in _GRADED
        if (grade.status not in _GRADED | _UNSCORED | {_SUBMITTED} or grade.question_id != attempt["question_id"]
                or grade.max_score != attempt["max_score"]):
            raise ValueError("grade does not match question")
        if scored:
            if (type(grade.passed) is not bool or grade.passed != (grade.status == "passed")
                    or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= grade.max_score
                           for v in (grade.score, grade.diagnostic_score))
                    or grade.score != (0 if grade.status == "rule_violation"
                                       else round(grade.diagnostic_score * grade.details.get("kept", 1), 6))):
                raise ValueError("invalid score")
        elif any(v is not None for v in (grade.score, grade.diagnostic_score, grade.passed)):
            raise ValueError("unscored attempt cannot have points")
        db.execute(
            """INSERT INTO benchmark_grades
               (id,run_id,instance_id,attempt_id,grader_version,grader_digest,instance_digest,status,
                score,diagnostic_score,max_score,passed,details_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_id("grade"), attempt["run_id"], attempt["instance_id"], attempt["id"], grade.grader_version,
             grade.grader_digest, grade.instance_digest, grade.status, grade.score, grade.diagnostic_score,
             grade.max_score, grade.passed, _json(grade.details), now),
        )

    @staticmethod
    def _attempt(db: sqlite3.Connection, attempt_id: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT a.*,i.target_id,i.instance_digest,i.input_digest,i.question_id,i.max_score,
                      i.grader_digest,i.grader_version FROM benchmark_attempts a
               JOIN benchmark_instances i ON i.id=a.instance_id WHERE a.id=?""", (attempt_id,),
        ).fetchone()
        if row is None:
            raise not_found()
        return row

    def finish_attempt(
        self, attempt_id: str, grade: Grade, *, metrics: AttemptMetrics = AttemptMetrics(),
        artifacts: Sequence[Artifact] = (),
    ) -> None:
        """Trusted completion, even if permission to start the next attempt has been revoked."""
        artifacts = tuple(artifacts)
        check_artifacts(artifacts)
        keys = tuple(_id("art") for _ in artifacts)
        if keys:
            with self.database.transaction(write=True, finishing=True) as db:
                row = self._attempt(db, attempt_id)
                if row["status"] != "running":
                    raise BenchmarkError("benchmark_attempt_finished", "此调用已结束")
                db.executemany(
                    "INSERT INTO benchmark_unlinks (artifact_id,run_id,staging) VALUES (?,?,1)",
                    ((key, row["run_id"]) for key in keys),
                )
        try:
            with self.database.transaction(write=True, finishing=True) as db:
                row = self._attempt(db, attempt_id)
                if row["status"] != "running":
                    raise BenchmarkError("benchmark_attempt_finished", "此调用已结束")
                if (grade.instance_digest != row["instance_digest"] or grade.grader_digest != row["grader_digest"]
                        or grade.grader_version != row["grader_version"]):
                    raise ValueError("grade does not match claimed instance")
                now = self._clock()
                self._insert_grade(db, row, grade, now)
                for artifact, key in zip(artifacts, keys, strict=True):
                    self.database.files.write(db, row, artifact, now, key)
                db.execute(
                    """UPDATE benchmark_attempts SET status=?,finished_at=?,first_response_at=?,duration_ms=?,
                       input_tokens=?,cached_input_tokens=?,output_tokens=?,reasoning_tokens=?,cost_amount=?,
                       cost_currency=?,usage_complete=?,tool_count=?,tool_policy_status=?,error_code=?,
                       error_summary=?,reported_model=?,reported_provider=?,identity_mismatch=?,output_truncated=?,tool_categories_json=?
                       WHERE id=?""",
                    (grade.status, now, metrics.first_response_at, metrics.duration_ms, metrics.input_tokens,
                     metrics.cached_input_tokens, metrics.output_tokens, metrics.reasoning_tokens, metrics.cost_amount,
                     metrics.cost_currency, metrics.usage_complete, metrics.tool_count, metrics.tool_policy_status,
                     metrics.error_code, metrics.error_summary, metrics.reported_model, metrics.reported_provider, metrics.identity_mismatch,
                     metrics.output_truncated, _json(metrics.tool_categories), attempt_id),
                )
                db.execute("UPDATE benchmark_instances SET status=? WHERE id=?", (grade.status, row["instance_id"]))
                _refresh(db, row["run_id"], now, row["target_id"])
        except BaseException:
            if keys:
                self.database.retry_unlinks(abandoned=keys)
            raise

    def append_regrade(self, account: str, attempt_id: str, grade: Grade) -> None:
        """An updated grader can append a result for the very same input, never overwrite the original."""
        self.permissions.require_run(account)
        with self.database.transaction(write=True) as db:
            row = self._attempt(db, attempt_id)
            run = _run(db, row["run_id"])
            question = self.bank.question(run["suite_id"], row["question_id"])
            if (row["status"] == "running" or question.input_digest != row["input_digest"]
                    or grade.instance_digest != question.instance_digest
                    or grade.grader_digest != question.grader.digest or grade.grader_version != question.grader.version):
                raise ValueError("incompatible regrade")
            self._insert_grade(db, row, grade, self._clock())
            db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (row["run_id"],))

    def request_cancel(self, account: str, run_id: str, *, target_id: str | None = None,
                       instance_id: str | None = None) -> None:
        self.permissions.require_run(account)
        if target_id is not None and instance_id is not None:
            raise ValueError("select one cancellation scope")
        with self.database.transaction(write=True) as db:
            if _run(db, run_id)["status"] not in _ACTIVE:
                return
            condition, args = "run_id=?", [run_id]
            if target_id is not None or instance_id is not None:
                condition += " AND target_id=?" if target_id is not None else " AND id=?"
                args.append(target_id if target_id is not None else instance_id)
                if not db.execute(f"SELECT 1 FROM benchmark_instances WHERE {condition}", args).fetchone():
                    raise not_found()
            else:
                db.execute("UPDATE benchmark_runs SET cancel_requested=1 WHERE id=?", (run_id,))
            db.execute(f"UPDATE benchmark_instances SET status='cancelled' WHERE {condition} AND status='queued'", args)
            _refresh(db, run_id, self._clock())

    def set_paused(self, account: str, run_id: str, paused: bool) -> None:
        self.permissions.require_run(account)
        with self.database.transaction(write=True) as db:
            run = _run(db, run_id)
            if run["status"] not in (("running", "queued") if paused else ("paused",)):
                raise BenchmarkError("benchmark_state", "当前评测状态不允许此操作")
            db.execute("UPDATE benchmark_runs SET status=?, revision=revision+1 WHERE id=?",
                       ("paused" if paused else "running", run_id))

    def resume_run(self, account: str, run_id: str, capabilities: Mapping[str, Sequence[str]],
                   refused: Mapping[str, str], *, concurrency: int | None = None,
                   only: Collection[str] | None = None) -> bool:
        """Queue what ended without an answer, for the targets that can run now. The others say why they cannot.

        ``concurrency`` changes how many questions the run asks at the same time from now on. With ``only``, the other
        questions stay as they are and can be asked later.

        False when somebody else has resumed the run already.
        """
        with self.database.transaction(write=True) as db:
            run = _run(db, run_id)
            if run["status"] in _ACTIVE:
                return False
            self.permissions.require_run(account)
            queued = []
            for row in db.execute(
                f"SELECT * FROM benchmark_instances WHERE run_id=? AND status IN ({','.join('?' * len(RESUMED))})",
                (run_id, *RESUMED),
            ):
                if only is not None and row["id"] not in only:
                    continue
                question = self.bank.question(run["suite_id"], row["question_id"])
                if ((question.instance_digest, question.input_digest, question.grader.version, question.grader.digest)
                        != tuple(row[key] for key in ("instance_digest", "input_digest", "grader_version", "grader_digest"))):
                    raise BenchmarkError("benchmark_suite_changed", "题库已更新，这次评测不能继续")
                if row["target_id"] in capabilities and question.missing(capabilities[row["target_id"]]) is None:
                    queued.append((row["id"],))
            if not queued:
                raise BenchmarkError("benchmark_nothing_to_resume", "没有可以继续的题目")
            db.executemany("UPDATE benchmark_instances SET status='queued' WHERE id=?", queued)
            db.executemany("UPDATE benchmark_targets SET stop_reason=? WHERE id=? AND run_id=?",
                           ((refused.get(key), key, run_id) for key in (*capabilities, *refused)))
            now = self._clock()
            # The break does not count as time that the run took.
            settings = RunSettings(**json.loads(run["settings_json"]))
            if concurrency is not None:
                settings = replace(settings, concurrency=concurrency)
            db.execute("""UPDATE benchmark_runs SET cancel_requested=0,stop_reason=NULL,started_at=started_at+?-finished_at,
                          settings_json=? WHERE id=?""", (now, _json(asdict(settings)), run_id))
            _refresh(db, run_id, now)
            return True

    def stop_pending(self, run_id: str, reason: str, *, status: str = "interrupted",
                     target_id: str | None = None, running: bool = False) -> None:
        """Host-side stop after revocation, timeout or shutdown, including for a disabled account.

        A call in progress ends through ``finish_attempt``. ``running`` also closes attempts whose
        process is known to be gone.
        """
        if status not in _UNSCORED or not re.fullmatch(r"[a-z0-9_]{1,80}", reason):
            raise ValueError("invalid stop reason")
        with self.database.transaction(write=True, finishing=True) as db:
            if _run(db, run_id)["status"] not in _ACTIVE:
                return
            if target_id is None:
                db.execute("UPDATE benchmark_runs SET stop_reason=? WHERE id=?", (reason, run_id))
            else:
                db.execute("UPDATE benchmark_targets SET stop_reason=? WHERE id=? AND run_id=?",
                           (reason, target_id, run_id))
            if running:
                db.execute("""UPDATE benchmark_attempts SET status=?, finished_at=?, error_code=?
                              WHERE run_id=? AND status='running'
                              AND (? IS NULL OR instance_id IN
                                  (SELECT id FROM benchmark_instances WHERE target_id=?))""",
                           (status, self._clock(), reason, run_id, target_id, target_id))
            db.execute("""UPDATE benchmark_instances SET status=?
                          WHERE run_id=? AND (status='queued' OR (? AND status='running'))
                          AND (? IS NULL OR target_id=?)""", (status, run_id, running, target_id, target_id))
            _refresh(db, run_id, self._clock())

    def interrupt_unfinished(self) -> int:
        """Startup recovery only, before admission opens. Only somebody's request resumes a run."""
        if not self.database.path.exists():
            return 0
        with self.database.transaction(write=True) as db:
            now = self._clock()
            # Called exclusively before admissions, so no staged writer is live.
            db.execute("UPDATE benchmark_unlinks SET staging=0 WHERE staging=1")
            rows = db.execute("SELECT id FROM benchmark_runs WHERE status IN ('queued','running','paused','cancelling')").fetchall()
            for row in rows:
                db.execute(
                    """UPDATE benchmark_attempts SET status='interrupted',finished_at=?,error_code='host_interrupted'
                       WHERE run_id=? AND status='running'""", (now, row["id"]),
                )
                db.execute(
                    """UPDATE benchmark_instances SET status='interrupted'
                       WHERE run_id=? AND status IN ('queued','running')""", (row["id"],),
                )
                _refresh(db, row["id"], now)
            return len(rows)

    def rate(self, account: str, instance_id: str, score: int | None) -> None:
        """The one score that a work has for everybody. Without it, the work waits for one again."""
        self.permissions.require_run(account)
        if score is not None and (type(score) is not int or not 0 <= score <= 100):
            raise ValueError("invalid score")
        with self.database.transaction(write=True) as db:
            row = db.execute(
                """SELECT a.id,a.run_id FROM benchmark_attempts a JOIN benchmark_instances i ON i.id=a.instance_id
                   WHERE i.id=? AND i.status=? AND a.status=i.status
                   ORDER BY a.rowid DESC LIMIT 1""", (instance_id, _SUBMITTED),
            ).fetchone()
            if row is None:
                raise not_found()
            if score is None:
                db.execute("DELETE FROM benchmark_ratings WHERE attempt_id=?", (row["id"],))
            else:
                db.execute("INSERT OR REPLACE INTO benchmark_ratings VALUES (?,?,?,?,?)",
                           (row["id"], instance_id, row["run_id"], score, self._clock()))
            db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (row["run_id"],))

    def set_pinned(self, account: str, run_id: str, pinned: bool) -> None:
        self.permissions.require_run(account)
        if type(pinned) is not bool:
            raise ValueError("expected boolean pin flag")
        with self.database.transaction(write=True) as db:
            _run(db, run_id)
            db.execute("UPDATE benchmark_runs SET pinned=?,revision=revision+1 WHERE id=?", (int(pinned), run_id))

    def delete_run(self, account: str, run_id: str) -> None:
        self.permissions.require_run(account)
        with self.database.transaction(write=True) as db:
            run = _run(db, run_id)
            if run["status"] in _ACTIVE:
                raise BenchmarkError("benchmark_run_busy", "请先停止评测")
            if run["pinned"] or _referenced(db, run_id):
                raise BenchmarkError("benchmark_run_protected", "请先解除固定，或移出天梯")
            db.execute("DELETE FROM benchmark_runs WHERE id=?", (run_id,))
        self.sessions.forget(run_id=run_id)
        self.database.retry_unlinks()

    def expire_artifacts(self) -> int:
        """Host maintenance. Retain result summaries and every protected or active run."""
        with self.database.transaction(write=True) as db:
            expired = db.execute(
                """SELECT id FROM benchmark_runs WHERE pinned=0 AND finished_at IS NOT NULL
                   AND finished_at + retention_days * 86400000 <= ?
                   AND EXISTS (SELECT 1 FROM benchmark_artifacts WHERE run_id=benchmark_runs.id)""",
                (self._clock(),),
            ).fetchall()
            for row in expired:
                if not _referenced(db, row["id"]):
                    db.execute("DELETE FROM benchmark_artifacts WHERE run_id=?", (row["id"],))
                    db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (row["id"],))
        return self.database.retry_unlinks()


def _referenced(db: sqlite3.Connection, run_id: str) -> bool:
    return any(db.execute(f"SELECT 1 FROM {table} WHERE run_id=? LIMIT 1", (run_id,)).fetchone()
               for table in ("benchmark_ladder", "benchmark_reviews", "benchmark_baseline_runs", "benchmark_publication_runs"))


def _status(statuses: set[str], cancelling: bool) -> str:
    if statuses & {"running", "queued"}:
        if cancelling:
            return "cancelling"
        return "queued" if statuses == {"queued"} else "running"
    for state in ("interrupted", "cancelled"):
        if state in statuses:
            return state
    return "completed" if statuses <= _GRADED | {_SUBMITTED} else "incomplete"


def _refresh(db: sqlite3.Connection, run_id: str, now: int, target_id: str | None = None) -> None:
    cancel, current = db.execute(
        "SELECT cancel_requested,status FROM benchmark_runs WHERE id=?", (run_id,)
    ).fetchone()
    states = set()
    by_target: dict[str, set[str]] = {}
    for key, status in db.execute(
        "SELECT DISTINCT target_id,status FROM benchmark_instances WHERE run_id=?", (run_id,)
    ):
        by_target.setdefault(key, set()).add(status)
        states.add(status)
    for key, target_states in by_target.items():
        if target_id is None or key == target_id:
            db.execute("UPDATE benchmark_targets SET status=? WHERE id=?", (_status(target_states, cancel), key))
    # Cancelling single questions or one target does not cancel the run.
    status = _status(states if cancel or states == {"cancelled"} else states - {"cancelled"}, cancel)
    if status == "completed" and "cancelled" in states:
        status = "incomplete"
    if current == "paused" and not cancel and "queued" in states:
        status = "paused"
    db.execute(
        "UPDATE benchmark_runs SET status=?,finished_at=?,revision=revision+1 WHERE id=?",
        (status, None if status in _ACTIVE else now, run_id),
    )
