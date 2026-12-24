"""The administrators' API for services: who may use it, what it finds out, and that it returns no key."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer, make_mocked_request

from bot.agent_providers import accounts, installs, launch, probe
from bot.agent_providers.accounts import AccountStatus
from bot.agent_providers.catalog import OFFICIAL
from bot.agent_providers.failures import KIND_AUTH, CliFailure
from bot.agent_providers.health import get_provider_health
from bot.agent_providers.probe import check_service
from bot.agent_providers.service import AgentProviderService
from bot.agent_providers.store import ProviderError, set_provider_store_for_tests
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import server as server_module
from bot.web.auth_store import CAP_ADMIN_OPS, CAP_MANAGE_CLI_PARAMS, CAP_TERMINAL_EXEC, WebAccount, WebAuthSession
from bot.web.server import WebApiServer, error_middleware
from bot.web.terminal_manager import TerminalSessionManager


ROOT = "/api/admin/agent-providers"
KEY = "sk-secret-0123456789"


@pytest.fixture
def api(tmp_path, monkeypatch):
    storage = tmp_path / "managed_bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    server = object.__new__(WebApiServer)
    server.manager = MultiBotManager(
        BotProfile(alias="main", cli_type="claude", cli_path="claude", working_dir=str(tmp_path)), str(storage),
    )
    server._agent_providers = None
    server._terminal_manager = TerminalSessionManager()
    sessions = {
        name: WebAuthSession(
            token=name, account=WebAccount(account_id=name, username=name, role="member", session_user_id=index),
            created_at="2026-12-24T00:00:00Z", capabilities=capabilities,
        )
        for index, (name, capabilities) in enumerate((
            ("admin", (CAP_ADMIN_OPS, CAP_TERMINAL_EXEC)), ("no-terminal", (CAP_ADMIN_OPS,)), ("editor", (CAP_MANAGE_CLI_PARAMS,)),
        ), start=100)
    }
    monkeypatch.setattr(server_module, "_WEB_AUTH_STORE", SimpleNamespace(
        get_session=sessions.get, can_bootstrap_without_auth=lambda: False,
    ))
    monkeypatch.setattr(server_module, "_BOT_PERMISSION_STORE", SimpleNamespace(
        allowed_bots_for_account=lambda account: {"main"}, owned_bot_aliases=lambda account: set(),
    ))
    monkeypatch.setattr(server_module, "_is_loopback_auto_auth_allowed", lambda request: False)
    monkeypatch.setattr(server_module, "WEB_BASE_PATH", "")
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: None)
    launch.reset_adapters_for_tests()
    set_provider_store_for_tests(None)
    yield SimpleNamespace(server=server, app=server._build_app())
    launch.reset_adapters_for_tests()
    set_provider_store_for_tests(None)


async def call(api, method, path="", body=None, *, token="admin", root=ROOT):
    payload = Mock(at_eof=Mock(return_value=body is None))
    headers = {"Host": "example.test", **({"Authorization": f"Bearer {token}"} if token else {})}
    request = make_mocked_request(method, f"{root}{path}", headers=headers, app=api.app, payload=payload)
    request._match_info = await api.app.router.resolve(request)
    request._match_info.add_app(api.app)
    request.json = AsyncMock(return_value=body)
    response = await error_middleware(request, request.match_info.handler)
    return response.status, json.loads(response.text)


@pytest.fixture
def gateway():
    """A service that offers OpenAI's interfaces below /v1 and Anthropic's next to it."""
    def answer(good: dict, status: int = 200):
        async def handle(request: web.Request) -> web.Response:
            if KEY not in (request.headers.get("Authorization", "") + request.headers.get("x-api-key", "")):
                return web.json_response({"error": {"message": "invalid api key"}}, status=401)
            return web.json_response(good, status=status)
        return handle

    refused = {"error": {"message": "model is required", "type": "invalid_request_error"}}
    app = web.Application()
    app.router.add_get("/v1/models", answer({"data": [
        {"id": "glm-5.4"}, {"id": "claude-opus-5-6", "context_length": 1_000_000}, {"id": "bge-embedding"},
    ]}))
    for path in ("/v1/chat/completions", "/v1/responses", "/v1/messages"):
        app.router.add_post(path, answer(refused, 400))
    return TestServer(app)


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [
    ("GET", ""), ("POST", ""), ("POST", "/check"), ("PATCH", "/gate"), ("DELETE", "/gate"), ("PUT", "/gate/agents"),
    ("POST", "/gate/test"), ("PUT", "/agents/claude/default"), ("POST", "/agents/codex/sign-in"),
    ("DELETE", "/agents/codex/sign-in"), ("GET", "/agents/codex/install"), ("POST", "/agents/codex/install"),
    ("DELETE", "/agents/codex/install"),
])
async def test_only_administrators_reach_the_services(api, method, path):
    api.server._agent_providers = Mock(side_effect=AssertionError)
    body = {} if method in {"POST", "PUT", "PATCH"} else None
    assert (await call(api, method, path, body, token="editor"))[0] == 403
    assert (await call(api, method, path, body, token=""))[0] == 401


def test_a_service_that_goes_reaches_the_translation_settings_in_use(api, monkeypatch):
    settings = Mock()
    monkeypatch.setattr(server_module, "get_translation_service", lambda: SimpleNamespace(config_store=settings))
    assert api.server.agent_providers._translation() is settings


@pytest.mark.asyncio
async def test_saving_the_translation_settings_does_not_hold_up_the_host(api, monkeypatch):
    """It can start OpenCode to see which services are there."""
    threads = []
    monkeypatch.setattr(
        server_module.get_translation_service().config_store, "update", lambda _body: threads.append(threading.current_thread()),
    )
    assert (await call(api, "PATCH", body={}, root="/api/admin/chat-translation/config"))[0] == 200
    assert threads and threads[0] is not threading.current_thread()


@pytest.mark.asyncio
async def test_an_address_and_a_key_are_enough_to_add_a_service(api, gateway):
    await gateway.start_server()
    address = str(gateway.make_url("")).rstrip("/")
    try:
        # People also paste the address of a request.
        status, found = await call(api, "POST", "/check", {"address": f"{address}/v1/chat/completions", "key": f" Bearer {KEY}\n"})
        assert status == 200
        offer = found["data"]
        assert offer["endpoints"] == {"chat": f"{address}/v1", "responses": f"{address}/v1", "anthropic": address}
        assert offer["agents"] == ["claude", "codex", "opencode", "deepseek"]
        assert [model["id"] for model in offer["models"]] == ["glm-5.4", "claude-opus-5-6"]
        assert offer["agent_models"]["claude"] == "claude-opus-5-6"

        status, refused = await call(api, "POST", "/check", {"address": address, "key": "sk-wrong-000000000"})
        assert (status, refused["error"]["code"]) == (400, "provider_key_rejected")

        status, created = await call(api, "POST", "", {
            "name": "Gate", "endpoints": offer["endpoints"], "key": KEY, "models": offer["models"], "agents": [],
        })
        assert status == 200
        # A later refresh of the models needs no key from the browser.
        status, refreshed = await call(api, "POST", "/check", {"provider": "gate"})
        assert status == 200 and refreshed["data"]["models"] == offer["models"]
    finally:
        await gateway.close()

    _, overview = await call(api, "GET")
    provider = overview["data"]["providers"][0]
    assert (provider["id"], provider["key_hint"]) == ("gate", "6789")
    assert KEY not in json.dumps([found, refused, created, refreshed, overview])
    status, missing = await call(api, "DELETE", "/unknown")
    assert (status, missing["error"]["code"]) == (404, "provider_not_found")


@pytest.mark.asyncio
async def test_a_long_list_that_arrives_in_pieces_is_read_to_its_end():
    rows = [{"id": f"vendor/model-{index}", "description": "x" * 400} for index in range(600)]

    async def models(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse()
        await response.prepare(request)
        text = json.dumps({"data": rows}).encode()
        for start in range(0, len(text), 50_000):
            await response.write(text[start:start + 50_000])
            await asyncio.sleep(0)
        return response

    async def chat(_request: web.Request) -> web.Response:
        return web.json_response({"error": {"message": "model is required"}}, status=400)

    app = web.Application()
    app.router.add_get("/v1/models", models)
    app.router.add_post("/v1/chat/completions", chat)
    async with TestServer(app) as server:
        offer = await check_service(KEY, address=str(server.make_url("/v1")))
    assert len(offer.models) == len(rows)


@pytest.mark.asyncio
async def test_openrouter_tells_which_depths_a_model_has(monkeypatch):
    preset, other = "~anthropic/claude-opus-latest", "vendor/plain"
    rows = [
        {"id": other, "context_length": 9_000, "reasoning": {"mandatory": True}},
        {"id": preset, "reasoning": {"supported_efforts": ["max", "high", "low", "minimal", "none"]}},
    ]
    monkeypatch.setattr(probe, "_list_models", AsyncMock(return_value=probe._Answer(200, {"data": rows})))
    offer = await check_service(KEY, preset_id="openrouter")
    assert [(model.id, model.context, model.efforts) for model in offer.models] == [
        (preset, 1_000_000, ("low", "high", "max")), (other, 9_000, ()),
    ]


@pytest.mark.asyncio
async def test_an_address_that_does_not_answer_is_named(api):
    status, answer = await call(api, "POST", "/check", {"address": "http://127.0.0.1:9", "key": KEY})
    assert (status, answer["error"]["code"]) == (502, "provider_unreachable")
    assert "127.0.0.1:9" in answer["error"]["message"]


@pytest.mark.asyncio
async def test_the_seven_agreed_services_can_be_picked(api):
    _, overview = await call(api, "GET")
    assert [preset["id"] for preset in overview["data"]["presets"]] == [
        "rnncode", "deepseek", "glm", "kimi", "openrouter", "openai-api", "anthropic-api",
    ]
    assert all(preset["key_url"].startswith("https://") and preset["agents"] for preset in overview["data"]["presets"])
    # Nothing is installed in this test, and that is no error.
    assert [agent["installed"] for agent in overview["data"]["agents"]] == [False] * 5


class _CodexSignIn:
    """The app-server's side of a device-code sign-in."""

    def __init__(self) -> None:
        self.closed = False
        self.finished = asyncio.Event()

    async def request(self, method, params):
        assert (method, params) == ("account/login/start", {"type": "chatgptDeviceCode"})
        return {"loginId": "one", "verificationUrl": "https://auth.example/device", "userCode": "ABCD-EFGH"}

    async def events(self):
        await self.finished.wait()
        yield {"method": "account/login/completed", "params": {"loginId": "one", "success": True}}

    async def close(self) -> None:
        self.closed = True


