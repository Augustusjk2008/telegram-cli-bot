from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.benchmarks.errors import BenchmarkError
from bot.benchmarks.store import BenchmarkStore
from bot.web.api_common import AuthContext, WebApiError
from bot.web.auth_store import (
    CAP_ADMIN_OPS, CAP_CHAT_SEND, CAP_MANAGE_REGISTER_CODES, CAP_RUN_BENCHMARKS, GUEST_CAPABILITIES,
    LOCAL_ADMIN_CAPABILITIES, MEMBER_CAPABILITIES,
)
from bot.web.server import WebApiServer
from tests.benchmark_support import OWNER, completed, one, permissions, result


def _member(access):
    invite = access.accounts.create_register_code(
        created_by=OWNER,
        grant={"capabilities": [CAP_RUN_BENCHMARKS, CAP_CHAT_SEND], "allowed_bots": []},
    )
    return access.accounts.register_member("member", "demo-pw", invite["code"]).account.account_id


def test_benchmark_grant_is_opt_in_and_cannot_be_delegated_by_someone_without_it(tmp_path):
    access = permissions(tmp_path)
    assert CAP_RUN_BENCHMARKS in LOCAL_ADMIN_CAPABILITIES
    assert CAP_RUN_BENCHMARKS not in MEMBER_CAPABILITIES | GUEST_CAPABILITIES
    member = _member(access)
    assert access.accounts.username_of(member) == "member"
    access.require_run(member)
    with pytest.raises(BenchmarkError):
        access.require_run("guest")
    delegate = AuthContext(user_id=1, token_used=True, capabilities={CAP_MANAGE_REGISTER_CODES, CAP_CHAT_SEND})
    server = object.__new__(WebApiServer)
    with pytest.raises(WebApiError) as exc:
        server._assert_delegate_can_issue_grant(delegate, {"capabilities": [CAP_RUN_BENCHMARKS], "allowed_bots": []})
    assert exc.value.code == "register_code_grant_forbidden"
    delegate.capabilities.add(CAP_RUN_BENCHMARKS)
    server._assert_delegate_can_issue_grant(delegate, {"capabilities": [CAP_RUN_BENCHMARKS], "allowed_bots": []})


def test_private_results_do_not_follow_admin_authority(tmp_path):
    access = permissions(tmp_path)
    member = _member(access)
    admin = access.accounts.create_admin("admin", "demo-pw").account.account_id
    store = BenchmarkStore(access)
    run, instance, artifact = completed(store)
    attempt = store.get_instance(OWNER, instance)["attempts"][0]["id"]
    pending, item = one(store, key="pending")
    for other in (member, admin):
        access.require_run(other)
        assert store.list_runs(other) == []
        for read_or_change in (
            lambda: store.get_run(other, run), lambda: store.get_instance(other, instance),
            lambda: store.read_artifact(other, artifact), lambda: store.set_pinned(other, run, True),
            lambda: store.claim_attempt(other, pending, item), lambda: store.append_regrade(other, attempt, result()),
            lambda: store.request_cancel(other, pending), lambda: store.delete_run(other, run),
        ):
            with pytest.raises(BenchmarkError) as exc:
                read_or_change()
            assert exc.value.status == 404
    assert store.get_run(OWNER, pending)["status"] == "queued"
    # The member's idempotency namespace is independent of the administrator.
    assert one(store, owner=member)[0] != run
    access.accounts.update_member(member, capabilities=[CAP_ADMIN_OPS])
    access.require_admin(member)
    access.require_curator(admin, admin)
    for actor, curator in ((member, member), (OWNER, admin)):
        with pytest.raises(BenchmarkError):
            access.require_curator(actor, curator)


def test_claim_rechecks_the_account_and_its_capabilities(tmp_path):
    access = permissions(tmp_path)
    member = _member(access)
    store = BenchmarkStore(access)
    run, instance = one(store, owner=member)
    access.accounts.update_member(member, disabled=True)
    with pytest.raises(BenchmarkError):
        store.claim_attempt(member, run, instance)
    access.accounts.update_member(member, disabled=False)
    for caps in ([CAP_CHAT_SEND], [CAP_RUN_BENCHMARKS]):
        access.accounts.update_member(member, capabilities=caps)
        with pytest.raises(BenchmarkError):
            store.claim_attempt(member, run, instance)
        assert store.get_instance(member, instance)["attempts"] == []
    # Revocation blocks new execution without taking the owner's results or cancellation away.
    store.request_cancel(member, run)
    assert store.get_run(member, run)["status"] == "cancelled"


@pytest.mark.asyncio
async def test_delegated_account_edit_cannot_grant_benchmarks(tmp_path, monkeypatch):
    access = permissions(tmp_path)
    monkeypatch.setattr("bot.web.server._WEB_AUTH_STORE", access.accounts)
    member = _member(access)
    access.accounts.update_member(member, capabilities=[CAP_CHAT_SEND])
    delegate = AuthContext(user_id=1, token_used=True, capabilities={CAP_MANAGE_REGISTER_CODES, CAP_CHAT_SEND})
    server = object.__new__(WebApiServer)
    server._with_capability = AsyncMock(return_value=delegate)
    server._parse_json = AsyncMock(return_value={"capabilities": [CAP_CHAT_SEND, CAP_RUN_BENCHMARKS]})
    with pytest.raises(WebApiError) as exc:
        await server.admin_user_patch(SimpleNamespace(match_info={"account_id": member}))
    assert exc.value.code == "permission_grant_forbidden"
    assert CAP_RUN_BENCHMARKS not in access.accounts.current_capabilities(member)
