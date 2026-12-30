"""What results are worth on the boards of the ladder."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .bank import QuestionBank
from .bank.registry import BOARDS
from .contracts import Question

# The model answered, or took too long. Whatever else ended a call says nothing about the model.
_ANSWERED = {"passed", "partial", "incorrect", "format_error", "rule_violation", "submitted", "model_timeout"}
# The projects take the most work. The other questions of their board share the rest evenly.
_WORTH = {"dunlin": 3_000, "window": 1_500, "wal": 1_500}
# By first dimension. These count by their score, every other question only once it is solved.
_BY_SCORE = {"project", "knowledge", "design"}
_TEXT = {"reasoning", "coding", "instructions"}


@dataclass
class Standing:
    """What the results of a target say about one part of a board."""

    board: str
    part: int
    points: float = 0.0
    # Questions without a result of the model.
    unanswered: int = 0
    # A work has no points as long as it waits for the account.
    waiting: bool = False
    # The answering time of all questions together. None once it is not known for one of them.
    duration_ms: float | None = 0.0
    # Of the text questions, for the efficiency.
    solved_text: float = 0.0
    tokens: list[int] = field(default_factory=list)


def is_text(question: Question) -> bool:
    """The Harness reports no tokens for questions with pictures, so these say nothing about efficiency for any model."""
    return question.dimensions[0] in _TEXT and not question.attachments


def is_answered(target: dict, result: dict) -> bool:
    if result["skip_reason"] == "requires_native_image":
        # A vendor knows whether its models read images. The Harness and other services may be wrong about it.
        return target["cli_type"] != "deepseek" and target["provider"] == "official"
    return result["status"] in _ANSWERED and not result["identity_mismatch"]


def solved(result: dict) -> float:
    """1 once the answer is right, less if it came late. Partial credit is not a solution."""
    if result["status"] == "passed":
        return 1.0
    late = result["status"] == "partial" and result["diagnostic_score"] == result["max_score"]
    return result["score"] / result["max_score"] if late else 0.0


def measure(bank: QuestionBank, target: dict, results: Iterable[dict], suite_ids: Iterable[str] = tuple(BOARDS)) -> list[Standing]:
    """Only the parts that the target was asked about. What is missing from one of them counts as unsolved."""
    own: dict[tuple[str, str], list[dict]] = {}
    for result in results:
        own.setdefault((result["question_id"], result["comparison_key"]), []).append(result)
    found = []
    for suite_id in suite_ids:
        questions = bank.suite(suite_id)
        set_apart = [_WORTH[question.family] for question in questions if question.family in _WORTH]
        usual = (BOARDS[suite_id] - sum(set_apart)) / max(1, len(questions) - len(set_apart))
        for index, part in enumerate(bank.parts(suite_id)):
            asked = [(question, own.get((question.question_id, question.instance_digest), [])) for question in part]
            if not any(rows for _, rows in asked):
                continue
            standing = Standing(board_id(suite_id), index)
            for question, rows in asked:
                valid = [row for row in rows if is_answered(target, row)]
                standing.unanswered += not rows or len(valid) < len(rows)
                times = [row["duration_ms"] for row in valid]
                if not rows or len(valid) < len(rows) or None in times:
                    standing.duration_ms = None  # What was never answered would look fast.
                elif standing.duration_ms is not None:
                    standing.duration_ms += sum(times) / len(times)
                standing.waiting |= any(row["status"] == "submitted" for row in valid)
                by_score = question.dimensions[0] in _BY_SCORE
                # Every repetition counts for its share.
                share = sum((row["score"] or 0) / row["max_score"] if by_score else solved(row) for row in valid) / max(1, len(rows))
                standing.points += share * _WORTH.get(question.family, usual)
                if is_text(question):
                    standing.solved_text += share
                    standing.tokens += [row["output_tokens"] for row in valid if row["output_tokens"] is not None]
            found.append(standing)
    return found


def board_id(suite_id: str) -> str:
    """Stays the same when the board gets a new version of its questions."""
    return suite_id.partition("@")[0]
