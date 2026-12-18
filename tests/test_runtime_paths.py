from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

import bot.runtime_paths as runtime_paths


def test_chat_history_paths_resolve_under_home_tcb_root(monkeypatch, tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(runtime_paths.Path, "home", staticmethod(lambda: home))

    workspace_key = runtime_paths.get_chat_workspace_key(workspace)
    workspace_dir = runtime_paths.get_chat_workspace_dir(workspace)
    db_path = runtime_paths.get_chat_history_db_path(workspace)
    metadata_path = runtime_paths.get_chat_workspace_metadata_path(workspace)
    favorites_path = runtime_paths.get_chat_favorites_path(workspace)

    assert workspace_dir == home / ".tcb" / "chat-history" / "workspaces" / workspace_key
    assert db_path == workspace_dir / "chat.sqlite"
    assert metadata_path == workspace_dir / "workspace.json"
    assert favorites_path == workspace_dir / "favorites.json"


def test_runtime_paths_loads_tcb_data_dir_from_dotenv(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    data = tmp_path / "data"
    repo.mkdir()
    (repo / ".env").write_text(f"TCB_DATA_DIR={data}\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.delenv("TCB_DATA_DIR", raising=False)

    import bot.runtime_paths as runtime_paths

    reloaded = importlib.reload(runtime_paths)

    assert reloaded.get_app_data_root() == data


def test_dotenv_data_dir_is_parsed_once_per_file_version(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    env_path = repo / ".env"
    env_path.write_text(f"TCB_DATA_DIR={tmp_path / 'first'}\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.delenv("TCB_DATA_DIR", raising=False)
    runtime_paths.reset_runtime_path_cache_for_tests()
    parse_count = 0
    real_dotenv_values = runtime_paths.dotenv_values

    def counting_dotenv_values(*args, **kwargs):
        nonlocal parse_count
        parse_count += 1
        return real_dotenv_values(*args, **kwargs)

    monkeypatch.setattr(runtime_paths, "dotenv_values", counting_dotenv_values)
    try:
        for _ in range(20):
            assert runtime_paths.get_app_data_root() == tmp_path / "first"
        assert parse_count == 1

        env_path.write_text(f"TCB_DATA_DIR={tmp_path / 'second-value'}\n", encoding="utf-8")
        assert runtime_paths.get_app_data_root() == tmp_path / "second-value"
        assert parse_count == 2
    finally:
        runtime_paths.reset_runtime_path_cache_for_tests()


def test_normalize_workspace_dir_collapses_windows_path_variants(monkeypatch):
    monkeypatch.setattr(runtime_paths, "_is_windows_platform", lambda: True)
    monkeypatch.setattr(runtime_paths.os.path, "abspath", lambda value: str(value).replace("/", "\\").rstrip("\\"))
    monkeypatch.setattr(runtime_paths.os.path, "normcase", lambda value: str(value).lower())

    assert runtime_paths.normalize_workspace_dir("C:/Repo/") == runtime_paths.normalize_workspace_dir("c:\\repo")


def test_locator_is_authoritative_after_a_fresh_process(monkeypatch, tmp_path: Path):
    home = tmp_path / "home"
    target = tmp_path / "target"
    home.mkdir()
    target.mkdir()
    monkeypatch.setattr(runtime_paths.Path, "home", staticmethod(lambda: home))
    monkeypatch.delenv("TCB_DATA_DIR", raising=False)
    runtime_paths.reset_runtime_path_cache_for_tests()
    old_root = runtime_paths.get_app_data_root()

    runtime_paths.get_storage_locator_path().parent.mkdir(parents=True, exist_ok=True)
    runtime_paths.get_storage_locator_path().write_text(
        json.dumps(
            {
                "schema": 1,
                "datasetIdentity": "tcb",
                "state": "completed",
                "targetRoot": str(target),
                "appDataRoot": str(target / "orbit-safe-claw"),
            }
        ),
        encoding="utf-8",
    )

    assert runtime_paths.get_app_data_root() == old_root
    runtime_paths.reset_runtime_path_cache_for_tests()
    assert runtime_paths.get_app_data_root() == target / "orbit-safe-claw"


def test_conflicting_tcb_data_dir_is_rejected_after_locator(monkeypatch, tmp_path: Path):
    home = tmp_path / "home"
    target = tmp_path / "target"
    home.mkdir()
    target.mkdir()
    monkeypatch.setattr(runtime_paths.Path, "home", staticmethod(lambda: home))
    monkeypatch.delenv("TCB_DATA_DIR", raising=False)
    runtime_paths.reset_runtime_path_cache_for_tests()
    locator_path = runtime_paths.get_storage_locator_path()
    locator_path.parent.mkdir(parents=True, exist_ok=True)
    locator_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "datasetIdentity": "tcb",
                "state": "completed",
                "targetRoot": str(target),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TCB_DATA_DIR", str(tmp_path / "old-root"))

    with pytest.raises(runtime_paths.StoragePathError):
        runtime_paths.reset_runtime_path_cache_for_tests()
        runtime_paths.get_app_data_root()


def test_portable_root_isolates_storage_locator_from_host_migration(monkeypatch, tmp_path: Path):
    home = tmp_path / "home"
    host_target = tmp_path / "host-target"
    portable_root = tmp_path / "portable"
    portable_data = portable_root / "data" / runtime_paths.APP_DATA_DIR_NAME
    home.mkdir()
    host_target.mkdir()
    portable_root.mkdir()
    (home / ".tcb").mkdir()
    (home / ".tcb" / runtime_paths.STORAGE_LOCATOR_FILENAME).write_text(
        json.dumps(
            {
                "schema": 1,
                "datasetIdentity": "tcb",
                "state": "completed",
                "targetRoot": str(host_target),
                "appDataRoot": str(host_target / runtime_paths.APP_DATA_DIR_NAME),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime_paths.Path, "home", staticmethod(lambda: home))
    monkeypatch.setenv(runtime_paths.TCB_PORTABLE_ROOT_ENV, str(portable_root))
    monkeypatch.setenv(runtime_paths.TCB_DATA_DIR_ENV, str(portable_data))
    runtime_paths.reset_runtime_path_cache_for_tests()

    assert runtime_paths.get_storage_locator_path() == portable_root / ".tcb" / runtime_paths.STORAGE_LOCATOR_FILENAME
    assert runtime_paths.get_app_data_root() == portable_data

    runtime_paths.reset_runtime_path_cache_for_tests()
