"""The ladder of an account: what its tested models solved, by ability. The page adds up the score.

Only the account decides which results enter. No other rule adds or removes one."""

from __future__ import annotations

import json
import sqlite3

from .bank import QuestionBank
from .bank.registry import LADDER
from .contracts import Question
from .errors import BenchmarkError, not_found
from .reports import RESULT, TARGET, read_row
from .store import BenchmarkStore

# A question belongs to one ability, by its first dimension.
_ABILITIES = {
    "reasoning": ("reasoning",), "coding": ("coding",), "seeing": ("vision", "spatial"), "instructions": ("instructions",),
}
# Placeholders until the account sets its own. They add up to 100.
_WEIGHTS = {"reasoning": 40, "coding": 25, "seeing": 20, "instructions": 15}
# The model answered, or took too long. Whatever else ended a call says nothing about the model.
_ANSWERED = {"passed", "partial", "incorrect", "format_error", "rule_violation", "model_timeout"}


def _abilities(bank: QuestionBank) -> dict[str, list[Question]]:
    questions = bank.suite(LADDER)
    return {name: [item for item in questions if item.dimensions[0] in dimensions]
            for name, dimensions in _ABILITIES.items()}


def _is_answered(target: dict, result: dict) -> bool:
    if result["skip_reason"] == "requires_native_image":
        # A vendor knows whether its models read images. The Harness and other services may be wrong about it.
        return target["cli_type"] != "deepseek" and target["provider"] == "official"
    return result["status"] in _ANSWERED and not result["identity_mismatch"]


def _standing(db: sqlite3.Connection, bank: QuestionBank, target: dict) -> dict:
    """How much of each ability was solved, and how many questions have no result of this model."""
    results: dict[tuple[str, str], list[dict]] = {}
    for row in db.execute(f"{RESULT} WHERE i.target_id=?", (target["id"],)):
        results.setdefault((row["question_id"], row["comparison_key"]), []).append(dict(row))
    solved, unanswered = {}, 0
    for ability, questions in _abilities(bank).items():
        solved[ability] = 0.0
        for question in questions:
            own = results.get((question.question_id, question.instance_digest), [])
            valid = [item for item in own if _is_answered(target, item)]
            unanswered += not own or len(valid) < len(own)
            # Every repetition counts for its share.
            solved[ability] += sum(item["status"] == "passed" for item in valid) / max(1, len(own))
    return {"solved": {name: round(value, 4) for name, value in solved.items()}, "unanswered": unanswered}


def read(store: BenchmarkStore, owner: str) -> dict:
    """Every entered result by itself. The best one of a model depends on the weights."""
    store.permissions.account(owner)
    weights, results = _WEIGHTS, []
    if not store.database.is_empty():
        with store.database.transaction() as db:
            if own := db.execute("SELECT weights_json FROM benchmark_ladder_weights WHERE owner_account_id=?", (owner,)).fetchone():
                weights = json.loads(own[0])
            targets = [read_row(row) for row in db.execute(
                f"""SELECT {TARGET},(SELECT created_at FROM benchmark_runs WHERE id=run_id) AS created_at FROM benchmark_targets
                    WHERE id IN (SELECT l.target_id FROM benchmark_ladder l JOIN benchmark_runs r ON r.id=l.run_id
                                 WHERE r.owner_account_id=? AND r.suite_id=?)
                    ORDER BY created_at DESC,id""", (owner, LADDER))]
            results = [{**target, **_standing(db, store.bank, target)} for target in targets]
    return {
        "suite_id": LADDER, "results": results,
        "abilities": [{"id": name, "questions": len(questions), "weight": weights[name]}
                      for name, questions in _abilities(store.bank).items()],
    }


def _target(db: sqlite3.Connection, owner: str, target_id: str) -> tuple[dict, sqlite3.Row]:
    run = db.execute(
        """SELECT * FROM benchmark_runs WHERE owner_account_id=?
           AND id=(SELECT run_id FROM benchmark_targets WHERE id=?)""", (owner, target_id)).fetchone()
    if run is None:
        raise not_found()
    return read_row(db.execute(f"SELECT {TARGET} FROM benchmark_targets WHERE id=?", (target_id,)).fetchone()), run


def enter(store: BenchmarkStore, owner: str, target_id: str, *, accept_unanswered: bool = False) -> None:
    """Questions without a result of the model count as unsolved, which the account has to accept."""
    store.permissions.account(owner)
    with store.database.transaction(write=True) as db:
        target, run = _target(db, owner, target_id)
        if run["finished_at"] is None:
            raise BenchmarkError("benchmark_run_busy", "评测还没有结束")
        if run["suite_id"] != LADDER:
            raise BenchmarkError("benchmark_ladder_suite", "只有完整题集的成绩可以进入天梯")
        if not target["model"]:
            raise BenchmarkError("benchmark_ladder_model", "评测时没有指定模型，不能进入天梯")
        unanswered = _standing(db, store.bank, target)["unanswered"]
        if unanswered and not accept_unanswered:
            raise BenchmarkError("benchmark_ladder_unanswered", f"有 {unanswered} 题没有该模型的有效结果，在天梯上按 0 分计。")
        db.execute("INSERT OR IGNORE INTO benchmark_ladder (target_id,run_id) VALUES (?,?)", (target_id, run["id"]))
        db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (run["id"],))


def leave(store: BenchmarkStore, owner: str, target_id: str) -> None:
    store.permissions.account(owner)
    with store.database.transaction(write=True) as db:
        _, run = _target(db, owner, target_id)
        db.execute("DELETE FROM benchmark_ladder WHERE target_id=?", (target_id,))
        db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (run["id"],))


def set_weights(store: BenchmarkStore, owner: str, weights: dict[str, int]) -> None:
    store.permissions.account(owner)
    if (weights.keys() != _ABILITIES.keys() or any(type(value) is not int or value < 0 for value in weights.values())
            or sum(weights.values()) != 100):
        raise ValueError("invalid weights")
    with store.database.transaction(write=True) as db:
        db.execute("INSERT OR REPLACE INTO benchmark_ladder_weights VALUES (?,?)", (owner, json.dumps(weights)))
