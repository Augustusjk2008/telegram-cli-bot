from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Callable
from pathlib import Path

from ..errors import BenchmarkError
from ..targets import Target
from .commands import Command
from .process import run_process
from .protocol import Invocation, Stream


class CliAdapter:
    """An invocation can be stopped independently of every other run and Bot."""

    def __init__(self, target: Target, emit: Callable[[str], None]):
        self.target = target
        self.emit = emit
        self._process: asyncio.Task | None = None
        self.stop_reason = ""

    def cancel(self, reason: str = "cancelled") -> None:
        if not self.stop_reason:
            self.stop_reason = reason
            if self._process is not None:
                self._process.cancel()

    async def run_turn(self, command: Command, root: Path, label: str, timeout: float) -> Invocation:
        if self.target.kind == "deepseek" and command.structured_prompt is not None:
            from .deepseek_acp import DeepSeekAcpAdapter

            adapter = DeepSeekAcpAdapter(command, root, self.emit)
            self._process = asyncio.current_task()
            try:
                return await adapter.run(timeout)
            finally:
                self._process = None
        stream = Stream(self.target, self.emit)
        if self.stop_reason:
            return stream.finish(None, status=self.stop_reason, error=self.stop_reason)
        self.emit("started")
        self._process = asyncio.create_task(run_process(
            command.argv, root, command.env, kind=self.target.kind, label=label,
            consume=stream.consume, payload=command.payload,
        ))
        try:
            code, stderr = await asyncio.wait_for(self._process, timeout)
            return stream.finish(code, stderr)
        except asyncio.CancelledError:
            if not self.stop_reason:
                raise
            return stream.finish(None, status=self.stop_reason, error=self.stop_reason)
        except asyncio.TimeoutError:
            return stream.finish(None, status="model_timeout", error="question_timeout")
        except BenchmarkError as exc:
            return stream.finish(None, status="cli_error", error=exc.code)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return stream.finish(None, status="cli_error", error="cli_launch_failed")
        finally:
            self._process = None
