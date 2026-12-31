"""The ladder that everybody shares: one board for each set of questions, and an overall one that adds them up.

Only people who may run evaluations decide which results enter. No other rule adds or removes one."""

from __future__ import annotations

import math
import sqlite3

from .bank import QuestionBank
from .bank.registry import BOARDS, EVERYTHING, RANKED
from .errors import BenchmarkError, not_found
from .points import BY_LENGTH, Standing, board_id, is_text, measure
from .reports import RESULT, TARGET, read_row
from .store import BenchmarkStore

# What the overall board adds for solving the text questions with few tokens. No other board knows of it.
EFFICIENCY = 2_000
# Output tokens for each question, thinking included. This many or fewer are fully efficient, and every doubling
# costs a quarter, so nothing is left at 64,000. Set from the first complete runs, which took 4,900 to 23,900.
_LEAST_TOKENS = 4_000
_DOUBLINGS = 4


def _measure(db: sqlite3.Connection, bank: QuestionBank, target: dict) -> list[Standing]:
    return measure(bank, target, (dict(row) for row in db.execute(f"{RESULT} WHERE i.target_id=?", (target["id"],))))


def _efficiency(solved_text: float, tokens: list[int]) -> float:
    """Few tokens for a wrong answer are no merit, so only solved questions count."""
    if not tokens:
        return 0.0
    mean = max(sum(tokens) / len(tokens), 1)
    return solved_text * min(1.0, max(0.0, 1 - math.log2(mean / _LEAST_TOKENS) / _DOUBLINGS))


def _model(bank: QuestionBank, entries: list[tuple[dict, list[Standing]]]) -> dict:
    """Of all results of a model, the best one of each part counts, and the others only answer what it left open."""
    best: dict[tuple[str, int], Standing] = {}
    sources: dict[str, list[str]] = {target["id"]: [] for target, _ in entries}
    for suite_id in BOARDS:
        for index in range(len(bank.parts(suite_id))):
            place = board_id(suite_id), index
            # Of equally good ones, the newest.
            results = sorted(((target["id"], item) for target, standings in entries for item in standings if (item.board, item.part) == place),
                             key=lambda result: _merit(result[1]), reverse=True)
            for target_id, item in results:
                known = best.get(place)
                best[place] = known.filled(item) if known else item
                if best[place] != known:
                    sources[target_id].append(item.board)
    boards = {}
    for suite_id in BOARDS:
        board = board_id(suite_id)
        counting = [item for item in best.values() if item.board == board]
        whole = len(counting) == len(bank.parts(suite_id))

        def total(values: list[float | None]) -> int | None:
            return round(sum(values)) if whole and None not in values else None

        boards[board] = {
            "points": round(sum(item.points for item in counting), 2),
            "waiting": any(item.waiting for item in counting),
            # Of equal scores, the one with fewer output tokens stands first, and then the faster one. Neither
            # depends on what else the run asked, or on how much of it at a time.
            "output_tokens": total([item.output_tokens for item in counting]),
            "duration_ms": total([item.duration_ms for item in counting]),
            # Only where the texts have several lengths. Without points, nothing of this length was answered.
            "lengths": [{"tokens": length, "points": round(item.lengths[length], 2) if length in item.lengths else None, "full": full}
                        for item in counting if item.lengths for length, full in BY_LENGTH.items()],
            "missing": [question.question_id for index, part in enumerate(bank.parts(suite_id)) if (board, index) not in best
                        for question in part],
        }
    tokens = [count for item in best.values() for count in item.tokens]
    texts = sum(is_text(question) for suite_id in BOARDS for question in bank.suite(suite_id))
    efficiency = round(EFFICIENCY * _efficiency(sum(item.solved_text for item in best.values()), tokens) / texts, 2)
    return {
        **{key: entries[0][0][key] for key in ("cli_type", "provider", "model", "effort")},
        "points": round(sum(board["points"] for board in boards.values()) + efficiency, 2),
        "boards": boards, "efficiency": efficiency, "tokens_per_question": round(sum(tokens) / len(tokens)) if tokens else None,
        "results": [
            {**{key: target[key] for key in ("id", "run_id", "suite_id", "created_at", "cli_type", "cli_version", "provider")},
             # Where it counts. Empty once other results of the model are better and answer everything.
             "boards": list(dict.fromkeys(sources[target["id"]]))}
            for target, _ in entries
        ],
    }


