"""Rebuild ``front/dist`` on the host before an Admin Center restart.

The build runs the documented ``npm run build`` into a sibling staging directory and
replaces ``front/dist`` only after it succeeds, so a failed build keeps serving the
current page. A successful build hands off to the ordinary restart callback.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.platform.processes import build_hidden_process_kwargs, build_subprocess_group_kwargs, terminate_async_process_tree

logger = logging.getLogger(__name__)

STAGING_DIR_NAME = ".dist-rebuild"
PREVIOUS_DIR_NAME = ".dist-previous"
BUILD_TIMEOUT_SECONDS = 20 * 60
MIN_NODE_VERSION = (22, 13)
_ERROR_TAIL_LINES = 3
_ERROR_TAIL_CHARS = 600
_LOG_TAIL_BYTES = 16 * 1024
_REPLACE_ATTEMPTS = 5
_REPLACE_RETRY_SECONDS = 0.2


class FrontendRebuildError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class _BuildFailure(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _output_tail(path: Path) -> str:
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - _LOG_TAIL_BYTES))
        return handle.read().decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _summarize(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    summary = " | ".join(lines[-_ERROR_TAIL_LINES:])
    return summary[-_ERROR_TAIL_CHARS:]


def _remove_tree(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def _replace(source: Path, target: Path) -> None:
    # Windows refuses to rename a directory while a file inside it is being served.
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_REPLACE_RETRY_SECONDS)


class FrontendRebuildService:
    """Run at most one frontend rebuild per host and report its state for polling."""

    def __init__(
        self,
        front_dir: Path | str,
        *,
        environment: Callable[[], dict[str, str]],
        timeout_seconds: float = BUILD_TIMEOUT_SECONDS,
    ) -> None:
        self._front = Path(front_dir)
        self._environment = environment
        self._timeout_seconds = timeout_seconds
        self._task: asyncio.Task[None] | None = None
        self._state: dict[str, Any] = {
            "status": "idle",
            "started_at": None,
            "finished_at": None,
            "error": "",
            "restart_requested": False,
        }

    def snapshot(self) -> dict[str, Any]:
        return dict(self._state)

    def is_busy(self) -> bool:
        return self._state["status"] == "running"

    def start(self, on_built: Callable[[], str]) -> dict[str, Any]:
        """Start a rebuild; ``on_built`` requests the restart and returns a refusal reason."""
        if self.is_busy():
            return self.snapshot()
        if not (self._front / "package.json").is_file():
            raise FrontendRebuildError(409, "frontend_source_missing", "当前安装没有前端源码，无法重新构建前端")
        if not (self._front / "node_modules").is_dir():
            raise FrontendRebuildError(409, "frontend_dependencies_missing", "前端依赖未安装，请先在 front 目录运行 npm install")
        self._state = {
            "status": "running",
            "started_at": _now(),
            "finished_at": None,
            "error": "",
            "restart_requested": False,
        }
        self._task = asyncio.create_task(self._run(on_built))
        return self.snapshot()

    async def shutdown(self) -> None:
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._task = None

    def _finish(self, status: str, *, error: str = "", restart_requested: bool = False) -> None:
        self._state.update(status=status, finished_at=_now(), error=error, restart_requested=restart_requested)

    async def _run(self, on_built: Callable[[], str]) -> None:
        try:
            await self._build()
            await asyncio.to_thread(self._install_build)
        except asyncio.CancelledError:
            self._finish("failed", error="宿主停止，前端构建已中止")
            raise
        except _BuildFailure as exc:
            self._finish("failed", error=str(exc))
            return
        except Exception as exc:
            logger.exception("前端重新构建失败")
            self._finish("failed", error=f"前端重新构建失败: {exc}")
            return
        try:
            refusal = on_built()
        except Exception as exc:
            logger.exception("前端重新构建后请求重启失败")
            refusal = str(exc) or type(exc).__name__
        if refusal:
            self._finish("succeeded", error=f"前端已重新构建，但未能重启后端：{refusal}")
        else:
            self._finish("succeeded", restart_requested=True)

    async def _build(self) -> None:
        env = dict(self._environment())
        search_path = env.get("PATH") or env.get("Path")
        node = shutil.which("node", path=search_path)
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm", path=search_path)
        if not node or not npm:
            raise _BuildFailure("重新构建前端需要 Node.js 22.13+ 和 npm")
        staging = self._front / STAGING_DIR_NAME
        await asyncio.to_thread(_remove_tree, staging)
        env.update(TCB_FRONT_DIST_DIR=str(staging.resolve()), NO_COLOR="1")
        with tempfile.TemporaryDirectory(prefix="orbit-front-rebuild-") as log_dir:
            log_path = Path(log_dir) / "build.log"
            version = await self._run_command([node, "--version"], env, log_path, timeout=30)
            try:
                parsed = tuple(int(part) for part in version.strip().lstrip("v").split(".")[:2])
            except ValueError:
                parsed = ()
            if parsed < MIN_NODE_VERSION:
                raise _BuildFailure(f"重新构建前端需要 Node.js 22.13+，当前为 {version.strip() or '未知版本'}")
            await self._run_command([npm, "run", "build"], env, log_path, timeout=self._timeout_seconds)
        if not (staging / "index.html").is_file():
            raise _BuildFailure("前端构建未生成 index.html")

    async def _run_command(self, command: list[str], env: dict[str, str], log_path: Path, *, timeout: float) -> str:
        with log_path.open("wb") as log:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=str(self._front),
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                **build_subprocess_group_kwargs(),
                **build_hidden_process_kwargs(),
            )
            try:
                returncode = await asyncio.wait_for(process.wait(), timeout=timeout)
            except BaseException as exc:
                with contextlib.suppress(Exception):
                    await terminate_async_process_tree(process)
                if isinstance(exc, asyncio.TimeoutError):
                    raise _BuildFailure(f"前端构建命令超时（超过 {int(timeout)} 秒）: {Path(command[0]).name}") from exc
                raise
        output = _output_tail(log_path)
        if returncode:
            logger.warning("前端重新构建命令失败 (exit=%s): %s\n%s", returncode, command[-1], output)
            summary = _summarize(output)
            raise _BuildFailure(f"前端构建失败（退出码 {returncode}）" + (f"：{summary}" if summary else ""))
        return output

    def _install_build(self) -> None:
        dist = self._front / "dist"
        staging = self._front / STAGING_DIR_NAME
        previous = self._front / PREVIOUS_DIR_NAME
        _remove_tree(previous)
        had_dist = dist.exists() or dist.is_symlink()
        if had_dist:
            _replace(dist, previous)
        try:
            _replace(staging, dist)
        except OSError:
            if had_dist and not dist.exists():
                os.replace(previous, dist)
            raise
        with contextlib.suppress(OSError):
            _remove_tree(previous)
