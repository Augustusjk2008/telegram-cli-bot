"""Services of the local agents: what Orbit writes into their configuration, and what a launch uses."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import threading
from copy import deepcopy
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import pytest_asyncio

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

from bot.agent_providers import accounts, catalog, choices, documents, jsonc, launch
from bot.agent_providers.accounts import AccountStatus
from bot.agent_providers.choices import provider_catalog
from bot.agent_providers.documents import MISSING, CodexTomlDocument, DshPatchDocument, Edit, assign
from bot.agent_providers.launch import launch_params, resolve_launch
from bot.agent_providers.probe import ServiceOffer
from bot.agent_providers.service import AgentProviderService
from bot.agent_providers.store import (
    ProviderError, get_provider_store, set_provider_store_for_tests, write_private_text,
)
from bot.agent_providers.turns import find_turn_service
from bot.cli_params import build_cli_args_from_config, get_default_params
from bot.cluster.config import (
    ClusterTierConfig, configured_cluster_tier, normalize_bot_cluster_config, resolve_cluster_execution, with_cluster_tier,
)
from bot.deepseek_cli import resolve_dsh_runtime
from bot.manager import MultiBotManager
from bot.models import BotProfile, GitCommitMessageCliConfig
from bot.opencode_cli import apply_opencode_runtime_env
from bot.web import api_service
from bot.web.api_common import WebApiError
from bot.web.git_commit_message import build_git_commit_cli_config
from bot.web.git_service import update_git_commit_message_cli_config
from bot.web.translation_config import TranslationConfigStore


KEY = "sk-secret-0123456789"
GATE = {
    "name": "Gate",
    "endpoints": {
        "chat": "https://gate.example/v1", "responses": "https://gate.example/v1", "anthropic": "https://gate.example",
    },
    "key": KEY,
    "models": [{"id": "glm-5.4", "context": 300_000, "efforts": ["low", "high", "max"]}, {"id": "kimi-k3"}],
}
# The question of a real test, which the fixture ``host`` replaces.
ASK_AGENT = AgentProviderService._ask_agent
OTHER = {**GATE, "name": "Other", "models": ["qwen-9"], "endpoints": {
    protocol: url.replace("gate", "other") for protocol, url in GATE["endpoints"].items()
}}


def _toml(data: dict, prefix: str = "") -> str:
    """Enough of TOML for the settings in these tests."""
    tables = {name: value for name, value in data.items() if isinstance(value, dict)}
    lines = [f"{name} = {json.dumps(value)}" for name, value in data.items() if name not in tables]
    for name, value in tables.items():
        lines += [f"[{prefix}{name}]", _toml(value, f"{prefix}{name}.")]
    return "\n".join(lines) + "\n"


async def _write_toml(document: CodexTomlDocument, edits: list[Edit]) -> None:
    data = deepcopy(document.read())
    for edit in edits:
        assign(data, edit.path, edit.value)
    write_private_text(document.path, _toml(data))


def _edit_patch(_document: DshPatchDocument, text: str, edits: list[Edit]) -> dict:
    """Stands in for the Harness's YAML library; every JSON text is YAML too."""
    entries = {row["id"]: row["config"] for row in json.loads(text or "[]")}
    for edit in edits:
        assign(entries, edit.path, edit.value)
        if edit.value is MISSING and entries.get("llm-pi-ai") == {"providers": {}}:
            del entries["llm-pi-ai"]
    rows = [{"id": name, "config": config} for name, config in entries.items()]
    return {"text": json.dumps(rows, indent=2), "entries": entries}


@pytest.fixture
def host(tmp_path, monkeypatch):
    """Installed agents that are never started, with a home folder of their own."""
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    for name in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "DSH_HOME", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    monkeypatch.setattr(CodexTomlDocument, "_write", _write_toml)
    monkeypatch.setattr(DshPatchDocument, "_run", _edit_patch)
    state = SimpleNamespace(
        home=home, account=AccountStatus(accounts.SIGNED_IN, "max"), opencode_keys={}, answer=(True, ""), asked=[],
    )

    async def read_account(_agent_id):
        return state.account

    async def ask_agent(_service, agent_id, provider):
        state.asked.append((agent_id, provider.id))
        return state.answer

    monkeypatch.setattr(accounts, "read_account", read_account)
    monkeypatch.setattr("bot.agent_providers.service.opencode_own_keys", lambda: state.opencode_keys)
    monkeypatch.setattr(AgentProviderService, "_ask_agent", ask_agent)
    launch.reset_adapters_for_tests()
    set_provider_store_for_tests(None)
    storage = tmp_path / "managed_bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    state.manager = MultiBotManager(
        BotProfile(alias="main", cli_type="claude", cli_path="claude", working_dir=str(tmp_path)), str(storage),
    )
    state.params = state.manager.main_profile.cli_params
    yield state
    launch.reset_adapters_for_tests()
    set_provider_store_for_tests(None)


@pytest_asyncio.fixture
async def service(host):
    created = AgentProviderService(host.manager)
    yield created
    await created.aclose()


def seed(home: Path, files: dict[str, str]) -> dict[str, str]:
    for name, text in files.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return files


def agent_of(overview: dict, agent_id: str) -> dict:
    return next(item for item in overview["agents"] if item["id"] == agent_id)


CONFIGS = {
    "claude": {".claude/settings.json": (
        '{\n    "model": "opus",\n    "env": {"EDITOR": "vim", "ANTHROPIC_BASE_URL": "https://mine.example",'
        ' "ANTHROPIC_AUTH_TOKEN": "my-own-key-000"},\n\t"hooks": {}\n}'
    )},
    "codex": {".codex/config.toml": (
        'model = "gpt-5.5"\nmodel_reasoning_effort = "xhigh"\n[model_providers.mine]\nbase_url = "https://mine.example"\n'
    )},
    "opencode": {".config/opencode/opencode.jsonc": (
        '{\n  // how it looks\n  "theme": "nord",\n  "model": "opencode/big-pickle",\n}\n'
    )},
    "deepseek": {
        ".dsh/.env": "# mine\nMY_KEY=1\n",
        ".dsh/cordis.patch.yml": '[{"id": "agent-default-model", "config": {"provider": "mine", "model": "v4"}}]',
    },
}


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", CONFIGS)
async def test_a_service_can_be_added_made_the_default_and_removed_without_a_trace(host, service, agent_id):
    files = seed(host.home, CONFIGS[agent_id])

    created = await service.create({**GATE, "agents": [agent_id]})
    assert created["problems"] == {}
    # The user's own default stays until somebody chooses another one.
    assert agent_of(created, agent_id)["default"]["provider"] != "gate"
    chosen = await service.set_default(agent_id, "gate")
    assert agent_of(chosen, agent_id)["default"] == {"provider": "gate", "label": "", "model": "glm-5.4"}
    launch_params(agent_id, {"provider": "gate"})
    assert KEY not in json.dumps([created, chosen])
    assert KEY not in get_provider_store().path.read_text(encoding="utf-8")
    holders = [path for path in host.home.rglob("*") if path.is_file() and KEY in path.read_text(encoding="utf-8")]
    assert holders
    if os.name != "nt":
        backups = get_provider_store().root / "backups"
        private = [*holders, *(path for path in backups.rglob("*") if path.is_file())]
        assert {stat.S_IMODE(path.stat().st_mode) for path in private} == {0o600}

    await service.delete("gate")

    read = {
        # Codex writes its file itself, and this test's stand-ins keep the data but not the layout.
        "codex": tomllib.loads,
        "deepseek": lambda text: json.loads(text) if text.startswith("[") else text,
    }.get(agent_id, str)
    assert {name: read((host.home / name).read_text(encoding="utf-8")) for name in files} == {
        name: read(text) for name, text in files.items()
    }
    left = [path for folder in (host.home, get_provider_store().root) for path in folder.rglob("*") if path.is_file()]
    assert not any(KEY in path.read_text(encoding="utf-8") for path in left)


def test_the_first_copy_of_every_file_is_kept_for_good(tmp_path):
    files = [tmp_path / folder / "cordis.patch.yml" for folder in (".dsh", "headless")]
    for path in files:
        path.parent.mkdir()
    for number in range(15):
        for path in files:
            path.write_text(str(number), encoding="utf-8")
            documents.backup_file(path, tmp_path / "backups")

    kept = sorted((tmp_path / "backups").iterdir())
    for name in ("dsh", "headless"):
        copies = [path.read_text(encoding="utf-8") for path in kept if path.name.endswith(f"-{name}-cordis.patch.yml")]
        assert copies == ["0", *map(str, range(5, 15))]


@pytest.mark.asyncio
@pytest.mark.parametrize(("typed", "left"), [
    # Still about the service that goes away, so nothing of it may reach another one.
    ({"ANTHROPIC_MODEL": "kimi-k3"}, {"ANTHROPIC_BASE_URL": "https://mine.example", "ANTHROPIC_AUTH_TOKEN": "my-own-key-000"}),
    # The user's own key: the address and the model are of use only with it, so all of it stays.
    ({"ANTHROPIC_AUTH_TOKEN": "typed-by-hand", "ANTHROPIC_MODEL": "kimi-k3"}, None),
    # Another service took its place by hand.
    ({"ANTHROPIC_BASE_URL": "https://third.example", "ANTHROPIC_AUTH_TOKEN": "typed-by-hand"},
     {"ANTHROPIC_BASE_URL": "https://third.example", "ANTHROPIC_AUTH_TOKEN": "typed-by-hand"}),
    # The key from before the service was for another address.
    ({"ANTHROPIC_BASE_URL": "https://third.example"}, {"ANTHROPIC_BASE_URL": "https://third.example"}),
])
async def test_a_default_goes_as_a_whole_unless_the_user_moved_on(host, service, typed, left):
    seed(host.home, CONFIGS["claude"])
    settings = host.home / ".claude/settings.json"
    await service.create({**GATE, "agents": ["claude"]})
    await service.set_default("claude", "gate")
    data = json.loads(settings.read_text(encoding="utf-8"))
    data["env"].update(typed)
    data["theme"] = "dark"
    settings.write_text(json.dumps(data), encoding="utf-8")
    default = agent_of(await service.overview(), "claude")["default"]

    # A new key changes the service, not what the agent uses.
    renewed = await service.update("gate", {"key": "sk-renewed-000001"})
    assert agent_of(renewed, "claude")["default"] == default
    await service.delete("gate")

    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "model": "opus", "hooks": {}, "theme": "dark", "env": data["env"] if left is None else {"EDITOR": "vim", **left},
    }


def _config(host) -> dict:
    return tomllib.loads((host.home / ".codex/config.toml").read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_what_the_user_tunes_survives_a_new_key_and_goes_with_the_service(host, service):
    before = seed(host.home, CONFIGS["codex"])[".codex/config.toml"]
    await service.create({**GATE, "agents": ["codex"]})
    await service.set_default("codex", "gate")
    data = _config(host)
    # Tuned in the file, and a model that was picked in Codex itself.
    data["model_providers"]["gate"].update(name="My gate", request_max_retries=9)
    data["model"] = "kimi-k3"
    write_private_text(host.home / ".codex/config.toml", _toml(data))

    for number in range(2):
        await service.update("gate", {"key": f"sk-renewed-00000{number}"})
        entry = _config(host)["model_providers"]["gate"]
        assert (entry["name"], entry["request_max_retries"]) == ("My gate", 9)
        assert entry["experimental_bearer_token"] == f"sk-renewed-00000{number}"
        assert _config(host)["model"] == "kimi-k3"

    await service.delete("gate")
    assert _config(host) == tomllib.loads(before)


@pytest.mark.asyncio
@pytest.mark.parametrize(("typed", "left"), [
    ({"model": "kimi-k3", "model_context_window": 200_000}, {}),
    # The account's own model, which was there before.
    ({"model": "gpt-5.5", "model_context_window": 200_000}, {"model": "gpt-5.5", "model_context_window": 200_000}),
])
async def test_a_default_set_by_hand_does_not_outlive_its_service(host, service, typed, left):
    await service.create({**GATE, "agents": ["codex", "opencode"]})
    write_private_text(host.home / ".codex/config.toml", _toml({**_config(host), "model_provider": "gate", **typed}))
    opencode = host.home / ".config/opencode/opencode.json"
    data = json.loads(opencode.read_text(encoding="utf-8"))
    opencode.write_text(json.dumps({**data, "model": "gate/kimi-k3", "theme": "nord"}), encoding="utf-8")

    await service.delete("gate")

    assert _config(host) == {**left, "model_providers": {}}  # Codex itself drops the empty table.
    assert json.loads(opencode.read_text(encoding="utf-8")) == {"theme": "nord"}


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["opencode.jsonc", "providers.json"])
async def test_a_change_that_cannot_be_finished_leaves_nothing_behind(host, service, monkeypatch, broken):
    """The key file is written first; then either the configuration or Orbit's own record fails."""
    files = seed(host.home, CONFIGS["opencode"])
    await service.create({**GATE, "agents": []})

    def full(path, text, **options):
        if path.name == broken:
            raise OSError(28, "No space left on device")
        write_private_text(path, text, **options)

    for module in ("documents", "store"):
        monkeypatch.setattr(f"bot.agent_providers.{module}.write_private_text", full)
    refused = await service.set_agents("gate", ["opencode"])

    assert broken in refused["problems"]["opencode"] and "No space left" in refused["problems"]["opencode"]
    assert agent_of(refused, "opencode")["links"] == []
    written = {path.relative_to(host.home).as_posix(): path for path in host.home.rglob("*") if path.is_file()}
    assert {name: path.read_text(encoding="utf-8") for name, path in written.items()} == files


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["uninstalled", "damaged"])
async def test_a_service_can_be_removed_although_not_every_trace_can(host, service, monkeypatch, reason):
    seed(host.home, {**CONFIGS["claude"], **CONFIGS["codex"]})
    await service.create({**GATE, "agents": ["claude", "codex"]})
    await service.set_default("claude", "gate")
    host.params.codex.update(provider="gate", model="glm-5.4")
    if reason == "uninstalled":
        # Only Codex itself writes its file; the settings of Claude Code need nobody.
        monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda *_args: None)
    else:
        _lose_secret("damaged")

    left = await service.delete("gate")

    assert left["providers"] == []
    # What the user had before Gate is only in the backup then.
    agent_id, name, own = ("codex", ".codex/config.toml", {
        "ANTHROPIC_BASE_URL": "https://mine.example", "ANTHROPIC_AUTH_TOKEN": "my-own-key-000",
    }) if reason == "uninstalled" else ("claude", ".claude/settings.json", {})
    assert set(left["problems"]) == {agent_id} and str(host.home / name) in left["problems"][agent_id]
    settings = json.loads((host.home / ".claude/settings.json").read_text(encoding="utf-8"))
    assert settings == {"model": "opus", "hooks": {}, "env": {"EDITOR": "vim", **own}}
    assert host.params.codex["provider"] is None


def _lose_secret(content: str = "") -> None:
    store = get_provider_store()
    if content:
        (store.root / "secret.key").write_text(content, encoding="utf-8")
    else:
        (store.root / "secret.key").unlink()
    store._fernet_cache = None


@pytest.mark.asyncio
async def test_a_service_repaired_after_its_secret_was_lost_leaves_no_trace_either(host, service):
    """The old key and address must not pass for the user's own, and tuning is no reason to stay."""
    seed(host.home, {**CONFIGS["claude"], ".codex/config.toml": 'model = "gpt-5.5"\n'})
    await service.create({**GATE, "agents": ["claude", "codex"]})
    await service.set_default("claude", "gate")
    await service.set_default("codex", "gate")
    data = _config(host)
    data["model_providers"]["gate"]["request_max_retries"] = 9
    write_private_text(host.home / ".codex/config.toml", _toml(data))
    _lose_secret()

    repaired = await service.update("gate", {"key": "sk-renewed-000001"})

    # Said once, when it happens.
    assert set(repaired["problems"]) == {"claude", "codex"}
    assert str(get_provider_store().root / "backups" / "claude") in repaired["problems"]["claude"]
    assert [agent_of(repaired, name)["default"]["provider"] for name in ("claude", "codex")] == ["gate", "gate"]
    entry = _config(host)["model_providers"]["gate"]
    assert (entry["experimental_bearer_token"], entry["request_max_retries"]) == ("sk-renewed-000001", 9)
    assert (await service.update("gate", {"key": "sk-renewed-000002"}))["problems"] == {}

    assert (await service.delete("gate"))["problems"] == {}
    assert _config(host) == {"model_providers": {}}
    settings = json.loads((host.home / ".claude/settings.json").read_text(encoding="utf-8"))
    assert settings == {"model": "opus", "hooks": {}, "env": {"EDITOR": "vim"}}


