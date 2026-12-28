"""Authorize against current Web account state, independent of shared chat identities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot.web.auth_store import (
    CAP_ADMIN_OPS, CAP_CHAT_SEND, CAP_RUN_BENCHMARKS, ROLE_ADMIN, ROLE_GUEST, WebAuthStore,
)
from bot.web.permission_store import BotPermissionStore

from .errors import BenchmarkError

if TYPE_CHECKING:
    from bot.manager import MultiBotManager


class BenchmarkPermissions:
    def __init__(self, accounts: WebAuthStore, bots: BotPermissionStore, manager: MultiBotManager):
        self.accounts = accounts
        self.bots = bots
        self.manager = manager
        self.changing_bots: set[str] = set()

    def account(self, account_id: str) -> tuple[str, frozenset[str]]:
        if not isinstance(account_id, str) or not account_id or account_id != account_id.strip() or account_id == "guest":
            raise BenchmarkError("benchmark_forbidden", "请使用个人账号", status=403)
        access = self.accounts.current_access(account_id)
        if access is None or access[0] == ROLE_GUEST:
            raise BenchmarkError("benchmark_forbidden", "账号不可用", status=403)
        return access

    def require_run(self, account_id: str, alias: str, *, expected_identity: str | None = None) -> str:
        role, capabilities = self.account(account_id)
        if not {CAP_CHAT_SEND, CAP_RUN_BENCHMARKS} <= capabilities:
            raise BenchmarkError("benchmark_forbidden", "需要聊天和运行模型评测权限", status=403)
        if role != ROLE_ADMIN and not self.bots.can_operate_bot(account_id, alias):
            raise BenchmarkError("bot_forbidden", "无权使用此 Bot", status=403)
        try:
            profile = self.manager.get_profile(alias)
        except KeyError:
            raise BenchmarkError("benchmark_bot_unavailable", "评测 Bot 已不可用") from None
        if (profile.alias != alias or alias in self.changing_bots or not profile.enabled
                or profile.archived or profile.pending_rename_to
                or (expected_identity is not None and profile.runtime_identity != expected_identity)):
            raise BenchmarkError("benchmark_bot_changed", "评测 Bot 已变更，请重新检查")
        if profile.remote_workspace:
            raise BenchmarkError("benchmark_local_only", "模型评测仅支持本地 Bot")
        return profile.runtime_identity

    def require_admin(self, account_id: str) -> None:
        if CAP_ADMIN_OPS not in self.account(account_id)[1]:
            raise BenchmarkError("benchmark_forbidden", "需要管理操作权限", status=403)

    def require_curator(self, account_id: str, curator_account_id: str) -> None:
        role, capabilities = self.account(account_id)
        if account_id != curator_account_id or role != ROLE_ADMIN or CAP_ADMIN_OPS not in capabilities:
            raise BenchmarkError("benchmark_curator_only", "仅此版本的管理员评审人可操作", status=403)
