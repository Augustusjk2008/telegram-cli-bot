"""Shared translation boundary for accepted CLI and native chat turns."""
from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from .translation_config import TranslationConfig
from .translation_failures import TranslationOrigin
from .translation_service import get_translation_service


class ChatInputCancelled(Exception):
    """The accepted turn was stopped before sending its prompt."""


USER_SKIPPED_ERROR = "user_skipped"
# Set on a failed question translation while the turn waits for the user to send the original or stop.
AWAITING_DECISION_KEY = "awaiting_decision"
# Failures that mean "nothing to translate" never wait for a decision.
_NO_DECISION_ERRORS = frozenset({"translation_skipped", "empty_source"})


class _InputStep:
    """The cancellable part of preparing a turn's input: translating it, or waiting for a decision."""

    __slots__ = ("task", "message_id", "skip_requested")

    def __init__(self, task: asyncio.Task[Any], message_id: str) -> None:
        self.task = task
        self.message_id = message_id
        self.skip_requested = False


_INPUT_TASKS: dict[int, _InputStep] = {}


def input_is_preparing(session: Any) -> bool:
    return id(session) in _INPUT_TASKS


def cancel_input_preparation(session: Any) -> None:
    entry = _INPUT_TASKS.get(id(session))
    if entry is not None:
        entry.task.cancel()


def skip_pending_input_translation(session: Any, *, message_id: str = "") -> bool:
    """Run the turn with the original text: abandon a pending translation or end the wait after a failed one."""
    entry = _INPUT_TASKS.get(id(session))
    if entry is None or entry.task.done():
        return False
    if message_id and message_id != entry.message_id:
        return False
    with session._lock:
        if session.stop_requested:
            return False
    entry.skip_requested = True
    entry.task.cancel()
    return True


def _outer_cancelled() -> bool:
    current = asyncio.current_task()
    cancelling = getattr(current, "cancelling", None)  # Python 3.11+
    return bool(cancelling and cancelling())


async def _run_input_step(session: Any, step: Any, message_id: str) -> tuple[bool, Any]:
    """Run ``step`` so the skip and stop controls can end it; returns ``(skipped, result)``.

    Raises ``ChatInputCancelled`` when the turn was stopped.
    """
    task = asyncio.create_task(step, name="chat-input-translation")
    entry = _InputStep(task, message_id)
    _INPUT_TASKS[id(session)] = entry
    try:
        return False, await task
    except asyncio.CancelledError:
        if entry.skip_requested and not session.stop_requested and not _outer_cancelled():
            return True, None
        if session.stop_requested:
            raise ChatInputCancelled() from None
        raise
    finally:
        _INPUT_TASKS.pop(id(session), None)


def check_chat_stopped(session: Any) -> None:
    with session._lock:
        if session.stop_requested:
            raise ChatInputCancelled()


def translation_snapshot(*, enabled: bool = True, profile: Any | None = None) -> TranslationConfig | None:
    if not enabled:
        return None
    config = get_translation_service().config_store.get_config()
    # Translation runs its own CLI settings rather than the Bot's. The Bot only
    # supplies the working directory, copied into the immutable turn snapshot so
    # later profile edits do not change an in-flight translation.
    return config.in_working_dir(getattr(profile, "working_dir", ""))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _execution_text(text: str) -> str:
    return "/" + text[2:] if text.startswith("//") else text


def input_translation_pending(text: str, config: TranslationConfig | None) -> dict[str, Any] | None:
    if config is None or not config.translate_user_enabled:
        return None
    return {"status": "pending", "target_language": config.user_target_language, "source_digest": _digest(text)}


def _needs_decision(translated: dict[str, Any] | None, config: TranslationConfig | None) -> bool:
    return bool(
        config is not None
        and config.user_failure_action == "wait"
        and translated is not None
        and translated.get("status") == "failed"
        and translated.get("error") not in _NO_DECISION_ERRORS
    )


