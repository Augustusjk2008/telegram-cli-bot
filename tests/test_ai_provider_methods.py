import json
import asyncio
from types import SimpleNamespace

import pytest

from bot.models import BotProfile, GitCommitMessageCliConfig
from bot.web.git_commit_message import parse_commit_message_reply, run_llm_commit_message
from bot.web import git_service
from bot.web.api_common import WebApiError
from bot.web.translation_config import TranslationConfig, TranslationConfigError, TranslationConfigStore
from bot.web.translation_service import TranslationService
import bot.web.chat_translation as chat_translation
import bot.web.translation_config as translation_config_module
import bot.web.translation_service as translation_service_module


class _FakeTranslationClient:
    async def post_chat_completion(self, **_kwargs):
        return {"choices": [{"message": {"content": '{"status": "translated", "translation": "你好"}'}}]}

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_background_answer_translation_reports_result_within_deadline():
    service = TranslationService(client=_FakeTranslationClient())
    config = TranslationConfig(base_url="https://example.invalid", api_key="fixture", model="fixture")
    updates = []

    async def update(state):
        updates.append(state)

    try:
        await service._run_answer("hello", config, "digest", update, asyncio.get_running_loop().time() + 5)
        assert [state["status"] for state in updates] == ["pending", "completed"]
        assert updates[-1]["text"] == "你好"
        updates.clear()
        await service._run_answer("hello", config, "digest", update, asyncio.get_running_loop().time() - 1)
        assert (updates[-1]["status"], updates[-1]["error"]) == ("failed", "timeout")
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_translation_can_use_cli_method(monkeypatch):
    observed = {}

    async def fake_run_cli_prompt(**kwargs):
        observed.update(kwargs)
        return '{"status": "translated", "translation": "你好 CLI"}', 0

    monkeypatch.setattr(translation_service_module, "run_cli_prompt", fake_run_cli_prompt)
    service = TranslationService(client=_FakeTranslationClient())
    try:
        result = await service.translate(
            "hello",
            config=TranslationConfig(method="cli", cli_type="codex", cli_path="codex"),
            direction="user",
        )
    finally:
        await service.close()

    assert result["status"] == "completed"
    assert result["text"] == "你好 CLI"
    assert observed["cli_type"] == "codex"
    assert observed["prompt_text"].endswith('Input:\n{"text": "hello"}')


def test_translation_uses_its_own_cli_settings_instead_of_the_bot_cli(monkeypatch, tmp_path):
    store = TranslationConfigStore(tmp_path / "config.json")
    store.update({
        "method": "cli",
        "cli_type": "claude",
        "cli_path": "claude-translate",
        "cli_params": {"effort": "low", "model": "none"},
    })
    monkeypatch.setattr(chat_translation, "get_translation_service", lambda: SimpleNamespace(config_store=store))
    profile = BotProfile(alias="main", cli_type="codex", cli_path="codex-bot", working_dir=str(tmp_path))

    snapshot = chat_translation.translation_snapshot(profile=profile)

    # Only the working directory follows the chatting Bot.
    assert (snapshot.cli_type, snapshot.cli_path) == ("claude", "claude-translate")
    assert snapshot.cli_working_dir == str(tmp_path)
    # "none" in the model list means the CLI's own default, not a model called none.
    assert snapshot.cli_params["claude"]["effort"] == "low"
    assert snapshot.cli_params["claude"]["model"] is None


def test_saved_translation_cli_settings_load_again_after_a_restart(tmp_path):
    path = tmp_path / "config.json"
    TranslationConfigStore(path).update({
        "method": "cli", "cli_type": "claude", "cli_path": "claude", "cli_params": {"effort": "low"},
    })

    reloaded = TranslationConfigStore(path).get_config()

    assert (reloaded.method, reloaded.cli_type, reloaded.cli_path) == ("cli", "claude", "claude")
    assert reloaded.cli_params["claude"]["effort"] == "low"


