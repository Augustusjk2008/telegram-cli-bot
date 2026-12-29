"""What an account sees of the question bank and of its own runs. Reads only."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterable

from .bank import QuestionBank
from .bank.registry import LADDER, OFFERED, BankError
from .contracts import Question
from .errors import BenchmarkError, not_found
from .graders.fields import model_answer
from .preflight import REQUIREMENTS
from .store import RESUMED, BenchmarkStore
from .targets import CAPABILITIES

_MAX_EXPECTED = 4096


def _listed(names: Iterable[str]) -> str:
    return ",".join(f"'{name}'" for name in names)


# ``resumable`` is how many questions a resumed run would ask.
_RUN = f"""id,title,suite_id,execution_profile,settings_json,status,stop_reason,
           created_at,started_at,finished_at,revision,pinned,cancel_requested,
           CASE WHEN finished_at IS NULL OR suite_id NOT IN ({_listed(OFFERED)}) THEN 0
                ELSE (SELECT count(*) FROM benchmark_instances WHERE run_id=benchmark_runs.id
                      AND status IN ({_listed(sorted(RESUMED))})) END AS resumable"""
TARGET = """id,run_id,cli_type,cli_version,provider_identity AS provider,effective_model AS model,
             effective_effort AS effort,target_fingerprint AS fingerprint,status,stop_reason,
            EXISTS (SELECT 1 FROM benchmark_ladder WHERE target_id=benchmark_targets.id) AS on_ladder"""
# The newest attempt of a question and the newest grade of that attempt. Once a question is queued again, its
# earlier attempt says nothing about it any more.
RESULT = """
    SELECT i.id,i.target_id,i.question_id,i.family,i.repetition,i.status,i.skip_reason,i.instance_digest AS comparison_key,
           i.max_score,g.score,a.started_at,a.duration_ms,a.input_tokens,a.output_tokens,a.reasoning_tokens,
           a.cost_amount,a.cost_currency,a.error_code,a.identity_mismatch
    FROM benchmark_instances i
    LEFT JOIN benchmark_attempts a ON a.rowid=(SELECT max(rowid) FROM benchmark_attempts WHERE instance_id=i.id)
                                   AND a.status=i.status
    LEFT JOIN benchmark_grades g ON g.rowid=(SELECT max(rowid) FROM benchmark_grades WHERE attempt_id=a.id)"""
_FLAGS = {"pinned", "on_ladder", "cancel_requested", "identity_mismatch", "output_truncated", "usage_complete"}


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
                # Why no target can be asked yet.
                "unavailable": REQUIREMENTS.get(lacking, lacking) if lacking else None, "question_ids": [],
            })
            family["question_ids"].append(question.question_id)
        suites.append({"id": suite_id, "ladder": suite_id == LADDER, "families": list(families.values())})
    return {"suites": suites}


def list_runs(store: BenchmarkStore, owner: str, *, limit: int = 50, offset: int = 0) -> dict:
    """Newest first, with how the questions of each target ended."""
    store.permissions.account(owner)
    if store.database.is_empty():
        return {"runs": [], "more": False}
    with store.database.transaction() as db:
        runs = [read_row(row) for row in db.execute(
            f"SELECT {_RUN} FROM benchmark_runs WHERE owner_account_id=? ORDER BY created_at DESC,id LIMIT ? OFFSET ?",
            (owner, limit + 1, offset),
        )]
        shown = {run["id"]: run for run in runs[:limit]}
        marks = ",".join("?" * len(shown))
        targets = {row["id"]: {**read_row(row), "counts": {}, "results": []} for row in db.execute(
            f"SELECT {TARGET} FROM benchmark_targets WHERE run_id IN ({marks}) ORDER BY run_id,ordinal", tuple(shown))}
        for target_id, status in db.execute(
            f"SELECT target_id,status FROM benchmark_instances WHERE run_id IN ({marks}) ORDER BY run_id,ordinal", tuple(shown),
        ):
            counts, results = targets[target_id]["counts"], targets[target_id]["results"]
            counts[status] = counts.get(status, 0) + 1
            # In the order of the sheet, equal neighbours together.
            if results and results[-1][0] == status:
                results[-1][1] += 1
            else:
                results.append([status, 1])
    for run in shown.values():
        run["targets"] = [target for target in targets.values() if target["run_id"] == run["id"]]
    return {"runs": list(shown.values()), "more": len(runs) > limit}


def run_report(store: BenchmarkStore, owner: str, run_id: str, *, known_revision: int | None = None) -> dict:
    """The state of every question. A page that already has this revision gets no more than that."""
    store.permissions.account(owner)
    if store.database.is_empty():
        raise not_found()
    with store.database.transaction() as db:
        row = db.execute(f"SELECT {_RUN} FROM benchmark_runs WHERE owner_account_id=? AND id=?", (owner, run_id)).fetchone()
        if row is None:
            raise not_found()
        if row["revision"] == known_revision:
            return {"unchanged": True, "revision": known_revision}
        return {
            **read_row(row),
            "targets": [read_row(item) for item in db.execute(
                f"SELECT {TARGET} FROM benchmark_targets WHERE run_id=? ORDER BY ordinal", (run_id,))],
            "instances": [read_row(item) for item in db.execute(
                f"{RESULT} WHERE i.run_id=? ORDER BY i.ordinal", (run_id,))],
        }


def instance_report(store: BenchmarkStore, owner: str, instance_id: str) -> dict:
    """One question with its input, the answer and how it was graded."""
    if store.database.is_empty():
        raise not_found()
    stored = store.get_instance(owner, instance_id)
    with store.database.transaction() as db:
        result = read_row(db.execute(f"{RESULT} WHERE i.id=?", (instance_id,)).fetchone())
        suite_id = db.execute("SELECT suite_id FROM benchmark_runs WHERE id=?", (stored["run_id"],)).fetchone()[0]
    attempt = next((item for item in stored["attempts"][-1:] if item["status"] == stored["status"]), None)
    attempt_id = attempt["id"] if attempt else None
    grades = [grade for grade in stored["grades"] if grade["attempt_id"] == attempt_id]
    return {
        **result,
        "question": _question(store.bank, suite_id, stored),
        "answer": _answer(store, owner, (item for item in stored["artifacts"] if item["attempt_id"] == attempt_id)),
        "checks": grades[-1]["details"].get("checks") if grades else None,
        "reason": grades[-1]["details"].get("reason") if grades else None,
        "grader_version": grades[-1]["grader_version"] if grades else stored["grader_version"],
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
            "prompt": inputs.prompt, "dimensions": list(question.dimensions), "expected": _expected(bank, question),
            "images": [f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}" for _, data in inputs.attachments],
        }
    except BankError:
        return None


def _expected(bank: QuestionBank, question: Question) -> str | None:
    reference = bank.grading(question).reference
    if question.output_type in ("json_fields", "json_answer"):
        return model_answer(reference)
    if len(reference) > _MAX_EXPECTED or question.output_type not in ("structured_text", "text", "json"):
        return None
    return reference.decode("utf-8", "replace")


def _answer(store: BenchmarkStore, owner: str, artifacts: Iterable[dict]) -> str | None:
    """Nothing once the answer has expired. The result stays."""
    for artifact in artifacts:
        if artifact["logical_name"] == "response.txt":
            try:
                return store.read_artifact(owner, artifact["id"])[1].decode("utf-8", "replace")
            except (BenchmarkError, OSError):
                return None
    return None
