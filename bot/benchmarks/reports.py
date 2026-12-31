"""What an account sees of the question bank and of its own runs. Reads only."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterable

from .bank import QuestionBank
from .bank.registry import BOARDS, OFFERED, RANKED, RESUMABLE, BankError
from .context import LONG_TEXT
from .contracts import Question
from .errors import BenchmarkError, not_found
from .graders.fields import model_answer
from .points import measure
from .preflight import REQUIREMENTS
from .sandbox.project import PAGE
from .store import RESUMED, BenchmarkStore
from .targets import CAPABILITIES

_MAX_EXPECTED = 4096
_MAX_CHANGES = 300_000
_MAX_WORKS = 200
# Of a long text, the page shows its beginning and its end with the questions.
_TEXT_START, _TEXT_END = 8_000, 4_000


def _listed(names: Iterable[str]) -> str:
    return ",".join(f"'{name}'" for name in names)


# ``resumable`` is how many questions a resumed run would ask, and ``ranked`` whether its results can enter the ladder.
_RUN = f"""id,title,suite_id,execution_profile,settings_json,status,stop_reason,
           created_at,started_at,finished_at,revision,pinned,cancel_requested,
           suite_id IN ({_listed(RANKED)}) AS ranked,
           CASE WHEN finished_at IS NULL OR suite_id NOT IN ({_listed(RESUMABLE)}) THEN 0
                ELSE (SELECT count(*) FROM benchmark_instances WHERE run_id=benchmark_runs.id
                      AND status IN ({_listed(sorted(RESUMED))})) END AS resumable"""
TARGET = """id,run_id,cli_type,cli_version,provider_identity AS provider,effective_model AS model,
             effective_effort AS effort,target_fingerprint AS fingerprint,status,stop_reason,
            EXISTS (SELECT 1 FROM benchmark_ladder WHERE target_id=benchmark_targets.id) AS on_ladder"""
# What is left of the points after overtime. Missing for a result in time.
_KEPT = "json_extract(g.details_json,'$.kept')"
# The account scores the work itself, whatever time it took.
_RATED = f"round(s.score*coalesce({_KEPT},1),6)"
# A work that the account has scored looks like every other graded question.
_STATUS = f"""CASE WHEN s.score IS NULL THEN i.status WHEN {_RATED}=100 THEN 'passed'
                  WHEN {_RATED}=0 THEN 'incorrect' ELSE 'partial' END AS status"""
# An attempt that goes on in a session has the time of the one before as well, but not the break between them.
_BEGAN = """a.started_at-CASE a.attempt_kind WHEN 'continued' THEN coalesce((
               SELECT p.duration_ms FROM benchmark_attempts p WHERE p.instance_id=a.instance_id AND p.rowid<a.rowid
               ORDER BY p.rowid DESC LIMIT 1),0) ELSE 0 END"""
# The newest attempt of a question and the newest grade of that attempt, or the score that the account gave it. Once a
# question is queued again, its earlier attempt says nothing about it any more.
RESULT = f"""
    SELECT i.id,i.target_id,i.question_id,i.family,i.repetition,{_STATUS},i.skip_reason,i.instance_digest AS comparison_key,
           i.max_score,coalesce({_RATED},g.score) AS score,g.diagnostic_score,{_KEPT} AS kept,
           {_BEGAN} AS started_at,a.duration_ms,a.input_tokens,a.output_tokens,a.reasoning_tokens,
           a.cost_amount,a.cost_currency,a.error_code,a.identity_mismatch
    FROM benchmark_instances i
    LEFT JOIN benchmark_attempts a ON a.rowid=(SELECT max(rowid) FROM benchmark_attempts WHERE instance_id=i.id)
                                   AND a.status=i.status
    LEFT JOIN benchmark_grades g ON g.rowid=(SELECT max(rowid) FROM benchmark_grades WHERE attempt_id=a.id)
    LEFT JOIN benchmark_ratings s ON s.attempt_id=a.id"""
_FLAGS = {"pinned", "ranked", "on_ladder", "cancel_requested", "identity_mismatch", "output_truncated", "usage_complete"}


def read_row(row: sqlite3.Row) -> dict:
    return {
        key.removesuffix("_json"): json.loads(value) if key.endswith("_json")
        else bool(value) if key in _FLAGS and value is not None else value
        for key, value in dict(row).items()
    }


def catalog(bank: QuestionBank) -> dict:
    """The suites by question family. All questions of a family need the same capabilities."""
    suites = []
    for suite_id in OFFERED:
        families: dict[str, dict] = {}
        for question in bank.suite(suite_id):
            lacking = question.missing(CAPABILITIES)
            family = families.setdefault(question.family, {
                "id": question.family, "dimensions": list(question.dimensions), "image": bool(question.attachments),
                "tool_policy": question.tool_policy, "seconds": question.timeout_seconds,
                # Why no target can be asked yet.
                "unavailable": REQUIREMENTS.get(lacking, lacking) if lacking else None, "question_ids": [],
            })
            family["question_ids"].append(question.question_id)
        suites.append({"id": suite_id, "points": BOARDS.get(suite_id, 0), "families": list(families.values())})
    return {"suites": suites}


def list_runs(store: BenchmarkStore, account: str, *, limit: int = 50, offset: int = 0) -> dict:
    """Newest first, with how the questions of each target ended."""
    store.permissions.account(account)
    if store.database.is_empty():
        return {"runs": [], "more": False}
    with store.database.transaction() as db:
        runs = [read_row(row) for row in db.execute(
            f"SELECT {_RUN} FROM benchmark_runs ORDER BY created_at DESC,id LIMIT ? OFFSET ?",
            (limit + 1, offset),
        )]
        shown = {run["id"]: run for run in runs[:limit]}
        marks = ",".join("?" * len(shown))
        targets = {row["id"]: {**read_row(row), "counts": {}, "results": []} for row in db.execute(
            f"SELECT {TARGET} FROM benchmark_targets WHERE run_id IN ({marks}) ORDER BY run_id,ordinal", tuple(shown))}
        for target_id, status in db.execute(
            f"""SELECT i.target_id,{_STATUS} FROM benchmark_instances i LEFT JOIN benchmark_ratings s ON s.instance_id=i.id
                LEFT JOIN benchmark_grades g ON g.rowid=(SELECT max(rowid) FROM benchmark_grades WHERE attempt_id=s.attempt_id)
                WHERE i.run_id IN ({marks}) ORDER BY i.run_id,i.ordinal""", tuple(shown),
        ):
            counts, results = targets[target_id]["counts"], targets[target_id]["results"]
            counts[status] = counts.get(status, 0) + 1
            # In the order of the sheet, equal neighbours together.
            if results and results[-1][0] == status:
                results[-1][1] += 1
            else:
                results.append([status, 1])
        for run in shown.values():
            if run["suite_id"] in BOARDS:
                own = [target for target in targets.values() if target["run_id"] == run["id"]]
                _add_points(store.bank, run["suite_id"], own, db.execute(f"{RESULT} WHERE i.run_id=?", (run["id"],)))
    kept = store.sessions.counts()
    for run in shown.values():
        run["targets"] = [target for target in targets.values() if target["run_id"] == run["id"]]
        run["continuable"] = min(kept[run["id"]], run["resumable"])
    return {"runs": list(shown.values()), "more": len(runs) > limit}


def _add_points(bank: QuestionBank, suite_id: str, targets: list[dict], rows: Iterable[sqlite3.Row]) -> None:
    """What each result is worth on the board of the suite, once the whole suite was asked."""
    results = [dict(row) for row in rows]
    if len({result["question_id"] for result in results}) < len(bank.suite(suite_id)):
        return
    for target in targets:
        own = (result for result in results if result["target_id"] == target["id"])
        target["points"] = round(sum(item.points for item in measure(bank, target, own, (suite_id,))), 2)


def run_report(store: BenchmarkStore, account: str, run_id: str, *, known_revision: int | None = None) -> dict:
    """The state of every question. A page that already has this revision gets no more than that."""
    store.permissions.account(account)
    if store.database.is_empty():
        raise not_found()
    with store.database.transaction() as db:
        row = db.execute(f"SELECT {_RUN} FROM benchmark_runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise not_found()
        if row["revision"] == known_revision:
            return {"unchanged": True, "revision": known_revision}
        targets = [read_row(item) for item in db.execute(
            f"SELECT {TARGET} FROM benchmark_targets WHERE run_id=? ORDER BY ordinal", (run_id,))]
        results = db.execute(f"{RESULT} WHERE i.run_id=? ORDER BY i.ordinal", (run_id,)).fetchall()
        if row["suite_id"] in BOARDS:
            _add_points(store.bank, row["suite_id"], targets, results)
        instances = [read_row(item) for item in results]
    # Only what a resumed run would ask says whether its session is still there.
    waiting = [item for item in instances if row["resumable"] and item["status"] in RESUMED]
    for item in waiting:
        item["continuable"] = store.sessions.find(item["id"]) is not None
    return {**read_row(row), "continuable": sum(item["continuable"] for item in waiting), "targets": targets, "instances": instances}


def works(store: BenchmarkStore, account: str) -> dict:
    """The pages that models have made, newest first, to look at and to score."""
    store.permissions.account(account)
    if store.database.is_empty():
        return {"works": []}
    with store.database.transaction() as db:
        return {"works": [dict(row) for row in db.execute(
            """SELECT i.id,i.run_id,i.target_id,i.question_id,i.family,i.repetition,r.created_at,s.score,t.cli_type,
                      t.cli_version,t.provider_identity AS provider,t.effective_model AS model,t.effective_effort AS effort
               FROM benchmark_instances i
               JOIN benchmark_runs r ON r.id=i.run_id
               JOIN benchmark_targets t ON t.id=i.target_id
               JOIN benchmark_attempts a ON a.instance_id=i.id AND a.status=i.status
               JOIN benchmark_artifacts f ON f.attempt_id=a.id AND f.logical_name=?
               LEFT JOIN benchmark_ratings s ON s.attempt_id=a.id
               WHERE i.status='submitted'
               ORDER BY r.created_at DESC,r.id,i.ordinal LIMIT ?""", (PAGE, _MAX_WORKS))]}


def instance_report(store: BenchmarkStore, account: str, instance_id: str) -> dict:
    """One question with its input, the answer and how it was graded."""
    if store.database.is_empty():
        raise not_found()
    stored = store.get_instance(account, instance_id)
    with store.database.transaction() as db:
        result = read_row(db.execute(f"{RESULT} WHERE i.id=?", (instance_id,)).fetchone())
        suite_id = db.execute("SELECT suite_id FROM benchmark_runs WHERE id=?", (stored["run_id"],)).fetchone()[0]
    attempt = next((item for item in stored["attempts"][-1:] if item["status"] == stored["status"]), None)
    attempt_id = attempt["id"] if attempt else None
    grade = next((item for item in reversed(stored["grades"]) if item["attempt_id"] == attempt_id), None)
    details = grade["details"] if grade else {}
    artifacts = {item["logical_name"]: item["id"] for item in stored["artifacts"] if item["attempt_id"] == attempt_id}
    return {
        **result,
        "question": _question(store.bank, suite_id, stored),
        "answer": _text(store, account, artifacts.get("response.txt")),
        "changes": (_text(store, account, artifacts.get("changes.diff")) or "")[:_MAX_CHANGES] or None,
        "has_work": PAGE in artifacts,
        "checks": details.get("checks"), "reason": details.get("reason"),
        # In the words of the CLI. Older attempts have only a reason.
        "error_message": attempt["error_summary"] if attempt else None,
        # Of a project: how many of its faulty checks are right now, and which of the others are wrong now.
        "repaired": details.get("repaired"), "broken": details.get("broken"), "damaged": details.get("damaged"),
        # Of a program: how many faults were reported that are none.
        "misreported": details.get("misreported"),
        # Of an order: what it costs, and the lowest cost that is possible.
        "cost": details.get("value"), "best_cost": details.get("best"),
        # Of a crossword: the crossings, those of the best known one, and the mistakes.
        "crossings": details.get("crossings"), "most_crossings": details.get("most_crossings"), "mistakes": details.get("mistakes"),
        "grader_version": grade["grader_version"] if grade else stored["grader_version"],
        "attempt": attempt and {key: attempt[key] for key in (
            "started_at", "finished_at", "first_response_at", "reported_model", "reported_provider", "tool_count",
            "tool_policy_status", "output_truncated",
        )},
    }


def _question(bank: QuestionBank, suite_id: str, stored: dict) -> dict | None:
    """Only the very input that was sent. A later program may no longer have it."""
    try:
        question = bank.question(suite_id, stored["question_id"])
        if question.input_digest != stored["input_digest"]:
            return None
        inputs = bank.inputs(question)
        return {
            "prompt": _shortened(inputs.prompt), "dimensions": list(question.dimensions), "expected": _expected(bank, question),
            "tool_policy": question.tool_policy,
            "images": [f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}" for _, data in inputs.attachments],
        }
    except BankError:
        return None


def _shortened(prompt: str) -> str:
    left_out = len(prompt) - _TEXT_START - _TEXT_END
    if len(prompt) <= LONG_TEXT:
        return prompt
    return f"{prompt[:_TEXT_START]}\n\n⋯⋯ 省略 {left_out:,} 个字符 ⋯⋯\n\n{prompt[-_TEXT_END:]}"


def _expected(bank: QuestionBank, question: Question) -> str | None:
    reference = bank.grading(question).reference
    if question.output_type in ("json_fields", "json_answer"):
        return model_answer(reference)
    if len(reference) > _MAX_EXPECTED or question.output_type not in ("structured_text", "text", "json"):
        return None
    return reference.decode("utf-8", "replace")


def _text(store: BenchmarkStore, account: str, artifact_id: str | None) -> str | None:
    """Nothing once the file has expired. The result stays."""
    if artifact_id is None:
        return None
    try:
        return store.read_artifact(account, artifact_id)[1].decode("utf-8", "replace")
    except (BenchmarkError, OSError):
        return None


def read_work(store: BenchmarkStore, account: str, instance_id: str) -> bytes:
    """The page that a model has made."""
    if not store.database.is_empty():
        stored = store.get_instance(account, instance_id)
        for artifact in reversed(stored["artifacts"]):
            if artifact["logical_name"] == PAGE and stored["status"] == "submitted":
                return store.read_artifact(account, artifact["id"])[1]
    raise not_found()
