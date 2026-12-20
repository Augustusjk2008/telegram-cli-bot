"""多 Bot 生命周期管理器（Web-only）。"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import threading
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, Optional

from bot import app_settings
from bot.cli import resolve_cli_executable, validate_cli_type
from bot.chat_identity import chat_session_user_id
from bot.chat_rename import ChatRenamePending, has_legacy_collision, migrate_chat_ownership, rename_default_permissions
from bot.cli_params import (
    CliParamsConfig,
    coerce_param_value,
    get_default_params,
    normalize_deepseek_selection,
    normalize_deepseek_value,
    normalize_opencode_selection,
)
from bot.cluster import ClusterToolError
from bot.cluster.config import ClusterLeader, ClusterTierConfig, normalize_bot_cluster_config, with_cluster_tier
from bot.cluster.tier_selection import check_tier_revision
from bot.config import BOT_ALIAS_RE, CLI_TYPE, RESERVED_ALIASES, WORKING_DIR, _DOTENV_VALUES
from bot.models import (
    AgentProfile,
    BotProfile,
    GitCommitMessageCliConfig,
    normalize_bot_display_name,
    normalize_execution_mode,
    normalize_execution_mode_config,
    normalize_execution_modes,
    normalize_prompt_presets,
)
from bot.plugins.service import PluginService
from bot.profile_store import (
    apply_persisted_main_profile,
    load_managed_profiles,
    managed_rename_target_taken,
    persist_main_profile,
    save_managed_profiles,
    stored_managed_workspaces,
)
from bot.sessions import get_bot_sessions, update_bot_working_dir

logger = logging.getLogger(__name__)


def _clear_deepseek_session_binding(alias: str, user_id: int, agent_id: str) -> bool:
    """Clear one shared chat binding in memory and in the durable session store."""
    normalized_alias = str(alias or "").strip().lower()
    normalized_user_id = chat_session_user_id(user_id)
    normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
    bot_id = -int(zlib.adler32(f"web:{normalized_alias}".encode("utf-8")))

    from bot.sessions import get_bot_sessions

    for session in get_bot_sessions(normalized_alias):
        if chat_session_user_id(session.user_id) != normalized_user_id:
            continue
        if session.storage_scope != normalized_agent_id:
            continue
        with session._lock:
            if session.is_processing or session._lifecycle_operation:
                # An admitted turn owns its thread until completion. The next turn
                # checks the provider stored with the conversation before resuming.
                return False
            had_binding = bool(session.deepseek_session_id)
            session.deepseek_session_id = None
        if had_binding:
            session.persist()
        return had_binding

    from bot.session_store import load_session, save_session

    stored = load_session(bot_id, normalized_user_id, agent_id=normalized_agent_id, bot_alias=normalized_alias)
    if not isinstance(stored, dict) or not stored.get("deepseek_session_id"):
        return False
    save_session(
        bot_id=bot_id,
        user_id=normalized_user_id,
        agent_id=normalized_agent_id,
        codex_session_id=stored.get("codex_session_id"),
        claude_session_id=stored.get("claude_session_id"),
        antigravity_conversation_id=stored.get("antigravity_conversation_id"),
        working_dir=stored.get("working_dir"),
        browse_dir=stored.get("browse_dir"),
        message_count=stored.get("message_count"),
        last_activity=stored.get("last_activity"),
        local_history_backend=stored.get("local_history_backend"),
        session_epoch=stored.get("session_epoch"),
        active_conversation_id=stored.get("active_conversation_id"),
        agent_prompt_hash_seen=stored.get("agent_prompt_hash_seen"),
        queued_chat_message=stored.get("queued_chat_message"),
        web_session_id=stored.get("web_session_id", ""),
        web_session_title=stored.get("web_session_title", ""),
        bot_alias=normalized_alias,
    )
    return True


async def _close_codex_server_runtimes(
    alias: str, *, require_idle: bool = True, named_only: bool = False, following_bot_cli_only: bool = False,
) -> None:
    from bot.codex_server.runtime import get_codex_server_registry
    from bot.sessions import get_bot_sessions
    targets = get_bot_sessions(alias)
    if named_only:
        targets = [session for session in targets if session.web_session_id]
    if following_bot_cli_only:
        targets = [session for session in targets if session.selected_cli_type is None]
    if require_idle:
        for session in targets:
            with session._lock:
                if session.is_processing or session.process is not None:
                    raise ValueError("当前 Bot 有任务运行中，先终止或等待完成后再修改")
    registry = get_codex_server_registry()
    for session in targets:
        await registry.close_owner((session.bot_id, session.user_id, session.storage_scope))


class MultiBotManager:
    def __init__(
        self, main_profile: BotProfile, storage_file: str, *,
        rename_bot_permissions: Callable[[str, str], None] = rename_default_permissions,
    ):
        self.main_profile = main_profile
        self.remote_bridge_url = ""
        self.storage_file = Path(storage_file)
        self.repo_root = self.storage_file.resolve().parent
        self.app_settings_file = app_settings.APP_SETTINGS_FILE
        self.git_commit_cli_config_file = self.repo_root / ".git_commit_cli_config.json"
        self._git_commit_cli_config: GitCommitMessageCliConfig | None = None
        self.plugin_service = PluginService(
            self.repo_root,
            workspace_root_for=lambda alias: Path(
                (self.main_profile if alias == self.main_profile.alias else self.managed_profiles.get(alias) or self.main_profile).working_dir
            ),
        )
        self.managed_profiles: Dict[str, BotProfile] = {}
        self._lock = asyncio.Lock()
        self._rename_lock = threading.RLock()
        self._pending_renames: dict[str, BotProfile] = {}
        self.rename_bot_permissions = rename_bot_permissions
        self.on_chat_renamed: Callable[[str, str], None] | None = None

        self._load_profiles()
        self._apply_persisted_main_profile()
        self._apply_persisted_git_commit_cli_configs()
        pending = [p for p in self.managed_profiles.values() if p.pending_rename_to]
        for profile in pending:
            self._pending_renames[profile.alias] = self._pending_renames[profile.pending_rename_to] = profile
        for profile in pending:
            try:
                self.ensure_chat_rename_ready(profile.alias)
            except ChatRenamePending:
                logger.exception("托管 Bot 改名尚未完成，将在下次访问时重试: %s", profile.alias)

    def _load_profiles(self) -> None:
        self.managed_profiles = load_managed_profiles(self.storage_file)

    def _save_profiles(self, *, removed_alias: str = "") -> None:
        with self._rename_lock:
            save_managed_profiles(self.storage_file, self.managed_profiles, removed_alias=removed_alias)

    def load_archived_profiles(self) -> dict[str, BotProfile]:
        return load_managed_profiles(self.storage_file, archived=True)

    def bot_workspaces(self) -> dict[str, str]:
        """Include every Bot that reserves an alias or workspace."""
        workspaces = stored_managed_workspaces(self.storage_file)
        workspaces.update((alias, profile.working_dir) for alias, profile in self.managed_profiles.items())
        workspaces[self.main_profile.alias] = self.main_profile.working_dir
        return workspaces

    def get_management_profile(self, alias: str) -> BotProfile:
        normalized_alias = str(alias or "").strip().lower()
        try:
            return self.get_profile(normalized_alias)
        except KeyError:
            profile = self.load_archived_profiles().get(normalized_alias)
            if profile is None:
                raise ValueError(f"不存在 alias `{normalized_alias}`")
            return profile

    def _apply_persisted_main_profile(self) -> None:
        apply_persisted_main_profile(self.main_profile, self.app_settings_file)

    def _persist_main_profile(self) -> None:
        persist_main_profile(self.main_profile, self.app_settings_file)

    def _load_git_commit_cli_config_store(self) -> GitCommitMessageCliConfig | None:
        try:
            raw = self.git_commit_cli_config_file.read_text(encoding="utf-8")
            data = json.loads(raw)
        except FileNotFoundError:
            return None
        except Exception as exc:
            logger.warning("读取 Git commit CLI 配置失败: %s", exc)
            return None
        if not isinstance(data, dict):
            return None

        candidates: list[tuple[str, dict[str, Any]]] = []
        global_data = data.get("global")
        if isinstance(global_data, dict):
            candidates.append(("global", global_data))

        legacy_items = data.get("bots")
        if isinstance(legacy_items, dict):
            main_data = legacy_items.get(self.main_profile.alias)
            if isinstance(main_data, dict):
                candidates.append((self.main_profile.alias, main_data))
            for alias, value in sorted(legacy_items.items()):
                normalized_alias = str(alias or "").strip().lower()
                if normalized_alias == self.main_profile.alias:
                    continue
                if isinstance(value, dict):
                    candidates.append((normalized_alias, value))

        for label, value in candidates:
            try:
                return GitCommitMessageCliConfig.from_dict(value)
            except Exception as exc:
                logger.warning("加载 Git commit CLI 配置失败 scope=%s error=%s", label, exc)
        return None

    def _save_git_commit_cli_config_store(self, config: GitCommitMessageCliConfig | None) -> None:
        if config is None:
            try:
                self.git_commit_cli_config_file.unlink()
            except FileNotFoundError:
                pass
            return
        payload = {"global": config.to_dict()}
        self.git_commit_cli_config_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _apply_persisted_git_commit_cli_configs(self) -> None:
        self._git_commit_cli_config = self._load_git_commit_cli_config_store()

    def _persist_git_commit_cli_config(self, config: GitCommitMessageCliConfig | None) -> None:
        self._save_git_commit_cli_config_store(config)

    def ensure_chat_rename_ready(self, alias: str) -> None:
        """Finish a pending rename before either identity can access the Bot."""
        alias = str(alias or "").strip().lower()
        with self._rename_lock:
            profile = self._pending_renames.get(alias)
            if profile is None:
                return
            old_alias, new_alias = profile.alias, profile.pending_rename_to
            try:
                self._validate_alias(new_alias)
                if (old_alias == self.main_profile.alias or new_alias == self.main_profile.alias
                        or new_alias in self.managed_profiles
                        or managed_rename_target_taken(self.storage_file, old_alias, new_alias)):
                    raise ValueError("Bot 改名目标已被占用")
                if not profile.pending_rename_skip_legacy and has_legacy_collision(self, profile, new_alias):
                    profile.pending_rename_skip_legacy = True
                    try:
                        self._save_profiles()
                    except BaseException:
                        profile.pending_rename_skip_legacy = False
                        raise
                migrate_chat_ownership(self, profile, new_alias)

                # Replace the intent and the profile alias in a single atomic file write.
                renamed = replace(
                    profile, alias=new_alias, pending_rename_to="", pending_rename_skip_legacy=False,
                    last_renamed_from=old_alias,
                )
                profiles = dict(self.managed_profiles)
                del profiles[old_alias]
                profiles[new_alias] = renamed
                save_managed_profiles(self.storage_file, profiles, removed_alias=old_alias)
            except Exception as exc:
                raise ChatRenamePending(f"Bot {old_alias} 改名为 {new_alias} 尚未完成，请重试") from exc

            del self.managed_profiles[old_alias]
            profile.alias = new_alias
            profile.pending_rename_to = ""
            profile.pending_rename_skip_legacy = False
            profile.last_renamed_from = old_alias
            self.managed_profiles[new_alias] = profile
            del self._pending_renames[old_alias], self._pending_renames[new_alias]
            if self.on_chat_renamed is not None:
                self.on_chat_renamed(old_alias, new_alias)

    def get_profile(self, alias: str) -> BotProfile:
        self.ensure_chat_rename_ready(alias)
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            return self.main_profile
        if normalized_alias not in self.managed_profiles:
            raise KeyError(f"未知的 bot alias: `{normalized_alias}`")
        return self.managed_profiles[normalized_alias]

    def _get_profile_for_update(self, alias: str) -> BotProfile:
        self.ensure_chat_rename_ready(alias)
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            return self.main_profile
        if normalized_alias not in self.managed_profiles:
            raise ValueError(f"不存在 alias `{normalized_alias}`")
        return self.managed_profiles[normalized_alias]

    def _validate_alias(self, alias: str) -> None:
        if not BOT_ALIAS_RE.fullmatch(alias):
            raise ValueError("alias 仅允许字母/数字/_/-，长度 2-32")
        if alias in RESERVED_ALIASES:
            raise ValueError(f"alias `{alias}` 为保留名称")

    def _default_cli_path_for_type(self, cli_type: str) -> str:
        normalized_cli_type = validate_cli_type(cli_type or CLI_TYPE)
        env_cli_path = str(os.environ.get("CLI_PATH") or _DOTENV_VALUES.get("CLI_PATH") or "").strip()
        env_cli_type = validate_cli_type(os.environ.get("CLI_TYPE") or _DOTENV_VALUES.get("CLI_TYPE") or CLI_TYPE)
        if env_cli_type == normalized_cli_type and env_cli_path:
            return env_cli_path

        profiles = [self.main_profile, *[self.managed_profiles[alias] for alias in sorted(self.managed_profiles.keys())]]
        default_cli_path = (
            "codex" if normalized_cli_type == "codex_server"
            else "agy" if normalized_cli_type == "antigravity"
            else "dsh" if normalized_cli_type == "deepseek"
            else normalized_cli_type
        )
        for profile in profiles:
            profile_cli_path = str(profile.cli_path or "").strip()
            if profile.cli_type == normalized_cli_type and profile_cli_path and profile_cli_path != default_cli_path:
                return profile_cli_path
        for profile in profiles:
            profile_cli_path = str(profile.cli_path or "").strip()
            if profile.cli_type == normalized_cli_type and profile_cli_path:
                return profile_cli_path

        return default_cli_path

    def _agent_to_summary(self, profile: BotProfile, agent: AgentProfile) -> dict[str, Any]:
        return {
            **agent.to_dict(),
            "is_main": agent.id == "main",
        }

    def list_bot_agents(self, alias: str) -> list[dict[str, Any]]:
        profile = self.get_profile(alias)
        return [self._agent_to_summary(profile, agent) for agent in profile.normalized_agents()]

    def get_git_commit_cli_config(self, alias: str) -> GitCommitMessageCliConfig:
        self.get_profile(alias)
        if self._git_commit_cli_config is not None:
            return GitCommitMessageCliConfig.from_dict(self._git_commit_cli_config.to_dict())
        profile = self.main_profile
        cli_type = profile.cli_type if profile.cli_type != "antigravity" else "codex"
        cli_path = profile.cli_path if profile.cli_type != "antigravity" else "codex"
        return GitCommitMessageCliConfig(
            cli_type=cli_type,
            cli_path=cli_path,
            cli_params=CliParamsConfig.from_dict(profile.cli_params.to_dict()),
        )

    async def update_bot_cluster(self, alias: str, data: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            profile = self._get_profile_for_update(alias)
            profile.cluster = normalize_bot_cluster_config(data)
            if profile.cluster.enabled:
                profile.ensure_cluster_slots()
            if profile.alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()
            return profile.cluster.to_dict()

    async def update_cluster_tier(
        self, alias: str, tier: str, selection: ClusterTierConfig, expected_revision: str,
        *, require_current_turn: Callable[[], None], leader: ClusterLeader | None = None,
    ) -> bool:
        async with self._lock:
            require_current_turn()
            profile = self._get_profile_for_update(alias)
            if not profile.cluster.enabled:
                raise ClusterToolError("cluster_not_enabled", "Cluster is disabled for this Bot.")
            check_tier_revision(profile, tier, expected_revision, selection.cli_type, leader=leader)
            previous = profile.cluster
            updated = with_cluster_tier(previous, tier, selection)
            if updated == previous:
                return False
            profile.cluster = updated
            try:
                if profile is self.main_profile:
                    self._persist_main_profile()
                else:
                    self._save_profiles()
            except Exception:
                profile.cluster = previous
                raise
            return True

    async def add_bot(
        self,
        alias: str,
        cli_type: Optional[str] = None,
        cli_path: Optional[str] = None,
        working_dir: Optional[str] = None,
        supported_execution_modes: Any = None,
        default_execution_mode: Any = None,
        bypass_approval_and_sandbox: bool = False,
        remote_workspace: Any = None,
        display_name: Any = None,
    ) -> BotProfile:
        normalized_alias = str(alias or "").strip().lower()
        self._validate_alias(normalized_alias)
        normalized_display_name = normalize_bot_display_name(display_name, strict=True)

        resolved_cli_type = validate_cli_type(cli_type or CLI_TYPE)
        resolved_cli_path = str(cli_path or "").strip() or self._default_cli_path_for_type(resolved_cli_type)
        requested_supported_execution_modes = normalize_execution_modes(supported_execution_modes)
        requested_default_execution_mode = normalize_execution_mode(
            default_execution_mode,
            default=requested_supported_execution_modes[0],
        )
        resolved_supported_execution_modes, resolved_default_execution_mode = normalize_execution_mode_config(
            requested_supported_execution_modes,
            requested_default_execution_mode,
        )

        remote_config = {}
        if remote_workspace:
            from bot.remote_workspace.transport import normalize_remote_workspace
            from bot.runtime_paths import get_app_data_root
            from uuid import uuid4
            remote_config = normalize_remote_workspace(remote_workspace)
            working_dir = str(get_app_data_root() / "remote-workspaces" / uuid4().hex)

        resolved_working_dir = os.path.abspath(os.path.expanduser((working_dir or WORKING_DIR).strip()))

        if not remote_config and not os.path.isdir(resolved_working_dir):
            raise ValueError(f"工作目录不存在: {resolved_working_dir}")
        if resolve_cli_executable(resolved_cli_path, resolved_working_dir) is None:
            raise ValueError(
                f"未找到 CLI 可执行文件: {resolved_cli_path} "
                f"(请在设置页填写可执行名或完整路径，例如 Windows 可能需要 claude.cmd)"
            )

        async with self._lock:
            self.ensure_chat_rename_ready(normalized_alias)
            if normalized_alias in self.bot_workspaces():
                raise ValueError(f"alias `{normalized_alias}` 已存在")
            profile = BotProfile(
                alias=normalized_alias,
                cli_type=resolved_cli_type,
                cli_path=resolved_cli_path,
                working_dir=resolved_working_dir,
                enabled=True,
                supported_execution_modes=resolved_supported_execution_modes,
                default_execution_mode=resolved_default_execution_mode,
                remote_workspace=remote_config,
                display_name=normalized_display_name,
            )
            if bypass_approval_and_sandbox:
                profile.cli_params.set_param(
                    resolved_cli_type,
                    "yolo",
                    coerce_param_value(resolved_cli_type, "yolo", True),
                )

            if remote_config:
                from bot.remote_workspace.chat import ensure_remote_chat_instructions
                control_dir = Path(resolved_working_dir)
                control_dir.mkdir(parents=True, exist_ok=False)
                try:
                    ensure_remote_chat_instructions(profile)
                    self.managed_profiles[normalized_alias] = profile
                    self._save_profiles()
                except BaseException:
                    self.managed_profiles.pop(normalized_alias, None)
                    for filename in ("AGENTS.md", "CLAUDE.md"):
                        (control_dir / filename).unlink(missing_ok=True)
                    control_dir.rmdir()
                    raise
            else:
                self.managed_profiles[normalized_alias] = profile
                self._save_profiles()
            return profile

    async def set_bot_chat_translation(self, alias: str, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("enabled 必须是布尔值")
        async with self._lock:
            profile = self._get_profile_for_update(alias)
            previous = profile.chat_translation_enabled
            profile.chat_translation_enabled = enabled
            try:
                if profile is self.main_profile:
                    self._persist_main_profile()
                else:
                    self._save_profiles()
            except Exception:
                profile.chat_translation_enabled = previous
                raise

    async def set_bot_display_name(self, alias: str, display_name: Any) -> str:
        normalized = normalize_bot_display_name(display_name, strict=True)
        async with self._lock:
            profile = self._get_profile_for_update(alias)
            previous = profile.display_name
            profile.display_name = normalized
            try:
                if profile is self.main_profile:
                    self._persist_main_profile()
                else:
                    self._save_profiles()
            except Exception:
                profile.display_name = previous
                raise
            return normalized

    async def set_bot_prompt_presets(self, alias: str, presets: Any) -> list[dict[str, str]]:
        normalized_alias = str(alias or "").strip().lower()
        normalized_presets = normalize_prompt_presets(presets, strict=True)

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            profile.prompt_presets = normalized_presets
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()
            return [dict(item) for item in normalized_presets]

    async def remove_bot(self, alias: str) -> None:
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"无法移除主 Bot `{normalized_alias}`")

        async with self._lock:
            removed_profile = self.get_management_profile(normalized_alias)
            await _close_codex_server_runtimes(normalized_alias)
            profile = self.managed_profiles.pop(normalized_alias, None)
            try:
                self._save_profiles(removed_alias=normalized_alias)
            except BaseException:
                if profile is not None:
                    self.managed_profiles[normalized_alias] = profile
                raise
            if removed_profile.remote_workspace:
                from bot.remote_workspace.chat import revoke_remote_chat
                revoke_remote_chat(removed_profile)

    async def start_bot(self, alias: str) -> None:
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"主 Bot `{normalized_alias}` 已在运行，无需启动")

        async with self._lock:
            self.ensure_chat_rename_ready(normalized_alias)
            if normalized_alias not in self.managed_profiles:
                raise ValueError(f"不存在 alias `{normalized_alias}`")
            profile = self.managed_profiles[normalized_alias]
            profile.enabled = True
            profile.archived = False
            self._save_profiles()

    async def stop_bot(self, alias: str) -> None:
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"主 Bot `{normalized_alias}` 无法通过此接口停止，请使用系统级管理")

        async with self._lock:
            self.ensure_chat_rename_ready(normalized_alias)
            if normalized_alias not in self.managed_profiles:
                raise ValueError(f"不存在 alias `{normalized_alias}`")
            profile = self.managed_profiles[normalized_alias]
            profile.enabled = False
            self._save_profiles()

    async def archive_bot(self, alias: str) -> BotProfile:
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"主 Bot `{normalized_alias}` 无法归档")

        async with self._lock:
            self.ensure_chat_rename_ready(normalized_alias)
            if normalized_alias not in self.managed_profiles:
                raise ValueError(f"不存在 alias `{normalized_alias}`")
            profile = self.managed_profiles[normalized_alias]
            from bot.sessions import get_bot_sessions, unload_bot_sessions

            for session in get_bot_sessions(normalized_alias):
                with session._lock:
                    if session.is_processing or session.process is not None:
                        raise ValueError("当前 Bot 有任务运行中，先终止或等待完成后再归档")
            # Remove access before awaiting runtime shutdown; publish the archive only
            # after all idle CLI processes have closed successfully.
            del self.managed_profiles[normalized_alias]
            was_enabled = profile.enabled
            profile.enabled = False
            profile.archived = True
            try:
                await _close_codex_server_runtimes(normalized_alias)
                unload_bot_sessions(normalized_alias)
                save_managed_profiles(self.storage_file, {**self.managed_profiles, normalized_alias: profile})
            except BaseException:
                profile.archived = False
                profile.enabled = was_enabled
                self.managed_profiles[normalized_alias] = profile
                raise
            return profile

    async def unarchive_bot(self, alias: str) -> None:
        normalized_alias = str(alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"主 Bot `{normalized_alias}` 无法取消归档")

        async with self._lock:
            profile = self.get_management_profile(normalized_alias)
            if not profile.archived:
                raise ValueError(f"Bot `{normalized_alias}` 未归档")
            profile.archived = False
            profile.enabled = False
            self.managed_profiles[normalized_alias] = profile
            try:
                self._save_profiles()
            except BaseException:
                self.managed_profiles.pop(normalized_alias, None)
                raise

    async def set_bot_cli(self, alias: str, cli_type: str, cli_path: str) -> None:
        normalized_alias = str(alias or "").strip().lower()
        resolved_cli_type = validate_cli_type(cli_type)
        resolved_cli_path = str(cli_path or "").strip()
        if not resolved_cli_path:
            raise ValueError("cli_path 不能为空")

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            if resolve_cli_executable(resolved_cli_path, profile.working_dir) is None:
                raise ValueError(
                    f"未找到 CLI 可执行文件: {resolved_cli_path} "
                    f"(请在设置页填写可执行名或完整路径，例如 Windows 可能需要 claude.cmd)"
                )
            if profile.cli_type != resolved_cli_type or profile.cli_path != resolved_cli_path:
                await _close_codex_server_runtimes(normalized_alias, following_bot_cli_only=True)
            profile.cli_type = resolved_cli_type
            profile.cli_path = resolved_cli_path
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

    async def set_bot_execution_config(
        self,
        alias: str,
        data: dict[str, Any],
    ) -> None:
        normalized_alias = str(alias or "").strip().lower()
        requested_supported_execution_modes = normalize_execution_modes(
            data.get("supported_execution_modes", data.get("supportedExecutionModes"))
        )
        requested_default_execution_mode = normalize_execution_mode(
            data.get("default_execution_mode", data.get("defaultExecutionMode")),
            default=requested_supported_execution_modes[0],
        )

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            supported, default_mode = normalize_execution_mode_config(
                requested_supported_execution_modes,
                requested_default_execution_mode,
            )
            profile.supported_execution_modes = supported
            profile.default_execution_mode = default_mode
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

    async def rename_bot(self, alias: str, new_alias: str) -> BotProfile:
        normalized_alias = str(alias or "").strip().lower()
        normalized_new_alias = str(new_alias or "").strip().lower()
        if normalized_alias == self.main_profile.alias:
            raise ValueError(f"主 Bot `{normalized_alias}` 不支持改名")
        self._validate_alias(normalized_new_alias)

        async with self._lock:
            self.ensure_chat_rename_ready(normalized_alias)
            self.ensure_chat_rename_ready(normalized_new_alias)
            if normalized_alias not in self.managed_profiles:
                target = self.managed_profiles.get(normalized_new_alias)
                if target and target.last_renamed_from == normalized_alias and normalized_alias not in self.bot_workspaces():
                    return target
                raise ValueError(f"不存在 alias `{normalized_alias}`")
            if normalized_new_alias == normalized_alias:
                raise ValueError("新旧 alias 不能相同")
            if normalized_new_alias in self.bot_workspaces():
                raise ValueError(f"alias `{normalized_new_alias}` 已存在")

            await _close_codex_server_runtimes(normalized_alias, named_only=True)
            with self._rename_lock:
                profile = self.managed_profiles[normalized_alias]
                collision = has_legacy_collision(self, profile, normalized_new_alias)
                for session in get_bot_sessions(normalized_alias):
                    if session.web_session_id or not collision:
                        session.flush_persistence()
                profile.pending_rename_to = normalized_new_alias
                profile.pending_rename_skip_legacy = collision
                try:
                    self._save_profiles()
                except BaseException:
                    profile.pending_rename_to = ""
                    profile.pending_rename_skip_legacy = False
                    raise
                self._pending_renames[normalized_alias] = self._pending_renames[normalized_new_alias] = profile
                self.ensure_chat_rename_ready(normalized_alias)
                return profile

    async def set_bot_workdir(self, alias: str, working_dir: str, *, update_sessions: bool = False) -> None:
        normalized_alias = str(alias or "").strip().lower()
        resolved_working_dir = os.path.abspath(os.path.expanduser(str(working_dir or "").strip()))
        if not os.path.isdir(resolved_working_dir):
            raise ValueError(f"工作目录不存在: {resolved_working_dir}")

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            if profile.remote_workspace:
                raise ValueError("远程智能体的工作区已绑定；请通过编辑智能体更换远程连接")
            if profile.working_dir != resolved_working_dir:
                await _close_codex_server_runtimes(normalized_alias)
            profile.working_dir = resolved_working_dir
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()
            if update_sessions:
                update_bot_working_dir(normalized_alias, resolved_working_dir)

    async def set_bot_remote_workspace(self, alias: str, remote_workspace: dict) -> None:
        from bot.remote_workspace.chat import ensure_remote_chat_instructions, revoke_remote_chat
        from bot.remote_workspace.transport import normalize_remote_workspace

        config = normalize_remote_workspace(remote_workspace)
        if not config:
            raise ValueError("远程工作区不能为空")
        normalized_alias = str(alias or "").strip().lower()
        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            if not profile.remote_workspace:
                raise ValueError("当前智能体没有远程工作区")
            if config == profile.remote_workspace:
                return
            await _close_codex_server_runtimes(normalized_alias)
            previous = profile.remote_workspace
            profile.remote_workspace = config
            try:
                ensure_remote_chat_instructions(profile)
                if normalized_alias == self.main_profile.alias:
                    self._persist_main_profile()
                else:
                    self._save_profiles()
            except BaseException:
                profile.remote_workspace = previous
                ensure_remote_chat_instructions(profile)
                raise
            revoke_remote_chat(profile)

    async def get_bot_cli_params(self, alias: str, cli_type: Optional[str] = None) -> dict:
        normalized_alias = str(alias or "").strip().lower()
        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            if cli_type:
                return profile.cli_params.get_params(cli_type)
            return profile.cli_params.to_dict()

    async def _record_deepseek_provider_change(
        self, profile: BotProfile, next_provider: str | None, *, agent_id: str = "main",
    ) -> bool:
        from bot.web.api_common import resolve_session_bot_id
        from bot.web.chat_store import ChatStore

        previous = normalize_deepseek_value(profile.cli_params.get_param("deepseek", "provider"))
        if previous == next_provider:
            return False
        if profile.remote_workspace:
            return True
        # Commit the old identity first. If history is unavailable the profile
        # still has its previous provider, and retrying the update is safe.
        await asyncio.to_thread(
            ChatStore(profile.working_dir).record_legacy_deepseek_provider,
            bot_id=resolve_session_bot_id(self, profile.alias), bot_alias=profile.alias,
            user_id=chat_session_user_id(), working_dir=profile.working_dir, agent_id=agent_id, provider=previous,
        )
        return True

    async def set_bot_cli_param(self, alias: str, cli_type: str, key: str, value) -> None:
        normalized_alias = str(alias or "").strip().lower()
        normalized_cli_type = str(cli_type or "").strip().lower()
        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            coerced_value = coerce_param_value(normalized_cli_type, key, value)
            if normalized_cli_type == "deepseek" and key == "provider":
                await self._record_deepseek_provider_change(profile, coerced_value)
            profile.cli_params.set_param(normalized_cli_type, key, coerced_value)
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

    async def update_deepseek_selection(
        self,
        alias: str,
        provider: Any,
        model: Any,
        reasoning_effort: Any,
        *,
        user_id: int | None = None,
        agent_id: str = "main",
        allowed_providers: Sequence[str] | None = None,
        default_models_by_provider: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Persist a DeepSeek provider/model/effort selection atomically.

        The provider must be a known one, but the model and thinking depth accept any
        name: the catalog only suggests values, and users may type their own.
        """
        normalized_alias = str(alias or "").strip().lower()
        normalized_agent_id = str(agent_id or "main").strip().lower() or "main"
        if normalized_agent_id.startswith("@"):
            raise ValueError("此设置仅接受 Bot 的 agent ID")
        requested = normalize_deepseek_selection(provider, model, reasoning_effort)

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            current_params = profile.cli_params.get_params("deepseek")
            current = normalize_deepseek_selection(
                provider=current_params.get("provider"),
                model=current_params.get("model"),
                reasoning_effort=current_params.get("reasoning_effort"),
            )
            selected_provider = requested["provider"]
            if (
                selected_provider is not None
                and allowed_providers is not None
                and selected_provider not in {str(item or "").strip() for item in allowed_providers}
            ):
                raise ValueError(f"DeepSeek provider 不可用: {selected_provider}")

            if (
                selected_provider != current["provider"]
                and requested["model"] is None
                and default_models_by_provider
            ):
                requested["model"] = normalize_deepseek_selection(
                    model=default_models_by_provider.get(selected_provider or "")
                )["model"]

            provider_changed = await self._record_deepseek_provider_change(
                profile, selected_provider, agent_id=normalized_agent_id,
            )
            profile.cli_params.deepseek.update(requested)
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

            session_invalidated = False
            if provider_changed and user_id is not None and profile.cli_type == "deepseek":
                session_invalidated = _clear_deepseek_session_binding(
                    normalized_alias,
                    user_id,
                    normalized_agent_id,
                )

            return {
                "params": dict(profile.cli_params.get_params("deepseek")),
                "provider_changed": provider_changed,
                "session_invalidated": session_invalidated,
            }

    async def update_opencode_selection(
        self,
        alias: str,
        provider: Any,
        model: Any,
        reasoning_effort: Any,
        *,
        default_models_by_provider: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Persist an OpenCode V2 provider/model/effort selection atomically.

        OpenCode sessions allow switching provider and model across turns without
        invalidating `opencode_session_id`.
        """
        normalized_alias = str(alias or "").strip().lower()
        requested = normalize_opencode_selection(provider, model, reasoning_effort)
        if requested["reasoning_effort"] is not None:
            from bot.cli_params import coerce_param_value

            requested["reasoning_effort"] = coerce_param_value(
                "opencode",
                "reasoning_effort",
                requested["reasoning_effort"],
            )

        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            current_params = profile.cli_params.get_params("opencode")
            current = normalize_opencode_selection(
                provider=current_params.get("provider"),
                model=current_params.get("model"),
                reasoning_effort=current_params.get("reasoning_effort"),
            )
            selected_provider = requested["provider"]
            if (
                selected_provider != current["provider"]
                and requested["model"] is None
                and default_models_by_provider
            ):
                requested["model"] = normalize_opencode_selection(
                    model=default_models_by_provider.get(selected_provider or "")
                )["model"]

            profile.cli_params.opencode.update(requested)
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

            return {
                "params": dict(profile.cli_params.get_params("opencode")),
                "provider_changed": False,
                "session_invalidated": False,
            }

    async def reset_bot_cli_params(self, alias: str, cli_type: Optional[str] = None) -> None:
        normalized_alias = str(alias or "").strip().lower()
        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            if cli_type is None or cli_type.strip().lower() == "deepseek":
                await self._record_deepseek_provider_change(profile, get_default_params("deepseek")["provider"])
            profile.cli_params.reset_to_default(cli_type)
            if normalized_alias == self.main_profile.alias:
                self._persist_main_profile()
            else:
                self._save_profiles()

    async def set_git_commit_cli_config(
        self,
        alias: str,
        *,
        method: str | None = None,
        cli_type: str | None = None,
        cli_path: str | None = None,
        cli_params: CliParamsConfig | None = None,
        timeout_seconds: float | None = None,
    ) -> GitCommitMessageCliConfig:
        normalized_alias = str(alias or "").strip().lower()
        async with self._lock:
            profile = self._get_profile_for_update(normalized_alias)
            current = self.get_git_commit_cli_config(normalized_alias)
            resolved_method = str(method or current.method or "cli").strip().lower()
            if resolved_method not in {"cli", "llm"}:
                raise ValueError("Git commit message 实现方式必须是 cli 或 llm")
            resolved_cli_type = validate_cli_type(cli_type or current.cli_type or profile.cli_type)
            if resolved_method == "cli" and resolved_cli_type == "antigravity":
                raise ValueError("Git commit CLI 不支持 Antigravity CLI")
            if resolved_method == "cli" and resolved_cli_type == "deepseek":
                raise ValueError("Git commit CLI 不支持 DeepSeek Harness")
            raw_timeout = current.timeout_seconds if timeout_seconds is None else timeout_seconds
            if isinstance(raw_timeout, bool):
                raise ValueError("Git commit message 超时必须是有限正数")
            try:
                resolved_timeout = float(raw_timeout)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Git commit message 超时必须是有限正数") from None
            if not math.isfinite(resolved_timeout) or resolved_timeout <= 0:
                raise ValueError("Git commit message 超时必须是有限正数")
            next_config = GitCommitMessageCliConfig(
                method=resolved_method,
                cli_type=resolved_cli_type,
                cli_path=str(cli_path if cli_path is not None else current.cli_path or profile.cli_path).strip(),
                cli_params=cli_params or current.cli_params,
                timeout_seconds=resolved_timeout,
            )
            if resolved_method == "cli" and not next_config.cli_path:
                raise ValueError("cli_path 不能为空")
            if resolved_method == "cli" and resolve_cli_executable(next_config.cli_path, profile.working_dir) is None:
                raise ValueError(
                    f"未找到 CLI 可执行文件: {next_config.cli_path} "
                    f"(请填写可执行名或完整路径，例如 Windows 可能需要 claude.cmd)"
                )
            self._git_commit_cli_config = next_config
            self._persist_git_commit_cli_config(next_config)
            return GitCommitMessageCliConfig.from_dict(next_config.to_dict())

    async def reset_git_commit_cli_config(self, alias: str) -> GitCommitMessageCliConfig:
        normalized_alias = str(alias or "").strip().lower()
        async with self._lock:
            self._get_profile_for_update(normalized_alias)
            self._git_commit_cli_config = None
            self._persist_git_commit_cli_config(None)
            return self.get_git_commit_cli_config(normalized_alias)
