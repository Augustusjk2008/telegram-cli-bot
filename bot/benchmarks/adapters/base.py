"""Common adapter contract."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..contracts import QuestionInput
from ..targets import Target
from .protocol import Invocation


class BenchmarkAdapter(Protocol):
    target: Target

    async def run_turn(self, question: QuestionInput, workspace: Path, timeout: float) -> Invocation: ...
    def cancel(self, reason: str = "cancelled") -> None: ...