def test_enabling_cli_translation_requires_a_runnable_cli(monkeypatch, tmp_path):
    store = TranslationConfigStore(tmp_path / "config.json")
    monkeypatch.setattr(translation_config_module, "resolve_cli_executable", lambda *_args: None)

    with pytest.raises(TranslationConfigError, match="未找到 CLI 可执行文件: missing-cli"):
        store.update({"method": "cli", "cli_path": "missing-cli", "translate_user_enabled": True})

    assert store.get_config().translate_user_enabled is False
    # The CLI can still be prepared while translation is switched off.
    assert store.update({"method": "cli", "cli_path": "missing-cli"})["cli_path"] == "missing-cli"


def test_translation_settings_describe_every_cli_without_host_controlled_parameters():
    options = TranslationConfig().to_public_dict()["cli_options"]

    assert set(options) == {"codex", "codex_server", "claude", "antigravity", "deepseek", "opencode"}
    for option in options.values():
        assert not {"session_id", "stream_json", "json_output"} & set(option["schema"])
        assert set(option["schema"]) <= set(option["params"])


@pytest.mark.asyncio
async def test_git_commit_message_can_use_llm_method(monkeypatch):
    observed = {}

    class _FakeLlmClient:
        async def post_chat_completion(self, **kwargs):
            assert kwargs["body"]["model"] == "commit-model"
            observed["timeout_seconds"] = kwargs["timeout_seconds"]
            observed["response_format"] = kwargs["body"].get("response_format")
            return {"choices": [{"message": {"content": '{"type": "feat", "scope": "", "subject": "test", "body": []}'}}]}

        async def close(self):
            return None

    monkeypatch.setattr("bot.web.git_commit_message.OpenAICompatibleClient", _FakeLlmClient)
    config = TranslationConfig(
        base_url="https://example.test/v1",
        api_key="secret",
        model="commit-model",
    )
    response = await run_llm_commit_message(prompt_text="prompt", config=config, timeout_seconds=0.25)
    assert parse_commit_message_reply(response) == "feat: test"
    assert observed["response_format"] == {"type": "json_object"}
    assert observed["timeout_seconds"] == 0.25


@pytest.mark.asyncio
async def test_git_commit_llm_timeout_closes_the_client(monkeypatch):
    closed = asyncio.Event()

    class _HangingLlmClient:
        async def post_chat_completion(self, **_kwargs):
            await asyncio.sleep(60)

        async def close(self):
            closed.set()

    monkeypatch.setattr("bot.web.git_commit_message.OpenAICompatibleClient", _HangingLlmClient)
    config = TranslationConfig(base_url="https://example.test/v1", api_key="secret", model="commit-model")

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(
            run_llm_commit_message(prompt_text="prompt", config=config, timeout_seconds=60),
            timeout=0.01,
        )
    assert closed.is_set()


