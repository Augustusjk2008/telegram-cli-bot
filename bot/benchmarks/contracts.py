"""Serializable question and result identities, separate from the answer key."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal


def digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


# The type of an answer that is a program, which the host runs in a container to grade it.
PROGRAM_ANSWER = "program"


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Grader:
    kind: str
    version: str
    digest: str


@dataclass(frozen=True)
class Question:
    """Immutable host metadata. Only QuestionInput may be given to an adapter."""

    suite_id: str
    suite_digest: str
    question_id: str
    family: str
    generator_version: str
    seed: int
    level: int | None
    difficulty: str | None
    dimensions: tuple[str, ...]
    prompt: Asset
    attachments: tuple[Asset, ...]
    output_type: str
    tool_policy: str
    requirements: tuple[str, ...]
    grader: Grader
    reference_digest: str
    original_grader: Grader | None = None
    document_sha256: str | None = None
    bins: tuple[str, ...] = ()
    grading_mode: str = "automatic"
    max_points: int = 100
    # More time costs points, and at twice this time nothing is left.
    timeout_seconds: int = 900
    # The files that the model works on, as a ZIP.
    project: Asset | None = None

    @property
    def suite_version(self) -> str:
        return self.suite_id.split("@", 1)[1]

    @property
    def input_modalities(self) -> tuple[str, ...]:
        return ("text", "image") if self.attachments else ("text",)

    def missing(self, capabilities: Iterable[str]) -> str | None:
        """The first requirement a target cannot meet. Such a question must never spend a call."""
        return next((name for name in self.requirements if name not in capabilities), None)

    @property
    def input_digest(self) -> str:
        """A shared prompt can ask about a different diagram on every seed."""
        return digest({
            "prompt": self.prompt.sha256, "attachments": [asdict(a) for a in self.attachments],
            **({"project": self.project.sha256} if self.project else {}),
        })

    @property
    def instance_digest(self) -> str:
        # An anchor can occur in several suites. Bind the question and scoring
        # inputs, independent of the position, enclosing suite and machine.
        return digest({
            "family": self.family, "generator_version": self.generator_version,
            "seed": self.seed, "level": self.level, "difficulty": self.difficulty,
            "input": self.input_digest,
            "tool_policy": self.tool_policy, "output_type": self.output_type,
            "grading_mode": self.grading_mode, "grader": asdict(self.grader),
            "reference_digest": self.reference_digest, "max_points": self.max_points,
        })

    @property
    def problem_digest(self) -> str:
        """Count a permutation of the same log query only once in a sample."""
        if self.document_sha256 and self.bins:
            return digest([self.family, self.document_sha256, sorted(self.bins)])
        return self.input_digest

    def payload(self) -> dict[str, Any]:
        return {
            **asdict(self), "suite_version": self.suite_version, "input_modalities": self.input_modalities,
            "input_digest": self.input_digest, "instance_digest": self.instance_digest,
            "problem_digest": self.problem_digest,
        }


@dataclass(frozen=True)
class QuestionInput:
    prompt: str
    attachments: tuple[tuple[str, bytes], ...]
    project: bytes = field(default=b"", repr=False)

    def write_to(self, directory: Path) -> None:
        """Create a new input directory inside an already isolated workspace."""
        files = (("question.txt", self.prompt.encode("utf-8")), *self.attachments)
        if any(name not in {"image.png", "drawing.png"} for name, _ in self.attachments):
            raise ValueError("unexpected attachment name")
        directory.mkdir(mode=0o700)
        for name, data in files:
            with (directory / name).open("xb") as out:
                out.write(data)


@dataclass(frozen=True)
class GradingMaterial:
    """Trusted host-only inputs. Reference programs are inert bytes."""

    question: Question
    prompt: str = field(repr=False)
    reference: bytes = field(repr=False)
    parameters: bytes | None = field(default=None, repr=False)


Failure = Literal[
    "model_timeout", "provider_error", "cli_error", "sandbox_error", "grader_error",
    "unsupported", "cancelled", "interrupted",
]


@dataclass(frozen=True)
class Grade:
    question_id: str
    instance_digest: str
    grader_version: str
    grader_digest: str
    status: str
    max_score: int
    score: float | None
    diagnostic_score: float | None
    passed: bool | None
    details: dict[str, Any]

    @classmethod
    def unscored(cls, question: Question, status: Failure, reason: str) -> Grade:
        return cls(
            question.question_id, question.instance_digest, question.grader.version, question.grader.digest,
            status, question.max_points, None, None, None, {"reason": reason},
        )

    @classmethod
    def submitted(cls, question: Question) -> Grade:
        """Finished, and waiting for the score of the account, which is kept apart from the grades."""
        return cls(
            question.question_id, question.instance_digest, question.grader.version, question.grader.digest,
            "submitted", question.max_points, None, None, None, {},
        )

    @classmethod
    def failed(cls, question: Question, reason: str) -> Grade:
        """Not solved, like a wrong answer."""
        return cls(
            question.question_id, question.instance_digest, question.grader.version, question.grader.digest,
            "incorrect", question.max_points, 0.0, 0.0, False, {"reason": reason, "kept": 0.0},
        )

    def late(self, kept: float) -> Grade:
        """The same result when only this share of its points is left. ``diagnostic_score`` still says what it was worth.
        The score that the account gives a page later is reduced where it is read."""
        details = {**self.details, "kept": kept}
        if self.score is None:
            return replace(self, details=details) if self.status == "submitted" else self
        score = round(self.score * kept, 6)
        status = self.status if self.status not in ("passed", "partial") else "partial" if score else "incorrect"
        return replace(self, status=status, score=score, passed=False, details=details)

    def payload(self) -> dict[str, Any]:
        return asdict(self)
