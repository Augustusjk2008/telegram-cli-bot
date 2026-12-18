from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.web.auth_store import (
    CAPABILITIES_SCHEMA_VERSION,
    CAP_CHAT_SEND,
    CAP_MANAGE_BOTS,
    CAP_RUN_UNSAFE_CLI,
    CAP_TERMINAL_EXEC,
    LOCAL_ADMIN_CAPABILITIES,
    MEMBER_CAPABILITIES,
    ROLE_ADMIN,
    AuthStoreError,
    WebAuthStore,
)
from bot.web.permission_store import BotPermissionStore


def test_register_member_consumes_register_code(tmp_path: Path):
    users_path = tmp_path / ".web_users.json"
    codes_path = tmp_path / ".web_register_codes.json"
    codes_path.write_text(
        json.dumps({"items": [{"code": "INVITE-001", "disabled": False}]}),
        encoding="utf-8",
    )

    store = WebAuthStore(users_path=users_path, register_codes_path=codes_path)
    session = store.register_member("alice", "pw-123", "INVITE-001")

    assert session.account.username == "alice"
    users_text = users_path.read_text(encoding="utf-8")
    codes_text = codes_path.read_text(encoding="utf-8")
    assert '"alice"' not in users_text
    assert '"INVITE-001"' not in codes_text
    data = json.loads(codes_path.read_text(encoding="utf-8"))
    users_data = json.loads(users_text)
    assert isinstance(users_data["items"][0]["session_user_id"], int)
    assert users_data["items"][0]["capabilities_schema_version"] == CAPABILITIES_SCHEMA_VERSION
    assert set(users_data["items"][0]["capabilities"]) == set(MEMBER_CAPABILITIES)
    assert CAP_CHAT_SEND not in MEMBER_CAPABILITIES
    assert CAP_MANAGE_BOTS not in MEMBER_CAPABILITIES
    assert CAP_RUN_UNSAFE_CLI not in MEMBER_CAPABILITIES
    assert data["items"][0]["used_count"] == 1
    assert data["items"][0]["usage"][0]["used_by_enc"].startswith("v1:")


def test_admin_account_is_created_with_full_capabilities_and_is_unique(tmp_path: Path):
    store = WebAuthStore(
        users_path=tmp_path / ".web_users.json",
        register_codes_path=tmp_path / ".web_register_codes.json",
    )

    created = store.create_admin("root-user", "pw-123")
    logged_in = store.login_member("root-user", "pw-123")

    assert created.account.role == ROLE_ADMIN
    assert logged_in.account.role == ROLE_ADMIN
    assert set(logged_in.capabilities) == set(LOCAL_ADMIN_CAPABILITIES)
    assert store.has_admin_account() is True
    assert store.list_members()["items"][0]["role"] == ROLE_ADMIN

    with pytest.raises(AuthStoreError, match="最多只能指定一个管理员"):
        store.create_admin("second-root", "pw-456")


def test_admin_role_assignment_is_unique_and_restores_member_capabilities(tmp_path: Path):
    users_path = tmp_path / ".web_users.json"
    codes_path = tmp_path / ".web_register_codes.json"
    codes_path.write_text(json.dumps({"items": [{"code": "INVITE-001", "disabled": False}]}), encoding="utf-8")
    store = WebAuthStore(users_path=users_path, register_codes_path=codes_path)

    admin = store.create_admin("root-user", "pw-123")
    member = store.register_member("alice", "pw-456", "INVITE-001")

    with pytest.raises(AuthStoreError, match="最多只能指定一个管理员"):
        store.update_member(member.account.account_id, role=ROLE_ADMIN)

    demoted = store.update_member(admin.account.account_id, role="member")
    promoted = store.update_member(member.account.account_id, role=ROLE_ADMIN)

    assert demoted["role"] == "member"
    assert set(demoted["capabilities"]) == set(MEMBER_CAPABILITIES)
    assert promoted["role"] == ROLE_ADMIN
    assert set(promoted["capabilities"]) == set(LOCAL_ADMIN_CAPABILITIES)