@pytest.mark.asyncio
async def test_git_commit_cli_timeout_terminates_the_process(monkeypatch, tmp_path):
    terminated = False

    class _Manager:
        main_profile = BotProfile(alias="main", cli_type="claude", cli_path="claude", working_dir=str(tmp_path))
        managed_profiles = {}

        def get_git_commit_cli_config(self, _alias):
            return GitCommitMessageCliConfig(
                method="cli",
                cli_type="claude",
                cli_path="claude",
                timeout_seconds=0.01,
            )

    async def hanging_communicate(*_args, **_kwargs):
        await asyncio.sleep(60)

    def terminate(_process):
        nonlocal terminated
        terminated = True

    monkeypatch.setattr(git_service, "resolve_cli_executable", lambda *_args: "claude")
    monkeypatch.setattr(git_service, "build_cli_command", lambda **_kwargs: (["claude"], False))
    monkeypatch.setattr(git_service, "_start_cli_process", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(git_service, "_communicate_process", hanging_communicate)
    monkeypatch.setattr(git_service, "_terminate_process_sync", terminate)
    monkeypatch.setattr(git_service, "close_process_streams", lambda *_args: None)

    with pytest.raises(WebApiError) as exc_info:
        await git_service._generate_git_commit_message_from_context(
            _Manager(),
            "main",
            1,
            repo_root=str(tmp_path),
            context={"status_text": " M file.txt", "diff_text": "diff", "use_staged_diff": False, "diff_truncated": False},
        )

    assert exc_info.value.status == 504
    assert exc_info.value.code == "git_commit_message_timeout"
    assert terminated is True


def test_git_commit_method_round_trips_with_legacy_cli_fields():
    config = GitCommitMessageCliConfig.from_dict({"method": "llm", "cli_type": "codex", "cli_path": "codex"})
    assert config.method == "llm"
    assert GitCommitMessageCliConfig.from_dict(config.to_dict()).method == "llm"
    assert GitCommitMessageCliConfig.from_dict(config.to_dict()).timeout_seconds == 1800


@pytest.mark.asyncio
async def test_skipping_pending_input_translation_runs_the_turn_with_the_original_text(monkeypatch):
    import threading

    started = asyncio.Event()

    class _HangingService:
        async def translate(self, *_args, **_kwargs):
            started.set()
            await asyncio.Event().wait()

    class _History:
        def __init__(self):
            self.updates = []

        def update_message_translation(self, message_id, **kwargs):
            self.updates.append((message_id, kwargs))
            return True

    monkeypatch.setattr(chat_translation, "get_translation_service", lambda: _HangingService())
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _History()
    config = TranslationConfig(
        base_url="https://example.invalid", api_key="fixture", model="fixture", translate_user_enabled=True,
    )
    prepare = asyncio.create_task(chat_translation.prepare_chat_input(
        text="//status 你好", session=session, history=history,
        turn=SimpleNamespace(user_message_id="msg_user"), config=config,
    ))
    await asyncio.wait_for(started.wait(), 5)

    assert chat_translation.skip_pending_input_translation(session, message_id="msg_other") is False
    assert chat_translation.skip_pending_input_translation(session, message_id="msg_user") is True
    execution_text, translation = await asyncio.wait_for(prepare, 5)

    assert execution_text == "/status 你好"
    assert (translation["status"], translation["error"]) == ("failed", "user_skipped")
    assert history.updates[-1] == ("msg_user", {
        "source_digest": translation["source_digest"], "translation": translation, "agent_input_text": "/status 你好",
    })
    assert not chat_translation.input_is_preparing(session)
    assert chat_translation.skip_pending_input_translation(session) is False


class _RecordingHistory:
    def __init__(self):
        self.updates = []

    def update_message_translation(self, message_id, **kwargs):
        self.updates.append((message_id, kwargs))
        return True


def _failing_translation(monkeypatch, error="timeout"):
    class _FailingService:
        async def translate(self, text, *, config, **_kwargs):
            return {
                "status": "failed", "error": error, "target_language": config.user_target_language,
                "source_digest": chat_translation._digest(text),
            }

    monkeypatch.setattr(chat_translation, "get_translation_service", lambda: _FailingService())


def _wait_config(action="wait"):
    return TranslationConfig(
        base_url="https://example.invalid", api_key="fixture", model="fixture",
        translate_user_enabled=True, user_failure_action=action,
    )


async def _prepare(session, history, *, config, ask_on_failure=True, text="//status 你好"):
    return await chat_translation.prepare_chat_input(
        text=text, session=session, history=history, turn=SimpleNamespace(user_message_id="msg_user"),
        config=config, ask_on_failure=ask_on_failure,
    )


@pytest.mark.asyncio
async def test_failed_question_translation_waits_until_the_user_sends_the_original(monkeypatch):
    import threading

    _failing_translation(monkeypatch)
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _RecordingHistory()
    _text, awaiting = await _prepare(session, history, config=_wait_config())

    assert (awaiting["error"], awaiting["awaiting_decision"]) == ("timeout", True)
    assert "agent_input_text" not in history.updates[-1][1]
    waiting = asyncio.create_task(chat_translation.wait_for_input_decision(
        text="//status 你好", session=session, history=history,
        turn=SimpleNamespace(user_message_id="msg_user"), translation=awaiting,
    ))
    for _ in range(20):
        if chat_translation.input_is_preparing(session):
            break
        await asyncio.sleep(0)
    assert not waiting.done()

    assert chat_translation.skip_pending_input_translation(session, message_id="msg_user") is True
    decision = await asyncio.wait_for(waiting, 5)

    assert not decision.retry
    assert decision.execution_text == "/status 你好"
    final = decision.translation
    assert final == {key: value for key, value in awaiting.items() if key != "awaiting_decision"}
    assert history.updates[-1][1]["translation"] == final
    assert history.updates[-1][1]["agent_input_text"] == "/status 你好"


@pytest.mark.asyncio
async def test_stopping_while_waiting_for_a_decision_cancels_the_turn(monkeypatch):
    import threading

    _failing_translation(monkeypatch)
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _RecordingHistory()
    _text, awaiting = await _prepare(session, history, config=_wait_config())
    waiting = asyncio.create_task(chat_translation.wait_for_input_decision(
        text="//status 你好", session=session, history=history,
        turn=SimpleNamespace(user_message_id="msg_user"), translation=awaiting,
    ))
    for _ in range(20):
        if chat_translation.input_is_preparing(session):
            break
        await asyncio.sleep(0)

    session.stop_requested = True
    chat_translation.cancel_input_preparation(session)
    with pytest.raises(chat_translation.ChatInputCancelled):
        await asyncio.wait_for(waiting, 5)
    assert "awaiting_decision" not in history.updates[-1][1]["translation"]
    assert history.updates[-1][1]["agent_input_text"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("action", "ask_on_failure", "error"), [
    ("send_original", True, "timeout"),
    ("wait", False, "timeout"),
    ("wait", True, "translation_skipped"),
    ("wait", True, "user_skipped"),
])
async def test_failed_question_translation_sends_the_original_without_waiting(monkeypatch, action, ask_on_failure, error):
    import threading

    _failing_translation(monkeypatch, error)
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _RecordingHistory()
    execution_text, translation = await _prepare(session, history, config=_wait_config(action), ask_on_failure=ask_on_failure)

    assert execution_text == "/status 你好"
    assert "awaiting_decision" not in translation
    assert history.updates[-1][1]["agent_input_text"] == "/status 你好"


@pytest.mark.asyncio
async def test_a_failed_question_translation_can_be_translated_again(monkeypatch):
    import threading

    _failing_translation(monkeypatch)
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _RecordingHistory()
    _text, awaiting = await _prepare(session, history, config=_wait_config())
    waiting = asyncio.create_task(chat_translation.wait_for_input_decision(
        text="//status 你好", session=session, history=history,
        turn=SimpleNamespace(user_message_id="msg_user"), translation=awaiting,
    ))
    for _ in range(20):
        if chat_translation.input_is_preparing(session):
            break
        await asyncio.sleep(0)
    updates_before = len(history.updates)

    assert chat_translation.retry_failed_input_translation(session, message_id="msg_other") is False
    assert chat_translation.retry_failed_input_translation(session, message_id="msg_user") is True
    decision = await asyncio.wait_for(waiting, 5)
    # The waiting record stays until the next translation replaces it.
    assert decision.retry and len(history.updates) == updates_before

    class _WorkingService:
        async def translate(self, text, *, config, **_kwargs):
            return {"status": "completed", "text": "/status hello", "target_language": "en",
                    "source_digest": chat_translation._digest(text)}

    monkeypatch.setattr(chat_translation, "get_translation_service", lambda: _WorkingService())
    execution_text, translation = await _prepare(session, history, config=_wait_config())
    assert (execution_text, translation["status"]) == ("/status hello", "completed")
    assert [update[1]["translation"]["status"] for update in history.updates[updates_before:]] == ["pending", "completed"]


@pytest.mark.asyncio
async def test_retry_is_only_offered_while_waiting_for_a_decision(monkeypatch):
    import threading

    started = asyncio.Event()

    class _HangingService:
        async def translate(self, *_args, **_kwargs):
            started.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(chat_translation, "get_translation_service", lambda: _HangingService())
    session = SimpleNamespace(_lock=threading.Lock(), stop_requested=False)
    history = _RecordingHistory()
    preparing = asyncio.create_task(_prepare(session, history, config=_wait_config()))
    await asyncio.wait_for(started.wait(), 5)

    assert chat_translation.retry_failed_input_translation(session, message_id="msg_user") is False
    assert chat_translation.skip_pending_input_translation(session, message_id="msg_user") is True
    execution_text, translation = await asyncio.wait_for(preparing, 5)
    # Explicit user skip already chose "send original" and must not pause for a second decision under wait policy.
    assert execution_text == "/status 你好"
    assert (translation["status"], translation["error"]) == ("failed", "user_skipped")
    assert "awaiting_decision" not in translation
    assert history.updates[-1][1]["agent_input_text"] == "/status 你好"


@pytest.mark.asyncio
async def test_cancelling_translation_service_translate_cancels_inner_request_task():
    from bot.web.translation_service import TranslationService

    request_started = asyncio.Event()
    request_cancelled = asyncio.Event()

    class _HangingClient:
        async def post_chat_completion(self, **_kwargs):
            request_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                request_cancelled.set()
                raise

        async def close(self):
            pass

    service = TranslationService(client=_HangingClient())
    config = _wait_config()
    outer = asyncio.create_task(service.translate("你好", config=config, direction="user"))
    await asyncio.wait_for(request_started.wait(), 5)
    outer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await outer
    await asyncio.wait_for(request_cancelled.wait(), 5)
    assert len(service._requests) == 0


def test_only_a_waiting_question_translation_may_become_pending_again(tmp_path):
    import hashlib
    import uuid

    from bot.web.chat_store import ChatStore

    workspace = tmp_path / f"workspace-{uuid.uuid4().hex}"
    store = ChatStore(workspace)
    turn = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="codex",
        working_dir=str(workspace), session_epoch=0, user_text="你好", native_provider="codex",
    )
    digest = hashlib.sha256("你好".encode()).hexdigest()
    failed = {"status": "failed", "error": "timeout", "target_language": "en", "source_digest": digest}
    pending = {"status": "pending", "target_language": "en", "source_digest": digest}

    assert store.update_message_translation(turn.user_message_id, source_digest=digest, translation=failed)
    assert not store.update_message_translation(turn.user_message_id, source_digest=digest, translation=pending)
    assert store.update_message_translation(
        turn.user_message_id, source_digest=digest, translation={**failed, "awaiting_decision": True},
    )
    assert store.update_message_translation(turn.user_message_id, source_digest=digest, translation=pending)


def test_a_restart_clears_a_stranded_translation_decision(tmp_path):
    import hashlib
    import sqlite3
    import uuid

    from bot.web.chat_store import ChatStore, clear_chat_store_prepare_cache

    workspace = tmp_path / f"workspace-{uuid.uuid4().hex}"
    store = ChatStore(workspace)
    turn = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, agent_id="main", cli_type="codex",
        working_dir=str(workspace), session_epoch=0, user_text="你好", native_provider="codex",
    )
    digest = hashlib.sha256("你好".encode()).hexdigest()
    assert store.update_message_translation(turn.user_message_id, source_digest=digest, translation={
        "status": "failed", "error": "timeout", "target_language": "en", "source_digest": digest,
        "awaiting_decision": True,
    })

    clear_chat_store_prepare_cache()
    restarted = ChatStore(workspace)
    restarted.get_history_delta(turn.conversation_id, revision=0, limit=5)
    with sqlite3.connect(restarted.db_path) as conn:
        stored = json.loads(conn.execute(
            "SELECT translation_json FROM messages WHERE id = ?", (turn.user_message_id,),
        ).fetchone()[0])
    assert stored == {"status": "failed", "error": "timeout", "target_language": "en", "source_digest": digest}
