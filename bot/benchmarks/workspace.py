"""Disposable local directories for independent, tool-free benchmark questions."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from bot.agent_providers.agents import dsh_home
from bot.codex_usage.claude_rate_limits import claude_config_dir
from bot.runtime_paths import get_benchmark_root

from .adapters import opencode
from .adapters.antigravity import find_conversations, forget_conversations, forget_folders
from .errors import BenchmarkError

PREFIX = "orbit-benchmark-"
# How long a failed call can still go on. No call takes that long, so nothing older is in use, whichever host made it.
KEPT_SECONDS = 7 * 86_400


def _parents() -> tuple[Path, Path]:
    return Path(tempfile.gettempdir()).resolve(), (get_benchmark_root() / "work").resolve()


def _parent() -> Path:
    """No CLI starts inside the program's own folder."""
    program = Path(__file__).resolve().parents[2]
    parent = next((candidate for candidate in _parents() if program not in (candidate, *candidate.parents)), None)
    if parent is None:
        raise BenchmarkError("benchmark_temp_unsafe", "无法找到独立的评测临时目录")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return parent


def shared_folder(name: str) -> Path:
    """One folder for all calls of a CLI that would list each folder as another project of the user. It stays empty."""
    folder = _parent() / f"{PREFIX}{name}"
    folder.mkdir(mode=0o700, exist_ok=True)
    found = folder.lstat()
    if not stat.S_ISDIR(found.st_mode) or hasattr(os, "getuid") and found.st_uid != os.getuid():
        raise BenchmarkError("benchmark_temp_unsafe", "评测临时目录属于其他用户")
    # It is no leftover while it is in use.
    os.utime(folder)
    return folder


def new_folder() -> Path:
    """A new empty folder for one call."""
    root = Path(tempfile.mkdtemp(prefix=PREFIX, dir=_parent()))
    (root / "work").mkdir(mode=0o700)
    (root / "output").mkdir(mode=0o700)
    return root


def remove_folder(root: Path) -> None:
    """A leftover file must not cost an answer that has been paid for."""
    shutil.rmtree(root, ignore_errors=True)


@contextmanager
def workspace() -> Iterator[Path]:
    """A new empty folder for one call, deleted after it."""
    root = new_folder()
    try:
        yield root
    finally:
        remove_folder(root)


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
    oldest = time.time() - KEPT_SECONDS
    for pattern, parents, remove in (
        (f"{PREFIX}*", _parents(), remove_folder),
        (f"*-{PREFIX}*-work--", (dsh_home() / "sessions",), _forget_sessions),
        (f"*-{PREFIX}*-work", (claude_config_dir(None) / "projects",), remove_folder),
    ):
        for path in [path for parent in parents for path in parent.glob(pattern)]:
            try:
                if path.is_dir() and not path.is_symlink() and path.stat().st_mtime < oldest:
                    remove(path)
            except OSError:
                continue
    forget_conversations(find_conversations(PREFIX, before=oldest))
    forget_folders(PREFIX)
    if sessions := opencode.find_sessions(oldest):
        opencode.forget_sessions(sessions, shared_folder("opencode"))

