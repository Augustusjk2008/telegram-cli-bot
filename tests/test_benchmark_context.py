"""Long texts: which models are asked, and that every CLI passes on the whole text."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from bot.agent_providers import launch
from bot.agent_providers.store import get_provider_store
from bot.benchmarks import preflight, targets
from bot.benchmarks.adapters.commands import build_command
from bot.benchmarks.context import too_long_for, window_of
from bot.benchmarks.contracts import QuestionInput
from bot.benchmarks.records import RunSettings
from bot.benchmarks.targets import TargetChoice, resolve_target
from bot.benchmarks.workspace import workspace
from tests.benchmark_bench import bench  # noqa: F401
from tests.benchmark_support import BANK
from tests.test_agent_providers import GATE, host, seed, service  # noqa: F401
from tests.test_benchmark_adapters import claude_events, codex_events, deepseek_events, finish, target

SHORT, LONG = QuestionInput("What is shown?", ()), QuestionInput("module a\n" * 20_000, ())
# Orbit assumes 200,000 tokens for the one that nobody describes, and says so to the CLIs.
UNKNOWN, STATED = "mystery-1", "stated-1"
SERVED = {**GATE, "models": [{"id": UNKNOWN}, {"id": STATED, "context": 300_000}]}


async def linked(service, *agents) -> str:  # noqa: F811
    await service.create({**SERVED, "agents": list(agents)})
    return next(iter(get_provider_store().snapshot().providers))


def launched(asked, inputs):
    with workspace() as root:
        command = build_command(asked, inputs, root)
        files = {name: json.loads(open(command.argv[command.argv.index(name) + 1], encoding="utf-8").read())
                 for name in ("--settings", "--patch") if name in command.argv}
        assert command.least_input == (50_400 if inputs is LONG else 0)
        return command, files


@pytest.mark.asyncio
async def test_codex_and_claude_neither_refuse_nor_summarize_a_long_text(bench, service):  # noqa: F811
    gate = await linked(service, "codex", "claude")
    codex = await resolve_target(TargetChoice("codex"), "standardized")
    assert {"model_context_window=1000000", "model_auto_compact_token_limit=1000000"} <= set(launched(codex, LONG)[0].argv)
    assert "model_context_window" not in " ".join(launched(codex, SHORT)[0].argv)

    async def sizes(model, inputs):
        command, files = launched(await resolve_target(TargetChoice("claude", gate, model), "standardized"), inputs)
        env = files["--settings"]["env"]
        assert env["ANTHROPIC_BASE_URL"] == "https://gate.example"
        return command.env.get("DISABLE_COMPACT"), env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"]

    # A name that the service does not list has the assumed size too.
    assert await sizes(UNKNOWN, LONG) == await sizes("typed-by-hand", LONG) == ("1", "1000000")
    # What somebody has stated stays, and so does everything about the other questions.
    assert await sizes(STATED, LONG) == ("1", "300000")
    assert await sizes(UNKNOWN, SHORT) == (None, "200000")


@pytest.mark.asyncio
async def test_harness_and_opencode_neither_refuse_nor_summarize_a_long_text(host, service):  # noqa: F811
    gate = await linked(service, "deepseek", "opencode")

    def asked(kind, model):
        route = launch.get_adapter(kind).route_id(get_provider_store().snapshot().providers[gate])
        found = target(kind, model=model, route=(route, model))
        return replace(found, snapshot=replace(found.snapshot, provider_identity=route))

    def patch(model, inputs):
        rows = launched(asked("deepseek", model), inputs)[1]["--patch"]
        return {row["id"]: row["config"] for row in rows if row["id"] in ("compaction-basic", "llm-pi-ai")}

    assert patch(UNKNOWN, SHORT) == {}
    assert patch(STATED, LONG) == {"compaction-basic": {"auto": False}}
    changed = patch(UNKNOWN, LONG)["llm-pi-ai"]
    before = launch.get_adapter("deepseek")._effective(launch.get_adapter("deepseek").read(), "llm-pi-ai")
    (route, entry), = changed["providers"].items()
    assert {row["id"]: row["contextWindow"] for row in entry["models"]} == {UNKNOWN: 1_000_000, STATED: 300_000}
    assert {**entry, "models": None} == {**before["providers"][route], "models": None}

    def settings(model, inputs):
        return json.loads(launched(asked("opencode", model), inputs)[0].env["OPENCODE_CONFIG_CONTENT"])

    assert "compaction" not in settings(UNKNOWN, SHORT)
    for model, limit in ((UNKNOWN, 1_000_000), (STATED, None)):
        found = settings(model, LONG)
        assert found["compaction"] == {"auto": False}
        assert found["providers"][gate]["models"][model]["limit"].get("context") == limit


@pytest.mark.asyncio
async def test_a_size_that_the_user_wrote_down_counts_and_stays(host, service, monkeypatch):  # noqa: F811
    own = {"settings": {"baseURL": "https://gate.example/v1"}, "models": {UNKNOWN: {"limit": {"context": 64_000}}}}
    seed(host.home, {".config/opencode/opencode.json": json.dumps({"providers": {"gate": own}})})
    assert window_of("opencode", "gate", UNKNOWN) == 64_000
    assert await linked(service, "opencode") == "gate"
    assert (window_of("opencode", "gate", UNKNOWN), window_of("opencode", "gate", STATED)) == (64_000, 300_000)
    found = target("opencode", model=UNKNOWN, route=("gate", UNKNOWN))
    found = replace(found, snapshot=replace(found.snapshot, provider_identity="gate"))
    launch_settings = json.loads(launched(found, LONG)[0].env["OPENCODE_CONFIG_CONTENT"])
    assert "context" not in launch_settings["providers"]["gate"]["models"][UNKNOWN]["limit"]

    rows = {"providers": {"mine": {"baseURL": "https://mine.example", "models": [{"id": UNKNOWN, "contextWindow": 64_000}]}}}
    monkeypatch.setattr(launch.get_adapter("deepseek"), "_effective", lambda _documents, _entry: rows)
    assert window_of("deepseek", "mine", UNKNOWN) == 64_000 and window_of("deepseek", "mine", STATED) is None


def test_antigravity_gets_a_long_text_where_it_does_not_cut_it():
    def asked(inputs):
        with workspace() as root:
            command = build_command(target("antigravity"), inputs, root)
            return json.loads(command.payload)["message"]["content"], (root / "work/.agents/agents/orbit-benchmark.md").read_text(encoding="utf-8")

    message, agent = asked(LONG)
    assert LONG.prompt in agent and len(message) < 100
    message, agent = asked(SHORT)
    assert message == SHORT.prompt and SHORT.prompt not in agent


@pytest.mark.asyncio
async def test_a_long_text_goes_only_to_a_model_that_can_take_it(bench, service, monkeypatch):  # noqa: F811
    gate = await linked(service, "codex")
    seed(bench.host.home, {".codex/models_cache.json": json.dumps({"models": [
        {"slug": "gpt-6.3-astra", "context_window": 272_000, "max_context_window": 872_000}, {"slug": "text-only", "context_window": 128_000},
    ]})})
    chosen = [TargetChoice("codex"), TargetChoice("codex", model="text-only"), TargetChoice("codex", gate, STATED),
              TargetChoice("codex", gate, UNKNOWN), TargetChoice("claude", model="claude-haiku-4-5")]
    plan = await preflight.check(BANK, "attention@1.0", None, chosen, RunSettings())
    assert plan.ready
    assert [report.calls for report in plan.reports] == [9, 3, 6, 9, 3]
    assert plan.reports[2].unsupported == {"context_400k": ["tarn-400k-0", "tarn-400k-1", "tarn-400k-2"]}
    assert ["context_unverified" in [issue.code for issue in report.warnings] for report in plan.reports] == [False, False, False, True, False]

    # Only the vendor's own words say that a model itself is too small.
    assert too_long_for("claude-haiku-4-5", "context_400k") and not too_long_for("claude-haiku-4-5", "context_64k")
    assert not too_long_for(STATED, "context_400k") and not too_long_for("claude-haiku-4-5", "native_image")
    assert window_of("opencode", "elsewhere", "nobody-knows") is None
    # The smaller one of what the service and the vendor say.
    for size, window in ((128_000, 128_000), (900_000, 200_000)):
        monkeypatch.setattr("bot.benchmarks.context.get_opencode_model_context_window", lambda *_, size=size: size)
        assert window_of("opencode", "elsewhere", "claude-haiku-4-5") == window
    assert targets.CAPABILITIES[-3:] == ("context_64k", "context_200k", "context_400k")


@pytest.mark.parametrize(("kind", "events"), [("codex", codex_events()), ("claude", claude_events()), ("deepseek", deepseek_events())])
def test_an_answer_to_a_shortened_text_is_not_graded(kind, events):
    assert finish(target(kind), events).status == "completed"
    found = finish(target(kind), events, least_input=4)
    assert (found.status, found.metrics.error_code) == ("cli_error", "context_shortened")


def test_only_a_count_that_the_service_gives_can_prove_a_shortened_text():
    def asked(*usages):
        steps = [{"type": "status", "phase": "step_end", "turn": 1, "step": number, "usage": usage} for number, usage in enumerate(usages)]
        events = deepseek_events()
        found = finish(target("deepseek"), [*events[:2], *steps, *events[3:]], least_input=50_400)
        return found.metrics.error_code, found.metrics.input_tokens, found.metrics.usage_complete

    whole, part = {"inputTokens": 60_000, "outputTokens": 4}, {"inputTokens": 30_000, "outputTokens": 4}
    assert asked(whole, part) == (None, 90_000, True)
    # The parts of an answer that went on read the text again each time.
    assert asked(part, part) == ("context_shortened", 60_000, True)
    assert asked({"inputTokens": 300}) == ("context_shortened", 300, False)
    # Some services count nothing.
    assert asked({"inputTokens": 0, "outputTokens": 4}) == asked({}) == (None, None, False)


def test_text_from_the_cache_counts_as_input():
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 50_000, "cache_read_input_tokens": 400, "output_tokens": 4}
    found = finish(target("claude"), claude_events(usage=usage), least_input=50_400)
    assert (found.status, found.metrics.input_tokens, found.metrics.cached_input_tokens) == ("completed", 50_402, 400)


@pytest.mark.parametrize("message", [
    "Prompt is too long", "This model's maximum context length is 200000 tokens.", "Input is too long for requested model.",
    "input length and `max_tokens` exceed context limit: 190000 + 32000 > 200000", "Your request exceeded model token limit: 262144",
    "The input token count (1200000) exceeds the maximum number of tokens allowed (1048576).",
])
def test_a_text_that_does_not_fit_is_not_a_wrong_answer(message):
    events = claude_events(message, is_error=True, subtype="error_during_execution")
    for least, code in ((4, "context_refused"), (0, "cli_failed")):
        found = finish(target("claude"), events, code=1, least_input=least)
        assert (found.status, found.metrics.error_code) == ("cli_error", code)
