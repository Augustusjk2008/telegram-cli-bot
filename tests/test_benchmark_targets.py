from __future__ import annotations

import pytest

from bot.benchmarks.targets import TargetChoice, resolve_target
from bot.models import BotProfile


@pytest.mark.asyncio
@pytest.mark.parametrize("profile,expected_disabled", [("standardized", True), ("existing", False)])
async def test_target_preflight_is_read_only_and_dsh_policy_is_profile_specific(tmp_path, monkeypatch, profile, expected_disabled):
    bot = BotProfile(alias="main", cli_type="deepseek", cli_path="dsh", working_dir=str(tmp_path))
    before = bot.cli_params.to_dict()
    fake = tmp_path / "dsh"
    fake.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("bot.benchmarks.targets._locate", lambda _bot, _kind: str(fake))
    async def inspect(command, _kind, _root):
        if "--version" in command:
            return "dsh 0.2.2-rc.5\n"
        return "- id: tool-bash\n  name: '@deepseek-ai/dsh-tool-bash'\n- id: agent-default-model\n  name: '@deepseek-ai/dsh-agent-default-model'\n"
    monkeypatch.setattr("bot.benchmarks.targets.inspect_cli", inspect)
    monkeypatch.setattr("bot.benchmarks.targets.discover_deepseek_catalog", lambda *args, **kwargs: {
        "status": "ready", "selectedProvider": "deepseek-official", "selectedModel": "deepseek-flash",
        "selectedEffort": "high", "providers": [{
            "id": "deepseek-official", "defaultModel": "deepseek-flash", "defaultReasoningEffort": "high",
        }],
    })
    target = await resolve_target(bot, TargetChoice("deepseek"), profile)
    assert target.snapshot.cli_type == "deepseek"
    assert target.snapshot.provider_identity == "deepseek-official"
    assert target.snapshot.effective_model == "deepseek-flash"
    assert bool(target.disabled_rows) is expected_disabled
    assert bot.cli_params.to_dict() == before
