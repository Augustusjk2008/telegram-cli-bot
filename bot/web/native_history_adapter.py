from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Iterator


def _trace_event(kind: str, **extra: Any) -> dict[str, Any]:
    summary = str(extra.get("summary") or "").strip()
    event = {
        "kind": kind,
        "source": "native",
        "summary": summary,
    }
    event.update(extra)
    return event


def _safe_json_dumps(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except TypeError:
        return str(value)


def _stringify_value(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return _safe_json_dumps(value).strip()
    return str(value).strip()


def _extract_text_blocks(content: Any, *, block_types: Iterable[str] | None = None) -> list[str]:
    result: list[str] = []
    allowed_types = set(block_types or {"text", "output_text"})
    if not isinstance(content, list):
        return result
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").strip()
        if block_type not in allowed_types:
            continue
        text_value = _stringify_value(block.get("text"))
        if text_value:
            result.append(text_value)
    return result


def _extract_timestamp(item: dict[str, Any]) -> str:
    for key in ("timestamp", "created_at", "updated_at"):
        value = _stringify_value(item.get(key))
        if value:
            return value
    params = item.get("params")
    if isinstance(params, dict):
        for key in ("timestamp", "created_at", "updated_at"):
            value = _stringify_value(params.get(key))
            if value:
                return value
    return ""


def _append_assistant_text(assistant_messages: list[str], text: Any) -> None:
    value = _stringify_value(text)
    if value:
        if assistant_messages and assistant_messages[-1] == value:
            return
        assistant_messages.append(value)


def _assign_user_text(turn: dict[str, Any], text: Any) -> None:
    value = _stringify_value(text)
    if not value:
        return
    current = _stringify_value(turn.get("user_text"))
    if not current:
        turn["user_text"] = value
        return
    if current == value:
        return
    turn["user_text"] = f"{current}\n{value}".strip()


def _extract_input_text_blocks(content: Any) -> list[str]:
    return _extract_text_blocks(content, block_types={"input_text", "text", "output_text"})


def _resolve_payload(item: dict[str, Any]) -> dict[str, Any]:
    nested_item = item.get("item")
    if isinstance(nested_item, dict):
        return nested_item
    payload = item.get("payload")
    if isinstance(payload, dict):
        return payload
    return {}


def _parse_jsonish(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped:
        return ""
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return stripped


def _summarize_tool_payload(name: str, payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ("command", "cmd", "script", "path", "query", "prompt"):
            candidate = _stringify_value(payload.get(key))
            if candidate:
                return candidate
        rendered = _safe_json_dumps(payload).strip()
        return rendered or name
    if isinstance(payload, list):
        rendered = _safe_json_dumps(payload).strip()
        return rendered or name
    rendered = _stringify_value(payload)
    return rendered or name


def _normalize_custom_tool_output(value: Any) -> tuple[str, Any]:
    parsed = _parse_jsonish(value)
    if isinstance(parsed, dict):
        nested_output = parsed.get("output")
        nested_summary = _stringify_value(nested_output)
        if nested_summary:
            return nested_summary, nested_output
    summary = _stringify_value(parsed) or "工具调用已返回"
    return summary, parsed


def _codex_command_execution_event(payload: dict[str, Any], *, event_type: str) -> dict[str, Any] | None:
    if str(payload.get("type") or "").strip() != "command_execution":
        return None

    command = _stringify_value(payload.get("command"))
    aggregated_output = _stringify_value(payload.get("aggregated_output"))
    exit_code = payload.get("exit_code")
    status = _stringify_value(payload.get("status"))
    event_payload = {
        "command": command,
        "aggregated_output": aggregated_output,
        "exit_code": "" if exit_code is None else exit_code,
        "status": status,
    }
    call_id = _stringify_value(payload.get("id"))

    if event_type == "item.started":
        return _trace_event(
            "tool_call",
            raw_type="command_execution",
            title="command_execution",
            tool_name="command_execution",
            call_id=call_id,
            summary=command or "command_execution",
            payload=event_payload,
        )

    if event_type == "item.completed":
        exit_summary = f"Exit code: {exit_code}" if exit_code is not None else "工具调用已返回"
        return _trace_event(
            "tool_result",
            raw_type="command_execution",
            call_id=call_id,
            summary=aggregated_output or exit_summary,
            payload=event_payload,
        )

    return None


def _codex_mcp_tool_event(payload: dict[str, Any], *, event_type: str) -> dict[str, Any] | None:
    payload_type = str(payload.get("type") or "").strip().replace("-", "_").lower()
    if payload_type not in {"mcp_tool_call", "mcptoolcall"}:
        return None

    server = _stringify_value(payload.get("server"))
    tool = _stringify_value(payload.get("tool")) or "mcp_tool_call"
    tool_name = f"mcp__{server}__{tool}" if server else tool
    arguments = payload.get("arguments")
    call_id = _stringify_value(payload.get("id") or payload.get("call_id"))
    status = _stringify_value(payload.get("status")).lower()
    is_started = event_type == "item.started" or (
        event_type in {"response_item", "event_msg"}
        and status in {"", "in_progress", "started"}
        and "result" not in payload
        and "error" not in payload
    )
    if is_started:
        return _trace_event(
            "tool_call",
            raw_type="mcp_tool_call",
            title=tool_name,
            tool_name=tool_name,
            call_id=call_id,
            summary=_summarize_tool_payload(tool_name, arguments),
            payload={
                "server": server,
                "tool": tool,
                "arguments": arguments,
                "status": status,
            },
        )

    result = payload.get("error") or payload.get("result")
    summary = ""
    if isinstance(result, dict):
        summary = "\n".join(_extract_text_blocks(result.get("content")))
        if not summary:
            summary = _stringify_value(result.get("structured_content") or result.get("structuredContent"))
    if not summary:
        summary = _stringify_value(result)
    return _trace_event(
        "tool_result",
        raw_type="mcp_tool_call",
        call_id=call_id,
        summary=summary or "工具调用已返回",
        payload={
            "server": server,
            "tool": tool,
            "arguments": arguments,
            "status": status,
            "result": result,
        },
    )


def _extract_claude_message_blocks(item: dict[str, Any]) -> list[dict[str, Any]]:
    message = item.get("message") if isinstance(item.get("message"), dict) else {}
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def _extract_claude_user_text(item: dict[str, Any]) -> str:
    message = item.get("message") if isinstance(item.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, str):
        # Claude Code records plain prompts as a string rather than text blocks.
        return content.strip()
    parts: list[str] = []
    for block in _extract_claude_message_blocks(item):
        if str(block.get("type") or "").strip() != "text":
            continue
        text = _stringify_value(block.get("text"))
        if text:
            parts.append(text)
    return "\n".join(parts).strip()


def _is_claude_skill_injection_text(text: Any) -> bool:
    value = _stringify_value(text)
    if not value:
        return False
    return (
        value.startswith("Base directory for this skill:")
        or ("## Checklist" in value and "## Process Flow" in value)
        or (value.startswith("# ") and "Visual Companion" in value)
    )


def _is_claude_system_injection_text(text: Any) -> bool:
    value = _stringify_value(text)
    if not value:
        return False
    return (
        value.startswith("<system-reminder>")
        or value.startswith("<task-notification>")
        or value.startswith("# AGENTS.md instructions for ")
        or "<environment_context>" in value
    )


def _is_claude_generated_user_item(item: dict[str, Any]) -> bool:
    """User rows Claude Code writes itself (image notes, compaction summaries, task notifications)."""
    return bool(
        item.get("isMeta")
        or item.get("isCompactSummary")
        or item.get("isSidechain")
        or str(item.get("promptSource") or "") == "system"
    )


def _new_claude_parser_state() -> dict[str, Any]:
    return {
        "last_tool_use_name_by_id": {},
        "expect_injection_after_skill": False,
        "pending_assistant_text": [],
    }


def _remember_claude_tool_use(state: dict[str, Any], *, call_id: str, tool_name: str) -> None:
    normalized_call_id = _stringify_value(call_id)
    normalized_tool_name = _stringify_value(tool_name)
    if not normalized_call_id or not normalized_tool_name:
        return
    state["last_tool_use_name_by_id"][normalized_call_id] = normalized_tool_name


def _is_skill_tool_result(state: dict[str, Any], tool_use_id: Any) -> bool:
    normalized_id = _stringify_value(tool_use_id)
    if not normalized_id:
        return False
    return state.get("last_tool_use_name_by_id", {}).get(normalized_id) == "Skill"


def _classify_claude_user_text(item: dict[str, Any], parser_state: dict[str, Any]) -> str:
    user_text = _extract_claude_user_text(item)
    if not user_text:
        return ""
    if parser_state.get("expect_injection_after_skill") and _is_claude_skill_injection_text(user_text):
        return "skill_injection"
    if _is_claude_system_injection_text(user_text) or _is_claude_generated_user_item(item):
        return "system_injection"
    return "real_user_text"


def _flush_claude_pending_text(
    turn: dict[str, Any],
    parser_state: dict[str, Any],
    *,
    as_commentary: bool,
    include_trace: bool,
) -> None:
    pending = parser_state.get("pending_assistant_text")
    if not isinstance(pending, list):
        parser_state["pending_assistant_text"] = []
        return
    parser_state["pending_assistant_text"] = []
    for text in pending:
        value = _stringify_value(text)
        if not value:
            continue
        if as_commentary:
            _append_trace_event(
                turn,
                _trace_event(
                    "commentary",
                    raw_type="assistant.text",
                    summary=value,
                    payload={"text": value},
                ),
                include_trace=include_trace,
            )
        else:
            _append_assistant_text(turn["assistant_messages"], value)


def _is_codex_instruction_message(text: Any) -> bool:
    value = _stringify_value(text)
    if not value:
        return False
    return (
        value.startswith("# AGENTS.md instructions for ")
        or value.startswith("<environment_context>")
        or "<environment_context>" in value
    )


def _new_turn_state(
    user_text: str = "",
    created_at: str = "",
    *,
    has_turn_context: bool = False,
) -> dict[str, Any]:
    return {
        "user_text": _stringify_value(user_text),
        "created_at": _stringify_value(created_at),
        "updated_at": _stringify_value(created_at),
        "trace": [],
        "trace_count": 0,
        "tool_call_count": 0,
        "process_count": 0,
        "last_trace_summary": "",
        "last_trace_signature": None,
        "assistant_messages": [],
        "has_turn_context": bool(has_turn_context),
    }


def _touch_turn(turn: dict[str, Any], timestamp: str) -> None:
    ts = _stringify_value(timestamp)
    if not ts:
        return
    if not turn.get("created_at"):
        turn["created_at"] = ts
    turn["updated_at"] = ts


def _trace_signature(event: dict[str, Any]) -> tuple[str, str, str]:
    kind = str(event.get("kind") or "")
    summary = _stringify_value(event.get("summary"))
    if kind in {"tool_call", "tool_result"}:
        return kind, _stringify_value(event.get("call_id")), summary
    return kind, "", summary


def _append_trace_event(turn: dict[str, Any], event: dict[str, Any], *, include_trace: bool) -> None:
    signature = _trace_signature(event)
    if turn.get("last_trace_signature") == signature:
        return

    turn["last_trace_signature"] = signature
    turn["trace_count"] = int(turn.get("trace_count") or 0) + 1
    kind = str(event.get("kind") or "")
    if kind == "tool_call":
        turn["tool_call_count"] = int(turn.get("tool_call_count") or 0) + 1
    elif kind != "tool_result":
        turn["process_count"] = int(turn.get("process_count") or 0) + 1

    summary = _stringify_value(event.get("summary"))
    if summary:
        turn["last_trace_summary"] = summary

    turn["trace"].append(event)


def _is_trace_summary_redundant(summary_text: str, event_summary: str) -> bool:
    final_summary = _stringify_value(summary_text)
    trace_summary = _stringify_value(event_summary)
    if not final_summary or not trace_summary:
        return False
    if final_summary == trace_summary:
        return True
    return final_summary.startswith(trace_summary) and len(final_summary) > len(trace_summary)


def _prune_redundant_summary_trace(trace: list[dict[str, Any]], summary_text: str) -> list[dict[str, Any]]:
    if not trace:
        return []

    pruned = [dict(item) for item in trace]
    while pruned:
        kind = str(pruned[-1].get("kind") or "")
        if kind not in {"commentary", "reasoning"}:
            break
        if not _is_trace_summary_redundant(summary_text, pruned[-1].get("summary")):
            break
        pruned.pop()
    return pruned


def _finalize_turn(
    provider: str,
    session_id: str,
    turn_index: int,
    turn: dict[str, Any],
    *,
    include_trace: bool,
) -> dict[str, Any] | None:
    if (
        not turn.get("user_text")
        and not turn.get("assistant_messages")
        and not turn.get("trace_count")
        and not turn.get("last_trace_summary")
    ):
        return None

    assistant_messages = turn.get("assistant_messages") or []
    has_final_output = bool(assistant_messages)
    summary_text = assistant_messages[-1] if has_final_output else ""
    if not summary_text:
        summary_text = _stringify_value(turn.get("last_trace_summary"))
    trace = _prune_redundant_summary_trace(turn.get("trace") or [], summary_text)
    trace_count = len(trace)
    tool_call_count = sum(1 for item in trace if str(item.get("kind") or "") == "tool_call")
    process_count = sum(1 for item in trace if str(item.get("kind") or "") not in {"tool_call", "tool_result"})

    return {
        "id": f"{provider}-{session_id}-{turn_index}",
        "role": "assistant",
        "content": summary_text or "已终止，未返回可显示内容",
        "created_at": _stringify_value(turn.get("created_at") or turn.get("updated_at")),
        "updated_at": _stringify_value(turn.get("updated_at") or turn.get("created_at")),
        "user_text": _stringify_value(turn.get("user_text")),
        "meta": {
            "completion_state": "completed",
            "summary_kind": "final" if has_final_output else "partial_preview",
            "trace_version": 1,
            "trace_count": trace_count,
            "tool_call_count": tool_call_count,
            "process_count": process_count,
            **({"trace": trace} if include_trace and trace else {}),
            "native_source": {
                "provider": provider,
                "session_id": session_id,
            },
        },
    }


def _consume_codex_line(item: dict[str, Any], turn: dict[str, Any], *, include_trace: bool) -> None:
    item_type = str(item.get("type") or "").strip()
    assistant_messages = turn["assistant_messages"]

    if item_type == "compacted":
        return

    if item_type == "response_item":
        payload = _resolve_payload(item)
        payload_type = str(payload.get("type") or "").strip()
        payload_phase = _stringify_value(payload.get("phase")).lower()
        if payload_type == "compacted":
            return
        if payload_type == "reasoning":
            return
        mcp_event = _codex_mcp_tool_event(payload, event_type=item_type)
        if mcp_event is not None:
            _append_trace_event(turn, mcp_event, include_trace=include_trace)
            return
        if payload_type == "message":
            payload_role = _stringify_value(payload.get("role")).lower()
            if payload_role in {"developer", "system"}:
                return
            if payload_role == "user":
                user_text = "\n".join(_extract_input_text_blocks(payload.get("content"))).strip()
                if not turn.get("has_turn_context") and _is_codex_instruction_message(user_text):
                    return
                _assign_user_text(turn, user_text)
                return
            for text in _extract_text_blocks(payload.get("content")):
                if payload_phase in {"final", "final_answer"}:
                    _append_assistant_text(assistant_messages, text)
                else:
                    _append_trace_event(turn, _trace_event("commentary", raw_type="message", summary=text), include_trace=include_trace)
            return
        if payload_type == "function_call":
            name = _stringify_value(payload.get("name")) or "function_call"
            raw_arguments = payload.get("arguments")
            arguments = _parse_jsonish(raw_arguments)
            _append_trace_event(
                turn,
                _trace_event(
                    "tool_call",
                    raw_type="function_call",
                    title=name,
                    tool_name=name,
                    call_id=_stringify_value(payload.get("call_id")),
                    summary=_summarize_tool_payload(name, arguments),
                    payload={
                        "arguments": arguments,
                        "raw_arguments": raw_arguments,
                    },
                ),
                include_trace=include_trace,
            )
            return
        if payload_type == "custom_tool_call":
            name = _stringify_value(payload.get("name")) or "custom_tool_call"
            tool_input = _parse_jsonish(payload.get("input"))
            _append_trace_event(
                turn,
                _trace_event(
                    "tool_call",
                    raw_type="custom_tool_call",
                    title=name,
                    tool_name=name,
                    call_id=_stringify_value(payload.get("call_id")),
                    summary=_summarize_tool_payload(name, tool_input),
                    payload=tool_input,
                ),
                include_trace=include_trace,
            )
            return
        if payload_type == "function_call_output":
            output = payload.get("output")
            _append_trace_event(
                turn,
                _trace_event(
                    "tool_result",
                    raw_type="function_call_output",
                    call_id=_stringify_value(payload.get("call_id")),
                    summary=_stringify_value(output) or "工具调用已返回",
                    payload={"output": output},
                ),
                include_trace=include_trace,
            )
            return
        if payload_type == "custom_tool_call_output":
            summary, normalized_output = _normalize_custom_tool_output(payload.get("output"))
            _append_trace_event(
                turn,
                _trace_event(
                    "tool_result",
                    raw_type="custom_tool_call_output",
                    call_id=_stringify_value(payload.get("call_id")),
                    summary=summary,
                    payload=normalized_output,
                ),
                include_trace=include_trace,
            )
            return
        _append_trace_event(
            turn,
            _trace_event(
                "unknown",
                raw_type=payload_type or item_type or "unknown",
                summary=_safe_json_dumps(payload),
                payload=payload,
            ),
            include_trace=include_trace,
        )
        return

    if item_type == "event_msg":
        payload = _resolve_payload(item)
        payload_type = _stringify_value(payload.get("type"))
        payload_phase = _stringify_value(payload.get("phase")).lower()
        if payload_type == "user_message":
            _assign_user_text(turn, payload.get("message"))
            return
        message = _stringify_value(payload.get("message"))
        if message:
            if payload_type in {"agent_message", "commentary"}:
                _append_trace_event(
                    turn,
                    _trace_event(
                        "commentary",
                        raw_type=payload_type or "event_msg",
                        summary=message,
                        payload=payload,
                    ),
                    include_trace=include_trace,
                )
                return
            _append_assistant_text(assistant_messages, message)
            _append_trace_event(
                turn,
                _trace_event(
                    "commentary",
                    raw_type=payload_type or "event_msg",
                    summary=message,
                    payload=payload,
                ),
                include_trace=include_trace,
            )
        return

    if item_type in {"item.started", "item.completed"}:
        payload = _resolve_payload(item)
        mcp_event = _codex_mcp_tool_event(payload, event_type=item_type)
        if mcp_event is not None:
            _append_trace_event(turn, mcp_event, include_trace=include_trace)
            return
        command_event = _codex_command_execution_event(payload, event_type=item_type)
        if command_event is not None:
            _append_trace_event(turn, command_event, include_trace=include_trace)
            return

    if item_type not in {"turn_context", "session_meta"}:
        _append_trace_event(
            turn,
            _trace_event(
                "unknown",
                raw_type=item_type or "unknown",
                summary=_safe_json_dumps(item),
                payload=item,
            ),
            include_trace=include_trace,
        )


def _consume_claude_line(
    item: dict[str, Any],
    turn: dict[str, Any],
    *,
    include_trace: bool = True,
    parser_state: dict[str, Any] | None = None,
) -> None:
    parser_state = parser_state or _new_claude_parser_state()
    item_type = str(item.get("type") or "").strip()
    content = _extract_claude_message_blocks(item)

    if item_type == "assistant":
        # Claude emits text and tool_use blocks as separate assistant events;
        # hold text until the next block tells us whether it is process commentary.
        has_tool_use = any(
            str(block.get("type") or "").strip() == "tool_use"
            for block in content
            if isinstance(block, dict)
        )
        if has_tool_use:
            _flush_claude_pending_text(
                turn,
                parser_state,
                as_commentary=True,
                include_trace=include_trace,
            )
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").strip()
            if block_type == "text":
                text = _stringify_value(block.get("text"))
                if text:
                    if has_tool_use:
                        _append_trace_event(
                            turn,
                            _trace_event(
                                "commentary",
                                raw_type="assistant.text",
                                summary=text,
                                payload={"text": text},
                            ),
                            include_trace=include_trace,
                        )
                    else:
                        pending = parser_state.setdefault("pending_assistant_text", [])
                        if not pending or pending[-1] != text:
                            pending.append(text)
                continue
            if block_type == "tool_use":
                name = _stringify_value(block.get("name")) or "tool_use"
                call_id = _stringify_value(block.get("id"))
                payload = block.get("input")
                _append_trace_event(
                    turn,
                    _trace_event(
                        "tool_call",
                        raw_type="tool_use",
                        title=name,
                        tool_name=name,
                        call_id=call_id,
                        summary=_summarize_tool_payload(name, payload),
                        payload=payload,
                    ),
                    include_trace=include_trace,
                )
                _remember_claude_tool_use(
                    parser_state,
                    call_id=call_id,
                    tool_name=name,
                )
                continue
        return

    if item_type == "user":
        _flush_claude_pending_text(
            turn,
            parser_state,
            as_commentary=False,
            include_trace=include_trace,
        )
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").strip()
            if block_type != "tool_result":
                continue
            raw_content = block.get("content")
            if isinstance(raw_content, list):
                summary = "\n".join(_extract_text_blocks(raw_content)).strip()
            else:
                summary = _stringify_value(raw_content)
            _append_trace_event(
                turn,
                _trace_event(
                    "tool_result",
                    raw_type="tool_result",
                    call_id=_stringify_value(block.get("tool_use_id")),
                    summary=summary or "工具调用已返回",
                    payload={
                        "content": raw_content,
                        "is_error": bool(block.get("is_error")),
                    },
                ),
                include_trace=include_trace,
            )
            if _is_skill_tool_result(parser_state, block.get("tool_use_id")):
                summary_text = summary or "工具调用已返回"
                if summary_text.startswith("Launching skill:"):
                    parser_state["expect_injection_after_skill"] = True
        return

    return


def _iter_transcript_lines(
    transcript_path: Path,
    start_offset: int,
    end_offset: int | None = None,
) -> Iterator[bytes]:
    """Yield whole lines starting at or after `start_offset` and before `end_offset`."""
    with transcript_path.open("rb") as handle:
        position = 0
        if start_offset > 0:
            handle.seek(start_offset - 1)
            position = start_offset
            if handle.read(1) != b"\n":
                position += len(handle.readline())
        for raw_line in handle:
            if end_offset is not None and position >= end_offset:
                return
            position += len(raw_line)
            yield raw_line


def iter_native_turn_start_offsets(
    provider: str,
    transcript_path: Path,
    *,
    chunk_size: int = 1 << 20,
) -> Iterator[int]:
    """Yield the byte offsets of lines that start a turn, newest first.

    Reads the file backwards in chunks and decodes only lines that can start a turn, so
    finding the last turn of a large transcript does not parse the rest of it.
    """
    with transcript_path.open("rb") as handle:
        handle.seek(0, 2)
        position = handle.tell()
        carry = b""
        while position > 0:
            read_size = min(chunk_size, position)
            position -= read_size
            handle.seek(position)
            lines = (handle.read(read_size) + carry).split(b"\n")
            if position > 0:
                # The first piece may continue in the previous chunk.
                carry = lines[0]
                line_offset = position + len(lines[0]) + 1
                lines = lines[1:]
            else:
                carry = b""
                line_offset = 0
            starts: list[tuple[int, bytes]] = []
            for line in lines:
                starts.append((line_offset, line))
                line_offset += len(line) + 1
            for offset, line in reversed(starts):
                stripped = line.strip()
                if not stripped or not _may_start_native_turn(provider, stripped):
                    continue
                try:
                    item = json.loads(stripped)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if isinstance(item, dict) and _starts_native_turn(provider, item):
                    yield offset


def _may_start_native_turn(provider: str, raw_line: bytes) -> bool:
    # Cheap byte checks before decoding: tail reads skip every line before the first boundary.
    if provider == "codex":
        return b'"turn_context"' in raw_line
    return b'"user"' in raw_line and b'"tool_result"' not in raw_line


def _starts_native_turn(provider: str, item: dict[str, Any]) -> bool:
    item_type = str(item.get("type") or "").strip()
    if provider == "codex":
        return item_type == "turn_context"
    if item_type != "user":
        return False
    user_text = _extract_claude_user_text(item)
    # A skill injection is a turn boundary only without a preceding Skill call; never start on one.
    return bool(user_text) and not _is_claude_skill_injection_text(user_text) and (
        _classify_claude_user_text(item, _new_claude_parser_state()) == "real_user_text"
    )


def load_native_transcript(
    provider: str,
    transcript_path: Path,
    *,
    session_id: str,
    include_trace: bool = True,
    start_offset: int = 0,
) -> list[dict[str, Any]]:
    return list(iter_native_transcript_turns(
        provider,
        transcript_path,
        session_id=session_id,
        include_trace=include_trace,
        start_offset=start_offset,
    ))


def iter_native_transcript_turns(
    provider: str,
    transcript_path: Path,
    *,
    session_id: str,
    include_trace: bool = True,
    start_offset: int = 0,
    end_offset: int | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield the transcript's turns in order.

    Lines are read one at a time, so memory holds one turn rather than the whole file.
    With `start_offset`, parsing begins at the first turn boundary after that byte
    offset; every turn from there on is the same as in a full read. `end_offset` stops
    before the line at that offset (the next turn's first line).
    """
    if not transcript_path.is_file():
        return

    current_turn: dict[str, Any] | None = None
    turn_index = 0
    claude_parser_state = _new_claude_parser_state() if provider == "claude" else None
    waiting_for_boundary = start_offset > 0

    for raw_line in _iter_transcript_lines(transcript_path, start_offset, end_offset):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if waiting_for_boundary and not _may_start_native_turn(provider, stripped):
            continue
        try:
            item = json.loads(stripped)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(item, dict):
            continue
        if waiting_for_boundary:
            if not _starts_native_turn(provider, item):
                continue
            waiting_for_boundary = False

        timestamp = _extract_timestamp(item)
        item_type = str(item.get("type") or "").strip()

        if provider == "codex" and item_type == "turn_context":
            finalized = _finalize_turn(provider, session_id, turn_index, current_turn or {}, include_trace=include_trace)
            if finalized is not None:
                yield finalized
                turn_index += 1
            current_turn = _new_turn_state(
                _resolve_payload(item).get("content") or item.get("content"),
                timestamp,
                has_turn_context=True,
            )
            continue

        if provider == "claude" and item_type == "user":
            classification = _classify_claude_user_text(item, claude_parser_state or {})
            user_text = _extract_claude_user_text(item)
            if classification == "real_user_text" and user_text:
                if current_turn is not None and claude_parser_state is not None:
                    _flush_claude_pending_text(
                        current_turn,
                        claude_parser_state,
                        as_commentary=False,
                        include_trace=include_trace,
                    )
                finalized = _finalize_turn(provider, session_id, turn_index, current_turn or {}, include_trace=include_trace)
                if finalized is not None:
                    yield finalized
                    turn_index += 1
                current_turn = _new_turn_state(user_text, timestamp)
                if claude_parser_state is not None:
                    claude_parser_state["expect_injection_after_skill"] = False
            elif classification == "skill_injection" and claude_parser_state is not None:
                claude_parser_state["expect_injection_after_skill"] = False

        if current_turn is None:
            current_turn = _new_turn_state(created_at=timestamp)

        _touch_turn(current_turn, timestamp)
        if provider == "codex":
            _consume_codex_line(item, current_turn, include_trace=include_trace)
        else:
            _consume_claude_line(
                item,
                current_turn,
                include_trace=include_trace,
                parser_state=claude_parser_state,
            )

    if provider == "claude" and current_turn is not None and claude_parser_state is not None:
        _flush_claude_pending_text(
            current_turn,
            claude_parser_state,
            as_commentary=False,
            include_trace=include_trace,
        )
    finalized = _finalize_turn(provider, session_id, turn_index, current_turn or {}, include_trace=include_trace)
    if finalized is not None:
        yield finalized


def create_stream_trace_state(provider: str) -> dict[str, Any]:
    return {
        "provider": str(provider or "").strip(),
        "buffer": "",
        "seen": set(),
        "antigravity_pending_response": [],
        "antigravity_terminal_seen": False,
        "deepseek_pending_text": [],
        "deepseek_pending_text_step": None,
        "opencode_pending_text": [],
        "opencode_step": 0,
        "claude_parser_state": _new_claude_parser_state(),
    }


def _stream_event_key(event: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(event.get("kind") or ""),
        str(event.get("raw_type") or ""),
        str(event.get("call_id") or ""),
        str(event.get("summary") or ""),
    )


def _consume_live_codex_line(item: dict[str, Any]) -> list[dict[str, Any]]:
    event_type = str(item.get("type") or "").strip()
    if event_type in {"response_item", "event_msg"}:
        payload = _resolve_payload(item)
        mcp_event = _codex_mcp_tool_event(payload, event_type=event_type)
        if mcp_event is not None:
            return [mcp_event]
        turn = _new_turn_state()
        _consume_codex_line(item, turn, include_trace=True)
        return [dict(event) for event in turn["trace"]]
    if not event_type.startswith("item."):
        return []

    payload = _resolve_payload(item)
    payload_type = str(payload.get("type") or "").strip()
    mcp_event = _codex_mcp_tool_event(payload, event_type=event_type)
    if mcp_event is not None:
        return [mcp_event]
    command_event = _codex_command_execution_event(payload, event_type=event_type)
    if command_event is not None:
        return [command_event]
    if event_type != "item.completed":
        return []
    if payload_type == "function_call":
        name = _stringify_value(payload.get("name")) or "function_call"
        raw_arguments = payload.get("arguments")
        arguments = _parse_jsonish(raw_arguments)
        return [
            _trace_event(
                "tool_call",
                raw_type="function_call",
                title=name,
                tool_name=name,
                call_id=_stringify_value(payload.get("call_id")),
                summary=_summarize_tool_payload(name, arguments),
                payload={
                    "arguments": arguments,
                    "raw_arguments": raw_arguments,
                },
            )
        ]
    if payload_type == "custom_tool_call":
        name = _stringify_value(payload.get("name")) or "custom_tool_call"
        tool_input = _parse_jsonish(payload.get("input"))
        return [
            _trace_event(
                "tool_call",
                raw_type="custom_tool_call",
                title=name,
                tool_name=name,
                call_id=_stringify_value(payload.get("call_id")),
                summary=_summarize_tool_payload(name, tool_input),
                payload=tool_input,
            )
        ]
    if payload_type == "function_call_output":
        output = payload.get("output")
        return [
            _trace_event(
                "tool_result",
                raw_type="function_call_output",
                call_id=_stringify_value(payload.get("call_id")),
                summary=_stringify_value(output) or "工具调用已返回",
                payload={"output": output},
            )
        ]
    if payload_type == "custom_tool_call_output":
        summary, normalized_output = _normalize_custom_tool_output(payload.get("output"))
        return [
            _trace_event(
                "tool_result",
                raw_type="custom_tool_call_output",
                call_id=_stringify_value(payload.get("call_id")),
                summary=summary,
                payload=normalized_output,
            )
        ]
    if payload_type in {"assistant_message", "agent_message"}:
        text = _stringify_value(payload.get("text"))
        if text:
            return [
                _trace_event(
                    "commentary",
                    raw_type=payload_type,
                    summary=text,
                )
            ]
    return []


def _consume_live_claude_line(item: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    item_type = str(item.get("type") or "").strip()
    if item_type == "stream_event":
        return []
    parser_state = state.setdefault("claude_parser_state", _new_claude_parser_state())
    if item_type == "result":
        parser_state["pending_assistant_text"] = []
        return []
    if item_type not in {"assistant", "user"}:
        return []

    turn = _new_turn_state()
    _consume_claude_line(item, turn, include_trace=True, parser_state=parser_state)
    return [dict(event) for event in turn["trace"]]


def _deepseek_text_meta_payload(item: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    payload = {
        key: state[f"deepseek_{key}"]
        for key in ("turn", "step")
        if state.get(f"deepseek_{key}") is not None
    }
    for key in ("type", "truncated"):
        if key in item:
            payload[key] = item[key]
    return payload


def _flush_deepseek_pending_text(state: dict[str, Any]) -> list[dict[str, Any]]:
    pending = state.get("deepseek_pending_text")
    state["deepseek_pending_text"] = []
    state["deepseek_pending_text_step"] = None
    if not isinstance(pending, list):
        return []
    return [event for event in pending if isinstance(event, dict)]


def _consume_live_deepseek_line(item: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    event_type = str(item.get("type") or "").strip()
    flushed_on_step_boundary: list[dict[str, Any]] = []
    if event_type == "status":
        phase = str(item.get("phase") or "")
        if phase == "turn_start":
            state["deepseek_step"] = None
            state["deepseek_pending_text"] = []
            state["deepseek_pending_text_step"] = None
        elif phase == "step_start":
            next_step = (
                item.get("turn") if type(item.get("turn")) is int else state.get("deepseek_turn"),
                item.get("step") if type(item.get("step")) is int else state.get("deepseek_step"),
            )
            pending_step = state.get("deepseek_pending_text_step")
            if pending_step is not None and pending_step != next_step:
                flushed_on_step_boundary = _flush_deepseek_pending_text(state)
        for field in ("turn", "step"):
            if type(item.get(field)) is int:
                state[f"deepseek_{field}"] = item[field]
    payload = {
        key: state[f"deepseek_{key}"]
        for key in ("turn", "step")
        if state.get(f"deepseek_{key}") is not None
    }
    payload.update(item)
    if event_type == "thinking":
        step_key = (state.get("deepseek_turn"), state.get("deepseek_step"))
        pending_step = state.get("deepseek_pending_text_step")
        flushed = _flush_deepseek_pending_text(state) if pending_step is not None and pending_step != step_key else []
        raw_text = item.get("text")
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        return flushed + ([
            _trace_event(
                "reasoning",
                raw_type="deepseek_thinking",
                summary=text,
                payload=_deepseek_text_meta_payload(item, state),
            )
        ] if text else [])
    if event_type == "text":
        # Hold step text until a tool event or a later step confirms it is
        # intermediate commentary rather than the final answer repeated in `final`.
        raw_text = item.get("text")
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        if not text:
            return []
        step_key = (state.get("deepseek_turn"), state.get("deepseek_step"))
        pending_step = state.get("deepseek_pending_text_step")
        flushed = _flush_deepseek_pending_text(state) if pending_step is not None and pending_step != step_key else []
        state["deepseek_pending_text_step"] = step_key
        pending = state.setdefault("deepseek_pending_text", [])
        if isinstance(pending, list):
            pending.append(
                _trace_event(
                    "commentary",
                    raw_type="deepseek_text",
                    summary=text,
                    payload=_deepseek_text_meta_payload(item, state),
                )
            )
        return flushed
    if event_type == "final":
        state["deepseek_pending_text"] = []
        state["deepseek_pending_text_step"] = None
        return []
    if event_type == "tool_call":
        flushed = _flush_deepseek_pending_text(state)
        name = _stringify_value(item.get("tool")) or "tool"
        return flushed + [
            _trace_event(
                "tool_call",
                raw_type="deepseek_tool_call",
                title=name,
                tool_name=name,
                call_id=_stringify_value(item.get("callId")),
                summary=_summarize_tool_payload(name, item.get("input")),
                payload=payload,
            )
        ]
    if event_type == "tool_result":
        flushed = _flush_deepseek_pending_text(state)
        return flushed + [
            _trace_event(
                "tool_result",
                raw_type="deepseek_tool_result",
                call_id=_stringify_value(item.get("callId")),
                summary=_stringify_value(item.get("result")) or "工具调用已返回",
                payload=payload,
            )
        ]
    if event_type == "error":
        return [
            _trace_event(
                "error",
                raw_type="deepseek_error",
                summary=_stringify_value(item.get("message")) or "DeepSeek Harness 执行失败",
                payload=payload,
            )
        ]
    if event_type == "status":
        if phase != "turn_end":
            return flushed_on_step_boundary
        state["deepseek_pending_text"] = []
        state["deepseek_pending_text_step"] = None
        reason = item.get("reason")
        kind = "status"
        summary = ""
        if isinstance(reason, dict):
            if reason.get("kind") == "error":
                kind, summary = "error", "DeepSeek Harness 执行失败"
            elif reason.get("kind") == "aborted":
                kind, summary = "cancelled", "DeepSeek Harness 已停止"
        if not summary:
            return []
        return [
            _trace_event(kind, raw_type=f"deepseek_{phase}", summary=summary, payload=payload)
        ]
    return []


def _flush_opencode_pending_text(state: dict[str, Any]) -> list[dict[str, Any]]:
    pending = state.get("opencode_pending_text")
    state["opencode_pending_text"] = []
    if not isinstance(pending, list):
        return []
    return [event for event in pending if isinstance(event, dict)]


def _sanitize_opencode_part_payload(item: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    part = item.get("part") if isinstance(item.get("part"), dict) else {}
    clean_part = dict(part)
    meta = clean_part.get("metadata")
    if isinstance(meta, dict) and "reasoningEncryptedContent" in meta:
        clean_meta = {k: v for k, v in meta.items() if k != "reasoningEncryptedContent"}
        clean_part["metadata"] = clean_meta
    return {
        "step": int(state.get("opencode_step") or 0),
        "type": str(item.get("type") or ""),
        "part_id": str(clean_part.get("id") or clean_part.get("partID") or ""),
        "part": clean_part,
    }


def _consume_live_opencode_line(item: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    event_type = str(item.get("type") or "").strip()
    part = item.get("part") if isinstance(item.get("part"), dict) else {}

    if event_type == "step_start":
        flushed = _flush_opencode_pending_text(state)
        state["opencode_step"] = int(state.get("opencode_step") or 0) + 1
        return flushed

    if event_type == "reasoning":
        raw_text = part.get("text") if isinstance(part.get("text"), str) else item.get("text")
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        if not text:
            return []
        return [
            _trace_event(
                "reasoning",
                raw_type="opencode_reasoning",
                summary=text,
                payload=_sanitize_opencode_part_payload(item, state),
            )
        ]

    if event_type == "text":
        raw_text = part.get("text") if isinstance(part.get("text"), str) else item.get("text")
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        if not text:
            return []
        pending = state.setdefault("opencode_pending_text", [])
        if isinstance(pending, list):
            pending.append(
                _trace_event(
                    "commentary",
                    raw_type="opencode_text",
                    summary=text,
                    payload=_sanitize_opencode_part_payload(item, state),
                )
            )
        return []

    if event_type == "tool_use":
        flushed = _flush_opencode_pending_text(state)
        step_num = int(state.get("opencode_step") or 0)
        part_id = _stringify_value(part.get("id") or part.get("partID"))
        tool_name = _stringify_value(part.get("tool") or part.get("name")) or "tool"
        call_id = _stringify_value(part.get("id") or part.get("callID") or part.get("partID"))
        tool_state = part.get("state") if isinstance(part.get("state"), dict) else {}
        tool_input = tool_state.get("input")
        status = _stringify_value(tool_state.get("status")).lower()
        title = _stringify_value(tool_state.get("title")) or tool_name

        events = flushed + [
            _trace_event(
                "tool_call",
                raw_type="opencode_tool_call",
                title=tool_name,
                tool_name=tool_name,
                call_id=call_id,
                summary=_summarize_tool_payload(tool_name, tool_input),
                payload={
                    "step": step_num,
                    "part_id": part_id,
                    "tool": tool_name,
                    "title": title,
                    "call_id": call_id,
                    "input": tool_input,
                    "status": status,
                },
            )
        ]
        if status in {"completed", "error", "failed"} or "output" in tool_state or "error" in tool_state:
            raw_out = tool_state.get("output") if "output" in tool_state else tool_state.get("error")
            events.append(
                _trace_event(
                    "tool_result",
                    raw_type="opencode_tool_result",
                    call_id=call_id,
                    summary=_stringify_value(raw_out)[:8_000] or title or "工具调用已返回",
                    payload={
                        "step": step_num,
                        "part_id": part_id,
                        "tool": tool_name,
                        "title": title,
                        "status": status,
                        "output": tool_state.get("output"),
                        "error": tool_state.get("error"),
                    },
                )
            )
        return events

    if event_type == "step_finish":
        reason = _stringify_value(part.get("reason")).lower()
        if reason in {"stop", "end_turn", "completed", "length", "max_tokens"}:
            state["opencode_pending_text"] = []
            return []
        if reason == "tool-calls":
            return _flush_opencode_pending_text(state)
        return []

    if event_type == "error":
        flushed = _flush_opencode_pending_text(state)
        step_num = int(state.get("opencode_step") or 0)
        part_id = _stringify_value(part.get("id") or part.get("partID"))
        err_obj = item.get("error")
        err_msg = ""
        if isinstance(err_obj, dict):
            err_msg = _stringify_value(err_obj.get("message") or err_obj.get("type"))
        elif isinstance(err_obj, str):
            err_msg = err_obj.strip()
        if not err_msg:
            err_msg = _stringify_value(item.get("message")) or "OpenCode 执行失败"
        return flushed + [
            _trace_event(
                "error",
                raw_type="opencode_error",
                summary=err_msg,
                payload={
                    "step": step_num,
                    "part_id": part_id,
                    "error": err_obj,
                    "message": item.get("message"),
                    "session_id": item.get("sessionID") or item.get("session_id"),
                },
            )
        ]

    return []


def _bounded_antigravity_payload(value: Any, *, limit: int = 8_000) -> Any:
    serialized = _safe_json_dumps(value)
    if len(serialized) <= limit:
        return value
    return serialized[:limit] + "…"


def _flush_antigravity_pending_response(state: dict[str, Any]) -> list[dict[str, Any]]:
    pending = state.get("antigravity_pending_response")
    if not isinstance(pending, list):
        return []
    state["antigravity_pending_response"] = []
    return [event for event in pending if isinstance(event, dict)]


def _consume_live_antigravity_line(item: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    event_type = str(item.get("event") or "").strip().lower()
    if event_type == "result":
        # The authoritative response is carried by result.response. Any
        # agent_response text seen immediately before it belongs to the final
        # answer and must not be persisted as an intermediate trace.
        state["antigravity_pending_response"] = []
        state["antigravity_terminal_seen"] = True
        return []
    if event_type != "step_update" or state.get("antigravity_terminal_seen"):
        return []
    step = item.get("step_update") if isinstance(item.get("step_update"), dict) else item
    step_type = str(step.get("step_type") or "").strip().lower()
    step_state = str(step.get("state") or "").strip().upper()
    step_index = _stringify_value(step.get("step_index"))
    if step_type == "agent_response":
        text_delta = step.get("text_delta")
        if not isinstance(text_delta, str):
            text_delta = step.get("text")
        if isinstance(text_delta, str):
            if not text_delta.strip():
                return []
            pending = state.setdefault("antigravity_pending_response", [])
            if isinstance(pending, list):
                pending.append(
                    _trace_event(
                        "commentary",
                        raw_type="antigravity_agent_response",
                        title="assistant",
                        summary=text_delta.strip(),
                        payload=_bounded_antigravity_payload({
                            "step_index": step_index,
                            "state": step_state,
                            "text_delta": text_delta,
                        }),
                    )
                )
            return []
        pending = _flush_antigravity_pending_response(state)
        if step_state == "ACTIVE":
            summary = "Antigravity 正在生成回复"
        elif step_state == "DONE":
            summary = "Antigravity 已完成一个回复步骤"
        else:
            summary = "Antigravity 回复步骤"
        return pending + [
            _trace_event(
                "process",
                raw_type="antigravity_agent_response",
                title="assistant",
                summary=summary,
                payload=_bounded_antigravity_payload(item),
            )
        ]
    pending = _flush_antigravity_pending_response(state)
    if step_type == "checkpoint":
        return pending + [
            _trace_event(
                "process",
                raw_type="antigravity_checkpoint",
                title="checkpoint",
                summary="Antigravity 已保存当前检查点",
                payload=_bounded_antigravity_payload(item),
            )
        ]
    if step_type != "tool":
        return pending
    tool_info = step.get("tool_info")
    if not isinstance(tool_info, dict):
        return pending + [
            _trace_event(
                "process",
                raw_type="step_update.tool",
                title="tool",
                summary="Antigravity 工具事件",
                payload=_bounded_antigravity_payload(item),
            )
        ]

    name = _stringify_value(tool_info.get("name") or step.get("tool_name")) or "tool"
    parameters = tool_info.get("parameters")
    normalized_parameters = _parse_jsonish(parameters)
    conversation_id = _stringify_value(step.get("conversation_id") or item.get("conversation_id"))
    step_index = _stringify_value(step.get("step_index"))
    call_id = ":".join(part for part in (conversation_id, step_index, name) if part) or name

    events: list[dict[str, Any]] = pending
    if parameters is not None or not any(key in tool_info for key in ("output", "error")):
        events.append(
            _trace_event(
                "tool_call",
                raw_type="antigravity_tool",
                title=name,
                tool_name=name,
                call_id=call_id,
                summary=_summarize_tool_payload(name, normalized_parameters)[:8_000],
                payload=_bounded_antigravity_payload({"parameters": normalized_parameters}),
            )
        )

    output = tool_info.get("output")
    error = tool_info.get("error")
    if output is not None or error is not None:
        result_value = error if error is not None else output
        events.append(
            _trace_event(
                "tool_result",
                raw_type="antigravity_tool_result",
                call_id=call_id,
                summary=_stringify_value(result_value)[:8_000] or "工具调用已返回",
                payload=_bounded_antigravity_payload({"output": output, "error": error}),
            )
        )
    return events


def consume_stream_trace_event(
    provider: str,
    item: dict[str, Any],
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if provider == "codex":
        candidate_events = _consume_live_codex_line(item)
    elif provider == "claude":
        candidate_events = _consume_live_claude_line(item, state)
    elif provider == "antigravity":
        candidate_events = _consume_live_antigravity_line(item, state)
    elif provider == "deepseek":
        candidate_events = _consume_live_deepseek_line(item, state)
    elif provider == "opencode":
        candidate_events = _consume_live_opencode_line(item, state)
    else:
        candidate_events = []

    for event in candidate_events:
        event_key = _stream_event_key(event)
        if provider == "deepseek":
            payload = event.get("payload")
            if isinstance(payload, dict):
                event_key += (str(payload.get("turn", "")), str(payload.get("step", "")))
        elif provider == "opencode":
            payload = event.get("payload")
            if isinstance(payload, dict):
                event_key += (str(payload.get("step", "")), str(payload.get("part_id", "")))
        if event_key in state["seen"]:
            continue
        state["seen"].add(event_key)
        events.append(event)
    return events


def consume_stream_trace_chunk(provider: str, chunk: str, state: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    state["buffer"] = str(state.get("buffer") or "") + str(chunk or "")
    if "\n" not in state["buffer"] and "\r" not in state["buffer"]:
        return events

    raw_lines = state["buffer"].splitlines(keepends=True)
    complete_lines: list[str] = []
    state["buffer"] = ""
    for raw_line in raw_lines:
        if raw_line.endswith("\n") or raw_line.endswith("\r"):
            complete_lines.append(raw_line)
        else:
            state["buffer"] = raw_line

    for raw_line in complete_lines:
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue

        events.extend(consume_stream_trace_event(provider, item, state))
    return events
