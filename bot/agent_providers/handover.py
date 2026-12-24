"""Continue a Codex chat with another service.

A Codex thread stays with the service it was started on, and its records hold reasoning only
that service can read. So the chat gets a new thread that starts with the messages Orbit has
stored and a note of the latest steps. The old thread stays as it is.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from bot.codex_server.client import CodexServerClient, CodexServerError
from bot.platform.executables import build_executable_invocation
from bot.web.native_history_locator import locate_codex_transcript

from .catalog import DEFAULT_CONTEXT_WINDOW, OFFICIAL
from .failures import failure_of_turn
from .launch import LaunchProvider, get_adapter
from .store import ProviderError, get_provider_store


logger = logging.getLogger(__name__)

# The share of the new model's context that earlier messages may take, leaving room for the
# agent's instructions, the files it reads and its answer.
_HISTORY_SHARE = 0.35
# Cautious for mixed Chinese and English text.
_CHARACTERS_PER_TOKEN = 2
_STEPS_SHARE = 0.4
_MAX_MESSAGE = 24_000
_MAX_STEP = 1_500
_STEP_TURNS = 3
_OPENAI_ROUTE = "openai"
# Services Codex knows without an entry in its configuration.
_BUILT_IN_ROUTES = frozenset({_OPENAI_ROUTE, "ollama", "lmstudio", "amazon-bedrock"})


def thread_route(thread_id: str, codex_home: Path | None = None) -> str:
    """The service a Codex thread belongs to, by Codex's own name; empty when it is unknown."""
    located = locate_codex_transcript(thread_id, codex_home=codex_home)
    if located is None:
        return ""
    try:
        with located.path.open("rb") as handle:
            first = json.loads(handle.readline())
        payload = first.get("payload") if isinstance(first, dict) and first.get("type") == "session_meta" else None
        return str(payload.get("model_provider") or "") if isinstance(payload, dict) else ""
    except (OSError, ValueError):
        return ""


def launch_route(launch: LaunchProvider) -> str:
    return _OPENAI_ROUTE if launch.provider_id == OFFICIAL else launch.provider_id


def must_move(thread_id: str, launch: LaunchProvider | None, codex_home: Path | None = None) -> bool:
    """Whether a thread cannot continue at the service of the next launch."""
    if launch is None and not get_provider_store().snapshot().revision:
        # Nobody ever managed services here, so every thread stays as it is.
        return False
    route = thread_route(thread_id, codex_home)
    if not route:
        return False
    if launch is not None and launch.provider_id:
        return route != launch_route(launch)
    # The chat follows Codex's own configuration again, which may no longer know the service.
    adapter = get_adapter("codex")
    return route not in _BUILT_IN_ROUTES and route not in adapter.definitions(adapter.read())


