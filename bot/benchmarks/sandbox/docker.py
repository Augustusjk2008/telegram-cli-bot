"""The containers of a project, through the Docker command line. No network, no folder of the host, no privileges.

Every function blocks. A container is removed after its use, and ends by itself if the host cannot do that any more.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import subprocess
import tarfile
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from bot.platform.processes import build_hidden_process_kwargs
from bot.runtime_paths import get_benchmark_root

from ..errors import BenchmarkError

logger = logging.getLogger(__name__)

# Python 3.13.18 on Debian 12. The digest pins the content, so that every source delivers the same.
IMAGE = "sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7"
_SOURCES = ("docker.io/library/python", "docker.m.daocloud.io/library/python", "public.ecr.aws/docker/library/python")
_PULL_SECONDS = 1200
# Who the model is in the container. Root only starts its commands and keeps the tools.
USER = 10001
PROJECT, TOOLS = "/project", "/orbit"
_MEMORY, _DISK = "2g", "512m"
_CPUS = 2
_COMMAND_SECONDS = 60
_MAX_OUTPUT = 64 * 1024 * 1024


class DockerError(BenchmarkError):
    def __init__(self, code: str = "docker_failed", message: str = "Docker 未能完成操作"):
        super().__init__(code, message)


def client() -> list[str]:
    """The command with the settings that another program may not pass on to it."""
    path = shutil.which("docker")
    if path is None:
        raise DockerError("docker_missing", "未安装 Docker")
    command = [path]
    if folder := os.environ.get("DOCKER_CONFIG"):
        command += ["--config", folder]
    if host := os.environ.get("DOCKER_HOST"):
        command += ["--host", host]
    elif context := os.environ.get("DOCKER_CONTEXT"):
        command += ["--context", context]
    return command


def _run(arguments: Sequence[str], *, data: bytes | None = None, seconds: float = _COMMAND_SECONDS) -> bytes:
    try:
        done = subprocess.run([*client(), *arguments], input=data, stdin=subprocess.DEVNULL if data is None else None,
                              capture_output=True, timeout=seconds, **build_hidden_process_kwargs())
    except (OSError, subprocess.SubprocessError) as exc:
        raise DockerError() from exc
    if done.returncode or len(done.stdout) > _MAX_OUTPUT:
        last = done.stderr.decode("utf-8", "replace").strip().rpartition("\n")[2]
        logger.info("Docker %s: %s", arguments[0], last[:300])
        raise DockerError()
    return done.stdout


@dataclass(frozen=True)
class Docker:
    """What is there: ``ready``, ``no_image``, ``stopped``, ``no_linux`` or ``missing``."""

    state: str
    image: str = ""
    cpus: int = 1


def inspect() -> Docker:
    try:
        system, _, cpus = _run(["info", "--format", "{{.OSType}} {{.NCPU}}"], seconds=15).decode().strip().partition(" ")
    except DockerError as exc:
        return Docker("missing" if exc.code == "docker_missing" else "stopped")
    if not system or not cpus.isdigit():
        return Docker("stopped")
    if system != "linux":
        return Docker("no_linux")
    for source in _SOURCES:
        name = f"{source}@{IMAGE}"
        try:
            _run(["image", "inspect", "--format", "{{.Id}}", name], seconds=15)
        except DockerError:
            continue
        return Docker("ready", name, int(cpus))
    return Docker("no_image")


def pull(stopped: threading.Event) -> None:
    """Download the image from the first source that answers."""
    for source in _SOURCES:
        until = time.monotonic() + _PULL_SECONDS
        with subprocess.Popen([*client(), "pull", "--quiet", f"{source}@{IMAGE}"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **build_hidden_process_kwargs()) as process:
            while process.poll() is None:
                if stopped.wait(0.5) or time.monotonic() > until:
                    process.kill()
        if process.returncode == 0:
            return
        if stopped.is_set():
            break
    raise DockerError("docker_pull_failed", "运行环境下载失败，请检查 Docker 和网络后重试")


def _label() -> str:
    """Tells the containers of this host from those of another one on the same computer."""
    return "orbit.benchmark=" + hashlib.sha256(str(get_benchmark_root()).encode()).hexdigest()[:16]


def remove_leftovers() -> None:
    """After a crash of the host, before it starts anything new."""
    try:
        if names := _run(["ps", "--all", "--quiet", "--filter", f"label={_label()}"], seconds=15).decode().split():
            _run(["rm", "--force", "--volumes", *names])
    except DockerError:
        pass  # Without Docker there are none, and each one ends by itself.


def _packed(files: Mapping[str, bytes]) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
    return stream.getvalue()


class Container:
    """``owner`` is who can change the project: the model while it works, root while the checks run."""

    def __init__(self, docker: Docker, seconds: float, *, owner: int = USER):
        self.name = f"orbit-benchmark-{uuid.uuid4().hex[:16]}"
        self._owner = owner
        disk = f"rw,exec,nosuid,nodev,size={_DISK}"
        try:
            _run([
                "run", "--detach", "--rm", "--init", "--pull", "never", "--name", self.name, "--label", _label(),
                "--hostname", "project", "--network", "none", "--log-driver", "none",
                "--memory", _MEMORY, "--memory-swap", _MEMORY, "--cpus", str(min(_CPUS, docker.cpus)), "--pids-limit", "512",
                # Root needs these three to start and end commands as another user. A command gets none.
                "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID", "--cap-add", "KILL",
                "--security-opt", "no-new-privileges", "--read-only",
                "--tmpfs", f"{PROJECT}:{disk},mode=0755,uid={owner},gid={owner}", "--tmpfs", f"/tmp:{disk},mode=1777",
                "--tmpfs", f"{TOOLS}:rw,nosuid,nodev,size=16m,mode=0755",
                "--env", "HOME=/tmp", "--env", "PYTHONDONTWRITEBYTECODE=1", "--workdir", PROJECT,
                docker.image, "sleep", str(int(seconds)),
            ])
        except DockerError:
            self.remove()  # It may exist all the same, for example after a timeout.
            raise

    def command(self, *arguments: str, user: int = 0) -> list[str]:
        return [*client(), "exec", "--interactive", "--user", str(user), self.name, *arguments]

    def run(self, *arguments: str, user: int = 0, data: bytes | None = None, seconds: float = _COMMAND_SECONDS) -> bytes:
        return _run(["exec", "--interactive", "--user", str(user), self.name, *arguments], data=data, seconds=seconds)

    def put(self, files: Mapping[str, bytes], folder: str) -> None:
        self.run("tar", "--extract", "--no-same-owner", "--directory", folder, "--file", "-",
                 user=self._owner if folder == PROJECT else 0, data=_packed(files))

    def has(self, path: str) -> bool:
        try:
            self.run("test", "-s", path)
        except DockerError:
            return False
        return True

    def stop_commands(self) -> None:
        """End what the model has left running. The shell itself is not among it."""
        try:
            self.run("bash", "-c", "kill -9 -1", user=USER)
        except DockerError:
            pass  # Nothing was running, which kill reports as an error.

    def remove(self) -> None:
        try:
            _run(["rm", "--force", "--volumes", self.name])
        except DockerError:
            pass  # It ends by itself.


def script(name: str) -> bytes:
    return (Path(__file__).parent / name).read_bytes()
