from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ClientPayloadError, FormData
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.remote_workspace import RemoteWorkspaceError
from bot.web.api_common import AuthContext, WebApiError
from bot.web.api_common import get_session_for_alias
from bot.web.auth_store import CAP_CHAT_SEND, CAP_GIT_OPS, CAP_MANAGE_BOTS, CAP_MUTATE_BROWSE_STATE, CAP_READ_FILE_CONTENT, CAP_TERMINAL_EXEC, CAP_VIEW_CHAT_HISTORY, CAP_VIEW_FILE_TREE, CAP_WRITE_FILES
from bot.web import api_service
from bot.web import git_backend
from bot.web.routes import remote_routes
from bot.web.server import WebApiServer


CONFIG = {
    "connection_id": "a" * 32,
    "host": "remote.example", "port": 22, "username": "developer", "root": "/srv/project",
    "host_key_fingerprint": "SHA256:" + "a" * 43, "key_filename": "",
}
NEW_CONFIG = {**CONFIG, "connection_id": "b" * 32, "host": "new.example", "root": "/srv/new-project"}


def _server(tmp_path, monkeypatch):
    local = tmp_path / "local-control"
    local.mkdir()
    (local / "private.txt").write_text("local-only", encoding="utf-8")
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    profile = BotProfile(alias="main", working_dir=str(local), remote_workspace=dict(CONFIG))
    manager = MultiBotManager(profile, str(storage))
    monkeypatch.setattr("bot.web.server.WEB_BASE_PATH", "")
    server = WebApiServer(manager, host="127.0.0.1", port=8765)
    auth = AuthContext(user_id=42, token_used=True, account_id="member", capabilities={
        CAP_VIEW_FILE_TREE, CAP_READ_FILE_CONTENT, CAP_WRITE_FILES, CAP_TERMINAL_EXEC, CAP_MANAGE_BOTS,
    })
    monkeypatch.setattr(server, "_auth_context", lambda request: auth)
    monkeypatch.setattr(server, "_can_operate_bot", lambda auth, alias: alias == "main")
    return server, auth


def test_remote_antigravity_cluster_boundary_is_explicit(tmp_path):
    profile = BotProfile(
        alias="remote",
        cli_type="antigravity",
        cli_path="agy",
        working_dir=str(tmp_path),
        remote_workspace=dict(CONFIG),
    )

    with pytest.raises(WebApiError) as error:
        api_service._effective_cli_params(profile, profile.cli_params, "run-remote")

    assert error.value.status == 409
    assert error.value.code == "remote_workspace_cluster_unsupported"


def test_remote_deepseek_cluster_turn_loads_both_mcp_patches(tmp_path, monkeypatch):
    from bot.remote_workspace import chat

    monkeypatch.setattr(chat, "_bindings", {})
    monkeypatch.setattr(chat, "_profile_tokens", {})
    profile = BotProfile(
        alias="remote",
        cli_type="deepseek",
        cli_path="dsh",
        working_dir=str(tmp_path / "control"),
        remote_workspace=dict(CONFIG),
    )
    # A chat turn registers the capability with the host bridge URL before building parameters.
    api_service._prepare_remote_chat_for_api(profile, "http://127.0.0.1:8765")

    params = api_service._effective_cli_params(profile, profile.cli_params, "run-remote")

    extra_args = params.get_params("deepseek")["extra_args"]
    assert extra_args[0::2] == ["--patch", "--patch"]
    servers = [
        json.loads(Path(path).read_text(encoding="utf-8"))[0]["insert"][0]["config"]["serverName"]
        for path in extra_args[1::2]
    ]
    assert servers == ["tcb-cluster", "tcb-remote"]