@pytest.mark.asyncio
async def test_what_the_user_replaced_stays_although_the_secret_was_lost(host, service):
    await service.create({"preset": "deepseek", "key": KEY, "models": ["deepseek-v4-pro"], "agents": ["deepseek"]})
    await service.create({**GATE, "agents": ["claude", "codex"]})
    await service.set_default("claude", "gate")
    own = seed(host.home, {".dsh/.env": "DEEPSEEK_API_KEY=my-own-key-000\n"})[".dsh/.env"]
    codex, claude = _config(host), json.loads((host.home / ".claude/settings.json").read_text(encoding="utf-8"))
    codex["model_providers"]["gate"]["experimental_bearer_token"] = claude["env"]["ANTHROPIC_AUTH_TOKEN"] = "my-own-key-000"
    write_private_text(host.home / ".codex/config.toml", _toml(codex))
    write_private_text(host.home / ".claude/settings.json", json.dumps(claude))
    _lose_secret()

    for name in ("gate", "deepseek"):
        assert (await service.delete(name))["problems"] == {}

    assert (host.home / ".dsh/.env").read_text(encoding="utf-8") == own
    assert _config(host) == codex
    assert json.loads((host.home / ".claude/settings.json").read_text(encoding="utf-8")) == claude


@pytest.mark.asyncio
async def test_a_service_stays_with_an_agent_whose_file_cannot_be_read(host, service):
    await service.create({**GATE, "agents": ["claude", "codex"]})
    path = host.home / ".codex/config.toml"
    good = path.read_text(encoding="utf-8")
    path.write_text("model = \n", encoding="utf-8")

    refused = await service.delete("gate")

    assert set(refused["problems"]) == {"codex"}
    assert [agent["id"] for agent in refused["agents"] if agent["links"]] == ["codex"]
    path.write_text(good, encoding="utf-8")
    assert (await service.delete("gate"))["providers"] == []


@pytest.mark.asyncio
async def test_a_codex_bot_leaves_a_service_that_only_the_users_own_entry_still_names(host, service):
    seed(host.home, {".codex/config.toml": '[model_providers.gate]\nbase_url = "https://gate.example/v1"\nenv_key = "MINE"\n'})
    await service.create({**GATE, "agents": ["codex"]})
    host.params.codex.update(provider="gate", model="glm-5.4")

    await service.delete("gate")

    assert _config(host)["model_providers"]["gate"] == {"base_url": "https://gate.example/v1", "env_key": "MINE"}
    assert host.params.codex["provider"] is None
    assert resolve_launch("codex", host.params.codex) is None


def test_a_dotenv_file_gets_back_what_was_typed(tmp_path):
    document = documents.DotenvDocument(tmp_path / ".env")
    text = "KEY=old\r\nexport KEY = 'two\r\nlines' # mine\r\nEMPTY=\r\nOTHER: \"a#b\"\r\n"
    data = document.parse(text)
    assert [document.has_value(data[name]) for name in ("KEY", "EMPTY", "OTHER")] == [True, False, True]

    changed = document.change_text(text, [Edit("env", ("KEY",), "KEY=new"), Edit("env", ("MORE",), "MORE=1")])

    # The last one of a name counts.
    assert changed == "KEY=old\r\nKEY=new\r\nEMPTY=\r\nOTHER: \"a#b\"\r\nMORE=1\r\n"
    assert document.change_text(changed, [Edit("env", ("KEY",), data["KEY"]), Edit("env", ("MORE",))]) == text


@pytest.mark.asyncio
async def test_a_broken_configuration_is_reported_and_never_written(host, service):
    files = seed(host.home, {".claude/settings.json": '{"env": ', ".codex/config.toml": "model = \n"})
    await service.create({**GATE, "agents": []})

    # Claude Code only gets a file when the service becomes its default.
    linked = await service.set_agents("gate", ["claude", "codex"])

    assert set(linked["problems"]) == {"claude", "codex"}
    assert agent_of(linked, "codex")["problem"]
    assert {name: (host.home / name).read_text(encoding="utf-8") for name in files} == files


@pytest.mark.asyncio
async def test_a_signed_out_agent_uses_the_first_service_and_then_the_next_one(host, service):
    host.account = AccountStatus(accounts.SIGNED_OUT)
    first = await service.create({**GATE, "agents": ["claude", "opencode"]})
    assert [agent_of(first, name)["default"]["provider"] for name in ("claude", "opencode")] == ["gate", "gate"]
    second = await service.create({**OTHER, "agents": ["claude", "opencode"]})
    assert agent_of(second, "claude")["default"]["provider"] == "gate"

    left = await service.delete("gate")

    assert [agent_of(left, name)["default"] for name in ("claude", "opencode")] == [
        {"provider": "other", "label": "", "model": "qwen-9"},
    ] * 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("usual", "refusal", "asked"), [
    # The cheapest in the currency of the usual model; an unknown price says nothing.
    ("big", "", ["small"]),
    ("unpriced", "", ["unpriced"]),
    ("small", "Model not found", ["small"]),
    # Only the cheap one may be out of order, but a refused key counts for all.
    ("big", "Model not found", ["small", "big"]),
    ("big", "Segmentation fault", ["small", "big"]),
    ("big", "API Error: 401 Invalid API key", ["small"]),
])
async def test_a_test_asks_the_cheapest_model_first(host, service, monkeypatch, tmp_path, usual, refusal, asked):
    prices = tmp_path / "prices.csv"
    prices.write_text(
        "model,currency,input_per_million,cache_read_per_million,cache_write_per_million,output_per_million\n"
        # Agents write their long prompt to the cache, which can make a lower input price the higher one.
        "big,USD,4,0,5,20\nmiddle,USD,0.5,0,3,1\nsmall,USD,1,0,1,5\nforeign,CNY,0.1,0,0,1\n", encoding="utf-8",
    )
    monkeypatch.setattr("bot.config.MODEL_PRICES_FILE", str(prices))
    names, seen = ("big", "middle", "small", "foreign", "unpriced"), []

    async def answer(**question):
        seen.append(question["cli_params"]["claude"]["model"])
        failed = bool(refusal) and seen[-1] == "small"
        return refusal if failed else json.dumps({"type": "result", "result": "OK"}), int(failed)

    monkeypatch.setattr("bot.web.cli_prompt.run_cli_prompt_raw", answer)
    made = await service.create({**GATE, "models": list(names), "agents": ["claude"]})
    provider = replace(get_provider_store().snapshot().providers[made["provider"]], agent_models={"claude": usual})
    succeeded, _ = await ASK_AGENT(service, "claude", provider)

    assert (seen, succeeded) == (asked, not refusal or asked[-1] == "big")


