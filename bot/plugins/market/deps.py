"""Per-plugin Python dependencies installed into the plugin's own ``.deps`` directory.

A package may ship ``requirements.txt``. The host installs it with its own
Python into ``<plugin>/.deps``; the plugin bootstrap puts that directory ahead of
the host site-packages, so plugins never modify the host environment.
"""

from __future__ import annotations

import asyncio
import os
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bot.plugins.archive_safety import sha256_file

DEFAULT_TIMEOUT_SECONDS = 15 * 60.0
_MAX_LINE_CHARS = 2000


class DependencyInstallError(Exception):
    def __init__(self, message: str, *, code: str = "plugin_market_dependencies_failed"):
        super().__init__(message)
        self.code = code
        self.message = message


def python_tag() -> str:
    return f"cp{sys.version_info.major}{sys.version_info.minor}"


def dependency_fingerprint(requirements_path: Path) -> dict[str, str]:
    """Identify what a ``.deps`` directory was built from, so it is reused only on a match."""
    return {
        "requirementsSha256": sha256_file(requirements_path),
        "python": python_tag(),
        "platform": sysconfig.get_platform(),
    }


def dependencies_stale(recorded: Any) -> bool:
    """Whether the host Python or platform changed since ``recorded`` was built."""
    if not isinstance(recorded, dict):
        return False
    return recorded.get("python") != python_tag() or recorded.get("platform") != sysconfig.get_platform()


def pip_command(requirements_path: Path, target_dir: Path, *, index_url: str = "") -> list[str]:
    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--no-warn-script-location",
        "--prefer-binary",
        "--target",
        str(target_dir),
        "-r",
        str(requirements_path),
    ]
    if index_url:
        command.extend(["--index-url", index_url])
    return command


async def install_requirements(
    requirements_path: Path,
    target_dir: Path,
    *,
    index_url: str = "",
    log: Callable[[str], None] | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> None:
    """Run pip for ``requirements_path`` into ``target_dir``, streaming its output to ``log``."""
    env = dict(os.environ)
    # A user pip config with user=true or require-virtualenv would make --target fail.
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PIP_NO_INPUT": "1", "PIP_USER": "0", "PIP_REQUIRE_VIRTUALENV": "0"})
    command = pip_command(requirements_path, target_dir, index_url=index_url)
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(requirements_path.parent),
            env=env,
        )
    except OSError as exc:
        raise DependencyInstallError(f"无法启动 pip: {exc}") from exc

    async def pump() -> None:
        assert process.stdout is not None
        while True:
            line = await process.stdout.readline()
            if not line:
                return
            if log is not None:
                text = line.decode("utf-8", errors="replace").rstrip()
                if text:
                    log(text[:_MAX_LINE_CHARS])

    try:
        await asyncio.wait_for(asyncio.gather(pump(), process.wait()), timeout=timeout)
    except asyncio.TimeoutError as exc:
        _kill(process)
        await process.wait()
        raise DependencyInstallError(f"依赖安装超时（{int(timeout)} 秒）") from exc
    except asyncio.CancelledError:
        _kill(process)
        raise
    if process.returncode != 0:
        raise DependencyInstallError(f"依赖安装失败（pip 退出码 {process.returncode}），详见日志")


def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    try:
        import psutil

        parent = psutil.Process(process.pid)
        for child in parent.children(recursive=True):
            child.kill()
    except Exception:
        pass
    try:
        process.kill()
    except ProcessLookupError:
        pass
