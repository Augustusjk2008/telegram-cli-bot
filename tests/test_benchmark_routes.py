"""The Web API from the check to a deleted run, over fake CLIs."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from aiohttp.test_utils import TestClient, TestServer

from bot import runtime_paths
from bot.agent_providers.accounts import SIGNED_OUT, UNKNOWN, AccountStatus
from bot.benchmarks import coordinator
from bot.benchmarks.artifacts import Artifact
from bot.benchmarks.graders import grade
from bot.benchmarks.records import RunSettings
from bot.benchmarks.sandbox import docker
from bot.benchmarks.targets import CAPABILITIES
from bot.web import server as server_module
from bot.web.api_common import AuthContext
from bot.web.auth_store import CAP_CHAT_SEND, CAP_RUN_BENCHMARKS
from bot.web.server import WebApiServer
from tests.benchmark_bench import ACCOUNT, CLAUDE_HELP, MODELS, bench  # noqa: F401
from tests.benchmark_support import OWNER, SUITE, TARGET, completed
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
        state.call, state.client = call, client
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
    assert [(item["id"], item["points"]) for item in catalog["suites"]] == [
        ("quick@1.1", 0), ("reasoning@1.0", 10_000), ("coding@1.0", 10_000), ("seeing@1.0", 10_000), ("instructions@1.0", 10_000),
        ("knowledge@1.0", 10_000), ("attention@1.0", 10_000), ("design@1.0", 5_000),
        ("summit@1.1", 10_000), ("all@1.3", 0)]
    families = {item["id"]: item for item in catalog["suites"][3]["families"]}
    assert (families["dials"]["unavailable"], families["dials"]["image"], len(families["dials"]["question_ids"])) == (None, True, 1)

    status, offered = await api.call("GET", "/api/benchmarks/clis")
    assert status == 200 and {kind: item["availability"] for kind, item in offered.items()} == {
        "codex": "available", "claude": "available", "deepseek": "missing", "antigravity": "missing", "opencode": "missing"}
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

    # Others see all of it, and without the right to run evaluations they change nothing.
    seen = [await api.call("GET", route) for route in (RUNS, path, f"/api/benchmarks/instances/{first['id']}", "/api/benchmarks/ladder")]
    mine, other = api.auth, bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    api.auth = AuthContext(user_id=2, token_used=True, account_id=other, capabilities={CAP_CHAT_SEND})
    assert seen == [await api.call("GET", route) for route in (RUNS, path, f"/api/benchmarks/instances/{first['id']}", "/api/benchmarks/ladder")]
    entry = f"/api/benchmarks/ladder/targets/{report['targets'][0]['id']}"
    for method, target, body in (("POST", f"{path}/cancel", None), ("PATCH", path, {"pinned": True}), ("DELETE", path, None),
                                 ("PUT", entry, {"accept_unanswered": True}), ("DELETE", entry, None),
                                 ("PUT", f"/api/benchmarks/instances/{first['id']}/rating", {"score": 1})):
        assert (await api.call(method, target, body))[0] == 403
    assert (await api.call("GET", path))[1] == report

    # With it they treat the run like their own.
    api.auth = api.auth.with_capabilities(mine.capabilities)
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
    for body in ({"session": "old"}, {"mode": "same"}, {"concurrency": 0}, {"concurrency": "2"},
                 {"instance_ids": []}, {"instance_ids": "x"}, {"instance_ids": [1]}):
        assert (await api.call("POST", f"{path}/resume", body))[0] == 400
    first, second = (item for item in (await finished())["instances"] if "continuable" in item)
    status, resumed = await api.call("POST", f"{path}/resume", {"session": "same", "concurrency": 2, "instance_ids": [second["id"]]})
    assert status == 200 and resumed["resumable"] == 0 and resumed["settings"]["concurrency"] == 2
    report = await asyncio.wait_for(finished(), 20)
    # The other question waits as it was.
    assert [item for item in report["instances"] if "continuable" in item] == [first]
    assert (await api.call("POST", f"{path}/resume"))[0] == 200
    report = await asyncio.wait_for(finished(), 20)
    assert prompts("codex") == asked
    assert (report["status"], report["resumable"]) == ("completed", 0)
    assert [target["cli_version"] for target in report["targets"]] == ["1.2.3", "1.2.3 → 1.1.0"]
    assert await api.call("POST", f"{path}/resume") == (409, "benchmark_nothing_to_resume")
    api.auth = api.auth.with_capabilities({CAP_CHAT_SEND})
    assert (await api.call("POST", f"{path}/resume"))[0] == 403


@pytest.mark.asyncio
async def test_a_page_is_shown_apart_from_orbit_and_has_one_score_for_everybody(bench, api):  # noqa: F811
    store, page = await bench.benchmarks.store(), "<!doctype html><title>鹈鹕</title><script>1</script>"
    run = store.create_run(OWNER, "projects@1.0", [replace(TARGET, capabilities=CAPABILITIES)], request_key="page",
                           question_ids=["pelican-0"], settings=RunSettings())
    instance = store.get_run(OWNER, run)["instances"][0]["id"]
    path = f"/api/benchmarks/instances/{instance}"
    assert await api.call("GET", f"{path}/work") == (404, "benchmark_not_found")
    material = store.bank.grading(store.bank.question("projects@1.0", "pelican-0"))
    store.finish_attempt(store.claim_attempt(OWNER, run, instance), grade(material, page.encode()),
                         artifacts=[Artifact("index.html", page.encode())])

    response = await api.client.get(f"{path}/work")
    policy = response.headers["Content-Security-Policy"]
    assert (response.status, response.content_type, await response.text()) == (200, "text/html", page)
    # Opened by itself it must be as harmless as in the frame of the page.
    assert "sandbox allow-scripts;" in policy and "allow-same-origin" not in policy
    assert "default-src 'none'" in policy and "connect-src" not in policy and "http" not in policy
    assert (await api.call("GET", path))[1]["has_work"] is True

    for body in ({"score": 101}, {"score": "9"}, {"score": True}, {}, {"score": 5, "owner": "x"}):
        assert await api.call("PUT", f"{path}/rating", body) == (400, "benchmark_invalid_selection")
    assert await api.call("PUT", f"{path}/rating", {"score": 88}) == (200, {"id": instance})
    assert (await api.call("GET", path))[1]["score"] == 88
    assert [(item["id"], item["score"]) for item in (await api.call("GET", "/api/benchmarks/works"))[1]["works"]] == [(instance, 88)]
    mine, other = api.auth, bench.access.accounts.create_admin("admin", "demo-pw").account.account_id
    api.auth = AuthContext(user_id=2, token_used=True, account_id=other, is_local_admin=True, capabilities=mine.capabilities)
    assert (await api.client.get(f"{path}/work")).status == 200
    assert await api.call("PUT", f"{path}/rating", {"score": 60}) == (200, {"id": instance})
    api.auth = mine
    assert [item["score"] for item in (await api.call("GET", "/api/benchmarks/works"))[1]["works"]] == [60]


@pytest.mark.asyncio
async def test_what_projects_need_is_downloaded_once_and_ends_with_the_host(bench, api, monkeypatch):  # noqa: F811
    pulls, state = [], "no_image"

    def pull(stopped):
        nonlocal state
        pulls.append(stopped)
        if len(pulls) == 1:
            raise docker.DockerError("docker_pull_failed", "下载失败")
        stopped.wait(10)
        state = "ready"
    monkeypatch.setattr(docker, "inspect", lambda: docker.Docker(state))
    monkeypatch.setattr(docker, "pull", pull)

    async def now():
        return (await api.call("GET", "/api/benchmarks/sandbox"))[1]
    assert await now() == {"state": "no_image", "downloading": False, "error": None}
    await api.call("POST", "/api/benchmarks/sandbox/image")
    while (await now())["downloading"]:
        await asyncio.sleep(0.01)
    assert await now() == {"state": "no_image", "downloading": False, "error": "下载失败"}
    for _ in range(2):
        assert (await api.call("POST", "/api/benchmarks/sandbox/image"))[1] == {"state": "no_image", "downloading": True, "error": None}
    api.auth = api.auth.with_capabilities({CAP_CHAT_SEND})
    assert (await api.call("GET", "/api/benchmarks/sandbox"))[0] == (await api.call("POST", "/api/benchmarks/sandbox/image"))[0] == 403
    await asyncio.wait_for(bench.benchmarks.close(), 5)
    assert len(pulls) == 2 and state == "ready"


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


@pytest.mark.asyncio
async def test_records_are_taken_along_as_a_file(bench, api):  # noqa: F811
    store = await bench.benchmarks.store()
    run, _, _ = completed(store)
    exported = await api.client.get(f"/api/benchmarks/export?run={run}")
    data = await exported.read()
    assert (exported.status, exported.content_type) == (200, "application/zip")
    assert "attachment" in exported.headers["Content-Disposition"] and exported.headers["Cache-Control"] == "no-store"

    async def bring(body):
        response = await api.client.post("/api/benchmarks/import", data=body)
        answer = await response.json()
        return response.status, answer["data"] if response.status == 200 else answer["error"]["code"]
    assert await bring(data) == (200, {"imported": [], "existing": [run]})
    assert await api.call("DELETE", f"{RUNS}/{run}") == (200, {"id": run})
    assert await bring(b"no archive") == (400, "benchmark_import_invalid")
    assert await bring(data) == (200, {"imported": [run], "existing": []})
    assert (await api.call("GET", f"{RUNS}/{run}"))[1]["instances"][0]["status"] == "passed"

    # Everybody may take the records along, but adding some needs the right to run evaluations.
    api.auth = replace(api.auth, is_local_admin=False, capabilities=set())
    assert (await bring(data))[0] == 403
