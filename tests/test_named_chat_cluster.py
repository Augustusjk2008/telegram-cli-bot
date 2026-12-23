"""A named chat leads its own cluster team on the Bot's shared slots."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.cluster.config import normalize_bot_cluster_config
from bot.cluster.runtime import AskAgentRequest, ClusterRuntime
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.sessions import create_web_chat_session
from bot.web import api_service as api
from bot.web.api_common import WebApiError, resolve_session_bot_id
from bot.web.chat_targets import create_chat_session, resolve_named_chat_target


@pytest.fixture
def cluster_bot(tmp_path, monkeypatch):
    profile = BotProfile(alias="main", cli_type="codex", cli_path="codex", working_dir=str(tmp_path),
                         chat_translation_enabled=False)
    profile.cluster = replace(profile.cluster, enabled=True, max_parallel_agents=2)
    manager = MultiBotManager(profile, str(tmp_path / "bots.json"))
    manager.main_profile.ensure_cluster_slots()
    runtime = ClusterRuntime()
    monkeypatch.setattr(api, "_CLUSTER_RUNTIME", runtime)
    api._CLUSTER_RUN_CONTROLS.clear()
    yield manager, runtime
    api._CLUSTER_RUN_CONTROLS.clear()


@pytest.mark.asyncio
async def test_named_chat_leads_its_own_run_until_it_is_deleted(cluster_bot, monkeypatch):
    manager, runtime = cluster_bot
    item = create_chat_session(manager, "main", 1, "Review")
    target = resolve_named_chat_target(manager, "main", 1, item["id"])
    named = target.session
    turns = []

    async def fake_cli_chat(_manager, _alias, _user_id, text, **kwargs):
        turns.append(kwargs)
        return {"output": text, "returncode": 0}

    monkeypatch.setattr(api, "run_cli_chat", fake_cli_chat)
    await api.run_chat(manager, "main", 1, "plan", target=target, allow_cluster_tier_edit=True)

    run = runtime.get_run(turns[0]["cluster_run_id"])
    assert turns[0]["target"] is target
    assert (run.parent_session_id, run.main_conversation_id) == (named.web_session_id, named.active_conversation_id)
    assert runtime.tier_editor(run.run_id)
    default = api.get_chat_session_for_alias(manager, "main", 1, "main")[2]
    assert default.active_conversation_id is None
    assert api._find_active_cluster_run_for_session("main", 1, default) is None
    assert api._active_main_conversation_for_cluster_run(manager, run) == named.active_conversation_id
    overview = api.get_overview(manager, "main", 1, target=target)
    assert overview["active_cluster_run"]["run_id"] == run.run_id
    assert overview["bot"]["cluster"]["enabled"] is True
    assert [agent["id"] for agent in overview["agents"]] == ["main"]

    slot = manager.main_profile.normalized_agents()[1].id
    slot_session = api.get_chat_session_for_alias(manager, "main", 1, slot)[2]
    child = runtime.create_agent_task(
        run.run_id,
        AskAgentRequest(
            agent_id=slot, message="review", model_tier="medium", timeout_seconds=60, allow_write=False,
            role_name="Reviewer", responsibility="review", assignment_revision=1,
        ),
        execution_profile=manager.main_profile,
        parent_conversation_id=run.main_conversation_id,
    )
    finish = asyncio.Event()
    wakeups = []

    async def fake_stream(*_args, **_kwargs):
        await finish.wait()
        yield {"type": "done", "output": "looks good", "returncode": 0}

    async def fake_run_chat(*_args, **kwargs):
        wakeups.append(kwargs)
        return {}

    monkeypatch.setattr(api, "_stream_cli_chat", fake_stream)
    monkeypatch.setattr(api, "run_chat", fake_run_chat)
    worker = asyncio.create_task(api._run_cluster_agent_task(manager, run.run_id, child.task_id))
    for _ in range(100):
        if slot_session.active_conversation_id:
            break
        await asyncio.sleep(0)
    child_conversation_id = slot_session.active_conversation_id
    assert child.status == "running" and child_conversation_id
    with pytest.raises(WebApiError) as busy:
        api.delete_named_chat_session(manager, "main", 1, item["id"])
    assert busy.value.code == "chat_session_busy"

    finish.set()
    await worker
    await run.parent_wakeup_task
    assert child.status == "completed"
    # The shared slot no longer shows the named chat's work once its task ends.
    assert slot_session.active_conversation_id is None
    assert wakeups[0]["target"].session is named
    assert wakeups[0]["expected_conversation_id"] == run.main_conversation_id

    assert api.delete_named_chat_session(manager, "main", 1, item["id"])["id"] == item["id"]
    assert run.status == "completed"
    assert api._get_chat_store(slot_session).get_conversation(child_conversation_id)["status"] == "inactive"


@pytest.mark.asyncio
async def test_tier_without_a_cli_runs_the_cli_of_the_chat_that_delegates(cluster_bot, monkeypatch, tmp_path):
    manager, runtime = cluster_bot
    bot = manager.main_profile
    bot.cli_path = str(tmp_path / "bot-codex")
    # The default chat's approval bypass also decides a named chat that pins another CLI.
    bot.cli_params.codex.update(model="codex-model", yolo=True)
    bot.cli_params.claude.update(model="claude-model", yolo=False)
    bot.cluster = normalize_bot_cluster_config({**bot.cluster.to_dict(), "tier_configs": {
        "low": {"reasoning_effort": "medium"},
        # Path and model were chosen for the Bot CLI; another CLI keeps only the effort.
        "medium": {"cli_path": str(tmp_path / "tier-codex"), "model": "codex-strong", "reasoning_effort": "xhigh"},
        "high": {"cli_type": "codex"},
    }})
    pinned = str(tmp_path / "pinned-claude")
    session = create_web_chat_session(resolve_session_bot_id(manager, "main"), "main", 1, bot.working_dir, "Review",
                                      selected_cli_type="claude", selected_cli_path=pinned)
    target = resolve_named_chat_target(manager, "main", 1, session.web_session_id)
    turns = []

    async def fake_cli_chat(_manager, _alias, _user_id, text, **kwargs):
        turns.append(kwargs)
        return {"output": text, "returncode": 0}

    monkeypatch.setattr(api, "run_cli_chat", fake_cli_chat)
    monkeypatch.setattr(api, "_run_cluster_agent_task", AsyncMock())
    await api.run_chat(manager, "main", 1, "plan", target=target, allow_cluster_tier_edit=True)
    team = (await api.handle_cluster_mcp_tool(manager, turns[0]["cluster_run_id"], "configure_team", {
        "mode": "extend", "roles": [{"name": "Reviewer", "responsibility": "Review"}],
    }))["data"]
    run_id, slot = team["run_id"], team["assignments"][0]["agent_id"]
    editor = runtime.tier_editor(run_id)

    async def call(name, **payload):
        return (await api.handle_cluster_mcp_tool(manager, run_id, name, payload, tier_editor=editor))["data"]

    tiers = (await call("get_agent_tiers"))["tiers"]
    assert tiers["low"]["configured"]["cli_type"] == ""
    assert tiers["low"]["effective"] == {"cli_type": "claude", "provider": "", "model": "claude-model",
                                         "reasoning_effort": "medium"}
    executions = {}
    for tier in ("low", "medium", "high"):
        queued = await call("ask_agent", agent_id=slot, message="review", model_tier=tier,
                            expected_revision=tiers[tier]["revision"])
        executions[tier] = runtime.get_run(run_id).tasks[queued["task_id"]].execution
    low, medium, high = executions.values()
    assert (low.cli_type, low.cli_path, low.reasoning_effort) == ("claude", pinned, "medium")
    assert low.params_config.claude["yolo"] is True
    assert (medium.cli_type, medium.cli_path, medium.model, medium.reasoning_effort) == (
        "claude", pinned, "claude-model", "xhigh",
    )
    assert (high.cli_type, high.cli_path, high.model) == ("codex", bot.cli_path, "codex-model")

    # Bot-wide tiers stay shared: an inherited override saved here would also reach the default chat's Codex.
    named = target.session
    named.is_processing, named._execution_id = True, "named-turn"
    with pytest.raises(WebApiError) as ambiguous:
        await call("update_agent_tier", model_tier="low", reasoning_effort="high",
                   expected_revision=tiers["low"]["revision"])
    assert ambiguous.value.code == "cluster_tier_invalid"
    assert bot.cluster.tier_configs["low"].reasoning_effort == "medium"



def _record_turn(profile, session, question, answer):
    history = api._get_chat_history_service(session)
    handle = history.start_turn(profile=profile, session=session, user_text=question, native_provider="codex")
    history.complete_turn(handle, content=answer, completion_state="completed")


@pytest.mark.asyncio
async def test_named_chat_views_its_own_child_conversation_on_a_shared_slot(cluster_bot, monkeypatch):
    manager, runtime = cluster_bot
    bot = manager.main_profile
    item = create_chat_session(manager, "main", 1, "Review")
    turns = []

    async def fake_cli_chat(_manager, _alias, _user_id, text, **kwargs):
        turns.append(kwargs)
        return {"output": text, "returncode": 0}

    monkeypatch.setattr(api, "run_cli_chat", fake_cli_chat)
    await api.run_chat(manager, "main", 1, "plan", target=resolve_named_chat_target(manager, "main", 1, item["id"]))
    team = (await api.handle_cluster_mcp_tool(manager, turns[0]["cluster_run_id"], "configure_team", {
        "mode": "extend", "roles": [{"name": "Reviewer", "responsibility": "Review"}],
    }))["data"]
    run, [assignment] = runtime.get_run(team["run_id"]), team["assignments"]
    slot = assignment["agent_id"]
    slot_session = api.get_chat_session_for_alias(manager, "main", 1, slot)[2]

    def view():
        return api.resolve_cluster_child_view(manager, "main", 1, item["id"], slot)

    # Nothing ran for this chat on the slot yet, so its view stays empty however the slot is used.
    _store, earlier = api._create_agent_conversation(bot, slot_session)
    _record_turn(bot, slot_session, "unrelated", "slot history")
    assert api.get_history(manager, "main", 1, agent_id=slot, target=view())["items"] == []

    named_child = api._ensure_cluster_child_conversation(manager, run, SimpleNamespace(
        agent_id=slot, assignment_revision=assignment["assignment_revision"], model_tier="high",
    ))
    _record_turn(bot, slot_session, "review it", "named result")
    api._release_cluster_slot_binding(manager, run, slot, named_child)
    # The slot then runs work of another chat in another conversation.
    _store, other = api._create_agent_conversation(bot, slot_session)
    slot_session.is_processing = True

    history = api.get_history(manager, "main", 1, agent_id=slot, target=view())
    assert [message["content"] for message in history["items"]] == ["review it", "named result"]
    overview = api.get_overview(manager, "main", 1, agent_id=slot, target=view())
    assert overview["session"]["is_processing"] is False and overview["session"]["active_conversation_id"] == named_child
    assert [(agent["id"], agent["active_conversation_id"]) for agent in overview["agents"]] == [(slot, named_child)]
    assert "cli_path" not in overview["session"] and "cli_path" not in overview["bot"]
    listed = api.list_conversations(manager, "main", 1, agent_id=slot, target=view())["items"]
    assert [(row["id"], row["active"]) for row in listed] == [(named_child, True)]
    # Reading never moves the shared slot or saves the view over it.
    assert (slot_session.active_conversation_id, slot_session.is_processing) == (other, True)
    assert earlier != named_child

    # While the slot runs this chat's conversation, the view shows that run.
    slot_session.active_conversation_id = named_child
    assert api.get_overview(manager, "main", 1, agent_id=slot, target=view())["session"]["is_processing"] is True

    # A host restart forgets the tasks, but the team still tells what its roles ran on.
    monkeypatch.setattr(api, "_CLUSTER_RUNTIME", ClusterRuntime())
    await api.run_chat(manager, "main", 1, "next", target=resolve_named_chat_target(manager, "main", 1, item["id"]))
    target = resolve_named_chat_target(manager, "main", 1, item["id"])
    [conversation] = api.list_conversations(manager, "main", 1, target=target)["items"]
    active_run = api.get_overview(manager, "main", 1, target=target)["active_cluster_run"]
    assert active_run["tasks"]["tasks"] == []
    for team in (conversation["cluster_team"], active_run["team"]):
        assert [(role["last_model_tier"], role["last_cli_type"]) for role in team["assignments"]] == [("high", "codex")]
