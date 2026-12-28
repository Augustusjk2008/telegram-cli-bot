"""Authorize against current Web account state. An evaluation belongs to an account, not to a Bot."""

from __future__ import annotations

from bot.web.auth_store import (
    CAP_ADMIN_OPS, CAP_CHAT_SEND, CAP_RUN_BENCHMARKS, ROLE_ADMIN, ROLE_GUEST, WebAuthStore,
)

from .errors import BenchmarkError


class BenchmarkPermissions:
    def __init__(self, accounts: WebAuthStore):
        self.accounts = accounts

    def account(self, account_id: str) -> tuple[str, frozenset[str]]:
        if not isinstance(account_id, str) or not account_id or account_id != account_id.strip() or account_id == "guest":
            raise BenchmarkError("benchmark_forbidden", "请使用个人账号", status=403)
        access = self.accounts.current_access(account_id)
        if access is None or access[0] == ROLE_GUEST:
            raise BenchmarkError("benchmark_forbidden", "账号不可用", status=403)
        return access

    def require_run(self, account_id: str) -> None:
        if not {CAP_CHAT_SEND, CAP_RUN_BENCHMARKS} <= self.account(account_id)[1]:
            raise BenchmarkError("benchmark_forbidden", "需要聊天和运行模型评测权限", status=403)

    def require_admin(self, account_id: str) -> None:
        if CAP_ADMIN_OPS not in self.account(account_id)[1]:
            raise BenchmarkError("benchmark_forbidden", "需要管理操作权限", status=403)

    def require_curator(self, account_id: str, curator_account_id: str) -> None:
        role, capabilities = self.account(account_id)
        if account_id != curator_account_id or role != ROLE_ADMIN or CAP_ADMIN_OPS not in capabilities:
            raise BenchmarkError("benchmark_curator_only", "仅此版本的管理员评审人可操作", status=403)
