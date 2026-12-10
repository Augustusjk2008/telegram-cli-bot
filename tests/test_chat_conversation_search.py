from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from aiohttp import web
from aiohttp.streams import EMPTY_PAYLOAD, StreamReader
from aiohttp.test_utils import make_mocked_request

from bot.chat_identity import chat_session_user_id
from bot.manager import MultiBotManager
from bot.models import BotProfile
from bot.web import api_common, server as server_module
from bot.web.auth_store import (
    CAP_CHAT_SEND,
    CAP_VIEW_BOTS,
    CAP_VIEW_BOT_STATUS,
    CAP_VIEW_CHAT_HISTORY,
    CAP_VIEW_CHAT_TRACE,
    WebAccount,
    WebAuthSession,
)
from bot.web.chat_store import ChatStore
from bot.web.routes import chat_routes
from bot.web.server import WebApiServer, error_middleware


def _new_store(tmp_path: Path) -> ChatStore:
    workspace = tmp_path / f"workspace-{uuid.uuid4().hex}"
    workspace.mkdir(parents=True, exist_ok=True)
    return ChatStore(workspace)


def _add_turn(
    store: ChatStore,
    *,
    bot_id: int = 1,
    bot_alias: str = "main",
    user_id: int = 2,
    agent_id: str = "main",
    conversation_id: str | None = None,
    user_text: str,
    assistant_text: str,
    title: str | None = None,
):
    if conversation_id is None and title is not None:
        conversation_id = store.create_conversation(
            bot_id=bot_id,
            bot_alias=bot_alias,
            user_id=user_id,
            agent_id=agent_id,
            cli_type="codex",
            working_dir=str(store.workspace_dir),
            session_epoch=0,
            native_provider="codex",
            title=title,
        )
    handle = store.begin_turn(
        bot_id=bot_id,
        bot_alias=bot_alias,
        user_id=user_id,
        agent_id=agent_id,
        cli_type="codex",
        working_dir=str(store.workspace_dir),
        session_epoch=0,
        user_text=user_text,
        native_provider="codex",
        conversation_id=conversation_id,
    )
    store.complete_turn(handle, content=assistant_text, completion_state="completed")
    return handle


def test_list_conversations_searches_full_messages_translations_and_escapes_wildcards(tmp_path: Path) -> None:
    store = _new_store(tmp_path)
    working_dir = str(store.workspace_dir)

    first = _add_turn(
        store,
        title="日常排查",
        user_text="第一步检查配置",
        assistant_text="中间定位到了 cache_key_100% 命中率异常",
    )
    _add_turn(
        store,
        conversation_id=first.conversation_id,
        user_text="后续收尾",
        assistant_text="已经修复完毕",
    )

    second = _add_turn(
        store,
        title="英文讨论",
        user_text="How does backpressure work?",
        assistant_text="Use bounded queues.",
    )
    with store._connect_for_write() as conn:
        conn.execute(
            "UPDATE messages SET translation_json = ? WHERE id = ?",
            (
                json.dumps(
                    {
                        "status": "completed",
                        "target_language": "zh-Hans",
                        "source_digest": "d1",
                        "text": "使用有界队列实现背压控制。",
                    },
                    ensure_ascii=False,
                ),
                second.assistant_message_id,
            ),
        )

    # Earlier turn content (not in title or last_message_preview) is matched, and % / _ are literal.
    found_mid_turn = store.list_conversations(
        bot_id=1,
        user_id=2,
        agent_id="main",
        working_dir=working_dir,
        query="cache_key_100%",
    )
    assert [item["id"] for item in found_mid_turn] == [first.conversation_id]

    assert store.list_conversations(
        bot_id=1,
        user_id=2,
        agent_id="main",
        working_dir=working_dir,
        query="cacheXkeyX100999",
    ) == []

    # Completed translation text is matched, while JSON metadata keys like zh-Hans are ignored.
    found_trans = store.list_conversations(
        bot_id=1,
        user_id=2,
        agent_id="main",
        working_dir=working_dir,
        query="背压控制",
    )
    assert [item["id"] for item in found_trans] == [second.conversation_id]
    assert store.list_conversations(
        bot_id=1,
        user_id=2,
        agent_id="main",
        working_dir=working_dir,
        query="zh-Hans",
    ) == []


