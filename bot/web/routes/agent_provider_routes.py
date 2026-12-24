"""Services, sign-in and installation of the local agents, for administrators. Answers never hold a key."""

from __future__ import annotations

import functools
import json
from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import web

from bot.agent_providers.accounts import TERMINAL_SIGN_IN_AGENTS, SignInTerminal
from bot.agent_providers.service import AgentProviderService
from bot.agent_providers.store import ProviderError
from bot.web.api_common import WebApiError
from bot.web.auth_store import CAP_ADMIN_OPS, CAP_TERMINAL_EXEC
from bot.web.routes.app_keys import SERVER_APP_KEY


Action = Callable[[AgentProviderService, web.Request, dict[str, Any]], Awaitable[dict[str, Any]]]


def _handler(action: Action) -> Callable[[web.Request], Awaitable[web.Response]]:
    @functools.wraps(action)
    async def handle(request: web.Request) -> web.Response:
        server = request.app[SERVER_APP_KEY]
        await server._with_capability(request, CAP_ADMIN_OPS)
        has_body = request.method in ("POST", "PATCH", "PUT") and request.can_read_body
        body = await server._parse_json(request) if has_body else {}
        try:
            data = await action(server.agent_providers, request, body)
        except ProviderError as exc:
            raise WebApiError(exc.status, exc.code, exc.message) from exc
        return web.json_response({"ok": True, "data": data}, dumps=lambda item: json.dumps(item, ensure_ascii=False))

    return handle


async def _overview(service: AgentProviderService, request: web.Request, _body: dict[str, Any]) -> dict[str, Any]:
    return await service.overview(fresh=request.query.get("fresh") == "1")


async def _check(service: AgentProviderService, _request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.check(body)


async def _create(service: AgentProviderService, _request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.create(body)


async def _update(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.update(request.match_info["provider_id"], body)


async def _delete(service: AgentProviderService, request: web.Request, _body: dict[str, Any]) -> dict[str, Any]:
    return await service.delete(request.match_info["provider_id"])


async def _set_agents(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.set_agents(request.match_info["provider_id"], body.get("agents"))


async def _test(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.start_test(request.match_info["provider_id"], body.get("agent"))


async def _set_default(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.set_default(request.match_info["agent_id"], body.get("provider"))


async def _start_sign_in(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    agent_id, terminal = request.match_info["agent_id"], None
    if agent_id in TERMINAL_SIGN_IN_AGENTS:
        server = request.app[SERVER_APP_KEY]
        auth = await server._with_capability(request, CAP_TERMINAL_EXEC)
        owner_id = str(body.get("owner_id") or "").strip()
        if not owner_id:
            raise WebApiError(400, "terminal_owner_required", "缺少终端 owner_id")
        terminal = SignInTerminal(server._terminal_manager, auth.user_id, owner_id)
    return await service.start_sign_in(agent_id, terminal)


async def _cancel_sign_in(service: AgentProviderService, request: web.Request, _body: dict[str, Any]) -> dict[str, Any]:
    return await service.cancel_sign_in(request.match_info["agent_id"])


async def _check_install(service: AgentProviderService, request: web.Request, _body: dict[str, Any]) -> dict[str, Any]:
    return await service.installs.check(request.match_info["agent_id"], request.query.get("source"))


async def _start_install(service: AgentProviderService, request: web.Request, body: dict[str, Any]) -> dict[str, Any]:
    return await service.start_install(request.match_info["agent_id"], body.get("source"))


async def _cancel_install(service: AgentProviderService, request: web.Request, _body: dict[str, Any]) -> dict[str, Any]:
    return await service.cancel_install(request.match_info["agent_id"])


def register(app: web.Application, server) -> None:
    root = "/api/admin/agent-providers"
    app.router.add_get(root, _handler(_overview))
    app.router.add_post(root, _handler(_create))
    app.router.add_post(f"{root}/check", _handler(_check))
    # Before the routes of one service: ``agents`` is no service ID.
    app.router.add_post(f"{root}/agents/{{agent_id}}/sign-in", _handler(_start_sign_in))
    app.router.add_delete(f"{root}/agents/{{agent_id}}/sign-in", _handler(_cancel_sign_in))
    app.router.add_get(f"{root}/agents/{{agent_id}}/install", _handler(_check_install))
    app.router.add_post(f"{root}/agents/{{agent_id}}/install", _handler(_start_install))
    app.router.add_delete(f"{root}/agents/{{agent_id}}/install", _handler(_cancel_install))
    app.router.add_put(f"{root}/agents/{{agent_id}}/default", _handler(_set_default))
    app.router.add_patch(f"{root}/{{provider_id}}", _handler(_update))
    app.router.add_delete(f"{root}/{{provider_id}}", _handler(_delete))
    app.router.add_put(f"{root}/{{provider_id}}/agents", _handler(_set_agents))
    app.router.add_post(f"{root}/{{provider_id}}/test", _handler(_test))