async def prepare_chat_input(
    *,
    text: str,
    session: Any,
    history: Any,
    turn: Any,
    config: TranslationConfig | None,
    persist_input: bool = True,
    bot_alias: str = "",
    ask_on_failure: bool = False,
) -> tuple[str, dict[str, Any] | None]:
    """Translate the turn's input and record the result.

    With ``ask_on_failure`` a failed translation is recorded with ``awaiting_decision``
    and returned without recording the agent input; the caller then announces it and
    calls ``wait_for_input_decision``.
    """
    execution_text, translated = await translate_chat_input(
        text=text,
        session=session,
        config=config,
        history=history if persist_input else None,
        message_id=turn.user_message_id if persist_input else "",
        bot_alias=bot_alias,
    )
    if persist_input and ask_on_failure and _needs_decision(translated, config):
        awaiting = {**translated, AWAITING_DECISION_KEY: True}
        await asyncio.to_thread(
            history.update_message_translation,
            turn.user_message_id,
            source_digest=_digest(text),
            translation=awaiting,
        )
        check_chat_stopped(session)
        return execution_text, awaiting
    if persist_input:
        await asyncio.to_thread(
            history.update_message_translation,
            turn.user_message_id,
            source_digest=_digest(text),
            translation=translated,
            agent_input_text=execution_text,
        )
    check_chat_stopped(session)
    return execution_text, translated


async def wait_for_input_decision(
    *, text: str, session: Any, history: Any, turn: Any, translation: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Hold the turn after a failed question translation until the user sends the original or stops it."""
    final = {key: value for key, value in translation.items() if key != AWAITING_DECISION_KEY}
    execution_text = _execution_text(text)
    skipped = False
    try:
        skipped, _result = await _run_input_step(session, asyncio.Event().wait(), turn.user_message_id)
    finally:
        # However the wait ends, the failure reason stays on the message without the waiting mark.
        await asyncio.to_thread(
            history.update_message_translation,
            turn.user_message_id,
            source_digest=_digest(text),
            translation=final,
            agent_input_text=execution_text if skipped else None,
        )
    check_chat_stopped(session)
    return execution_text, final


async def translate_chat_input(
    *,
    text: str,
    session: Any,
    config: TranslationConfig | None,
    history: Any | None = None,
    message_id: str = "",
    bot_alias: str = "",
) -> tuple[str, dict[str, Any] | None]:
    check_chat_stopped(session)
    translated = None
    execution_text = text
    digest = _digest(text)
    if config is not None and config.translate_user_enabled:
        async def translate() -> dict[str, Any]:
            pending = input_translation_pending(text, config)
            if history is not None and message_id:
                await asyncio.to_thread(
                    history.update_message_translation,
                    message_id,
                    source_digest=digest,
                    translation=pending,
                )
            return await get_translation_service().translate(
                text, config=config, direction="user",
                origin=TranslationOrigin(bot_alias=bot_alias, message_id=message_id),
            )

        try:
            skipped, translated = await _run_input_step(session, translate(), message_id)
        except ChatInputCancelled:
            if history is not None and message_id:
                await asyncio.to_thread(
                    history.update_message_translation,
                    message_id,
                    source_digest=digest,
                    translation={
                        "status": "failed",
                        "error": "cancelled",
                        "target_language": config.user_target_language,
                        "source_digest": digest,
                    },
                )
            raise
        if skipped:
            # The user chose to send the original text; the record says why no translation exists.
            translated = {
                "status": "failed",
                "error": USER_SKIPPED_ERROR,
                "target_language": config.user_target_language,
                "source_digest": digest,
            }
        check_chat_stopped(session)
        if translated.get("status") == "completed":
            execution_text = translated["text"]
    execution_text = _execution_text(execution_text)
    check_chat_stopped(session)
    return execution_text, translated


def submit_answer_translation(
    *, history: Any, message: dict[str, Any], config: TranslationConfig | None, completion_state: str,
    bot_alias: str = "",
) -> None:
    if config is None or not config.translate_assistant_enabled or completion_state != "completed":
        return
    text = str(message.get("content") or "")
    message_id = str(message.get("id") or "")
    if not text.strip() or not message_id:
        return
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()

    async def update(translation: dict[str, Any]) -> bool:
        return await asyncio.to_thread(history.update_message_translation, message_id, source_digest=digest, translation=translation)

    if get_translation_service().submit_answer(
        text=text, config=config, message_id=message_id, update=update, bot_alias=bot_alias,
    ):
        message["translation"] = {
            "status": "pending", "target_language": config.assistant_target_language, "source_digest": digest,
        }
