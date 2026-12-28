"""Disposable local directories for independent, tool-free benchmark questions."""

from __future__ import annotations

import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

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
    with tempfile.TemporaryDirectory(prefix="orbit-benchmark-", dir=parent) as directory:
        root = Path(directory)
        (root / "work").mkdir(mode=0o700)
        (root / "output").mkdir(mode=0o700)
        yield root
