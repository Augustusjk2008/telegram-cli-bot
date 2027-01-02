"""Tests for native Codex model discovery and its integration with provider/API catalogs."""

from __future__ import annotations

import json
import os
from unittest.mock import AsyncMock

import pytest

from bot.agent_providers import accounts, codex_models, launch
from bot.agent_providers.catalog import OFFICIAL
from bot.agent_providers.choices import provider_catalog
from bot.agent_providers.service import AgentProviderService
from bot.models import GitCommitMessageCliConfig
from bot.web import api_service
from bot.web.git_commit_message import build_git_commit_cli_config
from bot.web.translation_config import TranslationConfigStore
from tests.test_agent_providers import GATE, host, seed, service  # noqa: F401


def _cache_payload() -> dict:
    return {
        "models": [
            {
                "slug": "gpt-6.2-sol",
                "display_name": "GPT-6.2-Sol",
                "visibility": "list",
                "priority": 2,
                "default_reasoning_level": "low",
                "supported_reasoning_levels": [
                    {"effort": "low"},
                    {"effort": "medium"},
                    {"effort": "high"},
                    {"effort": "xhigh"},
                    {"effort": "max"},
                    {"effort": "ultra"},
                ],
                "context_window": 272_000,
                "max_context_window": 872_000,
            },
            {
                "slug": "gpt-reserve",
                "display_name": "GPT-Reserve",
                "visibility": "hide",
                "priority": 1,
                "supported_reasoning_levels": [{"effort": "medium"}],
            },
            {
                "slug": "gpt-hidden-flag",
                "hidden": True,
                "priority": 0,
            },
            {
                "slug": "gpt-6.3-astra",
                "display_name": "GPT-6.3-Astra",
                "visibility": "list",
                "priority": 1,
                "is_default": True,
                "default_reasoning_level": "medium",
                "supported_reasoning_levels": [
                    {"effort": "low"},
                    {"effort": "medium"},
                    {"effort": "high"},
                    {"effort": "xhigh"},
                    {"effort": "max"},
                    {"effort": "ultra"},
                    {"effort": "persistent"},
                ],
                "context_window": 272_000,
                "max_context_window": 1_050_000,
            },
            {
                "slug": "codex-auto-review",
                "visibility": "hide",
                "priority": 9,
            },
        ]
    }


