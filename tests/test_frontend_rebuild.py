from __future__ import annotations

import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from bot import config
from bot.web.api_common import WebApiError
from bot.web.frontend_rebuild import PREVIOUS_DIR_NAME, STAGING_DIR_NAME, FrontendRebuildError, FrontendRebuildService
from bot.web.server import WebApiServer

posix_only = pytest.mark.skipif(os.name == "nt", reason="fake toolchain uses POSIX shell scripts")


def _script(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _frontend(tmp_path: Path, *, node_version: str = "v22.13.0", npm_body: str) -> tuple[Path, dict[str, str]]:
    front = tmp_path / "front"
    (front / "node_modules").mkdir(parents=True)
    (front / "package.json").write_text("{}", encoding="utf-8")
    (front / "dist" / "assets").mkdir(parents=True)
    (front / "dist" / "index.html").write_text("old", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _script(bin_dir / "node", f"echo {node_version}")
    _script(bin_dir / "npm", npm_body)
    return front, {"PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin"}


async def _finish(service: FrontendRebuildService, on_built) -> dict:
    assert service.start(on_built)["status"] == "running"
    for _ in range(200):
        if not service.is_busy():
            return service.snapshot()
        await asyncio.sleep(0.05)
    raise AssertionError("frontend rebuild did not finish")


@posix_only
@pytest.mark.asyncio
async def test_rebuild_swaps_staged_build_into_dist_then_requests_restart(tmp_path):
    front, env = _frontend(tmp_path, npm_body='[ "$1 $2" = "run build" ] || exit 9\n'
                                               'mkdir -p "$TCB_FRONT_DIST_DIR/assets" && echo new > "$TCB_FRONT_DIST_DIR/index.html"')
    on_built = Mock(return_value="")
    state = await _finish(FrontendRebuildService(front, environment=lambda: env), on_built)

    assert state["status"] == "succeeded" and state["restart_requested"] is True and state["error"] == ""
    assert (front / "dist" / "index.html").read_text(encoding="utf-8").strip() == "new"
    assert not (front / STAGING_DIR_NAME).exists() and not (front / PREVIOUS_DIR_NAME).exists()
    on_built.assert_called_once_with()


@posix_only
@pytest.mark.asyncio
async def test_failed_build_keeps_served_dist_and_skips_restart(tmp_path):
    front, env = _frontend(tmp_path, npm_body='mkdir -p "$TCB_FRONT_DIST_DIR"; echo partial > "$TCB_FRONT_DIST_DIR/index.html"\n'
                                               'echo "error during build: missing module" >&2; exit 1')
    on_built = Mock(return_value="")
    state = await _finish(FrontendRebuildService(front, environment=lambda: env), on_built)

    assert state["status"] == "failed" and state["restart_requested"] is False
    assert "退出码 1" in state["error"] and "missing module" in state["error"]
    assert (front / "dist" / "index.html").read_text(encoding="utf-8") == "old"
    on_built.assert_not_called()


@posix_only
@pytest.mark.asyncio
async def test_old_node_is_rejected_before_building(tmp_path):
    front, env = _frontend(tmp_path, node_version="v20.11.0", npm_body="exit 7")
    on_built = Mock(return_value="")
    state = await _finish(FrontendRebuildService(front, environment=lambda: env), on_built)

    assert state["status"] == "failed" and "22.13+" in state["error"] and "v20.11.0" in state["error"]
    on_built.assert_not_called()


@posix_only
@pytest.mark.asyncio
async def test_refused_restart_is_reported_after_a_successful_build(tmp_path):
    front, env = _frontend(tmp_path, npm_body='mkdir -p "$TCB_FRONT_DIST_DIR" && echo new > "$TCB_FRONT_DIST_DIR/index.html"')
    state = await _finish(FrontendRebuildService(front, environment=lambda: env), Mock(return_value="升级交接进行中，暂不能重启"))

    assert state["status"] == "succeeded" and state["restart_requested"] is False
    assert "升级交接进行中" in state["error"]


def test_rebuild_requires_installed_frontend_dependencies(tmp_path):
    front = tmp_path / "front"
    front.mkdir()
    (front / "package.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FrontendRebuildError) as error:
        FrontendRebuildService(front, environment=dict).start(Mock())
    assert error.value.status == 409 and error.value.code == "frontend_dependencies_missing"


def test_restart_environment_rereads_saved_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("WEB_BASE_PATH=/node/new\nTCB_LAUNCHER_PINNED=from-file\n", encoding="utf-8")
    monkeypatch.setattr(config, "_DOTENV_VALUES", {"WEB_BASE_PATH": "/node/old", "TCB_REMOVED_FROM_ENV": "1"})
    monkeypatch.setattr(config, "_INITIAL_PROCESS_ENV_KEYS", {"tcb_launcher_pinned"})
    monkeypatch.setattr(config, "_RUNTIME_SYSTEM_ENV_NAMES", {})
    monkeypatch.setenv("WEB_BASE_PATH", "/node/old")
    monkeypatch.setenv("TCB_REMOVED_FROM_ENV", "1")
    monkeypatch.setenv("TCB_LAUNCHER_PINNED", "from-launcher")

    environment = config.project_env_for_restart(env_file)

    assert environment["WEB_BASE_PATH"] == "/node/new"
    assert "TCB_REMOVED_FROM_ENV" not in environment
    assert environment["TCB_LAUNCHER_PINNED"] == "from-launcher"
    assert os.environ["WEB_BASE_PATH"] == "/node/old"


@pytest.mark.asyncio
async def test_rebuild_route_refuses_during_update_handoff(monkeypatch):
    server = object.__new__(WebApiServer)
    server._with_capability = AsyncMock()
    server._update_exit_pending = False
    server._frontend_rebuild = Mock(is_busy=Mock(return_value=False))
    monkeypatch.setattr(config, "RESTART_REQUESTED", False)
    monkeypatch.setattr(config, "UPDATE_REQUESTED", False)
    monkeypatch.setattr(config, "UPDATE_DRAINING", True)

    with pytest.raises(WebApiError) as error:
        await server.admin_frontend_rebuild_start(Mock())
    assert error.value.status == 409
    server._frontend_rebuild.start.assert_not_called()

    monkeypatch.setattr(config, "UPDATE_DRAINING", False)
    server._frontend_rebuild.start.return_value = {"status": "running"}
    response = await server.admin_frontend_rebuild_start(Mock())
    assert response.status == 202
    server._frontend_rebuild.start.assert_called_once_with(server.request_host_restart)
