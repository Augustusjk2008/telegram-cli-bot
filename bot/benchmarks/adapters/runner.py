"""One owned invocation: start it, bound it, stop it, and always return what it produced."""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from ..errors import BenchmarkError
from ..targets import Target
from ..workspace import forget_harness_session, shared_folder
from .acp import AcpTurn
from .antigravity import forget_call
from .commands import Command
from .diagnostics import error_summary
from .opencode import forget_sessions, session_of
from .process import MAX_STREAM, MAX_WORK_STREAM, run_process
from .protocol import Invocation, Stream


class CliAdapter:
    """An invocation can be stopped independently of every other run and Bot."""

    def __init__(self, target: Target, emit: Callable[[str], None]):
        self.target = target
        self.emit = emit
        self._process: asyncio.Task | None = None
        self._stop: tuple[str, str] | None = None

    def cancel(self, status: str = "cancelled", reason: str = "cancelled") -> None:
        """End the call as ``status``. The first reason counts."""
        if self._stop is None:
            self._stop = (status, reason)
            if self._process is not None:
                self._process.cancel()

    async def run_turn(self, command: Command, root: Path, label: str, timeout: float) -> Invocation:
        turn: AcpTurn | Stream
        if command.prompt_blocks is not None:
            turn = AcpTurn(self.target, command, root, self.emit, label)
            work = turn.run()
        else:
            turn = Stream(self.target, self.emit, works=command.works, least_input=command.least_input)
            work = run_process(command.argv, root, command.env, kind=self.target.kind, label=label,
                               consume=turn.consume, payload=command.payload, folder=command.folder,
                               limit=MAX_WORK_STREAM if command.works else MAX_STREAM)

        def finish(code: int | None, stderr: str = "", **ends: str) -> Invocation:
            invocation = turn.finish(code, stderr, **ends)
            return replace(invocation, metrics=replace(
                invocation.metrics, error_summary=error_summary(invocation.message, command.env)))

        if self._stop is not None:
            work.close()
            return finish(None, status=self._stop[0], error=self._stop[1])
        self.emit("started")
        self._process = asyncio.create_task(work)
        try:
            code, stderr = await asyncio.wait_for(self._process, timeout)
            return finish(code, stderr)
        except asyncio.CancelledError:
            if self._stop is None:
                raise
            return finish(None, status=self._stop[0], error=self._stop[1])
        except asyncio.TimeoutError:
            return finish(None, status="model_timeout", error="question_timeout")
        except BenchmarkError as exc:
            return finish(None, status="cli_error", error=exc.code, message=exc.message)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            return finish(None, status="cli_error", error="cli_launch_failed", message=str(exc))
        finally:
            self._process = None
            if self.target.kind == "deepseek":
                await asyncio.to_thread(forget_harness_session, root)
            elif self.target.kind == "antigravity":
                await asyncio.to_thread(forget_call, root, turn.session_id)
            elif self.target.kind == "opencode":
                await asyncio.to_thread(forget_sessions, [session_of(root)], shared_folder("opencode"), self.target.executable)
