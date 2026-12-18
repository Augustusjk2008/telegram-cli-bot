from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot.web import native_history_builder
from bot.web.native_history_adapter import (
    _iter_transcript_lines,
    _may_start_native_turn,
    _starts_native_turn,
    iter_native_turn_start_offsets,
)
from bot.web.native_history_builder import (
    resolve_native_trace_for_current_turn,
    resolve_native_trace_for_turn,
)


def _claude_turn(prompt: str, answer: str, call_id: str, *, padding: int = 0) -> list[dict]:
    return [
        {"type": "user", "promptSource": "sdk", "message": {"content": prompt}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": call_id, "name": "Read", "input": {}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": call_id, "content": "x" * padding}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": answer}]}},
    ]


def _claude_transcript(path: Path) -> None:
    lines = [
        *_claude_turn("repeat", "same answer", "toolu_1", padding=3000),
        {"type": "user", "message": {"content": "<task-notification>\n<task-id>t1</task-id>"}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_s", "name": "Skill", "input": {}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_s", "content": "ok"}]}},
        # Follows a Skill call, so it is part of the same turn, not a new prompt.
        {"type": "user", "message": {"content": "Base directory for this skill: /skills/demo"}},
        *_claude_turn("second", "second answer", "toolu_2", padding=5000),
        *_claude_turn("repeat", "same answer", "toolu_3", padding=2000),
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")


def _codex_transcript(path: Path) -> None:
    items = []
    for index, (prompt, answer) in enumerate((("first", "one"), ("second", "two"), ("first", "one"))):
        items.append({"type": "turn_context", "payload": {"content": prompt}})
        items.append({
            "type": "response_item",
            "item": {"type": "message", "role": "assistant", "phase": "final",
                     "content": [{"type": "output_text", "text": answer + " " + "y" * (1000 * index)}]},
        })
    path.write_text("\n".join(json.dumps(item) for item in items) + "\n", encoding="utf-8")


def _forward_turn_starts(provider: str, path: Path) -> list[int]:
    offsets: list[int] = []
    position = 0
    for raw_line in _iter_transcript_lines(path, 0):
        stripped = raw_line.strip()
        if stripped and _may_start_native_turn(provider, stripped):
            item = json.loads(stripped)
            if _starts_native_turn(provider, item):
                offsets.append(position)
        position += len(raw_line)
    return offsets


@pytest.mark.parametrize("provider,builder", [("claude", _claude_transcript), ("codex", _codex_transcript)])
@pytest.mark.parametrize("chunk_size", [7, 64, 1 << 20])
def test_backward_turn_scan_finds_the_forward_boundaries(tmp_path, provider, builder, chunk_size) -> None:
    path = tmp_path / f"{provider}.jsonl"
    builder(path)

    backward = list(iter_native_turn_start_offsets(provider, path, chunk_size=chunk_size))

    assert backward == list(reversed(_forward_turn_starts(provider, path)))
    assert len(backward) == 3


@pytest.mark.parametrize(
    "provider,builder,user_text,answer",
    [
        ("claude", _claude_transcript, "repeat", "same answer"),
        ("claude", _claude_transcript, "second", "second answer"),
        ("claude", _claude_transcript, "second", "answer the transcript never gave"),
        ("codex", _codex_transcript, "second", "two " + "y" * 1000),
        ("codex", _codex_transcript, "first", "one " + "y" * 2000),
        ("codex", _codex_transcript, "missing", ""),
    ],
)
def test_current_turn_resolution_matches_a_whole_transcript_read(
    tmp_path, monkeypatch, provider, builder, user_text, answer,
) -> None:
    path = tmp_path / f"{provider}.jsonl"
    builder(path)
    monkeypatch.setattr(
        native_history_builder,
        "_locate_native_transcript",
        lambda *_args, **_kwargs: SimpleNamespace(path=path, session_id="session-1"),
    )

    whole = resolve_native_trace_for_turn(provider, "session-1", user_text=user_text, assistant_text=answer)
    tail = resolve_native_trace_for_current_turn(provider, "session-1", user_text=user_text, assistant_text=answer)

    assert tail == whole
    if user_text == "missing":
        assert tail is None
    else:
        assert tail is not None and tail["user_text"] == user_text


def test_current_turn_resolution_reads_only_the_last_turn(tmp_path, monkeypatch) -> None:
    path = tmp_path / "claude.jsonl"
    _claude_transcript(path)
    monkeypatch.setattr(
        native_history_builder,
        "_locate_native_transcript",
        lambda *_args, **_kwargs: SimpleNamespace(path=path, session_id="session-1"),
    )
    parsed_ranges: list[tuple[int, int | None]] = []
    original = native_history_builder.iter_native_transcript_turns

    def recording(*args, **kwargs):
        parsed_ranges.append((kwargs.get("start_offset", 0), kwargs.get("end_offset")))
        return original(*args, **kwargs)

    monkeypatch.setattr(native_history_builder, "iter_native_transcript_turns", recording)

    result = resolve_native_trace_for_current_turn("claude", "session-1", user_text="repeat", assistant_text="same answer")

    last_start = next(iter_native_turn_start_offsets("claude", path))
    assert parsed_ranges == [(last_start, None)]
    assert result is not None and [event["call_id"] for event in result["trace"] if event["kind"] == "tool_call"] == ["toolu_3"]


def test_reconcile_retries_parse_again_only_after_the_transcript_changes(monkeypatch) -> None:
    from bot.web import api_service

    reconcile_calls: list[int] = []

    class Service:
        def reconcile_turn_trace(self, *_args, **_kwargs) -> bool:
            reconcile_calls.append(1)
            return False

    signatures = iter([("t.jsonl", 10, 1), ("t.jsonl", 10, 1), ("t.jsonl", 20, 2), ("t.jsonl", 20, 2)])
    monkeypatch.setattr(api_service, "native_transcript_signature", lambda *_args, **_kwargs: next(signatures))

    attempts, recovered = api_service._reconcile_native_trace_attempts(
        Service(),
        SimpleNamespace(turn_id="turn-1"),
        profile=SimpleNamespace(cli_type="claude"),
        session=SimpleNamespace(working_dir="/workspace"),
        user_text="prompt",
        assistant_text="answer",
        provider="claude",
        native_session_id="session-1",
        attempts=4,
        poll_interval_seconds=0,
    )

    assert (attempts, recovered) == (4, False)
    assert len(reconcile_calls) == 2
