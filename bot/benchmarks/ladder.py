"""The ladder of an account: what its tested models solved, by ability, and how many tokens that took.
The page adds up the score.

Only the account decides which results enter. No other rule adds or removes one."""

from __future__ import annotations

import json
import math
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
_WEIGHTS = {"reasoning": 38, "coding": 24, "seeing": 19, "instructions": 14, "efficiency": 5}
# Output tokens for each question, thinking included. This many or fewer are fully efficient, and every doubling
# costs a quarter, so nothing is left at 64,000. Set from the first complete runs, which took 4,900 to 23,900.
_LEAST_TOKENS = 4_000
_DOUBLINGS = 4
# The model answered, or took too long. Whatever else ended a call says nothing about the model.
_ANSWERED = {"passed", "partial", "incorrect", "format_error", "rule_violation", "model_timeout"}


def _abilities(bank: QuestionBank) -> dict[str, list[Question]]:
    questions = bank.suite(LADDER)
    return {name: [item for item in questions if item.dimensions[0] in dimensions]
            for name, dimensions in _ABILITIES.items()}


def _weights(stored: str | None) -> dict[str, int]:
    """Weights from before efficiency had one keep their proportions and leave it the usual share."""
    if stored is None:
        return _WEIGHTS
    weights = json.loads(stored)
    if "efficiency" in weights:
        return weights
    left = 100 - _WEIGHTS["efficiency"]
    exact = {name: weight * left / 100 for name, weight in weights.items()}
    whole = {name: int(weight) for name, weight in exact.items()}
    for name in sorted(exact, key=lambda name: whole[name] - exact[name])[:left - sum(whole.values())]:
        whole[name] += 1
    return {**whole, "efficiency": _WEIGHTS["efficiency"]}


def _is_answered(target: dict, result: dict) -> bool:
    if result["skip_reason"] == "requires_native_image":
        # A vendor knows whether its models read images. The Harness and other services may be wrong about it.
        return target["cli_type"] != "deepseek" and target["provider"] == "official"
    return result["status"] in _ANSWERED and not result["identity_mismatch"]


def _standing(db: sqlite3.Connection, bank: QuestionBank, target: dict) -> dict:
    """How much of each ability was solved, at what expense, and how many questions have no result of this model."""
    results: dict[tuple[str, str], list[dict]] = {}
    for row in db.execute(f"{RESULT} WHERE i.target_id=?", (target["id"],)):
        results.setdefault((row["question_id"], row["comparison_key"]), []).append(dict(row))
    solved, unanswered = {}, 0
    solved_text, tokens, durations = 0.0, [], []
    for ability, questions in _abilities(bank).items():
        solved[ability] = 0.0
        for question in questions:
            own = results.get((question.question_id, question.instance_digest), [])
            valid = [item for item in own if _is_answered(target, item)]
            unanswered += not own or len(valid) < len(own)
            # Every repetition counts for its share.
            share = sum(item["status"] == "passed" for item in valid) / max(1, len(own))
            solved[ability] += share
            durations += [item["duration_ms"] for item in valid if item["duration_ms"] is not None]
            # The Harness reports no tokens for questions with pictures, so these count for no model.
            if not question.attachments:
                solved_text += share
                tokens += [item["output_tokens"] for item in valid if item["output_tokens"] is not None]
    mean = sum(tokens) / len(tokens) if tokens else None
    # Few tokens for a wrong answer are no merit, so only solved questions count.
    solved["efficiency"] = solved_text * _thrift(mean)
    return {
        "solved": {name: round(value, 4) for name, value in solved.items()}, "unanswered": unanswered,
        "tokens_per_question": mean and round(mean),
        "ms_per_question": round(sum(durations) / len(durations)) if durations else None,
    }


def _thrift(tokens: float | None) -> float:
    if tokens is None:
        return 0.0
    return min(1.0, max(0.0, 1 - math.log2(max(tokens, 1) / _LEAST_TOKENS) / _DOUBLINGS))


def read(store: BenchmarkStore, owner: str) -> dict:
    """Every entered result by itself. The best one of a model depends on the weights."""
    store.permissions.account(owner)
    stored, results = None, []
    if not store.database.is_empty():
        with store.database.transaction() as db:
            if own := db.execute("SELECT weights_json FROM benchmark_ladder_weights WHERE owner_account_id=?", (owner,)).fetchone():
                stored = own[0]
            targets = [read_row(row) for row in db.execute(
                f"""SELECT {TARGET},(SELECT created_at FROM benchmark_runs WHERE id=run_id) AS created_at FROM benchmark_targets
                    WHERE id IN (SELECT l.target_id FROM benchmark_ladder l JOIN benchmark_runs r ON r.id=l.run_id
                                 WHERE r.owner_account_id=? AND r.suite_id=?)
                    ORDER BY created_at DESC,id""", (owner, LADDER))]
            results = [{**target, **_standing(db, store.bank, target)} for target in targets]
    weights = _weights(stored)
    questions = _abilities(store.bank)
    questions["efficiency"] = [item for items in questions.values() for item in items if not item.attachments]
    return {
        "suite_id": LADDER, "results": results,
        "abilities": [{"id": name, "questions": len(items), "weight": weights[name]} for name, items in questions.items()],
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
    if (weights.keys() != _WEIGHTS.keys() or any(type(value) is not int or value < 0 for value in weights.values())
            or sum(weights.values()) != 100):
        raise ValueError("invalid weights")
    with store.database.transaction(write=True) as db:
        db.execute("INSERT OR REPLACE INTO benchmark_ladder_weights VALUES (?,?)", (owner, json.dumps(weights)))
