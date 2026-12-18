"""A named chat leads its own cluster team on the Bot's shared slots."""

import asyncio
from dataclasses import replace

import pytest

from bot.cluster.runtime import AskAgentRequest, ClusterRuntime
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import api_service as api
from bot.web.api_common import WebApiError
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