@pytest.mark.asyncio
async def test_execute_plan_saves_in_remote_workspace_before_creating_conversation(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    connection.mkdir.side_effect = [RemoteWorkspaceError(409, "path_exists", "Exists"), None]
    connection.create_file.side_effect = [RemoteWorkspaceError(409, "path_exists", "Exists"), None]
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr("bot.remote_workspace.get_remote_workspace_service", lambda: service)
    create_conversation = AsyncMock(return_value={"conversation": {"id": "new"}, "messages": []})
    monkeypatch.setattr(api_service, "create_conversation", create_conversation)

    result = await api_service.execute_plan(server.manager, "main", 42, "# Ship\nDo it", title="Ship")

    service.get.assert_called_once_with(CONFIG)
    assert connection.mkdir.call_args_list == [
        (("docs",), {"root": CONFIG["root"]}),
        (("docs/plan",), {"root": CONFIG["root"]}),
    ]
    first_path = connection.create_file.call_args_list[0].args[0]
    second_path = connection.create_file.call_args_list[1].args[0]
    assert first_path.startswith("docs/plan/") and first_path.endswith("-ship.md")
    assert second_path == first_path.removesuffix(".md") + "-2.md"
    assert connection.create_file.call_args_list[1].args[1:] == ("# Ship\nDo it\n",)
    assert connection.create_file.call_args_list[1].kwargs == {"root": CONFIG["root"]}
    assert result["plan_path"] == second_path
    assert second_path in result["execution_message"]
    create_conversation.assert_awaited_once()
    assert not (Path(server.manager.main_profile.working_dir) / "docs" / "plan").exists()


@pytest.mark.asyncio
async def test_remote_files_use_ssh_root_and_enforce_file_permissions(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    connection.list_directory.return_value = {"working_dir": CONFIG["root"], "entries": [{"name": "app.py", "is_dir": False}], "is_virtual_root": False}
    connection.read_file.return_value = {"filename": "app.py", "content": "remote", "last_modified_ns": "123"}
    connection.write_file.return_value = {"path": "app.py", "last_modified_ns": "456"}
    connection.execute.return_value = {"stdout": "/srv/project", "returncode": 0}
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/main/ls")
        assert (await response.json())["data"]["entries"][0]["name"] == "app.py"
        response = await client.get("/api/bots/MAIN/files/read?filename=app.py")
        assert (await response.json())["data"]["content"] == "remote"
        response = await client.post("/api/bots/main/files/write", json={"path": "app.py", "content": "new", "expected_mtime_ns": "123"})
        assert response.status == 200
        connection.write_file.assert_called_once_with("/srv/project/app.py", "new", root="/srv/project", expected_mtime_ns="123", encoding="utf-8")
        auth.capabilities.remove(CAP_WRITE_FILES)
        response = await client.post("/api/bots/main/files/write", json={"path": "app.py", "content": "unauthorized"})
        assert response.status == 403
        assert connection.write_file.call_count == 1
        response = await client.post("/api/bots/MAIN/exec", json={"command": "pwd"})
        assert response.status == 200
        connection.execute.assert_called_once_with("pwd", root="/srv/project")
        response = await client.get("/api/bots/main/workspace/search?query=local-only")
        assert response.status == 409
        assert (await response.json())["error"]["code"] == "remote_feature_unavailable"


class _Download:
    """The requested slice of ``data`` in two chunks, as ``RemoteDownload.read`` returns it."""

    def __init__(self, data, *, offset=0, length=None, **_version):
        window = data[offset:len(data) if length is None else offset + length]
        self.chunks = [window[:5], window[5:]]
        self.closed = False

    def read(self):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_remote_file_download_streams_sftp_bytes(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    payload = b"\x00\xffremote archive"
    connection.file_metadata.return_value = {"size": len(payload)}
    connection.open_download.side_effect = lambda _path, **kwargs: _Download(payload, **kwargs)
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/main/files/download?filename=archive.bin")
        assert response.status == 200
        assert await response.read() == payload
        assert response.headers["Content-Length"] == str(len(payload))
        assert response.headers["Content-Type"].startswith("application/octet-stream")
        assert 'filename="archive.bin"' in response.headers["Content-Disposition"]

    connection.file_metadata.assert_called_once_with(
        "/srv/project/archive.bin", root=CONFIG["root"],
    )
    connection.open_download.assert_called_once_with(
        "/srv/project/archive.bin", root=CONFIG["root"],
        expected_size=len(payload), expected_mtime=None, offset=0, length=len(payload),
    )


@pytest.mark.asyncio
async def test_remote_file_download_resumes_only_the_version_the_client_holds(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    payload = bytes(range(100))
    connection = Mock()
    connection.file_metadata.return_value = {"size": 100, "mtime": 1_800_000_000}
    opened = []

    def open_download(_path, **kwargs):
        opened.append(kwargs)
        return _Download(payload, **kwargs)

    connection.open_download.side_effect = open_download
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    url = "/api/bots/main/files/download?filename=big.bin"

    async with TestClient(TestServer(server._build_app())) as client:
        head = await client.head(url)
        assert head.status == 200
        assert head.headers["Accept-Ranges"] == "bytes"
        assert head.headers["Last-Modified"] == "Fri, 15 Jan 2027 08:00:00 GMT"
        etag = head.headers["ETag"]

        resumed = await client.get(url, headers={"Range": "bytes=60-", "If-Range": etag})
        assert resumed.status == 206
        assert resumed.headers["Content-Range"] == "bytes 60-99/100"
        assert await resumed.read() == payload[60:]
        # A tag from an earlier version restarts with the whole file.
        restarted = await client.get(url, headers={"Range": "bytes=60-", "If-Range": '"6b49d1ff-64"'})
        assert restarted.status == 200
        assert await restarted.read() == payload
        # Chrome checks the parallel slices of a download with If-Match.
        changed = await client.get(url, headers={"Range": "bytes=10-19", "If-Match": '"6b49d1ff-64"'})
        assert changed.status == 412

    assert [(item["offset"], item["length"]) for item in opened] == [(60, 40), (0, 100)]
    assert {(item["expected_size"], item["expected_mtime"]) for item in opened} == {(100, 1_800_000_000)}


@pytest.mark.asyncio
async def test_remote_file_download_failing_midway_ends_the_connection(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    download = _Download(b"0123456789")
    download.chunks[1:] = []
    reads = download.read

    def read():
        if not download.chunks:
            raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while downloading")
        return reads()

    download.read = read
    connection = Mock()
    connection.file_metadata.return_value = {"size": 10, "mtime": 1_800_000_000}
    connection.open_download.return_value = download
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/main/files/download?filename=a.bin")
        assert response.status == 200
        # The browser must see an interrupted transfer it can resume, not wait for the rest.
        with pytest.raises(ClientPayloadError):
            await asyncio.wait_for(response.read(), 5)
    assert download.closed


@pytest.mark.asyncio
async def test_remote_file_download_head_checks_the_file_without_streaming(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    connection.file_metadata.return_value = {"size": 2048}
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.head("/api/bots/main/files/download", params={"filename": "out/报告.pdf"})
        assert response.status == 200
        assert response.headers["Content-Length"] == "2048"
        assert response.headers["Content-Type"] == "application/pdf"
        assert response.headers["Content-Disposition"] == (
            "attachment; filename=\"download\"; filename*=UTF-8''%E6%8A%A5%E5%91%8A.pdf"
        )

    connection.file_metadata.assert_called_once_with("/srv/project/out/报告.pdf", root=CONFIG["root"])
    connection.stream_file.assert_not_called()


def _forbid_local_git(monkeypatch):
    monkeypatch.setattr("bot.web.git_service._run_git", Mock(side_effect=AssertionError("local Git executed")))


def _upload_form(filename, data):
    form = FormData()
    form.add_field("file", data, filename=filename, content_type="application/octet-stream")
    return form


@pytest.mark.asyncio
async def test_remote_chat_attachment_upload_preview_download_and_delete_stay_local(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.update({CAP_CHAT_SEND, CAP_VIEW_CHAT_HISTORY})
    auth.capabilities.remove(CAP_WRITE_FILES)
    service = Mock()
    service.get.side_effect = AssertionError("Chat attachments must not require SSH")
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    control = Path(server.manager.main_profile.working_dir)
    (control / "AGENTS.md").write_text("remote instructions", encoding="utf-8")
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/chat/attachments", data=_upload_form("AGENTS.md", b"attachment"))
        assert response.status == 200, await response.text()
        uploaded = (await response.json())["data"]
        target = Path(uploaded["saved_path"])
        assert target.parent == control / "attachments" / str(server._chat_user_id(auth))
        assert target.read_bytes() == b"attachment"
        assert (control / "AGENTS.md").read_text(encoding="utf-8") == "remote instructions"
        response = await client.post("/api/bots/main/chat/attachments", data=_upload_form("AGENTS.md", b"second"))
        assert response.status == 200
        duplicate = (await response.json())["data"]
        assert duplicate["saved_path"] != uploaded["saved_path"]
        assert target.read_bytes() == b"attachment"

        response = await client.get("/api/bots/main/files/read", params={"filename": str(target), "mode": "cat"})
        assert response.status == 200, await response.text()
        assert (await response.json())["data"]["content"] == "attachment"
        response = await client.get("/api/bots/main/files/download", params={"filename": str(target)})
        assert response.status == 200
        assert await response.read() == b"attachment"
        response = await client.post("/api/bots/main/chat/attachments", data=_upload_form("shot.png", b"\x89PNG"))
        image = Path((await response.json())["data"]["saved_path"])
        response = await client.get("/api/bots/main/chat/attachments/image", params={"saved_path": str(image)})
        assert response.status == 200, await response.text()
        assert response.headers["Content-Type"] == "image/png"
        assert await response.read() == b"\x89PNG"
        response = await client.post("/api/bots/main/chat/attachments/delete", json={"saved_path": str(target)})
        assert response.status == 200
        assert not target.exists()
        assert Path(duplicate["saved_path"]).read_bytes() == b"second"
    service.get.assert_not_called()


@pytest.mark.asyncio
async def test_remote_chat_attachment_scope_and_chat_permissions(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    service = Mock()
    service.get.side_effect = AssertionError("Attachment scope errors must not reach SSH")
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    control = Path(server.manager.main_profile.working_dir)
    other = control / "attachments" / "another-user" / "secret.txt"
    other.parent.mkdir(parents=True)
    other.write_text("private", encoding="utf-8")
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/chat/attachments", data=_upload_form("a.txt", b"no permission"))
        assert response.status == 403
        auth.capabilities.update({CAP_CHAT_SEND, CAP_VIEW_CHAT_HISTORY})
        for endpoint in ("files/read", "files/download"):
            response = await client.get(f"/api/bots/main/{endpoint}", params={"filename": str(other)})
            assert response.status == 403
        response = await client.get("/api/bots/main/chat/attachments/image", params={"saved_path": str(other)})
        assert response.status == 403
        for target in (other, control / "private.txt"):
            response = await client.post("/api/bots/main/chat/attachments/delete", json={"saved_path": str(target)})
            assert response.status == 403
            assert target.exists()
    service.get.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("root,platform", [("/srv/project", "posix"), ("/D:/project", "windows")])
@pytest.mark.parametrize("parent_path", [None, "selected", "absolute"])
async def test_remote_upload_uses_target_directory_and_preserves_bytes(tmp_path, monkeypatch, root, platform, parent_path):
    server, auth = _server(tmp_path, monkeypatch)
    config = {**CONFIG, "root": root, "platform": platform}
    server.manager.main_profile.remote_workspace = config
    auth.capabilities.add(CAP_MUTATE_BROWSE_STATE)
    connection = Mock()
    connection.canonical_root.return_value = root + "/assets"
    payload = b"\x00\xffimage\r\n"
    connection.upload_file.return_value = {"size": len(payload)}
    service = Mock(get=Mock(return_value=connection))
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    parent = root + "/资料 #1" if parent_path == "absolute" else parent_path
    target = root + "/资料 #1" if parent_path == "absolute" else root + "/assets" + ("/selected" if parent_path else "")
    params = {"parent_path": parent} if parent else {}
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/cd", json={"path": "assets"})
        assert response.status == 200
        response = await client.post("/api/bots/main/files/upload", params=params, data=_upload_form("image.bin", payload))
        assert response.status == 200, await response.text()
        assert (await response.json())["data"]["saved_path"] == target + "/image.bin"
        connection.upload_file.assert_called_once_with(target + "/image.bin", payload, root=root)
        response = await client.post("/api/bots/main/files/upload", data=_upload_form("next.bin", payload))
        assert response.status == 200, await response.text()
        connection.upload_file.assert_called_with(root + "/assets/next.bin", payload, root=root)
        auth.capabilities.remove(CAP_WRITE_FILES)
        response = await client.post("/api/bots/main/files/upload", params=params, data=_upload_form("image.bin", payload))
        assert response.status == 403
        assert connection.upload_file.call_count == 2
    assert not (Path(server.manager.main_profile.working_dir) / "image.bin").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload_size,status", [(0, 400), (20 * 1024 * 1024 + 1, 200)])
async def test_remote_upload_accepts_files_over_20mb(tmp_path, monkeypatch, payload_size, status):
    server, _auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    payload = b"x" * payload_size
    connection.upload_file.return_value = {"size": len(payload)}
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: Mock(get=Mock(return_value=connection)))
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/files/upload", data=_upload_form("a.bin", payload))
        assert response.status == status
    if status == 200:
        connection.upload_file.assert_called_once()
        uploaded_target, uploaded_payload = connection.upload_file.call_args.args
        assert uploaded_target == CONFIG["root"] + "/a.bin"
        assert uploaded_payload == payload
        assert connection.upload_file.call_args.kwargs == {"root": CONFIG["root"]}
    else:
        connection.upload_file.assert_not_called()


@pytest.mark.asyncio
async def test_remote_entry_mutations_use_ssh_with_the_local_path_contract(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_MUTATE_BROWSE_STATE)
    connection = Mock()
    connection.canonical_root.side_effect = lambda path: path
    connection.list_directory.return_value = {"working_dir": CONFIG["root"], "entries": [], "is_virtual_root": False}
    connection.rename_path.return_value = {"old_path": "/srv/project/src/a.txt", "path": "/srv/project/src/b.txt"}
    connection.copy_file.return_value = {
        "source_path": "/srv/project/src/c.txt", "path": "/srv/project/src/c 副本.txt",
        "size": 3, "file_size_bytes": 3, "last_modified_ns": "",
    }
    connection.move_path.return_value = {"old_path": "/srv/project/src/b.txt", "path": "/srv/project/lib/b.txt"}
    connection.delete_path.return_value = {"path": "/srv/project/src/old.txt", "deleted_type": "file"}
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: Mock(get=Mock(return_value=connection)))
    async with TestClient(TestServer(server._build_app())) as client:
        assert (await client.post("/api/bots/main/cd", json={"path": "src"})).status == 200
        # Relative paths resolve against the browse directory and come back relative, as local ones do.
        response = await client.post("/api/bots/main/files/rename", json={"path": "a.txt", "new_name": " b.txt "})
        assert (await response.json())["data"] == {"old_path": "a.txt", "path": "b.txt"}
        connection.rename_path.assert_called_once_with("/srv/project/src/a.txt", "b.txt", root=CONFIG["root"])
        response = await client.post("/api/bots/main/files/copy", json={"path": "c.txt"})
        assert (await response.json())["data"] == {
            "source_path": "c.txt", "path": "c 副本.txt", "file_size_bytes": 3, "last_modified_ns": "",
        }
        response = await client.post("/api/bots/main/files/delete", json={"path": "old.txt"})
        assert (await response.json())["data"] == {"path": "old.txt", "deleted_type": "file", "working_dir": "/srv/project/src"}
        connection.delete_path.assert_called_once_with("/srv/project/src/old.txt", root=CONFIG["root"], confirm_readonly=False)
        # The desktop tree sends absolute paths, so its view never depends on the browse directory.
        response = await client.post("/api/bots/main/files/move", json={
            "path": "/srv/project/src/b.txt", "target_parent_path": "/srv/project/lib",
        })
        assert (await response.json())["data"] == {"old_path": "/srv/project/src/b.txt", "path": "/srv/project/lib/b.txt"}
        connection.move_path.assert_called_once_with("/srv/project/src/b.txt", "/srv/project/lib", root=CONFIG["root"])

        for suffix, code in [("delete", "invalid_delete_path"), ("rename", "invalid_rename_path"),
                             ("move", "invalid_move_path"), ("copy", "invalid_copy_path")]:
            response = await client.post(f"/api/bots/main/files/{suffix}", json={"path": " ", "new_name": "x"})
            assert response.status == 400 and (await response.json())["error"]["code"] == code
        response = await client.post("/api/bots/main/files/rename", json={"path": "a.txt", "new_name": "x/y"})
        assert (await response.json())["error"]["code"] == "invalid_filename"

        # Deleting the folder that holds the browse directory returns browsing to the root.
        connection.delete_path.return_value = {"path": "/srv/project/src", "deleted_type": "directory"}
        response = await client.post("/api/bots/main/files/delete", json={"path": "/srv/project/src"})
        assert (await response.json())["data"]["working_dir"] == CONFIG["root"]
        await client.get("/api/bots/main/ls")
        connection.list_directory.assert_called_with(CONFIG["root"] + "/.", root=CONFIG["root"])

        # POSIX names may end in spaces: "build " must never resolve to a sibling "build".
        connection.delete_path.return_value = {"path": "/srv/project/build ", "deleted_type": "directory"}
        response = await client.post("/api/bots/main/files/delete", json={"path": "/srv/project/build "})
        assert response.status == 200
        connection.delete_path.assert_called_with("/srv/project/build ", root=CONFIG["root"], confirm_readonly=False)
        await client.post("/api/bots/main/files/move", json={"path": " a.txt", "target_parent_path": "dest "})
        connection.move_path.assert_called_with("/srv/project/ a.txt", "/srv/project/dest ", root=CONFIG["root"])

        auth.capabilities.remove(CAP_WRITE_FILES)
        for suffix in ("delete", "rename", "move", "copy"):
            response = await client.post(f"/api/bots/main/files/{suffix}", json={"path": "/srv/project/x", "new_name": "y"})
            assert response.status == 403
    assert connection.delete_path.call_count == 3 and connection.rename_path.call_count == 1
    assert (Path(server.manager.main_profile.working_dir) / "private.txt").read_text(encoding="utf-8") == "local-only"


def test_browse_directory_rebase_carries_only_exact_case_prefixes():
    dirs = {("main", 1): "/C:/Work/A/sub", ("main", 2): "/C:/work/a/sub", ("main", 3): "/C:/Work/Ab", ("other", 1): "/C:/Work/A"}
    remote_routes._rebase_browse_dirs(dirs, "main", "/C:/Work/A", "/C:/Work/B", "/C:/Work", "windows")
    assert dirs == {("main", 1): "/C:/Work/B/sub", ("main", 2): "/C:/Work", ("main", 3): "/C:/Work/Ab", ("other", 1): "/C:/Work/A"}
    remote_routes._rebase_browse_dirs(dirs, "main", "/C:/Work/B", None, "/C:/Work", "windows")
    assert dirs[("main", 1)] == "/C:/Work"


@pytest.mark.asyncio
async def test_remote_windows_readonly_delete_asks_before_clearing_read_only(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    config = {**CONFIG, "platform": "windows", "root": "/C:/Projects/demo"}
    server.manager.main_profile.remote_workspace = config
    connection = Mock()
    connection.delete_path.side_effect = [
        RemoteWorkspaceError(409, "readonly_confirmation_required", "read-only", {"deleted_type": "directory"}),
        {"path": "/C:/Projects/demo/repo", "deleted_type": "directory"},
    ]
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: Mock(get=Mock(return_value=connection)))
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/files/delete", json={"path": r"C:\Projects\demo\repo"})
        assert response.status == 409
        error = (await response.json())["error"]
        assert error["code"] == "readonly_confirmation_required"
        assert error["message"] == "文件夹 “C:\\Projects\\demo\\repo” 或其中的内容为只读。确定取消只读并删除整个文件夹吗？"
        response = await client.post("/api/bots/main/files/delete", json={"path": r"C:\Projects\demo\repo", "confirm_readonly": True})
        assert response.status == 200
    assert [item.kwargs["confirm_readonly"] for item in connection.delete_path.call_args_list] == [False, True]
    assert connection.delete_path.call_args.args == ("/C:/Projects/demo/repo",)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,suffix,body,operation,args,kwargs", [
    ("GET", "git", None, "overview", (), {}),
    ("GET", "git/diff?path=a%20b.txt&staged=true", None, "diff", ("a b.txt",), {"staged": True}),
    ("POST", "git/stage", {"paths": ["a b.txt"]}, "stage", (["a b.txt"],), {}),
    ("POST", "git/push", None, "push", (), {}),
    ("POST", "git/merge", None, "merge", (), {}),
])
async def test_remote_git_routes_use_unified_backend_and_preserve_local_isolation(
    tmp_path, monkeypatch, method, suffix, body, operation, args, kwargs,
):
    server, auth = _server(tmp_path, monkeypatch)
    _forbid_local_git(monkeypatch)
    local = Path(server.manager.main_profile.working_dir)
    before = {path.relative_to(local): path.read_bytes() for path in local.rglob("*") if path.is_file()}
    service, connection, git = Mock(), Mock(), Mock()
    service.get.return_value = connection
    payload = {"path": "a b.txt", "diff": "remote diff", "staged": True, "truncated": False} if operation == "diff" else {
        "repo_found": True,
        "can_init": False,
        "working_dir": CONFIG["root"],
        "repo_path": CONFIG["root"],
        "repo_name": "project",
        "current_branch": "main",
        "is_clean": False,
        "ahead_count": 0,
        "behind_count": 0,
        "changed_files": [],
        "changed_files_truncated": False,
        "changed_files_total_estimate": 0,
        "status_truncated": False,
        "untracked_files_truncated": False,
        "count_lower_bound": 0,
        "count_exact": True,
        "truncation_reason": "",
        "recent_commits": [],
    }
    getattr(git, operation).return_value = payload
    factory = Mock(return_value=git)
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    monkeypatch.setattr(git_backend, "RemoteGitService", factory)
    async with TestClient(TestServer(server._build_app())) as client:
        url = f"/api/bots/MAIN/{suffix}"
        response = await client.request(method, url, json=body)
        assert response.status == 403
        service.get.assert_not_called()
        auth.capabilities.add(CAP_GIT_OPS)
        # Git access does not require file-tree permission.
        auth.capabilities.remove(CAP_VIEW_FILE_TREE)
        response = await client.request(method, url, json=body)
        assert response.status == 200, await response.text()
        data = (await response.json())["data"]
        assert (data["overview"] if operation in {"stage", "push", "merge"} else data) == payload
        factory.assert_called_once_with(connection, CONFIG["root"])
        getattr(git, operation).assert_called_once_with(*args, **kwargs)
        monkeypatch.setattr(server, "_can_operate_bot", lambda auth, alias: False)
        response = await client.request(method, url, json=body)
        assert response.status == 403
        assert getattr(git, operation).call_count == 1
    assert {path.relative_to(local): path.read_bytes() for path in local.rglob("*") if path.is_file()} == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,suffix,body,operation,args,payload",
    [
        ("POST", "git/branches/reset", {"commit": "a" * 40, "mode": "hard"}, "branch_reset",
         ("a" * 40, "hard"), {"head_commit": "a" * 40}),
        ("POST", "git/discard", {"paths": ["a b.txt"]}, "discard",
         (["a b.txt"],), {"repo_found": True}),
        ("PUT", "git/identity", {"scope": "local", "name": "Name", "email": "name@example.com"},
         "identity_update", (), {"repo_found": True}),
    ],
)
async def test_remote_git_mutation_routes_delegate_body_response_and_permissions(
    tmp_path, monkeypatch, method, suffix, body, operation, args, payload,
):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    _forbid_local_git(monkeypatch)
    service, connection, git = Mock(), Mock(), Mock()
    service.get.return_value = connection
    getattr(git, operation).return_value = payload
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    factory = Mock(return_value=git)
    monkeypatch.setattr(git_backend, "RemoteGitService", factory)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.request(method, f"/api/bots/main/{suffix}", json=body)
        assert response.status == 200, await response.text()
        data = (await response.json())["data"]
        assert data.get("overview", data) == payload

    factory.assert_called_once_with(connection, CONFIG["root"])
    if operation == "identity_update":
        getattr(git, operation).assert_called_once_with(
            scope="local", name="Name", email="name@example.com",
        )
    else:
        getattr(git, operation).assert_called_once_with(*args)


@pytest.mark.asyncio
async def test_remote_git_sync_routes_preserve_error_code_and_data(tmp_path, monkeypatch):
    operation = "pull"
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    service, connection, git = Mock(), Mock(), Mock()
    service.get.return_value = connection
    error_data = {"operation": operation, "outcome": "unknown", "refresh_required": True}
    getattr(git, operation).side_effect = RemoteWorkspaceError(502, "git_remote_network_failed", "network failed", error_data)
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    monkeypatch.setattr(git_backend, "RemoteGitService", Mock(return_value=git))

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post(f"/api/bots/main/git/{operation}")
        payload = await response.json()

    assert response.status == 502
    assert payload["error"] == {
        "code": "git_remote_network_failed",
        "message": "network failed",
        "data": error_data,
    }
    getattr(git, operation).assert_called_once_with()


@pytest.mark.asyncio
async def test_remote_global_identity_update_requires_admin_capability(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    service = Mock()
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.put(
            "/api/bots/main/git/identity",
            json={"scope": "global", "name": "Name", "email": "name@example.com"},
        )
        assert response.status == 403
    service.get.assert_not_called()


@pytest.mark.asyncio
async def test_all_other_remote_git_routes_remain_unavailable(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    _forbid_local_git(monkeypatch)
    service = Mock()
    service.get.return_value = Mock()
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    app = server._build_app()
    allowed = {
        ("GET", "git"), ("GET", "git/capabilities"), ("GET", "git/diff"),
        ("GET", "git/tree-status"), ("GET", "git/graph"), ("GET", "git/branches"),
        ("GET", "git/stashes"), ("GET", "git/identity"),
        ("GET", "git/commit-message/config"),
        ("POST", "git/branches"), ("POST", "git/branches/switch"), ("POST", "git/branches/reset"),
        ("POST", "git/stashes/apply"), ("POST", "git/stashes/drop"),
        ("PATCH", "git/commit-message/config"), ("POST", "git/commit-message/config/reset"),
        ("POST", "git/commit-message/generate"),
        ("PUT", "git/identity"), ("POST", "git/discard"), ("POST", "git/discard-all"),
        ("POST", "git/init"), ("POST", "git/stage"), ("POST", "git/unstage"), ("POST", "git/commit"),
        ("POST", "git/fetch"), ("POST", "git/pull"), ("POST", "git/merge"), ("POST", "git/push"),
        ("GET", "git/remotes"), ("POST", "git/remotes"), ("POST", "git/remotes/update"),
        ("POST", "git/remotes/remove"), ("POST", "git/publish"),
        ("POST", "git/stash/pop"),
        ("POST", "git/smart-commit"), ("GET", "git/smart-commit/active"),
        ("GET", "git/smart-commit/{job_id}"), ("POST", "git/clone"),
        ("POST", "git/operations"), ("GET", "git/operations/active"),
        ("GET", "git/operations/{operation_id}"),
    }
    routes = [(route.method, route.resource.canonical) for route in app.router.routes()
              if route.method != "HEAD" and route.resource.canonical.startswith("/api/bots/{alias}/git")]
    async with TestClient(TestServer(app)) as client:
        for method, path in routes:
            suffix = path.removeprefix("/api/bots/{alias}/")
            if (method, suffix) in allowed:
                continue
            url = path.replace("{alias}", "main").replace("{job_id}", "test-job")
            response = await client.request(method, url, json={})
            assert response.status == 409, (method, path, await response.text())
            assert (await response.json())["error"]["code"] == "remote_feature_unavailable"
        auth.capabilities.remove(CAP_GIT_OPS)
        response = await client.post("/api/bots/main/git/init", json={})
        assert response.status == 403
    assert service.get.call_count == len(routes) - len(allowed)


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix, operation, args, payload", [
    ("git/tree-status", "tree_status", (), {"repo_found": True, "items": {"file.txt": "modified"}}),
    ("git/graph?scope=current&limit=2&cursor=next", "graph", ("current", "2", "next"), {"repo_found": True, "scope": "current", "nodes": []}),
])
async def test_remote_git_read_only_routes_delegate_to_remote_backend(tmp_path, monkeypatch, suffix, operation, args, payload):
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    service, connection, git = Mock(), Mock(), Mock()
    service.get.return_value = connection
    getattr(git, operation).return_value = payload
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    monkeypatch.setattr(git_backend, "RemoteGitService", Mock(return_value=git))

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get(f"/api/bots/main/{suffix}")
        assert response.status == 200, await response.text()
        assert (await response.json())["data"] == payload

    getattr(git, operation).assert_called_once_with(*args)


@pytest.mark.asyncio
async def test_remote_git_preserves_error_codes(tmp_path, monkeypatch):
    status, code = 401, "remote_auth_failed"
    server, auth = _server(tmp_path, monkeypatch)
    auth.capabilities.add(CAP_GIT_OPS)
    service = Mock()
    service.get.side_effect = remote_routes.RemoteWorkspaceError(status, code, "remote failure")
    monkeypatch.setattr(git_backend, "get_remote_workspace_service", lambda: service)
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/main/git")
        assert response.status == status
        assert (await response.json())["error"]["code"] == code


@pytest.mark.asyncio
@pytest.mark.parametrize("route_alias", ["", "MAIN"])
async def test_remote_terminal_checks_bot_access_and_uses_remote_factory(tmp_path, monkeypatch, route_alias):
    server, auth = _server(tmp_path, monkeypatch)
    connection = Mock()
    connection.canonical_root.return_value = "/srv/project/subdir"
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    server._terminal_manager.create = AsyncMock(return_value={"started": True})
    request = make_mocked_request("POST", "/api/terminal/session/create", match_info={"alias": route_alias} if route_alias else {})
    body = {"owner_id": "tab-1", "cwd": "/srv/project/subdir", **({} if route_alias else {"bot_alias": "main"})}
    response = await remote_routes.create_terminal(server, request, auth, body, (90, 30))
    assert response.status == 200
    call = server._terminal_manager.create.call_args
    assert call.args == (42, "tab-1")
    assert call.kwargs["cwd"] == "/srv/project/subdir"
    process = call.kwargs["process_factory"]()
    assert process.is_pty is True
    connection.open_terminal.assert_called_once_with("/srv/project/subdir", cols=90, rows=30)
    monkeypatch.setattr(server, "_can_operate_bot", lambda auth, alias: False)
    with pytest.raises(WebApiError, match="无权访问"):
        await remote_routes.create_terminal(server, request, auth, body, (90, 30))
    assert server._terminal_manager.create.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("target", [CONFIG, {**CONFIG, "platform": "windows", "root": "/C:/Projects/demo"}])
async def test_remote_bot_persistence_keeps_local_runtime_separate(tmp_path, monkeypatch, target):
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(tmp_path)), str(storage))
    profile = await manager.add_bot(
        "remote", cli_path=sys.executable,
        remote_workspace={**target, "password": "must-not-persist"},
    )
    assert Path(profile.working_dir).is_dir()
    assert Path(profile.working_dir).is_relative_to(tmp_path / "runtime-data" / "remote-workspaces")
    assert profile.remote_workspace["root"] == target["root"]
    assert profile.remote_workspace.get("platform") == target.get("platform")
    assert "must-not-persist" not in storage.read_text(encoding="utf-8")
    reloaded = MultiBotManager(manager.main_profile, str(storage)).managed_profiles["remote"]
    assert reloaded.remote_workspace == profile.remote_workspace
    with pytest.raises(ValueError, match="工作区已绑定"):
        await manager.set_bot_workdir("remote", str(tmp_path))


@pytest.mark.asyncio
async def test_remote_draft_connection_is_checked_before_binding_root():
    service = Mock()
    service.connection_config.side_effect = WebApiError(403, "forbidden", "connection belongs to another user")
    from unittest.mock import patch
    with patch.object(remote_routes, "get_remote_workspace_service", return_value=service):
        with pytest.raises(WebApiError):
            await remote_routes.prepare_create(SimpleNamespace(), SimpleNamespace(user_id=42), {"connection_id": "other", "root": "/etc"})
    service.bind_root.assert_not_called()


@pytest.mark.asyncio
async def test_existing_remote_bot_update_checks_draft_owner_and_resets_session(tmp_path, monkeypatch):
    from bot.remote_workspace.chat import prepare_remote_chat, resolve_remote_chat_token

    server, auth = _server(tmp_path, monkeypatch)
    profile = server.manager.main_profile
    control_dir = profile.working_dir
    session = get_session_for_alias(server.manager, "main", auth.user_id)
    session.codex_session_id = "codex-old"
    session.active_conversation_id = "conversation-old"
    prior_epoch = session.session_epoch
    old_bridge = prepare_remote_chat(profile, "http://127.0.0.1:8765")
    import json
    old_token = json.loads(old_bridge.config_path.read_text(encoding="utf-8"))["token"]

    service = Mock()
    service.connection_config.return_value = NEW_CONFIG
    service.bind_root.return_value = NEW_CONFIG
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    history = Mock()
    history.has_active_conversation.return_value = True
    history.summarize_active_conversation.return_value = {"history_count": 1}
    monkeypatch.setattr(api_service, "_get_chat_history_service", lambda _session: history)
    body = {"remote_workspace": {
        "connection_id": NEW_CONFIG["connection_id"], "root": NEW_CONFIG["root"],
        "host": "forged.example", "password": "must-not-persist",
    }}

    async with TestClient(TestServer(server._build_app())) as client:
        session.is_processing = True
        response = await client.patch("/api/admin/bots/main/workdir", json={**body, "force_reset": True})
        assert response.status == 409
        assert (await response.json())["error"]["code"] == "workdir_change_blocked_processing"
        session.is_processing = False

        response = await client.patch("/api/admin/bots/main/workdir", json=body)
        payload = await response.json()
        assert response.status == 409
        assert payload["error"]["code"] == "workdir_change_requires_reset"
        assert payload["error"]["data"]["current_working_dir"] == CONFIG["root"]
        assert payload["error"]["data"]["requested_working_dir"] == NEW_CONFIG["root"]
        assert profile.remote_workspace == CONFIG
        assert session.codex_session_id == "codex-old"

        service.connection_config.side_effect = remote_routes.RemoteWorkspaceError(404, "remote_connection_not_found", "Remote connection not found")
        response = await client.patch("/api/admin/bots/main/workdir", json={**body, "force_reset": True})
        assert response.status == 404
        assert profile.remote_workspace == CONFIG
        service.connection_config.side_effect = None

        auth.capabilities.remove(CAP_MANAGE_BOTS)
        response = await client.patch("/api/admin/bots/main/workdir", json={**body, "force_reset": True})
        assert response.status == 403
        assert profile.remote_workspace == CONFIG
        auth.capabilities.add(CAP_MANAGE_BOTS)

        checked_connections = service.connection_config.call_count
        monkeypatch.setattr(server, "_can_operate_bot", lambda _auth, _alias: False)
        response = await client.patch("/api/admin/bots/main/workdir", json={**body, "force_reset": True})
        assert response.status == 403
        assert service.connection_config.call_count == checked_connections
        monkeypatch.setattr(server, "_can_operate_bot", lambda _auth, alias: alias == "main")

        response = await client.patch("/api/admin/bots/main/workdir", json={**body, "force_reset": True})
        payload = await response.json()
        assert response.status == 200, payload
        assert payload["data"]["bot"]["remote_workspace"] == NEW_CONFIG

    service.connection_config.assert_called_with(NEW_CONFIG["connection_id"], auth.user_id)
    service.bind_root.assert_called_with(NEW_CONFIG, NEW_CONFIG["root"])
    history.reset_active_conversation.assert_called_once_with(session)
    assert profile.working_dir == control_dir
    assert profile.remote_workspace == NEW_CONFIG
    assert session.codex_session_id is None
    assert session.active_conversation_id is None
    assert session.session_epoch == prior_epoch + 1
    assert NEW_CONFIG["host"] in (Path(control_dir) / "AGENTS.md").read_text(encoding="utf-8")
    assert resolve_remote_chat_token(old_token) is None
    reloaded = MultiBotManager(BotProfile(alias="main", working_dir=control_dir), str(server.manager.storage_file))
    assert reloaded.main_profile.remote_workspace == NEW_CONFIG
    assert "must-not-persist" not in server.manager.app_settings_file.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_managed_remote_bot_update_persists_same_control_directory(tmp_path):
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(tmp_path)), str(storage))
    profile = await manager.add_bot(
        "remote", cli_path=sys.executable,
        remote_workspace=CONFIG,
    )
    control_dir = profile.working_dir

    await manager.set_bot_remote_workspace("remote", NEW_CONFIG)

    assert profile.working_dir == control_dir
    assert NEW_CONFIG["root"] in (Path(control_dir) / "CLAUDE.md").read_text(encoding="utf-8")
    reloaded = MultiBotManager(manager.main_profile, str(storage)).managed_profiles["remote"]
    assert reloaded.remote_workspace == NEW_CONFIG
    assert reloaded.working_dir == control_dir


