"""DeepSeek Harness ACP transport for benchmark turns.

The ACP path is the benchmark's native multimodal transport. The ordinary
Orbit chat path continues to use the headless JSON CLI.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import subprocess
import time
from pathlib import Path
from typing import Any

from bot.platform.processes import build_chat_cli_process_kwargs, resume_suspended_process
from bot.web import api_service as cli

from ..errors import BenchmarkError
from ..records import AttemptMetrics
from .commands import Command
from .protocol import Invocation


def _choices(option: Any) -> list[str]:
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("value"), str) and "name" in value:
                found.append(value["value"])
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(option.get("options", []) if isinstance(option, dict) else [])
    return found


def _select_option(options: list[dict[str, Any]], ids: tuple[str, ...]) -> dict[str, Any] | None:
    return next(
        (
            option for option in options
            if str(option.get("id") or option.get("configId") or "") in ids
            or str(option.get("category") or "") in ids
        ),
        None,
    )


class _AcpProcess:
    def __init__(self, command: Command, root: Path, *, allow_tools: bool):
        self.command = command
        self.root = root
        self.allow_tools = allow_tools
        self.process: subprocess.Popen[str] | None = None
        self.lifecycle = None
        self.lines: queue.Queue[Any] = queue.Queue(maxsize=32)
        self.stderr_reader = None
        self._request_id = 0
        self._send_lock = asyncio.Lock()
        self.updates: list[dict[str, Any]] = []

    async def start(self) -> None:
        windows_breakaway = os.name == "nt"
        self.process = subprocess.Popen(
            self.command.argv,
            cwd=str(self.root / "work"),
            env=self.command.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            **build_chat_cli_process_kwargs(
                suspended=not windows_breakaway,
                breakaway_from_job=windows_breakaway,
            ),
        )
        self.lifecycle = cli._create_cli_process_lifecycle(
            self.process,
            contain_process_tree=not windows_breakaway,
            agent_label="benchmark.deepseek",
        )
        self.stderr_reader = cli._start_process_stderr_reader(self.process, max_bytes=8192)
        self.lifecycle.stderr_reader = self.stderr_reader
        self.lifecycle.reader = cli._start_process_stdout_reader(
            self.process,
            self.lines,
            max_line_bytes=4 * 1024 * 1024,
            max_total_bytes=16 * 1024 * 1024,
        )
        if not windows_breakaway:
            try:
                await asyncio.to_thread(resume_suspended_process, self.process, self.lifecycle.process_tree)
            except Exception as exc:
                raise BenchmarkError("benchmark_process_isolation_failed", "DeepSeek ACP 进程隔离初始化失败") from exc

    async def _send(self, message: dict[str, Any]) -> None:
        if self.process is None or self.process.stdin is None:
            raise BenchmarkError("benchmark_cli_error", "DeepSeek ACP 输入流不可用")
        encoded = json.dumps(message, ensure_ascii=False) + "\n"
        async with self._send_lock:
            try:
                await asyncio.to_thread(self.process.stdin.write, encoded)
                await asyncio.to_thread(self.process.stdin.flush)
            except (BrokenPipeError, OSError) as exc:
                raise BenchmarkError("benchmark_cli_error", "DeepSeek ACP 进程已退出") from exc

    async def _permission(self, message: dict[str, Any]) -> None:
        options = ((message.get("params") or {}).get("options") or [])
        preferred = ("allow_once",) if self.allow_tools else (
            "reject_once", "deny_once", "reject_always", "deny_always",
        )
        selected = next(
            (
                option.get("optionId") for option in options
                if isinstance(option, dict) and option.get("kind") in preferred
            ),
            options[0].get("optionId") if options and isinstance(options[0], dict) else "reject_once",
        )
        await self._send({
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "result": {"outcome": {"outcome": "selected", "optionId": selected}},
        })

    async def request(self, method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
        self._request_id += 1
        request_id = self._request_id
        await self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BenchmarkError("benchmark_timeout", f"DeepSeek ACP 请求超时: {method}")
            try:
                line = await asyncio.to_thread(self.lines.get, True, min(remaining, 0.25))
            except queue.Empty:
                if self.process is not None and self.process.poll() is not None:
                    raise BenchmarkError("benchmark_cli_error", "DeepSeek ACP 进程提前退出")
                continue
            if line is cli._PROCESS_STDOUT_EOF:
                raise BenchmarkError("benchmark_cli_error", "DeepSeek ACP 输出流已结束")
            if isinstance(line, cli.CliOutputLimitError):
                raise BenchmarkError("benchmark_output_limit", "DeepSeek ACP 输出超出限制")
            if isinstance(line, Exception):
                raise BenchmarkError("benchmark_invalid_output", "DeepSeek ACP 输出读取失败") from line
            try:
                message = json.loads(str(line))
            except (json.JSONDecodeError, TypeError) as exc:
                raise BenchmarkError("benchmark_invalid_output", "DeepSeek ACP 返回了无效 JSON") from exc
            if not isinstance(message, dict):
                continue
            if message.get("method") == "session/update":
                update = ((message.get("params") or {}).get("update"))
                if isinstance(update, dict):
                    self.updates.append(update)
                continue
            if message.get("method") == "session/request_permission":
                await self._permission(message)
                continue
            if "method" in message and "id" in message:
                await self._send({
                    "jsonrpc": "2.0",
                    "id": message.get("id"),
                    "error": {"code": -32601, "message": "method not found"},
                })
                continue
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise BenchmarkError("benchmark_cli_error", "DeepSeek ACP 请求失败")
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    async def close(self) -> None:
        if self.process is None:
            return
        try:
            if self.process.stdin is not None:
                self.process.stdin.close()
        except OSError:
            pass
        if self.lifecycle is not None:
            await cli._cleanup_cli_process_lifecycle(self.lifecycle, abort=True)
        else:
            try:
                await asyncio.to_thread(self.process.wait, 3)
            except (OSError, subprocess.TimeoutExpired):
                pass

    async def cancel(self) -> None:
        if self.lifecycle is not None:
            await cli._terminate_cli_process_lifecycle(self.lifecycle)


class DeepSeekAcpAdapter:
    def __init__(self, command: Command, root: Path, emit):
        self.command = command
        self.root = root
        self.emit = emit
        self.client: _AcpProcess | None = None

    def cancel(self, reason: str = "cancelled") -> None:
        if self.client is not None:
            asyncio.create_task(self.client.cancel())

    async def run(self, timeout: float) -> Invocation:
        self.client = _AcpProcess(self.command, self.root, allow_tools=self.command.allow_tools)
        started = time.monotonic()
        first_response = None
        tool_ids: set[str] = set()
        messages: dict[str, list[str]] = {}
        order: list[str] = []
        session_id = ""
        try:
            await self.client.start()
            self.emit("started")
            await self.client.request(
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {
                        "fs": {"readTextFile": False, "writeTextFile": False},
                        "terminal": False,
                    },
                    "clientInfo": {"name": "orbit-benchmark", "version": "1"},
                },
                min(60, timeout),
            )
            session = await self.client.request(
                "session/new",
                {"cwd": str(self.root / "work"), "mcpServers": []},
                min(60, timeout),
            )
            session_id = str(session.get("sessionId") or "")
            if not session_id:
                raise BenchmarkError("benchmark_invalid_output", "DeepSeek ACP 未返回会话 ID")
            self.emit("session_created")
            options = session.get("configOptions") or []
            model_option = _select_option(options, ("model",))
            if model_option is not None:
                desired = json.dumps(
                    [self.client.command.env.get("ORBIT_DSH_PROVIDER", ""), self.client.command.env.get("ORBIT_DSH_MODEL", "")],
                    separators=(",", ":"),
                )
                values = _choices(model_option)
                current = str(model_option.get("currentValue") or "")
                if desired != current:
                    if desired not in values:
                        raise BenchmarkError("benchmark_model_unavailable", "ACP 未提供选定模型")
                    await self.client.request(
                        "session/set_config_option",
                        {"sessionId": session_id, "configId": model_option.get("id", "model"), "value": desired},
                        min(60, timeout),
                    )
            effort_option = _select_option(options, ("reasoning_effort", "thought_level"))
            effort = self.client.command.env.get("ORBIT_DSH_EFFORT", "")
            if effort:
                if effort_option is None or effort not in _choices(effort_option):
                    raise BenchmarkError("benchmark_effort_unavailable", "ACP 未提供选定思考深度")
                if str(effort_option.get("currentValue") or "") != effort:
                    await self.client.request(
                        "session/set_config_option",
                        {"sessionId": session_id, "configId": effort_option.get("id", "reasoning_effort"), "value": effort},
                        min(60, timeout),
                    )
            remaining = max(1.0, timeout - (time.monotonic() - started))
            await self.client.request(
                "session/prompt",
                {"sessionId": session_id, "prompt": self.command.structured_prompt or []},
                remaining,
            )
            for update in self.client.updates:
                kind = update.get("sessionUpdate")
                if kind == "agent_message_chunk":
                    message_id = str(update.get("messageId") or "_")
                    if message_id not in messages:
                        messages[message_id] = []
                        order.append(message_id)
                    content = update.get("content") or {}
                    if isinstance(content, dict) and content.get("type") == "text":
                        messages[message_id].append(str(content.get("text") or ""))
                        if first_response is None:
                            first_response = time.time_ns() // 1_000_000
                            self.emit("progress")
                elif kind in {"tool_call", "tool_call_update"}:
                    tool_id = str(update.get("toolCallId") or "")
                    if tool_id:
                        tool_ids.add(tool_id)
                        self.emit("tool_called")
                elif kind == "tool_result":
                    self.emit("tool_completed")
            answer = "".join(messages[order[-1]]) if order else ""
            if not answer.strip():
                raise BenchmarkError("benchmark_incomplete_protocol", "DeepSeek ACP 未返回最终回答")
            self.emit("completed")
            return Invocation(
                "completed",
                answer,
                AttemptMetrics(
                    first_response_at=first_response,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    tool_count=len(tool_ids),
                    tool_categories=("acp_tool",) if tool_ids else (),
                    tool_policy_status="observed",
                    reported_model=self.client.command.env.get("ORBIT_DSH_MODEL") or None,
                    reported_provider=self.client.command.env.get("ORBIT_DSH_PROVIDER") or None,
                ),
            )
        except asyncio.CancelledError:
            self.emit("cancelled")
            return Invocation("cancelled", "", AttemptMetrics(
                duration_ms=int((time.monotonic() - started) * 1000), error_code="cancelled",
            ))
        except BenchmarkError as exc:
            self.emit("failed")
            return Invocation("cli_error", "", AttemptMetrics(
                duration_ms=int((time.monotonic() - started) * 1000), error_code=exc.code,
            ))
        finally:
            await self.client.close()
