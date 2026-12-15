"""Per-account Bot chat read watermarks, shared by every device of one account."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from aiohttp import web

from bot.web.api_common import WebApiError
from bot.web.auth_store import ROLE_GUEST
from bot.web.routes.app_keys import SERVER_APP_KEY

logger = logging.getLogger(__name__)


def _json(data: dict[str, Any], status: int = 200) -> web.Response:
    response = web.json_response(data, status=status, dumps=lambda obj: json.dumps(obj, ensure_ascii=False))
    response.enable_compression()
    return response


def _server(request: web.Request):
    return request.app[SERVER_APP_KEY]


async def _account_id(request: web.Request) -> tuple[Any, str]:
    server = _server(request)
    auth = await server._with_auth(request)
    if auth.role == ROLE_GUEST:
        # Every guest shares one account ID, so guests keep their read state in the browser.
        raise WebApiError(403, "chat_read_state_unavailable", "访客的未读状态只保存在当前浏览器")
    return server, auth.account_id


async def get_chat_read_state(request: web.Request) -> web.Response:
    server, account_id = await _account_id(request)
    data = await asyncio.to_thread(server.chat_read_store.get, account_id)
    return _json({"ok": True, "data": data})


async def post_chat_read_state(request: web.Request) -> web.Response:
    server, account_id = await _account_id(request)
    try:
        payload = await request.json()
    except json.JSONDecodeError as exc:
        raise WebApiError(400, "invalid_json", "请求体不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise WebApiError(400, "invalid_json", "请求体必须是 JSON 对象")
    try:
        data, changed = await asyncio.to_thread(server.chat_read_store.mark_read, account_id, payload.get("reads") or {})
    except ValueError as exc:
        raise WebApiError(400, "invalid_chat_read", str(exc)) from exc
    if changed:
        try:
            server._notification_service.queue_chat_read(account_id, changed)
        except Exception:  # pragma: no cover - the other pages fall back to refetching
            logger.debug("推送聊天已读水位失败 account=%s", account_id, exc_info=True)
    return _json({"ok": True, "data": data})


def register(app: web.Application, server) -> None:
    app[SERVER_APP_KEY] = server
    app.router.add_get("/api/chat/read-state", get_chat_read_state)
    app.router.add_post("/api/chat/read-state", post_chat_read_state)