def _shorten(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    head = limit * 2 // 3
    return f"{text[:head].rstrip()}\n[… {len(text) - limit} characters omitted …]\n{text[-(limit - head):].lstrip()}"


def _message(role: str, text: str) -> dict[str, Any]:
    kind = "input_text" if role == "user" else "output_text"
    return {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}


def _step_lines(steps: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = []
    for step in steps:
        summary = str(step.get("summary") or "").strip()
        kind = step.get("kind")
        if not summary or kind not in ("tool_call", "tool_result", "commentary"):
            continue
        if kind == "tool_call":
            lines.append(f"[{step.get('tool_name') or 'tool'}] {_shorten(summary, _MAX_STEP)}")
        elif kind == "tool_result":
            lines.append(f"-> {_shorten(summary, _MAX_STEP)}")
        else:
            lines.append(_shorten(summary, _MAX_STEP))
    return lines


def steps_note(turns: Sequence[Sequence[Mapping[str, Any]]], limit: int) -> str:
    """The steps of the latest turns as one text, the newest kept when they do not all fit."""
    kept: list[str] = []
    size = 0
    lines = [line for steps in turns for line in _step_lines(steps)]
    for line in reversed(lines):
        size += len(line) + 1
        if size > limit:
            break
        kept.append(line)
    if not kept:
        return ""
    omitted = "Earlier steps are omitted.\n" if len(kept) < len(lines) else ""
    body = "\n".join(reversed(kept))
    return (
        "<earlier_steps>\nThis conversation continues with another model provider. These are the latest steps you "
        f"already carried out, oldest first, with long outputs shortened. Do not repeat finished work.\n{omitted}{body}\n"
        "</earlier_steps>"
    )


def _said(message: Mapping[str, Any]) -> str:
    """What a message contributes to the conversation: not the notice of a service that ended the turn."""
    text, notice = str(message.get("content") or ""), str(message.get("error_message") or "")
    if notice and failure_of_turn(message.get("error_code"), None) is not None:
        # It stands above what the agent had said until then.
        before, _, after = re.sub(r"\A命令退出码 -?\d+\n?", "", text).partition(notice)
        return f"{before}{after}"
    return text


def history_items(
    messages: Sequence[Mapping[str, Any]], steps: Sequence[Sequence[Mapping[str, Any]]], context_window: int | None,
) -> list[dict[str, Any]]:
    """Codex history items for the stored messages of a conversation, within a size budget.

    ``messages`` are oldest first with ``role`` and ``content``, those of a failed turn also
    with its ``error_code`` and ``error_message``.
    """
    budget = int((context_window or DEFAULT_CONTEXT_WINDOW) * _HISTORY_SHARE) * _CHARACTERS_PER_TOKEN
    note = steps_note(steps, int(budget * _STEPS_SHARE))
    budget -= len(note)
    texts: list[tuple[str, str]] = []
    for message in messages:
        role = "user" if message.get("role") == "user" else "assistant"
        text = _shorten(_said(message) if role == "assistant" else str(message.get("content") or ""), _MAX_MESSAGE)
        if text:
            texts.append((role, text))
    if not texts:
        return []
    # The first request usually states the goal, so it stays even when the middle has to go.
    first, rest = texts[0], texts[1:]
    budget -= len(first[1])
    kept: list[tuple[str, str]] = []
    for role, text in reversed(rest):
        budget -= len(text)
        if budget < 0:
            break
        kept.append((role, text))
    items = [_message(*first)]
    if len(kept) < len(rest):
        items.append(_message("user", f"[{len(rest) - len(kept)} earlier messages omitted]"))
    items += [_message(role, text) for role, text in reversed(kept)]
    if note:
        items.append(_message("user", note))
    return items


async def start_thread(
    *, executable: str, env: Mapping[str, str], cwd: str, launch: LaunchProvider | None,
    items: Sequence[Mapping[str, Any]], agent_label: str = "",
) -> str:
    """Create a Codex thread at the service of ``launch`` that begins with ``items``."""
    argv = [*build_executable_invocation(executable), "app-server", "--stdio"]
    settings: dict[str, Any] = {"cwd": cwd}
    if launch is not None and launch.provider_id:
        route = launch_route(launch)
        argv += launch.args
        if not any(argument.startswith("model_provider=") for argument in launch.args):
            argv += ["-c", f'model_provider="{route}"']
        settings.update({"modelProvider": route, **({"model": launch.model} if launch.model else {})})
    try:
        client = await CodexServerClient.start(argv, cwd=cwd, env=dict(env), agent_label=agent_label)
        try:
            answer = await client.request("thread/start", settings)
            thread_id = str((answer.get("thread") or {}).get("id") or "")
            if not thread_id:
                raise CodexServerError("thread/start 没有返回会话")
            if items:
                await client.request("thread/inject_items", {"threadId": thread_id, "items": list(items)})
            return thread_id
        finally:
            await client.close()
    except CodexServerError as exc:
        logger.warning("无法让 Codex 会话换供应商继续: %s", exc)
        name = launch.name if launch is not None else "Codex"
        raise ProviderError(
            "conversation_handover_failed", f"无法让 {name} 接着这个对话：{exc.server_message or exc}", status=409,
        ) from exc


def latest_answers(messages: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The answers whose steps are worth handing over, oldest first."""
    return [message for message in messages if message.get("role") == "assistant"][-_STEP_TURNS:]
