"""Filesystem and CLI-probe work behind these handlers runs off the event loop."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest
from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import server as server_module
from bot.web.api_common import AuthContext, WebApiError
from bot.web.auth_store import LOCAL_ADMIN_CAPABILITIES
from bot.web.server import WebApiServer, error_middleware

HANDLERS = [
    # (handler, patched service function, method, body)
    ("create_directory_view", "create_directory", "POST", {"name": "new"}),
    ("create_workdir_directory_view", "create_workdir_directory", "POST", {"parent_path": "/", "name": "new"}),
    ("post_files_reveal", "reveal_directory_tree", "POST", {"path": "docs"}),
    ("write_file_view", "write_file_content", "POST", {"path": "a.txt", "content": "x"}),
    ("create_text_file_view", "create_text_file", "POST", {"filename": "a.txt"}),
    ("rename_path_view", "rename_path", "POST", {"path": "a.txt", "new_name": "b.txt"}),
    ("copy_path_view", "copy_path", "POST", {"path": "a.txt"}),
    ("move_path_view", "move_path", "POST", {"path": "a.txt", "target_parent_path": "docs"}),
    ("delete_path_view", "delete_path", "POST", {"path": "node_modules"}),
    ("delete_chat_attachment_view", "delete_chat_attachment", "POST", {"saved_path": "/tmp/x"}),
    ("download_file", "get_file_metadata", "GET", None),
    ("get_pwd", "get_working_directory", "GET", None),
    ("post_cd", "change_working_directory", "POST", {"path": "docs"}),
    ("get_cluster_status_view", "get_cluster_status", "GET", None),
    ("post_cluster_setup_prepare", "prepare_cluster_setup", "POST", None),
]


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> WebApiServer:
    storage = tmp_path / "managed_bots.json"
    storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(tmp_path)), str(storage))
    api = WebApiServer(manager, host="127.0.0.1", port=8765, tunnel_service=Mock(should_autostart=lambda: False))
    auth = AuthContext(user_id=42, token_used=True, capabilities=set(LOCAL_ADMIN_CAPABILITIES), is_local_admin=True, account_id="local-admin")

    async def any_auth(_request, *_args):
        return auth

    for name in ("_with_capability", "_with_auth", "_with_bot_config_access", "_with_cluster_bot_config_access"):
        monkeypatch.setattr(api, name, any_auth)
    monkeypatch.setattr(api, "_bot_auth", lambda auth, _alias: auth)
    return api


def mocked_request(method: str, body: dict | None):
    headers = {"Host": "127.0.0.1"}
    payload = None
    if body is not None:
        encoded = json.dumps(body).encode()
        headers.update({"Content-Type": "application/json", "Content-Length": str(len(encoded))})
        payload = StreamReader(Mock(), limit=65536)
        payload.feed_data(encoded)
        payload.feed_eof()
    options = {"payload": payload} if payload is not None else {}
    return make_mocked_request(
        method, "/api/bots/main/x?filename=a.txt", headers=headers, match_info={"alias": "main"}, **options,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("handler", "function", "method", "body"), HANDLERS)
async def test_handler_runs_its_blocking_work_in_a_worker_thread(server, monkeypatch, handler, function, method, body):
    loop_thread = threading.get_ident()
    calls: list[int] = []

    def blocking(*_args, **_kwargs):
        calls.append(threading.get_ident())
        raise WebApiError(409, "probe_conflict", "冲突", {"path": "a.txt"})

    monkeypatch.setattr(server_module, function, blocking)
    request = mocked_request(method, body)
    response = await error_middleware(request, getattr(server, handler))

    assert calls and calls[0] != loop_thread
    # An error raised in the worker reaches the client exactly as before.
    assert response.status == 409
    assert json.loads(response.text)["error"] == {"code": "probe_conflict", "message": "冲突", "data": {"path": "a.txt"}}


@pytest.mark.asyncio
async def test_open_workdir_runs_lookup_and_desktop_launch_off_the_loop(server, monkeypatch):
    loop_thread = threading.get_ident()
    threads: list[int] = []

    def working_directory(*_args):
        threads.append(threading.get_ident())
        return {"working_dir": "/srv/work"}

    def open_directory(path):
        threads.append(threading.get_ident())
        return {"opened": path}

    monkeypatch.setattr(server_module, "get_working_directory", working_directory)
    monkeypatch.setattr(server_module, "open_directory_in_desktop", open_directory)
    monkeypatch.setattr(server_module, "_is_loopback_request", lambda _request: True)
    response = await error_middleware(mocked_request("POST", {}), server.open_workdir_view)

    assert response.status == 200
    assert json.loads(response.text)["data"] == {"opened": "/srv/work"}
    assert len(threads) == 2 and loop_thread not in threads


@pytest.mark.asyncio
async def test_slow_delete_does_not_stall_other_coroutines(server, monkeypatch):
    release = threading.Event()

    def slow_delete(*_args, **_kwargs):
        release.wait(5)
        return {"path": "node_modules", "deleted_type": "directory", "working_dir": "/srv"}

    monkeypatch.setattr(server_module, "delete_path", slow_delete)
    pending = asyncio.create_task(error_middleware(mocked_request("POST", {"path": "node_modules"}), server.delete_path_view))
    ticks = 0
    for _ in range(5):
        await asyncio.sleep(0.01)
        ticks += 1
    assert ticks == 5 and not pending.done()
    release.set()
    response = await asyncio.wait_for(pending, 5)
    assert response.status == 200


@pytest.mark.asyncio
async def test_upload_chunks_are_written_in_batches_from_a_worker_thread(tmp_path, monkeypatch):
    from bot.web import files_service

    loop_thread = threading.get_ident()
    batches: list[tuple[int, list[bytes]]] = []
    original = files_service._write_upload_batch

    def record(handle, batch):
        batches.append((threading.get_ident(), list(batch)))
        original(handle, batch)

    monkeypatch.setattr(files_service, "UPLOAD_WRITE_BATCH_BYTES", 6)
    monkeypatch.setattr(files_service, "_write_upload_batch", record)

    async def chunks():
        for chunk in (b"abc", b"def", b"", b"ghi", b"j"):
            yield chunk

    target, size = await files_service._write_chunks(tmp_path / "out.bin", chunks(), replace_existing=True)

    assert size == 10 and target.read_bytes() == b"abcdefghij"
    assert [batch for _thread, batch in batches] == [[b"abc", b"def"], [b"ghi", b"j"]]
    assert all(thread != loop_thread for thread, _batch in batches)
    assert [path.name for path in tmp_path.iterdir()] == ["out.bin"]


@pytest.mark.asyncio
async def test_empty_upload_leaves_no_staging_file(tmp_path):
    from bot.web import files_service

    async def chunks():
        yield b""

    with pytest.raises(WebApiError) as error:
        await files_service._write_chunks(tmp_path / "out.bin", chunks(), replace_existing=True)
    assert error.value.code == "empty_file"
    assert list(tmp_path.iterdir()) == []
