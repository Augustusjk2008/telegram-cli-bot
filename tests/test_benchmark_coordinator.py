from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from bot.benchmarks.adapters.fakes import write_fake_cli
from bot.benchmarks.coordinator import RunCoordinator
from bot.benchmarks.records import TargetSnapshot
from bot.benchmarks.store import BenchmarkStore
from bot.benchmarks.targets import Target, TargetChoice
from bot.cli_params import CliParamsConfig
from bot.models import BotProfile
from tests.benchmark_support import OWNER, permissions


@pytest.mark.asyncio
async def test_coordinator_runs_one_isolated_question_and_persists_answer_artifact(tmp_path, monkeypatch):
    answer = "ANSWER: 130.0, 22.4, 3.0, 124.9"
    events = [
        {"type": "thread.started", "thread_id": "fake"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ]
    cli = write_fake_cli(tmp_path, "codex", events=events)
    snapshot = TargetSnapshot("codex", "a"*64, "b"*64, "official", cli_version="1", effective_model="demo",
                              capabilities=("text", "native_image", "observed_tools"))
    target = Target(TargetChoice("codex"), snapshot, "standardized", str(cli), CliParamsConfig(), True)
    profile = BotProfile(alias="main", cli_type="codex", cli_path=str(cli), working_dir=str(tmp_path))
    manager = SimpleNamespace(get_profile=lambda alias: profile)
    store = BenchmarkStore(permissions(tmp_path), path=tmp_path / "benchmark.sqlite3")
    run = store.create_run(OWNER, "main", "legacy-24@1.0", [snapshot], request_key="coord", question_ids=["dials-0"])
    target_id = store.get_run(OWNER, run)["targets"][0]["id"]
    monkeypatch.setattr("bot.benchmarks.coordinator.revalidate", lambda _profile, candidate: target)
    coordinator = RunCoordinator(store, manager, max_concurrency=1)
    await asyncio.wait_for(coordinator.start(OWNER, run, {target_id: target}), timeout=10)
    detail = store.get_run(OWNER, run)
    assert detail["status"] == "completed"
    instance = detail["instances"][0]
    assert instance["status"] == "passed"
    artifacts = store.get_instance(OWNER, instance["id"])["artifacts"]
    assert {item["logical_name"] for item in artifacts} == {"response.txt"}
    assert store.read_artifact(OWNER, artifacts[0]["id"])[1].decode() == answer