def test_legacy_member_capabilities_migrate_to_safe_schema_v2(tmp_path: Path):
    users_path = tmp_path / ".web_users.json"
    codes_path = tmp_path / ".web_register_codes.json"
    store = WebAuthStore(users_path=users_path, register_codes_path=codes_path)
    legacy_item = {
        "account_id": "member_legacy",
        "username": "alice",
        "role": "member",
        "disabled": False,
        "capabilities_schema_version": 1,
        "capabilities": [
            CAP_CHAT_SEND,
            CAP_MANAGE_BOTS,
            CAP_RUN_UNSAFE_CLI,
            CAP_TERMINAL_EXEC,
            *MEMBER_CAPABILITIES,
        ],
        "password_salt": "00" * 16,
        "password_hash": store._hash_password("pw-123", bytes.fromhex("00" * 16), 120_000),
        "password_iterations": 120_000,
    }
    users_path.write_text(json.dumps({"items": [legacy_item]}), encoding="utf-8")

    session = store.login_member("alice", "pw-123")
    data = json.loads(users_path.read_text(encoding="utf-8"))

    assert set(session.capabilities) == set(MEMBER_CAPABILITIES)
    assert data["items"][0]["capabilities_schema_version"] == CAPABILITIES_SCHEMA_VERSION
    assert set(data["items"][0]["capabilities"]) == set(MEMBER_CAPABILITIES)


def test_admin_capability_update_marks_legacy_account_schema_v2(tmp_path: Path):
    users_path = tmp_path / ".web_users.json"
    codes_path = tmp_path / ".web_register_codes.json"
    store = WebAuthStore(users_path=users_path, register_codes_path=codes_path)
    legacy_item = {
        "account_id": "member_legacy",
        "username": "alice",
        "role": "member",
        "disabled": False,
        "capabilities_schema_version": 1,
        "capabilities": [
            CAP_CHAT_SEND,
            CAP_MANAGE_BOTS,
            CAP_RUN_UNSAFE_CLI,
            CAP_TERMINAL_EXEC,
            *MEMBER_CAPABILITIES,
        ],
        "password_salt": "00" * 16,
        "password_hash": store._hash_password("pw-123", bytes.fromhex("00" * 16), 120_000),
        "password_iterations": 120_000,
    }
    users_path.write_text(json.dumps({"items": [legacy_item]}), encoding="utf-8")

    updated = store.update_member(
        "member_legacy",
        capabilities=[*MEMBER_CAPABILITIES, CAP_CHAT_SEND],
    )
    session = store.login_member("alice", "pw-123")
    data = json.loads(users_path.read_text(encoding="utf-8"))

    assert CAP_CHAT_SEND in updated["capabilities"]
    assert CAP_CHAT_SEND in session.capabilities
    assert data["items"][0]["capabilities_schema_version"] == CAPABILITIES_SCHEMA_VERSION


def test_register_code_management_round_trip(tmp_path: Path):
    store = WebAuthStore(
        users_path=tmp_path / ".web_users.json",
        register_codes_path=tmp_path / ".web_register_codes.json",
    )

    created = store.create_register_code(created_by="127.0.0.1", max_uses=2)

    assert created["code"].startswith("INV-")
    assert created["max_uses"] == 2
    listed = store.list_register_codes()
    assert listed["items"][0]["code_preview"] == created["code_preview"]

    updated = store.update_register_code(created["code_id"], max_uses_delta=3, disabled=True)
    assert updated["max_uses"] == 5
    assert updated["disabled"] is True

    store.delete_register_code(created["code_id"])
    assert store.list_register_codes()["items"] == []


def test_permission_store_grants_allowed_bots(tmp_path: Path):
    store = BotPermissionStore(tmp_path / ".web_permissions.json")

    updated = store.set_allowed_bots("member_1", ["main", "team2"])

    assert updated["account_id"] == "member_1"
    assert updated["allowed_bots"] == ["main", "team2"]
    assert store.can_operate_bot("member_1", "main") is True
    assert store.can_operate_bot("member_1", "missing") is False


