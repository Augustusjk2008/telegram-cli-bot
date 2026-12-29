"""The Web API from the check to a deleted run, over fake CLIs."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from aiohttp.test_utils import TestClient, TestServer

from bot import runtime_paths
from bot.agent_providers.accounts import SIGNED_OUT, UNKNOWN, AccountStatus
from bot.benchmarks import coordinator
from bot.web import server as server_module
from bot.web.api_common import AuthContext
from bot.web.auth_store import CAP_CHAT_SEND, CAP_RUN_BENCHMARKS
from bot.web.server import WebApiServer
from tests.benchmark_bench import ACCOUNT, CLAUDE_HELP, MODELS, bench  # noqa: F401
from tests.benchmark_support import OWNER, SUITE
from tests.test_agent_providers import host  # noqa: F401

BODY = {"suite_id": SUITE, "question_ids": ["registers-0", "dials-0"], "targets": [{"cli_type": "codex"}]}
RUNS = "/api/benchmarks/runs"
PREFLIGHT = "/api/benchmarks/preflight"


@pytest_asyncio.fixture
async def api(bench, monkeypatch):  # noqa: F811
    """Call the API as ``api.auth``. Returns the status and the data, or the error code."""
    async def nothing(*_args):
        return None
    monkeypatch.setattr(server_module, "WEB_BASE_PATH", "")
    monkeypatch.setattr(coordinator.accounting, "start_quota", nothing)
    server = WebApiServer(bench.manager, host="127.0.0.1", port=8765, tunnel_service=SimpleNamespace(
        should_autostart=lambda: False, snapshot=dict, stop=nothing))
    server.benchmarks = bench.benchmarks
    state = SimpleNamespace(auth=AuthContext(user_id=1, token_used=True, account_id=OWNER, is_local_admin=True,
                                             capabilities={CAP_RUN_BENCHMARKS, CAP_CHAT_SEND}))
    monkeypatch.setattr(server, "_with_auth", AsyncMock(side_effect=lambda _request: state.auth))

    async with TestClient(TestServer(server._build_app())) as client:
        async def call(method, path, body=None):
            response = await client.request(method, path, json=body)
            answer = await response.json()
            return response.status, answer["data"] if response.status == 200 else answer["error"]["code"]
        state.call = call
        yield state
        await bench.benchmarks.close()


@pytest.mark.asyncio
async def test_a_run_from_its_check_to_its_deletion(bench, api):  # noqa: F811
    bench.install("codex", account=ACCOUNT, models=MODELS, events=[
        {"type": "thread.started", "thread_id": "fake"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": "ANSWER: 0,23,37,79"}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ])
    status, catalog = await api.call("GET", "/api/benchmarks/catalog")
    assert status == 200
    # The page offers the first one.
    assert [item["id"] for item in catalog["suites"]] == ["quick@1.1", "full@1.1", "space-facts@1.0"]
    assert [item["ladder"] for item in catalog["suites"]] == [False, True, False]
    families = {item["id"]: item for item in catalog["suites"][1]["families"]}
    assert (families["dials"]["unavailable"], families["dials"]["image"], len(families["dials"]["question_ids"])) == (None, True, 1)

    status, offered = await api.call("GET", "/api/benchmarks/clis")
    assert status == 200 and {kind: item["availability"] for kind, item in offered.items()} == {
        "codex": "available", "claude": "available", "deepseek": "missing"}
    assert set(offered["codex"]["params"]) == {"model", "reasoning_effort"}
    assert str(bench.host.home.parent) not in json.dumps(offered)

    status, checked = await api.call("POST", PREFLIGHT, BODY)
    assert status == 200 and checked["ready"] and checked["targets"][0]["resolved"]["model"] == "gpt-6.3-astra"
    # No folder of the host leaves it.
    assert str(bench.host.home.parent) not in json.dumps(checked)
    assert await api.call("GET", "/api/benchmarks/runs") == (200, {"runs": [], "more": False})
    assert await api.call("GET", "/api/benchmarks/runs/run_x") == (404, "benchmark_not_found")
    assert not runtime_paths.get_benchmark_db_path().exists()

    start = {"revision": checked["revision"]}
    status, run = await api.call("POST", RUNS, start)
    # A second click starts nothing new.
    assert status == 200 and await api.call("POST", RUNS, start) == (200, run)
    path = f"/api/benchmarks/runs/{run['id']}"

    async def finished():
        while (report := (await api.call("GET", path))[1])["finished_at"] is None:
            await asyncio.sleep(0.02)
        return report
    report = await asyncio.wait_for(finished(), 20)
    assert bench.asked().count("prompt") == 2
    first, second = report["instances"]
    assert (first["question_id"], first["status"], first["score"], first["output_tokens"]) == ("registers-0", "passed", 100, 4)
    assert (second["question_id"], second["status"]) == ("dials-0", "partial")
    assert "digest" not in json.dumps(report) and "owner" not in json.dumps(report)
    assert await api.call("GET", f"{path}?revision={report['revision']}") == (
        200, {"unchanged": True, "revision": report["revision"]})

    (listed,) = (await api.call("GET", "/api/benchmarks/runs"))[1]["runs"]
    assert listed["targets"][0]["counts"] == {"passed": 1, "partial": 1}
    assert listed["targets"][0]["results"] == [["passed", 1], ["partial", 1]]
    details = [(await api.call("GET", f"/api/benchmarks/instances/{item['id']}"))[1] for item in (first, second)]
    assert details[0]["answer"] == details[0]["question"]["expected"] == "ANSWER: 0,23,37,79"
    assert set(details[0]["checks"].values()) == {True} and not details[0]["question"]["images"]
    assert sorted(set(details[1]["checks"].values())) == [False, True]
    assert details[1]["question"]["images"][0].startswith("data:image/png;base64,iVBOR")

    # Others see nothing of it, whatever their rights.
    mine, other = api.auth, bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    api.auth = AuthContext(user_id=2, token_used=True, account_id=other, is_local_admin=True, capabilities=mine.capabilities)
    assert (await api.call("GET", "/api/benchmarks/runs"))[1]["runs"] == []
    for method, target, body in (("GET", path, None), ("GET", f"/api/benchmarks/instances/{first['id']}", None),
                                 ("POST", f"{path}/cancel", None), ("PATCH", path, {"pinned": True}), ("DELETE", path, None)):
        assert await api.call(method, target, body) == (404, "benchmark_not_found")

    # The owner keeps the results without the right to start another run.
    api.auth = mine.with_capabilities(set())
    assert (await api.call("PATCH", path, {"pinned": True}))[1]["pinned"] is True
    assert await api.call("DELETE", path) == (409, "benchmark_run_protected")
    assert (await api.call("PATCH", path, {"pinned": False}))[0] == 200
    assert await api.call("DELETE", path) == (200, {"id": run["id"]})
    assert await api.call("GET", path) == (404, "benchmark_not_found")


@pytest.mark.asyncio
async def test_a_run_is_resumed_with_another_version_and_keeps_its_answers(bench, api):  # noqa: F811
    def answers(text):
        return [{"type": "result", "subtype": "success", "result": text, "usage": {"input_tokens": 3, "output_tokens": 4}}]

    async def finished():
        while (report := (await api.call("GET", path))[1])["finished_at"] is None:
            await asyncio.sleep(0.02)
        return report

    def prompts(kind):
        log = bench.host.home.parent / "bin" / f"checked-{kind}.py.log"
        return log.read_text(encoding="utf-8").count("prompt")

    bench.install("codex", account=ACCOUNT, models=MODELS, events=[
        {"type": "thread.started", "thread_id": "fake"},
        {"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": "No idea."}},
        {"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 4}},
    ])
    questions = [{"suite_id": "quick@1.1", "question_ids": ["journal-0", "policy-3"]}, {"suite_id": SUITE, "question_ids": ["registers-0"]}]
    runs = []
    for plan in questions:
        _, checked = await api.call("POST", PREFLIGHT, {**plan, "targets": [{"cli_type": "codex"}, {"cli_type": "claude"}]})
        path = f"{RUNS}/{(await api.call('POST', RUNS, {'revision': checked['revision']}))[1]['id']}"
        runs.append(await asyncio.wait_for(finished(), 20))
    # Codex answered, although wrongly. Claude Code failed without a word.
    assert [run["resumable"] for run in runs] == [2, 0]
    assert await api.call("POST", f"{RUNS}/{runs[1]['id']}/resume") == (409, "benchmark_suite_retired")
    path = f"{RUNS}/{runs[0]['id']}"
    asked = prompts("codex")

    bench.install("claude", help_text=CLAUDE_HELP, events=answers("ANSWER: {}"), version="1.1.0")
    bench.host.account = AccountStatus(SIGNED_OUT)
    assert await api.call("POST", f"{path}/resume") == (409, "account_signed_out")
    bench.host.account = AccountStatus(UNKNOWN)
    status, resumed = await api.call("POST", f"{path}/resume")
    assert status == 200 and resumed["resumable"] == 0
    report = await asyncio.wait_for(finished(), 20)
    assert prompts("codex") == asked
    assert (report["status"], report["resumable"]) == ("completed", 0)
    assert [target["cli_version"] for target in report["targets"]] == ["1.2.3", "1.2.3 → 1.1.0"]
    assert await api.call("POST", f"{path}/resume") == (409, "benchmark_nothing_to_resume")
    api.auth = api.auth.with_capabilities({CAP_CHAT_SEND})
    assert (await api.call("POST", f"{path}/resume"))[0] == 403


@pytest.mark.asyncio
async def test_requests_take_names_only_and_errors_are_stable(bench, api):  # noqa: F811
    for changes in ({"targets": [{"cli_type": "claude", "cli_path": "/bin/sh"}]}, {"extra_args": ["--x"]},
                    {"settings": {"repetitions": 0}}, {"question_ids": "registers-0"}, {"suite_id": ["x"]},
                    {"targets": [{"cli_type": "claude", "model": "--settings=x"}]}, {"suite_id": "../x"}):
        assert await api.call("POST", PREFLIGHT, {**BODY, **changes}) == (400, "benchmark_invalid_selection"), changes
    status, checked = await api.call("POST", PREFLIGHT, BODY)
    for body in ({}, {"revision": 1}, {"revision": checked["revision"], "argv": []}):
        assert await api.call("POST", RUNS, body) == (400, "benchmark_invalid_selection")
    assert await api.call("POST", RUNS, {"revision": "x"}) == (409, "benchmark_preflight_expired")
    assert await api.call("GET", "/api/benchmarks/runs?limit=-1") == (400, "benchmark_invalid_selection")
    api.auth = api.auth.with_capabilities({CAP_CHAT_SEND})
    for path in (PREFLIGHT, RUNS):
        assert (await api.call("POST", path, BODY))[0] == 403
    assert (await api.call("GET", "/api/benchmarks/clis"))[0] == 403
    api.auth = AuthContext(user_id=3, token_used=True, account_id="guest", role="guest")
    for path in ("/api/benchmarks/catalog", "/api/benchmarks/runs"):
        assert await api.call("GET", path) == (403, "benchmark_forbidden")
    assert "prompt" not in bench.asked()
