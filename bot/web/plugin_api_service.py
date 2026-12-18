from __future__ import annotations

from pathlib import Path
from typing import Any

from bot.chat_identity import chat_session_user_id
from bot.manager import MultiBotManager
from bot.plugins.runtime_installers import RuntimeInstallerError
from bot.web.api_common import AuthContext, _raise, _require_capability, get_profile_or_raise, get_session_for_alias
from bot.web.auth_store import CAP_RUN_PLUGINS, CAP_VIEW_PLUGINS
from bot.web.files_service import is_local_chat_attachment_path, resolve_chat_attachment_path


def _require_real_browser_directory(browser_dir: str) -> str:
    if browser_dir == "::windows-drives::":
        _raise(409, "virtual_directory_unsupported", "当前视图仅用于切换盘符，不能直接执行文件操作")
    return browser_dir


def _get_browser_directory(session) -> str:
    if isinstance(session.browse_dir, str) and session.browse_dir.strip():
        return session.browse_dir
    return session.working_dir


def _is_within_path(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _resolve_safe_path(workspace_root: str, base_dir: str, filename: str) -> str:
    candidate = str(filename or "").strip()
    if not candidate or candidate == "." or "\x00" in candidate:
        _raise(400, "unsafe_path", "文件路径不安全")
    raw_path = Path(candidate).expanduser()
    root = Path(workspace_root).expanduser().resolve()
    base = Path(base_dir).expanduser().resolve()
    if not _is_within_path(root, base):
        _raise(403, "path_outside_workspace", "当前目录不在工作区内")

    # DirectoryPickerDialog returns the selected directory as an absolute path.
    # Accept that form only after resolving it inside the bot workspace; relative
    # plugin inputs remain scoped to the current browser directory.
    resolved = raw_path.resolve() if raw_path.is_absolute() else (base / raw_path).resolve()
    if not _is_within_path(root, resolved):
        _raise(403, "path_outside_workspace", "插件只能访问当前目录或工作区内文件")
    if not raw_path.is_absolute() and not _is_within_path(base, resolved):
        _raise(403, "path_outside_workspace", "插件只能访问当前目录或工作区内文件")
    return resolved.relative_to(root).as_posix()


async def list_plugins(manager: MultiBotManager, auth: AuthContext, refresh: bool = False) -> list[dict[str, Any]]:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    try:
        if refresh:
            return await manager.plugin_service.reload_plugins()
        return manager.plugin_service.list_plugins()
    except ValueError as exc:
        _raise(400, "invalid_plugin_manifest", str(exc))


async def list_installable_plugins(manager: MultiBotManager, auth: AuthContext) -> list[dict[str, Any]]:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    return manager.plugin_service.list_installable_plugins()


def _get_dev_source_path(body: dict[str, Any], auth: AuthContext) -> str:
    source_path = str(body.get("sourcePath") or body.get("source_path") or "").strip()
    if source_path:
        dev_enabled = bool(body.get("dev") or body.get("devMode") or body.get("allowDevSourcePath"))
        if not (auth.is_local_admin and dev_enabled):
            _raise(403, "plugin_source_path_forbidden", "仅管理员开发模式可从目录安装插件")
    return source_path


async def install_plugin(
    manager: MultiBotManager,
    auth: AuthContext,
    body: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    plugin_id = str(body.get("pluginId") or body.get("plugin_id") or body.get("id") or "").strip()
    source_path = _get_dev_source_path(body, auth)
    if not plugin_id and not source_path:
        _raise(400, "missing_plugin_id", "插件 ID 不能为空")
    install_args = {}
    if source_path:
        install_args["source_path"] = source_path
    force = bool(body.get("force") or body.get("overwrite"))
    if not plugin_id:
        plugin_id = None
    try:
        return await manager.plugin_service.install_plugin(plugin_id, force=force, **install_args)
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except FileNotFoundError as exc:
        _raise(400, "invalid_plugin_source", str(exc))
    except FileExistsError as exc:
        _raise(409, "plugin_already_installed", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))


async def install_plugins_from_path(
    manager: MultiBotManager,
    auth: AuthContext,
    body: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    source_path = _get_dev_source_path(body, auth)
    if not source_path:
        _raise(400, "missing_source_path", "插件目录不能为空")
    force = bool(body.get("force") or body.get("overwrite"))
    try:
        return await manager.plugin_service.install_plugins_from_path(source_path, force=force)
    except FileNotFoundError as exc:
        _raise(400, "invalid_plugin_source", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))


async def update_plugin(
    manager: MultiBotManager,
    auth: AuthContext,
    plugin_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    try:
        return await manager.plugin_service.update_plugin(
            plugin_id,
            enabled=body.get("enabled") if "enabled" in body else None,
            config=dict(body.get("config") or {}) if "config" in body else None,
        )
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))


