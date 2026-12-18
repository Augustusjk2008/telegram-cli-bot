from __future__ import annotations

from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

import bot.web.server as server_module
from bot.web.api_common import AuthContext
from bot.web.auth_store import (
    CAP_CHAT_SEND,
    CAP_MANAGE_REGISTER_CODES,
    CAP_TERMINAL_EXEC,
    LOCAL_ADMIN_CAPABILITIES,
    MEMBER_CAPABILITIES,
    WebAuthStore,
)
from bot.web.permission_store import BotPermissionStore
from bot.models import BotProfile
from bot.web.server import WebApiServer
from tests.test_admin_bot_api import DummyTunnelService, _build_manager


def _admin() -> AuthContext:
    return AuthContext(user_id=1, token_used=True, account_id="local-admin", username="127.0.0.1",
                       capabilities=set(LOCAL_ADMIN_CAPABILITIES), is_local_admin=True)


def _delegate() -> AuthContext:
    # A member trusted with invites, holding chat and only the main Bot.
    return AuthContext(user_id=2, token_used=True, account_id="delegate-1", username="dana",
                       capabilities={*MEMBER_CAPABILITIES, CAP_MANAGE_REGISTER_CODES, CAP_CHAT_SEND},
                       allowed_bot_aliases={"main"}, is_local_admin=False)


@pytest.fixture
def invite_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    manager = _build_manager(tmp_path)
    manager.managed_profiles["worker"] = BotProfile(alias="worker", working_dir=str(tmp_path))
    manager._save_profiles()
    auth_store = WebAuthStore(
        users_path=tmp_path / "accounts",
        register_codes_path=tmp_path / "register_codes.json",
        secret_path=tmp_path / "secret.json",
    )
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "")
    monkeypatch.setattr("bot.web.server._WEB_AUTH_STORE", auth_store)
    monkeypatch.setattr("bot.web.server._BOT_PERMISSION_STORE", BotPermissionStore(tmp_path / "permissions.json"))
    server = WebApiServer(manager, host="127.0.0.1", port=8765, tunnel_service=DummyTunnelService())
    caller = {"auth": _admin}
    monkeypatch.setattr(server, "_auth_context", lambda request: caller["auth"]())
    return server, auth_store, caller


@pytest.mark.asyncio
async def test_registration_applies_invite_capabilities_and_active_bots(invite_server):
    server, auth_store, _caller = invite_server
    caps = sorted({*MEMBER_CAPABILITIES, CAP_CHAT_SEND})
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/admin/register-codes", json={
            "max_uses": 2, "grant": {"capabilities": caps, "allowed_bots": ["main", "worker"]},
        })
        assert response.status == 200, await response.text()
        created = (await response.json())["data"]
        assert (await client.post("/api/admin/register-codes", json={
            "grant": {"capabilities": caps, "allowed_bots": ["ghost"]},
        })).status == 400

        response = await client.post("/api/auth/register", json={
            "username": "alice", "password": "pw-123", "register_code": created["code"],
        })
        assert response.status == 200, await response.text()
        session = (await response.json())["data"]
        assert session["capabilities"] == caps
        assert session["allowed_bots"] == ["main", "worker"]

        # A Bot archived after the invite was written is gone from the invite and never granted.
        assert (await client.post("/api/admin/bots/worker/archive")).status == 200
        assert auth_store.get_register_code(created["code_id"])["grant"]["allowed_bots"] == ["main"]
        response = await client.post("/api/auth/register", json={
            "username": "bob", "password": "pw-123", "register_code": created["code"],
        })
        assert (await response.json())["data"]["allowed_bots"] == ["main"]


@pytest.mark.asyncio
async def test_delegate_cannot_hand_out_capabilities_or_bots_it_lacks(invite_server):
    server, auth_store, caller = invite_server
    admin_code = auth_store.create_register_code(
        created_by="root", grant={"capabilities": [CAP_TERMINAL_EXEC], "allowed_bots": []},
    )
    member = auth_store.register_member("erin", "pw-123", auth_store.create_register_code(created_by="root")["code"])
    member_id = member.account.account_id
    admin_id = auth_store.create_admin("root-user", "pw-123").account.account_id
    caller["auth"] = _delegate
    async with TestClient(TestServer(server._build_app())) as client:
        async def status(method: str, path: str, body: dict) -> tuple[int, str]:
            response = await client.request(method, path, json=body)
            payload = await response.json()
            return response.status, str(payload.get("code") or payload.get("error", {}).get("code") or "")

        own = {"capabilities": sorted({*MEMBER_CAPABILITIES, CAP_CHAT_SEND}), "allowed_bots": ["main"]}
        assert (await status("POST", "/api/admin/register-codes", {"grant": own}))[0] == 200
        forbidden_grants = (
            {**own, "capabilities": [*own["capabilities"], CAP_TERMINAL_EXEC]},
            {**own, "allowed_bots": ["worker"]},
        )
        for grant in forbidden_grants:
            assert await status("POST", "/api/admin/register-codes", {"grant": grant}) == (
                403, "register_code_grant_forbidden",
            )

        code_path = f"/api/admin/register-codes/{admin_code['code_id']}"
        assert await status("PATCH", code_path, {"max_uses_delta": 1}) == (403, "register_code_grant_forbidden")
        assert (await status("PATCH", code_path, {"disabled": True}))[0] == 200

        user_path = f"/api/admin/users/{member_id}"
        denied = (403, "permission_grant_forbidden")
        caps = sorted(MEMBER_CAPABILITIES)
        assert (await status("PATCH", user_path, {"capabilities": [*caps, CAP_CHAT_SEND]}))[0] == 200
        assert await status("PATCH", user_path, {"capabilities": [*caps, CAP_TERMINAL_EXEC]}) == denied
        assert await status("PATCH", user_path, {"role": "admin"}) == denied
        assert await status("PATCH", f"/api/admin/users/{admin_id}", {"disabled": True}) == denied
        assert (await status("PATCH", f"{user_path}/permissions", {"allowed_bots": ["main"]}))[0] == 200
        assert await status("PATCH", f"{user_path}/permissions", {"allowed_bots": ["main", "worker"]}) == denied

    assert auth_store.get_register_code(admin_code["code_id"])["max_uses"] == 1
    assert CAP_TERMINAL_EXEC not in auth_store.current_capabilities(member_id)


def test_bot_rename_hook_rewrites_invite_grants(invite_server):
    _server, auth_store, _caller = invite_server
    created = auth_store.create_register_code(
        created_by="root", grant={"capabilities": [CAP_CHAT_SEND], "allowed_bots": ["worker"]},
    )
    server_module._rename_web_bot_permissions("worker", "builder")
    assert auth_store.get_register_code(created["code_id"])["grant"]["allowed_bots"] == ["builder"]
