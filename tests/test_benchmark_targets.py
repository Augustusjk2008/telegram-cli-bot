from __future__ import annotations

import os
import sqlite3
from dataclasses import replace

import pytest

from bot.benchmarks import targets
from bot.benchmarks.accounting import record_cost, record_quota, start_quota
from bot.benchmarks.adapters.commands import Command
from bot.benchmarks.adapters.protocol import Invocation
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import AttemptMetrics
from bot.benchmarks.targets import TargetChoice, resolve_target, revalidate
from bot.models import BotProfile
from tests.benchmark_fakes import acp_log, write_fake_acp_cli
from tests.test_agent_providers import GATE, OTHER, host, seed, service  # noqa: F401

CONFIG = 'model = "gpt-6.3-astra"\n'


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """A CLI that answers its version and nothing else."""
    path = tmp_path / "bin" / "cli"
    path.parent.mkdir()
    path.write_text("one", encoding="utf-8")

    async def inspect(command, _kind, _root):
        assert command[-1] == "--version"
        return "cli 1.2.3\n"
    monkeypatch.setattr(targets, "_locate", lambda _bot, _kind: str(path))
    monkeypatch.setattr(targets, "inspect_cli", inspect)
    return path


@pytest.mark.asyncio
@pytest.mark.parametrize("image", [True, False])
@pytest.mark.parametrize("profile", ["standardized", "existing"])
async def test_harness_target_has_no_tools_and_asks_which_input_its_model_reads(tmp_path, monkeypatch, host, profile, image):  # noqa: F811
    bot = BotProfile(alias="main", cli_type="deepseek", cli_path="dsh", working_dir=str(tmp_path))
    before = bot.cli_params.to_dict()
    fake = write_fake_acp_cli(tmp_path, image=image)
    monkeypatch.setattr(targets, "_locate", lambda _bot, _kind: str(fake))

    async def inspect(command, _kind, _root):
        if "--version" in command:
            return "dsh 0.2.2-rc.5\n"
        extra = "- id: tool-image\n  name: '@deepseek-ai/dsh-tool-image'\n" if "acp" in command else ""
        return (
            "- id: tool-bash\n  name: '@deepseek-ai/dsh-tool-bash'\n- id: agent-default-model\n"
            "  name: '@deepseek-ai/dsh-agent-default-model'\n- id: agent-instructions\n  name: 'x'\n"
            "- id: session-title-llm\n  name: 'x'\n" + extra
        )
    monkeypatch.setattr(targets, "inspect_cli", inspect)
    monkeypatch.setattr(targets, "discover_deepseek_catalog", lambda *args, **kwargs: {
        "status": "ready", "selectedProvider": "deepseek-official", "selectedModel": "deepseek-flash",
        "providers": [{"id": "deepseek-official", "defaultModel": "deepseek-flash"}],
    })
    target = await resolve_target(bot, TargetChoice("deepseek"), profile)
    assert target.route == ("deepseek-official", "deepseek-flash")
    assert target.snapshot.effective_model == "deepseek-flash"
    # A chat of the Harness is not in the quota curve either.
    assert target.priced and not target.uses_account
    expected = {"tool-bash", "tool-image", "session-title-llm"}
    assert set(target.disabled_rows) == (expected | {"agent-instructions"} if profile == "standardized" else expected)
    assert ("native_image" in target.snapshot.capabilities) is image
    assert [message["method"] for message in acp_log(fake)] == ["initialize"]
    assert revalidate(bot, target).snapshot == target.snapshot
    assert bot.cli_params.to_dict() == before


