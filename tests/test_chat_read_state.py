from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web.chat_read_store import ChatReadStore
from bot.web.permission_store import BotPermissionStore
from bot.web.server import WebApiServer


def test_watermarks_are_per_account_and_only_move_forward(tmp_path: Path) -> None:
    store = ChatReadStore(tmp_path / "reads.json")
    assert store.get("alice") == {"initialized": False, "reads": {}}

    state, changed = store.mark_read("alice", {"main": "2026-12-01T10:00:00+00:00"})
    assert state == {"initialized": True, "reads": {"main": "2026-12-01T10:00:00+00:00"}}
    assert changed == {"main": "2026-12-01T10:00:00+00:00"}

    # A stale device cannot make a read Bot unread again; equal instants in another notation do not move it.
    _, changed = store.mark_read("alice", {"main": "2026-12-01T09:00:00Z"})
    assert changed == {}
    _, changed = store.mark_read("alice", {"main": "2026-12-01T10:00:00Z"})
    assert changed == {}
    state, changed = store.mark_read("alice", {"main": "2026-12-01T11:00:00Z", "team2": "2026-12-01T08:00:00Z"})
    assert changed == {"main": "2026-12-01T11:00:00Z", "team2": "2026-12-01T08:00:00Z"}

    assert store.get("bob") == {"initialized": False, "reads": {}}
    reopened = ChatReadStore(tmp_path / "reads.json")
    assert reopened.get("alice") == state


def test_empty_update_initializes_an_account_once(tmp_path: Path) -> None:
    store = ChatReadStore(tmp_path / "reads.json")
    state, changed = store.mark_read("alice", {})
    assert state == {"initialized": True, "reads": {}} and changed == {}
    written = (tmp_path / "reads.json").stat().st_mtime_ns
    store.mark_read("alice", {})
    assert (tmp_path / "reads.json").stat().st_mtime_ns == written


@pytest.mark.parametrize("reads", [["main"], "main", {str(index): "2026-12-01T10:00:00Z" for index in range(257)}])
def test_malformed_requests_are_rejected(tmp_path: Path, reads: object) -> None:
    store = ChatReadStore(tmp_path / "reads.json")
    with pytest.raises(ValueError):
        store.mark_read("alice", reads)  # type: ignore[arg-type]
    assert not (tmp_path / "reads.json").exists()


def test_unusable_entries_are_skipped_without_blocking_the_rest(tmp_path: Path) -> None:
    store = ChatReadStore(tmp_path / "reads.json")
    state, changed = store.mark_read("alice", {
        "main": "2026-12-01T10:00:00Z",
        "team two": "2026-12-01T10:00:00Z",
        "worker": "yesterday",
        "legacy.bot": "2026-12-01T09:00:00Z",
        "": "2026-12-01T10:00:00Z",
    })
    assert changed == {"main": "2026-12-01T10:00:00Z", "legacy.bot": "2026-12-01T09:00:00Z"}
    assert state["reads"] == changed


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
    return WebApiServer(manager, host="127.0.0.1", port=8765, tunnel_service=_DummyTunnelService())


async def _next_event(ws, event_type: str) -> dict:
    while True:
        payload = await asyncio.wait_for(ws.receive_json(), timeout=5)
        if payload.get("type") == event_type:
            return payload


@pytest.mark.asyncio
async def test_read_state_api_shares_reads_with_the_accounts_open_pages(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    server = _build_server(monkeypatch, tmp_path)
    server.chat_read_store = ChatReadStore(tmp_path / "chat_reads.json")

    async with TestServer(server._build_app()) as test_server:
        async with TestClient(test_server) as client:
            origin = str(test_server.make_url("/")).rstrip("/")
            response = await client.get("/api/chat/read-state")
            assert (await response.json())["data"] == {"initialized": False, "reads": {}}

            async with client.ws_connect("/api/notifications/ws", headers={"Origin": origin}) as ws:
                await _next_event(ws, "hello")
                response = await client.post(
                    "/api/chat/read-state",
                    json={"reads": {"main": "2026-12-01T10:00:00+00:00"}},
                )
                assert response.status == 200
                assert (await response.json())["data"] == {
                    "initialized": True,
                    "reads": {"main": "2026-12-01T10:00:00+00:00"},
                }
                event = await _next_event(ws, "chat_read")
                assert event == {"type": "chat_read", "reads": {"main": "2026-12-01T10:00:00+00:00"}}

                # An older watermark from a stale device changes nothing and pushes nothing.
                response = await client.post("/api/chat/read-state", json={"reads": {"main": "2026-12-01T09:00:00Z"}})
                assert (await response.json())["data"]["reads"] == {"main": "2026-12-01T10:00:00+00:00"}
                await server._notification_service.drain_chat_sync()
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(ws.receive_json(), timeout=0.2)

            response = await client.post("/api/chat/read-state", json={"reads": ["main"]})
            assert response.status == 400
            assert (await response.json())["error"]["code"] == "invalid_chat_read"

            # All guests share one account ID, so they keep the browser-local state.
            await client.post("/api/auth/guest")
            response = await client.get("/api/chat/read-state")
            assert response.status == 403
            assert (await response.json())["error"]["code"] == "chat_read_state_unavailable"
