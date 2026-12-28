"""BotProfile 和 UserSession 数据类"""

import logging
import math
import re
import subprocess
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from bot.config import CLI_TYPE, CLI_PATH, WORKING_DIR, default_cli_path
from bot.cli_params import CliParamsConfig, SUPPORTED_CLI_TYPES
from bot.cluster.config import (
    AgentClusterConfig,
    BotClusterConfig,
    normalize_agent_cluster_config,
    normalize_bot_cluster_config,
)
from bot.cluster.team import ClusterSlotStatus

if TYPE_CHECKING:
    # 避免循环导入
    pass

logger = logging.getLogger(__name__)
PersistHook = Callable[["UserSession"], None]
SESSION_PERSIST_DEBOUNCE_SECONDS = 0.25
PROMPT_PRESET_MAX_ITEMS = 50
PROMPT_PRESET_TITLE_MAX_LENGTH = 80
PROMPT_PRESET_CONTENT_MAX_LENGTH = 12000
PROMPT_PRESET_ID_MAX_LENGTH = 128
EXECUTION_MODE_CLI = "cli"
SUPPORTED_EXECUTION_MODES = {EXECUTION_MODE_CLI}


class _SessionPersistenceScheduler:
    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = max(0.01, float(delay_seconds))
        self._condition = threading.Condition()
        self._pending: dict[tuple[int, int, str], tuple[float, "UserSession"]] = {}
        self._worker: threading.Thread | None = None
        self._flush_count = 0
        self._inflight_count = 0

    @staticmethod
    def _key(session: "UserSession") -> tuple[int, int, str]:
        return (
            int(session.bot_id),
            int(session.user_id),
            session.storage_scope,
        )

    def schedule(self, session: "UserSession") -> None:
        key = self._key(session)
        deadline = time.monotonic() + self.delay_seconds
        with self._condition:
            self._pending[key] = (deadline, session)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._run,
                    name="session-persistence",
                    daemon=True,
                )
                self._worker.start()
            self._condition.notify_all()

    def flush(self, session: "UserSession") -> None:
        key = self._key(session)
        with self._condition:
            pending = self._pending.get(key)
            if pending is not None and pending[1] is session:
                self._pending.pop(key, None)
                self._condition.notify_all()
        session._persist_now()

    def cancel(self, session: "UserSession") -> None:
        key = self._key(session)
        with self._condition:
            pending = self._pending.get(key)
            if pending is not None and pending[1] is session:
                self._pending.pop(key, None)
                self._condition.notify_all()

    def flush_all(self) -> int:
        flushed = 0
        while True:
            with self._condition:
                sessions = [item[1] for item in self._pending.values()]
                self._pending.clear()
                self._condition.notify_all()
                if not sessions:
                    if self._inflight_count == 0:
                        return flushed
                    self._condition.wait()
                    continue
            for session in sessions:
                try:
                    session._persist_now()
                    self._flush_count += 1
                except Exception:
                    logger.exception(
                        "刷新待持久化会话失败: bot=%s user=%s agent=%s",
                        session.bot_id,
                        session.user_id,
                        session.agent_id,
                    )
                finally:
                    flushed += 1

    def diagnostics(self) -> dict[str, int | bool]:
        with self._condition:
            return {
                "pending_count": len(self._pending),
                "inflight_count": self._inflight_count,
                "worker_alive": bool(self._worker and self._worker.is_alive()),
                "flush_count": self._flush_count,
            }

    def _run(self) -> None:
        while True:
            due: list["UserSession"] = []
            with self._condition:
                while not self._pending:
                    self._condition.wait()
                now = time.monotonic()
                next_deadline = min(item[0] for item in self._pending.values())
                if next_deadline > now:
                    self._condition.wait(timeout=next_deadline - now)
                    continue
                due_keys = [
                    key
                    for key, (deadline, _session) in self._pending.items()
                    if deadline <= now
                ]
                for key in due_keys:
                    _deadline, session = self._pending.pop(key)
                    due.append(session)
                self._inflight_count += len(due)
            for session in due:
                try:
                    session._persist_now()
                    self._flush_count += 1
                except Exception:
                    logger.exception(
                        "后台持久化会话失败: bot=%s user=%s agent=%s",
                        session.bot_id,
                        session.user_id,
                        session.agent_id,
                    )
                finally:
                    with self._condition:
                        self._inflight_count -= 1
                        self._condition.notify_all()


