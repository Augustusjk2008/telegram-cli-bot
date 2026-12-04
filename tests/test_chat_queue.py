"""Host-side queue for the next Web chat message (bot/web/chat_queue.py)."""

import asyncio
from types import SimpleNamespace

import pytest
import pytest_asyncio

from bot.chat_identity import chat_session_user_id
from bot.session_store import load_session
from bot.sessions import get_or_create_session, sessions, sessions_lock
from bot.web import chat_queue, server as server_module
from bot.web.api_common import WebApiError
from bot.web.auth_store import CAP_CHAT_SEND, CAP_RUN_UNSAFE_CLI
from bot.web.chat_queue import (
    ChatQueueDispatcher,
    cancel_queued_chat_message,
    enqueue_chat_message,
    notify_bot_chat_slot_released,
    notify_chat_session_released,
    queue_state,
    retry_queued_chat_message,
)
from bot.web.server import WebApiServer

ALICE = {"user_id": 101, "account_id": "alice", "username": "alice", "role": "member", "is_local_admin": False}
BOB = {**ALICE, "user_id": 102, "account_id": "bob", "username": "bob"}
ATTACHMENT = {"id": "a1", "filename": "log.txt", "saved_path": "/w/log.txt", "size": 3}


@pytest.fixture
def session(tmp_path):
    shared = get_or_create_session(
        bot_id=7, bot_alias="main", user_id=chat_session_user_id(), default_working_dir=str(tmp_path),
    )
    shared.active_conversation_id = "conv-1"
    return shared


class FakeHost:
    """Records turns the dispatcher starts; each turn replays the next scripted event list."""

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.started: list[dict] = []
        self.observed: list[dict] = []
        self.denied: WebApiError | None = None
        self.before_events = None

    async def authorize(self, session, entry):
        if self.denied is not None:
            raise self.denied
        return entry["author"]["account_id"]

    async def start_stream(self, session, entry, authorization):
        self.started.append({**entry, "text": chat_queue.compose_queued_message(entry), "by": authorization})
        events = self.scripts.pop(0) if self.scripts else [{"type": "meta", "turn_id": "t"}, {"type": "done", "turn_id": "t"}]
        hook, self.before_events = self.before_events, None

        async def stream():
            if hook is not None:
                hook()
            for event in events:
                yield event
        return stream()

    def observe(self, session, authorization, event):
        self.observed.append(event)


@pytest_asyncio.fixture
async def host():
    fake = FakeHost()
    dispatcher = ChatQueueDispatcher(
        authorize=fake.authorize, start_stream=fake.start_stream, observe=fake.observe, retry_seconds=60,
    )
    previous = chat_queue.install_chat_queue_dispatcher(dispatcher)
    yield fake
    chat_queue.install_chat_queue_dispatcher(previous)
    await dispatcher.close()


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_queued_message_starts_once_the_session_is_released(session, host):
    session.is_processing = True
    enqueue_chat_message(session, text="  next step  ", attachments=[ATTACHMENT], task_mode="plan", author=ALICE)
    await settle()
    assert host.started == []
    assert queue_state(session)["message"]["status"] == "queued"

    session.is_processing = False
    notify_chat_session_released(session)
    await settle()

    assert [(turn["text"], turn["task_mode"], turn["by"]) for turn in host.started] == [
        ("next step\n\nAttachment path: /w/log.txt", "plan", "alice"),
    ]
    assert queue_state(session)["message"] is None
    assert [event["type"] for event in host.observed] == ["meta", "done"]


@pytest.mark.asyncio
async def test_admission_refusal_keeps_the_message_and_merges_later_sends(session, host):
    full = [{"type": "error", "code": "bot_chat_capacity", "message": "full"}]
    host.scripts = [full, full]
    # The same account queues more while the first entry is in flight; that send tries again at once.
    host.before_events = lambda: enqueue_chat_message(session, text="second", author=ALICE)
    enqueue_chat_message(session, text="first", author=ALICE)
    await settle()

    state = queue_state(session)["message"]
    assert (state["text"], state["status"]) == ("first\n\nsecond", "queued")
    assert [turn["text"] for turn in host.started] == ["first", "first\n\nsecond"]

    notify_bot_chat_slot_released("main")
    await settle()
    assert len(host.started) == 3 and host.started[-1]["text"] == "first\n\nsecond"
    assert queue_state(session)["message"] is None


@pytest.mark.asyncio
async def test_message_for_another_conversation_fails_until_retried(session, host):
    session.is_processing = True
    enqueue_chat_message(session, text="for conv-1", author=ALICE)
    session.active_conversation_id = "conv-2"
    session.is_processing = False
    notify_chat_session_released(session)
    await settle()

    failed = queue_state(session)["message"]
    assert (failed["status"], failed["error_code"]) == ("failed", "conversation_changed")
    assert host.started == []
    with pytest.raises(WebApiError) as blocked:
        enqueue_chat_message(session, text="more", author=ALICE)
    assert blocked.value.code == "chat_queue_failed"

    retry_queued_chat_message(session, expected_id=failed["id"])
    await settle()
    assert [(turn["text"], turn["conversation_id"]) for turn in host.started] == [("for conv-1", "conv-2")]


