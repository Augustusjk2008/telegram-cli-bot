"""The ladder that everybody shares: one board for each set of questions, and an overall one that adds them up.

Only people who may run evaluations decide which results enter. No other rule adds or removes one."""

from __future__ import annotations

import math
import sqlite3

from .bank import QuestionBank
from .bank.registry import BOARDS, CHALLENGES, EVERYTHING, RANKED
from .errors import BenchmarkError, not_found
from .points import BY_LENGTH, Mark, Standing, board_id, measure, worths
from .reports import RESULT, TARGET, read_row
from .store import BenchmarkStore


def _measure(db: sqlite3.Connection, bank: QuestionBank, target: dict) -> list[Standing]:
    return measure(bank, target, (dict(row) for row in db.execute(f"{RESULT} WHERE i.target_id=?", (target["id"],))))


def _areas(bank: QuestionBank, best: dict[tuple[str, int], Standing] | None = None) -> dict[str, list[tuple[str, float, Mark | None]]]:
    """The boards as the page shows them: the very hard questions have none of their own there, each belongs to its area."""
    areas: dict[str, list[tuple[str, float, Mark | None]]] = {}
    for suite_id in BOARDS:
        board = board_id(suite_id)
        worth = worths(suite_id, bank.suite(suite_id))
        for index, part in enumerate(bank.parts(suite_id)):
            standing = (best or {}).get((board, index))
            for question in part:
                areas.setdefault(CHALLENGES.get(question.family, board), []).append(
                    (question.family, worth[question.question_id], standing.marks[question.question_id] if standing else None))
    return areas


def _area(questions: list[tuple[str, float, Mark | None]]) -> dict:
    answered = [mark for _, _, mark in questions if mark and not mark.open]

    def total(name: str) -> int | None:
        spent = [getattr(mark, name) for mark in answered]
        return None if not spent or None in spent else round(sum(spent))

    return {
        "points": round(sum(mark.points for _, _, mark in questions if mark), 2),
        # What the questions without a result could still add.
        "open": round(sum(worth - (mark.points if mark else 0) for _, worth, mark in questions if mark is None or mark.open), 2),
        # Of equal scores, the one with fewer output tokens stands first, and then the faster one. Both are those of
        # the answered questions, and neither depends on what else the run asked, or on how much of it at a time.
        "output_tokens": total("output_tokens"), "duration_ms": total("duration_ms"),
        "challenge": next(({"points": None if mark is None or mark.open else round(mark.points, 2), "full": worth}
                           for family, worth, mark in questions if family in CHALLENGES), None),
    }


def _best(entries: list[tuple[dict, list[Standing]]]) -> dict[tuple[str, int], dict[str, tuple[str, Mark]]]:
    """By part and question, the best of what the results say, together with the target that it comes from."""
    best: dict[tuple[str, int], dict[str, tuple[str, Mark]]] = {}
    for target, standings in entries:
        for item in standings:
            part = best.setdefault((item.board, item.part), {})
            for question, mark in item.marks.items():
                # Of equally good ones, the first.
                if question not in part or _merit(mark) > _merit(part[question][1]):
                    part[question] = target["id"], mark
    return best


def _model(bank: QuestionBank, entries: list[tuple[dict, list[Standing]]]) -> dict:
    """Of all results of a model, the best one of each question counts, with any CLI and thinking depth."""
    chosen = _best(entries)
    best = {(board, part): Standing(board, part, {question: mark for question, (_, mark) in marks.items()})
            for (board, part), marks in chosen.items()}
    sources: dict[str, list[str]] = {target["id"]: [] for target, _ in entries}
    for suite_id in BOARDS:
        for index in range(len(bank.parts(suite_id))):
            for target_id, mark in chosen.get((board_id(suite_id), index), {}).values():
                if not mark.open:
                    sources[target_id].append(board_id(suite_id))
    boards = {}
    for suite_id in BOARDS:
        board = board_id(suite_id)
        counting = [item for item in best.values() if item.board == board]
        boards[board] = {
            "points": round(sum(item.points for item in counting), 2),
            "waiting": any(item.waiting for _, standings in entries for item in standings if item.board == board),
            # Only where the texts have several lengths. Without points, nothing of this length was answered.
            "lengths": [{"tokens": length, "points": round(item.lengths[length], 2) if length in item.lengths else None, "full": full}
                        for item in counting if item.lengths for length, full in BY_LENGTH.items()],
            "missing": [question.question_id for index, part in enumerate(bank.parts(suite_id)) if (board, index) not in best
                        for question in part],
        }
    tokens = [count for item in best.values() for count in item.tokens]
    return {
        **{key: entries[0][0][key] for key in ("cli_type", "provider", "model", "effort")},
        "points": round(sum(board["points"] for board in boards.values()), 2),
        "boards": boards, "areas": {name: _area(questions) for name, questions in _areas(bank, best).items()},
        # Shown beside the score and never a part of it.
        "tokens_per_question": round(sum(tokens) / len(tokens)) if tokens else None,
        "results": [
            {**{key: target[key] for key in ("id", "run_id", "suite_id", "created_at", "cli_type", "cli_version", "provider", "effort")},
             # Where it counts, and with how many answers. Nowhere once other results of the model are better everywhere.
             "boards": list(dict.fromkeys(sources[target["id"]])), "questions": len(sources[target["id"]])}
            for target, _ in entries
        ],
    }


def _merit(mark: Mark) -> tuple[float, bool, float, float]:
    """Of equal points, an answer is better than none, then the one with fewer tokens, and then the faster one."""
    return (round(mark.points, 6), not mark.open, -math.inf if mark.output_tokens is None else -mark.output_tokens,
            -math.inf if mark.duration_ms is None else -mark.duration_ms)


def _entered(store: BenchmarkStore, db: sqlite3.Connection) -> dict[str, list[tuple[dict, list[Standing]]]]:
    """What has entered, by the name of the model and newest first. Its thinking depths, the CLIs and their services share a place."""
    models: dict[str, list] = {}
    for row in db.execute(
        f"""SELECT {TARGET},(SELECT created_at FROM benchmark_runs WHERE id=run_id) AS created_at,
                   (SELECT suite_id FROM benchmark_runs WHERE id=run_id) AS suite_id
            FROM benchmark_targets
            WHERE id IN (SELECT l.target_id FROM benchmark_ladder l JOIN benchmark_runs r ON r.id=l.run_id
                         WHERE r.suite_id IN ({",".join("?" * len(RANKED))}))
            ORDER BY created_at DESC,id""", RANKED).fetchall():
        target = read_row(row)
        models.setdefault(target["model"], []).append((target, _measure(db, store.bank, target)))
    return models


def _unanswered(target: dict, standings: list[Standing], entries: list[tuple[dict, list[Standing]]]) -> int:
    """How many questions stay open even with what has entered already."""
    best = _best([(target, standings), *entries])
    return sum(best[item.board, item.part][question][1].open for item in standings for question in item.marks)


def read(store: BenchmarkStore, account: str) -> dict:
    store.permissions.account(account)
    models: dict[str, list] = {}
    if not store.database.is_empty():
        with store.database.transaction() as db:
            models = _entered(store, db)
    return {
        "suite_id": EVERYTHING,
        "boards": [{"id": board_id(suite_id), "suite_id": suite_id, "points": points} for suite_id, points in BOARDS.items()],
        "areas": [{"id": name, "points": round(sum(worth for _, worth, _ in questions))} for name, questions in _areas(store.bank).items()],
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
        unanswered = _unanswered(target, _measure(db, store.bank, target), _entered(store, db).get(target["model"], []))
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