_SESSION_PERSISTENCE_SCHEDULER = _SessionPersistenceScheduler(
    SESSION_PERSIST_DEBOUNCE_SECONDS
)


def flush_pending_session_persistence() -> int:
    return _SESSION_PERSISTENCE_SCHEDULER.flush_all()


def session_persistence_diagnostics() -> dict[str, int | bool]:
    return _SESSION_PERSISTENCE_SCHEDULER.diagnostics()


def normalize_cli_type_config(value: Any, *, default: str = CLI_TYPE) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in SUPPORTED_CLI_TYPES:
        return normalized
    default_value = str(default or "").strip().lower()
    if default_value in SUPPORTED_CLI_TYPES:
        return default_value
    return "codex"


def normalize_execution_mode(value: Any, *, default: str = EXECUTION_MODE_CLI) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in SUPPORTED_EXECUTION_MODES:
        return normalized
    return default if default in SUPPORTED_EXECUTION_MODES else EXECUTION_MODE_CLI


def normalize_execution_modes(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        modes = [normalize_execution_mode(item, default="") for item in value]
    else:
        modes = [EXECUTION_MODE_CLI]
    result: list[str] = []
    for mode in modes:
        if mode in SUPPORTED_EXECUTION_MODES and mode not in result:
            result.append(mode)
    return result or [EXECUTION_MODE_CLI]


def normalize_execution_mode_config(
    supported_value: Any,
    default_value: Any,
) -> tuple[list[str], str]:
    return [EXECUTION_MODE_CLI], EXECUTION_MODE_CLI


BOT_DISPLAY_NAME_MAX_LENGTH = 64


def normalize_bot_display_name(value: Any, *, strict: bool = False) -> str:
    """规范化 Bot 展示名称：允许任意语言，折叠空白并去除控制字符。"""
    if value is None:
        return ""
    if not isinstance(value, str):
        if strict:
            raise ValueError("名称必须是字符串")
        return ""
    text = " ".join("".join(" " if unicodedata.category(ch)[0] == "C" else ch for ch in value).split())
    if len(text) > BOT_DISPLAY_NAME_MAX_LENGTH:
        if strict:
            raise ValueError(f"名称最长 {BOT_DISPLAY_NAME_MAX_LENGTH} 个字符")
        text = text[:BOT_DISPLAY_NAME_MAX_LENGTH].rstrip()
    return text


def normalize_prompt_presets(value: Any, *, strict: bool = False) -> list[dict[str, str]]:
    """规范化聊天预设提示词。"""
    if value is None:
        return []
    if not isinstance(value, list):
        if strict:
            raise ValueError("prompt_presets 必须是数组")
        return []

    normalized: list[dict[str, str]] = []
    for item in value:
        if len(normalized) >= PROMPT_PRESET_MAX_ITEMS:
            break
        if not isinstance(item, dict):
            if strict:
                raise ValueError("预设提示词必须是对象")
            continue

        preset_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        content = str(item.get("content") or "").strip()
        if not preset_id:
            if strict:
                raise ValueError("预设 ID 不能为空")
            continue
        if not title:
            if strict:
                raise ValueError("预设标题不能为空")
            continue
        if not content:
            if strict:
                raise ValueError("预设内容不能为空")
            continue

        normalized.append(
            {
                "id": preset_id[:PROMPT_PRESET_ID_MAX_LENGTH],
                "title": title[:PROMPT_PRESET_TITLE_MAX_LENGTH],
                "content": content[:PROMPT_PRESET_CONTENT_MAX_LENGTH],
            }
        )
    return normalized


@dataclass
class GitCommitMessageCliConfig:
    """Git commit message 生成配置。

    ``method`` defaults to the historical CLI implementation.  The LLM
    implementation reuses the global OpenAI-compatible translation endpoint,
    while the timeout is stored with this Git configuration for both methods.
    """

    cli_type: str = CLI_TYPE
    cli_path: str = CLI_PATH
    cli_params: CliParamsConfig = field(default_factory=CliParamsConfig)
    method: str = "cli"
    timeout_seconds: float = 30 * 60

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "cli_type": self.cli_type,
            "cli_path": self.cli_path,
            "cli_params": self.cli_params.to_dict(),
            "timeout_seconds": self.timeout_seconds,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GitCommitMessageCliConfig":
        cli_type = normalize_cli_type_config(data.get("cli_type", CLI_TYPE))
        if cli_type == "antigravity":
            cli_type = "codex"
        method = str(data.get("method", data.get("provider", "cli")) or "cli").strip().lower()
        if method not in {"cli", "llm"}:
            method = "cli"
        timeout_value = data.get("timeout_seconds", 30 * 60)
        try:
            timeout_seconds = float(timeout_value)
            if isinstance(timeout_value, bool) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            timeout_seconds = 30 * 60
        return cls(
            method=method,
            cli_type=cli_type,
            cli_path=str(data.get("cli_path") or default_cli_path(cli_type)),
            cli_params=CliParamsConfig.from_dict(data.get("cli_params")),
            timeout_seconds=timeout_seconds,
        )


@dataclass
class AgentProfile:
    """Bot 内部的子 agent 槽位状态。"""

    id: str
    name: str
    system_prompt: str = ""
    enabled: bool = True
    created_at: str = ""
    updated_at: str = ""
    cluster: AgentClusterConfig = field(default_factory=AgentClusterConfig)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "system_prompt": self.system_prompt,
            "enabled": self.enabled,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "cluster": self.cluster.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AgentProfile":
        from bot.agents import normalize_agent_id, normalize_agent_name, normalize_agent_prompt

        return cls(
            id=normalize_agent_id(data.get("id"), allow_main=True),
            name=normalize_agent_name(data.get("name")),
            system_prompt=normalize_agent_prompt(data.get("system_prompt")),
            enabled=bool(data.get("enabled", True)),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            cluster=normalize_agent_cluster_config(data.get("cluster")),
        )


def bot_profile_flags(data: dict) -> tuple[bool, bool]:
    def read(field: str, default: bool) -> bool:
        value = data.get(field, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, (str, int)):
            text = str(value).strip().lower()
            if text in ("true", "1"):
                return True
            if text in ("false", "0"):
                return False
        raise ValueError(f"托管 Bot `{data.get('alias', '')}` 的 {field} 需要布尔值 true 或 false")

    return read("enabled", True), read("archived", False)


@dataclass
class BotProfile:
    """Bot 配置档案"""
    alias: str
    cli_type: str = CLI_TYPE
    cli_path: str = CLI_PATH
    working_dir: str = WORKING_DIR
    enabled: bool = True
    cli_params: CliParamsConfig = field(default_factory=CliParamsConfig)
    git_commit_cli_config: Optional[GitCommitMessageCliConfig] = None
    agents: List[AgentProfile] = field(default_factory=list)
    cluster: BotClusterConfig = field(default_factory=BotClusterConfig)
    prompt_presets: List[dict[str, str]] = field(default_factory=list)
    supported_execution_modes: List[str] = field(default_factory=lambda: ["cli"])
    default_execution_mode: str = "cli"
    archived: bool = False
    chat_translation_enabled: bool = True
    remote_workspace: Dict[str, Any] = field(default_factory=dict)
    display_name: str = ""

    # A queued benchmark binds to this live Bot, even if its alias is reused.
    # Deliberately never serialized. Resuming after restart requires fresh admission.
    runtime_identity: str = field(default_factory=lambda: uuid.uuid4().hex, init=False, repr=False, compare=False)

    @property
    def label(self) -> str:
        return self.display_name or self.alias

    # Private managed-profile metadata. The profile store alone serializes it.
    pending_rename_to: str = field(default="", kw_only=True, repr=False, compare=False)
    pending_rename_skip_legacy: bool = field(default=False, kw_only=True, repr=False, compare=False)
    last_renamed_from: str = field(default="", kw_only=True, repr=False, compare=False)

    def ensure_cluster_slots(self) -> list[ClusterSlotStatus]:
        child_agents = [agent for agent in self.agents if agent.id != "main"]
        existing_ids = {agent.id for agent in self.agents}
        slot_number = 1
        while len(child_agents) < self.cluster.max_parallel_agents:
            while f"cluster-slot-{slot_number}" in existing_ids:
                slot_number += 1
            agent_id = f"cluster-slot-{slot_number}"
            agent = AgentProfile(id=agent_id, name=f"集群槽位 {slot_number}")
            self.agents.append(agent)
            child_agents.append(agent)
            existing_ids.add(agent_id)
            slot_number += 1
        return [
            ClusterSlotStatus(
                agent_id=agent.id,
                ordinal=ordinal,
                active=ordinal <= self.cluster.max_parallel_agents,
            )
            for ordinal, agent in enumerate(child_agents, start=1)
        ]

    def to_dict(self) -> dict:
        if self.cluster.enabled:
            self.ensure_cluster_slots()
        supported_execution_modes, default_execution_mode = normalize_execution_mode_config(
            self.supported_execution_modes,
            self.default_execution_mode,
        )
        result = {
            "alias": self.alias,
            **({"display_name": self.display_name} if self.display_name else {}),
            "cli_type": self.cli_type,
            "cli_path": self.cli_path,
            "working_dir": self.working_dir,
            "enabled": self.enabled,
            "archived": self.archived,
            "chat_translation_enabled": self.chat_translation_enabled,
            "supported_execution_modes": supported_execution_modes,
            "default_execution_mode": default_execution_mode,
        }
        if self.remote_workspace:
            from bot.remote_workspace.transport import normalize_remote_workspace
            result["remote_workspace"] = normalize_remote_workspace(self.remote_workspace)
        # 添加 CLI 参数配置（如果有非默认配置）
        params_dict = self.cli_params.to_dict()
        # 检查是否有自定义配置
        has_custom = False
        from bot.cli_params import get_default_params
        for cli_type, params in params_dict.items():
            default = get_default_params(cli_type)
            if params != default:
                has_custom = True
                break
        if has_custom:
            result["cli_params"] = params_dict
        child_agents = [agent.to_dict() for agent in self.agents if agent.id != "main"]
        if child_agents:
            result["agents"] = child_agents
        if self.cluster != BotClusterConfig():
            result["cluster"] = self.cluster.to_dict()
        prompt_presets = normalize_prompt_presets(self.prompt_presets)
        if prompt_presets:
            result["prompt_presets"] = prompt_presets
        return result

    def normalized_agents(self) -> list[AgentProfile]:
        main = AgentProfile(id="main", name="主 agent", enabled=True)
        children = [agent for agent in self.agents if agent.id != "main"]
        return [main, *children]

    def get_agent(self, agent_id: str) -> AgentProfile:
        normalized_id = str(agent_id or "main").strip().lower() or "main"
        for agent in self.normalized_agents():
            if agent.id == normalized_id:
                return agent
        raise KeyError(normalized_id)
    
    @classmethod
    def from_dict(cls, data: dict) -> "BotProfile":
        """从字典创建 BotProfile，支持 cli_params 字段"""
        # 提取 cli_params
        cli_params_data = data.get("cli_params")
        cli_params = CliParamsConfig.from_dict(cli_params_data) if cli_params_data else CliParamsConfig()
        agents = [
            AgentProfile.from_dict(item)
            for item in data.get("agents", [])
            if isinstance(item, dict)
        ]
        supported_execution_modes, default_execution_mode = normalize_execution_mode_config(
            data.get("supported_execution_modes", data.get("supportedExecutionModes")),
            data.get("default_execution_mode", data.get("defaultExecutionMode", "cli")),
        )
        enabled, archived = bot_profile_flags(data)
        cli_type = normalize_cli_type_config(data.get("cli_type", CLI_TYPE))
        
        profile = cls(
            alias=data["alias"],
            cli_type=cli_type,
            cli_path=data.get("cli_path") or default_cli_path(cli_type),
            working_dir=data.get("working_dir", WORKING_DIR),
            enabled=enabled and not archived,
            archived=archived,
            chat_translation_enabled=data.get("chat_translation_enabled", True) is not False,
            cli_params=cli_params,
            agents=agents,
            cluster=normalize_bot_cluster_config(data.get("cluster")),
            prompt_presets=normalize_prompt_presets(data.get("prompt_presets", data.get("promptPresets"))),
            supported_execution_modes=supported_execution_modes,
            default_execution_mode=default_execution_mode,
            display_name=normalize_bot_display_name(data.get("display_name")),
        )
        if data.get("remote_workspace"):
            from bot.remote_workspace.transport import normalize_remote_workspace
            profile.remote_workspace = normalize_remote_workspace(data["remote_workspace"])
        if profile.cluster.enabled:
            profile.ensure_cluster_slots()
        return profile


def normalize_session_bot_alias(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def is_web_session_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"ses_[0-9a-f]{32}", value) is not None


@dataclass
class UserSession:
    """按 (bot_id, user_id, storage_scope) 隔离的用户会话状态"""

    bot_id: int
    bot_alias: str
    user_id: int
    working_dir: str
    agent_id: str = "main"
    web_session_id: str = field(default="", kw_only=True)
    web_session_title: str = field(default="", kw_only=True)
    selected_cli_type: Optional[str] = field(default=None, kw_only=True)
    selected_cli_path: Optional[str] = field(default=None, kw_only=True, repr=False)
    browse_dir: Optional[str] = None
    history: List[dict] = field(default_factory=list)
    codex_session_id: Optional[str] = None
    claude_session_id: Optional[str] = None
    antigravity_conversation_id: Optional[str] = None
    deepseek_session_id: Optional[str] = None
    opencode_session_id: Optional[str] = None
    claude_session_initialized: bool = False
    process: Optional[subprocess.Popen] = None
    is_processing: bool = False
    running_user_text: Optional[str] = None
    running_preview_text: str = ""
    running_started_at: Optional[str] = None
    running_updated_at: Optional[str] = None
    stop_requested: bool = False
    endless_mode: bool = False
    endless_attempt: int = 0
    endless_group_id: str = ""
    endless_retry_at_ms: int = 0
    web_turn_overlays: List[dict] = field(default_factory=list)
    last_activity: datetime = field(default_factory=datetime.now)
    message_count: int = 0
    agent_prompt_hash_seen: Optional[str] = None
    _cluster_prompt_state: Optional[tuple[str, str, str]] = field(default=None, repr=False, compare=False)
    _codex_exec_prompt_thread: Optional[str] = field(default=None, repr=False, compare=False)
    local_history_backend: str = "local_v1"
    session_epoch: int = 0
    active_conversation_id: Optional[str] = None
    # Next Web message sent while the session was busy; persisted and started by the host
    # (bot/web/chat_queue.py). The revision orders reads of it across concurrent requests.
    queued_chat_message: Optional[dict] = None
    queued_chat_revision: int = field(default=0, repr=False, compare=False)
    _queued_chat_inflight: Optional[dict] = field(default=None, repr=False, compare=False)
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _lifecycle_operation: str = field(default="", repr=False, compare=False)
    _lifecycle_token: str = field(default="", repr=False, compare=False)
    _execution_id: Optional[str] = field(default=None, repr=False, compare=False)
    _execution_turn_id: Optional[str] = field(default=None, repr=False, compare=False)
    _steer_requires_unsafe_cli: bool = field(default=False, repr=False, compare=False)
    _execution_mode: str = field(default="", repr=False, compare=False)
    _control_stop_task: Any = field(default=None, repr=False, compare=False)
    _control_stop_snapshot: Optional[dict] = field(default=None, repr=False, compare=False)
    _persist_enabled: bool = field(default=True, repr=False, compare=False)
    persist_hook: Optional[PersistHook] = field(default=None, repr=False, compare=False)

    @property
    def storage_scope(self) -> str:
        return "@" + self.web_session_id if self.web_session_id else self.agent_id

    def __getattr__(self, name: str) -> Any:
        if name == "kimi_session_id":
            return None
        raise AttributeError(name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "kimi_session_id":
            return
        if name in {"agent_id", "web_session_id"}:
            if name in vars(self) and vars(self)[name] != value:
                raise AttributeError(f"{name} is immutable")
            if name == "agent_id" and str(value).strip().startswith("@"):
                raise ValueError("reserved session storage scope")
            if name == "web_session_id" and value != "":
                if self.agent_id != "main" or not is_web_session_id(value):
                    raise ValueError("invalid named Web session identity")
        super().__setattr__(name, value)

    def touch(self):
        with self._lock:
            self.last_activity = datetime.now()
            self.message_count += 1
        self.persist_debounced()

    def add_to_history(self, role: str, content: str, *, elapsed_seconds: Optional[int] = None):
        with self._lock:
            item = {
                "timestamp": datetime.now().isoformat(),
                "role": role,
                "content": content,
            }
            if isinstance(elapsed_seconds, int) and elapsed_seconds >= 0:
                item["elapsed_seconds"] = elapsed_seconds
            self.history.append(item)
            if len(self.history) > 100:
                self.history = self.history[-100:]
        self.persist_debounced()

    def start_running_reply(self, user_text: str):
        now = datetime.now().isoformat()
        with self._lock:
            self.running_user_text = user_text
            self.running_preview_text = ""
            self.running_started_at = now
            self.running_updated_at = now
            self.stop_requested = False
        self.persist_debounced()

    def update_running_reply(self, preview_text: Optional[str] = None):
        now = datetime.now().isoformat()
        with self._lock:
            if self.running_started_at is None:
                self.running_started_at = now
            if preview_text is not None:
                self.running_preview_text = preview_text
            self.running_updated_at = now
        self.persist_debounced()

    def clear_running_reply(self):
        with self._lock:
            self.running_user_text = None
            self.running_preview_text = ""
            self.running_started_at = None
            self.running_updated_at = None
            self.stop_requested = False
        self.persist()

    def upsert_web_turn_overlay(self, overlay: dict, *, limit: int = 20):
        key = (
            str(overlay.get("provider") or ""),
            str(overlay.get("native_session_id") or ""),
            str(overlay.get("started_at") or ""),
        )
        with self._lock:
            kept = [
                dict(item)
                for item in self.web_turn_overlays
                if (
                    str(item.get("provider") or ""),
                    str(item.get("native_session_id") or ""),
                    str(item.get("started_at") or ""),
                ) != key
            ]
            kept.append(dict(overlay))
            self.web_turn_overlays = kept[-limit:]
        self.persist()

    def terminate_process(self):
        from bot.session_runtime import terminate_session_process

        terminate_session_process(self)
        with self._lock:
            self.process = None
            self.stop_requested = False
            self.is_processing = False
            self.running_user_text = None
            self.running_preview_text = ""
            self.running_started_at = None
            self.running_updated_at = None
        self.persist()

    def persist(self):
        """持久化当前会话状态（session_ids）
        
        在 session_id 变化时调用，确保重启后能恢复会话。
        """
        self.flush_persistence()

    def persist_debounced(self):
        with self._lock:
            if not self._persist_enabled:
                return
        _SESSION_PERSISTENCE_SCHEDULER.schedule(self)

    def flush_persistence(self):
        with self._lock:
            if not self._persist_enabled:
                return
        _SESSION_PERSISTENCE_SCHEDULER.flush(self)

    def _persist_now(self):
        with self._lock:
            if not self._persist_enabled:
                return
            hook = self.persist_hook
            if hook is not None:
                hook(self)
                return
            # 延迟导入避免循环依赖
            try:
                from bot.sessions import _save_session_to_store
                _save_session_to_store(self)
            except ImportError:
                logger.warning("无法导入 session_store，会话将不会被持久化")

    def disable_persistence(self):
        """禁用后续持久化，用于 reset 后阻止陈旧会话对象回写状态。"""
        with self._lock:
            self._persist_enabled = False
            self.persist_hook = None
        _SESSION_PERSISTENCE_SCHEDULER.cancel(self)

    def clear_session_ids(self):
        """清除所有 session_id 并持久化"""
        with self._lock:
            self.codex_session_id = None
            self.claude_session_id = None
            self.antigravity_conversation_id = None
            self.deepseek_session_id = None
            self.opencode_session_id = None
            self.claude_session_initialized = False
            self.active_conversation_id = None
            self._cluster_prompt_state = None
        self.persist()
        logger.info(f"已清除会话ID: bot={self.bot_id}, user={self.user_id}")