@pytest.mark.asyncio
async def test_failed_remote_bot_save_restores_profile_and_instructions(tmp_path, monkeypatch):
    storage = tmp_path / "bots.json"
    storage.write_text('{"bots": []}', encoding="utf-8")
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(tmp_path)), str(storage))
    profile = await manager.add_bot(
        "remote", cli_path=sys.executable,
        remote_workspace=CONFIG,
    )
    instructions = Path(profile.working_dir) / "AGENTS.md"
    before = instructions.read_text(encoding="utf-8")
    monkeypatch.setattr(manager, "_save_profiles", Mock(side_effect=OSError("save failed")))

    with pytest.raises(OSError, match="save failed"):
        await manager.set_bot_remote_workspace("remote", NEW_CONFIG)

    assert profile.remote_workspace == CONFIG
    assert instructions.read_text(encoding="utf-8") == before
    assert MultiBotManager(manager.main_profile, str(storage)).managed_profiles["remote"].remote_workspace == CONFIG


@pytest.mark.asyncio
async def test_ssh_login_confirmation_and_remote_creation_contract(tmp_path, monkeypatch):
    from bot.web.permission_store import BotPermissionStore

    server, auth = _server(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "_can_operate_bot", lambda auth, alias: True)
    monkeypatch.setattr("bot.web.server._BOT_PERMISSION_STORE", BotPermissionStore(tmp_path / "permissions.json"))
    service = Mock()
    service.connect.side_effect = [
        remote_routes.RemoteWorkspaceError(409, "host_key_confirmation_required", "Confirm host key", {"host_key_fingerprint": CONFIG["host_key_fingerprint"]}),
        dict(CONFIG),
    ]
    service.connection_config.return_value = dict(CONFIG)
    service.bind_root.return_value = dict(CONFIG)
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    async with TestClient(TestServer(server._build_app())) as client:
        login = {"host": CONFIG["host"], "username": CONFIG["username"], "password": "secret"}
        response = await client.post("/api/remote/connections", json=login)
        payload = await response.json()
        assert response.status == 409
        assert payload["error"]["code"] == "remote_host_key_unknown"
        assert payload["error"]["data"]["fingerprint"] == CONFIG["host_key_fingerprint"]
        response = await client.post("/api/remote/connections", json={**login, "host_key_fingerprint": CONFIG["host_key_fingerprint"]})
        assert response.status == 200
        response = await client.post("/api/admin/bots", json={
            "alias": "remote", "cli_path": sys.executable,
            "remote_workspace": {"connection_id": CONFIG["connection_id"], "root": CONFIG["root"]},
        })
        data = await response.json()
        assert response.status == 200, data
        bot = data["data"]["bot"]
        assert bot["remote_workspace"] == CONFIG
        assert CONFIG["root"] in (Path(bot["working_dir"]) / "AGENTS.md").read_text(encoding="utf-8")
        service.connection_config.assert_called_once_with(CONFIG["connection_id"], auth.user_id)