async def uninstall_plugin(manager: MultiBotManager, auth: AuthContext, plugin_id: str) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    try:
        return await manager.plugin_service.uninstall_plugin(plugin_id)
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except OSError as exc:
        _raise(500, "plugin_uninstall_failed", str(exc))


def resolve_plugin_file_target(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    path: str,
) -> dict[str, Any]:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    get_profile_or_raise(manager, alias)
    try:
        return manager.plugin_service.resolve_file_target(path)
    except ValueError as exc:
        _raise(400, "invalid_plugin_manifest", str(exc))


def _resolve_plugin_render_input(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    input_payload: dict[str, Any],
) -> dict[str, Any]:
    resolved = dict(input_payload or {})
    path_value = resolved.get("path")
    if path_value is None:
        return resolved
    profile = get_profile_or_raise(manager, alias)
    attachment_user_id = chat_session_user_id(user_id)
    if is_local_chat_attachment_path(alias, attachment_user_id, str(path_value)) and not profile.remote_workspace:
        # Chat uploads live outside the workspace; grant plugins read access to this one file only.
        attachment = resolve_chat_attachment_path(
            alias, attachment_user_id, str(path_value), profile=profile, action="read",
        )
        resolved["path"] = str(manager.plugin_service.grant_file_read(alias, attachment))
        return resolved
    session = get_session_for_alias(manager, alias, user_id)
    browser_dir = _require_real_browser_directory(_get_browser_directory(session))
    resolved["path"] = _resolve_safe_path(profile.working_dir, browser_dir, str(path_value))
    return resolved


async def render_plugin_view(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    view_id: str,
    input_payload: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    resolved_input = _resolve_plugin_render_input(manager, alias, auth.user_id, input_payload)
    try:
        return await manager.plugin_service.render_view(
            bot_alias=alias,
            plugin_id=plugin_id,
            view_id=view_id,
            input_payload=resolved_input,
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))
    except RuntimeError as exc:
        _raise(500, "plugin_render_failed", str(exc))


async def open_plugin_view(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    view_id: str,
    input_payload: dict[str, Any],
    *,
    isolated_session: bool = False,
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    resolved_input = _resolve_plugin_render_input(manager, alias, auth.user_id, input_payload)
    try:
        return await manager.plugin_service.open_view(
            bot_alias=alias,
            plugin_id=plugin_id,
            view_id=view_id,
            input_payload=resolved_input,
            isolated_session=isolated_session,
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))
    except RuntimeError as exc:
        _raise(500, "plugin_open_failed", str(exc))


async def get_plugin_view_window(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    session_id: str,
    request_payload: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    try:
        return await manager.plugin_service.get_view_window(
            bot_alias=alias,
            plugin_id=plugin_id,
            session_id=session_id,
            request_payload=request_payload,
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_session_not_found", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))
    except RuntimeError as exc:
        _raise(500, "plugin_window_failed", str(exc))


async def dispose_plugin_view(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    session_id: str,
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    try:
        return await manager.plugin_service.dispose_view(
            bot_alias=alias,
            plugin_id=plugin_id,
            session_id=session_id,
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_session_not_found", str(exc))
    except RuntimeError as exc:
        _raise(500, "plugin_dispose_failed", str(exc))


async def invoke_plugin_action(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    try:
        return await manager.plugin_service.invoke_action(
            bot_alias=alias,
            plugin_id=plugin_id,
            view_id=str(body.get("viewId") or "").strip(),
            session_id=str(body.get("sessionId") or "").strip() or None,
            action_id=str(body.get("actionId") or "").strip(),
            payload=dict(body.get("payload") or {}),
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_session_not_found", str(exc))
    except ValueError as exc:
        _raise(400, "invalid_plugin_request", str(exc))
    except RuntimeError as exc:
        _raise(500, "plugin_action_failed", str(exc))


async def install_plugin_runtime(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    plugin_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    if body:
        _raise(400, "runtime_install_payload_forbidden", "运行时安装不接受 URL、路径或运行时 ID")
    if plugin_id != "mermaid-visio":
        _raise(400, "unsupported_plugin_runtime", "当前插件没有受支持的运行时安装器")
    try:
        return await manager.plugin_service.install_plugin_runtime(
            plugin_id=plugin_id,
            audit_context={"account_id": auth.account_id, "bot_alias": alias},
        )
    except KeyError as exc:
        _raise(404, "plugin_not_found", str(exc))
    except RuntimeInstallerError as exc:
        _raise(502, "plugin_runtime_install_failed", str(exc))


def get_plugin_artifact(
    manager: MultiBotManager,
    alias: str,
    auth: AuthContext,
    artifact_id: str,
):
    _require_capability(auth, CAP_RUN_PLUGINS)
    get_profile_or_raise(manager, alias)
    try:
        return manager.plugin_service.get_artifact(bot_alias=alias, artifact_id=artifact_id)
    except KeyError as exc:
        _raise(404, "plugin_artifact_not_found", str(exc))
