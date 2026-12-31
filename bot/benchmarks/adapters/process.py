"""Use the chat CLI's process ownership and bounded readers without opening a chat."""

from __future__ import annotations

import asyncio
import os
import queue
import subprocess
from collections.abc import Callable
from pathlib import Path

from bot import config
from bot.cli_params import get_cli_output_limits
from bot.web import api_service as cli

from ..errors import BenchmarkError

# Only against a CLI that never stops. It is read line by line, and only MAX_KEPT of it stays.
MAX_STREAM = 1024 * 1024 * 1024
MAX_KEPT = 16 * 1024 * 1024
MAX_LINE = 4 * 1024 * 1024


def environment(root: Path) -> dict[str, str]:
    env = config.build_cli_environment()
    for name in list(env):
        if name.upper().startswith((
            "TCB_", "CLI_BRIDGE_", "TELEGRAM_", "WEIXIN_", "PUSHPLUS_", "WEB_", "GITHUB_TOKEN",
            "CODEX_THREAD_", "CODEX_SANDBOX", "CLAUDE_CODE_SESSION", "DSH_SESSION", "ANTIGRAVITY_CONVERSATION",
            "OPENCODE_SESSION", "OPENCODE_CONFIG_CONTENT",
        )):
            del env[name]
    env.update(TMPDIR=str(root), TEMP=str(root), TMP=str(root), PWD=str(root / "work"),
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8", DSH_TELEMETRY_DISABLED="1",
               AGY_CLI_DISABLE_AUTO_UPDATE="true", OPENCODE_DISABLE_AUTOUPDATE="1")
    return env


def _send(process: subprocess.Popen, payload: str) -> None:
    try:
        with process.stdin as stream:
            stream.write(payload)
    except (BrokenPipeError, OSError):
        # The terminal protocol and exit status decide success.
        pass


async def run_process(
    command: list[str], root: Path, env: dict[str, str], *, kind: str, label: str,
    consume: Callable[[str], None], payload: str | None = None, limit: int = MAX_STREAM, folder: Path | None = None,
) -> tuple[int, str]:
    """Drain stderr separately. Cancellation always joins cleanup for this process only."""
    limits = get_cli_output_limits()
    limit = min(limit, limits.max_total_bytes or limit)
    lines = queue.Queue(maxsize=min(16, limits.queue_max_chunks))
    breakaway = kind == "deepseek" and os.name == "nt"
    process = subprocess.Popen(
        command, cwd=str(folder or root / "work"), env=env, stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="strict",
        **cli.build_chat_cli_process_kwargs(suspended=not breakaway, breakaway_from_job=breakaway),
    )
    lifecycle = cli._create_cli_process_lifecycle(process, contain_process_tree=not breakaway, agent_label=label)
    sender = None
    try:
        lifecycle.stderr_reader = cli._start_process_stderr_reader(process, max_bytes=8192)
        lifecycle.reader = cli._start_process_stdout_reader(
            process, lines, max_line_bytes=min(limit, MAX_LINE, limits.max_line_bytes), max_total_bytes=limit,
        )
        if not breakaway:
            cli.resume_suspended_process(process, lifecycle.process_tree)
        if payload is not None:
            sender = asyncio.create_task(asyncio.to_thread(_send, process, payload))
        while True:
            try:
                line = await asyncio.to_thread(lines.get, True, 0.1)
            except queue.Empty:
                continue
            if line is cli._PROCESS_STDOUT_EOF:
                break
            if isinstance(line, cli.CliOutputLimitError):
                raise BenchmarkError("benchmark_output_limit", "评测输出超出限制")
            if isinstance(line, Exception):
                raise BenchmarkError("benchmark_invalid_output", "无法读取评测输出") from line
            consume(line)
        while process.poll() is None:
            await asyncio.sleep(0.02)
        await asyncio.to_thread(lifecycle.stderr_reader.done.wait, 0.25)
        return process.returncode, lifecycle.stderr_reader.text
    finally:
        await cli._cleanup_cli_process_lifecycle(lifecycle, abort=True)
        if sender is not None:
            await asyncio.gather(sender, return_exceptions=True)
        if process.poll() is None:
            await asyncio.to_thread(process.wait, timeout=3)


async def inspect_cli(command: list[str], kind: str, root: Path, *, may_fail: bool = False,
                      env: dict[str, str] | None = None, folder: Path | None = None) -> str:
    """Read version or a configuration projection without ever opening the model input pipe.

    With ``may_fail``, the output tells why the program ended.
    """
    output = []
    try:
        code, _ = await asyncio.wait_for(run_process(
            command, root, env or environment(root), folder=folder, kind=kind, label=f"benchmark.check.{kind}",
            consume=output.append, limit=2 * 1024 * 1024,
        ), timeout=15)
    except (OSError, RuntimeError, asyncio.TimeoutError, subprocess.SubprocessError) as exc:
        raise BenchmarkError("benchmark_probe_failed", "无法检查评测工具") from exc
    if code and not may_fail:
        raise BenchmarkError("benchmark_probe_failed", "无法检查评测工具")
    return "".join(output)
