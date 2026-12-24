from __future__ import annotations

import pytest

from bot.chat_identity import chat_session_user_id
from bot.cli_params import CliParamsConfig, normalize_deepseek_selection
from bot.manager import MultiBotManager
from bot.models import BotProfile, UserSession
from bot.sessions import create_web_chat_session
from bot.web import api_service
from bot.web.api_common import WebApiError, resolve_session_bot_id
from bot.web.api_service import build_cluster_cli_params_override, get_cli_params_payload
from bot.web.chat_store import ChatStore
from bot.web.chat_targets import resolve_named_chat_target


def _manager_with_deepseek(tmp_path, alias: str = "worker") -> MultiBotManager:
    manager = MultiBotManager(
        BotProfile(alias="main", working_dir=str(tmp_path)),
        str(tmp_path / "bots.json"),
    )
    manager.managed_profiles[alias] = BotProfile(
        alias=alias,
        cli_type="deepseek",
        cli_path="dsh",
        working_dir=str(tmp_path),
    )
    return manager


def _catalog(*, selected_provider: str = "official") -> dict:
    return {
        "providers": [
            {
                "id": "official",
                "label": "DeepSeek Official",
                "modelOptions": [
                    {"id": "deepseek-flash", "label": "deepseek-flash"},
                    {"id": "deepseek-v4-pro", "label": "deepseek-v4-pro"},
                ],
            },
            {
                "id": "account",
                "label": "Account Provider",
                "modelOptions": [{"id": "account-model", "label": "account-model"}],
                "reasoningEfforts": ["low", "high"],
            },
        ],
        "selectedProvider": selected_provider,
        "selectedModel": "deepseek-flash",
        "modelOptionsByProvider": {
            "official": [
                {"id": "deepseek-flash", "label": "deepseek-flash"},
                {"id": "deepseek-v4-pro", "label": "deepseek-v4-pro"},
            ],
            "account": [{"id": "account-model", "label": "account-model"}],
        },
        "reasoningEfforts": ["low", "high"],
        "status": "ready",
        "diagnostic": "credentials: api_key=should-not-leak",
    }


def test_deepseek_selection_normalization() -> None:
    config = CliParamsConfig.from_dict(
        {
            "deepseek": {
                "provider": " none ",
                "model": " custom-model ",
                "reasoning_effort": " none ",
            }
        }
    )
    assert config.deepseek["provider"] is None
    assert config.deepseek["model"] == "custom-model"
    assert config.deepseek["reasoning_effort"] is None
    assert normalize_deepseek_selection(" account ", " model ", " high ") == {
        "provider": "account",
        "model": "model",
        "reasoning_effort": "high",
    }


def test_deepseek_catalog_payload_is_provider_scoped_and_redacted(tmp_path, monkeypatch) -> None:
    manager = _manager_with_deepseek(tmp_path)
    monkeypatch.setattr(api_service, "resolve_cli_executable", lambda *_args: "dsh")
    monkeypatch.setattr(
        api_service,
        "discover_deepseek_catalog",
        lambda resolved_cli, working_dir, params: _catalog(),
    )

    payload = get_cli_params_payload(manager, "worker", "deepseek")

    assert payload["catalog_status"] == "ready"
    assert payload["selected_provider"] == "official"
    assert payload["provider_options"][0]["id"] == "official"
    # The Harness names no usual depth, and the first of a list can be the weakest.
    assert {item["default_reasoning_effort"] for item in payload["provider_options"]} == {None}
    assert payload["model_options_by_provider"] == {
        "official": ["deepseek-flash", "deepseek-v4-pro"],
        "account": ["account-model"],
    }
    assert payload["schema"]["model"]["enum"] == [
        "deepseek-flash",
        "deepseek-v4-pro",
        "none",
    ]
    assert "should-not-leak" not in repr(payload)
    assert "api_key" not in repr(payload)


@pytest.mark.asyncio
async def test_deepseek_selection_is_atomic_and_keeps_the_session(
    tmp_path,
    monkeypatch,
) -> None:
    manager = _manager_with_deepseek(tmp_path)
    profile = manager.managed_profiles["worker"]
    session = UserSession(
        bot_id=-1,
        bot_alias="worker",
        user_id=1,
        agent_id="reviewer",
        working_dir=str(tmp_path),
        deepseek_session_id="native-session",
        _persist_enabled=False,
    )
    monkeypatch.setattr("bot.sessions.get_bot_sessions", lambda alias: [session])
    monkeypatch.setattr(api_service, "resolve_cli_executable", lambda *_args: "dsh")
    monkeypatch.setattr(
        api_service,
        "discover_deepseek_catalog",
        lambda resolved_cli, working_dir, params: _catalog(),
    )

    result = await api_service.update_deepseek_selection(
        manager,
        "worker",
        1,
        provider="account",
        model=None,
        reasoning_effort="high",
        agent_id="reviewer",
    )

    assert result["params"]["provider"] == "account"
    assert result["params"]["model"] == "account-model"
    assert result["params"]["reasoning_effort"] == "high"
    assert profile.cli_params.deepseek["provider"] == "account"
    assert session.deepseek_session_id == "native-session"
    restored = MultiBotManager(
        BotProfile(alias="main", working_dir=str(tmp_path)),
        str(tmp_path / "bots.json"),
    )
    assert restored.managed_profiles["worker"].cli_params.deepseek["provider"] == "account"
    assert restored.managed_profiles["worker"].cli_params.deepseek["model"] == "account-model"

    with pytest.raises(WebApiError, match="provider"):
        await api_service.update_deepseek_selection(
            manager,
            "worker",
            1,
            provider="unknown",
            model="model",
            reasoning_effort="high",
            agent_id="reviewer",
        )
    assert profile.cli_params.deepseek["provider"] == "account"


