from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import files_service
from bot.web.api_common import AuthContext, WebApiError, get_session_for_alias
from bot.web.auth_store import CAP_WRITE_FILES
from bot.web.routes import files_routes
from bot.web.server import WebApiServer


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    (root / "docs" / "资料 #1").mkdir(parents=True)
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(root)), str(storage))
    return manager, root


async def upload_request(manager, parent_path):
    server = object.__new__(WebApiServer)
    server.manager = manager
    auth = AuthContext(user_id=42, token_used=True, capabilities={CAP_WRITE_FILES})
    server._auth_context = lambda _request: auth
    server._can_operate_bot = lambda _auth, alias: alias == "main"
    app = web.Application()
    files_routes.register(app, server)
    query = "?" + urlencode({"parent_path": parent_path}) if parent_path is not None else ""
    request = make_mocked_request("POST", "/api/bots/main/files/upload" + query, app=app)
    request._match_info = await app.router.resolve(request)
    field = SimpleNamespace(name="file", filename="report.bin", read_chunk=AsyncMock(side_effect=[b"\x00\xff", b"contents", b""]))
    request.multipart = AsyncMock(return_value=SimpleNamespace(next=AsyncMock(return_value=field)))
    return await request.match_info.handler(request)


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_kind", ["default", "relative", "absolute"])
async def test_upload_saves_in_target_without_changing_browse_directory(workspace, parent_kind):
    manager, root = workspace
    directory = root if parent_kind == "default" else root / "docs" / "资料 #1"
    parent_path = {"default": None, "relative": "docs/资料 #1", "absolute": str(directory)}[parent_kind]
    session = get_session_for_alias(manager, "main", 42)
    browse_dir = session.browse_dir

    response = await upload_request(manager, parent_path)

    assert response.status == 200
    result = json.loads(response.text)["data"]
    assert Path(result["saved_path"]) == directory / "report.bin"
    assert (directory / "report.bin").read_bytes() == b"\x00\xffcontents"
    assert list(root.rglob("report.bin")) == [directory / "report.bin"]
    assert session.browse_dir == browse_dir
    assert session.working_dir == str(root)


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_kind,code", [
    ("outside_relative", "unsafe_write_path"),
    ("outside_absolute", "unsafe_write_path"),
    ("missing", "dir_not_found"),
    ("file", "dir_not_found"),
])
async def test_upload_rejects_invalid_target_without_falling_back_to_root(workspace, parent_kind, code):
    manager, root = workspace
    outside = root.parent / "outside"
    outside.mkdir()
    (root / "file.txt").write_text("existing", encoding="utf-8")
    parent_path = {
        "outside_relative": "../outside",
        "outside_absolute": str(outside),
        "missing": "missing",
        "file": "file.txt",
    }[parent_kind]

    with pytest.raises(WebApiError) as error:
        await upload_request(manager, parent_path)

    assert error.value.code == code
    assert not list(root.parent.rglob("report.bin"))


@pytest.mark.parametrize("broken", [False, True])
def test_local_entry_operations_preserve_symlink_target(workspace, broken):
    manager, root = workspace
    target = root.parent / "other-directory"
    if not broken:
        target.mkdir()
        (target / "keep.txt").write_text("keep")
    try:
        (root / "shortcut").symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlink creation unavailable: {exc}")
    files_service.rename_path(manager, "main", 42, "shortcut", "renamed")
    files_service.move_path(manager, "main", 42, "renamed", "docs")
    assert (root / "docs" / "renamed").is_symlink()
    files_service.delete_path(manager, "main", 42, "docs/renamed")
    assert not os.path.lexists(root / "docs" / "renamed")
    if not broken:
        assert (target / "keep.txt").read_text() == "keep"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
@pytest.mark.parametrize("mode", [0o755, 0o600])
def test_editor_save_preserves_access_mode(workspace, mode):
    manager, root = workspace
    path = root / "script"
    path.write_text("before")
    path.chmod(mode)
    files_service.write_file_content(manager, "main", 42, "script", "after")
    assert path.read_text() == "after"
    assert stat.S_IMODE(path.stat().st_mode) == mode