def test_search_conversations_spans_sessions_ranks_and_filters_hidden_artifacts(tmp_path: Path) -> None:
    store = _new_store(tmp_path)
    working_dir = str(store.workspace_dir)

    main_turn = _add_turn(
        store,
        agent_id="main",
        title="Redis 连接池分析",
        user_text="请分析附件\nAttachment path: C:\\Users\\secret_internal_bucket\\capture.png",
        assistant_text="建议调小 idle timeout 并增加重试退避。",
    )
    named_turn_1 = _add_turn(
        store,
        agent_id="@ses_review",
        title="代码评审",
        user_text="第一轮检查 timeout 参数",
        assistant_text="发现一处 timeout 未生效",
    )
    _add_turn(
        store,
        agent_id="@ses_review",
        conversation_id=named_turn_1.conversation_id,
        user_text="第二轮回归 timeout",
        assistant_text="第二处 timeout 也已收敛",
    )
    title_only_conv_id = store.create_conversation(
        bot_id=1,
        bot_alias="main",
        user_id=2,
        agent_id="@ses_arch",
        cli_type="claude",
        working_dir=working_dir,
        session_epoch=0,
        native_provider="claude",
        title="Timeout 专项设计稿",
    )

    # Cluster child conversations must never leak into user Web chat search.
    child_conv_id = store.create_conversation(
        bot_id=1,
        bot_alias="main",
        user_id=2,
        agent_id="cluster-slot-1",
        cli_type="codex",
        working_dir=working_dir,
        session_epoch=0,
        native_provider="codex",
        title="子任务 timeout",
        cluster_parent_conversation_id=main_turn.conversation_id,
    )
    _add_turn(
        store,
        agent_id="cluster-slot-1",
        conversation_id=child_conv_id,
        user_text="timeout child",
        assistant_text="timeout child answer",
    )

    hits = store.search_conversations(
        bot_id=1,
        user_id=2,
        working_dir=working_dir,
        query="timeout",
        agent_ids=["main", "@ses_review", "@ses_arch"],
        max_hits_per_conversation=2,
    )
    conv_ids = {hit["conversation_id"] for hit in hits}
    assert conv_ids == {main_turn.conversation_id, named_turn_1.conversation_id, title_only_conv_id}
    assert child_conv_id not in conv_ids

    review_hits = [hit for hit in hits if hit["conversation_id"] == named_turn_1.conversation_id]
    assert len(review_hits) == 2
    assert all(hit["conversation_match_count"] == 4 for hit in review_hits)

    title_hit = next(hit for hit in hits if hit["conversation_id"] == title_only_conv_id)
    assert title_hit["match_source"] == "title"
    assert title_hit["message_id"] == ""

    # Stripped internal attachment directory path must not produce false-positive hits.
    assert store.search_conversations(
        bot_id=1,
        user_id=2,
        working_dir=working_dir,
        query="secret_internal_bucket",
        agent_ids=["main", "@ses_review", "@ses_arch"],
    ) == []


@pytest.fixture
def route_api(tmp_path, monkeypatch):
    workspace = tmp_path / f"route-workspace-{uuid.uuid4().hex}"
    workspace.mkdir(parents=True, exist_ok=True)
    server = object.__new__(WebApiServer)
    server._chat_stream_tasks = set()
    server.manager = MultiBotManager(
        BotProfile(alias="main", working_dir=str(workspace)),
        str(tmp_path / "bots.json"),
    )
    full_caps = (CAP_VIEW_BOTS, CAP_VIEW_BOT_STATUS, CAP_VIEW_CHAT_HISTORY, CAP_VIEW_CHAT_TRACE, CAP_CHAT_SEND)
    members = {
        name: WebAuthSession(
            token=name,
            account=WebAccount(account_id=name, username=name, role="member", session_user_id=index),
            created_at="",
            capabilities=grants,
        )
        for index, (name, grants) in enumerate(
            (
                ("sender", full_caps),
                ("reader", (CAP_VIEW_BOT_STATUS, CAP_VIEW_CHAT_HISTORY)),
                ("outsider", full_caps),
                ("lister", (CAP_VIEW_BOTS, CAP_VIEW_BOT_STATUS)),
            ),
            start=201,
        )
    }
    monkeypatch.setattr(
        server_module,
        "_WEB_AUTH_STORE",
        SimpleNamespace(get_session=members.get, can_bootstrap_without_auth=lambda: False),
    )
    monkeypatch.setattr(server_module, "_is_loopback_auto_auth_allowed", lambda _: False)
    monkeypatch.setattr(
        server_module,
        "_BOT_PERMISSION_STORE",
        SimpleNamespace(
            can_operate_bot=lambda account, alias: account != "outsider" and alias == "main",
            allowed_bots_for_account=lambda _: {"main"},
            owned_bot_aliases=lambda _: set(),
            bot_owner=lambda _: "",
        ),
    )
    app = web.Application()
    chat_routes.register(app, server)
    return SimpleNamespace(app=app, server=server, workspace=workspace)


