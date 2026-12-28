from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import config, runtime_paths
from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.store import BenchmarkStore
from bot.storage_migration import StorageMigrationService
from bot.web.api_common import AuthContext, WebApiError
from bot.web.benchmark_host import BenchmarkHost
from bot.web.server import WebApiServer
from tests.benchmark_support import OWNER, completed, one, permissions


def test_migration_preserves_history_and_artifacts_in_a_portable_install(tmp_path, monkeypatch):
    installation = tmp_path / "便携 Orbit"
    installation.mkdir()
    target = tmp_path / "迁移 目标"
    monkeypatch.chdir(installation)
    monkeypatch.setenv("TCB_PORTABLE_ROOT", str(installation))
    source = installation / "data" / "orbit-safe-claw"
    monkeypatch.setenv("TCB_DATA_DIR", str(source))
    runtime_paths.reset_runtime_path_cache_for_tests()
    try:
        access = permissions(tmp_path)
        store = BenchmarkStore(access)
        run, instance, artifact = completed(store)
        before = store.get_instance(OWNER, instance)
        assert store.database.path == source / "benchmarks" / "benchmark.sqlite3"
        assert store.database.files.root == source / "benchmarks" / "artifacts"
        migration = StorageMigrationService(installation)
        plan = migration.preview(str(target))
        assert not plan["blockers"]
        store.database.close()
        migration.begin(plan["id"])
        assert migration.execute(plan["id"])["state"] == "awaiting_restart"
        monkeypatch.delenv("TCB_DATA_DIR")
        runtime_paths.reset_runtime_path_cache_for_tests()
        moved = BenchmarkStore(access)
        assert moved.database.path == target / "orbit-safe-claw" / "benchmarks" / "benchmark.sqlite3"
        assert moved.get_run(OWNER, run)["status"] == "completed"
        assert moved.get_instance(OWNER, instance) == before
        assert moved.read_artifact(OWNER, artifact)[1] == b"<svg/>"
    finally:
        runtime_paths.reset_runtime_path_cache_for_tests()


@pytest.mark.asyncio
async def test_lazy_host_drains_inflight_writes_and_reopens_without_replaying(tmp_path):
    access = permissions(tmp_path)
    blocked = False
    host = BenchmarkHost(access, blocked=lambda: blocked)
    store = await host.store()
    assert not host.is_busy() and not store.database.path.exists()
    run, instance = one(store)
    assert host.is_busy()
    assert store.claim_attempt(OWNER, run, instance)
    entered, release = threading.Event(), threading.Event()

    def transaction():
        with store.database.transaction(write=True):
            entered.set()
            release.wait(timeout=5)

    writer = asyncio.create_task(asyncio.to_thread(transaction))
    assert await asyncio.to_thread(entered.wait, 3)
    blocked = True
    closing = asyncio.create_task(host.close())
    try:
        await asyncio.sleep(0)
        assert not closing.done()
    finally:
        release.set()
        await asyncio.gather(writer, closing)
    with pytest.raises(WebApiError):
        await host.store()
    blocked = False
    with pytest.raises(BenchmarkError):
        store.list_runs(OWNER)
    reopened = await host.store()
    assert reopened.get_run(OWNER, run)["status"] == "interrupted"
    assert not host.is_busy()


@pytest.mark.asyncio
async def test_web_bot_changes_update_and_migration_observe_benchmark_activity(tmp_path, monkeypatch):
    access = permissions(tmp_path)
    monkeypatch.setattr("bot.web.server._WEB_AUTH_STORE", access.accounts)
    monkeypatch.setattr("bot.web.server._BOT_PERMISSION_STORE", access.bots)
    server = WebApiServer(access.manager)
    auth = AuthContext(1, True, account_id=OWNER, is_local_admin=True, capabilities={"manage_bots", "admin_ops"})
    server._with_archive_management_access = AsyncMock(return_value=auth)
    server._with_capability = AsyncMock(return_value=auth)
    server._with_auth = AsyncMock(return_value=auth)
    server._manager_alias = lambda _: "main"
    server._parse_json = AsyncMock(return_value={"new_alias": "renamed"})
    req = SimpleNamespace(query={})
    for flag in ("UPDATE_DRAINING", "UPDATE_REQUESTED", "RESTART_REQUESTED"):
        monkeypatch.setattr(config, flag, False)
    store = await server.benchmarks.store()
    async with server.benchmarks.changing_bot("main"):
        with pytest.raises(BenchmarkError, match="变更"):
            one(store)
    run, instance = one(store)
    assert "模型评测" in server._update_idle_reason()
    for action in (server.admin_archive_bot, server.admin_remove_bot, server.admin_rename_bot):
        with pytest.raises(WebApiError) as exc:
            await action(req)
        assert exc.value.code == "benchmark_run_busy"
    server.storage_migration_api._maintenance = True
    with pytest.raises(BenchmarkError, match="存储"):
        store.claim_attempt(OWNER, run, instance)
    server.storage_migration_api._maintenance = False
    monkeypatch.setattr(config, "UPDATE_DRAINING", True)
    with pytest.raises(BenchmarkError, match="存储"):
        store.claim_attempt(OWNER, run, instance)
    monkeypatch.setattr(config, "UPDATE_DRAINING", False)
    assert store.claim_attempt(OWNER, run, instance)
    with pytest.raises(WebApiError) as exc:
        await server.admin_remove_bot(req)
    assert exc.value.code == "benchmark_run_busy"
    store.interrupt_unfinished()
    assert server._update_idle_reason() == ""
    await server.benchmarks.close()
