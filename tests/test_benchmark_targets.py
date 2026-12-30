from __future__ import annotations

import os
import sqlite3
from dataclasses import asdict

import pytest

from bot.benchmarks import targets
from bot.benchmarks.accounting import record_cost, record_quota, start_quota
from bot.benchmarks.adapters.commands import Command
from bot.benchmarks.adapters.protocol import Invocation
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import AttemptMetrics
from bot.benchmarks.targets import TargetChoice, renew, resolve_target, stored_target
from tests.benchmark_fakes import acp_log, write_fake_acp_cli
from tests.test_agent_providers import GATE, OTHER, host, seed, service  # noqa: F401

CONFIG = 'model = "gpt-6.3-astra"\n'


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """A CLI that answers its version and nothing else."""
    path = tmp_path / "bin" / "cli"
    path.parent.mkdir()
    path.write_text("1.2.3", encoding="utf-8")

    async def inspect(command, _kind, _root):
        assert command[-1] == "--version"
        return f"cli {path.read_text(encoding='utf-8')}\n"
    monkeypatch.setattr(targets, "_locate", lambda _kind: str(path))
    monkeypatch.setattr(targets, "inspect_cli", inspect)
    return path


@pytest.mark.asyncio
@pytest.mark.parametrize("image", [True, False])
@pytest.mark.parametrize("profile", ["standardized", "existing"])
async def test_harness_target_has_no_tools_and_asks_which_input_its_model_reads(tmp_path, monkeypatch, host, profile, image):  # noqa: F811
    fake = write_fake_acp_cli(tmp_path, image=image)
    monkeypatch.setattr(targets, "_locate", lambda _kind: str(fake))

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
    target = await resolve_target(TargetChoice("deepseek"), profile)
    assert target.route == ("deepseek-official", "deepseek-flash")
    assert target.snapshot.effective_model == "deepseek-flash"
    # A chat of the Harness is not in the quota curve either.
    assert target.priced and not target.uses_account
    expected = {"tool-bash", "tool-image", "session-title-llm"}
    assert set(target.disabled_rows) == (expected | {"agent-instructions"} if profile == "standardized" else expected)
    assert ("native_image" in target.snapshot.capabilities) is image
    assert [message["method"] for message in acp_log(fake)] == ["initialize"]
    assert (await renew(target)).snapshot == target.snapshot


@pytest.mark.asyncio
async def test_target_changes_only_with_what_its_launch_reads(host, service, cli, tmp_path, monkeypatch):  # noqa: F811
    seed(host.home, {".codex/config.toml": CONFIG})
    config = host.home / ".codex" / "config.toml"
    standardized = await resolve_target(TargetChoice("codex"), "standardized")
    existing = await resolve_target(TargetChoice("codex"), "existing")

    # The same content again, a folder Codex was opened in and an unrelated service.
    config.unlink()
    config.write_text(CONFIG + '[projects."/tmp/other"]\ntrust_level = "trusted"\n', encoding="utf-8")
    os.utime(cli, (1, 1))
    await service.create({**OTHER, "agents": ["claude"]})
    for target in (standardized, existing):
        assert (await renew(target)).snapshot == target.snapshot

    # An isolated launch ignores the user's other settings. The existing profile does not.
    config.write_text(CONFIG + 'personality = "pragmatic"\n', encoding="utf-8")
    assert (await renew(standardized)).snapshot == standardized.snapshot
    with pytest.raises(BenchmarkError):
        await renew(existing)

    # Another version is the same target, also where it has changed the user's settings. Another model is not.
    cli.write_text("1.1.0", encoding="utf-8")
    for target in (standardized, existing):
        renewed = await renew(target)
        assert renewed.snapshot.cli_version == "1.1.0" and renewed.snapshot.fingerprint == target.snapshot.fingerprint
        assert (await renew(renewed)).snapshot == renewed.snapshot
    # A version that knows another window for the model does not stop a run.
    cli.write_text("1.2.0", encoding="utf-8")
    monkeypatch.setattr("bot.benchmarks.targets.window_of", lambda *_: 100_000)
    assert "context_400k" not in (await resolve_target(target.choice, target.profile)).snapshot.capabilities
    renewed = await renew(renewed)
    assert (renewed.snapshot.cli_version, renewed.snapshot.capabilities) == ("1.2.0", target.snapshot.capabilities)
    config.write_text('model = "gpt-6.2-sol"\n', encoding="utf-8")
    for target in (standardized, renewed):
        with pytest.raises(BenchmarkError):
            await renew(target)


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [
    TargetChoice("codex"), TargetChoice("codex", effort="high"), TargetChoice("codex", "gate", "glm-5.4", "low"),
    TargetChoice("claude"), TargetChoice("claude", "official", "claude-opus-5-6", "max"),
])
async def test_a_recorded_target_is_found_again_after_the_usual_choice_has_changed(host, service, cli, choice):  # noqa: F811
    seed(host.home, {".codex/config.toml": CONFIG, ".claude/settings.json": '{"model": "opus"}'})
    await service.create({**GATE, "agents": ["codex", "claude"]})
    snapshot = (await resolve_target(choice, "standardized")).snapshot
    seed(host.home, {".codex/config.toml": 'model = "gpt-6.2-sol"\n', ".claude/settings.json": '{"model": "sonnet"}'})
    cli.write_text("2.0.0", encoding="utf-8")
    again, fingerprint = stored_target({**asdict(snapshot), "id": "target_1"})
    assert (await resolve_target(again, "standardized")).snapshot.fingerprint == fingerprint == snapshot.fingerprint


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["codex", "claude"])
async def test_prices_and_quota_follow_the_service_like_a_chat(host, service, cli, kind):  # noqa: F811
    seed(host.home, {".codex/config.toml": CONFIG, ".claude/settings.json": '{"model": "opus"}'})
    account = await resolve_target(TargetChoice(kind), "standardized")
    assert account.official and account.priced and account.uses_account
    await service.create({**GATE, "agents": [kind]})
    gate = await resolve_target(TargetChoice(kind, provider="gate", model="glm-5.4"), "standardized")
    assert not (gate.official or gate.priced or gate.uses_account)
    assert await start_quota(gate, Command([], {}, "")) is None


@pytest.mark.asyncio
async def test_call_is_recorded_in_the_cost_and_quota_statistics(host, cli):  # noqa: F811
    from bot.cost_stats import close_cost_stats_service, get_cost_stats_service
    from bot.runtime_paths import get_cost_stats_db_path

    seed(host.home, {".codex/config.toml": CONFIG})
    target = await resolve_target(TargetChoice("codex"), "standardized")
    cost = {"model": "gpt-6.3-astra", "currency": "USD", "total": 0.5}
    call = {"run_id": "run_1", "user": "alice"}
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
        ("codex", "@benchmark", "benchmark", "alice", "gpt-6.3-astra", 0.5, partial, "run_1") for partial in (0, 1)
    ]

    seen = []

    class Capture:
        async def record_once(self, **fields):
            seen.append(fields)
    await record_quota(target, Capture(), Invocation("completed", "", AttemptMetrics()))
    assert seen == [{"session_id": None}]