async def _dispatch(api, method: str, path: str, *, body=None, token: str = "sender"):
    headers = {"Host": "example.test"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = EMPTY_PAYLOAD
    if body is not None:
        encoded = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(encoded))
        payload = StreamReader(Mock(), limit=65536)
        payload.feed_data(encoded)
        payload.feed_eof()
    request = make_mocked_request(method, path, headers=headers, app=api.app, payload=payload)
    request._match_info = await api.app.router.resolve(request)
    request._match_info.add_app(api.app)
    return await error_middleware(request, request.match_info.handler)


@pytest.mark.asyncio
async def test_conversations_search_route_enforces_auth_and_decorates_named_sessions(route_api):
    for token, expected in (("", 401), ("outsider", 403), ("lister", 403)):
        denied = await _dispatch(route_api, "GET", "/api/bots/main/conversations/search?q=deploy", token=token)
        assert denied.status == expected

    bad_limit = await _dispatch(route_api, "GET", "/api/bots/main/conversations/search?q=deploy&limit=bad")
    assert bad_limit.status == 400

    created_resp = await _dispatch(
        route_api,
        "POST",
        "/api/bots/main/sessions",
        body={"title": "架构评审"},
    )
    assert created_resp.status == 200
    named_session = json.loads(created_resp.text)["data"]
    named_id = named_session["id"]

    bot_id = api_common.resolve_session_bot_id(route_api.server.manager, "main")
    shared_uid = chat_session_user_id(201)
    store = ChatStore(route_api.workspace)
    main_turn = _add_turn(
        store,
        bot_id=bot_id,
        user_id=shared_uid,
        agent_id="main",
        title="部署流水线",
        user_text="如何加速灰度发布？",
        assistant_text="可并行预热镜像缓存（canary-cache）。",
    )
    named_turn = _add_turn(
        store,
        bot_id=bot_id,
        user_id=shared_uid,
        agent_id=f"@{named_id}",
        title="边界审计",
        user_text="检查 canary-cache 权限隔离",
        assistant_text="已确认多租户前缀隔离。",
    )

    resp = await _dispatch(
        route_api,
        "GET",
        "/api/bots/main/conversations/search?q=canary-cache",
        token="reader",
    )
    assert resp.status == 200
    payload = json.loads(resp.text)["data"]
    assert payload["query"] == "canary-cache"
    by_session = {item["session_id"]: item for item in payload["items"]}
    assert set(by_session) == {"main", named_id}
    assert by_session["main"]["session_title"] == "主 Agent"
    assert by_session["main"]["message_id"] == main_turn.assistant_message_id
    assert by_session[named_id]["session_title"] == "架构评审"
    assert by_session[named_id]["message_id"] == named_turn.user_message_id

    scoped_resp = await _dispatch(
        route_api,
        "GET",
        f"/api/bots/main/conversations/search?q=canary-cache&session_id={named_id}",
        token="reader",
    )
    assert scoped_resp.status == 200
    scoped_items = json.loads(scoped_resp.text)["data"]["items"]
    assert [item["session_id"] for item in scoped_items] == [named_id]

    missing_session = await _dispatch(
        route_api,
        "GET",
        "/api/bots/main/conversations/search?q=canary-cache&session_id=ses_nonexistent",
        token="reader",
    )
    assert missing_session.status == 404
