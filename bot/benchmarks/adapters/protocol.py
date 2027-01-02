"""Benchmark-specific terminal checks on top of Orbit's existing JSON parsers."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from bot.agent_providers.failures import classify_failure
from bot.cli import (
    AntigravityJsonStreamParser, ClaudeJsonStreamParser, CodexJsonStreamParser, DeepSeekJsonStreamParser, OpenCodeJsonStreamParser,
)
from bot.model_pricing import estimate_usage_cost
from bot.opencode_cli import estimate_opencode_catalog_cost
from bot.web.cli_turn_cost import CliTurnCost

from ..errors import BenchmarkError
from ..records import AttemptMetrics
from ..sandbox.project import SERVER
from ..targets import Target
from .antigravity import AGENT, IDLE_TOOLS, OUTPUT_LIMIT
from .diagnostics import UNEXPLAINED, last_lines
from .opencode import FAILURES, WAIT_SECONDS
from .process import MAX_KEPT

_PARSERS = {"codex": CodexJsonStreamParser, "claude": ClaudeJsonStreamParser, "deepseek": DeepSeekJsonStreamParser,
            "antigravity": AntigravityJsonStreamParser, "opencode": OpenCodeJsonStreamParser}
# In a session that goes on, their last usage is that of all its turns together.
RUNNING_TOTALS = {"codex", "antigravity"}
_ASSISTANT = {"agent_message", "assistant_message", "reasoning", "todo_list", "message", "error"}
_TOOL_TYPES = {"tool_use", "server_tool_use", "mcp_tool_use"}
# How the CLIs say that a text does not fit, in their own words or in those of the service.
_NO_ROOM = re.compile(
    r"context[_ ](?:window|length|limit|overflow)|(?:prompt|input|request)\b.{0,60}(?:too long|too large|exceed|longer than)"
    r"|range of input length", re.IGNORECASE)
# For an answer, and for hours of work with tools.
_MAX_EVENTS = 5_000_000


@dataclass(frozen=True)
class Invocation:
    status: str
    answer: str
    metrics: AttemptMetrics
    # What a chat turn hands to the Cost page and the quota curve.
    cost: dict[str, Any] | None = None
    parsed: Any = field(default=None, repr=False)
    # Why it failed, just as the CLI said it. Only its ``error_summary`` may be stored.
    message: str = field(default="", repr=False)
    # Where the CLI could go on. Empty when it never opened a session.
    session_id: str = ""
    # What an answer that broke off had said so far.
    written: str = field(default="", repr=False)


def number(value) -> int | None:
    return value if type(value) is int and 0 <= value < 2**63 else None


def model_name(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[\w][\w./:+@#\[\]-]{0,255}", value) and "../" not in value and ":/" not in value:
        return value
    return None


def provider_name(value) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[\w][\w.-]{0,127}", value, re.ASCII) else None


def _same_model(kind: str, wanted: str, actual: str) -> bool:
    """Whether ``actual`` is how the service names ``wanted``: a dated version, or what an alias stands for."""
    if kind == "claude":
        wanted, actual = wanted.removesuffix("[1m]"), actual.removesuffix("[1m]")
        if re.fullmatch(r"[a-z]+", wanted):
            # A family such as "opus". Other aliases, such as "default", name no model.
            return wanted in actual.split("-") or wanted not in ("fable", "opus", "sonnet", "haiku")
    return re.fullmatch(re.escape(wanted) + r"(-\d{4}-?\d{2}-?\d{2})?", actual, re.IGNORECASE) is not None


def identity_mismatch(target: Target, provider: str | None, model: str | None) -> bool:
    wanted = target.snapshot.effective_model
    return bool((model and wanted and not _same_model(target.kind, wanted, model))
                or (provider and target.snapshot.provider_identity not in ("default", provider)))


def _input_tokens(kind: str, counts: dict) -> tuple[int | None, int | None]:
    """All that the model read, and how much of it came from the cache."""
    cached, written = (next((counts[key] for key in keys if counts.get(key) is not None), None) for keys in (
        ("cached_input_tokens", "cache_read_input_tokens", "cache_read_tokens"), ("cache_creation_input_tokens",)))
    whole = counts.get("input_tokens")
    if whole is not None and kind != "codex":
        # Only Codex counts what came from the cache, or went into it, with the rest.
        whole += (cached or 0) + (written or 0)
    return whole, cached


class Stream:
    def __init__(self, target: Target, emit: Callable[[str], None], *, works: bool = False, least_input: int = 0):
        self.target = target
        self.emit = emit
        self.works = works
        self.least_input = least_input
        self.parser = _PARSERS[target.kind](raw_tail_max_bytes=MAX_KEPT, final_text_max_bytes=MAX_KEPT)
        self.start = time.monotonic()
        self.first_response = None
        self.tools: dict[str, str] = {}
        self.model = None
        self.provider = None
        self.terminal = self.failed = self.answered = self.truncated = self.limited = False
        self.turn_cost = CliTurnCost(target.kind, target.snapshot.effective_model or "")
        self.count = 0
        self.reasoning = None
        self.segments: dict[int, dict] = {}
        # Only OpenCode: what was said in this step and in those that were cut off before it, why it waits for its
        # service and since when, how its error is called, and whether it had the tools of the question.
        self.step, self.earlier, self.whole = "", "", ""
        self.waiting: tuple[float, dict] | None = None
        self.error_type = ""
        self.equipped = False

    @property
    def session_id(self) -> str:
        return self.parser.session_id or ""

    def _tool(self, identity, category: str) -> None:
        key = str(identity or self.count)
        if key not in self.tools:
            self.tools[key] = category
            self.emit("tool_called")

    def _codex(self, event: dict) -> None:
        kind = event["type"]
        item = event.get("item") or event.get("payload") or {}
        category = item.get("type") if isinstance(item, dict) else None
        if kind.startswith("item.") and category and category not in _ASSISTANT:
            self._tool(item.get("id"), category if category in {
                "command_execution", "mcp_tool_call", "web_search", "file_change", "collab_tool_call",
            } else "other")
            if kind == "item.completed":
                self.emit("tool_completed")
        elif category in {"function_call", "custom_tool_call", "web_search_call", "local_shell_call"}:
            self._tool(item.get("call_id"), "function_call")
        if kind in {"turn.completed", "turn.failed"}:
            self.terminal = True
            self.failed |= kind == "turn.failed"
            self.reasoning = number((event.get("usage") or {}).get("reasoning_output_tokens"))
        self.model = model_name(event.get("model")) or self.model

    def _claude(self, event: dict) -> None:
        kind = event["type"]
        message = event.get("message")
        if isinstance(message, dict) and kind in {"assistant", "user"}:
            if kind == "assistant":
                self.model = model_name(message.get("model")) or self.model
            for block in message.get("content") or []:
                if isinstance(block, dict) and block.get("type") in _TOOL_TYPES:
                    self._tool(block.get("id"), block["type"])
                elif isinstance(block, dict) and block.get("type") == "tool_result":
                    self.emit("tool_completed")
        if kind == "stream_event":
            block = (event.get("event") or {}).get("content_block") or {}
            if block.get("type") in _TOOL_TYPES:
                self._tool(block.get("id"), block["type"])
        if kind == "system" and event.get("subtype") == "permission_denied":
            self._tool(event.get("tool_use_id"), "denied")
        if kind == "result":
            self.terminal = True
            self.limited = event.get("stop_reason") == "max_tokens"
            self.failed |= bool(event.get("is_error")) or str(event.get("subtype", "")).startswith("error")
            index = number(event.get("result_index"))
            # result.usage describes only this segment. Do not count a replayed index twice.
            self.segments[index if index is not None else -self.count] = (
                self.parser.terminal_usage if isinstance(event.get("usage"), dict) else {}
            ) or {}
        elif kind == "assistant":
            self.terminal = False
            self.failed |= bool(event.get("error"))
        elif kind == "system":
            self.model = model_name(event.get("model")) or self.model

    def _antigravity(self, event: dict) -> None:
        kind = event["event"]
        step = event.get("step_update") or {}
        if kind == "init":
            if event["init"].get("agent") != AGENT:
                raise BenchmarkError("benchmark_policy_unavailable", "Antigravity 没有以无工具的智能体启动")
            self.model = model_name(event["init"].get("model"))
        elif step.get("step_type") == "tool" and step.get("tool_name") not in IDLE_TOOLS:
            name = str(step.get("tool_name"))
            self._tool(step.get("step_index"), "mcp_tool_call" if name.startswith("mcp_") else "tool_call")
            if step.get("state") != "ACTIVE":
                self.emit("tool_completed")
        elif kind == "result":
            self.terminal = True
            result = event["result"]
            self.failed |= result.get("status") != "SUCCESS"
            self.reasoning = number((result.get("usage") or {}).get("thinking_tokens"))
            self.limited = OUTPUT_LIMIT in str(result.get("error") or "")

    def _opencode(self, event: dict) -> None:
        kind, part = event["type"], event.get("part") or {}
        if kind == "retry":
            since = self.waiting[0] if self.waiting else time.time()
            self.waiting = since, event["error"]
            if event["nextRetryAt"] / 1000 > since + WAIT_SECONDS:
                raise BenchmarkError("cli_failed", "OpenCode 长时间无法连接服务")
            return
        self.waiting = None
        if kind == "step_start":
            self.step = ""
        elif kind == "text":
            self.step += part["text"]
        elif kind == "tool_use":
            served = str(part["tool"]).startswith(f"{SERVER}_")
            self._tool(part.get("id"), "mcp_tool_call" if served else "tool_call")
            self.emit("tool_completed")
            self.equipped |= served and "No tool named" not in str(part["state"].get("error"))
        elif kind == "step_finish":
            self.reasoning = number((self.parser.terminal_usage or {}).get("reasoning_tokens"))
            # OpenCode lets an answer go on that reached the limit, and then the next step has the rest.
            cut = part["reason"] in ("length", "max_tokens")
            self.earlier = self.whole = self.earlier + self.step
            self.step = ""
            self.terminal = not cut and part["reason"] != "tool-calls"
            if not cut:
                self.earlier = ""
        elif kind == "error":
            self.failed = True
            self.error_type = str(event["error"]["type"])
            self.limited = self.error_type == "output-limit"

    def consume(self, line: str) -> None:
        if not line.strip():
            return
        self.count += 1
        if self.count > _MAX_EVENTS:
            raise BenchmarkError("benchmark_output_limit", "评测事件过多")
        try:
            event = json.loads(line)
            kind = event.get("event" if self.target.kind == "antigravity" else "type") if isinstance(event, dict) else None
            if not isinstance(kind, str):
                raise ValueError
            session = self.parser.session_id
            parsed = self.parser.consume_line(line, parsed_event=event)
            if self.parser.session_id and not session:
                self.emit("session_created")
            if session and self.parser.session_id != session:
                raise ValueError
            if self.target.kind == "codex":
                if self.terminal:
                    raise ValueError
                self._codex(event)
            elif self.target.kind == "claude":
                self._claude(event)
                self.turn_cost.observe(line, parsed_event=event)
            elif self.target.kind == "antigravity":
                self._antigravity(event)
            elif self.target.kind == "opencode":
                self._opencode(event)
            elif kind == "tool_call":
                self._tool(event.get("callId"), "tool_call")
            elif kind == "tool_result":
                self._tool(event.get("callId"), "tool_call")
                self.emit("tool_completed")
            elif kind == "status" and event.get("phase") == "turn_end":
                self.limited = (event.get("reason") or {}).get("kind") == "max-tokens"
            elif kind == "final":
                self.terminal = True
                # The Harness shortens what it prints of the reasoning too. Only the answer counts.
                self.truncated |= event.get("truncated") is True
            if parsed.get("completed_text") and not event.get("is_error"):
                self.answered = True
            if self.first_response is None and (self.answered or parsed.get("delta_text")):
                self.first_response = time.time_ns() // 1_000_000
                self.emit("progress")
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
            raise BenchmarkError("benchmark_invalid_output", "评测工具返回了无效事件") from exc

    def _cost(self, result, usage: dict, complete: bool, model: str | None) -> dict[str, Any] | None:
        """The amount a chat turn with the same events would show."""
        model = model or self.target.snapshot.effective_model or ""
        if result.reported_cost:
            return {
                "model": ", ".join(result.reported_cost.get("models") or []) or model, "currency": "USD",
                "total": result.reported_cost["total"], "source": f"{self.target.kind}_reported",
            }
        if complete:
            if self.target.kind == "opencode" and (cost := estimate_opencode_catalog_cost(
                    usage, model=model, provider=self.target.snapshot.provider_identity)):
                return cost
            # A Codex thread has one turn that completed. Its running total also covers those that failed before, and
            # they reported nothing.
            return estimate_usage_cost(model, usage, protocol=self.target.kind, scope="turn")
        # Codex reports nothing before the end of a turn.
        return self.turn_cost.estimate_partial("") if self.target.kind == "claude" else None

    def finish(self, code: int | None, stderr: str = "", *, status: str = "", error: str | None = None,
               message: str = "") -> Invocation:
        if self.waiting and status in ("cli_error", "model_timeout"):
            # Its service could not be reached, as if it had given up itself. The model never got to answer.
            event = {"type": "error", "error": self.waiting[1]}
            self.parser.consume_line(json.dumps(event), parsed_event=event)
            self._opencode(event)
            status, error = "", None
        result = self.parser.result()
        own_end = not status
        answer = result.final_text if self.answered and result.final_text != "(无输出)" else ""
        answer = "" if self.failed else self.whole.rstrip() or answer
        # Long thinking can fill the copy of the raw output, which says nothing about the answer.
        self.truncated |= result.final_truncated or error == "benchmark_output_limit"
        if not status:
            if self.limited:
                status, error = "cli_error", "model_token_limit"
            elif self.truncated:
                status, error = "cli_error", "benchmark_output_limit"
            elif (code != 0 or self.failed or result.terminal_status == "failed" or not self.terminal
                  or not answer and not self.works):
                # Never classify a model's answer.
                startup = stderr if not result.session_id and not answer and code and 0 < code < 128 else ""
                failure = classify_failure(result.terminal_error, startup)
                reason = failure.kind if failure else FAILURES.get(self.error_type)
                status = "provider_error" if reason else "cli_error"
                error = f"cli_{reason}" if reason else "cli_failed" if code or self.failed else "incomplete_protocol"
                if self.least_input and not reason and _NO_ROOM.search(result.terminal_error or ""):
                    error = "context_refused"
            elif self.works and self.target.kind == "opencode" and not self.equipped:
                # It waits two seconds for a tool server and then asks the model without it.
                status, error = "cli_error", "tools_unavailable"
            else:
                status = "completed"
        usage = result.terminal_usage or {}
        if self.segments:
            segments = list(self.segments.values())
            common = set.intersection(*(set(x) for x in segments))
            usage = {k: sum(x[k] for x in segments) for k in common if k != "cache_creation"}
        model = model_name(result.model) or self.model
        provider = provider_name(result.provider)
        counts = {key: number(value) for key, value in usage.items()}
        whole, cached = _input_tokens(self.target.kind, counts)
        if self.least_input and not whole:
            # A service that counts nothing for a long text does not count at all.
            whole = None
        complete = result.terminal_usage_complete and whole is not None and counts.get("output_tokens") is not None
        # An answer can take several calls. Together they could hide that a part of the text is missing.
        calls = [_input_tokens(self.target.kind, row)[0] for row in getattr(self.parser, "step_usages", ())]
        arrived = max(filter(None, calls), default=whole)
        if status == "completed" and arrived is not None and arrived < self.least_input:
            status, error = "cli_error", "context_shortened"
            message = f"服务收到 {arrived:,} tokens，题目至少有 {self.least_input:,} tokens"
        if status == "completed":
            message = ""
        elif own_end or message:
            # A stop by the host needs no other explanation.
            message = result.terminal_error or message
            if not message and error in UNEXPLAINED:
                message = last_lines(stderr) or (f"退出代码 {code}" if code else "")
        cost = self._cost(result, usage, complete, model) if self.target.priced else None
        if cost is not None and status != "completed":
            cost = {**cost, "is_partial": True}
        if usage:
            self.emit("usage")
        self.emit("completed" if status == "completed" else "cancelled" if status == "cancelled" else "failed")
        return Invocation(status, answer, AttemptMetrics(
            first_response_at=self.first_response, duration_ms=int((time.monotonic() - self.start) * 1000),
            input_tokens=whole, output_tokens=counts.get("output_tokens"), cached_input_tokens=cached,
            reasoning_tokens=self.reasoning, usage_complete=complete, tool_count=len(self.tools),
            tool_categories=tuple(sorted(set(self.tools.values()))), tool_policy_status="observed",
            error_code=error, output_truncated=self.truncated or self.limited, reported_model=model, reported_provider=provider,
            identity_mismatch=identity_mismatch(self.target, provider, model),
            cost_amount=format(round(Decimal(str(cost["total"])), 12), "f") if cost is not None else None,
            cost_currency=cost["currency"] if cost is not None else None,
        ), cost, result, message, self.session_id, "" if status == "completed" else self.earlier + self.step or answer)
