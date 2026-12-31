"""What the CLIs keep of a call: usually nothing, but a call that failed can go on in its session for some days."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from bot.codex_usage.claude_rate_limits import claude_config_dir
from bot.platform.executables import build_executable_invocation
from bot.platform.processes import build_hidden_process_kwargs

from .adapters.antigravity import forget_call
from .adapters.opencode import forget_sessions, session_of
from .workspace import KEPT_SECONDS, PREFIX, forget_harness_session, remove_folder, shared_folder

logger = logging.getLogger(__name__)

_THREAD = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_INSTANCE = re.compile(r"[A-Za-z0-9_]{1,80}")


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _codex_threads(root: Path, since: float) -> Iterator[str]:
    """The threads of a call that was stopped before it could name one. Codex files them by day."""
    days = {time.strftime("%Y/%m/%d", convert(since + offset)) for convert in (time.localtime, time.gmtime) for offset in (0, 86_400)}
    for path in (path for day in days for path in (codex_home() / "sessions" / day).glob("rollout-*.jsonl")):
        try:
            with path.open("rb") as stream:
                if path.stat().st_mtime >= since and root.name.encode() in stream.readline(65_536):
                    yield path.stem[-36:]
        except OSError:
            continue


def _forget_codex(root: Path, session_id: str, executable: str) -> None:
    """By its own command, which knows its databases. An older version has none, so the file goes in any case."""
    try:
        since = root.stat().st_ctime - 60 if not session_id else 0
    except OSError:
        return
    for thread in [session_id] if session_id else list(_codex_threads(root, since)):
        if not _THREAD.fullmatch(thread):
            continue
        try:
            subprocess.run([*build_executable_invocation(executable), "delete", "--force", thread], timeout=20,
                           stdin=subprocess.DEVNULL, capture_output=True, **build_hidden_process_kwargs())
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("未能删除模型评测的 Codex 会话: %s", type(exc).__name__)
        for path in (codex_home() / "sessions").glob(f"*/*/*/rollout-*-{thread}.jsonl"):
            path.unlink(missing_ok=True)


def _forget_claude(root: Path) -> None:
    """Claude Code files its sessions under the folder they ran in, here a name no other session has."""
    name = re.sub(r"[^A-Za-z0-9]", "-", root.name)
    for folder in (claude_config_dir(None) / "projects").glob(f"*-{name}-work"):
        shutil.rmtree(folder, ignore_errors=True)


def forget_session(kind: str, root: Path, session_id: str, executable: str) -> None:
    """Delete what a CLI has kept of a call. A failure must not cost an answer."""
    try:
        if kind == "codex":
            _forget_codex(root, session_id, executable)
        elif kind == "claude":
            _forget_claude(root)
        elif kind == "deepseek":
            forget_harness_session(root)
        elif kind == "antigravity":
            forget_call(root, session_id)
        elif kind == "opencode":
            forget_sessions([session_of(root)], shared_folder("opencode"), executable)
    except OSError as exc:
        logger.warning("未能删除模型评测的会话: %s", type(exc).__name__)


@dataclass(frozen=True)
class KeptSession:
    run_id: str
    instance_id: str
    kind: str
    session_id: str
    folder: str
    executable: str
    # What the answer had said when it broke off.
    written: str = ""

    @property
    def root(self) -> Path:
        return Path(self.folder)

    def forget(self) -> None:
        forget_session(self.kind, self.root, self.session_id, self.executable)
        remove_folder(self.root)


class KeptSessions:
    """One small file for each question that can go on. The session itself stays where its CLI has it."""

    def __init__(self, folder: Path):
        self._folder = folder

    def _path(self, instance_id: str) -> Path:
        if not _INSTANCE.fullmatch(instance_id):
            raise ValueError("invalid question")
        return self._folder / f"{instance_id}.json"

    def keep(self, session: KeptSession) -> None:
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.utime(session.root)  # Its days start now.
        path = self._path(session.instance_id)
        draft = path.with_suffix(".new")
        draft.write_text(json.dumps(asdict(session)), encoding="utf-8")
        os.replace(draft, path)

    @staticmethod
    def _read(path: Path) -> tuple[KeptSession, bool] | None:
        """A session, and whether it can still go on."""
        try:
            session = KeptSession(**json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None
        if not session.root.name.startswith(PREFIX):
            return None
        try:
            fresh = time.time() - session.root.stat().st_mtime < KEPT_SECONDS and (session.root / "work").is_dir()
        except OSError:
            fresh = False
        return session, fresh

    def find(self, instance_id: str) -> KeptSession | None:
        found = self._read(self._path(instance_id))
        return found[0] if found and found[1] else None

    def counts(self) -> Counter[str]:
        """How many questions of each run can go on."""
        return Counter(found[0].run_id for path in self._folder.glob("*.json") if (found := self._read(path)) and found[1])

    def release(self, instance_id: str) -> None:
        """The session is in use again, or gone."""
        self._path(instance_id).unlink(missing_ok=True)

    def forget(self, *, run_id: str = "", instance_id: str = "") -> None:
        """Delete the sessions of a run or a question. Without either, those that are too old."""
        for path in self._folder.glob(f"{instance_id or '*'}.json"):
            found = self._read(path)
            if found is None:
                path.unlink(missing_ok=True)
                continue
            session, fresh = found
            if session.run_id == run_id or instance_id or not run_id and not fresh:
                session.forget()
                path.unlink(missing_ok=True)
