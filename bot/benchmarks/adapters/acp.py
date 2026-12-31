"""Images reach the DeepSeek Harness and Antigravity over ACP, their only transport with native image input.

Everything else uses their headless JSON CLIs. The one of the Harness alone reports token usage, and
Antigravity refuses there to start without the agent that has no tools.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bot.agent_providers.failures import classify_failure
from bot.platform.processes import build_chat_cli_process_kwargs, resume_suspended_process
from bot.web import api_service as cli

from ..errors import BenchmarkError
from ..records import AttemptMetrics
from ..targets import Target
from .antigravity import IDLE_TOOLS, OUTPUT_LIMIT, check_start, failure_notice, headless_command
from .commands import Command, acp_command
from .diagnostics import UNEXPLAINED, last_lines
from .process import MAX_LINE, MAX_STREAM, inspect_cli
from .protocol import Invocation, identity_mismatch, model_name, number, provider_name

# Starting, opening a session and choosing a model take seconds. None of them reaches a model.
_HANDSHAKE_SECONDS = 60
_CLOSE_SECONDS = 3
_STOPS = {"max_tokens": "model_token_limit", "refusal": "model_refusal"}


class AcpError(Exception):
    """The CLI answered a request with an error."""


def _failed(message: str) -> tuple[str, str]:
    failure = classify_failure(message)
    return ("provider_error", f"cli_{failure.kind}") if failure else ("cli_error", "cli_failed")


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


def _find(options: Any, *names: str) -> dict[str, Any]:
    return next((
        option for option in options or [] if isinstance(option, dict)
        and (str(option.get("id") or option.get("configId") or "") in names or option.get("category") in names)
    ), {})


class _AcpProcess:
    def __init__(self, command: Command, root: Path, label: str, on_update: Callable[[dict[str, Any]], None]):
        self.command = command
        self.root = root
        self.label = label
        self.on_update = on_update
        self.process: subprocess.Popen[str] | None = None
        self.lifecycle = None
        self.lines: queue.Queue[Any] = queue.Queue(maxsize=32)
        self._request_id = 0

    async def start(self) -> None:
        breakaway = os.name == "nt"
        self.process = subprocess.Popen(
            self.command.argv, cwd=str(self.root / "work"), env=self.command.env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            **build_chat_cli_process_kwargs(suspended=not breakaway, breakaway_from_job=breakaway),
        )
        self.lifecycle = cli._create_cli_process_lifecycle(
            self.process, contain_process_tree=not breakaway, agent_label=self.label,
        )
        self.lifecycle.stderr_reader = cli._start_process_stderr_reader(self.process, max_bytes=8192)
        self.lifecycle.reader = cli._start_process_stdout_reader(
            self.process, self.lines, max_line_bytes=MAX_LINE, max_total_bytes=MAX_STREAM,
        )
        if not breakaway:
            await asyncio.to_thread(resume_suspended_process, self.process, self.lifecycle.process_tree)

    @property
    def stderr(self) -> str:
        reader = getattr(self.lifecycle, "stderr_reader", None)
        return reader.text if reader else ""

    def _write(self, encoded: str) -> None:
        self.process.stdin.write(encoded)
        self.process.stdin.flush()

    def _close_input(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass

    async def _send(self, message: dict[str, Any]) -> None:
        try:
            await asyncio.to_thread(self._write, json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n")
        except (OSError, ValueError) as exc:
            raise BenchmarkError("cli_failed", "ACP 进程已退出") from exc

    async def _read(self, method: str, deadline: float | None) -> dict[str, Any]:
        while True:
            if deadline is not None and time.monotonic() >= deadline:
                raise BenchmarkError("handshake_timeout", f"ACP 请求超时: {method}")
            try:
                line = await asyncio.to_thread(self.lines.get, True, 0.25)
            except queue.Empty:
                continue
            if line is cli._PROCESS_STDOUT_EOF:
                raise BenchmarkError("cli_failed", "ACP 输出流已结束")
            if isinstance(line, cli.CliOutputLimitError):
                raise BenchmarkError("benchmark_output_limit", "ACP 输出超出限制")
            if isinstance(line, Exception):
                raise BenchmarkError("benchmark_invalid_output", "ACP 输出读取失败") from line
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except (ValueError, RecursionError) as exc:
                raise BenchmarkError("benchmark_invalid_output", "ACP 返回了无效 JSON") from exc
            if isinstance(message, dict):
                return message

    async def request(self, method: str, params: dict[str, Any], timeout: float | None = _HANDSHAKE_SECONDS) -> dict[str, Any]:
        self._request_id += 1
        await self._send({"id": self._request_id, "method": method, "params": params})
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            message = await self._read(method, deadline)
            called = message.get("method")
            if called == "session/update":
                update = (message.get("params") or {}).get("update")
                if isinstance(update, dict):
                    self.on_update(update)
            elif called == "session/request_permission":
                await self._refuse(message)
            elif called is not None:
                if "id" in message:
                    await self._send({"id": message["id"], "error": {"code": -32601, "message": "method not found"}})
            elif message.get("id") == self._request_id:
                if message.get("error"):
                    error = message["error"]
                    raise AcpError(str(error.get("message") if isinstance(error, dict) else error))
                result = message.get("result")
                return result if isinstance(result, dict) else {}

    async def _refuse(self, message: dict[str, Any]) -> None:
        """No question may use a tool, so an option that would allow one is never chosen."""
        refusal = next((
            option["optionId"] for option in (message.get("params") or {}).get("options") or []
            if isinstance(option, dict) and str(option.get("kind") or "").startswith("reject") and option.get("optionId")
        ), None)
        outcome = {"outcome": "selected", "optionId": refusal} if refusal else {"outcome": "cancelled"}
        await self._send({"id": message.get("id"), "result": {"outcome": outcome}})

    async def initialize(self) -> bool:
        """Open the protocol. Returns whether it takes images, which the Harness decides by its configured model."""
        hello = await self.request("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
            "clientInfo": {"name": "orbit-benchmark", "version": "1"},
        })
        prompts = (hello.get("agentCapabilities") or {}).get("promptCapabilities") or {}
        return prompts.get("image") is True

    async def close(self, session_id: str = "") -> None:
        if self.process is None:
            return
        try:
            if session_id and self.process.poll() is None:
                await asyncio.wait_for(self.request("session/close", {"sessionId": session_id}), _CLOSE_SECONDS)
        except (BenchmarkError, AcpError, asyncio.TimeoutError):
            pass
        finally:
            if self.lifecycle is not None:
                await cli._cleanup_cli_process_lifecycle(self.lifecycle, abort=True)
            else:
                self.process.kill()
            # A write that the process never read ends with it, so this cannot block.
            await asyncio.to_thread(self._close_input)


async def supports_images(target: Target, root: Path) -> bool:
    """Ask the Harness about the model of this launch. Opens no session and sends no prompt."""
    client = _AcpProcess(acp_command(target, root, []), root, "benchmark.check.deepseek", lambda _: None)
    try:
        await client.start()
        return await client.initialize()
    except (AcpError, BenchmarkError, OSError, RuntimeError, subprocess.SubprocessError):
        return False
    finally:
        await client.close()


class AcpTurn:
    """One question in a session of its own, with the same ``run``/``finish`` split as the JSON CLIs."""

    def __init__(self, target: Target, command: Command, root: Path, emit: Callable[[str], None], label: str):
        self.target = target
        self.command = command
        self.emit = emit
        self.client = _AcpProcess(command, root, label, self._update)
        self.start = time.monotonic()
        self.first_response: int | None = None
        self.messages: dict[str, str] = {}
        self.tools: set[str] = set()
        self.route: tuple[str | None, str | None] = (None, None)
        self.session_id = ""
        self.usage: dict[str, Any] = {}
        self.outcome: tuple[str, str | None] = ("cli_error", "incomplete_protocol")
        self.message = ""

    def _update(self, update: dict[str, Any]) -> None:
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            content = update.get("content")
            if isinstance(content, dict) and content.get("type") == "text":
                key = str(update.get("messageId") or "")
                self.messages[key] = self.messages.get(key, "") + str(content.get("text") or "")
                if self.first_response is None:
                    self.first_response = time.time_ns() // 1_000_000
                    self.emit("progress")
        elif kind in {"tool_call", "tool_call_update"} and update.get("toolCallId"):
            if update.get("name") in IDLE_TOOLS and self.target.kind == "antigravity":
                return
            if update["toolCallId"] not in self.tools:
                self.tools.add(update["toolCallId"])
                self.emit("tool_called")

    async def _choose(self, session_id: str, options: Any, name: str, value: str, missing: str) -> Any:
        option = _find(options, *({"model": ("model",)}.get(name, (name, "thought_level"))))
        if option.get("currentValue") == value:
            return options
        if value not in _choices(option):
            raise BenchmarkError(missing, "所选工具未提供选定的模型或思考深度")
        changed = await self.client.request("session/set_config_option", {
            "sessionId": session_id, "configId": option.get("id") or option.get("configId") or name, "value": value,
        })
        return changed.get("configOptions") or options

    def _selected_model(self, options: Any) -> tuple[str | None, str | None]:
        value = _find(options, "model").get("currentValue") or ""
        if self.target.kind == "antigravity":
            return None, model_name(value)
        try:
            provider, model = json.loads(value)
            return provider_name(provider), model_name(model)
        except (ValueError, TypeError):
            return None, None

    async def run(self) -> tuple[int, str]:
        try:
            if self.target.kind == "antigravity":
                # Over ACP it would answer with all its tools if it did not find the agent, and say nothing.
                check_start(await inspect_cli(
                    headless_command(self.target, self.client.root), "antigravity", self.client.root, may_fail=True))
            await self.client.start()
            if not await self.client.initialize():
                self.outcome = ("unsupported", "requires_native_image")
                return 0, ""
            session = await self.client.request(
                "session/new", {"cwd": str(self.client.root / "work"), "mcpServers": []},
            )
            session_id = self.session_id = str(session.get("sessionId") or "")
            if not session_id:
                raise BenchmarkError("benchmark_invalid_output", "ACP 未返回会话 ID")
            self.emit("session_created")
            options = session.get("configOptions")
            model = self.target.snapshot.effective_model if self.target.kind == "antigravity" else self.target.route and json.dumps(
                self.target.route, separators=(",", ":"), ensure_ascii=False)
            if model:
                options = await self._choose(session_id, options, "model", model, "benchmark_model_unavailable")
            if effort := self.target.snapshot.effective_effort:
                options = await self._choose(session_id, options, "reasoning_effort", effort, "benchmark_effort_unavailable")
            self.route = self._selected_model(options)
            # The runner bounds the whole turn.
            result = await self.client.request(
                "session/prompt", {"sessionId": session_id, "prompt": self.command.prompt_blocks}, None,
            )
            if isinstance(result.get("usage"), dict):
                self.usage = result["usage"]
                self.emit("usage")
            stop = result.get("stopReason")
            if stop == "end_turn":
                self.outcome = ("completed", None)
            elif stop in _STOPS:
                self.outcome = ("cli_error", _STOPS[stop])
        except AcpError as exc:
            self.message = str(exc)
            self.outcome = _failed(self.message)
        finally:
            await self.client.close(self.session_id)
        return 0, ""

    def finish(self, _code: int | None, _stderr: str = "", *, status: str = "", error: str | None = None,
               message: str = "") -> Invocation:
        answer = next(reversed(self.messages.values()), "")
        notice = failure_notice(answer) if self.target.kind == "antigravity" else ""
        if notice:
            answer = ""
        own_end = not status
        if own_end:
            status, error = self.outcome
            if status == "completed" and notice:
                status, error = ("cli_error", "model_token_limit") if OUTPUT_LIMIT in notice else _failed(notice)
            if status == "completed" and not answer.strip():
                status, error = "cli_error", "incomplete_protocol"
        if status == "completed":
            message = ""
        elif own_end or message:
            message = self.message or notice or message
            if not self.message and not notice and error in UNEXPLAINED:
                message = "\n".join(filter(None, (message, last_lines(self.client.stderr))))
        provider, model = self.route
        # Only Antigravity reports it.
        tokens = {name: number(self.usage.get(key)) for name, key in (
            ("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
            ("cached_input_tokens", "cachedReadTokens"), ("reasoning_tokens", "thoughtTokens"),
        )}
        if tokens["input_tokens"] is not None:
            # It counts what came from the cache apart.
            tokens["input_tokens"] += tokens["cached_input_tokens"] or 0
        self.emit("completed" if status == "completed" else "cancelled" if status == "cancelled" else "failed")
        return Invocation(status, answer, AttemptMetrics(
            first_response_at=self.first_response, duration_ms=int((time.monotonic() - self.start) * 1000),
            tool_count=len(self.tools), tool_categories=("tool_call",) if self.tools else (),
            tool_policy_status="observed", error_code=error, **tokens,
            usage_complete=tokens["input_tokens"] is not None and tokens["output_tokens"] is not None,
            output_truncated=error in {"model_token_limit", "benchmark_output_limit"},
            reported_model=model, reported_provider=provider,
            identity_mismatch=identity_mismatch(self.target, provider, model),
        ), message=message, session_id=self.session_id, written="" if status == "completed" else answer)