@pytest.mark.skipif(os.name != "posix", reason="A POSIX leaf name may contain a backslash")
def test_rename_prefers_the_literal_entry_and_accepts_legacy_separators(workspace):
    manager, root = workspace
    spelling = r"docs\report.txt"
    (root / spelling).write_text("literal")
    nested = root / "docs" / "report.txt"
    nested.write_text("nested")
    files_service.rename_path(manager, "main", 42, spelling, "literal.txt")
    assert (root / "literal.txt").read_text() == "literal"
    assert nested.read_text() == "nested"
    files_service.rename_path(manager, "main", 42, spelling, "renamed.txt")
    assert (nested.parent / "renamed.txt").read_text() == "nested"


@pytest.mark.asyncio
async def test_concurrent_chat_attachments_keep_each_payload(workspace, monkeypatch):
    manager, root = workspace
    folder = root / "attachments"
    monkeypatch.setattr(files_service, "build_chat_attachment_dir", lambda *args, **kwargs: str(folder))
    started = asyncio.Event()
    finish = asyncio.Event()

    async def chunks(payload):
        started.set()
        await finish.wait()
        yield payload

    first = asyncio.create_task(files_service.save_chat_attachment_from_chunks(
        manager, "main", 42, "report.txt", chunks(b"first"),
    ))
    await started.wait()
    second = files_service.save_chat_attachment(manager, "main", 42, "report.txt", b"second")
    finish.set()
    completed = await first
    assert {completed["filename"], second["filename"]} == {"report.txt", "report-1.txt"}
    assert Path(completed["saved_path"]).read_bytes() == b"first"
    assert Path(second["saved_path"]).read_bytes() == b"second"


def test_file_preview_reads_own_local_chat_attachments_without_external_paths(workspace, tmp_path, monkeypatch):
    manager, _root = workspace
    attachments = tmp_path / "home" / "chat-attachments" / "main"
    monkeypatch.setattr(files_service, "get_chat_attachments_dir", lambda alias, user_id: attachments / str(user_id))
    own = attachments / "42" / "notes.txt"
    own.parent.mkdir(parents=True)
    own.write_text("hello", encoding="utf-8")
    other = attachments / "7" / "notes.txt"
    other.parent.mkdir(parents=True)
    other.write_text("other", encoding="utf-8")
    escape = attachments / "42" / "escape.txt"
    escape.symlink_to(tmp_path / "secret.txt")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")

    assert files_service.read_file_content(manager, "main", 42, str(own))["content"] == "hello"
    assert files_service.get_file_metadata(manager, "main", 42, str(own))["path"] == str(own.resolve())
    for blocked in (other, escape):
        with pytest.raises(WebApiError):
            files_service.read_file_content(manager, "main", 42, str(blocked))


def test_chat_attachment_image_reads_only_own_raster_images(workspace, monkeypatch):
    manager, root = workspace
    folder = root / "attachments" / "42"
    folder.mkdir(parents=True)
    monkeypatch.setattr(files_service, "build_chat_attachment_dir", lambda *args, **kwargs: str(folder))
    image = folder / "shot.PNG"
    image.write_bytes(b"\x89PNG")
    outside = root / "secret.png"
    outside.write_bytes(b"secret")

    result = files_service.get_chat_attachment_image(manager, "main", 42, str(image))
    assert result == {"path": str(image.resolve()), "content_type": "image/png", "size": 4}

    escape = folder / "escape.png"
    escape.symlink_to(outside)
    blocked = [
        (str(outside), 403, "attachment_read_forbidden"),
        (str(escape), 403, "attachment_read_forbidden"),
        ("shot.PNG", 400, "invalid_saved_path"),
        (str(folder / "missing.png"), 404, "attachment_not_found"),
    ]
    for name, content in (("vector.svg", b"<svg/>"), ("notes.txt", b"text")):
        (folder / name).write_bytes(content)
        blocked.append((str(folder / name), 415, "unsupported_attachment_image"))
    for saved_path, status, code in blocked:
        with pytest.raises(WebApiError) as error:
            files_service.get_chat_attachment_image(manager, "main", 42, saved_path)
        assert (error.value.status, error.value.code) == (status, code)