@pytest.mark.asyncio
async def test_deepseek_selection_accepts_a_model_and_thinking_depth_typed_by_the_user(
    tmp_path,
    monkeypatch,
) -> None:
    manager = _manager_with_deepseek(tmp_path)
    profile = manager.managed_profiles["worker"]
    monkeypatch.setattr(api_service, "resolve_cli_executable", lambda *_args: "dsh")
    monkeypatch.setattr(
        api_service,
        "discover_deepseek_catalog",
        lambda resolved_cli, working_dir, params: _catalog(),
    )

    await api_service.update_deepseek_selection(
        manager,
        "worker",
        1,
        provider="official",
        model=" my-private-model ",
        reasoning_effort="ultra",
    )
    assert profile.cli_params.deepseek["model"] == "my-private-model"
    assert profile.cli_params.deepseek["reasoning_effort"] == "ultra"

    # An empty model or depth clears the choice, so the Harness uses its own default.
    await api_service.update_deepseek_selection(
        manager, "worker", 1, provider="official", model="", reasoning_effort="",
    )
    assert profile.cli_params.deepseek["model"] is None
    assert profile.cli_params.deepseek["reasoning_effort"] is None


@pytest.mark.asyncio
async def test_bot_wide_provider_selection_requires_a_deepseek_default(tmp_path):
    manager = _manager_with_deepseek(tmp_path)
    profile = manager.managed_profiles["worker"]
    profile.cli_type = "codex"
    with pytest.raises(WebApiError) as wrong_tool:
        await api_service.update_deepseek_selection(manager, "worker", 1, provider="account")
    assert wrong_tool.value.code == "invalid_cli_type"
    assert profile.cli_params.deepseek["provider"] is None


def test_deepseek_catalog_fallback_preserves_saved_provider_and_model(tmp_path, monkeypatch) -> None:
    manager = _manager_with_deepseek(tmp_path)
    manager.managed_profiles["worker"].cli_params.deepseek.update(
        {"provider": "legacy", "model": "legacy-model"}
    )
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", None)

    payload = get_cli_params_payload(manager, "worker", "deepseek")

    assert payload["catalog_status"] == "fallback"
    assert payload["selected_provider"] == "legacy"
    assert payload["selected_model"] == "legacy-model"
    assert "legacy-model" in payload["schema"]["model"]["enum"]
    assert "deepseek-flash" in payload["schema"]["model"]["enum"]
    assert payload["provider_options"] == [
        {
            "id": "legacy",
            "label": "legacy",
            "model_options": [],
            "reasoning_efforts": [],
            "default_model": None,
            "default_reasoning_effort": None,
        }
    ]


def test_deepseek_cluster_override_inherits_provider(tmp_path) -> None:
    profile = BotProfile(alias="main", cli_type="deepseek", working_dir=str(tmp_path))
    profile.cli_params.deepseek["provider"] = "account"
    profile.cluster.model_tiers["high"] = "account-model"
    profile.cluster.reasoning_efforts["high"] = "high"

    override = build_cluster_cli_params_override(profile, "high")

    assert override.get_param("deepseek", "provider") == "account"
    assert override.get_param("deepseek", "model") == "account-model"
    assert override.get_param("deepseek", "reasoning_effort") == "high"


@pytest.mark.asyncio
@pytest.mark.parametrize("recorded", [None, {"deepseek_provider": "old"}])
async def test_a_provider_change_keeps_the_thread_of_every_conversation(tmp_path, recorded):
    # Every Harness that can select a provider continues a session at another one with its history.
    # Older programs recorded the provider with the thread and started a fresh one after a change.
    manager = _manager_with_deepseek(tmp_path)
    workspace = manager.managed_profiles["worker"].working_dir
    manager.managed_profiles["worker"].cli_params.deepseek["provider"] = "old"
    bot_id, user_id = resolve_session_bot_id(manager, "worker"), chat_session_user_id()
    named = create_web_chat_session(bot_id, "worker", user_id, workspace, "Harness", selected_cli_type="deepseek")
    store = ChatStore(workspace)
    conversation = store.create_conversation(
        bot_id=bot_id, bot_alias="worker", user_id=user_id, working_dir=workspace, agent_id=named.storage_scope,
        session_epoch=0, cli_type="deepseek", native_provider="deepseek",
    )
    store.set_conversation_native_session(conversation, "native-1", recorded)

    await manager.update_deepseek_selection("worker", "new", None, None)

    target = resolve_named_chat_target(manager, "worker", user_id, named.web_session_id)
    await api_service.select_conversation(manager, "worker", user_id, conversation, target=target)
    assert target.session.deepseek_session_id == "native-1"
