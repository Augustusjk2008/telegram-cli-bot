"""What results are worth on the boards of the ladder."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from .bank import QuestionBank
from .bank.registry import BOARDS
from .context import too_long_for
from .contracts import Question

# The model answered, or took too long. Whatever else ended a call says nothing about the model.
_ANSWERED = {"passed", "partial", "incorrect", "format_error", "rule_violation", "submitted", "model_timeout"}
# The projects take the most work. The other questions of their board share the rest evenly.
_WORTH = {"dunlin": 3_000, "window": 1_500, "wal": 1_500}
# The same programs at every length, in thousands of tokens. The longer the text, the more its programs are worth.
BY_LENGTH = {64: 2_000, 200: 3_500, 400: 4_500}
# By first dimension. These count by their score, every other question only once it is solved.
_BY_SCORE = {"project", "knowledge", "design", "attention", "challenge"}
_TEXT = {"reasoning", "coding", "instructions"}


@dataclass(frozen=True)
class Mark:
    """What the results of a target say about one question."""

    points: float
    # Without a result of the model, at least for one of the repetitions.
    open: bool
    # A work has no points as long as it waits for the account.
    waiting: bool
    # The mean of the repetitions. None once it is not known for one of them.
    duration_ms: float | None
    output_tokens: float | None
    # Of a text in one of several lengths, once the model has answered.
    length: int | None
    # Of a text question, for the efficiency.
    solved_text: float
    tokens: tuple[int, ...]


def _total(values: Iterable[float | None]) -> float | None:
    """What was never answered would look fast and frugal."""
    known = list(values)
    return None if None in known else sum(known)


@dataclass(frozen=True)
class Standing:
    """What the results of a target say about one part of a board."""

    board: str
    part: int
    marks: Mapping[str, Mark]

    @property
    def points(self) -> float:
        return sum(mark.points for mark in self.marks.values())

    @property
    def unanswered(self) -> int:
        return sum(mark.open for mark in self.marks.values())

    @property
    def waiting(self) -> bool:
        return any(mark.waiting for mark in self.marks.values())

    @property
    def duration_ms(self) -> float | None:
        """The answering time of all questions together."""
        return _total(mark.duration_ms for mark in self.marks.values())

    @property
    def output_tokens(self) -> float | None:
        return _total(mark.output_tokens for mark in self.marks.values())

    @property
    def lengths(self) -> dict[int, float]:
        """What was scored at each length, where the texts have several."""
        found: dict[int, float] = {}
        for mark in self.marks.values():
            if mark.length is not None:
                found[mark.length] = found.get(mark.length, 0) + mark.points
        return found

    @property
    def solved_text(self) -> float:
        return sum(mark.solved_text for mark in self.marks.values())

    @property
    def tokens(self) -> list[int]:
        return [count for mark in self.marks.values() for count in mark.tokens]

    def filled(self, other: Standing) -> Standing:
        """The same with the answers of ``other`` to what is still open. Whatever was answered stays, and no points are lost."""
        def fits(mark: Mark, found: Mark) -> bool:
            return mark.open and not found.open and found.points >= mark.points

        return replace(self, marks={
            question: other.marks[question] if fits(mark, other.marks[question]) else mark for question, mark in self.marks.items()
        })


def is_text(question: Question) -> bool:
    """The Harness reports no tokens for questions with pictures, so these say nothing about efficiency for any model."""
    return question.dimensions[0] in _TEXT and not question.attachments


def is_answered(target: dict, result: dict) -> bool:
    if result["skip_reason"] == "requires_native_image":
        # A vendor knows whether its models read images. The Harness and other services may be wrong about it.
        return target["cli_type"] != "deepseek" and target["provider"] == "official"
    if result["skip_reason"] and too_long_for(target["model"], result["skip_reason"].removeprefix("requires_")):
        # The model itself is too small for the text, whoever serves it.
        return True
    return result["status"] in _ANSWERED and not result["identity_mismatch"]


def solved(result: dict) -> float:
    """1 once the answer is right, less if it came late. Partial credit is not a solution."""
    if result["status"] == "passed":
        return 1.0
    late = result["status"] == "partial" and result["diagnostic_score"] == result["max_score"]
    return result["score"] / result["max_score"] if late else 0.0


def _worths(suite_id: str, questions: Sequence[Question]) -> dict[str, float]:
    """By question. Some are worth something of their own, the others share the rest of the board."""
    at_length = Counter(question.level for question in questions if question.family == "tarn")
    own = {question.question_id: BY_LENGTH[question.level] / at_length[question.level] if question.family == "tarn"
           else _WORTH[question.family] for question in questions if question.family == "tarn" or question.family in _WORTH}
    usual = (BOARDS[suite_id] - sum(own.values())) / max(1, len(questions) - len(own))
    return {question.question_id: own.get(question.question_id, usual) for question in questions}


def measure(bank: QuestionBank, target: dict, results: Iterable[dict], suite_ids: Iterable[str] = tuple(BOARDS)) -> list[Standing]:
    """Only the parts that the target was asked about. What is missing from one of them counts as unsolved."""
    own: dict[tuple[str, str], list[dict]] = {}
    for result in results:
        own.setdefault((result["question_id"], result["comparison_key"]), []).append(result)
    found = []
    for suite_id in suite_ids:
        worth = _worths(suite_id, bank.suite(suite_id))
        for index, part in enumerate(bank.parts(suite_id)):
            asked = [(question, own.get((question.question_id, question.instance_digest), [])) for question in part]
            if not any(rows for _, rows in asked):
                continue
            found.append(Standing(board_id(suite_id), index, {
                question.question_id: _mark(target, question, rows, worth[question.question_id]) for question, rows in asked}))
    return found


def _mark(target: dict, question: Question, rows: list[dict], worth: float) -> Mark:
    valid = [row for row in rows if is_answered(target, row)]
    unanswered = not rows or len(valid) < len(rows)

    def mean(name: str) -> float | None:
        spent = [row[name] for row in valid]
        return None if unanswered or None in spent else sum(spent) / len(spent)

    by_score = question.dimensions[0] in _BY_SCORE
    # Every repetition counts for its share.
    share = sum((row["score"] or 0) / row["max_score"] if by_score else solved(row) for row in valid) / max(1, len(rows))
    text = is_text(question)
    return Mark(
        points=share * worth, open=unanswered, waiting=any(row["status"] == "submitted" for row in valid),
        duration_ms=mean("duration_ms"), output_tokens=mean("output_tokens"),
        length=question.level if valid and question.family == "tarn" else None, solved_text=share if text else 0.0,
        tokens=tuple(row["output_tokens"] for row in valid if row["output_tokens"] is not None) if text else (),
    )


def board_id(suite_id: str) -> str:
    """Stays the same when the board gets a new version of its questions."""
    return suite_id.partition("@")[0]
