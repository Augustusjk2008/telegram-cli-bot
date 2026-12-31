"""Where a model works on a project or a page, what it leaves behind, and the hidden checks of a project.

The CLI stays on the host without tools of its own. The only ones it has come from ``tools.py``. Every function blocks.
"""

from __future__ import annotations

import difflib
import io
import json
import sys
import tarfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from bot.plugins.archive_safety import check_relative_parts

from ..artifacts import Artifact
from ..contracts import GradingMaterial, Question, QuestionInput
from ..errors import BenchmarkError
from . import docker

# With this one there are commands, in a container. With the other, only the files of one folder of the host.
PROJECT_TOOLS, FILE_TOOLS = "project_tools", "file_tools"
# The name of the tool server for every CLI. Claude Code keeps "workspace" for itself.
SERVER = "project"
# A call of a tool can take as long as its longest command, with some room.
TOOL_SECONDS = 900
# A program that a model wrote as its answer, for the hidden checks.
PROGRAM = "answer.py"
# The one file of a work that is judged by eye.
PAGE = "index.html"
# What a model had made of a project when its call failed.
_SAVED = "project.tar"
# The container outlives the longest time for the project, so that the result can still be read.
_MARGIN = 600
_MAX_DIFF_FILE = 400_000
_MAX_DIFF = 1_000_000


@dataclass(frozen=True)
class ToolServer:
    command: str
    arguments: tuple[str, ...]


class PageWork:
    """An empty folder of the host, and tools for files alone."""

    def __init__(self, root: Path, seconds: float):
        self._folder, self._ready = root / "project", root / "tools-ready"
        # A call that goes on finds its page here.
        self._folder.mkdir(mode=0o700, exist_ok=True)
        self._ready.unlink(missing_ok=True)
        self.server = ToolServer(sys.executable, (
            "-I", "-u", str(Path(__file__).parent / "tools.py"), str(self._folder),
            "--seconds", str(int(seconds)), "--ready", str(self._ready),
        ))

    def was_opened(self) -> bool:
        return self._ready.is_file()

    def collect(self) -> dict[str, bytes]:
        try:
            return {PAGE: Artifact.collect(self._folder, PAGE).data}
        except (OSError, BenchmarkError):
            return {}

    def save(self, root: Path) -> None:
        """The page already is in the folder of the call."""

    def close(self) -> None:
        """The folder goes with the call it was made for."""


class ProjectWork:
    """A container with the project, and commands in it."""

    def __init__(self, files: Mapping[str, bytes], seconds: float, longest: float):
        self._container = docker.Container(_ready_docker(), longest + _MARGIN)
        ready = f"{docker.TOOLS}/ready"
        self._ready = ready
        try:
            self._container.put({name: docker.script(name) for name in ("tools.py", "runner.py")}, docker.TOOLS)
            self._container.put(files, docker.PROJECT)
            command, *arguments = self._container.command(
                "python3", "-I", "-u", f"{docker.TOOLS}/tools.py", docker.PROJECT, "--commands",
                "--user", str(docker.USER), "--seconds", str(int(seconds)), "--longest", str(int(longest)), "--ready", ready,
            )
        except BaseException:
            self.close()
            raise
        self.server = ToolServer(command, tuple(arguments))

    def was_opened(self) -> bool:
        return self._container.has(self._ready)

    def _export(self) -> bytes:
        self._container.stop_commands()
        return self._container.run("python3", "-I", f"{docker.TOOLS}/runner.py", "export", docker.PROJECT, user=docker.USER)

    def collect(self) -> dict[str, bytes]:
        return _unpacked(self._export())

    def save(self, root: Path) -> None:
        """For a call that goes on, which gets a new container."""
        (root / _SAVED).write_bytes(self._export())

    def close(self) -> None:
        self._container.remove()


Work = PageWork | ProjectWork


def open_work(question: Question, inputs: QuestionInput, root: Path, seconds: float, longest: float,
              goes_on: bool = False) -> Work | None:
    """The model is told of ``seconds``. After that every minute costs points, until ``longest``."""
    if question.tool_policy == PROJECT_TOOLS:
        files = _unpacked((root / _SAVED).read_bytes()) if goes_on else project_files(inputs.project)
        return ProjectWork(files, seconds, longest)
    return PageWork(root, seconds) if question.tool_policy == FILE_TOOLS else None


def _ready_docker() -> docker.Docker:
    found = docker.inspect()
    if found.state != "ready":
        raise docker.DockerError("docker_unavailable", "Docker 或项目题的运行环境不可用")
    return found


def project_files(archive: bytes) -> dict[str, bytes]:
    with ZipFile(io.BytesIO(archive)) as bundle:
        return {name: bundle.read(name) for name in bundle.namelist()}


def _unpacked(archive: bytes) -> dict[str, bytes]:
    """The files that a container handed out. They stay in memory, whatever their names say."""
    files = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as bundle:
            for member in bundle:
                if member.isreg():
                    check_relative_parts(member.name, is_dir=False, error=ValueError, label="project")
                    files[member.name] = bundle.extractfile(member).read()
    except (tarfile.TarError, ValueError, OSError, EOFError) as exc:
        raise docker.DockerError() from exc
    return files


def run_checks(material: GradingMaterial, project: bytes | None, work: Mapping[str, bytes]) -> bytes:
    """What the hidden checks observe in the finished project, in a new container. It decides nothing itself."""
    spec = json.loads(material.reference)
    original = project_files(project) if project else {}
    plan = [{"id": check["id"], "seconds": check["seconds"]} for check in spec["checks"]]
    seconds = sum(check["seconds"] for check in plan) + 120
    container = docker.Container(_ready_docker(), seconds, owner=0)
    try:
        container.put({"runner.py": docker.script("runner.py"), "checks.py": material.parameters}, docker.TOOLS)
        container.put({**work, **{name: original[name] for name in spec.get("protected", ())}}, docker.PROJECT)
        return container.run(
            "python3", "-I", f"{docker.TOOLS}/runner.py", "run", f"{docker.TOOLS}/checks.py", docker.PROJECT,
            "--user", str(docker.USER), data=json.dumps(plan).encode("ascii"), seconds=seconds,
        )
    finally:
        container.remove()


def changes(project: bytes, work: Mapping[str, bytes]) -> bytes:
    """What the model changed, for reading."""
    original, text = project_files(project), []
    for name in sorted({*original, *work}):
        before, after = original.get(name), work.get(name)
        if before == after:
            continue
        sides = [data or b"" for data in (before, after)]
        if any(b"\0" in data or len(data) > _MAX_DIFF_FILE for data in sides):
            text.append(f"--- {name}: {len(sides[0])} -> {len(sides[1])} bytes\n")
            continue
        lines = [[line + "\n" for line in data.decode("utf-8", "replace").splitlines()] for data in sides]
        text += difflib.unified_diff(*lines, f"a/{name}" if before is not None else "/dev/null",
                                     f"b/{name}" if after is not None else "/dev/null")
    return "".join(text).encode("utf-8", "replace")[:_MAX_DIFF]