@pytest.mark.asyncio
async def test_disconnect_remote_closes_only_an_authorized_bot_connection(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    service = Mock()
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/MAIN/remote/disconnect")
        assert response.status == 200
        assert (await response.json())["data"] == {"disconnected": True}
        service.get.assert_called_once_with(CONFIG)
        service.get.return_value.close.assert_called_once_with()

        auth.capabilities.remove(CAP_MANAGE_BOTS)
        response = await client.post("/api/bots/main/remote/disconnect")
        assert response.status == 403
        service.get.return_value.close.assert_called_once()


@pytest.mark.asyncio
async def test_credentials_status_and_saved_password_reconnect_require_bot_authorization(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    service = Mock()
    service.credentials_status.return_value = {"password_saved": True}
    service.connect.return_value = CONFIG
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    body = {
        "remember_password": False, "use_saved_password": True,
        "connection_id": "another-connection", "host": "attacker.example", "username": "attacker",
    }
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/MAIN/remote/credentials")
        assert response.status == 200
        assert await response.json() == {"ok": True, "data": {"password_saved": True}}
        service.credentials_status.assert_called_once_with(CONFIG)
        response = await client.post("/api/bots/main/remote/connect", json=body)
        assert response.status == 200
        service.connect.assert_called_once_with(
            auth.user_id, {**CONFIG, "remember_password": False, "use_saved_password": True},
            connection_id=CONFIG["connection_id"],
        )

        auth.capabilities.remove(CAP_MANAGE_BOTS)
        for method, path in [("get", "credentials"), ("post", "connect")]:
            response = await getattr(client, method)(f"/api/bots/main/remote/{path}")
            assert response.status == 403
        auth.capabilities.add(CAP_MANAGE_BOTS)
        monkeypatch.setattr(server, "_can_operate_bot", lambda _auth, _alias: False)
        for method, path in [("get", "credentials"), ("post", "connect")]:
            response = await getattr(client, method)(f"/api/bots/main/remote/{path}")
            assert response.status == 403
        service.credentials_status.assert_called_once()
        service.connect.assert_called_once()


@pytest.mark.asyncio
async def test_reconnect_can_explicitly_replace_host_key_without_changing_bot_identity(tmp_path, monkeypatch):
    server, auth = _server(tmp_path, monkeypatch)
    new_fingerprint = "SHA256:" + "b" * 43
    result = {**CONFIG, "host_key_fingerprint": new_fingerprint}
    service = Mock()
    service.connect.return_value = result
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    server.manager.set_bot_remote_workspace = AsyncMock()

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/bots/main/remote/connect", json={
            "host_key_fingerprint": new_fingerprint,
            "replace_host_key": True,
            "password": "secret",
        })

    assert response.status == 200
    service.connect.assert_called_once_with(
        auth.user_id,
        {**CONFIG, "host_key_fingerprint": new_fingerprint, "replace_host_key": True, "password": "secret"},
        connection_id=CONFIG["connection_id"],
    )
    server.manager.set_bot_remote_workspace.assert_awaited_once_with("main", result)