@pytest.mark.asyncio
async def test_message_queued_before_the_first_conversation_follows_it(session, host):
    session.active_conversation_id = None
    session.is_processing = True
    enqueue_chat_message(session, text="follow-up", author=ALICE)
    session.active_conversation_id = "conv-new"
    session.is_processing = False
    notify_chat_session_released(session)
    await settle()
    assert [(turn["text"], turn["conversation_id"]) for turn in host.started] == [("follow-up", "conv-new")]


@pytest.mark.asyncio
async def test_refused_or_revoked_sends_fail_without_retrying(session, host):
    host.denied = WebApiError(403, "chat_queue_forbidden", "revoked")
    enqueue_chat_message(session, text="hello", author=ALICE)
    await settle()
    assert queue_state(session)["message"]["error_code"] == "chat_queue_forbidden"
    assert host.started == []

    host.denied = None
    host.scripts = [[{"type": "error", "code": "chat_cli_unavailable", "message": "missing"}]]
    retry_queued_chat_message(session)
    await settle()
    failed = queue_state(session)["message"]
    assert (failed["status"], failed["error_code"], failed["text"]) == ("failed", "chat_cli_unavailable", "hello")


def test_one_account_owns_the_entry_and_cancel_returns_it(session):
    enqueue_chat_message(session, text="mine", attachments=[ATTACHMENT], author=ALICE)
    with pytest.raises(WebApiError) as occupied:
        enqueue_chat_message(session, text="theirs", author=BOB)
    assert occupied.value.code == "chat_queue_occupied"

    revision = queue_state(session)["revision"]
    removed, state = cancel_queued_chat_message(session, expected_id="cq_other")
    assert removed is None and state["message"]["text"] == "mine"
    removed, state = cancel_queued_chat_message(session, expected_id=state["message"]["id"])
    assert (removed["text"], removed["attachments"], removed["author_name"]) == ("mine", [ATTACHMENT], "alice")
    assert state["message"] is None and state["revision"] > revision


def test_queued_message_is_restored_from_the_session_snapshot(session, tmp_path):
    enqueue_chat_message(session, text="survive a restart", author=ALICE)
    expected = session.queued_chat_message
    uid = chat_session_user_id()
    assert load_session(7, uid)["queued_chat_message"] == expected

    with sessions_lock:
        sessions.clear()
    reloaded = get_or_create_session(bot_id=7, bot_alias="main", user_id=uid, default_working_dir=str(tmp_path))
    assert reloaded is not session
    assert reloaded.queued_chat_message == expected


@pytest.mark.asyncio
async def test_server_reauthorizes_the_author_and_starts_their_turn(session, monkeypatch):
    server = object.__new__(WebApiServer)
    server.manager = SimpleNamespace(main_profile=SimpleNamespace(alias="main"), managed_profiles={})
    capabilities = {"alice": frozenset({CAP_CHAT_SEND}), "bob": frozenset()}
    monkeypatch.setattr(server_module, "_WEB_AUTH_STORE", SimpleNamespace(current_capabilities=capabilities.get))
    monkeypatch.setattr(server_module, "_BOT_PERMISSION_STORE", SimpleNamespace(
        can_operate_bot=lambda account, alias: alias == "main",
    ))
    monkeypatch.setattr(server_module, "ensure_bot_rename_ready", lambda *_: None)
    calls = []

    def fake_stream_chat(manager, alias, user_id, text, **kwargs):
        calls.append((alias, user_id, text, kwargs))
        return "events"

    monkeypatch.setattr(server_module, "stream_chat", fake_stream_chat)

    enqueue_chat_message(session, text="go", task_mode="plan", author=ALICE)
    entry = session.queued_chat_message
    auth = await server._authorize_queued_chat(session, entry)
    assert (auth.account_id, CAP_RUN_UNSAFE_CLI in auth.capabilities) == ("alice", False)
    assert await server._start_queued_chat_stream(session, entry, auth) == "events"
    alias, user_id, text, kwargs = calls[0]
    assert (alias, user_id, text) == ("main", session.user_id, "go")
    assert kwargs["actor"]["account_id"] == "alice"
    assert kwargs["expected_conversation_id"] == "conv-1"
    assert (kwargs["task_mode"], kwargs["allow_unsafe_cli"], kwargs["include_trace"]) == ("plan", False, False)

    with pytest.raises(WebApiError) as revoked:
        await server._authorize_queued_chat(session, {**entry, "author": BOB})
    assert revoked.value.code == "chat_queue_forbidden"