def test_parse_models_cache_filters_hidden_sorts_and_refreshes_on_change(host):
    path = host.home / ".codex" / "models_cache.json"
    seed(host.home, {".codex/models_cache.json": json.dumps(_cache_payload())})

    models = codex_models.read_codex_models_cache()
    assert [model.id for model in models] == ["gpt-6.3-astra", "gpt-6.2-sol"]
    assert models[0].name == "GPT-6.3-Astra"
    assert models[0].context == 1_050_000
    assert models[0].is_default is True
    assert models[0].default_effort == "medium"
    assert models[0].efforts == ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")

    updated = {
        "models": [
            {"slug": "gpt-6.4-nova", "display_name": "gpt-6.4-nova", "priority": 1},
            {"slug": "gpt-6.2-sol", "visibility": "list", "priority": 2},
        ]
    }
    path.write_text(json.dumps(updated), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    refreshed = codex_models.read_codex_models_cache()
    assert [model.id for model in refreshed] == ["gpt-6.4-nova", "gpt-6.2-sol"]
    assert refreshed[0].name == ""


@pytest.mark.asyncio
async def test_parse_and_query_app_server_models_paginates_and_caches(host):
    requests = []

    class _FakeClient:
        async def request(self, method: str, params: dict):
            requests.append((method, dict(params)))
            if "cursor" not in params:
                return {
                    "data": [
                        {
                            "id": "gpt-6.2-sol",
                            "model": "gpt-6.2-sol",
                            "displayName": "GPT-6.2-Sol",
                            "hidden": False,
                            "isDefault": False,
                            "defaultReasoningEffort": "low",
                            "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "high"}],
                        },
                        {
                            "id": "internal-hidden",
                            "model": "internal-hidden",
                            "hidden": True,
                        },
                    ],
                    "nextCursor": "page-2",
                }
            return {
                "data": [
                    {
                        "id": "gpt-6.3-astra",
                        "model": "gpt-6.3-astra",
                        "displayName": "GPT-6.3-Astra",
                        "hidden": False,
                        "isDefault": True,
                        "defaultReasoningEffort": "medium",
                        "supportedReasoningEfforts": [{"reasoningEffort": "medium"}, {"reasoningEffort": "persistent"}],
                    },
                ],
                "nextCursor": None,
            }

    models = await codex_models.query_codex_server_models(_FakeClient())
    assert requests == [("model/list", {"limit": 200}), ("model/list", {"limit": 200, "cursor": "page-2"})]
    assert [model.id for model in models] == ["gpt-6.3-astra", "gpt-6.2-sol"]
    assert [model.id for model in codex_models.cached_codex_native_models()] == ["gpt-6.3-astra", "gpt-6.2-sol"]


@pytest.mark.asyncio
async def test_official_catalog_prefers_native_codex_models_and_keeps_follow_and_third_party(host, service, monkeypatch):
    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", {"codex": ["dragon-6.3a"], "codex_server": ["dragon-6.3a"]})
    seed(host.home, {
        ".codex/config.toml": '[model_providers.mine]\nbase_url = "https://mine.example/v1"\nmodel_provider = "mine"\n',
        ".codex/models_cache.json": json.dumps(_cache_payload()),
    })
    (host.home / ".codex/config.toml").write_text(
        'model_provider = "mine"\n[model_providers.mine]\nbase_url = "https://mine.example/v1"\n',
        encoding="utf-8",
    )
    await service.create({**GATE, "agents": ["codex"]})

    catalog = provider_catalog("codex", host.params.codex)
    assert catalog is not None
    assert catalog["model_options_by_provider"][OFFICIAL] == ["gpt-6.3-astra", "gpt-6.2-sol"]
    assert catalog["model_options_by_provider"]["default"] == ["dragon-6.3a"]
    assert catalog["model_options_by_provider"]["gate"] == ["glm-5.4", "kimi-k3"]
    assert catalog["_rich_model_options_by_provider"][OFFICIAL] == [
        {
            "id": "gpt-6.3-astra",
            "label": "GPT-6.3-Astra",
            "reasoning_efforts": ["persistent", "ultra", "max", "xhigh", "high", "medium", "low"],
        },
        {
            "id": "gpt-6.2-sol",
            "label": "GPT-6.2-Sol",
            "reasoning_efforts": ["ultra", "max", "xhigh", "high", "medium", "low"],
        },
    ]
    official_option = next(item for item in catalog["provider_options"] if item["id"] == OFFICIAL)
    assert official_option["default_model"] == "gpt-6.3-astra"
    assert official_option["default_reasoning_effort"] == "xhigh"


@pytest.mark.asyncio
async def test_switching_to_official_picks_native_default_model_over_stale_env_list(host, service, monkeypatch):
    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", {"codex": ["dragon-6.3a"]})
    seed(host.home, {
        ".codex/config.toml": 'model = "gpt-6.2-sol"\n',
        ".codex/models_cache.json": json.dumps(_cache_payload()),
    })
    await service.create({**GATE, "agents": ["codex"]})
    await service.set_default("codex", "gate")
    host.params.codex.update(provider="gate", model="glm-5.4", provider_chosen_for="gate")

    await host.manager.update_provider_selection("main", "codex", provider=OFFICIAL)
    launched = launch.resolve_launch("codex", host.params.codex)
    assert launched is not None
    assert launched.provider_id == OFFICIAL
    assert launched.model == "gpt-6.3-astra"
    assert host.params.codex["model"] == "gpt-6.3-astra"


@pytest.mark.parametrize("cli_type", ["codex", "codex_server"])
def test_get_cli_params_payload_without_linked_providers_uses_native_or_fallback(host, monkeypatch, cli_type):
    host.manager.main_profile.cli_type = cli_type
    host.manager.main_profile.cli_path = "codex"
    host.manager.main_profile.cli_params.set_param(cli_type, "model", None)
    monkeypatch.setattr(api_service, "CLI_MODEL_OPTIONS", {"codex": ["dragon-6.3a"], "codex_server": ["dragon-6.3a"]})
    seed(host.home, {".codex/models_cache.json": json.dumps(_cache_payload())})

    # Official default uses native models and efforts even when CLI_MODEL_OPTIONS is set.
    payload = api_service.get_cli_params_payload(host.manager, "main", cli_type)
    assert payload["schema"]["model"]["enum"] == ["gpt-6.3-astra", "gpt-6.2-sol", "none"]
    assert payload["schema"]["reasoning_effort"]["enum"] == [
        "persistent", "ultra", "max", "xhigh", "high", "medium", "low",
    ]

    # Selecting a specific model narrows reasoning efforts to that model.
    host.manager.main_profile.cli_params.set_param(cli_type, "model", "gpt-6.2-sol")
    narrowed = api_service.get_cli_params_payload(host.manager, "main", cli_type)
    assert narrowed["schema"]["reasoning_effort"]["enum"] == ["ultra", "max", "xhigh", "high", "medium", "low"]

    # Unmanaged custom model_provider keeps CLI_MODEL_OPTIONS.
    seed(host.home, {
        ".codex/config.toml": 'model_provider = "mine"\n[model_providers.mine]\nbase_url = "https://mine.example/v1"\n',
    })
    custom = api_service.get_cli_params_payload(host.manager, "main", cli_type)
    assert custom["schema"]["model"]["enum"] == ["dragon-6.3a", "none"]

    # Missing cache with explicit CLI_MODEL_OPTIONS respects CLI_MODEL_OPTIONS and does not spawn app-server.
    (host.home / ".codex/config.toml").unlink()
    (host.home / ".codex/models_cache.json").unlink()
    discover_spy = lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("should not spawn"))
    monkeypatch.setattr(api_service, "discover_codex_native_models", discover_spy)
    fallback = api_service.get_cli_params_payload(host.manager, "main", cli_type)
    assert fallback["schema"]["model"]["enum"] == ["dragon-6.3a", "none"]

    # Missing cache with empty CLI_MODEL_OPTIONS falls back to discover_codex_native_models.
    monkeypatch.setattr(api_service, "CLI_MODEL_OPTIONS", {})
    probed = (codex_models.CodexNativeModel(id="gpt-probed", name="GPT Probed", efforts=("low", "high")),)
    monkeypatch.setattr(api_service, "discover_codex_native_models", lambda *_args, **_kwargs: probed)
    host.manager.main_profile.cli_params.set_param(cli_type, "model", None)
    discovered = api_service.get_cli_params_payload(host.manager, "main", cli_type)
    assert discovered["schema"]["model"]["enum"] == ["gpt-probed", "none"]
    assert discovered["schema"]["reasoning_effort"]["enum"] == ["high", "low"]


