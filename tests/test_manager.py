"""
Bot 管理器测试

测试 MultiBotManager 的配置加载/保存和验证逻辑
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from bot import app_settings
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.platform import executables


@pytest.mark.asyncio
@pytest.mark.parametrize("alias", ["main", "deepseekbot"])
async def test_deepseek_bot_cli_roundtrip_and_switch(temp_dir, monkeypatch, alias):
    monkeypatch.setenv("CLI_TYPE", "codex")
    monkeypatch.delenv("CLI_PATH", raising=False)
    monkeypatch.setattr("bot.manager._DOTENV_VALUES", {})
    storage = temp_dir / "bots.json"
    manager = MultiBotManager(BotProfile(alias="main", working_dir=str(temp_dir)), str(storage))
    with patch("bot.manager.resolve_cli_executable", return_value="dsh"):
        if alias != "main":
            profile = await manager.add_bot(alias, "deepseek", None, str(temp_dir))
            assert profile.cli_path == "dsh"
        for cli_type, cli_path in (("deepseek", "dsh"), ("codex", "codex"), ("deepseek", "dsh")):
            await manager.set_bot_cli(alias, cli_type, cli_path)
            manager = MultiBotManager(BotProfile(alias="main", working_dir=str(temp_dir)), str(storage))
            profile = manager.get_profile(alias)
            assert (profile.cli_type, profile.cli_path) == (cli_type, cli_path)
        await manager.set_bot_cli_param(alias, "deepseek", "extra_args", ["--patch", "model.json"])
        await manager.set_bot_cli_param(alias, "deepseek", "model", "deepseek-v4-pro")
        await manager.set_bot_cli_param(alias, "deepseek", "reasoning_effort", "high")
    restored = MultiBotManager(BotProfile(alias="main", working_dir=str(temp_dir)), str(storage))
    assert restored.get_profile(alias).cli_params.get_param("deepseek", "extra_args") == ["--patch", "model.json"]
    assert restored.get_profile(alias).cli_params.get_param("deepseek", "model") == "deepseek-v4-pro"
    assert restored.get_profile(alias).cli_params.get_param("deepseek", "reasoning_effort") == "high"


def test_deepseek_profile_without_path_loads_dsh(temp_dir):
    storage = temp_dir / "bots.json"
    storage.write_text(json.dumps({"bots": [{"alias": "deepseekbot", "cli_type": "deepseek"}]}), encoding="utf-8")
    app_settings.update_main_bot_profile({"cli_type": "deepseek"})
    manager = MultiBotManager(BotProfile(alias="main"), str(storage))
    for alias in ("main", "deepseekbot"):
        profile = manager.get_profile(alias)
        assert (profile.cli_type, profile.cli_path) == ("deepseek", "dsh")


def test_dsh_desktop_fallback_is_used_after_npm_candidates(temp_dir, monkeypatch):
    npm_path = temp_dir / "npm" / "dsh.cmd"
    desktop_path = temp_dir / "dsh-install" / "resources" / "runtime" / "cli" / "bin" / "dsh.cmd"
    npm_path.parent.mkdir(parents=True)
    desktop_path.parent.mkdir(parents=True)
    npm_path.write_text("@echo off", encoding="utf-8")
    desktop_path.write_text("@echo off", encoding="utf-8")

    monkeypatch.setattr(executables.os, "name", "nt")
    monkeypatch.setattr(executables.shutil, "which", lambda _path: None)
    monkeypatch.setenv("APPDATA", str(temp_dir))
    monkeypatch.setenv("USERPROFILE", str(temp_dir / "profile"))
    monkeypatch.setattr(executables, "_iter_windows_dsh_candidates", lambda: [str(desktop_path)])

    assert executables.resolve_cli_executable("dsh") == str(npm_path.resolve())

    npm_path.unlink()
    assert executables.resolve_cli_executable("dsh") == str(desktop_path.resolve())


@pytest.mark.parametrize(("command", "variable", "path"), [
    ("agy", "LOCALAPPDATA", "agy/bin/agy.exe"),
    ("claude", "USERPROFILE", ".local/bin/claude.exe"),
    ("codex", "LOCALAPPDATA", "Programs/OpenAI/Codex/bin/codex.exe"),
])
def test_windows_finds_what_a_vendors_installer_left_outside_path(temp_dir, monkeypatch, command, variable, path):
    program = temp_dir / path
    program.parent.mkdir(parents=True)
    program.touch()
    monkeypatch.setattr(executables.os, "name", "nt")
    monkeypatch.setattr(executables.shutil, "which", lambda _path: None)
    monkeypatch.setenv(variable, str(temp_dir))
    assert executables.resolve_cli_executable(command) == str(program)


@pytest.mark.asyncio
async def test_deepseek_bot_does_not_enable_git_commit_harness(temp_dir):
    from bot.models import GitCommitMessageCliConfig

    manager = MultiBotManager(BotProfile(alias="main", cli_type="deepseek", cli_path="dsh"), str(temp_dir / "bots.json"))
    config = manager.get_git_commit_cli_config("main")
    assert (config.cli_type, config.cli_path) == ("deepseek", "dsh")
    with pytest.raises(ValueError, match="DeepSeek Harness"):
        await manager.set_git_commit_cli_config("main", cli_type="deepseek", cli_path="dsh")
    restored = GitCommitMessageCliConfig.from_dict({"cli_type": "deepseek", "cli_path": "dsh"})
    assert (restored.cli_type, restored.cli_path) == ("deepseek", "dsh")


class TestManagerLoadSave:
    """测试配置加载和保存"""

    @pytest.mark.asyncio
    async def test_chat_translation_save_failure_restores_setting(self, temp_dir: Path):
        manager = MultiBotManager(BotProfile(alias="main"), str(temp_dir / "bots.json"))
        with patch.object(manager, "_persist_main_profile", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                await manager.set_bot_chat_translation("main", False)
        assert manager.main_profile.chat_translation_enabled is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cli_type", ["codex", "antigravity"])
    async def test_add_bot_defaults_without_persisting_cli_params(self, temp_dir: Path, monkeypatch, cli_type):
        monkeypatch.setattr("bot.config.CLI_MODEL_OPTIONS", ["first-model", "second-model", "none"])
        storage = temp_dir / "bots.json"
        storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
        manager = MultiBotManager(BotProfile(alias="main"), str(storage))

        with patch("bot.manager.resolve_cli_executable", return_value=cli_type):
            profile = await manager.add_bot(
                "safe1",
                cli_type,
                cli_type,
                str(temp_dir),
            )

        data = json.loads(storage.read_text(encoding="utf-8"))
        assert profile.cli_params.get_param(cli_type, "yolo") is False
        expected_model = None if cli_type == "antigravity" else "first-model"
        assert profile.cli_params.get_param(cli_type, "model") == expected_model
        assert "cli_params" not in data["bots"][0]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cli_type", ["codex", "deepseek"])
    async def test_add_bot_persists_bypass_approval_and_sandbox_yolo(self, temp_dir: Path, cli_type: str):
        storage = temp_dir / "bots.json"
        storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
        manager = MultiBotManager(BotProfile(alias="main"), str(storage))

        with patch("bot.manager.resolve_cli_executable", return_value=cli_type):
            await manager.add_bot(
                f"{cli_type}unsafe",
                cli_type,
                cli_type,
                str(temp_dir),
                bypass_approval_and_sandbox=True,
            )

        data = json.loads(storage.read_text(encoding="utf-8"))
        assert data["bots"][0]["cli_params"][cli_type]["yolo"] is True

        restored = MultiBotManager(BotProfile(alias="main"), str(storage))
        assert restored.managed_profiles[f"{cli_type}unsafe"].cli_params.get_param(cli_type, "yolo") is True

class TestManagerValidation:
    """测试验证逻辑"""

    @pytest.mark.asyncio
    async def test_antigravity_uses_agy_default_path(self, temp_dir: Path):
        storage = temp_dir / "bots.json"
        storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
        manager = MultiBotManager(BotProfile(alias="main"), str(storage))

        with patch("bot.manager.resolve_cli_executable", return_value="agy"):
            profile = await manager.add_bot("agybot", "antigravity", None, str(temp_dir))

        assert profile.cli_path == "agy"
        assert json.loads(storage.read_text(encoding="utf-8"))["bots"][0]["cli_path"] == "agy"

    @pytest.mark.asyncio
    async def test_main_bot_workdir_persists_across_manager_reload(self, temp_dir: Path, monkeypatch: pytest.MonkeyPatch):
        storage = temp_dir / "bots.json"
        storage.write_text(json.dumps({"bots": []}), encoding="utf-8")
        settings_file = temp_dir / ".web_admin_settings.json"
        monkeypatch.setattr(app_settings, "APP_SETTINGS_FILE", settings_file)
        old_dir = temp_dir / "old"
        new_dir = temp_dir / "new"
        old_dir.mkdir()
        new_dir.mkdir()

        manager = MultiBotManager(BotProfile(alias="main", working_dir=str(old_dir)), str(storage))
        await manager.set_bot_workdir("main", str(new_dir))

        restored = MultiBotManager(BotProfile(alias="main", working_dir=str(old_dir)), str(storage))

        assert restored.main_profile.working_dir == str(new_dir)