@pytest.mark.asyncio
async def test_a_new_key_reaches_the_agents_and_is_tested_again(host, service):
    host.answer = (False, "API Error: 401 Invalid API key")
    created = await service.create({**GATE, "agents": ["codex", "opencode"]})
    assert created["provider"] == "gate"
    await _tests_done(service)
    states = [agent_of(await service.overview(), name)["links"][0]["health"]["state"] for name in ("codex", "opencode")]
    assert states == ["auth", "auth"]

    host.answer = (True, "")
    updated = await service.update("gate", {"key": "Bearer sk-renewed-987654"})

    assert updated["providers"][0]["key_hint"] == "7654"
    await _tests_done(service)
    assert agent_of(await service.overview(), "codex")["links"][0]["health"]["state"] == "ok"
    config = tomllib.loads((host.home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert config["model_providers"]["gate"]["experimental_bearer_token"] == "sk-renewed-987654"
    assert (host.home / ".config/opencode/orbit-keys/gate").read_text(encoding="utf-8") == "sk-renewed-987654\n"
    copies = [path for path in (get_provider_store().root / "backups").rglob("*") if path.is_file()]
    assert copies and not any(KEY in path.read_text(encoding="utf-8") for path in copies)


async def _tests_done(service: AgentProviderService) -> None:
    for task in list(service._tests.values()):
        await task


@pytest.mark.asyncio
async def test_an_id_the_user_gave_to_another_service_is_not_taken(host, service):
    seed(host.home, {".codex/config.toml": '[model_providers.gate]\nbase_url = "https://elsewhere.example/v1"\n'})

    created = await service.create({**GATE, "agents": ["codex"]})

    assert created["provider"] == "gate-2"
    config = tomllib.loads((host.home / ".codex/config.toml").read_text(encoding="utf-8"))
    assert config["model_providers"]["gate"] == {"base_url": "https://elsewhere.example/v1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("files", [
    {"opencode.json": {"settings": {"baseURL": "https://proxy.example/v1"}}, "opencode.jsonc": {"settings": {"apiKey": "mine"}}},
    {"opencode.json": {"package": "@opencode/ai/providers/amazon-bedrock"}},
    {"opencode.json": {"settings": {"baseURL": "https://openrouter.ai:8443/api/v1"}}},
])
async def test_an_entry_that_leads_elsewhere_never_gets_the_key(host, service, files):
    """OpenCode merges its two files down to single values."""
    folder = ".config/opencode"
    own = seed(host.home, {f"{folder}/{name}": json.dumps({"providers": {"openrouter": entry}}) for name, entry in files.items()})
    router = {"preset": "openrouter", "key": KEY, "models": ["openai/gpt-6.2-sol"], "agents": ["opencode"]}
    assert (await service.create(router))["provider"] == "openrouter-2"
    for name, entry in files.items():
        assert json.loads((host.home / folder / name).read_text())["providers"]["openrouter"] == entry
    await service.delete("openrouter-2")
    assert {name: (host.home / name).read_text() for name in own} == own


@pytest.mark.asyncio
async def test_an_entry_without_an_address_is_the_service_that_opencode_knows_by_that_name(host, service):
    """OpenCode's guide adds a model to OpenRouter this way, with the key kept elsewhere."""
    name = ".config/opencode/opencode.json"
    own = seed(host.home, {name: json.dumps({"providers": {"openrouter": {"models": {"mine/new": {"name": "Mine"}}}}}, indent=2)})
    router = {"preset": "openrouter", "key": KEY, "models": ["openai/gpt-6.2-sol"], "agents": ["opencode"]}
    assert (await service.create(router))["provider"] == "openrouter"
    entry = json.loads((host.home / name).read_text())["providers"]["openrouter"]
    assert list(entry["models"]) == ["mine/new", "openai/gpt-6.2-sol"] and set(entry) == {"models", "settings"}
    assert entry["settings"] == {"apiKey": "{file:./orbit-keys/openrouter}"}
    host.params.opencode.update(provider="openrouter", model="openai/gpt-6.2-sol")
    await service.delete("openrouter")
    assert (host.home / name).read_text() == own[name]
    # OpenCode offers this model without any entry, so the Bot stays.
    assert host.params.opencode["model"] == "openai/gpt-6.2-sol"


@pytest.mark.asyncio
@pytest.mark.parametrize("keys", [{"own": "登出"}, None])
async def test_an_agent_that_works_already_keeps_its_default(host, service, keys):
    """Also when OpenCode does not say whether it does."""
    host.opencode_keys = keys
    created = await service.create({**GATE, "agents": ["opencode"]})
    assert agent_of(created, "opencode")["default"]["provider"] == ""
    # OpenCode cannot know which depths the models of a service have.
    models = json.loads((host.home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))["providers"]["gate"]["models"]
    assert [item["id"] for item in models["glm-5.4"]["variants"]] == ["low", "high", "max"]
    assert "variants" not in models["kimi-k3"]
    # An answer may be as long as the model can write.
    assert models["glm-5.4"]["limit"]["output"] == 128_000


@pytest.mark.parametrize(("model", "most"), [
    ("claude-opus-5-6", 128_000), ("~anthropic/claude-opus-latest", 128_000), ("claude-opus-4.8", 128_000), ("claude-haiku-4-5-20251001", 64_000),
    ("openai/gpt-6.3-astra", 128_000), ("gpt-5-chat-latest", None), ("deepseek-v4.1-flash", 384_000), ("mystery", None),
])
def test_the_most_that_a_model_writes_is_what_its_vendor_says(model, most):
    assert catalog.most_output(model) == most


def test_an_opencode_chat_lifts_only_the_limit_that_an_earlier_link_wrote(host):
    def limit(output):
        return {"limit": {"context": 200_000, "output": output}}

    seed(host.home, {".config/opencode/opencode.json": json.dumps({"providers": {
        "gate": {"models": {"claude-opus-5-6": limit(32_000), "gpt-6.3-astra": limit(50_000), "mystery": limit(32_000), "glm-5.4": {}}},
        "other": {"models": {"mystery": limit(32_000)}},
    }})})
    env = {"OPENCODE_CONFIG_CONTENT": json.dumps({"providers": {"mine": {"name": "Mine"}}})}
    with patch("bot.opencode_cli.require_opencode_v2_executable"):
        apply_opencode_runtime_env(env, {}, resolved_cli="opencode")
    assert json.loads(env["OPENCODE_CONFIG_CONTENT"])["providers"] == {
        "gate": {"models": {"claude-opus-5-6": {"limit": {"output": 128_000}}}}, "mine": {"name": "Mine"},
    }


def test_opencode_says_which_keys_it_has_and_how_to_take_them_away(monkeypatch):
    signed_in, variable = {"type": "credential", "id": "cred_1", "label": "One"}, {"type": "env", "name": "OPENROUTER_API_KEY"}
    listed = [
        {"id": "openrouter", "connections": [signed_in, {**signed_in, "id": "cred_2"}, variable]},
        {"id": "groq", "connections": [{**variable, "name": "GROQ_API_KEY"}]},
    ]
    answers = iter([json.dumps(listed), "[]", "", "null", '[{"name": "another format"}]'])
    monkeypatch.setattr(accounts, "_run_command", lambda *_: SimpleNamespace(stdout=next(answers)))
    assert [accounts.opencode_own_keys() for _ in range(5)] == [{
        "openrouter": "运行 opencode auth logout openrouter 并移除环境变量 OPENROUTER_API_KEY", "groq": "移除环境变量 GROQ_API_KEY",
    }, {}, None, None, None]


@pytest.mark.asyncio
async def test_a_key_that_opencode_has_itself_does_not_go_to_a_service_of_that_name(host, service):
    """OpenCode prefers its own key to the one that Orbit writes."""
    host.opencode_keys = {"gate": "运行 opencode auth logout gate", "openrouter": "移除环境变量 OPENROUTER_API_KEY"}
    # An agent also knows the last two by itself.
    for name, route in (("Gate", "gate-2"), ("Other", "other"), ("OpenRouter", "openrouter-2"), ("DeepSeek", "deepseek-2")):
        made = await service.create({**GATE, "name": name, "agents": ["opencode"]})
        assert (made["provider"], made["problems"]) == (route, {})
    # A service that both know is the same one, so there the user decides about the key.
    made = await service.create({"preset": "openrouter", "key": KEY, "models": ["vendor/one"], "agents": ["opencode", "claude"]})
    notice = "仍使用它自己的密钥，移除环境变量 OPENROUTER_API_KEY 后改用这里的"
    assert (made["provider"], made["problems"]) == ("openrouter", {"opencode": notice})
    host.opencode_keys = {}
    assert (await service.update("openrouter", {"key": "sk-another-0123456"}))["problems"] == {}


_OWN_ENTRY = {"package": "@opencode/ai/providers/openai-compatible", "settings": {"baseURL": "https://own.example/v1"}}


@pytest.mark.asyncio
@pytest.mark.parametrize(("agent_id", "own", "way_out"), [
    ("opencode", {}, "运行 opencode auth logout gate 后再接入"),
    ("opencode", {".config/opencode/opencode.json": json.dumps({"providers": {"gate": _OWN_ENTRY}})}, "移除后再接入"),
    ("codex", {".codex/config.toml": '[model_providers.gate]\nbase_url = "https://own.example/v1"\n'}, "移除后再接入"),
    ("deepseek", {".dsh/cordis.patch.yml": json.dumps([
        {"id": "llm-pi-ai", "config": {"providers": {"gate": {"baseURL": "https://own.example/v1"}}}},
    ])}, "移除后再接入"),
])
async def test_a_name_that_was_taken_since_the_service_was_added_is_left_alone(host, service, agent_id, own, way_out):
    await service.create({**GATE, "agents": ["claude"]})
    host.asked.clear()
    seed(host.home, own)
    if not own:
        host.opencode_keys = {"gate": "运行 opencode auth logout gate"}
    changed = await service.set_agents("gate", ["claude", agent_id])
    assert set(changed["problems"]) == {agent_id} and way_out in changed["problems"][agent_id]
    assert {name: (host.home / name).read_text(encoding="utf-8") for name in own} == own
    assert (host.asked, service.store.snapshot().is_linked(agent_id, "gate")) == ([], False)
    # Once it is free the service comes in, and later it stays whatever has its name.
    host.opencode_keys = {}
    for name in own:
        (host.home / name).unlink()
    assert (await service.set_agents("gate", ["claude", agent_id]))["problems"] == {}
    moved = {protocol: url.replace("gate.", "moved.") for protocol, url in GATE["endpoints"].items()}
    assert (await service.update("gate", {"endpoints": moved, "key": KEY}))["problems"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(("own", "gate", "works"), [
    ({"providers": {"mine": {**_OWN_ENTRY, "models": {"first": {}}}}}, "gate", True),
    ({"providers": {"anthropic": {"settings": {"apiKey": "my-own-key-000"}}}}, "gate", True),
    # The format before OpenCode 2, which an entry of the same name in the new one would hide.
    ({"provider": {"gate": {
        "npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://gate.example/v1"}, "models": {"first": {}},
    }}}, "gate-2", True),
    # Only OpenCode knows which services it can use like this.
    ({"providers": {"mine": _OWN_ENTRY}}, "gate", True),
    ({"provider": {"anthropic": {"npm": "@ai-sdk/anthropic", "options": {"apiKey": "my-own-key-000"}}}}, "gate", True),
    # The key for this one is nowhere.
    ({"providers": {"openrouter": {"models": {"mine/new": {}}}}}, "gate", False),
])
async def test_an_opencode_with_a_service_in_its_settings_keeps_its_default(host, service, own, gate, works):
    """OpenCode's own list of accounts leaves such a service out."""
    name = ".config/opencode/opencode.json"
    files = seed(host.home, {name: json.dumps(own, indent=2)})
    created = await service.create({**GATE, "agents": ["opencode"]})
    assert created["provider"] == gate
    data = json.loads((host.home / name).read_text(encoding="utf-8"))
    assert {**data.get("provider", {}), **data["providers"]}.items() >= next(iter(own.values())).items()
    assert agent_of(created, "opencode")["default"]["provider"] == ("" if works else gate)

    await service.create({**OTHER, "agents": ["opencode"]})
    await service.set_default("opencode", gate)
    # Nor does another service of Orbit's take the place of one that goes.
    assert agent_of(await service.delete(gate), "opencode")["default"]["provider"] == ("" if works else "other")
    await service.delete("other")
    assert (host.home / name).read_text(encoding="utf-8") == files[name]


ANTHROPIC = {"preset": "anthropic-api", "key": KEY, "models": ["claude-opus-5-6"]}


@pytest.mark.asyncio
@pytest.mark.parametrize(("provider", "own"), [
    (ANTHROPIC, {"apiKeyHelper": "print-my-key"}),
    (ANTHROPIC, {"env": {"ANTHROPIC_API_KEY": "my-own-key-000"}}),
    (GATE, {"env": {"ANTHROPIC_BASE_URL": "https://gate.example", "ANTHROPIC_AUTH_TOKEN": "my-own-key-000"}}),
])
async def test_the_users_own_key_is_not_replaced_by_another_one_for_the_same_service(host, service, provider, own):
    host.account = AccountStatus(accounts.SIGNED_OUT)
    files = seed(host.home, {".claude/settings.json": json.dumps(own)})
    created = await service.create({**provider, "agents": ["claude"]})
    assert agent_of(created, "claude")["default"]["provider"] == ""
    assert (host.home / ".claude/settings.json").read_text(encoding="utf-8") == files[".claude/settings.json"]


@pytest.mark.asyncio
async def test_a_service_that_was_set_up_by_hand_is_taken_over_with_its_model(host, service):
    own = {"env": {"ANTHROPIC_BASE_URL": "https://gate.example/", "ANTHROPIC_AUTH_TOKEN": KEY, "ANTHROPIC_MODEL": "kimi-k3"}}
    files = seed(host.home, {".claude/settings.json": json.dumps(own)})
    path = host.home / ".claude/settings.json"
    created = agent_of(await service.create({**GATE, "agents": ["claude"]}), "claude")
    assert created["default"] == {"provider": "gate", "label": "", "model": "kimi-k3"}

    # A new key and address reach it.
    moved = await service.update("gate", {"key": "sk-renewed-000001", "endpoints": {"anthropic": "https://new.example"}})

    assert agent_of(moved, "claude")["default"] == created["default"]
    env = json.loads(path.read_text(encoding="utf-8"))["env"]
    assert (env["ANTHROPIC_BASE_URL"], env["ANTHROPIC_AUTH_TOKEN"]) == ("https://new.example", "sk-renewed-000001")
    await service.delete("gate")
    assert path.read_text(encoding="utf-8") == files[".claude/settings.json"]


@pytest.mark.asyncio
async def test_two_accounts_at_one_address_stay_apart(host, service):
    path = host.home / ".claude/settings.json"
    second = "sk-second-0123456789"
    await service.create({**GATE, "agents": ["claude"]})
    await service.create({**GATE, "name": "Second", "key": second, "agents": ["claude"]})

    def used():
        env = _settings_env(resolve_launch("claude", {}).args)
        return env["ANTHROPIC_AUTH_TOKEN"], env["ANTHROPIC_MODEL"]

    chosen = agent_of(await service.set_default("claude", "second"), "claude")
    assert (chosen["default"]["provider"], used()) == ("second", (second, "glm-5.4"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["env"]["ANTHROPIC_MODEL"] = "kimi-k3"
    path.write_text(json.dumps(data), encoding="utf-8")
    renewed = agent_of(await service.update("second", {"key": "sk-renewed-000001"}), "claude")
    assert renewed["default"] == {"provider": "second", "label": "", "model": "kimi-k3"}
    assert used()[0] == "sk-renewed-000001"

    # By hand to the first account: nothing of either may stay when both are gone.
    data = json.loads(path.read_text(encoding="utf-8"))
    data["env"]["ANTHROPIC_AUTH_TOKEN"] = KEY
    path.write_text(json.dumps(data), encoding="utf-8")
    assert (agent_of(await service.overview(), "claude")["default"]["provider"], used()[0]) == ("gate", KEY)
    await service.set_default("claude", "gate")
    await service.delete("second")
    await service.delete("gate")
    assert json.loads(path.read_text(encoding="utf-8")) == {}


@pytest.mark.asyncio
async def test_a_new_key_reaches_the_default_although_another_service_has_the_old_one(host, service):
    await service.create({**GATE, "agents": ["claude"]})
    await service.create({**GATE, "name": "Twin", "agents": ["claude"]})
    await service.set_default("claude", "twin")

    renewed = await service.update("twin", {"key": "sk-renewed-000001"})

    assert agent_of(renewed, "claude")["default"]["provider"] == "twin"
    env = json.loads((host.home / ".claude/settings.json").read_text(encoding="utf-8"))["env"]
    assert env["ANTHROPIC_AUTH_TOKEN"] == "sk-renewed-000001"


def _opencode_entry(package: str, address: str) -> dict:
    return {"providers": {"gate": {"name": "Own", "package": f"@opencode/ai/providers/{package}", "settings": {"baseURL": address}}}}


def _harness_entry(api: str, address: str) -> dict:
    return {"llm-pi-ai": {"providers": {"gate": {"displayName": "Own", "api": api, "baseURL": address}}}}


@pytest.mark.asyncio
@pytest.mark.parametrize(("agent_id", "name", "own", "address"), [
    ("codex", ".codex/config.toml", {"model_providers": {"gate": {"name": "Own", "base_url": "https://gate.example/codex/v1"}}},
     lambda data: data["model_providers"]["gate"]["base_url"]),
    *(("opencode", ".config/opencode/opencode.json", _opencode_entry(package, address),
       lambda data: data["providers"]["gate"]["settings"]["baseURL"]) for package, address in (
        ("openai-compatible", "https://gate.example/openai/v1"), ("anthropic-compatible", "https://gate.example/claude/v1"),
        ("openai-compatible-responses", "https://gate.example/codex/v1"),
    )),
    *(("deepseek", ".dsh/cordis.patch.yml", _harness_entry(api, address),
       lambda data: data["llm-pi-ai"]["providers"]["gate"]["baseURL"]) for api, address in (
        ("openai-completions", "https://gate.example/openai/v1"), ("anthropic-messages", "https://gate.example/claude"),
    )),
])
async def test_a_service_that_moves_takes_the_users_own_entry_along(host, service, agent_id, name, own, address):
    """The new key was entered for the new address and must not reach the old one."""
    path, rows = host.home / name, agent_id == "deepseek"
    text = _toml(own) if agent_id == "codex" else json.dumps([{"id": key, "config": value} for key, value in own.items()] if rows else own)
    seed(host.home, {name: text})

    def used():
        content = path.read_text(encoding="utf-8")
        data = tomllib.loads(content) if agent_id == "codex" else json.loads(content)
        return address({row["id"]: row["config"] for row in data} if rows else data)

    here = {"chat": "https://gate.example/openai/v1", "responses": "https://gate.example/codex/v1", "anthropic": "https://gate.example/claude"}
    moved = {protocol: url.replace("gate.", "new.") for protocol, url in here.items()}
    before, after = used(), used().replace("gate.", "new.")
    await service.create({**GATE, "endpoints": here, "agents": [agent_id]})
    # An entry of the Harness without a list offers all that it knows there, and one would hide that.
    assert agent_id != "deepseek" or '"models"' not in path.read_text(encoding="utf-8")
    await service.update("gate", {"key": "sk-second-00001"})
    assert used() == before
    await service.update("gate", {"key": "sk-third-000001", "endpoints": moved})
    assert used() == after
    await service.delete("gate")
    assert used() == before

    await service.create({**GATE, "endpoints": here, "agents": [agent_id]})
    await service.update("gate", {"key": "sk-third-000001", "endpoints": moved})
    # Without its secret Orbit takes back what it wrote and no longer knows the earlier address.
    _lose_secret()
    await service.update("gate", {"key": "sk-fourth-00001"})
    assert used() == after


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", ["opencode", "deepseek"])
async def test_the_users_own_entry_keeps_its_models_and_gets_the_ones_it_lacks(host, service, agent_id):
    """A default that the entry does not know would stop every chat that chose nothing."""
    address, depths = "https://gate.example/v1", ["off", "high"]
    if agent_id == "opencode":
        name, own = ".config/opencode/opencode.json", _opencode_entry("openai-compatible", address)
        models = {"glm-5.4": {"variants": [{"id": depth} for depth in depths]}, "plain": {}}
        own["providers"]["gate"]["models"] = models
    else:
        name, own = ".dsh/cordis.patch.yml", _harness_entry("openai-completions", address)
        models = [{"id": "glm-5.4", "reasoningEfforts": dict.fromkeys(depths, "x")}, {"id": "plain"}]
        own["llm-pi-ai"]["providers"]["gate"]["models"] = models
        own["agent-default-model"] = {"provider": "mine", "model": "v4", "reasoningEffort": "max"}
        own = [{"id": key, "config": value} for key, value in own.items()]
    seed(host.home, {name: json.dumps(own)})

    def written():
        data = json.loads((host.home / name).read_text(encoding="utf-8"))
        rows = {row["id"]: row["config"] for row in data} if agent_id == "deepseek" else data
        return rows, rows["providers" if agent_id == "opencode" else "llm-pi-ai"]

    offered = [*GATE["models"], {"id": "deep", "efforts": ["low", "max"]}]
    gate = {**GATE, "models": offered, "agents": [agent_id], "agent_models": {agent_id: "glm-5.4"}}
    params, profile = getattr(host.params, agent_id), host.manager.main_profile
    for model, stays in (("deep", False), ("glm-5.4", True), ("plain", True)):
        await service.create(gate)
        await service.set_default(agent_id, "gate")
        rows, services = written()
        if agent_id == "opencode":
            now = services["gate"]["models"]
            assert {key: now[key] for key in models} == models
            assert [item["id"] for item in now["deep"]["variants"]] == ["low", "max"]
            assert now["deep"]["package"] == own["providers"]["gate"]["package"]
        else:
            now = services["providers"]["gate"]["models"]
            assert now[:2] == models and now[-1]["reasoningEfforts"] == {"low": "low", "max": "max"}
            # The depth of the earlier default goes, because the user's own row does not have it.
            assert rows["agent-default-model"] == {"provider": "gate", "model": "glm-5.4"}
        assert len(now) == 4
        # What the entry says about a model counts, and not what Orbit would write.
        for depth, kept in (("high", "high"), ("max", None)):
            params.update(provider="gate", model="deep", reasoning_effort=depth)
            await host.manager.set_bot_cli_param("main", agent_id, "model", "glm-5.4")
            assert params["reasoning_effort"] == kept

        # Without the service its models go too, and whoever used one of them follows the default again.
        params.update(provider="gate", model=model)
        for tier, name_in_tier in (("low", "deep"), ("medium", "glm-5.4")):
            selection = ClusterTierConfig(cli_type=agent_id, provider="gate", model=name_in_tier)
            profile.cluster = with_cluster_tier(profile.cluster, tier, selection)
        profile.cluster = with_cluster_tier(profile.cluster, "high", ClusterTierConfig(cli_type=agent_id, model="plain"))
        await service.delete("gate")
        assert json.loads((host.home / name).read_text(encoding="utf-8")) == own
        assert (params["provider"], params["model"]) == (("gate", model) if stays else (None, None))
        assert [configured_cluster_tier(profile.cluster, tier).model for tier in ("low", "medium")] == ["", "glm-5.4"]
        # Its Bot led it to the service, and there its model still is.
        alone = configured_cluster_tier(profile.cluster, "high")
        assert (alone.provider, alone.model) == ("" if stays else "gate", "plain")


@pytest.mark.asyncio
@pytest.mark.parametrize("follows", [True, False], ids=["a Bot on the default", "a Bot with a choice"])
@pytest.mark.parametrize(("agent_id", "route", "own"), [
    ("opencode", "gate", []), ("opencode", "gate", ["mine", "second"]), ("deepseek", "openrouter", ["mine", "second"]),
])
async def test_nobody_stays_on_a_model_that_a_service_lost(host, service, agent_id, route, own, follows):
    """Every turn would fail: in a Bot's chats, in its cluster and in the agent itself."""
    if agent_id == "opencode":
        name, entry, body = ".config/opencode/opencode.json", _opencode_entry("openai-compatible", "https://gate.example/v1"), GATE
        entry["providers"][route].update({"models": {model: {} for model in own}} if own else {})
    else:
        name, body = ".dsh/cordis.patch.yml", {"preset": route, "key": KEY, "models": GATE["models"]}
        config = {"api": "openai-completions", "baseURL": "https://openrouter.ai/api/v1", "models": [{"id": model} for model in own]}
        entry = [{"id": "llm-pi-ai", "config": {"providers": {route: config}}}]
    path, params, profile = host.home / name, getattr(host.params, agent_id), host.manager.main_profile
    seed(host.home, {name: json.dumps(entry)})

    def default(model=None):
        """What the agent's own configuration names, after somebody picked ``model`` in the agent itself."""
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = {row["id"]: row["config"] for row in data} if agent_id == "deepseek" else data
        if model is not None:
            rows.update({"model": f"{route}/{model}"} if agent_id == "opencode" else {"agent-default-model": {"provider": route, "model": model}})
            path.write_text(json.dumps([{"id": key, "config": value} for key, value in rows.items()] if rows is not data else data))
        picked = rows.get("agent-default-model") or {}
        return rows.get("model") if agent_id == "opencode" else picked and f"{picked['provider']}/{picked['model']}" or None

    if not follows:
        # Then the default is the user's own from the start, and not Orbit's for an agent that could not work yet.
        host.opencode_keys = {"own": "登出"}
        default(*own[:1])
    at_first = default()
    await service.create({**body, "agents": [agent_id]})
    if follows and agent_id == "opencode":
        # It can work with the user's own entry already, so somebody has to choose.
        assert default() is None
        await service.set_default(agent_id, route)
    assert default() == (f"{route}/glm-5.4" if follows else at_first)
    default("kimi-k3")
    if not follows:
        params.update(provider=route, model="kimi-k3", reasoning_effort="xhigh")
    tiers = {
        "low": {"provider": route, "model": "kimi-k3", "reasoning_effort": "max"}, "medium": {"model": "kimi-k3"},
        "high": {"model": f"{route}/kimi-k3#max"} if agent_id == "opencode" else {},
        "professional": {"provider": route, "model": "glm-5.4"},
    }
    for tier, settings in tiers.items():
        profile.cluster = with_cluster_tier(profile.cluster, tier, ClusterTierConfig(cli_type=agent_id, **settings))

    await service.update(route, {"models": GATE["models"][:1]})

    # The usual model of the service takes its place, with the depth where that surely has it.
    usual, anew = {"provider": route, "model": "glm-5.4"}, {"model_efforts": {route: ()}}
    assert default() == f"{route}/glm-5.4"
    assert (params["provider"], params["model"], params["reasoning_effort"]) == ((None, None, None) if follows else (route, "glm-5.4", None))
    assert {tier: configured_cluster_tier(profile.cluster, tier) for tier in tiers} == {
        tier: ClusterTierConfig(cli_type=agent_id, **settings) for tier, settings in {
            "low": {**usual, **anew, "reasoning_effort": "max"}, "medium": {"model": "glm-5.4", **anew},
            "high": {**usual, **anew, "reasoning_effort": "max"} if agent_id == "opencode" else {}, "professional": usual,
        }.items()
    }

    await service.delete(route)

    # The user's own entry stays, and without a model of its own there is nothing to use at the service.
    assert default() == at_first == (None if follows or not own else f"{route}/mine")
    assert (params["provider"], params["model"]) == (None, None)
    assert {configured_cluster_tier(profile.cluster, tier) == ClusterTierConfig(cli_type=agent_id) for tier in tiers} == {True}
    if own:
        # One of the user's own models is there before, during and after the link.
        default("second")
        await service.create({**body, "agents": [agent_id]})
        await service.delete(route)
        assert default() == f"{route}/second"


@pytest.mark.asyncio
@pytest.mark.parametrize(("agent_id", "route", "offer"), [
    ("opencode", "gate", GATE), ("deepseek", "openrouter", {"preset": "openrouter", "key": KEY}),
])
async def test_the_bots_depth_goes_along_only_to_a_tier_model_that_somebody_picked(host, service, agent_id, route, offer):
    """Nobody chose the model that replaces a lost one, and these agents refuse a depth that it lacks."""
    profile, models = host.manager.main_profile, ["unknown", *GATE["models"]]
    await service.create({**offer, "models": models, "agents": [agent_id]})
    getattr(host.params, agent_id).update(provider=route, model="glm-5.4", reasoning_effort="max")
    for tier, model in (("low", "unknown"), ("medium", "kimi-k3")):
        profile.cluster = with_cluster_tier(profile.cluster, tier, ClusterTierConfig(cli_type=agent_id, model=model))

    await service.update(route, {"models": models[:2]})

    runs = [resolve_cluster_execution(profile, tier) for tier in ("low", "medium")]
    assert [(run.provider, run.model, run.reasoning_effort) for run in runs] == [(route, "unknown", "max"), (route, "unknown", "")]


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["claude", "opencode"])
async def test_commit_messages_and_translation_leave_a_service_that_goes(host, monkeypatch, tmp_path, cli_type):
    """Their forms have no field for the service of Codex or Claude, so nobody could bring them back."""
    monkeypatch.setattr("bot.manager.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    translation, chosen = TranslationConfigStore(tmp_path / "translation.json"), {"provider": "gate", "model": "kimi-k3"}
    service = AgentProviderService(host.manager, lambda: translation)
    await service.create({**GATE, "agents": [cli_type]})
    # Once saved, the settings for commit messages are a copy of the main Bot's.
    host.manager.main_profile.cli_type = host.manager.main_profile.cli_path = cli_type
    getattr(host.params, cli_type).update(chosen)
    await host.manager.set_git_commit_cli_config("main", timeout_seconds=30)
    translation.update({"method": "cli", "cli_type": cli_type, "cli_path": cli_type, "cli_params": chosen})

    def stored():
        """What both name now and after a restart of the host."""
        commits = host.manager.get_git_commit_cli_config("main"), host.manager._load_git_commit_cli_config_store()
        translations = translation, TranslationConfigStore(translation.path)
        params = [
            *(config.cli_params.get_params(cli_type) for config in commits),
            *(store.get_config().cli_params[cli_type] for store in translations),
        ]
        return {(item["provider"], item["model"]) for item in params}

    if cli_type == "opencode":
        await service.update("gate", {"models": GATE["models"][:1]})
        assert stored() == {("gate", "glm-5.4")}
    else:
        assert stored() == {("gate", "kimi-k3")}
    # Nobody moves for a service that only others used.
    before = stored(), deepcopy(host.params.get_params(cli_type))
    await service.create({**OTHER, "agents": [cli_type]})
    await service.delete("other")
    assert (stored(), host.params.get_params(cli_type)) == before
    await service.delete("gate")
    assert stored() == {(None, get_default_params(cli_type)["model"])}
    await service.aclose()


@pytest.mark.asyncio
async def test_settings_that_cannot_be_saved_are_named_and_keep_nobody_at_the_service(host, monkeypatch, tmp_path):
    """The service is gone already, so everybody has to leave it, now and after a restart of the host."""
    monkeypatch.setattr("bot.manager.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    translation, manager = TranslationConfigStore(tmp_path / "translation.json"), host.manager
    service = AgentProviderService(manager, lambda: translation)
    await service.create({**GATE, "agents": ["claude", "codex"]})
    other = manager.managed_profiles["other"] = BotProfile(
        alias="other", cli_type="codex", cli_path="codex", working_dir=str(tmp_path),
    )
    for params in (host.params.claude, host.params.codex, other.cli_params.codex):
        params.update(provider="gate", model="kimi-k3")
    await manager.set_git_commit_cli_config("main", timeout_seconds=30)
    chosen = {"provider": "gate", "model": "kimi-k3"}
    translation.update({"method": "cli", "cli_type": "claude", "cli_path": "claude", "cli_params": chosen})
    files = [manager.app_settings_file, manager.storage_file, manager.git_commit_cli_config_file, translation.path]

    def refuse(*_args, **_kwargs):
        raise PermissionError

    with monkeypatch.context() as broken:
        broken.setattr("bot.manager.persist_main_profile", refuse)
        broken.setattr("bot.manager.save_managed_profiles", refuse)
        broken.setattr(MultiBotManager, "_save_git_commit_cli_config_store", refuse)
        broken.setattr(translation, "_save", refuse)
        result = await service.delete("gate")

    assert all(str(path) in result["problems"]["claude"] for path in (files[0], *files[2:]))
    assert all(str(path) in result["problems"]["codex"] for path in files[:3])
    assert not result["providers"] and not get_provider_store().snapshot().links("codex")
    here = manager.get_git_commit_cli_config("main"), translation.get_config()
    # Their forms have no field for the service, so nobody could choose another one there.
    restarted = manager._load_git_commit_cli_config_store(), TranslationConfigStore(translation.path).get_config()
    assert restarted[0].cli_params.claude["provider"] == "gate" and restarted[1].cli_params["claude"]["provider"] is None
    manager._apply_persisted_git_commit_cli_configs()
    for commit, translated in ((here[0], here[1]), (manager.get_git_commit_cli_config("main"), restarted[1])):
        assert [commit.cli_params.claude["provider"], translated.cli_params["claude"]["provider"]] == [None, None]
    assert [params["provider"] for params in (host.params.claude, host.params.codex, other.cli_params.codex)] == [None] * 3
    await service.aclose()


@pytest.mark.asyncio
async def test_a_changed_default_names_the_settings_that_could_not_be_saved(host, service, monkeypatch):
    await service.create({**GATE, "agents": ["deepseek"]})
    await service.create({**OTHER, "models": [{"id": "qwen-9", "efforts": ["medium"]}], "agents": ["deepseek"]})
    host.params.deepseek["reasoning_effort"] = "max"

    def refuse(*_args, **_kwargs):
        raise PermissionError

    with monkeypatch.context() as broken:
        broken.setattr("bot.manager.persist_main_profile", refuse)
        changed = await service.set_default("deepseek", "other")
    assert set(changed["problems"]) == {"deepseek"} and str(host.manager.app_settings_file) in changed["problems"]["deepseek"]
    assert agent_of(changed, "deepseek")["default"]["provider"] == "other"
    assert (await service.set_default("deepseek", "gate"))["problems"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_service_does_not_go_while_a_choice_from_its_list_is_saved(host, service, monkeypatch, cli_type):
    """The list was read before, so the choice would bring the service back for good."""
    profile, params = host.manager.main_profile, getattr(host.params, cli_type)
    profile.cli_type, reading, go_on = cli_type, threading.Event(), threading.Event()

    def list_models(*_):
        reading.set()
        assert go_on.wait(5)
        return {
            "catalog_status": "ready", "providers": [{"id": "gate"}], "selected_provider": "gate",
            "model_options_by_provider": {"gate": [{"id": "glm-5.4"}, {"id": "kimi-k3"}]},
        }

    monkeypatch.setattr(api_service, f"discover_{cli_type}_catalog", list_models)
    chosen = {"provider": "gate", "model": "kimi-k3"}
    for save, arguments in (
        (api_service.update_cluster_config, ({"tier_configs": {"low": chosen}},)),
        (api_service.update_cli_params, (cli_type, "model", "kimi-k3")),
        (partial(getattr(api_service, f"update_{cli_type}_selection"), **chosen, reasoning_effort=None), (1,)),
    ):
        await service.create({**GATE, "agents": [cli_type]})
        for event in (reading, go_on):
            event.clear()
        saving = asyncio.create_task(save(host.manager, "main", *arguments))
        assert await asyncio.to_thread(reading.wait, 5)
        leaving = asyncio.create_task(service.delete("gate"))
        assert not (await asyncio.wait([leaving], timeout=0.3))[0]
        go_on.set()
        await asyncio.gather(saving, leaving)
        assert (params["provider"], configured_cluster_tier(profile.cluster, "low").provider) == (None, "")


@pytest.mark.asyncio
async def test_nobody_saves_a_choice_while_a_service_changes(host, service):
    """What was read before, a list or the settings to change, could bring back what goes."""
    await service.create({**GATE, "agents": ["claude"]})
    manager, chosen = host.manager, {"provider": "gate", "model": "kimi-k3"}
    async with service.store.guard.changing():
        saving = [asyncio.create_task(save) for save in (
            api_service.update_cluster_config(manager, "main", {"tier_configs": {"low": chosen}}),
            api_service.update_cli_params(manager, "main", "claude", "model", "kimi-k3"),
            update_git_commit_message_cli_config(manager, "main", timeout_seconds=99),
        )]
        assert not (await asyncio.wait(saving, timeout=0.3))[0]
    await asyncio.gather(*saving)
    assert manager.get_git_commit_cli_config("main").timeout_seconds == 99


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["claude", "opencode"])
async def test_a_page_from_before_cannot_choose_a_service_that_went(host, service, monkeypatch, tmp_path, cli_type):
    manager, profile, present, read = host.manager, host.manager.main_profile, {}, {}
    profile.cli_type, chosen = cli_type, {"provider": "gate", "model": "kimi-k3"}

    def read_list(*_):
        read.update(present)
        return {}

    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda current=False: read if current else {})
    for module in (api_service, choices):
        monkeypatch.setattr(module, "discover_opencode_catalog", read_list)
    monkeypatch.setattr("bot.web.translation_config.resolve_cli_executable", lambda command, _cwd=None: command)
    by_name = {"model": "gate/kimi-k3"}
    tiers = [chosen] if cli_type == "claude" else [by_name, {"provider": "gate", "model": ""}, chosen]
    saves = [
        partial(api_service.update_cluster_config, manager, "main", {"tier_configs": {"low": selection}}) for selection in tiers
    ]
    if cli_type == "claude":
        saves.append(lambda: api_service.update_provider_selection(manager, "main", cli_type, **chosen))
    else:
        translation = TranslationConfigStore(tmp_path / "translation.json")

        async def translate():
            translation.update({"cli_type": cli_type, "cli_path": cli_type, "cli_params": by_name})

        saves += [
            lambda: api_service.update_opencode_selection(manager, "main", 1, **chosen),
            lambda: api_service.update_cli_params(manager, "main", cli_type, "provider", "gate"),
            lambda: api_service.update_cli_params(manager, "main", cli_type, "model", by_name["model"]),
            lambda: update_git_commit_message_cli_config(manager, "main", cli_type=cli_type, cli_path=cli_type, params=by_name),
            translate,
        ]
    await service.create({**GATE, "agents": [cli_type]})
    await service.delete("gate")
    before = deepcopy(profile)
    for save in saves:
        with pytest.raises((WebApiError, ValueError), match="gate 不可用"):
            await save()
    assert profile == before
    # Somebody can have set it up in OpenCode itself since.
    for entries, models in (({}, {"gate": {"kimi-k3"}}), ({"gate": _OWN_ENTRY}, {})) if cli_type == "opencode" else ():
        seed(host.home, {".config/opencode/opencode.json": json.dumps({"providers": entries})})
        present.update(models)
        profile.cli_params, profile.cluster = deepcopy(before.cli_params), before.cluster
        for save in saves:
            # As after a restart of the host: nobody has read OpenCode's list yet.
            read.clear()
            await save()
        present.clear()
        params = profile.cli_params.opencode
        assert params["provider"] == configured_cluster_tier(profile.cluster, "low").provider == "gate"


@pytest.mark.asyncio
async def test_forms_without_a_list_ask_opencode_only_after_a_service_went(host, service, monkeypatch, tmp_path):
    """Starting it takes about a second."""
    asked, chosen = [], {"model": "opencode/big-pickle"}
    monkeypatch.setattr(choices, "discover_opencode_catalog", lambda _cli, folder: asked.append(folder))
    translation = TranslationConfigStore(tmp_path / "translation.json")
    commit = partial(update_git_commit_message_cli_config, host.manager, "main", cli_type="opencode", cli_path="opencode")

    async def save():
        await commit(params=chosen)
        translation.update({"cli_type": "opencode", "cli_path": "opencode", "cli_params": chosen})

    await service.create({**GATE, "agents": ["opencode"]})
    await save()
    await service.delete("gate")
    await commit(timeout_seconds=90)
    translation.update({"request_timeout_seconds": 90})
    assert asked == []
    await save()
    assert asked == [host.manager.main_profile.working_dir, str(host.home)]
    # The settings can also be prepared before it is installed.
    monkeypatch.setattr(choices, "agent_executable", Mock(side_effect=ProviderError("agent_not_installed", "")))
    await save()


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["claude", "opencode"])
async def test_an_archived_bot_comes_back_without_what_has_gone_since(host, service, monkeypatch, tmp_path, cli_type):
    manager = host.manager
    await service.create({**GATE, "agents": [cli_type]})
    await service.create({**OTHER, "agents": [cli_type]})
    tiers = {"low": ClusterTierConfig(provider="gate", model="kimi-k3"), "high": ClusterTierConfig(provider="other", model="qwen-9")}
    for alias, chosen in (("one", ("gate", "kimi-k3")), ("two", ("other", "qwen-9"))):
        bot = manager.managed_profiles[alias] = BotProfile(
            alias=alias, cli_type=cli_type, cli_path=cli_type, working_dir=str(tmp_path), display_name=f"Bot {alias}",
        )
        bot.cli_params.get_params(cli_type).update(zip(("provider", "model"), chosen))
        for tier, selection in tiers.items():
            bot.cluster = with_cluster_tier(bot.cluster, tier, selection)
        await manager.archive_bot(alias)

    def stored(alias):
        bot = manager.get_management_profile(alias)
        assert bot.display_name == f"Bot {alias}" and bot.archived is (alias not in manager.managed_profiles)
        params = bot.cli_params.get_params(cli_type)
        return [(params["provider"], params["model"])] + [
            (item.provider, item.model) for item in (configured_cluster_tier(bot.cluster, tier) for tier in tiers)
        ]

    if cli_type == "opencode":
        await service.update("gate", {"models": GATE["models"][:1]})
        assert stored("one") == [("gate", "glm-5.4"), ("gate", "glm-5.4"), ("other", "qwen-9")]
    await service.delete("gate")
    for alias in ("one", "two"):
        await manager.unarchive_bot(alias)
    left = stored("one")
    assert left[0][0] is None and left[1:] == [("", ""), ("other", "qwen-9")]
    assert stored("two") == [("other", "qwen-9"), ("", ""), ("other", "qwen-9")]

    # Until its programs have ended, a Bot that is being archived is neither active nor archived.
    ending, ended = asyncio.Event(), asyncio.Event()

    async def close(_alias):
        ending.set()
        await ended.wait()

    monkeypatch.setattr("bot.manager._close_codex_server_runtimes", close)
    archiving = asyncio.create_task(manager.archive_bot("two"))
    await ending.wait()
    leaving = asyncio.create_task(service.delete("other"))
    await asyncio.sleep(0.05)
    ended.set()
    await asyncio.gather(archiving, leaving)
    left = stored("two")
    assert left[0][0] is None and left[1:] == [("", ""), ("", "")]


@pytest.mark.asyncio
async def test_the_vendor_of_a_tiers_new_model_is_not_taken_for_a_service(host, service):
    models, profile = [{"id": "vendor/one"}, {"id": "kimi-k3"}], host.manager.main_profile
    await service.create({**GATE, "models": models, "agent_models": {"opencode": "vendor/one"}, "agents": ["opencode"]})
    profile.cluster = with_cluster_tier(profile.cluster, "low", ClusterTierConfig(cli_type="opencode", model="kimi-k3"))
    for left in (models, models[:1]):
        await service.update("gate", {"models": left})
        execution = resolve_cluster_execution(profile, "low")
        assert (execution.provider, execution.model) == ("gate", left[-1]["id"])


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_service_without_a_model_starts_with_its_usual_one(host, service, monkeypatch, cli_type):
    """The agent would ignore the service, or look there for the model of its own default."""
    router = {"preset": "openrouter", "key": KEY, "models": ["vendor/one"]}
    deep = {"id": "deep", "efforts": ["xhigh"]}
    monkeypatch.setattr(api_service, f"discover_{cli_type}_catalog", lambda *_: {
        "catalog_status": "ready", "providers": [{"id": name} for name in ("gate", "openrouter", "mine")],
        "model_options_by_provider": {"gate": ["deep", "glm-5.4"], "openrouter": ["vendor/one"], "mine": ["v4", "v5"]},
    })
    params, host.manager.main_profile.cli_type = getattr(host.params, cli_type), cli_type

    async def clear(provider, depth=None):
        payload = await getattr(api_service, f"update_{cli_type}_selection")(
            host.manager, "main", 1, provider=provider, model=None, reasoning_effort=depth,
        )
        assert params["provider"] == provider
        return params["model"], params["reasoning_effort"], {item["id"]: item["default_model"] for item in payload["provider_options"]}

    # Without a service of Orbit's everything is as it was before there were any.
    params.update(provider="mine", model="v5")
    assert (await clear("mine"))[0] is None
    await service.create({**GATE, "models": [deep, GATE["models"][0]], "agent_models": {cli_type: "glm-5.4"}, "agents": [cli_type]})
    await service.create({**router, "agents": [cli_type]})
    await service.set_default(cli_type, "openrouter")
    params.update(provider="gate", model="deep", reasoning_effort="xhigh")
    start = {"gate": "glm-5.4", "openrouter": "vendor/one", "mine": "v4"}
    # The other model does not have the depth that the page showed.
    assert await clear("gate", "xhigh") == ("glm-5.4", None, start)
    assert await clear("openrouter") == ("vendor/one", None, start)
    assert await clear("mine") == ("v4", None, start)
    # At the service of the agent's own default that one's model counts.
    await service.set_default(cli_type, "gate")
    host_default = {"opencode": '{"model": "gate/deep"}', "deepseek": json.dumps([
        {"id": "agent-default-model", "config": {"provider": "gate", "model": "deep"}},
    ])}[cli_type]
    seed(host.home, {".config/opencode/opencode.jsonc" if cli_type == "opencode" else ".dsh/cordis.patch.yml": host_default})
    assert (await clear("gate", "xhigh"))[:2] == ("deep", "xhigh")
    # A list from before the service was linked does not name it yet.
    listed = api_service._get_deepseek_catalog if cli_type == "deepseek" else api_service._get_opencode_catalog
    monkeypatch.setattr(api_service, f"discover_{cli_type}_catalog", lambda *_: {
        "catalog_status": "ready", "providers": [{"id": "mine"}], "model_options_by_provider": {"mine": ["v4"]},
    })
    assert listed(host.manager.main_profile, {"provider": "gate"})["_default_models_by_provider"] == {"mine": "v4", "gate": "glm-5.4"}


@pytest.mark.asyncio
async def test_a_saved_key_goes_to_no_other_address(host, service, monkeypatch):
    asked = []

    async def check_service(key, *, address, **_options):
        asked.append((key, address))
        return ServiceOffer({"chat": address}, (), ())

    monkeypatch.setattr("bot.agent_providers.service.check_service", check_service)
    await service.create({**GATE, "agents": []})
    await service.check({"provider": "gate", "address": "https://GATE.example/v2/"})
    for change in (
        service.check({"provider": "gate", "address": "https://elsewhere.example/v1"}),
        service.check({"provider": "gate", "address": "http://gate.example/v1"}),
        service.update("gate", {"endpoints": {"chat": "https://gate.example:8443/v1"}}),
    ):
        with pytest.raises(ProviderError) as refused:
            await change
        assert refused.value.code == "provider_key_required"

    await service.check({"provider": "gate", "address": "https://elsewhere.example/v1", "key": "sk-another-000001"})
    assert asked == [(KEY, "https://gate.example/v2"), ("sk-another-000001", "https://elsewhere.example/v1")]


def _settings(args: tuple[str, ...]) -> dict:
    assert args[0] == "--settings"
    return json.loads(Path(args[1]).read_text(encoding="utf-8"))


def _settings_env(args: tuple[str, ...]) -> dict[str, str]:
    return _settings(args)["env"]


@pytest.mark.asyncio
async def test_the_official_account_is_reached_past_any_other_service(host, service):
    """A Bot on the account gets neither the default, nor what that replaced, nor the user's key helper."""
    seed(host.home, CONFIGS["claude"])
    await service.create({**GATE, "agents": ["claude"]})
    await service.set_default("claude", "gate")
    env = _settings_env(resolve_launch("claude", {"provider": "official"}).args)
    assert env["ANTHROPIC_BASE_URL"] == env["ANTHROPIC_AUTH_TOKEN"] == ""

    await service.set_default("claude", "")
    seed(host.home, {".claude/settings.json": '{"apiKeyHelper": "print-my-key"}'})
    assert _settings(resolve_launch("claude", {"provider": "official"}).args) == {"env": {}, "apiKeyHelper": ""}
    # Claude Code would send what the helper prints to the service as well.
    assert _settings(resolve_launch("claude", {"provider": "gate"}).args)["apiKeyHelper"] == ""
    await service.set_default("claude", "gate")
    path = host.home / ".claude/settings.json"
    assert "apiKeyHelper" not in json.loads(path.read_text(encoding="utf-8"))
    await service.delete("gate")
    assert json.loads(path.read_text(encoding="utf-8")) == {"apiKeyHelper": "print-my-key"}


@pytest.mark.asyncio
async def test_a_launch_names_the_service_but_never_the_key(host, service):
    seed(host.home, {".codex/config.toml": 'model = "gpt-5.5"\n'})
    assert resolve_launch("claude", {}) is None
    assert launch_params("claude", {"model": "opus", "provider_args": ["--dangerously-skip-permissions"]}) == {"model": "opus"}
    await service.create({**GATE, "agents": ["claude", "codex"]})

    # Following the agent's default changes nothing about the command.
    assert launch_params("codex", {"model": "gpt-5.5"})["provider_args"] == []

    codex = resolve_launch("codex", {"provider": "gate", "model": "glm-5.4", "reasoning_effort": "max"})
    assert codex.args == ("-c", 'model_provider="gate"', "-c", "model_context_window=300000")
    assert (codex.model, codex.effort, codex.third_party) == ("glm-5.4", "max", True)

    claude = resolve_launch("claude", {"provider": "gate"})
    assert KEY not in "".join(claude.args)
    env = _settings_env(claude.args)
    assert env["ANTHROPIC_AUTH_TOKEN"] == KEY and env["ANTHROPIC_BASE_URL"] == "https://gate.example"
    # Every role Claude Code asks for is one the service has, and nothing of another service is left.
    assert {env[f"ANTHROPIC_DEFAULT_{role}_MODEL"] for role in ("OPUS", "SONNET", "HAIKU", "FABLE")} == {"glm-5.4"}
    assert env["ANTHROPIC_API_KEY"] == env["CLAUDE_CODE_USE_BEDROCK"] == ""
    if os.name != "nt":
        assert stat.S_IMODE(Path(claude.args[1]).stat().st_mode) == 0o600

    await service.set_default("claude", "gate")
    await service.set_default("codex", "gate")
    official = resolve_launch("codex", {"provider": "official"})
    assert official.args == ("-c", 'model_provider="openai"')
    # The model of the account comes from the settings that the default replaced.
    assert (official.provider_id, official.model) == ("official", "gpt-5.5")
    env = _settings_env(resolve_launch("claude", {"provider": "official"}).args)
    assert env["ANTHROPIC_BASE_URL"] == env["ANTHROPIC_AUTH_TOKEN"] == env["ANTHROPIC_MODEL"] == ""

    await service.delete("gate")
    with pytest.raises(ProviderError) as refused:
        resolve_launch("claude", {"provider": "gate"})
    assert refused.value.code == "provider_unavailable"


@pytest.mark.asyncio
async def test_the_users_own_arguments_follow_those_of_the_service(host, service):
    await service.create({**GATE, "agents": ["claude", "codex"]})
    host.params.codex.update(provider="gate", model="glm-5.4", extra_args=["-c", "model_context_window=9"])
    host.params.claude.update(provider="gate", extra_args=["--settings", "mine.json"])

    codex, _ = build_cli_args_from_config("codex", "codex", host.params, "hello")
    claude, _ = build_cli_args_from_config("claude", "claude", host.params, "hello")

    assert codex.index("model_context_window=300000") < codex.index("model_context_window=9")
    assert claude.index("--settings") < claude.index("mine.json") - 1


@pytest.mark.asyncio
async def test_a_model_left_from_another_service_is_replaced_and_a_typed_one_is_kept(host, service):
    preset = {"preset": "glm", "key": KEY, "models": [{"id": "glm-5.4"}, {"id": "glm-5.3-flash"}], "agents": ["claude", "codex"]}
    await service.create(preset)
    await service.set_default("claude", "glm")
    await service.set_default("codex", "glm")

    def model(cli_type, **params):
        return resolve_launch(cli_type, params).model

    assert [model("claude", model=name) for name in ("opus", "haiku", "claude-haiku-4-5")] == [
        "glm-5.4", "glm-5.3-flash", "glm-5.3-flash",
    ]
    official = launch.official_models("codex")[0]
    assert model("codex", model=official) == "glm-5.4"
    assert model("codex", model="glm-6-preview", provider_chosen_for="glm") == "glm-6-preview"
    # Nobody lists it, and it was there before the service: the user's own configuration offers it.
    assert model("codex", model="qwen-7") == "glm-5.4"
    # Back at the account, the name of a service's model means nothing.
    assert model("codex", provider="official", model="glm-5.4") == official


@pytest.mark.asyncio
@pytest.mark.parametrize(("own", "at_the_account"), [
    ('model_provider = "mine"\n[model_providers.mine]\nbase_url = "https://mine.example/v1"\n', ""),
    # An agent that never left its account: only the user can have typed that name for it.
    ('model = "gpt-5.5"\n', "qwen-7"),
])
async def test_a_model_from_before_the_first_service_goes_with_the_configuration_of_that_time(host, service, own, at_the_account):
    seed(host.home, {".codex/config.toml": own})
    await service.create({**GATE, "agents": ["codex"]})

    def model():
        return resolve_launch("codex", {"model": "qwen-7"}).model

    assert model() == "qwen-7"
    await service.set_default("codex", "official")
    assert model() == (at_the_account or launch.official_models("codex")[0])
    await service.set_default("codex", "gate")
    assert model() == "glm-5.4"
    await service.set_default("codex", "")
    assert model() == "qwen-7"

    await service.create({**OTHER, "agents": ["codex"]})
    await service.set_default("codex", "gate")
    _lose_secret()
    for provider in ("gate", "other"):
        await service.update(provider, {"key": f"sk-renewed-{provider}"})
    # Now nobody can say what the configuration named, so the name counts for nothing.
    for choice in ("official", ""):
        await service.set_default("codex", choice)
        assert model() == launch.official_models("codex")[0]
        await service.set_default("codex", "gate")
    await service.delete("gate")
    assert model() == launch.official_models("codex")[0]
    await service.delete("other")
    assert get_provider_store().snapshot().default_entry("codex") == {}


@pytest.mark.asyncio
async def test_a_bot_finds_its_last_model_again_at_every_service(host, service):
    await service.create({**GATE, "agents": ["claude"]})
    await service.create({**OTHER, "agents": ["claude"]})
    host.params.claude.update(model="sonnet", effort="max")

    async def choose(provider, **selection):
        await host.manager.update_provider_selection("main", "claude", provider=provider, **selection)
        return host.params.claude["provider"], host.params.claude["model"], host.params.claude["effort"]

    assert await choose("gate", model="kimi-k3", reasoning_effort="low") == ("gate", "kimi-k3", "low")
    assert await choose("other") == ("other", "qwen-9", "high")
    # The default is followed rather than fixed, so a later change of it reaches this Bot.
    assert await choose("official") == (None, "sonnet", "max")
    assert await choose("gate") == ("gate", "kimi-k3", "low")
    catalog = provider_catalog("claude", host.params.claude)
    assert catalog["selected_provider"] == "gate"
    assert [option["id"] for option in catalog["provider_options"]] == ["official", "gate", "other"]
    with pytest.raises(ProviderError):
        await choose("missing")

    await service.delete("gate")
    assert host.params.claude["provider"] is None
    assert host.params.claude["model"] == "sonnet"


@pytest.mark.asyncio
async def test_one_setting_at_a_time_is_meant_for_the_service_in_use(host, service):
    """The gateways and the forms for commit messages and translation change a model or a depth alone."""
    def used():
        chosen = resolve_launch("codex", host.params.codex)
        return chosen.provider_id, chosen.model, chosen.effort

    async def change(**values):
        for key, value in values.items():
            await host.manager.set_bot_cli_param("main", "codex", key, value)
        return used()

    host.params.codex.update(model="gpt-5.5", reasoning_effort="xhigh")
    before = deepcopy(host.params.codex)
    await service.create({**GATE, "agents": ["codex"]})
    assert used() == ("official", "gpt-5.5", "xhigh")
    # The Bot follows the default, and what it had at the account waits there.
    await service.set_default("codex", "gate")
    assert used() == ("gate", "glm-5.4", "max")
    # Another model gets a depth that it can have, unless somebody picks one for it.
    assert await change(model="kimi-k3") == ("gate", "kimi-k3", "high")
    assert await change(reasoning_effort="ultra", model="kimi-k3") == ("gate", "kimi-k3", "ultra")
    for depth, stored in (("ultra", "max"), ("medium", "medium")):
        await host.manager.set_bot_cli_param("main", "codex", "model", "kimi-k3")
        await host.manager.set_bot_cli_param("main", "codex", "reasoning_effort", "ultra")
        await host.manager.update_provider_selection("main", "codex", model="glm-5.4", reasoning_effort=depth)
        assert used() == ("gate", "glm-5.4", stored)
    assert await change(reasoning_effort="low") == ("gate", "glm-5.4", "low")
    assert await change(model="kimi-k3") == ("gate", "kimi-k3", "low")
    await service.set_default("codex", "official")
    assert used() == ("official", "gpt-5.5", "xhigh")
    await service.set_default("codex", "gate")
    assert used() == ("gate", "kimi-k3", "low")

    shown = build_git_commit_cli_config(
        host.manager.main_profile, GitCommitMessageCliConfig(cli_type="codex", cli_path="codex", cli_params=host.params),
    )
    assert (shown["params"]["model"], shown["params"]["reasoning_effort"]) == ("kimi-k3", "low")
    assert shown["schema"]["model"]["enum"] == ["glm-5.4", "kimi-k3"]
    assert "provider" not in shown["schema"] and "gpt-5.5" not in json.dumps(shown["params"])

    await service.delete("gate")
    assert host.params.codex == before


@pytest.mark.asyncio
async def test_a_tier_without_a_service_of_its_own_fits_the_one_in_use(host, service):
    profile = host.manager.main_profile
    models = [*GATE["models"], {"id": "glm-5.4-air", "efforts": ["low", "medium"]}]
    await service.create({**GATE, "models": models, "agents": ["claude"]})
    host.params.claude.update(model="opus", effort="xhigh")

    def run(model="", effort=""):
        tier = ClusterTierConfig(model=model, reasoning_effort=effort)
        execution = resolve_cluster_execution(profile, "low", selection=tier)
        launched = resolve_launch("claude", execution.params_config.claude)
        assert (launched.model, launched.effort or "") == (execution.model, execution.reasoning_effort)
        return execution.model, execution.reasoning_effort

    assert run("haiku", "low") == ("haiku", "low")
    await service.set_default("claude", "gate")
    # Names and depths of the account, and those of the service.
    assert run("haiku", "xhigh") == run("", "xhigh") == ("glm-5.4", "max")
    assert run("kimi-k3", "low") == ("kimi-k3", "low")
    assert run("glm-5.4-air") == ("glm-5.4-air", "medium")
    await service.set_default("claude", "official")
    assert run("haiku", "xhigh") == ("haiku", "xhigh")
    # Left from the time when the service was the default.
    assert run("glm-5.4")[0] == launch.official_models("claude")[0]

    for name, model in (("low", "glm-5.4"), ("medium", "haiku")):
        profile.cluster = with_cluster_tier(profile.cluster, name, ClusterTierConfig(model=model, reasoning_effort="low"))
    await service.delete("gate")
    assert [configured_cluster_tier(profile.cluster, name).model for name in ("low", "medium")] == ["", "haiku"]


@pytest.mark.asyncio
async def test_a_cluster_tier_uses_its_own_service_until_that_goes_away(host, service, monkeypatch):
    profile = host.manager.main_profile
    await service.create({**GATE, "agents": ["claude", "opencode"]})
    await service.create({**OTHER, "agents": ["claude"]})
    # Another service has a model by the same name, but nobody chose it there.
    await service.create({**GATE, "name": "Twin", "agents": ["opencode"]})
    host.params.claude.update(provider="other", model="qwen-9", effort="max")
    host.params.opencode.update(provider="gate", model="kimi-k3")
    profile.cluster = with_cluster_tier(profile.cluster, "low", ClusterTierConfig(provider="gate"))
    alone = ClusterTierConfig(cli_type="opencode", model="glm-5.4")
    profile.cluster = with_cluster_tier(profile.cluster, "professional", alone)
    # OpenCode also takes the service in front of the model.
    in_one = ClusterTierConfig(cli_type="opencode", model="gate/kimi-k3", reasoning_effort="high")
    profile.cluster = replace(with_cluster_tier(profile.cluster, "high", in_one), enabled=True)

    own = resolve_cluster_execution(profile, "low")
    inherited = resolve_cluster_execution(profile, "medium")

    # The Bot's model belongs to the Bot's service.
    assert (own.provider, own.model, own.reasoning_effort) == ("gate", "glm-5.4", "high")
    assert (inherited.provider, inherited.model, inherited.reasoning_effort) == ("other", "qwen-9", "max")
    host.params.opencode.update(provider=None, model=None)
    overview = await service.overview()
    assert agent_of(overview, "opencode")["links"][0]["bots"] == 1
    assert [link["bots"] for link in agent_of(overview, "claude")["links"]] == [1, 1]
    profile.cluster = replace(profile.cluster, enabled=False)
    overview = await service.overview()
    assert agent_of(overview, "opencode")["links"][0]["bots"] == 0
    assert [link["bots"] for link in agent_of(overview, "claude")["links"]] == [0, 1]
    host.params.opencode.update(provider="gate", model="kimi-k3")
    remove, moved = service._remove_link, ClusterTierConfig(cli_type="opencode", provider="twin", model="glm-5.4")
    profile.cluster = with_cluster_tier(profile.cluster, "medium", replace(moved, provider="gate"))

    def remove_while_somebody_moves_a_tier(agent_id, provider):
        if agent_id == "opencode":
            profile.cluster = with_cluster_tier(profile.cluster, "medium", moved)
        return remove(agent_id, provider)

    monkeypatch.setattr(service, "_remove_link", remove_while_somebody_moves_a_tier)

    await service.delete("gate")

    assert configured_cluster_tier(profile.cluster, "medium") == moved
    assert configured_cluster_tier(profile.cluster, "low").provider == ""
    for tier in ("high", "professional"):
        assert configured_cluster_tier(profile.cluster, tier) == ClusterTierConfig(cli_type="opencode")
    assert host.params.opencode["provider"] is None and host.params.opencode["model"] is None


@pytest.mark.asyncio
async def test_an_open_opencode_chat_follows_the_default(host, service, monkeypatch):
    """OpenCode continues a session with its last model, so every launch has to name the default."""
    folder = host.manager.main_profile.working_dir

    def model_argument():
        args, _ = build_cli_args_from_config("opencode", "opencode", host.params, "hi", session_id="ses_1", working_dir=folder)
        return args[args.index("--model") + 1] if "--model" in args else None

    def list_models(_cli, _folder, params):
        # What OpenCode lists says nothing about its default.
        models = {"free": [{"id": "tiny"}], "opencode": [{"id": "big-pickle"}], "gate": [{"id": "glm-5.4"}], "other": [{"id": "qwen-9"}]}
        return {
            "catalog_status": "ready", "providers": [{"id": name} for name in models], "model_options_by_provider": models,
            "selected_provider": params["provider"] or "free", "selected_model": params["model"],
        }

    def shown():
        payload = api_service.get_cli_params_payload(host.manager, "main", "opencode")
        return [payload["params"][name] for name in ("provider", "model")], [item["label"] for item in payload["provider_options"]]

    def used():
        launched = model_argument()
        assert launched.partition("#")[0] == "/".join(shown()[0])
        return launched

    monkeypatch.setattr(api_service, "discover_opencode_catalog", list_models)
    seed(host.home, CONFIGS["opencode"])
    # Without a service everything stays as the user has it.
    assert (model_argument(), shown()[0]) == (None, [None, None])
    await service.create({**GATE, "agents": ["opencode"]})
    await service.create({**OTHER, "agents": ["opencode"]})
    assert used() == "opencode/big-pickle"
    await service.set_default("opencode", "other")
    assert used() == "other/qwen-9"
    # The services that the user added come first, by the names they were given.
    assert shown()[1] == ["Gate", "Other", "free", "opencode"]

    host.params.opencode.update(provider="gate", model="glm-5.4", reasoning_effort="high")
    assert used() == "gate/glm-5.4#high"
    await service.delete("gate")
    assert (host.params.opencode["provider"], used()) == (None, "other/qwen-9")
    # The project has a model of its own.
    seed(Path(folder), {"opencode.json": '{"model": "opencode/big-pickle"}'})
    assert used() == "opencode/big-pickle"


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_model_chosen_alone_is_one_of_the_service_in_use(host, service, monkeypatch, cli_type):
    """The gateways change nothing else, and neither agent knows a model without its service."""
    monkeypatch.setattr(api_service, "discover_opencode_catalog", lambda *_: {})
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {})
    params, follows = getattr(host.params, cli_type), []

    async def change(key, value):
        payload = await api_service.update_cli_params(host.manager, "main", cli_type, key, value)
        follows.append(params["provider"] is None)
        params.update(provider=None, model=None, reasoning_effort=None)
        return tuple(payload["params"][name] for name in ("provider", "model", "reasoning_effort"))

    assert await change("model", "kimi-k3") == (None, "kimi-k3", None)
    models = [*GATE["models"], {"id": "vendor/model"}]
    await service.create({**GATE, "models": models, "agents": [cli_type]})
    assert await change("model", "kimi-k3") == ("gate", "kimi-k3", None)
    assert await change("model", "vendor/model") == ("gate", "vendor/model", None)
    assert await change("reasoning_effort", "high") == ("gate", "glm-5.4", "high")
    # The Harness takes a depth for whatever its default is.
    assert follows[-1] == (cli_type == "deepseek")
    # Only OpenCode takes a name that says its service.
    assert await change("model", "mine/one") == (("mine", "one", None) if cli_type == "opencode" else ("gate", "mine/one", None))


@pytest.mark.asyncio
async def test_a_typed_model_leads_to_every_service_and_a_cleared_one_back_to_the_default(host, service, monkeypatch):
    """Over a gateway nobody can choose a service, so the model has to bring it along."""
    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda **_: {
        "copilot": {"gpt-9"}, "router": {"gate/one"}, "gate": {"kimi-k3"},
    })

    async def typed(cli_type, model):
        await host.manager.set_bot_cli_param("main", cli_type, "model", model)
        params = getattr(host.params, cli_type)
        return params["provider"], params["model"]

    for cli_type in ("opencode", "deepseek"):
        # Whoever connected no service keeps the one that was chosen.
        getattr(host.params, cli_type).update(provider="mine", model="v4")
        assert await typed(cli_type, "none") == ("mine", None)
        getattr(host.params, cli_type)["provider"] = None
    await service.create({**GATE, "models": [*GATE["models"], {"id": "vendor/model"}], "agents": ["opencode", "deepseek"]})

    for model, stored in (
        ("kimi-k3", ("gate", "kimi-k3")),
        ("opencode/big-pickle", ("opencode", "big-pickle")),
        ("gate/vendor/model", ("gate", "vendor/model")),
        ("copilot/gpt-9", ("copilot", "gpt-9")),
        ("router/gate/one", ("router", "gate/one")),
        # One of the service in use, although another one has that name.
        ("gate/one", ("router", "gate/one")),
        # Nobody knows it, so it was typed for the service in use, unless it says another one.
        ("vendor/new", ("router", "vendor/new")),
        ("gate/new", ("gate", "new")),
        ("none", (None, None)),
        ("mine/one", ("mine", "one")),
        # The models of the service in use are unknown, but not those of this one.
        ("gate/kimi-k3", ("gate", "kimi-k3")),
    ):
        assert await typed("opencode", model) == stored
    # The Harness has no names that say their service.
    for model, stored in (("kimi-k3", ("gate", "kimi-k3")), ("mine/one", ("gate", "mine/one")), ("none", (None, None))):
        assert await typed("deepseek", model) == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_tier_with_only_a_model_names_the_service_in_use(host, service, cli_type):
    await service.create({**GATE, "agents": [cli_type]})

    def run(**tier):
        execution = resolve_cluster_execution(
            host.manager.main_profile, "low", selection=ClusterTierConfig(cli_type=cli_type, **tier),
        )
        return execution.provider, execution.model, execution.reasoning_effort

    assert run() == ("", "", "")  # The default finds its way without a name.
    assert run(model="kimi-k3") == ("gate", "kimi-k3", "")
    assert run(reasoning_effort="high") == (("gate", "glm-5.4", "high") if cli_type == "opencode" else ("", "", "high"))
    assert getattr(host.params, cli_type)["provider"] is None
    getattr(host.params, cli_type).update(provider="gate", model="kimi-k3")
    assert run(model="opencode/big-pickle") == (
        ("opencode", "big-pickle", "") if cli_type == "opencode" else ("gate", "opencode/big-pickle", "")
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_depth_goes_along_to_another_model_only_when_that_one_has_it(host, service, monkeypatch, cli_type):
    """Both agents refuse to start with a depth that the model does not have."""
    models = [{"id": "glm-5.4", "efforts": ["low", "high", "max"]}, {"id": "deep", "efforts": ["high", "max"]}, {"id": "vendor-9"}]
    listed = {"opencode": [{"id": "big-pickle", "reasoning_efforts": []}]}
    if cli_type == "deepseek":
        listed["gate"] = [model["id"] for model in models]
    catalog = {"catalog_status": "ready", "providers": [{"id": "gate"}, {"id": "opencode"}], "model_options_by_provider": listed}
    monkeypatch.setattr(api_service, f"discover_{cli_type}_catalog", lambda *_: catalog)
    await service.create({**GATE, "models": models, "agents": [cli_type]})
    params = getattr(host.params, cli_type)
    # The Harness has no depth for a model whose entry names none, while OpenCode then has some of its own.
    undescribed = "low" if cli_type == "opencode" else None

    async def page(model, depth, provider="gate"):
        """The page always sends all three."""
        await getattr(api_service, f"update_{cli_type}_selection")(
            host.manager, "main", 1, provider=provider, model=model, reasoning_effort=depth,
        )
        return params["provider"], params["model"], params["reasoning_effort"]

    async def gateway(model):
        payload = await api_service.update_cli_params(host.manager, "main", cli_type, "model", model)
        return params["reasoning_effort"], payload["schema"]["reasoning_effort"]["enum"]

    def tier(**selection):
        return resolve_cluster_execution(
            host.manager.main_profile, "low", selection=ClusterTierConfig(cli_type=cli_type, **selection),
        ).reasoning_effort

    host.manager.main_profile.cli_type = cli_type
    for model, kept in (("glm-5.4", "low"), ("deep", None), ("vendor-9", undescribed), ("typed-1", "low")):
        params.update(provider="gate", model="glm-5.4", reasoning_effort="low")
        assert tier(model=model) == tier(provider="gate", model=model) == (kept or "")
        assert tier(model=model, reasoning_effort="low") == "low"
        assert await page(model, "low") == ("gate", model, kept)
        params.update(provider="gate", model="glm-5.4", reasoning_effort="low")
        assert (await gateway(model))[0] == kept
        # A tier's own depth was picked for the model that the Bot had then.
        params.update(provider="gate", model=model, reasoning_effort=None)
        assert tier(reasoning_effort="low") == (kept or "")
    if cli_type == "deepseek":
        # Such a depth does not keep somebody from saving the other tiers.
        params.update(provider="gate", model="glm-5.4", reasoning_effort=None)
        for model, name in (("glm-5.4", "medium"), ("deep", "high")):
            params["model"] = model
            await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {name: {"reasoning_effort": "low" if name == "medium" else "max"}}})
        assert resolve_cluster_execution(host.manager.main_profile, "medium").reasoning_effort == ""
    params.update(provider=None, model=None)
    assert [tier(reasoning_effort=depth) for depth in ("max", "ultra")] == ["max", ""]
    # What a tier noted when its model was picked counts where the configuration says nothing.
    params.update(provider="gate", model="deep", reasoning_effort="max")
    assert [tier(model=model, model_efforts={"gate": ("low",)}) for model in ("glm-5.4", "typed-1")] == ["max", ""]
    # Without a service of its own a tier goes to another one with its Bot, and there its depth goes along as well.
    noted = [tier(model="deep", reasoning_effort="low", model_efforts=notes) for notes in ({"gate": ("low",)}, {"hub": ("low",)}, {})]
    assert noted == ["low", "", "low"]
    # Whoever types the same model again keeps the depth, and the buttons show what the model has.
    params.update(provider="gate", model="deep", reasoning_effort="low")
    assert await gateway("deep") == ("low", ["none", "high", "max"])
    # The list can be a minute old, and what the configuration says now counts more.
    catalog["model_options_by_provider"] = {"gate": [{"id": "deep", "reasoning_efforts": ["low"]}]}
    assert await gateway("glm-5.4") == ("low", ["none", "low", "high", "max"])
    assert await gateway("deep") == (None, ["none", "high", "max"])
    catalog["model_options_by_provider"] = listed
    # Back at the default, its model decides.
    await host.manager.set_bot_cli_param("main", cli_type, "reasoning_effort", "ultra")
    assert (await gateway("none"))[0] is None
    # A depth that somebody picks for the model stays, whatever it is.
    assert await page("deep", None) == ("gate", "deep", None)
    assert await page("deep", "ultra") == ("gate", "deep", "ultra")
    if cli_type == "opencode":
        # OpenCode lists this one, and without any depth.
        assert await page("big-pickle", "ultra", "opencode") == ("opencode", "big-pickle", None)
        params.update(provider="gate", model="glm-5.4", reasoning_effort="low")
        assert await gateway("opencode/big-pickle") == (None, ["none"])
        # A list of names alone tells no depths; what is known then comes from the configuration.
        catalog["names_only"] = True
        listed.update({service: [{"id": name, "reasoning_efforts": ["low", "medium"]}] for service, name in (
            ("opencode", "big-pickle"), ("gate", "deep"),
        )})
        shown = api_service.get_cli_params_payload(host.manager, "main", cli_type)["model_options_by_provider"]
        assert shown == {"opencode": [{"id": "big-pickle"}], "gate": [{"id": "deep", "reasoning_efforts": ["high", "max"]}]}
        return
    # The Harness lists only names. Orbit knows the depths at its own services and nothing about others.
    shown = api_service.get_cli_params_payload(host.manager, "main", cli_type)["model_options_by_provider"]
    assert {model["id"]: model["reasoning_efforts"] for model in shown["gate"]} == {
        "glm-5.4": ["low", "high", "max"], "deep": ["high", "max"], "vendor-9": [],
    }
    assert shown["opencode"] == ["big-pickle"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cli_type", ["opencode", "deepseek"])
async def test_a_tier_knows_the_depths_of_its_model_only_at_the_service_it_was_picked_from(host, monkeypatch, cli_type):
    """No launch waits for the agent's list, so they are noted with the tier."""
    monkeypatch.setattr(api_service, f"discover_{cli_type}_catalog", lambda *_: {
        "catalog_status": "ready", "providers": [{"id": "mine"}, {"id": "hub"}], "selected_provider": "mine",
        "model_options_by_provider": {"mine": [{"id": "v4", "reasoning_efforts": ["low"]}], "hub": ["v4"]},
    })
    profile, params = host.manager.main_profile, getattr(host.params, cli_type)
    profile.cli_type = cli_type
    params.update(provider="mine", model="v5", reasoning_effort="high")
    await api_service.update_cluster_config(host.manager, "main", {"enabled": True, "tier_configs": {"low": {"model": "v4"}}})
    profile.cluster = normalize_bot_cluster_config(json.loads(json.dumps(profile.cluster.to_dict())))
    for provider, depth in (("mine", ""), ("hub", "high")):
        params["provider"] = provider
        execution = resolve_cluster_execution(profile, "low")
        assert (execution.provider, execution.model, execution.reasoning_effort) == (provider, "v4", depth)
    # Without a service of Orbit's only the agent knows which one its default is.
    params.update(provider=None, model=None)
    await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {"medium": {"model": "v4"}}})
    for provider in (None, "mine"):
        params["provider"] = provider
        assert resolve_cluster_execution(profile, "medium").reasoning_effort == ""