@pytest.mark.asyncio
async def test_target_changes_only_with_what_its_launch_reads(host, service, cli, tmp_path):  # noqa: F811
    seed(host.home, {".codex/config.toml": CONFIG})
    config = host.home / ".codex" / "config.toml"
    bot = host.manager.main_profile
    bot.cli_params.set_param("codex", "model", None)
    standardized = await resolve_target(bot, TargetChoice("codex"), "standardized")
    existing = await resolve_target(bot, TargetChoice("codex"), "existing")

    # The same content again, a folder Codex was opened in, another Bot folder and an unrelated service.
    config.unlink()
    config.write_text(CONFIG + '[projects."/tmp/other"]\ntrust_level = "trusted"\n', encoding="utf-8")
    os.utime(cli, (1, 1))
    await service.create({**OTHER, "agents": ["claude"]})
    elsewhere = replace(bot, working_dir=str(tmp_path / "elsewhere"))
    for target in (standardized, existing):
        assert revalidate(elsewhere, target).snapshot == target.snapshot

    # An isolated launch ignores the user's other settings. The existing profile does not.
    config.write_text(CONFIG + 'personality = "pragmatic"\n', encoding="utf-8")
    assert revalidate(bot, standardized).snapshot == standardized.snapshot
    with pytest.raises(BenchmarkError):
        revalidate(bot, existing)
    config.write_text('model = "gpt-6.2-sol"\n', encoding="utf-8")
    with pytest.raises(BenchmarkError):
        revalidate(bot, standardized)
    config.write_text(CONFIG, encoding="utf-8")
    cli.write_text("two", encoding="utf-8")
    with pytest.raises(BenchmarkError):
        revalidate(bot, standardized)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["codex", "claude"])
async def test_prices_and_quota_follow_the_service_like_a_chat(host, service, cli, kind):  # noqa: F811
    seed(host.home, {".codex/config.toml": CONFIG, ".claude/settings.json": '{"model": "opus"}'})
    bot = host.manager.main_profile
    account = await resolve_target(bot, TargetChoice(kind), "standardized")
    assert account.official and account.priced and account.uses_account
    await service.create({**GATE, "agents": [kind]})
    gate = await resolve_target(bot, TargetChoice(kind, provider="gate", model="glm-5.4"), "standardized")
    assert not (gate.official or gate.priced or gate.uses_account)
    assert await start_quota(gate, Command([], {}, "")) is None


@pytest.mark.asyncio
async def test_call_is_recorded_in_the_cost_and_quota_statistics(host, cli):  # noqa: F811
    from bot.cost_stats import close_cost_stats_service, get_cost_stats_service
    from bot.runtime_paths import get_cost_stats_db_path

    seed(host.home, {".codex/config.toml": CONFIG})
    target = await resolve_target(host.manager.main_profile, TargetChoice("codex"), "standardized")
    cost = {"model": "gpt-6.3-astra", "currency": "USD", "total": 0.5}
    call = {"run_id": "run_1", "alias": "main", "user": "alice"}
    await close_cost_stats_service()
    try:
        await record_cost(target, Invocation("completed", "", AttemptMetrics(), cost), attempt_id="attempt_1", **call)
        assert not get_cost_stats_db_path().exists()  # Off by default.
        await get_cost_stats_service().set_enabled("codex", True)
        await record_cost(target, Invocation("completed", "", AttemptMetrics(), cost), attempt_id="attempt_1", **call)
        await record_cost(target, Invocation("cancelled", "", AttemptMetrics(), {**cost, "is_partial": True}),
                          attempt_id="attempt_2", **call)
        with sqlite3.connect(get_cost_stats_db_path()) as db:
            rows = db.execute("SELECT provider,bot_alias,agent_id,user,model,amount,is_partial,conversation_id"
                              " FROM cost_events ORDER BY event_id").fetchall()
    finally:
        await close_cost_stats_service()
    assert rows == [
        ("codex", "main", "benchmark", "alice", "gpt-6.3-astra", 0.5, partial, "run_1") for partial in (0, 1)
    ]

    seen = []

    class Capture:
        async def record_once(self, **fields):
            seen.append(fields)
    await record_quota(target, Capture(), Invocation("completed", "", AttemptMetrics()))
    assert seen == [{"session_id": None}]
