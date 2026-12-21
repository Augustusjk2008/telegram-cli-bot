"""Remote workspace endpoints using the existing Web authentication and SSH pool."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import posixpath
import re
from typing import Any

from aiohttp import hdrs, web

from bot.platform.terminal import PtyWrapper
from bot.remote_workspace.transport import (
    RemoteWorkspaceError, get_remote_workspace_service, join_remote_path, same_or_below,
)
from bot.remote_workspace.tools import resolve_remote_directory
from bot.web.api_common import WebApiError, _require_capability, get_profile_or_raise
from bot.web.auth_store import (
    CAP_MANAGE_BOTS, CAP_MUTATE_BROWSE_STATE, CAP_READ_FILE_CONTENT,
    CAP_TERMINAL_EXEC, CAP_VIEW_FILE_TREE, CAP_WRITE_FILES,
)
from bot.web.file_downloads import abort_transport, content_disposition, download_name, plan_download, version_headers
from bot.web.files_service import (
    is_remote_chat_attachment_path,
    resolve_chat_attachment_path, sanitize_uploaded_filename,
)


def _response(data: dict[str, Any]) -> web.Response:
    response = web.json_response({"ok": True, "data": data}, dumps=lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    response.enable_compression()
    return response


def _relative_target(path: Any, current: str, platform: str = "posix") -> str:
    text = str(path or "").strip()
    return join_remote_path(current, text, platform)


def _is_absolute_request(path: str, platform: str = "posix") -> bool:
    text = path
    if platform == "windows":
        text = text.replace("\\", "/")
        return text.startswith("/") or bool(re.match(r"[A-Za-z]:/", text))
    return text.startswith("/")


def _entry_name(value: Any, platform: str = "posix") -> str:
    name = str(value or "").strip()
    if not name or name in {".", ".."} or "/" in name or "\x00" in name or (platform == "windows" and "\\" in name):
        raise WebApiError(400, "invalid_filename", "请输入有效的文件或文件夹名称")
    return name


def _rebase_browse_dirs(browse_dirs: dict, alias: str, old: str, new: str | None, root: str, platform: str) -> None:
    """Keep browse directories valid after their folder, or a parent folder, moved or was deleted."""
    for key, directory in list(browse_dirs.items()):
        if key[0] != alias or not same_or_below(directory, old, platform):
            continue
        # Only an exact-case prefix can be carried over; any other match returns to the root.
        browse_dirs[key] = new + directory[len(old):] if new is not None and same_or_below(directory, old) else root


_ENTRY_PATH_ERRORS = {
    "files/delete": ("invalid_delete_path", "缺少待删除路径"),
    "files/rename": ("invalid_rename_path", "缺少待重命名路径"),
    "files/move": ("invalid_move_path", "缺少待移动路径"),
    "files/copy": ("invalid_copy_path", "缺少待复制路径"),
}


async def _manage_entry(connection, suffix: str, body: dict, *, alias: str, key: tuple, root: str,
                        current: str, platform: str, browse_dirs: dict) -> dict[str, Any]:
    """Delete, rename, move or copy one entry; paths follow the local file API contract.

    Relative paths resolve against the browse directory like local requests. A client
    whose view differs from it (the desktop tree) sends absolute remote paths and gets
    absolute result paths back.
    """
    requested = body.get("path")
    if not isinstance(requested, str) or not requested.strip():
        raise WebApiError(400, *_ENTRY_PATH_ERRORS[suffix])
    # Never trim: POSIX names may end in spaces, and "build " must not resolve to "build".
    source = join_remote_path(current, requested, platform)

    def shown(path: str) -> str:
        return path if _is_absolute_request(requested, platform) else posixpath.relpath(path, current)

    if suffix == "files/delete":
        try:
            data = await asyncio.to_thread(
                connection.delete_path, source, root=root, confirm_readonly=body.get("confirm_readonly") is True,
            )
        except RemoteWorkspaceError as exc:
            if exc.code != "readonly_confirmation_required":
                raise
            message = (
                f"文件夹 “{requested}” 或其中的内容为只读。确定取消只读并删除整个文件夹吗？"
                if exc.data.get("deleted_type") == "directory"
                else f"文件 “{requested}” 为只读文件。确定取消只读并删除吗？"
            )
            raise WebApiError(409, exc.code, message) from exc
        _rebase_browse_dirs(browse_dirs, alias, data["path"], None, root, platform)
        return {"path": requested, "deleted_type": data["deleted_type"], "working_dir": browse_dirs.get(key, root)}
    if suffix == "files/copy":
        data = await asyncio.to_thread(connection.copy_file, source, root=root)
        return {
            "source_path": requested, "path": shown(data["path"]),
            "file_size_bytes": data["file_size_bytes"], "last_modified_ns": data["last_modified_ns"],
        }
    if suffix == "files/rename":
        data = await asyncio.to_thread(connection.rename_path, source, _entry_name(body.get("new_name"), platform), root=root)
    else:
        target_parent = body.get("target_parent_path") or ""
        if not isinstance(target_parent, str):
            raise WebApiError(400, "invalid_move_target", "目标文件夹无效")
        data = await asyncio.to_thread(
            connection.move_path, source, join_remote_path(current, target_parent, platform), root=root,
        )
    _rebase_browse_dirs(browse_dirs, alias, data["old_path"], data["path"], root, platform)
    return {"old_path": requested, "path": shown(data["path"])}


async def prepare_create(server, auth, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise WebApiError(400, "invalid_remote_workspace", "远程工作区配置必须是对象")
    service = get_remote_workspace_service()
    config = service.connection_config(str(value.get("connection_id") or ""), auth.user_id)
    return await asyncio.to_thread(service.bind_root, config, str(value.get("root") or config["root"]))


async def create_terminal(server, request: web.Request, auth, body: dict[str, Any], size) -> web.Response | None:
    alias = str(request.match_info.get("alias") or body.get("bot_alias") or "").strip().lower()
    if not alias:
        return None
    auth = server._bot_auth(auth, alias)
    _require_capability(auth, CAP_TERMINAL_EXEC)
    profile = get_profile_or_raise(server.manager, alias)
    if not profile.remote_workspace:
        return None
    config = dict(profile.remote_workspace)
    cwd = str(body.get("cwd") or config["root"])
    # Resolve the directory without enumerating its files on each terminal open.
    service = get_remote_workspace_service()
    connection = await asyncio.to_thread(service.get, config)
    cwd = await asyncio.to_thread(resolve_remote_directory, connection, cwd, config["root"], config.get("platform", "posix"))
    cols, rows = size or (120, 40)

    def open_process():
        return PtyWrapper(
            connection.open_terminal(cwd, cols=cols, rows=rows),
            is_pty=True,
            read_timeout_supported=True,
        )

    data = await server._terminal_manager.create(
        auth.user_id, server._resolve_terminal_owner_id(body.get("owner_id")),
        cwd=cwd, shell_type="ssh", cols=cols, rows=rows, process_factory=open_process,
    )
    return _response(data)


def middleware(server):
    browse_dirs: dict[tuple[str, int], str] = {}

    @web.middleware
    async def dispatch(request: web.Request, handler):
        alias = str(request.match_info.get("alias") or "").strip().lower()
        profile = None if not alias else (
            server.manager.main_profile if alias == server.manager.main_profile.alias
            else server.manager.managed_profiles.get(alias)
        )
        if alias and profile is not None and profile.remote_workspace:
            route = request.match_info.route.resource.canonical
            marker = "/api/bots/{alias}/"
            suffix = route.split(marker, 1)[-1] if marker in route else ""
            result = await _workspace_request(server, request, profile, suffix, browse_dirs)
            if result is not None:
                return result
        return await handler(request)

    return dispatch


async def _workspace_request(server, request, profile, suffix, browse_dirs):
    if (request.method, suffix) in {
        ("POST", "chat/attachments"),
        ("POST", "chat/attachments/delete"),
        ("GET", "chat/attachments/image"),
    }:
        # Chat attachments belong to this agent's local control directory.
        return None
    if suffix == "files/html-preview" and request.method == "POST":
        from bot.web.routes.html_preview_routes import reject_remote
        reject_remote(profile)
    if suffix == "files/html-preview/{session_id}" and request.method == "DELETE":
        # Revoking an owned local ticket remains possible after a remote switch.
        return None
    operations = {
        ("GET", "pwd"): CAP_VIEW_FILE_TREE,
        ("GET", "ls"): CAP_VIEW_FILE_TREE,
        ("POST", "cd"): CAP_MUTATE_BROWSE_STATE,
        ("POST", "files/reveal"): CAP_VIEW_FILE_TREE,
        ("GET", "files/read"): CAP_READ_FILE_CONTENT,
        ("GET", "files/download"): CAP_READ_FILE_CONTENT,
        # The page checks a download with HEAD before handing its URL to the browser.
        ("HEAD", "files/download"): CAP_READ_FILE_CONTENT,
        ("POST", "files/write"): CAP_WRITE_FILES,
        ("POST", "files/create"): CAP_WRITE_FILES,
        ("POST", "files/mkdir"): CAP_WRITE_FILES,
        ("POST", "files/upload"): CAP_WRITE_FILES,
        ("POST", "files/rename"): CAP_WRITE_FILES,
        ("POST", "files/move"): CAP_WRITE_FILES,
        ("POST", "files/copy"): CAP_WRITE_FILES,
        ("POST", "files/delete"): CAP_WRITE_FILES,
        ("POST", "exec"): CAP_TERMINAL_EXEC,
    }
    capability = operations.get((request.method, suffix))
    if capability is None:
        # Unsupported workspace features must never act on the local control
        # directory. Conversation/history storage remains local as intended.
        unsupported = suffix.startswith((
            "files/", "workspace/", "debug/", "plugins/", "terminal-actions/",
            "workdir", "chat/attachments",
        )) or suffix in {"debug", "plugins"}
        if unsupported:
            await server._with_capability(request, CAP_VIEW_FILE_TREE)
            raise WebApiError(409, "remote_feature_unavailable", "远程工作区暂不支持此操作")
        return None
    auth = await server._with_capability(request, capability)
    if suffix in {"files/read", "files/download"}:
        filename = request.query.get("filename", "")
        if is_remote_chat_attachment_path(profile, filename):
            resolve_chat_attachment_path(profile.alias, server._chat_user_id(auth), filename, profile=profile)
            return None
    config = profile.remote_workspace
    root = config["root"]
    platform = config.get("platform", "posix")
    key = (profile.alias, auth.user_id)
    current = browse_dirs.get(key, root)
    if suffix == "pwd":
        return _response({"working_dir": root})
    service = get_remote_workspace_service()
    connection = await asyncio.to_thread(service.get, config)
    if suffix == "files/upload":
        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file":
            raise WebApiError(400, "missing_file", "请使用 multipart/form-data 并提供 file 字段")
        filename = sanitize_uploaded_filename(field.filename or "")
        data = bytearray()
        while chunk := await field.read_chunk(size=64 * 1024):
            data.extend(chunk)
        if not data:
            raise WebApiError(400, "empty_file", "文件内容不能为空")
        parent_path = request.query.get("parent_path", "").strip()
        parent = _relative_target(parent_path, current, platform) if parent_path else current
        target = _relative_target(filename, parent, platform)
        result = await asyncio.to_thread(connection.upload_file, target, bytes(data), root=root)
        return _response({"filename": filename, "saved_path": target, "size": result["size"]})
    if suffix == "ls":
        return _response(await asyncio.to_thread(
            connection.list_directory, _relative_target(request.query.get("path"), current, platform), root=root,
        ))
    if suffix == "files/read":
        try:
            limit = max(0, int(request.query.get("lines", "20"))) if request.query.get("mode") == "head" else 0
        except ValueError as exc:
            raise WebApiError(400, "invalid_lines", "行数必须是整数") from exc
        data = await asyncio.to_thread(
            connection.read_file, _relative_target(request.query.get("filename"), current, platform), root=root, limit=limit,
        )
        return _response(data)
    if suffix == "files/download":
        filename = str(request.query.get("filename") or "")
        return await _download(request, connection, _relative_target(filename, current, platform), root, filename)
    body = await server._parse_json(request)
    if suffix == "cd":
        directory = await asyncio.to_thread(resolve_remote_directory, connection, _relative_target(body.get("path"), current, platform), root, platform)
        browse_dirs[key] = directory
        return _response({"working_dir": directory, "is_virtual_root": False})
    if suffix == "files/reveal":
        return _response(await asyncio.to_thread(_reveal, connection, root, current, body.get("path"), platform))
    if suffix == "files/write":
        if not isinstance(body.get("content"), str):
            raise WebApiError(400, "invalid_content", "文件内容必须是文本")
        return _response(await asyncio.to_thread(
            connection.write_file, _relative_target(body.get("path"), current, platform), body["content"], root=root,
            expected_mtime_ns=body.get("expected_mtime_ns"),
            encoding=body.get("encoding") or "utf-8",
        ))
    if suffix in _ENTRY_PATH_ERRORS:
        return _response(await _manage_entry(
            connection, suffix, body, alias=profile.alias, key=key, root=root, current=current,
            platform=platform, browse_dirs=browse_dirs,
        ))
    if suffix in {"files/create", "files/mkdir"}:
        name = _entry_name(body.get("filename" if suffix == "files/create" else "name"), platform)
        parent = _relative_target(body.get("parent_path"), current, platform)
        path = join_remote_path(parent, name, platform)
        if suffix == "files/mkdir":
            data = await asyncio.to_thread(connection.mkdir, path, root=root)
        else:
            data = await asyncio.to_thread(connection.create_file, path, str(body.get("content") or ""), root=root)
        return _response(data)
    if suffix == "exec":
        command = str(body.get("command") or "").strip()
        if not command:
            raise WebApiError(400, "empty_command", "命令不能为空")
        return _response(await asyncio.to_thread(connection.execute, command, root=root))
    return None


async def _download(request: web.Request, connection, target: str, root: str, filename: str) -> web.StreamResponse:
    """Serve a remote file to the browser's download manager, which resumes it with Range."""
    metadata = await asyncio.to_thread(connection.file_metadata, target, root=root)
    size, mtime = int(metadata["size"]), metadata.get("mtime")
    validators = version_headers(mtime, size)
    plan = plan_download(request, size=size, etag=validators.get("ETag"), mtime=mtime)
    if plan.status in {412, 416}:
        return web.Response(status=plan.status, headers=plan.headers)
    response = web.StreamResponse(status=plan.status, headers={
        hdrs.CONTENT_TYPE: mimetypes.guess_type(download_name(filename))[0] or "application/octet-stream",
        hdrs.CONTENT_DISPOSITION: content_disposition(filename),
        hdrs.ACCEPT_RANGES: "bytes",
        **validators,
        **plan.headers,
    })
    response.content_length = plan.length
    if request.method == "HEAD":
        await response.prepare(request)
        await response.write_eof()
        return response
    # Opening first lets a file that changed since the metadata read still answer with an error.
    download = await asyncio.to_thread(
        connection.open_download, target, root=root,
        expected_size=size, expected_mtime=mtime, offset=plan.start, length=plan.length,
    )
    try:
        await response.prepare(request)
        while chunk := await asyncio.to_thread(download.read):
            await response.write(chunk)
    except ConnectionError:
        return response  # The browser cancelled, paused or dropped a parallel slice.
    except BaseException:
        if response.prepared:
            abort_transport(request)
        raise
    finally:
        await asyncio.to_thread(download.close)
    await response.write_eof()
    return response


