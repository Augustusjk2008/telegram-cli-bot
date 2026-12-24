"""`GET /api/activity`: what every busy agent does now, read cheaply and without side effects."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.chat_identity import chat_session_user_id
from bot.cluster.runtime import AskAgentRequest, ClusterRunRequest, ClusterRuntime
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.sessions import create_web_chat_session, get_or_create_session
from bot.web import activity_service, api_service
from bot.web import server as server_module
from bot.web.activity_service import AGENT_TRACE_EVENTS, CHAT_TRACE_EVENTS, small_event
from bot.web.api_common import AuthContext, resolve_session_bot_id
from bot.web.auth_store import CAP_VIEW_BOT_STATUS, CAP_VIEW_BOTS, CAP_VIEW_CHAT_TRACE, MEMBER_CAPABILITIES
from bot.web.chat_store import ChatStore
from bot.web.permission_store import BotPermissionStore
from bot.web.server import WebApiServer


@pytest.fixture
def host(tmp_path, monkeypatch):
    def profile(alias):
        workspace = tmp_path / alias
        workspace.mkdir()
        return BotProfile(alias=alias, cli_type="claude", cli_path="/private/claude", working_dir=str(workspace))

    main = profile("main")
    main.cluster = replace(main.cluster, enabled=True, max_parallel_agents=2)
    manager = MultiBotManager(main, str(tmp_path / "bots.json"))
    manager.main_profile.ensure_cluster_slots()
    manager.managed_profiles["other"] = profile("other")
    runtime = ClusterRuntime()
    monkeypatch.setattr(api_service, "_CLUSTER_RUNTIME", runtime)
    return SimpleNamespace(manager=manager, runtime=runtime)


def _session(host, alias="main", agent_id="main"):
    profile = host.manager.main_profile if alias == "main" else host.manager.managed_profiles[alias]
    bot_id = resolve_session_bot_id(host.manager, alias)
    return get_or_create_session(bot_id, alias, chat_session_user_id(), profile.working_dir, agent_id=agent_id)


def _start(session, events=(), *, parent=""):
    """Put the session in the state of a running turn that has stored `events`."""
    store = ChatStore(session.working_dir)
    owner = dict(
        bot_id=session.bot_id, bot_alias=session.bot_alias, user_id=session.user_id, agent_id=session.storage_scope,
        cli_type="claude", working_dir=session.working_dir, session_epoch=0, native_provider="claude",
    )
    child = {"cluster_parent_conversation_id": parent, "cluster_assignment_revision": 1} if parent else {}
    conversation_id = store.create_conversation(**owner, **child)
    handle = store.begin_turn(**owner, user_text="SECRET PROMPT", conversation_id=conversation_id)
    store.append_trace_events(handle.turn_id, list(events))
    session.active_conversation_id = conversation_id
    session.is_processing = True
    session._execution_id, session._execution_turn_id = "exec_1", handle.turn_id
    return store, handle


def _reads(count, start=0):
    return [
        {"kind": "tool_call", "raw_type": "tool_use", "title": "Read", "tool_name": "Read", "call_id": f"c{index}",
         "summary": f"/src/{index}.py", "payload": {"file_path": f"/src/{index}.py"}}
        for index in range(start, start + count)
    ]


def _read(host, capabilities=MEMBER_CAPABILITIES):
    return activity_service.read_activity(host.manager, lambda _alias: capabilities)["items"]


def _files(event):
    return event["payload"]["file_path"]


def test_idle_bots_are_absent_and_cost_no_database_access(host, monkeypatch):
    session = _session(host)
    _start(session, _reads(1))
    _session(host, "other")
    session.is_processing = False
    opened = []
    monkeypatch.setattr(activity_service.sqlite3, "connect", lambda *args, **_kwargs: opened.append(args))

    assert _read(host) == []
    assert opened == []


def test_running_chats_report_the_tail_of_their_own_turn(host):
    store, handle = _start(_session(host), _reads(CHAT_TRACE_EVENTS + 6))
    store.update_context_usage(handle.turn_id, {"used_tokens": 5})
    profile = host.manager.main_profile
    named = create_web_chat_session(
        resolve_session_bot_id(host.manager, "main"), "main", 1, profile.working_dir, "Review", selected_cli_type="codex",
    )
    _named_store, named_handle = _start(named, _reads(2, start=100))

    (bot,) = _read(host)

    main, review = bot["chats"]
    assert (main["id"], main["title"], main["cli_type"]) == ("main", "主 Agent", "claude")
    assert (review["id"], review["title"], review["cli_type"]) == (named.web_session_id, "Review", "codex")
    assert (main["turn_id"], main["assistant_message_id"]) == (handle.turn_id, handle.assistant_message_id)
    assert main["trace_count"] == CHAT_TRACE_EVENTS + 6
    assert [_files(event) for event in main["trace"]] == [f"/src/{index}.py" for index in range(6, 30)]
    assert [event["ordinal"] for event in main["trace"]] == list(range(7, 31))
    assert main["started_at"] and main["context_usage"]["used_tokens"] == 5
    assert (review["turn_id"], review["trace_count"], review["context_usage"]) == (named_handle.turn_id, 2, None)
    assert [_files(event) for event in review["trace"]] == ["/src/100.py", "/src/101.py"]


def test_only_the_turn_of_the_current_execution_counts(host):
    session = _session(host)
    store, handle = _start(session, _reads(1))
    # Preparing: an older turn that a crash left streaming is not what the agent does now.
    session._execution_turn_id = None
    assert _read(host)[0]["chats"][0]["turn_id"] == ""

    # An endless run keeps its turn while it waits for the next attempt.
    session._execution_turn_id, session.is_processing, session.endless_mode = handle.turn_id, False, True
    store.complete_turn(handle, content="failed", completion_state="error")
    chat = _read(host)[0]["chats"][0]
    assert (chat["turn_id"], chat["trace_count"]) == (handle.turn_id, 1)

    session.is_processing, session.endless_mode = True, False
    assert _read(host)[0]["chats"][0]["trace"] == []


def test_tail_reads_no_event_bodies_and_uses_indexes(host, monkeypatch):
    _start(_session(host), _reads(30))
    connect, plans = sqlite3.connect, []

    def guarded(*args, **kwargs):
        conn = connect(*args, **kwargs)
        assert "mode=ro" in args[0]
        statements = []
        conn.set_trace_callback(statements.append)
        # trace_events.created_at lies behind the body, so even that column must come from an index.
        conn.set_authorizer(lambda action, table, column, *_rest: sqlite3.SQLITE_DENY if (
            action == sqlite3.SQLITE_READ and table == "trace_events" and column in {"summary", "payload_json"}
        ) else sqlite3.SQLITE_OK)
        plans.append((args[0], statements))
        return conn

    monkeypatch.setattr(activity_service.sqlite3, "connect", guarded)
    assert len(_read(host)[0]["chats"][0]["trace"]) == CHAT_TRACE_EVENTS

    ((uri, statements),) = plans
    with closing(connect(uri, uri=True)) as conn:
        details = [
            row[3] for sql in statements if "trace_events" in sql for row in conn.execute("EXPLAIN QUERY PLAN " + sql)
        ]
    assert any("USING COVERING INDEX idx_trace_events_turn_kind_call (turn_id=? AND kind=? AND call_id=? AND ordinal=?)"
               in detail for detail in details)
    assert not any(detail.startswith("SCAN") and "CONSTANT ROW" not in detail or "TEMP B-TREE" in detail
                   for detail in details)


@pytest.mark.parametrize("damage", [
    "DELETE FROM trace_event_previews WHERE event_id IN (SELECT id FROM trace_events WHERE call_id = 'c1')",
    "DROP TABLE trace_event_previews",
])
def test_events_without_a_preview_keep_their_metadata(host, damage):
    store, _handle = _start(_session(host), _reads(2))
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute(damage)

    chat = _read(host)[0]["chats"][0]

    assert chat["trace_count"] == 2
    event = chat["trace"][1]
    assert event["id"] and event["created_at"] and event["content_truncated"]
    assert (event["ordinal"], event["kind"], event["tool_name"], event["call_id"], event["payload"]) == (
        2, "tool_call", "Read", "c1", None)


def test_old_damaged_or_missing_databases_leave_the_trace_empty(host):
    session = _session(host)
    store, _handle = _start(session, _reads(1))

    def chat():
        (entry,) = _read(host)[0]["chats"]
        return entry

    assert chat()["trace"]
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute("ALTER TABLE turns RENAME TO turns_before")
    assert (chat()["turn_id"], chat()["trace"], chat()["trace_count"]) == ("", [], 0)
    store.db_path.write_bytes(b"not a database" * 100)
    assert chat()["trace"] == []
    session.working_dir = session.working_dir + "/gone"
    assert chat()["trace"] == []
    assert not ChatStore(session.working_dir).db_path.exists()


def test_small_events_keep_what_identifies_the_step():
    def event(payload, **extra):
        return {"id": "e", "ordinal": 1, "kind": "tool_call", "raw_type": "tool_use", "title": "", "tool_name": "x",
                "call_id": "c", "summary": "s" * 500, "payload": payload, "created_at": "", **extra}

    command = "python - <<'EOF'\n" + "长" * 1400
    edit = small_event(event({"old_string": "a" * 700, "new_string": "b" * 700, "file_path": "/src/late.py"}))
    run = small_event(event({"command": command}))
    patch = small_event(event({"input": "*** Begin Patch\n*** Update File: a.py\n" + "+x\n" * 400 + "*** Update File: b.py"}))
    changes = small_event(event(
        {"changes": [{"path": "/a.py", "kind": "update", "diff": "d" * 1400}]}, raw_type="file_change",
        summary="/a.py, /b.py, /c.py", payload_chars=9000, content_truncated=True,
    ))
    result = small_event(event({"output": "o" * 1400, "exit_code": 1}, kind="tool_result"))

    assert edit["payload"]["file_path"] == "/src/late.py" and "old_string" in edit["payload"]
    assert command.startswith(run["payload"]["command"]) and len(run["payload"]["command"]) >= 200
    assert "Update File: a.py" in patch["payload"]["input"] and "Update File: b.py" in patch["payload"]["input"]
    assert [change["path"] for change in changes["payload"]["changes"]] == ["/a.py", "/b.py", "/c.py"]
    assert result["payload"]["exit_code"] == 1
    for item in (edit, run, patch, changes, result):
        assert len(json.dumps(item, ensure_ascii=False).encode()) < 2300
        assert item["content_truncated"] and item["payload_chars"] > 1000


def _task(host, run, agent_id, **state):
    task = host.runtime.create_agent_task(run.run_id, AskAgentRequest(
        agent_id=agent_id, message="SECRET PROMPT", model_tier="high", timeout_seconds=60, allow_write=False,
        role_name="Reviewer", assignment_revision=1,
    ))
    for name, value in state.items():
        setattr(task, name, value)
    return task


def test_cluster_tasks_show_their_state_and_the_running_childs_steps(host):
    leader = "ses_" + "a" * 32
    run = host.runtime.ensure_run(ClusterRunRequest(
        bot_alias="main", user_id=chat_session_user_id(), profile=host.manager.main_profile,
        main_conversation_id="conv_parent", parent_session_id=leader,
    ), "clr_1")
    first, second = [agent.id for agent in host.manager.main_profile.normalized_agents()[1:3]]

    def ago(seconds):
        return (datetime.now().astimezone() - timedelta(seconds=seconds)).isoformat()

    _task(host, run, first, status="completed", completed_at=ago(300))
    ended = _task(host, run, first, status="failed", completed_at=ago(10), error="SECRET OUTPUT", output="SECRET OUTPUT")
    running = _task(host, run, first, status="running", started_at=ago(5))
    queued = _task(host, run, second)
    slot = _session(host, agent_id=first)
    _start(slot, _reads(AGENT_TRACE_EVENTS + 3), parent="conv_parent")

    (bot,) = _read(host)

    assert bot["chats"] == []
    agents = {agent["task_id"]: agent for agent in bot["agents"]}
    assert set(agents) == {ended.task_id, running.task_id, queued.task_id}
    assert {agent["chat_id"] for agent in agents.values()} == {leader}
    shown = agents[running.task_id]
    assert (shown["id"], shown["name"], shown["status"], shown["model_tier"], shown["cli_type"]) == (
        first, "Reviewer", "running", "high", "claude")
    assert (shown["trace_count"], len(shown["trace"])) == (AGENT_TRACE_EVENTS + 3, AGENT_TRACE_EVENTS)
    assert _files(shown["trace"][-1]) == f"/src/{AGENT_TRACE_EVENTS + 2}.py"
    assert (agents[ended.task_id]["status"], agents[ended.task_id]["trace"]) == ("failed", [])
    assert agents[queued.task_id]["status"] == "queued"
    assert "SECRET" not in json.dumps(bot) and "/private/" not in json.dumps(bot)
    # Without the status capability the Bot list hides named chats, and so their helpers.
    assert _read(host, {CAP_VIEW_BOTS, CAP_VIEW_CHAT_TRACE}) == []

    # The slot already works for another chat's conversation: its steps are not this task's.
    _start(slot, _reads(1), parent="conv_other")
    assert {agent["trace_count"] for agent in _read(host)[0]["agents"]} == {0}


@pytest.mark.asyncio
async def test_route_follows_bot_access_and_the_trace_capability(host, monkeypatch, tmp_path):
    for alias in ("main", "other"):
        _start(_session(host, alias), _reads(1))
    permissions = BotPermissionStore(tmp_path / "permissions.json")
    permissions.set_allowed_bots("member", ["other"])
    monkeypatch.setattr(server_module, "_BOT_PERMISSION_STORE", permissions)
    monkeypatch.setattr(server_module, "WEB_BASE_PATH", "")
    server = WebApiServer(host.manager, host="127.0.0.1", port=8765, tunnel_service=SimpleNamespace(
        should_autostart=lambda: False, snapshot=dict, stop=_nothing))
    auth = AuthContext(user_id=1, token_used=True, account_id="member", allowed_bot_aliases={"other"})
    monkeypatch.setattr(server, "_with_auth", _always(lambda: auth))

    async with TestClient(TestServer(server._build_app())) as client:
        response = await client.get("/api/activity")
        body = await response.json()
        (bot,) = body["data"]["items"]
        assert response.headers["Cache-Control"] == "no-store"
        assert datetime.fromisoformat(body["data"]["now"]).tzinfo
        assert bot["alias"] == "other" and len(bot["chats"][0]["trace"]) == 1

        auth = auth.with_capabilities({CAP_VIEW_BOTS, CAP_VIEW_BOT_STATUS})
        (bot,) = (await (await client.get("/api/activity")).json())["data"]["items"]
        chat = bot["chats"][0]
        assert chat["turn_id"] and (chat["trace"], chat["trace_count"], chat["context_usage"]) == ([], 0, None)

        auth = replace(auth, is_local_admin=True)
        items = (await (await client.get("/api/activity")).json())["data"]["items"]
        assert [item["alias"] for item in items] == ["main", "other"]

        auth = auth.with_capabilities({CAP_VIEW_BOT_STATUS})
        assert (await client.get("/api/activity")).status == 403


async def _nothing():
    return {}


def _always(value):
    async def call(*_args, **_kwargs):
        return value()
    return call