@pytest.mark.asyncio
async def test_a_harness_bot_on_the_default_has_the_depths_of_that_service(host, service, monkeypatch):
    """Only the models at DeepSeek itself are limited to a fixed set, and only the Harness knows them."""
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {})
    name, chosen = ".dsh/cordis.patch.yml", {"provider": "mine", "model": "v4", "reasoningEffort": "off"}
    seed(host.home, {name: json.dumps([{"id": "agent-default-model", "config": chosen}])})
    profile, params = host.manager.main_profile, host.params.deepseek
    profile.cli_type = "deepseek"
    cluster = {"enabled": True, "tier_configs": {"low": {"reasoning_effort": "medium"}}}
    with pytest.raises(WebApiError):
        await api_service.update_cluster_config(host.manager, "main", cluster)
    wide = {"id": "qwen-9", "efforts": ["medium", "xhigh"]}
    await service.create({"preset": "deepseek", "key": KEY, "models": ["deepseek-v4.1-pro"], "agents": ["deepseek"]})
    await service.create({**GATE, "models": [wide], "agents": ["deepseek"]})

    await service.set_default("deepseek", "deepseek")
    [entry] = [row["config"] for row in json.loads((host.home / name).read_text()) if row["id"] == "agent-default-model"]
    assert entry == {"provider": "deepseek-official", "model": "deepseek-v4.1-pro", "reasoningEffort": "off"}
    # At these two the Harness has depths of its own, which no configuration names.
    await service.create({"preset": "openrouter", "key": KEY, "models": ["vendor/one"], "agents": ["deepseek"]})
    for route, model, wide in (("openrouter", "vendor/one", "xhigh"), ("deepseek-official", "deepseek-v4.1-pro", None)):
        for depth, kept in (("off", "off"), ("xhigh", wide)):
            params.update(provider=route, model="earlier", reasoning_effort=depth)
            await host.manager.set_bot_cli_param("main", "deepseek", "model", model)
            assert params["reasoning_effort"] == kept
    params.update(provider=None, model=None, reasoning_effort="xhigh")
    await service.set_default("deepseek", "openrouter")
    assert params["reasoning_effort"] == "xhigh"
    listed = {"openrouter": [{"id": "vendor/one", "reasoning_efforts": ["low"]}]}
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {
        "catalog_status": "ready", "providers": [{"id": "openrouter"}], "model_options_by_provider": listed,
    })
    await api_service.update_cli_params(host.manager, "main", "deepseek", "model", "none")
    assert params["reasoning_effort"] is None
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {})
    await service.set_default("deepseek", "deepseek")
    with pytest.raises(WebApiError):
        await api_service.update_cluster_config(host.manager, "main", cluster)

    params.update(provider=None, model=None, reasoning_effort="xhigh")
    await service.set_default("deepseek", "gate")
    await api_service.update_cluster_config(host.manager, "main", cluster)
    assert [resolve_cluster_execution(profile, tier).reasoning_effort for tier in ("low", "high")] == ["medium", "xhigh"]

    # Back at DeepSeek itself the tier runs without its depth, and only a new choice of such a one is refused.
    params.update(reasoning_effort=None)
    for provider, model in ((None, None), ("deepseek-official", "deepseek-v4.1-pro")):
        params.update(provider=provider, model=model)
        await service.set_default("deepseek", "gate" if provider else "deepseek")
        await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {"high": {"reasoning_effort": "low"}}})
        assert [resolve_cluster_execution(profile, tier).reasoning_effort for tier in ("low", "high")] == ["", "low"]
        for wrong in ({"reasoning_effort": "xhigh"}, {"cli_type": "codex", "provider": "nobody"}):
            with pytest.raises(WebApiError):
                await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {"high": wrong}})
    assert configured_cluster_tier(profile.cluster, "low").reasoning_effort == "medium"
    # Nor does it start when the depth belongs to this very model, which concerns nobody else.
    wrong = ClusterTierConfig(model="deepseek-v4.1-pro", reasoning_effort="xhigh")
    profile.cluster = with_cluster_tier(profile.cluster, "low", wrong)
    with pytest.raises(ValueError):
        resolve_cluster_execution(profile, "low")
    # The Bot's own depth is just as wrong for a tier that takes everything from it.
    params["reasoning_effort"] = "xhigh"
    with pytest.raises(ValueError):
        resolve_cluster_execution(profile, "professional")
    params["reasoning_effort"] = None
    for change in ({"tier_configs": {"high": {"reasoning_effort": "max"}}}, {"enabled": False}):
        await api_service.update_cluster_config(host.manager, "main", change)
    with pytest.raises(WebApiError):
        await api_service.update_cluster_config(host.manager, "main", {"enabled": True})