def test_permission_store_tracks_bot_owners_and_quota(tmp_path: Path):
    store = BotPermissionStore(tmp_path / ".web_permissions.json")

    for index in range(BotPermissionStore.MEMBER_BOT_LIMIT):
        store.set_bot_owner(f"bot-{index}", "member_1", grant_owner=True)

    expected_aliases = {f"bot-{index}" for index in range(BotPermissionStore.MEMBER_BOT_LIMIT)}
    assert store.owned_bot_aliases("member_1") == expected_aliases
    assert store.count_owned_bots("member_1") == BotPermissionStore.MEMBER_BOT_LIMIT
    assert store.allowed_bots_for_account("member_1") == expected_aliases
    with pytest.raises(ValueError, match=f"最多只能创建 {BotPermissionStore.MEMBER_BOT_LIMIT} 个 Bot"):
        store.assert_can_create_bot("member_1", is_local_admin=False)
    store.assert_can_create_bot("local-admin", is_local_admin=True)


def _store(tmp_path: Path) -> WebAuthStore:
    return WebAuthStore(
        users_path=tmp_path / ".web_users.json",
        register_codes_path=tmp_path / ".web_register_codes.json",
    )


def test_register_applies_invite_grant_and_stores_bots_before_the_account(tmp_path: Path):
    store = _store(tmp_path)
    granted_caps = sorted({*MEMBER_CAPABILITIES, CAP_CHAT_SEND})
    created = store.create_register_code(
        created_by="root", max_uses=2, grant={"capabilities": granted_caps, "allowed_bots": ["Main", "worker"]},
    )
    assert created["grant"] == {"capabilities": granted_caps, "allowed_bots": ["main", "worker"]}

    calls: list[tuple[str, list[str]]] = []

    def failing_grant(account_id: str, aliases: list[str]) -> None:
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        store.register_member("alice", "pw-123", created["code"], grant_bots=failing_grant)
    assert store.list_members()["items"] == []
    assert store.list_register_codes()["items"][0]["used_count"] == 0

    session = store.register_member(
        "alice", "pw-123", created["code"], grant_bots=lambda account_id, aliases: calls.append((account_id, aliases)),
    )

    assert calls == [(session.account.account_id, ["main", "worker"])]
    assert set(session.capabilities) == set(granted_caps)
    assert store.list_members()["items"][0]["capabilities"] == granted_caps
    assert set(store.login_member("alice", "pw-123").capabilities) == set(granted_caps)


def test_invite_grant_rejects_account_manager_and_unknown_capabilities(tmp_path: Path):
    store = _store(tmp_path)
    for capabilities in (["manage_register_codes"], ["no_such_capability"]):
        with pytest.raises(AuthStoreError) as exc_info:
            store.create_register_code(created_by="root", grant={"capabilities": capabilities, "allowed_bots": []})
        assert exc_info.value.code == "invalid_register_code_grant"

    # A hand-edited file cannot widen what an invite grants.
    created = store.create_register_code(created_by="root", grant={"capabilities": [CAP_CHAT_SEND], "allowed_bots": []})
    data = json.loads(store.register_codes_path.read_text(encoding="utf-8"))
    data["items"][0]["grant"]["capabilities"] += ["manage_register_codes", "bogus"]
    store.register_codes_path.write_text(json.dumps(data), encoding="utf-8")
    session = store.register_member("bob", "pw-123", created["code"])
    assert set(session.capabilities) == {CAP_CHAT_SEND}


def test_invite_grant_follows_bot_rename_and_removal_and_can_be_edited(tmp_path: Path):
    store = _store(tmp_path)
    created = store.create_register_code(
        created_by="root", grant={"capabilities": [CAP_CHAT_SEND], "allowed_bots": ["main", "worker", "team"]},
    )
    legacy = store.create_register_code(created_by="root")
    assert legacy["grant"] is None

    store.rename_register_code_bot("worker", "builder")
    store.rename_register_code_bot("worker", "builder")
    store.remove_register_code_bot("team")
    assert store.get_register_code(created["code_id"])["grant"]["allowed_bots"] == ["builder", "main"]
    assert store.get_register_code(legacy["code_id"])["grant"] is None

    updated = store.update_register_code(
        created["code_id"], grant={"capabilities": [CAP_TERMINAL_EXEC], "allowed_bots": []},
    )
    assert updated["grant"] == {"capabilities": [CAP_TERMINAL_EXEC], "allowed_bots": []}