async def sign_in_of(api, agent_id, method, path="", body=None):
    _, answer = await call(api, method, path, body)
    return next(agent for agent in answer["data"]["agents"] if agent["id"] == agent_id)["account"]["sign_in"]


@pytest.mark.asyncio
async def test_codex_signs_in_with_a_link_and_a_code(api, monkeypatch):
    client = _CodexSignIn()
    monkeypatch.setattr(accounts, "_open_codex", AsyncMock(return_value=client))
    monkeypatch.setattr(accounts, "read_account", AsyncMock(return_value=AccountStatus(accounts.SIGNED_IN)))
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")

    started = await sign_in_of(api, "codex", "POST", "/agents/codex/sign-in")
    assert {name: started[name] for name in ("state", "url", "code")} == {
        "state": "waiting", "url": "https://auth.example/device", "code": "ABCD-EFGH",
    }
    client.finished.set()
    await api.server.agent_providers.sign_ins["codex"]._task

    assert await sign_in_of(api, "codex", "GET") == {"state": "done"}
    assert client.closed
    assert await sign_in_of(api, "codex", "DELETE", "/agents/codex/sign-in") is None


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for Claude Code is a shell script")
async def test_claude_signs_in_through_its_own_command_in_a_terminal(api, monkeypatch, tmp_path):
    claude = tmp_path / "claude"
    claude.write_text('#!/bin/sh\n[ "$*" = "auth login" ] || exit 3\nprintf "Paste code here > "\nread code\n[ "$code" = good ]\n')
    claude.chmod(0o755)
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: str(tmp_path / command))
    monkeypatch.setattr(accounts, "read_account", AsyncMock(return_value=AccountStatus(accounts.SIGNED_IN)))
    service: AgentProviderService = api.server.agent_providers
    health, terminals = get_provider_health(), api.server._terminal_manager
    health.record("claude", OFFICIAL, CliFailure(KIND_AUTH, "Please run /login"))

    path = "/agents/claude/sign-in"
    assert (await call(api, "POST", path, {"owner_id": "tab"}, token="no-terminal"))[0] == 403
    assert (await call(api, "POST", path, {}))[0] == 400
    for code, outcome, state in (("wrong", "failed", KIND_AUTH), ("good", "done", None)):
        assert await sign_in_of(api, "claude", "POST", path, {"owner_id": "tab"}) == {"state": "waiting"}
        await terminals.write_input(100, "tab", f"{code}\n".encode())
        await asyncio.wait_for(service.sign_ins["claude"]._task, 10)
        assert await sign_in_of(api, "claude", "GET") == {"state": outcome}
        assert (health.get("claude", OFFICIAL) or {}).get("state") == state

    # Leaving the page ends a command that still waits.
    await call(api, "POST", path, {"owner_id": "tab"})
    process = terminals._sessions["100:tab"].process
    assert await sign_in_of(api, "claude", "DELETE", path) is None
    assert not terminals._sessions
    for _ in range(100):
        if not process.isalive():
            break
        await asyncio.sleep(0.05)
    assert not process.isalive()
    await service.aclose()