@pytest.mark.asyncio
async def test_a_saved_tier_leaves_out_a_depth_from_a_service_that_its_bot_has_left(host, service, monkeypatch):
    """The team can be turned on with it, but not with a service or a model that nobody has."""
    profile, params, name = host.manager.main_profile, host.params.deepseek, "deepseek-v4"
    profile.cli_type, models = "deepseek", {"gate": [name], "deepseek-official": [name]}
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {
        "catalog_status": "ready", "providers": [{"id": route} for route in models], "model_options_by_provider": models,
        "selected_provider": params["provider"] or "deepseek-official",
    })
    seed(host.home, {".dsh/cordis.patch.yml": json.dumps([
        {"id": "agent-default-model", "config": {"provider": "deepseek-official", "model": name}},
    ])})
    await service.create({**GATE, "models": [{"id": name, "efforts": ["medium", "xhigh"]}], "agents": ["deepseek"]})
    params.update(provider="gate", model=name)

    async def save(**changes):
        await api_service.update_cluster_config(host.manager, "main", changes)

    await save(enabled=True, tier_configs={"low": {"model": name, "reasoning_effort": "medium"}})
    assert resolve_cluster_execution(profile, "low").reasoning_effort == "medium"
    await api_service.update_cli_params(host.manager, "main", "deepseek", "model", "none")
    await service.delete("gate")
    del models["gate"]
    run = resolve_cluster_execution(profile, "low")
    assert (run.provider, run.model, run.reasoning_effort) == ("", name, "")
    for enabled in (False, True):
        await save(enabled=enabled)
    # Now somebody would pick it for this service.
    with pytest.raises(WebApiError):
        await save(tier_configs={"low": {"reasoning_effort": "xhigh"}})

    await save(enabled=False)
    before = profile.cluster
    for gone in ({"provider": "gone"}, {"model": "gone"}):
        profile.cluster = with_cluster_tier(before, "high", ClusterTierConfig(**gone))
        with pytest.raises(WebApiError):
            await save(enabled=True)
        assert not profile.cluster.enabled


