"""Disposable local directories for independent, tool-free benchmark questions."""

from __future__ import annotations

import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from bot.agent_providers.agents import dsh_home
from bot.runtime_paths import get_benchmark_root

from .errors import BenchmarkError


@contextmanager
def workspace(bot_directory: str) -> Iterator[Path]:
    protected = (Path(__file__).resolve().parents[2], Path(bot_directory).resolve())
    candidates = (Path(tempfile.gettempdir()).resolve(), (get_benchmark_root() / "work").resolve())
    parent = next(
        (candidate for candidate in candidates
         if all(candidate != item and item not in candidate.parents for item in protected)),
        None,
    )
    if parent is None:
        raise BenchmarkError("benchmark_temp_unsafe", "无法找到独立的评测临时目录")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A leftover file must not cost an answer that has been paid for.
    with tempfile.TemporaryDirectory(prefix="orbit-benchmark-", dir=parent, ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        (root / "work").mkdir(mode=0o700)
        (root / "output").mkdir(mode=0o700)
        yield root


def forget_harness_session(root: Path) -> None:
    """The Harness files each session under the folder it ran in, here a name no other session has."""
    for folder in (dsh_home() / "sessions").glob(f"*-{root.name}-work--"):
        shutil.rmtree(folder, ignore_errors=True)