@pytest.mark.asyncio
async def test_a_failing_test_shows_the_agents_own_words(api, monkeypatch):
    service: AgentProviderService = api.server.agent_providers
    monkeypatch.setattr(accounts, "read_account", AsyncMock(return_value=AccountStatus(accounts.SIGNED_IN)))
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    answered = asyncio.Event()
    problem: list[Exception] = []

    async def ask(*_arguments):
        await answered.wait()
        if problem:
            raise problem[0]
        return False, "spawn EACCES"

    monkeypatch.setattr(AgentProviderService, "_ask_agent", ask)
    created = await service.create({
        "name": "Gate", "endpoints": {"anthropic": "https://gate.example"}, "key": KEY, "models": ["glm-5.4"], "agents": ["claude"],
    })
    link = created["agents"][0]["links"][0]
    assert (link["testing"], link["health"]) == (True, None)

    answered.set()
    await service._tests[("claude", "gate")]
    link = (await service.overview())["agents"][0]["links"][0]
    assert (link["testing"], link["health"]["state"], link["health"]["message"]) == (False, "error", "spawn EACCES")

    problem.append(ProviderError("agent_not_installed", "未安装 Claude Code"))
    await call(api, "POST", "/gate/test", {"agent": "claude"})
    for test in list(service._tests.values()):
        await test
    assert (await service.overview())["agents"][0]["links"][0]["health"]["message"] == "未安装 Claude Code"
    await service.aclose()