@pytest.mark.asyncio
async def test_a_harness_bot_keeps_a_depth_without_a_model_while_the_default_has_it(host, service, monkeypatch):
    """The Harness refuses every turn with another one, and its tiers would not start either."""
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {})
    profile, params = host.manager.main_profile, host.params.deepseek
    profile.cli_type = "deepseek"
    wide, deep = {"id": "wide", "efforts": ["medium", "xhigh"]}, {"id": "deep", "efforts": ["xhigh", "max"]}
    gateway = partial(api_service.update_cli_params, host.manager, "main", "deepseek", "model")
    await gateway("typed")
    assert (params["provider"], params["model"]) == (None, "typed")

    for change, depth, kept in (
        # The first service becomes the default.
        (partial(service.create, {**GATE, "models": [wide], "agents": ["deepseek"]}), "high", None),
        (partial(service.create, {**GATE, "name": "Other", "models": [wide, deep], "agents": ["deepseek"]}), "medium", "medium"),
        (partial(service.set_default, "deepseek", "other"), "medium", "medium"),
        (partial(service.update, "other", {"models": [deep]}), "medium", None),
        (partial(service.set_default, "deepseek", ""), "xhigh", None),
        (partial(service.set_default, "deepseek", "gate"), "max", None),
        (partial(service.delete, "other"), "xhigh", "xhigh"),
        (partial(service.delete, "gate"), "xhigh", None),
    ):
        params.update(provider=None, model=None, reasoning_effort=depth)
        await change()
        assert params["reasoning_effort"] == kept, change
        assert resolve_cluster_execution(profile, "low").reasoning_effort == (kept or "")
    assert resolve_cluster_execution(profile, "low", selection=ClusterTierConfig(reasoning_effort="xhigh")).reasoning_effort == ""

    # What is typed at DeepSeek itself stays there when another service becomes the default.
    await service.create({**GATE, "models": [wide], "agents": ["deepseek"]})
    await service.set_default("deepseek", "")
    params.update(provider=None, model=None)
    shown = api_service.get_cli_params_payload(host.manager, "main", "deepseek")["params"]
    assert (shown["provider"], shown["model"]) == (None, None)
    await gateway("deepseek-v4.1-pro")
    assert (params["provider"], params["model"]) == ("deepseek-official", "deepseek-v4.1-pro")
    params.update(provider="gate", model="wide", reasoning_effort="xhigh")
    await service.set_default("deepseek", "")
    assert params["reasoning_effort"] == "xhigh"
    await gateway("none")
    assert (params["provider"], params["model"], params["reasoning_effort"]) == (None, None, None)


