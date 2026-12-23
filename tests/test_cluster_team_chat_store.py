from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from bot.web.chat_store import ChatStore, clear_chat_store_prepare_cache


def _create_conversation(
    store: ChatStore,
    *,
    agent_id: str = "main",
    title: str = "主会话",
    native_provider: str = "codex",
    cli_type: str = "codex",
    parent: str | None = None,
    assignment_revision: int | None = None,
) -> str:
    return store.create_conversation(
        bot_id=1,
        bot_alias="main",
        user_id=2,
        agent_id=agent_id,
        cli_type=cli_type,
        working_dir=str(store.workspace_dir),
        session_epoch=0,
        native_provider=native_provider,
        title=title,
        cluster_parent_conversation_id=parent,
        cluster_assignment_revision=assignment_revision,
    )


def test_cluster_team_cas_conflict_does_not_overwrite(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    conversation_id = _create_conversation(store)
    first_team = {
        "version": 1,
        "assignments": [
            {
                "agent_id": "cluster-slot-1",
                "name": " 后端分析 ",
                "responsibility": " 检查数据层 ",
                "assignment_revision": 1,
            }
        ],
    }
    stale_team = {
        "version": 1,
        "assignments": [
            {
                "agent_id": "cluster-slot-1",
                "name": "其他角色",
                "responsibility": "不应覆盖",
                "assignment_revision": 2,
            }
        ],
    }

    updated = store.update_conversation_team(conversation_id, first_team, expected_revision=0)
    with pytest.raises(Exception) as caught:
        store.update_conversation_team(conversation_id, stale_team, expected_revision=0)

    assert updated["cluster_team_revision"] == 1
    assert updated["cluster_team"]["assignments"][0]["name"] == "后端分析"
    assert getattr(caught.value, "code", "") == "cluster_team_changed"
    assert store.get_conversation_team(conversation_id) == updated


@pytest.mark.parametrize(
    "assignments",
    [
        [{"agent_id": "a", "name": "", "responsibility": "职责", "assignment_revision": 1}],
        [{"agent_id": "a", "name": "名称", "responsibility": "", "assignment_revision": 1}],
        [
            {"agent_id": "a", "name": "重复", "responsibility": "一", "assignment_revision": 1},
            {"agent_id": "b", "name": "重复", "responsibility": "二", "assignment_revision": 1},
        ],
    ],
)
def test_cluster_team_validates_names_responsibilities_and_uniqueness(
    tmp_path: Path,
    assignments: list[dict[str, object]],
) -> None:
    store = ChatStore(tmp_path)
    conversation_id = _create_conversation(store)

    with pytest.raises(ValueError):
        store.update_conversation_team(
            conversation_id,
            {"version": 1, "assignments": assignments},
            expected_revision=0,
        )


def _create_team(store: ChatStore, size: int) -> str:
    conversation_id = _create_conversation(store)
    store.update_conversation_team(
        conversation_id,
        {
            "version": 1,
            "assignments": [
                {"agent_id": f"cluster-slot-{slot}", "name": f"角色{slot}", "responsibility": "职责", "assignment_revision": 1}
                for slot in range(1, size + 1)
            ],
        },
        expected_revision=0,
    )
    return conversation_id


def _last_settings(state: dict) -> list[tuple[str | None, str | None]]:
    return [(role.get("last_model_tier"), role.get("last_cli_type")) for role in state["cluster_team"]["assignments"]]


def test_team_tells_the_tier_and_cli_that_the_latest_task_of_a_role_ran_on(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    parent, other_parent = _create_team(store, 2), _create_team(store, 2)
    for conversation, slot, revision, cli_type, tier in (
        (parent, 1, 1, "codex", "medium"),
        (parent, 1, 1, "claude", "high"),
        (parent, 1, 1, "opencode", ""),  # a fresh session that has not run a task yet
        (parent, 2, 9, "codex", "low"),  # an earlier role of the slot
        (other_parent, 2, 1, "codex", "professional"),
    ):
        child = _create_conversation(
            store, agent_id=f"cluster-slot-{slot}", cli_type=cli_type, parent=conversation, assignment_revision=revision,
        )
        if tier:
            store.record_cluster_model_tier(child, tier)

    state = store.get_conversation_team(parent)

    assert _last_settings(state) == [("high", "claude"), (None, None)]
    # Neither a team change nor a new run_id.
    assert state["cluster_team_revision"] == 1
    listed = store.list_conversations(bot_id=1, user_id=2, working_dir=str(tmp_path))
    assert {item["id"]: _last_settings(item) for item in listed} == {
        parent: [("high", "claude"), (None, None)],
        other_parent: [(None, None), ("professional", "codex")],
    }


def test_older_store_recovers_tiers_from_the_recorded_delegations(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    parent = _create_team(store, 4)
    turn = store.begin_turn(
        bot_id=1, bot_alias="main", user_id=2, cli_type="codex", working_dir=str(tmp_path), session_epoch=0,
        user_text="delegate", native_provider="codex", conversation_id=parent,
    )
    for slot, tier, wrap in (
        (1, "low", lambda arguments: arguments),
        (1, "high", lambda arguments: arguments),
        (2, "professional", lambda arguments: {"server": "tcb-cluster", "arguments": arguments}),
        (3, None, lambda arguments: {"tool": "ask_agent", "input": arguments}),
    ):
        _create_conversation(store, agent_id=f"cluster-slot-{slot}", parent=parent, assignment_revision=1)
        arguments = {"agent_id": f"cluster-slot-{slot}", "message": "review", **({"model_tier": tier} if tier else {})}
        store.append_trace_event(
            turn.turn_id, kind="tool_call", summary="", tool_name="mcp__tcb-cluster__ask_agent", payload=wrap(arguments),
        )
    with closing(sqlite3.connect(store.db_path)) as conn:
        conn.execute("ALTER TABLE conversations DROP COLUMN cluster_model_tier")
    clear_chat_store_prepare_cache()

    assert _last_settings(ChatStore(tmp_path).get_conversation_team(parent)) == [
        ("high", "codex"), ("professional", "codex"), ("medium", "codex"), (None, None),
    ]


def test_child_conversation_binding_can_be_found_by_parent_assignment_and_mode(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    parent = _create_conversation(store)
    child = _create_conversation(
        store,
        agent_id="cluster-slot-1",
        title="子会话",
        parent=parent,
        assignment_revision=3,
    )

    conversation = store.get_conversation(child)
    found = store.find_active_cluster_child_conversation(
        parent_conversation_id=parent,
        agent_id="cluster-slot-1",
        assignment_revision=3,
        execution_mode="cli",
    )

    assert conversation["cluster_parent_conversation_id"] == parent
    assert conversation["cluster_assignment_revision"] == 3
    assert found is not None and found["id"] == child
    assert store.find_active_cluster_child_conversation(
        parent_conversation_id=parent,
        agent_id="cluster-slot-1",
        assignment_revision=2,
        execution_mode="cli",
    ) is None


def test_child_conversation_binding_keeps_codex_and_codex_server_separate(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    parent = _create_conversation(store)
    codex = _create_conversation(
        store,
        agent_id="cluster-slot-1",
        title="Codex 子会话",
        parent=parent,
        assignment_revision=3,
        native_provider="codex",
        cli_type="codex",
    )
    codex_server = _create_conversation(
        store,
        agent_id="cluster-slot-1",
        title="Codex Server 子会话",
        parent=parent,
        assignment_revision=3,
        native_provider="codex",
        cli_type="codex_server",
    )

    found_codex = store.find_active_cluster_child_conversation(
        parent_conversation_id=parent,
        agent_id="cluster-slot-1",
        assignment_revision=3,
        execution_mode="cli",
        cli_type="codex",
    )
    found_server = store.find_active_cluster_child_conversation(
        parent_conversation_id=parent,
        agent_id="cluster-slot-1",
        assignment_revision=3,
        execution_mode="cli",
        cli_type="codex_server",
    )

    assert found_codex is not None and found_codex["id"] == codex
    assert found_server is not None and found_server["id"] == codex_server


def test_deactivating_child_conversations_preserves_history_but_prevents_runtime_reuse(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    parent = _create_conversation(store)
    child = _create_conversation(
        store,
        agent_id="cluster-slot-1",
        title="历史子会话",
        parent=parent,
        assignment_revision=1,
    )

    assert store.deactivate_cluster_child_conversations(parent) == 1

    saved = store.get_conversation(child)
    assert saved["status"] == "inactive"
    assert store.find_active_cluster_child_conversation(
        parent_conversation_id=parent,
        agent_id="cluster-slot-1",
        assignment_revision=1,
        execution_mode="cli",
    ) is None
    assert child in {
        item["id"]
        for item in store.list_conversations(
            bot_id=1,
            user_id=2,
            agent_id="cluster-slot-1",
            working_dir=str(tmp_path),
        )
    }


def test_resize_blockers_include_high_slots_and_exclude_archived_conversations(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    conversation_id = _create_conversation(store, title="旧主会话", native_provider="codex")
    store.update_conversation_team(
        conversation_id,
        {
            "version": 1,
            "assignments": [
                {
                    "agent_id": "cluster-slot-3",
                    "name": "高位角色",
                    "responsibility": "占用第三槽位",
                    "assignment_revision": 1,
                }
            ],
        },
        expected_revision=0,
    )

    blockers = store.list_cluster_resize_blockers(
        bot_id=1,
        slot_agent_ids=["cluster-slot-1", "cluster-slot-2", "cluster-slot-3"],
        target_size=2,
    )

    assert blockers == [
        {
            "conversation_id": conversation_id,
            "title": "旧主会话",
            "execution_mode": "cli",
            "role_count": 1,
            "outside_agent_ids": ["cluster-slot-3"],
            "minimum_size": 3,
        }
    ]

    store.archive_bot_conversations(
        bot_id=1,
        user_id=2,
        working_dir=str(tmp_path),
        agent_id="main",
    )

    assert store.list_cluster_resize_blockers(
        bot_id=1,
        slot_agent_ids=["cluster-slot-1", "cluster-slot-2", "cluster-slot-3"],
        target_size=2,
    ) == []


def test_resize_blockers_include_named_chat_teams(tmp_path: Path) -> None:
    store = ChatStore(tmp_path)
    conversation_id = _create_conversation(store, agent_id="@ses_" + "1" * 32, title="独立 Agent 会话")
    store.update_conversation_team(
        conversation_id,
        {
            "version": 1,
            "assignments": [
                {"agent_id": "cluster-slot-2", "name": "审查", "responsibility": "占用第二槽位", "assignment_revision": 1}
            ],
        },
        expected_revision=0,
    )

    blockers = store.list_cluster_resize_blockers(
        bot_id=1,
        slot_agent_ids=["cluster-slot-1", "cluster-slot-2"],
        target_size=1,
    )

    assert [(item["conversation_id"], item["minimum_size"]) for item in blockers] == [(conversation_id, 2)]
