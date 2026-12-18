from __future__ import annotations

from pathlib import Path

import pytest

from bot.chat_identity import chat_session_user_id
from bot.web.api_common import WebApiError
from bot.web.plugin_api_service import _resolve_safe_path


def test_resolve_safe_path_accepts_absolute_picker_path_inside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    current = workspace / "src"
    current.mkdir()
    selected = workspace / "docs"
    selected.mkdir()

    assert _resolve_safe_path(str(workspace), str(current), str(selected)) == "docs"


def test_resolve_safe_path_keeps_relative_inputs_under_current_directory(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    current = workspace / "src"
    current.mkdir()
    (workspace / "docs").mkdir()

    assert _resolve_safe_path(str(workspace), str(current), "main.py") == "src/main.py"
    with pytest.raises(WebApiError) as exc_info:
        _resolve_safe_path(str(workspace), str(current), "../docs")
    assert exc_info.value.status == 403
    assert exc_info.value.code == "path_outside_workspace"


def test_resolve_safe_path_rejects_absolute_picker_path_outside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    current = workspace / "src"
    current.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    with pytest.raises(WebApiError) as exc_info:
        _resolve_safe_path(str(workspace), str(current), str(outside))
    assert exc_info.value.status == 403
    assert exc_info.value.code == "path_outside_workspace"


def test_dev_source_path_allows_remote_admin_with_dev_flag() -> None:
    from bot.web.api_common import AuthContext
    from bot.web.plugin_api_service import _get_dev_source_path

    admin = AuthContext(user_id=1, token_used=True, account_id="local-admin", is_local_admin=True)
    assert _get_dev_source_path({"sourcePath": "/srv/plugins", "allowDevSourcePath": True}, admin) == "/srv/plugins"


def test_dev_source_path_rejects_non_admin_and_missing_dev_flag() -> None:
    from bot.web.api_common import AuthContext
    from bot.web.plugin_api_service import _get_dev_source_path

    member = AuthContext(user_id=2, token_used=True)
    for body in ({"sourcePath": "/srv/plugins", "allowDevSourcePath": True}, {"sourcePath": "/srv/plugins"}):
        with pytest.raises(WebApiError) as exc_info:
            _get_dev_source_path(dict(body), member)
        assert exc_info.value.status == 403
        assert exc_info.value.code == "plugin_source_path_forbidden"


@pytest.mark.asyncio
async def test_plugin_input_opens_own_chat_attachment_with_read_only_grant(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    from bot.plugins.host_api import PluginHostContext
    from bot.plugins.service import PluginService
    from bot.web import files_service, plugin_api_service
    from tests.test_plugins_host_api import _limits, _manifest

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    attachments = tmp_path / "home" / "chat-attachments" / "main"
    monkeypatch.setattr(files_service, "get_chat_attachments_dir", lambda alias, user_id: attachments / str(user_id))
    own_dir = attachments / str(chat_session_user_id(7))
    own_dir.mkdir(parents=True)
    report = own_dir / "report.docx"
    report.write_bytes(b"docx")
    sibling = own_dir / "other.docx"
    sibling.write_bytes(b"other")
    profile = SimpleNamespace(alias="main", working_dir=str(workspace), remote_workspace=None)
    monkeypatch.setattr(plugin_api_service, "get_profile_or_raise", lambda manager, alias: profile)
    service = PluginService(
        tmp_path, tmp_path / "plugins", tmp_path / "bundled", workspace_root_for=lambda _alias: workspace,
    )
    manager = SimpleNamespace(plugin_service=service)

    resolved = plugin_api_service._resolve_plugin_render_input(manager, "main", 7, {"path": str(report)})
    assert resolved == {"path": str(report.resolve())}
    assert service._resolve_input_payload("main", resolved)["path"] == str(report.resolve())

    context = PluginHostContext(bot_alias="main", plugin_id="limited", workspace_root=workspace)
    manifest = _manifest(tmp_path, limits=_limits(read_bytes=1024), workspace_write=True)
    read = await service.host_api.dispatch(context, manifest, "host.workspace.read_bytes", {"path": str(report)})
    assert read["contentBase64"] == "ZG9jeA=="
    with pytest.raises(ValueError, match="路径越界"):
        await service.host_api.dispatch(context, manifest, "host.workspace.read_bytes", {"path": str(sibling)})
    with pytest.raises(ValueError, match="路径越界"):
        await service.host_api.dispatch(
            context, manifest, "host.workspace.write_bytes", {"path": str(report), "contentBase64": "eA=="},
        )
    other_bot = PluginHostContext(bot_alias="other", plugin_id="limited", workspace_root=workspace)
    with pytest.raises(ValueError, match="路径越界"):
        await service.host_api.dispatch(other_bot, manifest, "host.workspace.read_bytes", {"path": str(report)})
