"""Workspace downloads go to the browser's download manager, which resumes them with Range."""

from __future__ import annotations

import gzip
import os
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web.api_common import AuthContext
from bot.web.auth_store import CAP_READ_FILE_CONTENT, CAP_VIEW_FILE_TREE
from bot.web.file_downloads import content_disposition, file_etag
from bot.web.server import WebApiServer

DOWNLOAD = "/api/bots/main/files/download"


def _server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[WebApiServer, Path]:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(workspace)), str(storage))
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "")
    server = WebApiServer(manager, host="127.0.0.1", port=8765)
    auth = AuthContext(user_id=42, token_used=True, account_id="member", capabilities={
        CAP_VIEW_FILE_TREE, CAP_READ_FILE_CONTENT,
    })
    monkeypatch.setattr(server, "_auth_context", lambda request: auth)
    monkeypatch.setattr(server, "_can_operate_bot", lambda auth, alias: alias == "main")
    return server, workspace


def test_content_disposition_names_the_last_segment_with_an_ascii_fallback():
    assert content_disposition("src/app.js") == "attachment; filename=\"app.js\"; filename*=UTF-8''app.js"
    assert content_disposition("C:\\work\\报告 1.pdf") == (
        "attachment; filename=\"download\"; filename*=UTF-8''%E6%8A%A5%E5%91%8A%201.pdf"
    )
    assert content_disposition('notes/a"b\r\n.txt', inline=True) == "inline; filename=\"ab.txt\"; filename*=UTF-8''ab.txt"
    assert content_disposition("") == "attachment; filename=\"download\"; filename*=UTF-8''download"


@pytest.mark.asyncio
async def test_download_resumes_only_the_file_version_the_client_holds(tmp_path, monkeypatch):
    server, workspace = _server(tmp_path, monkeypatch)
    target = workspace / "build.log"
    target.write_bytes(b"A" * 100)
    os.utime(target, ns=(1_800_000_000_300_000_000,) * 2)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get(DOWNLOAD, params={"filename": "build.log"})
        assert response.status == 200
        assert await response.read() == b"A" * 100
        assert response.headers["Accept-Ranges"] == "bytes"
        assert response.headers["Content-Disposition"].startswith('attachment; filename="build.log"')
        old_etag, old_date = response.headers["ETag"], response.headers["Last-Modified"]
        # If-Range compares against the tag FileResponse sends; a format change would end resuming.
        assert old_etag == file_etag(target.stat())

        resumed = await client.get(DOWNLOAD, params={"filename": "build.log"},
                                   headers={"Range": "bytes=60-", "If-Range": old_etag})
        assert resumed.status == 206
        assert resumed.headers["Content-Range"] == "bytes 60-99/100"
        assert await resumed.read() == b"A" * 40

        target.write_bytes(b"B" * 100)
        os.utime(target, ns=(1_800_000_005_300_000_000,) * 2)
        new_etag = file_etag(target.stat())
        # A changed file, a date (one-second resolution) or a weak tag restarts with the whole file.
        for validator in (old_etag, old_date, f"W/{new_etag}"):
            restarted = await client.get(DOWNLOAD, params={"filename": "build.log"},
                                         headers={"Range": "bytes=60-", "If-Range": validator})
            assert restarted.status == 200, validator
            assert await restarted.read() == b"B" * 100

        resumed = await client.get(DOWNLOAD, params={"filename": "build.log"},
                                   headers={"Range": "bytes=60-", "If-Range": new_etag})
        assert resumed.status == 206
        assert await resumed.read() == b"B" * 40
        plain_range = await client.get(DOWNLOAD, params={"filename": "build.log"}, headers={"Range": "bytes=0-9"})
        assert plain_range.status == 206
        assert await plain_range.read() == b"B" * 10


@pytest.mark.asyncio
async def test_download_sends_the_requested_file_rather_than_a_compressed_sibling(tmp_path, monkeypatch):
    server, workspace = _server(tmp_path, monkeypatch)
    (workspace / "app.js").write_bytes(b"current build")
    (workspace / "app.js.gz").write_bytes(gzip.compress(b"stale build"))

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get(DOWNLOAD, params={"filename": "app.js"}, headers={"Accept-Encoding": "gzip, br"})
        assert response.status == 200
        assert "Content-Encoding" not in response.headers
        assert await response.read() == b"current build"


@pytest.mark.asyncio
async def test_download_head_checks_the_file_without_sending_it(tmp_path, monkeypatch):
    server, workspace = _server(tmp_path, monkeypatch)
    (workspace / "报告.pdf").write_bytes(b"%PDF" * 25)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.head(DOWNLOAD, params={"filename": "报告.pdf"})
        assert response.status == 200
        assert response.headers["Content-Length"] == "100"
        assert response.headers["Content-Disposition"] == (
            "attachment; filename=\"download\"; filename*=UTF-8''%E6%8A%A5%E5%91%8A.pdf"
        )
        assert await response.read() == b""
        missing = await client.head(DOWNLOAD, params={"filename": "missing.pdf"})
        assert missing.status == 404
