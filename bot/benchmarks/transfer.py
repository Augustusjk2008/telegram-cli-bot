"""Finished runs as one file: to keep them, or to take them to another Orbit. See "Export and import" in PROTOCOL.md."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import sqlite3
import zipfile
from collections.abc import Sequence
from dataclasses import asdict, fields
from typing import BinaryIO

from .artifacts import MAX_ARTIFACT_BYTES, Artifact, check_artifacts
from .bank.registry import BankError
from .contracts import Grade, digest
from .errors import BenchmarkError, not_found
from .records import AttemptMetrics, RunSettings, TargetSnapshot
from .reports import read_row
from .store import _ACTIVE, _GRADED, _SUBMITTED, _UNSCORED, BenchmarkStore, _id, _json

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 256 * 1024 * 1024
_MAX_RECORDS_BYTES = 128 * 1024 * 1024
_MAX_CONTENT_BYTES = 1024 * 1024 * 1024
_FORMAT, _VERSION = "orbit-benchmark-records", 1
_RECORDS = "records.json"
_DAY = 86_400_000

_METRICS = tuple(field.name for field in fields(AttemptMetrics))
_SNAPSHOT = tuple(field.name for field in fields(TargetSnapshot))
# Neither accounts nor what only this host needs. Whether a run is pinned or on the ladder is up to each Orbit.
_COLUMNS = {
    "runs": ("id", "title", "suite_id", "suite_version", "suite_digest", "seed_manifest_json", "settings_json", "status",
             "created_at", "started_at", "finished_at", "stop_reason"),
    "targets": ("id", "ordinal", *(f"{name}_json" if name == "capabilities" else name for name in _SNAPSHOT), "status", "stop_reason"),
    "instances": ("id", "target_id", "ordinal", "question_id", "family", "difficulty", "seed", "instance_digest", "input_digest",
                  "problem_digest", "prompt_digest", "attachment_digest", "grader_version", "grader_digest", "max_score",
                  "tool_policy", "repetition", "status", "skip_reason"),
    "attempts": ("id", "instance_id", "attempt_number", "attempt_kind", "status", "started_at", "finished_at",
                 *(f"{name}_json" if name == "tool_categories" else name for name in _METRICS)),
    "grades": ("attempt_id", "grader_version", "grader_digest", "instance_digest", "status", "score", "diagnostic_score",
               "max_score", "passed", "details_json", "created_at"),
    "ratings": ("attempt_id", "score", "updated_at"),
}
_FLAGS = ("usage_complete", "identity_mismatch", "output_truncated", "passed")
_FINISHED = {"completed", "incomplete", "cancelled", "interrupted"}
_ENDED = _GRADED | _UNSCORED | {_SUBMITTED}
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,127}")
_HASH = re.compile(r"[0-9a-f]{64}")


def export_runs(store: BenchmarkStore, account: str, run_ids: Sequence[str] = ()) -> bytes:
    """The chosen runs, or every finished one. An answer whose file has expired is left out, its result is not."""
    store.permissions.account(account)
    if store.database.is_empty():
        raise not_found()
    if not run_ids:
        with store.database.transaction() as db:
            run_ids = [row["id"] for row in db.execute(
                "SELECT id FROM benchmark_runs WHERE finished_at IS NOT NULL ORDER BY created_at DESC,id")]
        if not run_ids:
            raise not_found()
    buffer, written, runs = io.BytesIO(), set(), []
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for run_id in dict.fromkeys(run_ids):
            with store.database.transaction() as db:
                runs.append(_collect(store, db, run_id, bundle, written))
            if buffer.tell() > MAX_FILE_BYTES:
                raise BenchmarkError("benchmark_export_too_large", "记录过大，请分批导出", status=413)
        bundle.writestr(_RECORDS, _json({"format": _FORMAT, "version": _VERSION, "runs": runs}))
    return buffer.getvalue()


def _collect(store: BenchmarkStore, db: sqlite3.Connection, run_id: str, bundle: zipfile.ZipFile, written: set[str]) -> dict:
    row = db.execute(f"SELECT {','.join(_COLUMNS['runs'])} FROM benchmark_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise not_found()
    if row["status"] in _ACTIVE:
        raise BenchmarkError("benchmark_run_busy", "评测还没有结束，不能导出")
    record = {"run": read_row(row), "artifacts": []}
    for table, columns in _COLUMNS.items():
        if table != "runs":
            # Of several attempts or grades, the last one counts.
            record[table] = [read_row(item) for item in db.execute(
                f"SELECT {','.join(columns)} FROM benchmark_{table} WHERE run_id=? ORDER BY rowid", (run_id,))]
    for grade in record["grades"]:
        grade["passed"] = None if grade["passed"] is None else bool(grade["passed"])
    for item in db.execute("SELECT * FROM benchmark_artifacts WHERE run_id=? ORDER BY rowid", (run_id,)):
        try:
            data = store.database.files.read(item)
        except BenchmarkError:
            logger.warning("评测文件不可用，未导出 %s", item["id"])
            continue
        if item["sha256"] not in written:
            written.add(item["sha256"])
            bundle.writestr(f"files/{item['sha256']}", data)
        record["artifacts"].append({key: item[key] for key in ("attempt_id", "logical_name", "sha256", "created_at")})
    return record


def import_runs(store: BenchmarkStore, account: str, file: BinaryIO) -> dict:
    """Add the runs that are not here yet, all of them or none. A run that is here stays as it is.

    The file can come from anywhere, so everything in it is checked, but its grades are taken as they are.
    """
    store.permissions.require_run(account)
    keys: list[str] = []
    try:
        with zipfile.ZipFile(file) as bundle:
            if sum(info.file_size for info in bundle.infolist()) > _MAX_CONTENT_BYTES:
                raise ValueError("too large")
            content = json.loads(_member(bundle, _RECORDS, _MAX_RECORDS_BYTES))
            if content["format"] != _FORMAT:
                raise ValueError("another format")
            if type(content["version"]) is not int or content["version"] > _VERSION:
                raise BenchmarkError("benchmark_import_newer", "文件来自更新的版本，请先更新 Orbit")
            records = content["runs"]
            _check(isinstance(records, list) and records)
            ids = [_named(record["run"]["id"], "run") for record in records]
            _check(len(set(ids)) == len(ids))
            with store.database.transaction() as db:
                known = {run_id for run_id in ids if db.execute("SELECT 1 FROM benchmark_runs WHERE id=?", (run_id,)).fetchone()}
            added = [record for record in records if record["run"]["id"] not in known]
            for record in added:
                try:
                    store.bank.suite(record["run"]["suite_id"])
                except BankError:
                    raise BenchmarkError("benchmark_import_newer", "文件中有未知的题集，请先更新 Orbit") from None
            if added:
                # Files are journaled before they are written, so that nothing stays behind after a crash.
                journal = [(_id("art"), record["run"]["id"]) for record in added for _ in record["artifacts"]]
                with store.database.transaction(write=True) as db:
                    db.executemany("INSERT INTO benchmark_unlinks (artifact_id,run_id,staging) VALUES (?,?,1)", journal)
                keys = [key for key, _ in journal]
                left = iter(keys)
                with store.database.transaction(write=True) as db:
                    store.permissions.require_run(account)
                    for record in added:
                        _add(store, db, account, record, bundle, left)
    except BaseException as exc:
        if keys:
            store.database.retry_unlinks(abandoned=tuple(keys))
        if isinstance(exc, (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError, NotImplementedError,
                            RuntimeError, EOFError, zipfile.BadZipFile, zipfile.zlib.error, sqlite3.IntegrityError)):
            raise BenchmarkError("benchmark_import_invalid", "不是有效的评测记录文件", status=400) from exc
        raise
    return {"imported": [record["run"]["id"] for record in added], "existing": [run_id for run_id in ids if run_id in known]}


def _add(store: BenchmarkStore, db: sqlite3.Connection, account: str, record: dict, bundle: zipfile.ZipFile, keys) -> None:
    run, now = record["run"], store._clock()
    settings = RunSettings(**run["settings"])
    _check(run["status"] in _FINISHED and isinstance(run["seed_manifest"], list) and record["targets"] and record["instances"])
    finished = _count(run["finished_at"])
    # An old run keeps its answers here as long as a new one does.
    retention = settings.retention_days
    if retention is not None:
        retention += max(0, now - finished) // _DAY
    _insert(db, "runs", {
        **{key: run[key] for key in ("id", "suite_id", "status")}, "owner_account_id": account, "anchor_bot_alias": "", "anchor_identity": "",
        "title": _text(run["title"], 160), "suite_version": _text(run["suite_version"]), "suite_digest": _hash(run["suite_digest"]),
        "execution_profile": settings.execution_profile, "seed_manifest_json": _json(run["seed_manifest"]),
        "settings_json": _json(asdict(settings)), "request_key": f"import-{run['id']}", "request_digest": digest(["import", run["id"]]),
        "created_at": _count(run["created_at"]), "started_at": _count(run["started_at"], optional=True), "finished_at": finished,
        "stop_reason": _code(run["stop_reason"]), "retention_days": retention,
    })
    for target in record["targets"]:
        snapshot = TargetSnapshot(**{**{key: target[key] for key in _SNAPSHOT}, "capabilities": tuple(target["capabilities"])})
        _check(target["status"] in _FINISHED)
        _insert(db, "targets", {
            **{key: getattr(snapshot, key) for key in _SNAPSHOT if key != "capabilities"}, "capabilities_json": _json(snapshot.capabilities),
            "id": _named(target["id"], "target"), "run_id": run["id"], "ordinal": _count(target["ordinal"]),
            "target_fingerprint": snapshot.fingerprint, "status": target["status"], "stop_reason": _code(target["stop_reason"]),
        })
    instances = {}
    for instance in record["instances"]:
        _check(instance["status"] in _ENDED and _count(instance["max_score"]) and _count(instance["repetition"]) and type(instance["seed"]) is int)
        for key in ("question_id", "family", "tool_policy"):
            _check(_NAME.fullmatch(instance[key]))
        for key in ("instance_digest", "input_digest", "problem_digest", "prompt_digest", "attachment_digest", "grader_digest"):
            _hash(instance[key])
        _text(instance["grader_version"])
        _check(instance["difficulty"] is None or _text(instance["difficulty"]))
        instances[_named(instance["id"], "instance")] = instance
        _insert(db, "instances", {
            **{key: instance[key] for key in _COLUMNS["instances"]}, "run_id": run["id"], "ordinal": _count(instance["ordinal"]),
            "skip_reason": _code(instance["skip_reason"]),
        })
    attempts = {}
    for attempt in record["attempts"]:
        # What the host never got to measure has no policy either.
        policy = attempt["tool_policy_status"]
        metrics = AttemptMetrics(**{**{key: attempt[key] for key in _METRICS}, "tool_categories": tuple(attempt["tool_categories"]),
                                    "tool_policy_status": "unverified" if policy is None else policy})
        _check(attempt["status"] in _ENDED and type(metrics.identity_mismatch) is bool and type(metrics.output_truncated) is bool)
        _check(metrics.error_summary is None or _text(metrics.error_summary, 10_000))
        attempts[_named(attempt["id"], "attempt")] = {**instances[attempt["instance_id"]], "id": attempt["id"],
                                                      "instance_id": attempt["instance_id"], "run_id": run["id"], "status": attempt["status"]}
        _insert(db, "attempts", {
            **{key: getattr(metrics, key) for key in _METRICS if key != "tool_categories"}, "tool_categories_json": _json(metrics.tool_categories),
            "tool_policy_status": policy, "id": attempt["id"], "run_id": run["id"], "instance_id": attempt["instance_id"], "stage_id": "",
            "attempt_number": _count(attempt["attempt_number"]), "attempt_kind": _code(attempt["attempt_kind"]) or "initial",
            "status": attempt["status"], "started_at": _count(attempt["started_at"]), "finished_at": _count(attempt["finished_at"], optional=True),
        })
    for grade in record["grades"]:
        attempt = attempts[grade["attempt_id"]]
        _check(isinstance(grade["details"], dict))
        store._insert_grade(db, attempt, Grade(
            attempt["question_id"], _hash(grade["instance_digest"]), _text(grade["grader_version"]), _hash(grade["grader_digest"]),
            grade["status"], grade["max_score"], grade["score"], grade["diagnostic_score"], grade["passed"], grade["details"],
        ), _count(grade["created_at"]))
    for rating in record["ratings"]:
        attempt = attempts[rating["attempt_id"]]
        _check(attempt["status"] == _SUBMITTED and _count(rating["score"]) <= 100)
        _insert(db, "ratings", {"attempt_id": attempt["id"], "instance_id": attempt["instance_id"], "run_id": run["id"],
                                "score": rating["score"], "updated_at": _count(rating["updated_at"])})
    files: dict[str, list[Artifact]] = {}
    for item in record["artifacts"]:
        attempt = attempts[item["attempt_id"]]
        data = _member(bundle, f"files/{_hash(item['sha256'])}", MAX_ARTIFACT_BYTES)
        _check(hashlib.sha256(data).hexdigest() == item["sha256"])
        artifact = Artifact(item["logical_name"], data)
        own = files.setdefault(attempt["id"], [])
        own.append(artifact)
        check_artifacts(tuple(own))
        store.database.files.write(db, attempt, artifact, _count(item["created_at"]), next(keys))


def _insert(db: sqlite3.Connection, table: str, row: dict) -> None:
    db.execute(f"INSERT INTO benchmark_{table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def _member(bundle: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """A size in the directory of the file is only a claim."""
    with bundle.open(name) as stream:
        data = stream.read(limit + 1)
    _check(len(data) <= limit)
    return data


def _check(valid: object) -> None:
    if not valid:
        raise ValueError("invalid benchmark record")


def _named(value: str, prefix: str) -> str:
    _check(re.fullmatch(rf"{prefix}_[0-9a-f]{{32}}", value))
    return value


def _hash(value: str) -> str:
    _check(_HASH.fullmatch(value))
    return value


def _code(value: str | None) -> str | None:
    _check(value is None or _NAME.fullmatch(value))
    return value


def _text(value: str, limit: int = 256) -> str:
    _check(isinstance(value, str) and len(value) <= limit)
    return value


def _count(value: int | None, *, optional: bool = False) -> int | None:
    _check(value is None and optional or type(value) is int and 0 <= value < 2**53)
    return value
