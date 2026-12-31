"""What a check reports before a run, over real processes of fake CLIs. None of them may see a prompt."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from bot.agent_providers.accounts import SIGNED_OUT, AccountStatus
from bot.agent_providers.failures import CliFailure
from bot.agent_providers.health import get_provider_health
from bot.benchmarks import preflight
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.records import RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.targets import TargetChoice
from tests.benchmark_bench import ACCOUNT, CLAUDE_HELP, MODELS, bench  # noqa: F401
from tests.benchmark_support import BANK, OWNER, SUITE
from tests.test_agent_providers import GATE, host, service  # noqa: F401


def codes(issues):
    return [item.code for item in issues]


@pytest.mark.asyncio
async def test_plan_lists_the_questions_and_calls_of_the_run_without_sending_a_prompt(bench):  # noqa: F811
    chosen = [TargetChoice("codex"), TargetChoice("codex", model="text-only"), TargetChoice("claude")]
    plan = await bench.check(*chosen, repetitions=2)
    assert plan.ready and not any(report.warnings for report in plan.reports)
    assert [report.status for report in plan.reports] == ["limited"] * 3
    assert [report.calls for report in plan.reports] == [36, 18, 36] and plan.calls == 90
    assert {name: len(ids) for name, ids in plan.reports[1].unsupported.items()} == {"native_image": 12, "isolated_python": 3}
    assert "solid_drawing-0" in plan.reports[0].unsupported["isolated_workspace"]

    # One version and one account for both Codex targets, and nothing that could reach a model.
    assert sorted(entry for entry in bench.asked() if entry != "help") == [
        "account/read", "initialize", "initialized", "model/list", "version", "version",
    ]

    store = await bench.benchmarks.store()
    assert not store.database.path.exists()
    run = store.create_run(OWNER, SUITE, [target.snapshot for target in plan.targets],
                           request_key="one", settings=plan.settings)
    assert sum(item["status"] == "queued" for item in store.get_run(OWNER, run)["instances"]) == plan.calls


@pytest.mark.asyncio
async def test_a_target_that_cannot_run_blocks_the_plan_and_stays_in_it(bench):  # noqa: F811
    bench.host.account = AccountStatus(SIGNED_OUT)
    bench.install("codex", account=ACCOUNT, models=MODELS, rejects="--ignore-rules")
    plan = await bench.check(TargetChoice("claude"), TargetChoice("deepseek"), TargetChoice("codex"))
    assert not plan.ready
    assert [codes(report.problems) for report in plan.reports] == [
        ["account_signed_out"], ["benchmark_cli_missing"], ["cli_options_rejected"],
    ]
    bench.install("codex", account=None)
    plan = await bench.check(TargetChoice("codex", model="text-only"), questions=["exprlang-0"])
    assert codes(plan.reports[0].problems) == ["account_signed_out", "benchmark_unsupported"]


@pytest.mark.asyncio
async def test_what_cannot_be_confirmed_is_a_warning(bench, service):  # noqa: F811
    await service.create({**GATE, "agents": ["codex"]})
    get_provider_health().record("codex", "gate", CliFailure("balance", "", 402))
    bench.install("claude", help_text=CLAUDE_HELP.replace("--safe-mode", ""))
    plan = await bench.check(
        TargetChoice("codex", provider="official", model="gpt-nope"),
        TargetChoice("codex", provider="official", model="gpt-6.3-astra", effort="turbo"),
        TargetChoice("codex", provider="gate", model="glm-5.4", effort="low"),
        TargetChoice("codex", provider="gate", model="other"),
        TargetChoice("claude"),
    )
    assert plan.ready
    assert [codes(report.warnings) for report in plan.reports] == [
        ["model_unlisted"], ["effort_unlisted"], ["service_failed", "image_unverified"],
        ["model_unlisted", "service_failed", "image_unverified"], ["cli_options_unlisted"],
    ]
    assert "--safe-mode" in plan.reports[4].warnings[0].message
    # Without an image question it does not matter whether the model reads images.
    plan = await bench.check(TargetChoice("codex", provider="gate", model="glm-5.4"), questions=["registers-0"])
    assert codes(plan.reports[0].warnings) == ["service_failed"]


@pytest.mark.asyncio
async def test_host_and_budget_problems_block_the_plan(bench, monkeypatch):  # noqa: F811
    monkeypatch.setattr(preflight, "MIN_FREE_BYTES", 2**62)
    monkeypatch.setattr(type(BANK), "verify", lambda _self: (_ for _ in ()).throw(preflight.BankError("changed")))
    plan = await bench.check(TargetChoice("claude"), max_invocations=17)
    assert not plan.ready and codes(plan.problems) == ["bank_invalid", "disk_space_low", "budget_exceeded"]
    for chosen, questions in (([], None), ([TargetChoice("claude")] * 2, None), ([TargetChoice("claude")], ["nope"]),
                              ([TargetChoice("claude")], [])):
        with pytest.raises(BenchmarkError) as exc:
            await bench.check(*chosen, questions=questions)
        assert exc.value.status == 400


@pytest.mark.asyncio
async def test_projects_need_docker_and_a_recent_claude_code(bench, monkeypatch):  # noqa: F811
    state = "missing"
    monkeypatch.setattr(docker, "inspect", lambda: docker.Docker(state))
    chosen, settings = (TargetChoice("codex"), TargetChoice("claude")), RunSettings()

    async def check(*questions):
        return await preflight.check(BANK, "projects@1.0", questions, chosen, settings)

    for state in ("missing", "stopped", "no_linux", "no_image"):
        assert codes((await check("window-0")).problems) == [f"docker_{state}"]
    # A page is made without commands, so nothing but the CLI is needed.
    assert not (await check("landing-0")).problems
    state = "ready"
    plan = await check("window-0", "landing-0")
    assert not plan.problems and codes(plan.reports[1].problems) == ["cli_too_old"] and not plan.reports[0].problems
    bench.install("claude", help_text=f"{CLAUDE_HELP} --restricted --mcp-config --allowedTools")
    plan = await check("window-0", "landing-0")
    assert plan.ready and plan.calls == 4 and not any(report.warnings for report in plan.reports)
    # A program is an answer like any other, and only its check runs in a container.
    state = "no_image"
    plan = await preflight.check(BANK, "summit@1.0", ["scales-0", "kiln-0"], chosen, settings)
    assert codes(plan.problems) == ["docker_no_image"] and not plan.ready
    assert (await preflight.check(BANK, "summit@1.0", ["kiln-0", "news-0"], chosen, settings)).ready
    # All other questions work with an older version as before.
    bench.install("claude", help_text=CLAUDE_HELP)
    assert (await bench.check(TargetChoice("claude"))).ready
    assert "prompt" not in bench.asked()


@pytest.mark.asyncio
async def test_a_revision_starts_only_what_was_checked(bench, monkeypatch):  # noqa: F811
    benchmarks, started = bench.benchmarks, []

    async def start(owner, run_id, chosen):
        started.append((owner, run_id, [target.snapshot.effective_model for target in chosen.values()]))
    monkeypatch.setattr(benchmarks, "start", start)

    async def checked(*chosen):
        return await benchmarks.preflight(OWNER, SUITE, ["registers-0"], chosen, RunSettings())

    assert (await checked(TargetChoice("deepseek")))["revision"] is None
    revision = (await checked(TargetChoice("codex"), TargetChoice("claude")))["revision"]
    run = await benchmarks.start_checked(OWNER, revision)
    assert await benchmarks.start_checked(OWNER, revision) == run
    assert started == [(OWNER, run, ["gpt-6.3-astra", "opus"])] * 2

    async def refused(code, *, owner=OWNER):
        with pytest.raises(BenchmarkError) as exc:
            await benchmarks.start_checked(owner, revision)
        assert exc.value.code == code

    await refused("benchmark_preflight_expired", owner="someone")
    # A changed configuration needs a new check, also after it has changed back.
    config = bench.host.home / ".codex" / "config.toml"
    config.write_text('model = "gpt-6.2-sol"\n', encoding="utf-8")
    await refused("benchmark_target_changed")
    config.write_text('model = "gpt-6.3-astra"\n', encoding="utf-8")
    await refused("benchmark_preflight_expired")

    revision = (await checked(TargetChoice("claude")))["revision"]
    later = time.monotonic() + 601
    monkeypatch.setattr("bot.web.benchmark_host.time", SimpleNamespace(monotonic=lambda: later))
    await refused("benchmark_preflight_expired")
    store = await benchmarks.store()
    assert [item["id"] for item in store.list_runs(OWNER)] == [run]