def _merit(item: Standing) -> tuple[float, float, float]:
    """Of equally good results, the one that took fewer tokens, and then the faster one."""
    return (round(item.points, 6), _efficiency(item.solved_text, item.tokens),
            -math.inf if item.duration_ms is None else -item.duration_ms)


def _entered(store: BenchmarkStore, db: sqlite3.Connection) -> dict[tuple, list[tuple[dict, list[Standing]]]]:
    """What has entered, by model and newest first. Another thinking depth is another model. The CLI and its service are not:
    they only pass the questions on, and call the same service by different names."""
    models: dict[tuple, list] = {}
    for row in db.execute(
        f"""SELECT {TARGET},(SELECT created_at FROM benchmark_runs WHERE id=run_id) AS created_at,
                   (SELECT suite_id FROM benchmark_runs WHERE id=run_id) AS suite_id
            FROM benchmark_targets
            WHERE id IN (SELECT l.target_id FROM benchmark_ladder l JOIN benchmark_runs r ON r.id=l.run_id
                         WHERE r.suite_id IN ({",".join("?" * len(RANKED))}))
            ORDER BY created_at DESC,id""", RANKED).fetchall():
        target = read_row(row)
        models.setdefault(_identity(target), []).append((target, _measure(db, store.bank, target)))
    return models


def _identity(target: dict) -> tuple:
    return target["model"], target["effort"]


def _unanswered(standings: list[Standing], entries: list[tuple[dict, list[Standing]]]) -> int:
    """How many questions stay open even with what has entered already."""
    count = 0
    for item in standings:
        for _, others in entries:
            for other in others:
                if (other.board, other.part) == (item.board, item.part):
                    item = item.filled(other)
        count += item.unanswered
    return count


def read(store: BenchmarkStore, account: str) -> dict:
    store.permissions.account(account)
    models: dict[tuple, list] = {}
    if not store.database.is_empty():
        with store.database.transaction() as db:
            models = _entered(store, db)
    return {
        "suite_id": EVERYTHING, "efficiency": EFFICIENCY,
        "boards": [{"id": board_id(suite_id), "suite_id": suite_id, "points": points} for suite_id, points in BOARDS.items()],
        "models": [_model(store.bank, entries) for entries in models.values()],
    }


def _target(db: sqlite3.Connection, target_id: str) -> tuple[dict, sqlite3.Row]:
    run = db.execute(
        "SELECT * FROM benchmark_runs WHERE id=(SELECT run_id FROM benchmark_targets WHERE id=?)", (target_id,)).fetchone()
    if run is None:
        raise not_found()
    return read_row(db.execute(f"SELECT {TARGET} FROM benchmark_targets WHERE id=?", (target_id,)).fetchone()), run


def enter(store: BenchmarkStore, account: str, target_id: str, *, accept_unanswered: bool = False) -> None:
    """Questions without a result of the model count as unsolved, which has to be accepted."""
    store.permissions.require_run(account)
    with store.database.transaction(write=True) as db:
        target, run = _target(db, target_id)
        if run["finished_at"] is None:
            raise BenchmarkError("benchmark_run_busy", "评测还没有结束")
        if run["suite_id"] not in RANKED:
            raise BenchmarkError("benchmark_ladder_suite", "这套题的成绩不能进入天梯")
        if not target["model"]:
            raise BenchmarkError("benchmark_ladder_model", "评测时没有指定模型，不能进入天梯")
        unanswered = _unanswered(_measure(db, store.bank, target), _entered(store, db).get(_identity(target), []))
        if unanswered and not accept_unanswered:
            raise BenchmarkError("benchmark_ladder_unanswered", f"有 {unanswered} 题没有该模型的有效结果，在天梯上暂按 0 分计。")
        db.execute("INSERT OR IGNORE INTO benchmark_ladder (target_id,run_id) VALUES (?,?)", (target_id, run["id"]))
        db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (run["id"],))


def leave(store: BenchmarkStore, account: str, target_id: str) -> None:
    store.permissions.require_run(account)
    with store.database.transaction(write=True) as db:
        _, run = _target(db, target_id)
        db.execute("DELETE FROM benchmark_ladder WHERE target_id=?", (target_id,))
        db.execute("UPDATE benchmark_runs SET revision=revision+1 WHERE id=?", (run["id"],))
