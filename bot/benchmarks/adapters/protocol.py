"""Benchmark-specific terminal checks on top of Orbit's three existing JSON parsers."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from bot.agent_providers.failures import classify_failure
from bot.cli import ClaudeJsonStreamParser, CodexJsonStreamParser, DeepSeekJsonStreamParser
from bot.model_pricing import estimate_usage_cost

from ..errors import BenchmarkError
from ..records import AttemptMetrics
from ..targets import Target
from .process import MAX_STREAM

_PARSERS = {"codex": CodexJsonStreamParser, "claude": ClaudeJsonStreamParser, "deepseek": DeepSeekJsonStreamParser}
_ASSISTANT = {"agent_message", "assistant_message", "reasoning", "todo_list", "message", "error"}
_TOOL_TYPES = {"tool_use", "server_tool_use", "mcp_tool_use"}
_MAX_EVENTS = 50_000


@dataclass(frozen=True)
class Invocation:
    status: str
    answer: str
    metrics: AttemptMetrics


def _number(value) -> int | None:
    return value if type(value) is int and 0 <= value < 2**63 else None


def _model(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[\w][\w./:+@#\[\]-]{0,255}", value) and "../" not in value and ":/" not in value:
        return value
    return None


class Stream:
    def __init__(self, target: Target, emit: Callable[[str], None]):
        self.target = target
        self.emit = emit
        self.parser = _PARSERS[target.kind](raw_tail_max_bytes=MAX_STREAM, final_text_max_bytes=MAX_STREAM)
        self.start = time.monotonic()
        self.first_response = None
        self.tools: dict[str, str] = {}
        self.model = None
        self.provider = None
        self.terminal = self.failed = self.answered = self.truncated = False
        self.count = 0
        self.reasoning = None
        self.segments: dict[int, dict] = {}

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
            self.reasoning = _number((event.get("usage") or {}).get("reasoning_output_tokens"))
        self.model = _model(event.get("model")) or self.model

    def _claude(self, event: dict) -> None:
        kind = event["type"]
        message = event.get("message")
        if isinstance(message, dict) and kind in {"assistant", "user"}:
            if kind == "assistant":
                self.model = _model(message.get("model")) or self.model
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
            self.failed |= bool(event.get("is_error")) or str(event.get("subtype", "")).startswith("error")
            index = _number(event.get("result_index"))
            # result.usage describes only this segment. Do not count a replayed index twice.
            self.segments[index if index is not None else -self.count] = (
                self.parser.terminal_usage if isinstance(event.get("usage"), dict) else {}
            ) or {}
        elif kind == "assistant":
            self.terminal = False
            self.failed |= bool(event.get("error"))
        elif kind == "system":
            self.model = _model(event.get("model")) or self.model

    def consume(self, line: str) -> None:
        if not line.strip():
            return
        self.count += 1
        if self.count > _MAX_EVENTS:
            raise BenchmarkError("benchmark_output_limit", "评测事件过多")
        try:
            event = json.loads(line)
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise ValueError
            kind = event["type"]
            session = self.parser.session_id
            parsed = self.parser.consume_line(line, parsed_event=event)
            if self.parser.session_id and not session:
                self.emit("session_created")
            if session and self.parser.session_id != session:
                raise ValueError
            self.truncated |= event.get("truncated") is True
            if self.target.kind == "codex":
                if self.terminal:
                    raise ValueError
                self._codex(event)
            elif self.target.kind == "claude":
                self._claude(event)
            elif kind == "tool_call":
                self._tool(event.get("callId"), "tool_call")
            elif kind == "tool_result":
                self._tool(event.get("callId"), "tool_call")
                self.emit("tool_completed")
            elif kind == "final":
                self.terminal = True
            if parsed.get("completed_text") and not event.get("is_error"):
                self.answered = True
            if self.first_response is None and (self.answered or parsed.get("delta_text")):
                self.first_response = time.time_ns() // 1_000_000
                self.emit("progress")
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
            raise BenchmarkError("benchmark_invalid_output", "评测工具返回了无效事件") from exc

    def finish(self, code: int | None, stderr: str = "", *, status: str = "", error: str | None = None) -> Invocation:
        result = self.parser.result()
        answer = result.final_text if self.answered and not self.failed and result.final_text != "(无输出)" else ""
        self.truncated |= result.truncated or error == "benchmark_output_limit"
        if not status:
            if code != 0 or self.failed or result.terminal_status == "failed" or not self.terminal or not answer:
                # Never classify a model's answer, or persist raw CLI diagnostics.
                startup = stderr if not result.session_id and not answer and code and 0 < code < 128 else ""
                failure = classify_failure(result.terminal_error, startup)
                status = "provider_error" if failure else "cli_error"
                error = f"cli_{failure.kind}" if failure else "cli_failed" if code or self.failed else "incomplete_protocol"
            elif self.truncated:
                status, error = "cli_error", "benchmark_output_limit"
            else:
                status = "completed"
        usage = result.terminal_usage or {}
        if self.segments:
            segments = list(self.segments.values())
            common = set.intersection(*(set(x) for x in segments))
            usage = {k: sum(x[k] for x in segments) for k in common if k != "cache_creation"}
        model = _model(result.model) or self.model
        provider = result.provider if result.provider and re.fullmatch(r"[\w][\w.-]{0,127}", result.provider, re.ASCII) else None
        snapshot = self.target.snapshot
        mismatch = bool((model and snapshot.effective_model and model != snapshot.effective_model)
                        or (provider and snapshot.provider_identity not in ("default", provider)))
        counts = {key: _number(value) for key, value in usage.items()}
        complete = (result.terminal_usage_complete and counts.get("input_tokens") is not None
                    and counts.get("output_tokens") is not None)
        cost = None
        if self.target.priced and not mismatch:
            if result.reported_cost:
                cost = {"currency": "USD", "total": result.reported_cost["total"]}
            elif complete:
                # Codex is ephemeral and has exactly one turn. Its last total belongs to this attempt.
                cost = estimate_usage_cost(model or snapshot.effective_model or "", usage,
                                           protocol=self.target.kind, scope="turn")
        if usage:
            self.emit("usage")
        self.emit("completed" if status == "completed" else "cancelled" if status == "cancelled" else "failed")
        return Invocation(status, answer, AttemptMetrics(
            first_response_at=self.first_response, duration_ms=int((time.monotonic() - self.start) * 1000),
            input_tokens=counts.get("input_tokens"), output_tokens=counts.get("output_tokens"),
            cached_input_tokens=counts.get("cached_input_tokens", counts.get("cache_read_input_tokens")),
            reasoning_tokens=self.reasoning, usage_complete=complete, tool_count=len(self.tools),
            tool_categories=tuple(sorted(set(self.tools.values()))), tool_policy_status="observed",
            error_code=error, output_truncated=self.truncated, reported_model=model, reported_provider=provider,
            identity_mismatch=mismatch,
            cost_amount=format(Decimal(str(cost["total"])), "f") if cost is not None else None,
            cost_currency=cost["currency"] if cost is not None else None,
        ))