@pytest.mark.asyncio
async def test_a_harness_bot_takes_a_model_without_a_service_along_only_when_the_default_has_it(host, service):
    """Hosts from before the choice of a service stored a model alone, and a gateway does until one is linked."""
    params, at_deepseek = host.params.deepseek, {"preset": "deepseek", "key": KEY, "models": ["deepseek-flash"]}
    gate = {**GATE, "models": [{"id": "wide", "efforts": ["medium", "xhigh"]}, {"id": "deep", "efforts": ["max"]}]}
    for provider, model, depth, kept in (
        (gate, "deep", "max", ("deep", "max")),
        (gate, "deepseek-v4-pro", "off", (None, None)),
        # Nothing lists what DeepSeek itself offers.
        (at_deepseek, "deepseek-v4-pro", "max", ("deepseek-v4-pro", "max")),
        (at_deepseek, "glm-5.4", "max", (None, "max")),
    ):
        params.update(provider=None, model=model, reasoning_effort=depth)
        await service.create({**provider, "agents": ["deepseek"]})
        assert (params["provider"], params["model"], params["reasoning_effort"]) == (None, *kept), model
        await service.delete(provider.get("preset") or "gate")

    # Nor does an entry of the user's have to list its models, and one that Orbit does not manage is their own affair.
    entry = {"baseURL": "https://openrouter.ai/api/v1", "apiKeyEnv": "MINE"}
    for provider, own in (({"preset": "openrouter", "models": ["vendor/c"]}, entry), (gate, {**entry, "models": [{"id": "vendor/a"}]})):
        seed(host.home, {".dsh/cordis.patch.yml": json.dumps([
            {"id": "llm-pi-ai", "config": {"providers": {"openrouter": own}}},
            {"id": "agent-default-model", "config": {"provider": "openrouter", "model": "vendor/a"}},
        ])})
        params.update(provider=None, model="vendor/b", reasoning_effort=None)
        made = await service.create({**provider, "key": KEY, "agents": ["deepseek"]})
        assert (made["provider"], params["provider"], params["model"]) == (provider.get("preset") or "gate", None, "vendor/b")
        await service.delete(made["provider"])


@pytest.mark.asyncio
async def test_the_vendors_own_models_have_the_same_depths_at_every_service(host, service):
    models = [{"id": "gpt-5.5"}, {"id": "glm-5.4", "efforts": ["high", "xhigh"]}, {"id": "vendor-9"}]
    await service.create({**GATE, "models": models, "agents": ["codex"]})
    host.params.codex.update(model="gpt-5.5", reasoning_effort="max")
    await service.set_default("codex", "gate")

    offered = provider_catalog("codex", host.params.codex)["_rich_model_options_by_provider"]
    [at_the_account] = {tuple(model["reasoning_efforts"]) for model in offered["official"]}
    assert {model["id"]: tuple(model["reasoning_efforts"]) for model in offered["gate"]} == {
        "gpt-5.5": at_the_account, "glm-5.4": ("xhigh", "high"), "vendor-9": ("high", "medium", "low"),
    }
    # The Bot follows the new default with the depth it had; another vendor's model gets the closest one.
    for model, effort in (("gpt-5.5", "max"), ("glm-5.4", "xhigh"), ("vendor-9", "high")):
        execution = resolve_cluster_execution(
            host.manager.main_profile, "low", selection=ClusterTierConfig(cli_type="codex", model=model),
        )
        assert (execution.model, execution.reasoning_effort) == (model, effort)


@pytest.mark.asyncio
async def test_a_tier_keeps_a_model_with_the_service_that_it_was_picked_from(host, service, monkeypatch):
    """OpenRouter puts the vendor in front of a model, and the vendor can be a service as well."""
    listed, profile, at_a_vendor = {}, host.manager.main_profile, "deepseek/deepseek-v4-pro"
    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda **_: listed)
    monkeypatch.setattr(api_service, "discover_opencode_catalog", lambda _cli, _folder, params: {
        "catalog_status": "ready", "selected_provider": params["provider"],
        "model_options_by_provider": {name: [{"id": model} for model in sorted(models)] for name, models in listed.items()},
    })
    for provider in (
        {"preset": "openrouter", "key": KEY, "models": ["openai/gpt-6.2-sol"]},
        {"preset": "deepseek", "key": KEY, "models": ["deepseek-v4-pro"]}, GATE,
    ):
        await service.create({**provider, "agents": ["opencode"]})

    async def save(tier, model, **more):
        await api_service.update_cluster_config(host.manager, "main", {
            "enabled": True, "tier_configs": {tier: {"cli_type": "opencode", "model": model, **more}},
        })

    def run(tier):
        execution = resolve_cluster_execution(profile, tier)
        return execution.provider, execution.model

    async def bots():
        return {link["provider"]: link["bots"] for link in agent_of(await service.overview(), "opencode")["links"]}

    # A tier from before this feature has the name that OpenCode asks for, and here that is DeepSeek itself.
    full_name = ClusterTierConfig(cli_type="opencode", model=at_a_vendor)
    profile.cluster = with_cluster_tier(profile.cluster, "professional", full_name)
    listed.update(openrouter={at_a_vendor}, opencode={"big-pickle"}, deepseek={"deepseek-v4-pro"}, gate={"kimi-k3"})
    for tier, model in (("low", at_a_vendor), ("medium", "opencode/big-pickle"), ("high", "gate/kimi-k3")):
        await save(tier, model)
    # Nobody picked its model anew, whatever else changes.
    await save("professional", at_a_vendor, reasoning_effort="high")
    assert configured_cluster_tier(profile.cluster, "professional") == replace(full_name, reasoning_effort="high")
    await save("low", at_a_vendor, provider="")
    assert configured_cluster_tier(profile.cluster, "low").provider == "openrouter"

    # After a restart of the host nobody has asked OpenCode for its models yet.
    for known in (dict(listed), {}):
        listed.clear()
        listed.update(known)
        assert [run(tier) for tier in ("low", "medium", "high", "professional")] == [
            ("openrouter", at_a_vendor), ("opencode", "big-pickle"), ("gate", "kimi-k3"), ("deepseek", "deepseek-v4-pro"),
        ]
        assert await bots() == {"openrouter": 1, "deepseek": 1, "gate": 1}
    await service.delete("deepseek")
    assert run("low") == ("openrouter", at_a_vendor)
    # OpenRouter offers its model as before, although the service that the name begins with has gone.
    listed.update(openrouter={at_a_vendor})
    await save("medium", at_a_vendor)
    assert run("medium") == ("openrouter", at_a_vendor)
    await service.delete("gate")
    assert [configured_cluster_tier(profile.cluster, tier).model for tier in ("low", "high", "professional")] == [at_a_vendor, "", ""]