@pytest.mark.asyncio
async def test_agent_bridge_scopes_tokens_and_rejects_changed_workspaces(tmp_path, monkeypatch):
    from bot.remote_workspace.chat import prepare_remote_chat
    from bot.remote_workspace import tools

    server, _auth = _server(tmp_path, monkeypatch)
    profile = server.manager.main_profile
    bridge = prepare_remote_chat(profile, "http://127.0.0.1:8765")
    import json
    token = json.loads(bridge.config_path.read_text(encoding="utf-8"))["token"]
    execute = Mock(return_value={"stdout": "remote", "returncode": 0})
    monkeypatch.setattr(tools, "execute_remote_tool", execute)
    body = {"tool": "exec", "arguments": {"commands": ["pwd"]}}
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.post("/api/remote/agent-tools", json=body)
        assert response.status == 401
        response = await client.post("/api/remote/agent-tools", json=body, headers={"X-TCB-Remote-Token": token})
        assert response.status == 200
        assert execute.call_args.args[0]["root"] == "/srv/project"
        profile.remote_workspace = {**CONFIG, "root": "/srv/different"}
        response = await client.post("/api/remote/agent-tools", json=body, headers={"X-TCB-Remote-Token": token})
        assert response.status == 401
        assert execute.call_count == 1


def test_agent_tools_batch_commands_and_edit_with_optimistic_version(monkeypatch):
    from bot.remote_workspace import tools

    connection = Mock()
    connection.canonical_root.return_value = "/srv/project/src"
    connection.execute.return_value = {"stdout": "ok", "returncode": 0}
    service = Mock()
    service.get.return_value = connection
    monkeypatch.setattr(tools, "get_remote_workspace_service", lambda: service)
    tools.execute_remote_tool(CONFIG, "exec", {"commands": ["pwd", "ls"], "cwd": "src"})
    connection.execute.assert_called_once_with("set -e\npwd\nls", root="/srv/project/src", timeout=60, max_output=12000)
    connection.read_file.return_value = {"content": "old text", "last_modified_ns": "17", "encoding": "utf-8-sig"}
    tools.execute_remote_tool(CONFIG, "edit", {"path": "app.py", "old_text": "old", "new_text": "new"})
    connection.write_file.assert_called_once_with("app.py", "new text", root="/srv/project", expected_mtime_ns="17", encoding="utf-8-sig")
    connection.read_file.return_value["content"] = "old old"
    with pytest.raises(remote_routes.RemoteWorkspaceError, match="exactly once"):
        tools.execute_remote_tool(CONFIG, "edit", {"path": "app.py", "old_text": "old", "new_text": "new"})
    assert connection.write_file.call_count == 1