def test_git_commit_and_translation_configs_use_codex_native_models(host, monkeypatch, tmp_path):
    monkeypatch.setattr("bot.web.git_commit_message.CLI_MODEL_OPTIONS", {"codex": ["dragon-6.3a"]})
    monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", {"codex": ["dragon-6.3a"]})
    seed(host.home, {".codex/models_cache.json": json.dumps(_cache_payload())})

    commit_cfg = build_git_commit_cli_config(
        host.manager.main_profile,
        GitCommitMessageCliConfig(cli_type="codex", cli_path="codex"),
    )
    assert commit_cfg["schema"]["model"]["enum"] == ["gpt-6.3-astra", "gpt-6.2-sol", "none"]

    translation_store = TranslationConfigStore(tmp_path / "translation.json")
    payload = translation_store.get_public_config()
    assert payload["cli_options"]["codex"]["schema"]["model"]["enum"] == ["gpt-6.3-astra", "gpt-6.2-sol", "none"]


@pytest.mark.asyncio
async def test_read_codex_warms_server_cache_and_account_change_clears_it(host, monkeypatch):
    class _Client:
        def __init__(self, fail_models: bool = False):
            self.fail_models = fail_models
            self.closed = False

        async def request(self, method: str, _params: dict):
            if method == "account/read":
                return {"account": {"type": "chatgpt", "planType": "plus"}}
            if self.fail_models:
                raise codex_models.CodexServerError("unsupported")
            return {
                "data": [{"model": "gpt-6.3-astra", "displayName": "GPT-6.3-Astra", "isDefault": True}],
                "nextCursor": None,
            }

        async def close(self):
            self.closed = True

    client = _Client()
    monkeypatch.setattr(accounts, "_open_codex", AsyncMock(return_value=client))
    status = await accounts._read_codex()
    assert status == accounts.AccountStatus(accounts.SIGNED_IN, "plus")
    assert client.closed
    assert [model.id for model in codex_models.cached_codex_native_models()] == ["gpt-6.3-astra"]

    # Account change clears caches.
    svc = AgentProviderService(host.manager)
    try:
        svc._account_changed("codex")
        assert codex_models.cached_codex_native_models() == ()

        # model/list failure does not break account status reading.
        failing_client = _Client(fail_models=True)
        monkeypatch.setattr(accounts, "_open_codex", AsyncMock(return_value=failing_client))
        status_after = await accounts._read_codex()
        assert status_after == accounts.AccountStatus(accounts.SIGNED_IN, "plus")
        assert failing_client.closed
    finally:
        await svc.aclose()