def _reveal(connection, root: str, current: str, path: Any, platform: str = "posix") -> dict[str, Any]:
    target = _relative_target(path, current, platform)
    if platform != "windows":
        target = posixpath.normpath(target)
    if target != root and not target.startswith(root.rstrip("/") + "/"):
        raise WebApiError(403, "forbidden_path", "路径不在远程工作区内")
    relative = posixpath.relpath(target, root)
    parts = [] if relative == "." else relative.split("/")
    branches = {}
    branch = ""
    for index in range(len(parts) + 1):
        listing = connection.list_directory(posixpath.join(root, branch), root=root)
        branches[branch] = listing["entries"]
        if index == len(parts):
            break
        entry = next((item for item in listing["entries"] if item["name"] == parts[index]), None)
        if entry is None:
            raise WebApiError(404, "path_not_found", "文件或文件夹不存在")
        if not entry["is_dir"]:
            if index < len(parts) - 1:
                raise WebApiError(404, "path_not_found", "文件或文件夹不存在")
            break
        branch = posixpath.join(branch, parts[index])
    return {
        "root_path": root, "highlight_path": "" if relative == "." else relative,
        "expanded_paths": [item for item in branches if item], "branches": branches,
    }


def register(app: web.Application, server) -> None:
    async def agent_tools(request):
        from bot.remote_workspace.chat import resolve_remote_chat_token, remote_workspace_fingerprint
        from bot.remote_workspace.tools import execute_remote_tool
        scoped = resolve_remote_chat_token(request.headers.get("X-TCB-Remote-Token", ""))
        if scoped is None:
            raise WebApiError(401, "remote_agent_unauthorized", "Remote agent capability is invalid")
        profile = get_profile_or_raise(server.manager, scoped.alias)
        if (profile.archived or not profile.enabled or profile.working_dir != scoped.working_dir
                or remote_workspace_fingerprint(profile) != remote_workspace_fingerprint(scoped)):
            raise WebApiError(403, "remote_agent_scope_changed", "Remote agent workspace is no longer active")
        body = await server._parse_json(request)
        try:
            data = await asyncio.to_thread(execute_remote_tool, profile.remote_workspace, str(body.get("tool") or ""), body.get("arguments"))
        except ValueError as exc:
            raise WebApiError(400, "invalid_remote_tool", str(exc)) from exc
        return _response(data)

    async def connect(request):
        auth = await server._with_capability(request, CAP_MANAGE_BOTS)
        body = await server._parse_json(request)
        result = await asyncio.to_thread(get_remote_workspace_service().connect, auth.user_id, body)
        return _response(result)

    async def directories(request):
        auth = await server._with_capability(request, CAP_MANAGE_BOTS)
        service = get_remote_workspace_service()
        config = service.connection_config(request.match_info["connection_id"], auth.user_id)
        connection = await asyncio.to_thread(service.get, config)
        platform = config.get("platform", "posix")
        target = join_remote_path(config["root"], request.query.get("path") or config["root"], platform)
        browse_root = target[:4] if platform == "windows" else "/"
        result = await asyncio.to_thread(connection.list_directory, target, root=browse_root)
        return _response(result)

    async def reconnect(request):
        auth = await server._with_capability(request, CAP_MANAGE_BOTS)
        profile = get_profile_or_raise(server.manager, server._manager_alias(request))
        if not profile.remote_workspace:
            raise WebApiError(400, "not_remote_workspace", "当前智能体没有远程工作区")
        body = await server._parse_json(request)
        # Reauthentication keeps the saved target; only an explicitly confirmed host key may change here.
        config = {**profile.remote_workspace}
        if "replace_host_key" in body and not isinstance(body["replace_host_key"], bool):
            raise WebApiError(400, "invalid_remote_host_key_replacement", "replace_host_key 必须是布尔值")
        replace_host_key = body.get("replace_host_key") is True
        for field in ("key_filename", "platform"):
            if field in body and body[field] != config.get(field, "posix" if field == "platform" else ""):
                raise WebApiError(409, "remote_connection_bound", "重新登录使用已绑定的主机密钥和私钥路径；更换连接配置请编辑智能体")
        if "host_key_fingerprint" in body and body["host_key_fingerprint"] != config.get("host_key_fingerprint"):
            if not replace_host_key:
                raise WebApiError(409, "remote_connection_bound", "更换已绑定的主机密钥需要明确确认")
            config["host_key_fingerprint"] = body["host_key_fingerprint"]
        elif replace_host_key:
            raise WebApiError(400, "invalid_remote_host_key_replacement", "替换主机密钥需要新的指纹")
        for field in ("password", "passphrase", "remember_password", "use_saved_password"):
            if field in body:
                config[field] = body[field]
        if replace_host_key:
            config["replace_host_key"] = True
        result = await asyncio.to_thread(
            get_remote_workspace_service().connect, auth.user_id, config,
            connection_id=config["connection_id"],
        )
        if replace_host_key:
            await server.manager.set_bot_remote_workspace(server._manager_alias(request), result)
        return _response(result)

    async def credentials(request):
        await server._with_capability(request, CAP_MANAGE_BOTS)
        profile = get_profile_or_raise(server.manager, server._manager_alias(request))
        if not profile.remote_workspace:
            raise WebApiError(400, "not_remote_workspace", "当前智能体没有远程工作区")
        result = await asyncio.to_thread(get_remote_workspace_service().credentials_status, profile.remote_workspace)
        return _response(result)

    async def disconnect(request):
        await server._with_capability(request, CAP_MANAGE_BOTS)
        profile = get_profile_or_raise(server.manager, server._manager_alias(request))
        if not profile.remote_workspace:
            raise WebApiError(400, "not_remote_workspace", "当前智能体没有远程工作区")
        connection = get_remote_workspace_service().get(profile.remote_workspace)
        await asyncio.to_thread(connection.close)
        return _response({"disconnected": True})

    app.router.add_post("/api/remote/connections", connect)
    app.router.add_get("/api/remote/connections/{connection_id}/directories", directories)
    app.router.add_post("/api/bots/{alias}/remote/connect", reconnect)
    app.router.add_get("/api/bots/{alias}/remote/credentials", credentials)
    app.router.add_post("/api/bots/{alias}/remote/disconnect", disconnect)
    app.router.add_post("/api/remote/agent-tools", agent_tools)
