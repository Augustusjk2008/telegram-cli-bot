from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web.current_bot_store import CurrentBotStore
from bot.web.permission_store import BotPermissionStore
from bot.web.server import WebApiServer


def test_current_bot_is_kept_per_account(tmp_path: Path) -> None:
    store = CurrentBotStore(tmp_path / "accounts.json")
    assert store.get("alice") == ""

    store.set("alice", "team2")
    store.set("bob", "main")
    written = (tmp_path / "accounts.json").stat().st_mtime_ns
    store.set("alice", "team2")
    assert (tmp_path / "accounts.json").stat().st_mtime_ns == written

    reopened = CurrentBotStore(tmp_path / "accounts.json")
    assert (reopened.get("alice"), reopened.get("bob"), reopened.get("carol")) == ("team2", "main", "")


class _DummyTunnelService:
    def should_autostart(self) -> bool:
        return False

    def snapshot(self) -> dict[str, object]:
        return {"mode": "disabled", "status": "stopped", "source": "disabled", "public_url": "",
                "local_url": "http://127.0.0.1:8765", "last_error": "", "pid": None}


def _build_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> WebApiServer:
    storage = tmp_path / "managed_bots.json"
    storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
    manager = MultiBotManager(
        BotProfile(alias="main", cli_type="codex", cli_path="codex", working_dir=str(tmp_path)),
        str(storage),
    )
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "")
    monkeypatch.setattr("bot.web.server._BOT_PERMISSION_STORE", BotPermissionStore(tmp_path / "permissions.json"))
    server = WebApiServer(manager, host="127.0.0.1", port=8765, tunnel_service=_DummyTunnelService())
    server.current_bot_store = CurrentBotStore(tmp_path / "current_bots.json")
    return server


@pytest.mark.asyncio
async def test_session_reports_the_accounts_last_opened_bot(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = _build_server(monkeypatch, tmp_path)

    async with TestServer(server._build_app()) as test_server:
        async with TestClient(test_server) as client:
            assert (await (await client.get("/api/auth/me")).json())["data"]["current_bot_alias"] == ""

            response = await client.put("/api/auth/current-bot", json={"alias": "Main"})
            assert response.status == 200
            assert (await response.json())["data"] == {"current_bot_alias": "main"}
            assert (await (await client.get("/api/auth/me")).json())["data"]["current_bot_alias"] == "main"
            login = await client.post("/api/auth/login", json={})
            assert (await login.json())["data"]["current_bot_alias"] == "main"

            response = await client.put("/api/auth/current-bot", json={"alias": "missing"})
            assert response.status == 403
            assert (await response.json())["error"]["code"] == "bot_forbidden"
            response = await client.put("/api/auth/current-bot", json={"alias": " "})
            assert (await response.json())["error"]["code"] == "invalid_bot_alias"

            # A Bot the account can no longer open is not offered back.
            server.current_bot_store.set("local-admin", "removed")
            assert (await (await client.get("/api/auth/me")).json())["data"]["current_bot_alias"] == ""

            # All guests share one account ID, so none of them keeps a last opened Bot.
            guest = await client.post("/api/auth/guest")
            assert (await guest.json())["data"]["current_bot_alias"] == ""
            origin = str(test_server.make_url("/")).rstrip("/")
            response = await client.put("/api/auth/current-bot", json={"alias": "main"}, headers={"Origin": origin})
            assert response.status == 403
            assert (await response.json())["error"]["code"] == "current_bot_unavailable"