@pytest.mark.asyncio
async def test_a_missing_agent_says_where_it_can_come_from_and_how_far_it_is(api, monkeypatch):
    arrived = asyncio.Event()

    async def install(_self, _session, _agent_id, _release, state, _folder):
        state.done, state.total = 60, 100
        await arrived.wait()

    async def find_release(*_args):
        return SimpleNamespace(version="2.1.0")

    monkeypatch.setattr(installs, "find_release", find_release)
    monkeypatch.setattr(installs.AgentInstalls, "_install_program", install)

    async def claude(method="GET", path="", body=None):
        status, answer = await call(api, method, path, body)
        assert status == 200, answer
        return next(item for item in answer["data"]["agents"] if item["id"] == "claude")

    missing = await claude()
    assert missing["installed"] is False and missing["install"] is None
    assert [(source["id"], source["host"]) for source in missing["sources"]] == [
        ("official", "registry.npmjs.org"), ("npmmirror", "registry.npmmirror.com"),
    ]
    for agent_id, source, status, code in (
        ("vim", "official", 404, "agent_not_found"), ("claude", "https://elsewhere.example", 400, "agent_source_unknown"),
    ):
        refused = await call(api, "POST", f"/agents/{agent_id}/install", {"source": source})
        assert (refused[0], refused[1]["error"]["code"]) == (status, code)
    await claude("POST", "/agents/claude/install", {"source": "npmmirror"})
    await asyncio.sleep(0.05)
    installing = {"source": "npmmirror", "state": "running", "done": 60, "total": 100}
    # A second click does not start it again.
    assert (await claude("POST", "/agents/claude/install", {"source": "official"}))["install"] == installing
    # npm has it in place before Orbit knows that it starts.
    monkeypatch.setattr("bot.platform.executables.resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    assert (await claude())["installed"] is False
    assert (await claude("DELETE", "/agents/claude/install"))["installed"] is True
    assert (await call(api, "POST", "/agents/claude/install", {"source": "official"}))[1]["error"]["code"] == "agent_installed"
    await api.server.agent_providers.aclose()


@pytest.mark.asyncio
async def test_a_host_that_stops_ends_an_install_and_the_next_one_clears_up(api, monkeypatch):
    started = asyncio.Event()

    async def find_release(*_args):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(installs, "find_release", find_release)
    service = api.server.agent_providers
    await service.start_install("claude", "official")
    await asyncio.wait_for(started.wait(), 5)
    await service.aclose()
    assert not service.installs.is_busy()

    leftover = service.store.root / "install" / "interrupted" / "download"
    leftover.parent.mkdir(parents=True)
    leftover.touch()
    await service.start()
    assert not leftover.exists()