@pytest.mark.asyncio
async def test_windows_routes_normalize_native_paths_and_bind_platform(tmp_path, monkeypatch):
    server, _auth = _server(tmp_path, monkeypatch)
    config = {**CONFIG, "platform": "windows", "root": "/C:/Projects/demo"}
    server.manager.main_profile.remote_workspace = config
    service, connection = Mock(), Mock()
    service.get.return_value = connection
    service.connection_config.return_value = config
    connection.read_file.return_value = {"filename": "中文.txt", "content": "hello", "last_modified_ns": "hash"}
    connection.list_directory.return_value = {"working_dir": "/D:/code", "entries": [], "is_virtual_root": False}
    monkeypatch.setattr(remote_routes, "get_remote_workspace_service", lambda: service)
    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/bots/main/files/read", params={"filename": r"C:\Projects\demo\中文.txt"})
        assert response.status == 200
        connection.read_file.assert_called_once_with("/C:/Projects/demo/中文.txt", root=config["root"], limit=0)
        response = await client.get(f"/api/remote/connections/{config['connection_id']}/directories", params={"path": r"D:\code"})
        assert response.status == 200
        connection.list_directory.assert_called_once_with("/D:/code", root="/D:/")
        response = await client.post("/api/bots/main/remote/connect", json={"platform": "posix", "password": "secret"})
        assert response.status == 409
        service.connect.assert_not_called()
