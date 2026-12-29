"""Disposable local directories for independent, tool-free benchmark questions."""

from __future__ import annotations

import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from bot.agent_providers.agents import dsh_home
from bot.runtime_paths import get_benchmark_root

from .adapters.antigravity import find_conversations, forget_conversations, forget_folders
from .errors import BenchmarkError

_PREFIX = "orbit-benchmark-"
# Longer than any call may take, so nothing this old is still in use, whichever host made it.
_LEFTOVER_SECONDS = 2 * 86_400


def _parents() -> tuple[Path, Path]:
    return Path(tempfile.gettempdir()).resolve(), (get_benchmark_root() / "work").resolve()


@contextmanager
def workspace() -> Iterator[Path]:
    """A new empty folder for one call, deleted after it. No CLI starts inside the program's own folder."""
    program = Path(__file__).resolve().parents[2]
    parent = next((candidate for candidate in _parents() if program not in (candidate, *candidate.parents)), None)
    if parent is None:
        raise BenchmarkError("benchmark_temp_unsafe", "无法找到独立的评测临时目录")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A leftover file must not cost an answer that has been paid for.
    with tempfile.TemporaryDirectory(prefix=_PREFIX, dir=parent, ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        (root / "work").mkdir(mode=0o700)
        (root / "output").mkdir(mode=0o700)
        yield root


def forget_harness_session(root: Path) -> None:
    """The Harness files each session under the folder it ran in, here a name no other session has."""
    for folder in (dsh_home() / "sessions").glob(f"*-{root.name}-work--"):
        _forget_sessions(folder)


def _forget_sessions(folder: Path) -> None:
    """The Harness also keeps a summary of each session, which is named after it."""
    summaries = dsh_home() / "storages" / "session_projcache" / "sessions"
    try:
        for session in folder.iterdir():
            (summaries / f"{session.name}.json").unlink(missing_ok=True)
    except OSError:
        pass  # Like a leftover file, this must not cost an answer.
    shutil.rmtree(folder, ignore_errors=True)


def clear_leftovers() -> None:
    """Remove what a crashed host or a locked file left behind. Every call removes its own files."""
    oldest = time.time() - _LEFTOVER_SECONDS
    for pattern, parents, remove in (
        (f"{_PREFIX}*", _parents(), lambda path: shutil.rmtree(path, ignore_errors=True)),
        (f"*-{_PREFIX}*-work--", (dsh_home() / "sessions",), _forget_sessions),
    ):
        for path in [path for parent in parents for path in parent.glob(pattern)]:
            try:
                if path.is_dir() and not path.is_symlink() and path.stat().st_mtime < oldest:
                    remove(path)
            except OSError:
                continue
    forget_conversations(find_conversations(_PREFIX, before=oldest))
    forget_folders(_PREFIX)

