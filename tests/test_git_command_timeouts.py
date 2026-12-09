"""Web Git command time limits are configurable and applied per command."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from bot import config
from bot.web import git_service
from bot.web.env_service import ENV_SCHEMA, EnvConfigService, EnvValidationError

_TIMEOUT_KEYS = (
    "TCB_GIT_LOCAL_TIMEOUT_SECONDS",
    "TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS",
    "TCB_GIT_REMOTE_TIMEOUT_SECONDS",
)


@pytest.fixture
def isolated_git_timeouts(monkeypatch: pytest.MonkeyPatch):
    """Clear the process/.env values and restore the module settings afterwards."""
    for key in _TIMEOUT_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(config, "_DOTENV_VALUES", {})
    yield
    monkeypatch.undo()
    config._refresh_environment_config()


def test_defaults_keep_the_documented_limits(isolated_git_timeouts) -> None:
    config._refresh_environment_config()

    assert config.TCB_GIT_LOCAL_TIMEOUT_SECONDS == 10.0
    assert config.TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS == 300.0
    assert config.TCB_GIT_REMOTE_TIMEOUT_SECONDS == 300.0


def test_index_write_limit_never_drops_below_the_local_limit(
    isolated_git_timeouts, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TCB_GIT_LOCAL_TIMEOUT_SECONDS", "600")
    monkeypatch.setenv("TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS", "30")
    config._refresh_environment_config()

    assert config.TCB_GIT_LOCAL_TIMEOUT_SECONDS == 600.0
    assert config.TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS == 600.0


def test_invalid_values_fall_back_to_defaults(isolated_git_timeouts, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TCB_GIT_LOCAL_TIMEOUT_SECONDS", "soon")
    monkeypatch.setenv("TCB_GIT_REMOTE_TIMEOUT_SECONDS", "inf")
    config._refresh_environment_config()

    assert config.TCB_GIT_LOCAL_TIMEOUT_SECONDS == 10.0
    assert config.TCB_GIT_REMOTE_TIMEOUT_SECONDS == 300.0


def test_profiles_follow_the_live_config_and_ls_files_shares_the_local_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "TCB_GIT_LOCAL_TIMEOUT_SECONDS", 42.0)
    monkeypatch.setattr(config, "TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS", 420.0)
    monkeypatch.setattr(config, "TCB_GIT_REMOTE_TIMEOUT_SECONDS", 4200.0)

    for args in (["status", "--porcelain=v2"], ["diff", "--", "a.txt"], ["log", "-n1"], ["rev-parse", "HEAD"]):
        assert git_service._git_command_profile(args, remote=False).timeout_seconds == 42.0
    untracked = git_service._git_command_profile(["ls-files", "--others"], remote=False)
    assert untracked.timeout_seconds == 42.0
    assert untracked.stdout_max_bytes == git_service.GIT_UNTRACKED_MAX_BYTES
    assert git_service._git_command_profile(["commit", "-m", "x"], remote=False).timeout_seconds == 420.0
    assert git_service._git_command_profile(["fetch"], remote=True).timeout_seconds == 4200.0


def test_exceeding_the_local_limit_reports_a_timeout_and_a_raised_limit_allows_the_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeper = [sys.executable, "-c", "import time; time.sleep(1.0); print('done')"]
    monkeypatch.setattr(git_service, "_build_git_command", lambda _args: sleeper)
    repo_root = str(Path.cwd())

    monkeypatch.setattr(config, "TCB_GIT_LOCAL_TIMEOUT_SECONDS", 0.2)
    with pytest.raises(git_service.GitCommandError, match="timeout"):
        git_service._run_git(repo_root, ["status"])

    monkeypatch.setattr(config, "TCB_GIT_LOCAL_TIMEOUT_SECONDS", 30.0)
    result = git_service._run_git(repo_root, ["status"])
    assert result.stdout.strip() == "done"


def test_ls_files_uses_the_local_limit_and_still_degrades_instead_of_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeper = [sys.executable, "-c", "import time; time.sleep(1.0)"]
    monkeypatch.setattr(git_service, "_build_git_command", lambda _args: sleeper)
    repo_root = str(Path.cwd())

    monkeypatch.setattr(config, "TCB_GIT_LOCAL_TIMEOUT_SECONDS", 0.2)
    result = git_service._run_git(repo_root, ["ls-files", "--others"], check=False)
    assert git_service._git_result_budget_reason(result) == "timeout"

    monkeypatch.setattr(config, "TCB_GIT_LOCAL_TIMEOUT_SECONDS", 30.0)
    result = git_service._run_git(repo_root, ["ls-files", "--others"], check=False)
    assert git_service._git_result_budget_reason(result) == ""


def test_the_separate_untracked_timeout_is_gone() -> None:
    assert not hasattr(git_service, "GIT_UNTRACKED_TIMEOUT_SECONDS")
    assert not hasattr(git_service, "_GIT_UNTRACKED_PROFILE")


def test_admin_env_editor_exposes_the_limits_as_hot_reloadable_numbers(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("", encoding="utf-8")
    (tmp_path / ".env.example").write_text("", encoding="utf-8")
    fields = {field.key: field for field in ENV_SCHEMA}
    service = EnvConfigService(tmp_path)

    for key in _TIMEOUT_KEYS:
        assert fields[key].type == "number"
        assert fields[key].restart_required is False
    assert "TCB_GIT_UNTRACKED_TIMEOUT_SECONDS" not in fields

    preview = service.reload_preview({"values": {"TCB_GIT_LOCAL_TIMEOUT_SECONDS": 45}})
    assert preview["changedKeys"] == ["TCB_GIT_LOCAL_TIMEOUT_SECONDS"]
    assert preview["restartRequiredKeys"] == []

    with pytest.raises(EnvValidationError):
        service.reload_preview({"values": {"TCB_GIT_LOCAL_TIMEOUT_SECONDS": 0}})
    with pytest.raises(EnvValidationError):
        service.reload_preview({"values": {"TCB_GIT_REMOTE_TIMEOUT_SECONDS": -5}})