@pytest.mark.asyncio
async def test_a_tier_with_a_full_name_goes_where_it_went_before_the_first_service(host, service, monkeypatch):
    listed, profile = {}, host.manager.main_profile
    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda **_: listed)
    # Signed in with OpenCode itself, so nothing here describes any of its services.
    host.opencode_keys = {"own": "登出"}
    seed(host.home, {".config/opencode/opencode.json": '{"model": "openrouter/openai/gpt-oss"}'})
    names = ("openai/gpt-5.5", "anthropic/claude-opus-5-6", "gate/typed")

    def runs():
        for provider, model in ((None, None), ("openrouter", "openai/gpt-oss")):
            host.params.opencode.update(provider=provider, model=model)
            for name in names:
                selection = ClusterTierConfig(cli_type="opencode", model=name)
                params = resolve_cluster_execution(profile, "low", selection=selection).params_config
                args, _ = build_cli_args_from_config("opencode", "opencode", params, "hi")
                yield args[args.index("--model") + 1]

    before = [*names, *(f"openrouter/{name}" for name in names)]
    assert list(runs()) == before
    await service.create({**GATE, "agents": ["opencode"]})
    # OpenRouter also has the first one, which the host only learns from OpenCode's list.
    for known in ({}, {"openrouter": {"openai/gpt-5.5", "openai/gpt-oss"}, "openai": {"gpt-5.5"}, "anthropic": {"claude-opus-5-6"}}):
        listed.update(known)
        assert list(runs()) == before


@pytest.mark.asyncio
async def test_a_model_picked_alone_gets_the_service_that_opencode_asks_for(host, service, monkeypatch):
    """OpenCode refuses ``big-pickle`` by itself, and lists its own service first whichever one is the default."""
    listed, profile, params = {"opencode": ["big-pickle"], "own": ["one", "two"]}, host.manager.main_profile, host.params.opencode
    monkeypatch.setattr(api_service, "discover_opencode_catalog", lambda _cli, _folder, chosen: {
        "catalog_status": "ready", "selected_provider": chosen["provider"] or "opencode",
        "model_options_by_provider": {name: [{"id": model} for model in models] for name, models in listed.items()},
    })
    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda **_: listed)
    profile.cli_type, host.opencode_keys = "opencode", {"own": "登出"}

    async def picked(model):
        params.update(provider=None, model=None)
        await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {"low": {"provider": "", "model": model}}})
        run = resolve_cluster_execution(profile, "low")
        await api_service.update_cli_params(host.manager, "main", "opencode", "model", model)
        assert (params["provider"], params["model"]) == (run.provider, run.model)
        params.update(provider=None, model=None)
        return run.provider, run.model

    # First nothing names a default, then OpenCode's own configuration does.
    assert await picked("big-pickle") == ("opencode", "big-pickle")
    await service.create({**GATE, "agents": ["opencode"]})
    assert await picked("big-pickle") == ("opencode", "big-pickle")
    # Nobody had chosen that service, so a tier does not leave it with the default either.
    await service.set_default("opencode", "gate")
    assert resolve_cluster_execution(profile, "low").provider == "opencode"
    await service.delete("gate")
    seed(host.home, {".config/opencode/opencode.json": '{"model": "own/one"}'})
    assert await picked("big-pickle") == ("opencode", "big-pickle")
    await service.create({**GATE, "agents": ["opencode"]})
    assert await picked("two") == ("own", "two")
    # A tier goes along with its Bot, also when the last service has gone.
    assert configured_cluster_tier(profile.cluster, "low").provider == ""
    await service.delete("gate")
    run = resolve_cluster_execution(profile, "low")
    assert (run.provider, run.model) == ("own", "two")

    # When its Bot goes and names no other service, the one that the model was picked from is still known.
    seed(host.home, {".config/opencode/opencode.json": "{}"})
    listed["gate"] = ["glm-5.4", "kimi-k3"]
    await service.create({**GATE, "agents": ["opencode"]})
    params.update(provider="gate", model="kimi-k3")
    await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {"low": {"provider": "", "model": "glm-5.4"}}})
    await api_service.update_cli_params(host.manager, "main", "opencode", "model", "none")
    run = resolve_cluster_execution(profile, "low")
    assert (configured_cluster_tier(profile.cluster, "low").provider, run.provider, run.model) == ("", "gate", "glm-5.4")
    # That it lost another model does not make the tier choose the service.
    await service.update("gate", {"models": GATE["models"][:1]})
    assert configured_cluster_tier(profile.cluster, "low").provider == ""
    await service.delete("gate")
    assert configured_cluster_tier(profile.cluster, "low").model == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(("offer", "route", "own"), [
    ({"preset": "openrouter", "key": KEY}, "openrouter", "openrouter/auto"), ({**GATE, "name": "Groq"}, "groq", "groq/compound"),
])
async def test_models_that_a_service_names_after_itself_work_like_any_other(host, service, monkeypatch, offer, route, own):
    """To OpenCode a name that begins with its service is a full one, so it needs the service twice."""
    full, profile, params = f"{route}/{own}", host.manager.main_profile, host.params.opencode
    listed, known = {route: ["vendor/a", full, "alias"]}, {}
    monkeypatch.setattr("bot.agent_providers.choices.known_opencode_models", lambda **_: known)
    monkeypatch.setattr(api_service, "discover_deepseek_catalog", lambda *_: {})
    monkeypatch.setattr(api_service, "discover_opencode_catalog", lambda _cli, _folder, chosen: {
        "catalog_status": "ready", "selected_provider": chosen["provider"] or route,
        "model_options_by_provider": {route: [{"id": model, "reasoning_efforts": ["high"]} for model in listed[route]]},
    })
    profile.cli_type, host.opencode_keys = "opencode", {"own": "登出"}

    def used(session_id=None):
        args, _ = build_cli_args_from_config("opencode", "opencode", host.params, "hi", session_id=session_id)
        return args[args.index("--model") + 1]

    async def picked(change, model):
        params.update(provider=None, model=None, reasoning_effort=None)
        await change(model)
        return params["provider"], params["model"], used().replace("#", " ")

    def on_the_page(model):
        return api_service.update_opencode_selection(host.manager, "main", 1, provider=route, model=model, reasoning_effort=None)

    over_a_gateway = partial(api_service.update_cli_params, host.manager, "main", "opencode", "model")
    # The user's own configuration, before and after another service is connected. A list that was read
    # right after a change is shown, but not kept.
    seed(host.home, {".config/opencode/opencode.json": json.dumps({"model": full})})
    for name in listed[route]:
        launched = full if name == full else f"{route}/{name}"
        assert await picked(over_a_gateway, name) == (route, name, launched)
        assert await picked(over_a_gateway, f"{name}#high") == (route, name, f"{launched} high")
    params.update(provider=None, model=None, reasoning_effort=None)
    await service.create({**OTHER, "agents": ["opencode"]})
    assert used("ses_1") == full
    await service.delete("other")
    seed(host.home, {".config/opencode/opencode.json": "{}"})

    models, asked = [{"id": own, "context": 123_000, "efforts": ["low", "max"]}, "vendor/a"], {}
    made = await service.create({**offer, "models": models, "agents": ["deepseek", "opencode"]})
    entry = json.loads((host.home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))["providers"][route]
    # OpenCode knows both services, and for some of their models a protocol of its own.
    assert {model.get("package") for model in entry["models"].values()} == {entry.get("package")}
    # The service starts with it. Its depths are those of the configuration, but OpenCode knows OpenRouter's by itself.
    by_itself = route == "openrouter"
    assert await picked(on_the_page, None) == (route, full, full)
    offered = api_service.get_cli_params_payload(host.manager, "main", "opencode")["model_options_by_provider"][route]
    assert {item["id"]: item["reasoning_efforts"] for item in offered}[full] == (["high"] if by_itself else ["low", "max"])

    async def answer(**question):
        asked.update(question["cli_params"]["opencode"])
        return "", 1

    monkeypatch.setattr("bot.web.cli_prompt.run_cli_prompt_raw", answer)
    await ASK_AGENT(service, "opencode", get_provider_store().snapshot().providers[made["provider"]])
    assert (asked["provider"], asked["model"]) == (route, full)

    await service.set_default("opencode", made["provider"])
    params.update(provider=None, model=None, reasoning_effort=None)
    known.update(listed)
    assert (used("ses_1"), find_turn_service("opencode", params, str(host.home)).context_window) == (full, 123_000)
    for change, name in ((on_the_page, full), (over_a_gateway, full), (over_a_gateway, own)):
        assert await picked(change, name) == (route, full, full)
    assert find_turn_service("opencode", params, str(host.home)).context_window == 123_000

    for tier, selection in (
        ("low", {"cli_type": "opencode", "model": full}), ("high", {"cli_type": "deepseek", "provider": route, "model": own}),
    ):
        await api_service.update_cluster_config(host.manager, "main", {"tier_configs": {tier: selection}})
    runs = [resolve_cluster_execution(profile, tier) for tier in ("low", "high")]
    assert [(run.provider, run.model) for run in runs] == [(route, full), (route, own)]
    await service.update(made["provider"], {"models": ["vendor/a"]})
    left = full if by_itself else "vendor/a"
    assert (params["provider"], params["model"]) == (route, left)
    assert [configured_cluster_tier(profile.cluster, tier).model for tier in ("low", "high")] == [left, "vendor/a"]
    await service.delete(made["provider"])
    assert (params["provider"], [configured_cluster_tier(profile.cluster, tier).provider for tier in ("low", "high")]) == (None, ["", ""])


@pytest.mark.asyncio
async def test_an_open_opencode_chat_keeps_the_model_that_its_project_or_agent_names(host, service, monkeypatch):
    """In the order that the real OpenCode was seen to use."""
    folder = host.home / "work/project"
    folder.mkdir(parents=True)
    monkeypatch.setenv("OPENCODE_CONFIG", str(host.home / "mine.json"))
    await service.create({**GATE, "agents": ["opencode"]})

    def used(*extra_args, session_id="ses_1"):
        host.params.opencode["extra_args"] = list(extra_args)
        args, _ = build_cli_args_from_config(
            "opencode", "opencode", host.params, "hi", session_id=session_id, working_dir=str(folder),
        )
        return [value for name, value in zip(args, args[1:]) if name == "--model"]

    assert used() == ["gate/glm-5.4"]
    for name, content, model in (
        ("mine.json", '{"model": "x/one"}', "x/one"),
        ("work/opencode.json", '{"model": "x/two"}', "x/two"),
        ("work/project/opencode.jsonc", '{"model": "x/three"}', "x/three"),
        # OpenCode has a depth only for the model of an agent.
        ("work/.opencode/opencode.json", '{"model": "x/four#max"}', "x/four"),
        (".config/opencode/opencode.jsonc", json.dumps({"agent": {
            "build": {"model": "x/five", "variant": "max"}, "plan": {"model": "gate/glm-5.4#max"},
        }}), "x/five#max"),
        (".config/opencode/agent/build.md", "---\nmode: primary\nmodel: 'x/six#high'  # mine\n---\nmodel: x/none\n", "x/six#high"),
    ):
        seed(host.home, {name: content})
        assert used() == [model]
    assert used("--agent", "plan") == used("--agent=plan") == ["gate/glm-5.4#max"]
    turn = find_turn_service("opencode", host.params.opencode, str(folder))
    assert (turn.provider_id, turn.context_window) == ("gate", 300_000)
    # A new chat finds its model without any argument.
    assert used(session_id=None) == []
    # A folder that is closed to the user is no reason to fail.
    closed = folder / ".opencode"
    closed.mkdir(mode=0)
    try:
        assert used() == ["x/six#high"]
    finally:
        closed.chmod(0o700)


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", CONFIGS)
async def test_the_users_own_default_stays_on_offer_and_comes_back(host, service, agent_id):
    files = seed(host.home, CONFIGS[agent_id])
    before = agent_of(await service.overview(), agent_id)
    assert "replaced" not in before
    await service.create({**GATE, "agents": [agent_id]})

    chosen = agent_of(await service.set_default(agent_id, "gate"), agent_id)

    # The official account has its own place on the page, so only another service is listed.
    own = {name: before["default"][name] for name in ("label", "model")}
    assert chosen.get("replaced") == (None if agent_id == "codex" else own)
    returned = agent_of(await service.set_default(agent_id, ""), agent_id)
    assert (returned["default"], "replaced" in returned) == (before["default"], False)
    if agent_id == "claude":
        assert (host.home / ".claude/settings.json").read_text(encoding="utf-8") == files[".claude/settings.json"]


def test_what_the_user_wrote_into_an_empty_object_stays():
    text = '{\n  "providers": {\n    "gate": {\n      "models": {\n        // none yet\n      }\n    }\n  }\n}\n'
    for own in (text, text.replace("\n", "\r\n")):
        path = ("providers", "gate", "models", "glm-5.4")
        longer = jsonc.set_value(own, path, {"name": "GLM"})
        assert jsonc.loads(longer)["providers"]["gate"]["models"] == {"glm-5.4": {"name": "GLM"}}
        assert jsonc.delete_value(longer, path, prune_empty=True) == own


def test_the_harness_script_keeps_a_hand_made_patch_file_as_it_is():
    entry = shutil.which("dsh")
    runtime = resolve_dsh_runtime(entry) if entry else None
    if runtime is None or not shutil.which("node"):
        pytest.skip("An installed DeepSeek Harness is required: its YAML library edits the file")
    text = (
        "# my services\n- id: llm-pi-ai\n  config:\n    providers:\n      mine:   # keep\n        api: openai-completions\n"
        "        baseURL: 'https://mine.example/v1'\n\n- id: other\n  disabled: true\n"
    )
    document = documents.DshPatchDocument(Path("cordis.patch.yml"), lambda: runtime)
    route = ("llm-pi-ai", "providers", "gate")

    rows = (
        "        models:\n          - id: glm-5.4   # tuned\n            reasoningEfforts:\n              low: low\n"
        "          # - id: old\n        compat: {}\n"
    )
    listed = text.replace("        baseURL", rows + "        baseURL")
    for name, own in (("vendor/new:1", listed), ("glm-5.4", listed.replace("glm-5.4", "other"))):
        at = Edit("home", ("llm-pi-ai", "providers", "mine", "models", name), {"id": name, "contextWindow": 9})
        longer = document.change_text(own, [at])
        assert [line for line in longer.splitlines() if line not in own.splitlines()] == [
            f"          - id: {name}", "            contextWindow: 9",
        ]
        assert document.parse(longer)["llm-pi-ai"]["providers"]["mine"]["models"][1:] == [at.value]
        assert document.change_text(longer, [replace(at, value=MISSING)]) == own
    only = listed.replace("glm-5.4   # tuned", "glm-5.4").replace("          # - id: old\n", "")
    emptied = document.change_text(only, [replace(at, value=MISSING)])
    assert document.parse(emptied)["llm-pi-ai"]["providers"]["mine"]["models"] == []
    # A list in one line becomes one with a row in each, and what the user noted there stays.
    inline = text.replace("        baseURL", "        models: [{id: one}, # cheap\n          {id: two}] # mine\n        baseURL")
    longer = document.change_text(inline, [at])
    assert document.parse(longer)["llm-pi-ai"]["providers"]["mine"]["models"] == [{"id": "one"}, {"id": "two"}, at.value]
    assert [longer.count(note) for note in ("# keep", "# cheap", "# mine")] == [1, 1, 1]
    # The ID of a row can stand below its dash, and an editor on Windows ends every line in its own way.
    for own in (listed.replace("- id: glm-5.4   # tuned", "- # glm-5.4 - tuned\n            id: glm-5.4"), listed.replace("\n", "\r\n")):
        longer = document.change_text(own, [replace(at, path=(*at.path[:-1], "two"), value={"id": "two"})])
        assert document.parse(longer)["llm-pi-ai"]["providers"]["mine"]["models"][1:] == [{"id": "two"}]
        assert longer.count("\r\n") == (longer.count("\n") if "\r" in own else 0)
        assert document.change_text(longer, [Edit("home", (*at.path[:-1], "two"))]) == own

    added = document.change_text(text, [Edit("home", route, {"api": "openai-responses", "displayName": "中文: #"})])

    assert document.parse(added)["llm-pi-ai"]["providers"] == {
        "mine": {"api": "openai-completions", "baseURL": "https://mine.example/v1"},
        "gate": {"api": "openai-responses", "displayName": "中文: #"},
    }
    assert document.change_text(added, [Edit("home", route)]) == text
    with pytest.raises(ProviderError) as refused:
        document.change_text("- a: sk-secret\n b: 1", [Edit("home", route, {})])
    assert "sk-secret" not in str(refused.value)
