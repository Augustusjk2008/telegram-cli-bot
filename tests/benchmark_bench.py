"""A benchmark host over real processes of fake CLIs, for the checks before a run and the Web API."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bot.benchmarks import preflight, targets
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.permissions import BenchmarkPermissions
from bot.benchmarks.records import RunSettings
from bot.web.benchmark_host import BenchmarkHost
from tests.benchmark_fakes import write_checked_cli
from tests.benchmark_support import BANK, SUITE, permissions
from tests.test_agent_providers import host, seed  # noqa: F401

CLAUDE_HELP = """--print --output-format --verbose --model --effort --settings --include-partial-messages
--no-session-persistence --input-format --strict-mcp-config --tools --permission-mode --disable-slash-commands
--safe-mode --setting-sources"""
ACCOUNT = {"type": "chatgpt", "planType": "pro"}
MODELS = [
    {"model": name, "inputModalities": inputs, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
    for name, inputs in (("gpt-6.3-astra", ["text", "image"]), ("text-only", ["text"]))
]


@pytest.fixture
def bench(host, tmp_path, monkeypatch):  # noqa: F811
    """A benchmark host whose Codex and Claude are fakes. DeepSeek is not installed."""
    seed(host.home, {".codex/config.toml": 'model = "gpt-6.3-astra"\n', ".claude/settings.json": '{"model": "opus"}'})
    access = permissions(tmp_path)
    folder = tmp_path / "bin"
    folder.mkdir()
    clis = {}

    def install(kind, **options):
        clis[kind] = write_checked_cli(folder, kind, **options)

    def locate(_bot, kind):
        if kind not in clis:
            raise BenchmarkError("benchmark_cli_missing", f"未安装 {kind}")
        return str(clis[kind])

    def asked():
        logs = (folder / f"{cli.name}.log" for cli in clis.values())
        return [json.loads(line) for log in logs if log.exists() for line in log.read_text(encoding="utf-8").splitlines()]

    monkeypatch.setattr(targets, "_locate", locate)
    install("codex", account=ACCOUNT, models=MODELS)
    install("claude", help_text=CLAUDE_HELP)
    bot = host.manager.main_profile
    # Only the configuration of the CLIs decides, whatever a new Bot starts with.
    for kind, effort in (("codex", "reasoning_effort"), ("claude", "effort")):
        bot.cli_params.set_param(kind, "model", None)
        bot.cli_params.set_param(kind, effort, None)
    # Its working folder must not contain the temporary folders of the check.
    bot.working_dir = str(folder)

    async def check(*chosen, questions=None, **settings):
        return await preflight.check(bot, BANK, SUITE, questions, chosen, RunSettings(**settings))

    return SimpleNamespace(
        check=check, install=install, access=access, asked=asked, host=host, manager=host.manager,
        benchmarks=BenchmarkHost(BenchmarkPermissions(access.accounts, access.bots, host.manager), blocked=lambda: False),
    )
