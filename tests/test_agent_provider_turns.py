"""Chat turns at a linked service: failures that name a way out, clean books, Codex chats that move."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.agent_providers import handover, turns
from bot.agent_providers.handover import history_items, start_thread
from bot.agent_providers.health import get_provider_health
from bot.agent_providers.launch import resolve_launch
from bot.agent_providers.store import ProviderError
from bot.codex_server.client import CodexServerError
from bot.web import api_service
from bot.web.chat_targets import create_chat_session, resolve_named_chat_target
from bot.web.cli_error_stats import classify_cli_error
from tests.test_agent_providers import GATE, KEY, host, seed, service  # noqa: F401
from tests.test_cli_streaming import _DeepSeekProcess


@pytest.fixture
def cli(host, monkeypatch):  # noqa: F811
    """Runs a chat turn whose CLI prints the given events."""
    state = SimpleNamespace(commands=[], quota=AsyncMock(return_value=None))
    monkeypatch.setattr(api_service, "resolve_cli_executable", lambda command, _cwd=None: f"/fake/{command}")
    monkeypatch.setattr(api_service, "_start_claude_rate_limit_capture", state.quota)
    monkeypatch.setattr(api_service, "_start_codex_rate_limit_capture", state.quota)
    monkeypatch.setattr(api_service, "resolve_cli_context_usage", lambda *_args, **_kwargs: None)
    host.manager.main_profile.chat_translation_enabled = False

    async def turn(text, events, *, returncode=0, target=None, stderr=""):
        process = _DeepSeekProcess(events, returncode=returncode, stderr=stderr)

        def popen(command, **_kwargs):
            state.commands.append(command)
            return process

        monkeypatch.setattr(api_service.subprocess, "Popen", popen)
        stream = api_service.stream_chat(host.manager, "main", 1, text, target=target)
        last = [event async for event in stream][-1]
        return last["message"] if last["type"] == "done" else last

    state.turn = turn
    return state


def _claude_result(text, *, failed=False):
    return [
        {"type": "system", "subtype": "init", "session_id": "one"},
        {"type": "result", "result": text, "is_error": failed, "session_id": "one", "total_cost_usd": 0.4,
         "usage": {"input_tokens": 100, "output_tokens": 20}},
    ]


@pytest.mark.asyncio
async def test_a_failed_turn_names_its_service_and_leaves_the_accounts_books_alone(host, service, cli):  # noqa: F811
    await service.create({**GATE, "agents": ["claude"]})
    done = await cli.turn("hello", _claude_result("done"))
    assert done["meta"]["context_usage"]["estimated_cost"]
    assert cli.quota.await_count == 1

    await host.manager.update_provider_selection("main", "claude", provider="gate")
    failed = await cli.turn("hello", _claude_result("API Error: 402 Insufficient Balance", failed=True), returncode=1)

    assert failed["meta"]["completion_state"] == "error"
    assert failed["meta"]["failure"] == {"kind": "balance", "provider": "gate"}
    history = api_service.get_history(host.manager, "main", 1)["items"]
    assert history[-1]["meta"]["failure"] == failed["meta"]["failure"]
    assert get_provider_health().get("claude", "gate")["state"] == "balance"
    assert get_provider_health().get("claude", "official")["state"] == "ok"
    assert KEY not in str(cli.commands)
    assert classify_cli_error("cli_balance@gate") == "balance"

    worked = await cli.turn("again", _claude_result("done"))
    assert "failure" not in worked["meta"]
    assert get_provider_health().get("claude", "gate")["state"] == "ok"
    # The service has prices of its own, and the turn spent nothing of the account.
    assert "estimated_cost" not in (worked["meta"].get("context_usage") or {})
    assert cli.quota.await_count == 1


@pytest.mark.asyncio
async def test_a_named_chat_shows_the_notice_but_no_diagnostics(host, service, cli):  # noqa: F811
    await service.create({**GATE, "agents": ["claude"]})
    item = create_chat_session(host.manager, "main", 1, "Named", cli_type="claude")
    target = resolve_named_chat_target(host.manager, "main", 1, item["id"])
    notice = "You've hit your 5-hour limit · resets 11pm (UTC)"
    events = _claude_result(notice, failed=True)

    failed = await cli.turn("hello", ["warning: /home/me/private.json", *events], returncode=1, target=target)

    failure = failed["meta"]["failure"]
    assert (failure["kind"], failure["provider"]) == ("usage_limit", "official") and failure["resets_at"]
    assert notice in failed["content"] and "private" not in str(failed)


@pytest.mark.asyncio
async def test_an_answer_that_quotes_such_an_error_blames_no_service(host, service, cli):  # noqa: F811
    answer = [
        {"type": "system", "subtype": "init", "session_id": "one"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "The server says 401 Unauthorized."}]}},
    ]
    failed = await cli.turn("Why does my request fail?", answer, returncode=1)
    assert failed["meta"]["completion_state"] == "error" and "failure" not in failed["meta"]
    assert get_provider_health().get("claude", "official") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("cli_type", "events", "returncode", "stderr", "kind"), [
    # Other programs write next to the CLI: an MCP server, a compiler.
    ("deepseek", [{"type": "session", "sessionId": "one"}], -9, "mcp server github: missing api key", None),
    ("codex", [{"type": "thread.started", "thread_id": "one"}, "mcp server github: 401 unauthorized"], 1, "", None),
    # Without a session the CLI's own complaint is all there is, unless something else ended it.
    ("claude", ["Invalid API key · Please run /login"], 1, "", "auth"),
    ("deepseek", [], 137, "mcp server github: missing api key", None),
])
async def test_only_what_the_cli_itself_reports_blames_the_service(
    host, service, cli, monkeypatch, cli_type, events, returncode, stderr, kind,  # noqa: F811
):
    host.manager.main_profile.cli_type, host.manager.main_profile.cli_path = cli_type, cli_type
    failed = await cli.turn("hello", events, returncode=returncode, stderr=stderr)
    assert failed["meta"]["completion_state"] == "error"
    assert (failed["meta"].get("failure") or {}).get("kind") == kind


@pytest.mark.asyncio
async def test_a_turn_does_not_start_when_its_service_is_gone(host, service, cli):  # noqa: F811
    host.params.claude["provider"] = "gone"
    refused = await cli.turn("hello", _claude_result("done"))
    assert (refused["type"], refused["code"]) == ("error", "provider_unavailable")
    assert cli.commands == []


_OWN_ENTRY = {"providers": {"gate": {
    "package": "@opencode/ai/providers/openai-compatible", "settings": {"baseURL": "https://gate.example/v1"},
    "models": {"old": {}, "gate/own": {}},
}}}


@pytest.fixture
def open_chat(host, cli, monkeypatch):  # noqa: F811
    """An OpenCode chat: the model that OpenCode keeps for it, and the one that the next launch names."""
    state = SimpleNamespace(kept=None, usual=("mine", "first"), asked=[])
    monkeypatch.setattr(turns, "opencode_chat_model", lambda _cli, session, _folder: state.asked.append(session) or state.kept)
    monkeypatch.setattr(turns, "opencode_default_model", lambda *_args: state.usual)
    monkeypatch.setattr(turns, "discover_opencode_catalog", lambda *_args: {
        "providers": [{"id": "gate", "default_model": "glm-5.4"}, {"id": "mine", "default_model": "first"}],
    })
    monkeypatch.setattr("bot.opencode_cli.require_opencode_v2_executable", lambda _cli: None)
    turns._default_after_removal.cache_clear()
    host.opencode_keys = {"own": "登出"}
    host.manager.main_profile.cli_type = host.manager.main_profile.cli_path = "opencode"

    async def model():
        await cli.turn("hello", [{"type": "text", "sessionID": "ses_1", "part": {"id": "one", "type": "text", "text": "ok"}}])
        command = cli.commands[-1]
        return command[command.index("--model") + 1] if "--model" in command else None

    state.model = model
    return state


@pytest.mark.asyncio
@pytest.mark.parametrize(("settings", "kept", "usual", "named", "questions"), [
    # For a moment OpenCode's own service still offers what has just gone.
    ({}, ("gate", "glm-5.4"), ("gate", "glm-5.4"), "mine/first", 1),
    ({"model": "mine/usual"}, ("gate", "glm-5.4"), ("", ""), "mine/usual", 1),
    (_OWN_ENTRY, ("gate", "glm-5.4"), ("gate", "old"), "gate/old", 1),
    # The user's own model works on.
    (_OWN_ENTRY, ("gate", "old"), ("mine", "first"), None, 1),
    (_OWN_ENTRY, ("gate", "gate/gate/own"), ("mine", "first"), None, 1),
    ({}, ("mine", "other"), ("mine", "first"), None, 1),
    ({}, None, ("mine", "first"), None, 2),
])
async def test_an_open_opencode_chat_follows_the_default_after_its_service_was_removed(
    host, service, open_chat, settings, kept, usual, named, questions,  # noqa: F811
):
    """OpenCode keeps asking for the model that a chat was started with and has no way to forget it."""
    open_chat.kept, open_chat.usual = kept, usual
    seed(host.home, {".config/opencode/opencode.json": json.dumps(settings)})
    await service.create({**GATE, "agents": ["opencode"]})
    await host.manager.update_opencode_selection("main", "gate", "glm-5.4", None)
    assert [await open_chat.model(), await open_chat.model()] == ["gate/glm-5.4"] * 2 and not open_chat.asked

    await service.delete("gate")
    assert [await open_chat.model(), await open_chat.model()] == [named] * 2
    assert open_chat.asked == ["ses_1"] * questions
    # The Bot itself still follows the default, and what the user chooses comes first.
    assert host.params.opencode["model"] is None
    host.params.opencode.update(provider="mine", model="chosen")
    assert await open_chat.model() == "mine/chosen" and len(open_chat.asked) == questions


@pytest.mark.asyncio
async def test_an_open_opencode_chat_moves_only_while_its_model_is_gone(host, service, open_chat):  # noqa: F811
    open_chat.kept = ("gate", "kimi-k3")
    # Opens the chat; nothing has gone yet, so nobody asks OpenCode.
    await service.create({**GATE, "agents": ["opencode"]})
    assert [await open_chat.model(), await open_chat.model()] == [None] * 2 and not open_chat.asked
    # First only the model goes, then the whole service.
    for go, come_back in (
        (service.update("gate", {"models": GATE["models"][:1]}), service.update("gate", {"models": GATE["models"]})),
        (service.delete("gate"), service.create({**GATE, "agents": ["opencode"]})),
    ):
        await go
        assert await open_chat.model() == "mine/first"
        await come_back
        assert await open_chat.model() is None
    # The launch names a default that the configuration knows, without a question.
    seed(host.home, {".config/opencode/opencode.json": '{"model": "mine/usual"}'})
    await service.update("gate", {"name": "Another name"})
    questions = len(open_chat.asked)
    assert await open_chat.model() == "mine/usual" and len(open_chat.asked) == questions
    # OpenCode has every model of a service that it knows itself, as long as somebody set it up.
    open_chat.kept = ("openrouter", "vendor/one")
    for own, named in (('{"providers": {"openrouter": {"settings": {"apiKey": "my-own-key-000"}}}}', None), ("{}", "mine/first")):
        seed(host.home, {".config/opencode/opencode.json": own})
        await service.create({"preset": "openrouter", "key": KEY, "models": ["vendor/one"], "agents": ["opencode"]})
        await service.delete("openrouter")
        assert await open_chat.model() == named


def _codex_events(thread, text, *steps):
    return [
        {"type": "thread.started", "thread_id": thread},
        *({"type": "item.completed", "item": {
            "id": step, "type": "command_execution", "command": step, "aggregated_output": f"output of {step}",
            "exit_code": 0, "status": "completed",
        }} for step in steps),
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {"type": "turn.completed"},
    ]


@pytest.mark.asyncio
async def test_a_codex_chat_moves_to_another_service_with_its_messages(host, service, cli, monkeypatch):  # noqa: F811
    host.manager.main_profile.cli_type, host.manager.main_profile.cli_path = "codex", "codex"
    monkeypatch.setattr(handover, "thread_route", lambda thread, _home=None: {"first": "openai", "moved": "gate"}[thread])
    started = []

    async def start(**settings):
        started.append(settings)
        return "moved"

    monkeypatch.setattr(turns, "start_thread", start)
    await service.create({**GATE, "agents": ["codex"]})
    await cli.turn("Remember BANANA", _codex_events("first", "Noted.", "ls -la"))
    limit = {"type": "error", "message": "You've hit your usage limit. Try again later."}
    failed = await cli.turn("What was the word?", [{"type": "thread.started", "thread_id": "first"}, limit], returncode=1)
    assert failed["meta"]["failure"] == {"kind": "usage_limit", "provider": "official"}
    assert started == []

    await host.manager.update_provider_selection("main", "codex", provider="gate")
    await cli.turn("继续", _codex_events("moved", "BANANA"))
    await cli.turn("Thanks", _codex_events("moved", "Welcome."))

    (move,) = started
    assert (move["launch"].provider_id, move["launch"].model) == ("gate", "glm-5.4")
    texts = [(item["role"], item["content"][0]["text"]) for item in move["items"]]
    # Neither the notice that ended the last turn nor the message that is about to be sent.
    assert texts[:3] == [("user", "Remember BANANA"), ("assistant", "Noted."), ("user", "What was the word?")]
    assert len(texts) == 4 and "ls -la" in texts[3][1] and "output of ls -la" in texts[3][1]
    for command in cli.commands[-2:]:
        assert "moved" in command and 'model_provider="gate"' in command


@pytest.mark.asyncio
async def test_the_note_of_earlier_steps_repeats_no_answer_and_no_retries(monkeypatch):
    steps = [
        {"kind": "commentary", "summary": "Looking at the folder."},
        {"kind": "commentary", "raw_type": "retry", "summary": "Reconnecting... 1/5"},
        {"kind": "tool_call", "tool_name": "Bash", "summary": "ls -la"},
        {"kind": "commentary", "raw_type": "message", "summary": "It is empty."},
    ]
    reader = SimpleNamespace(
        list_conversation_texts=lambda _id, *, skip_turn_id: [
            {"id": "1", "role": "user", "content": "What is here?"}, {"id": "2", "role": "assistant", "content": "It is empty."},
        ],
        get_message_trace=lambda _id, *, compact: {"trace": steps},
    )
    start = AsyncMock(return_value="moved")
    monkeypatch.setattr(turns, "must_move", lambda *_arguments: True)
    monkeypatch.setattr(turns, "start_thread", start)
    await turns.move_codex_thread(
        reader, None, thread_id="first", conversation_id="one", skip_turn_id="", executable="codex", env={}, cwd="", agent_label="",
    )
    texts = [item["content"][0]["text"] for item in start.await_args.kwargs["items"]]
    assert texts[:2] == ["What is here?", "It is empty."]
    assert "Looking at the folder.\n[Bash] ls -la\n</earlier_steps>" in texts[2]


def test_a_long_conversation_keeps_its_goal_and_its_latest_messages():
    messages = [
        {"role": "assistant" if index % 2 else "user", "content": f"{index} {'x' * 4000}", "completion_state": "completed"}
        for index in range(40)
    ]
    steps = [[{"kind": "tool_call", "tool_name": "Bash", "summary": f"step {index} {'y' * 900}"} for index in range(60)]]

    texts = [item["content"][0]["text"] for item in history_items(messages, steps, 100_000)]

    assert texts[0].startswith("0 ") and "earlier messages omitted" in texts[1] and texts[-2].startswith("39 ")
    assert "step 59" in texts[-1] and "step 0 " not in texts[-1]
    # Room stays for the agent's instructions, the files it reads and its answer.
    assert sum(map(len, texts)) < 100_000 * 2 * 0.36
    assert history_items([], [], None) == []


def test_what_an_interrupted_turn_had_said_moves_along():
    notice = "You've hit your usage limit. Try again later."
    failed = {"role": "assistant", "error_code": "cli_usage_limit@official", "error_message": notice}
    messages = [
        {"role": "user", "content": "Sort the files"},
        {**failed, "content": f"命令退出码 1\n{notice}\n\nHalf of them are sorted."},
        {"role": "user", "content": "Go on"},
        {**failed, "content": f"命令退出码 1\n{notice}"},
    ]
    texts = [item["content"][0]["text"] for item in history_items(messages, [], None)]
    assert texts == ["Sort the files", "Half of them are sorted.", "Go on"]


@pytest.mark.asyncio
async def test_the_new_thread_starts_at_the_service_and_a_refusal_is_explained(host, service, monkeypatch, tmp_path):  # noqa: F811
    await service.create({**GATE, "agents": ["codex"]})
    requests, answers = [], {"thread/start": {"thread": {"id": "moved"}}, "thread/inject_items": {}}

    async def request(method, params):
        requests.append((method, params))
        if isinstance(answers[method], Exception):
            raise answers[method]
        return answers[method]

    client = SimpleNamespace(request=request, close=AsyncMock())
    start = AsyncMock(return_value=client)
    monkeypatch.setattr(handover, "CodexServerClient", SimpleNamespace(start=start))
    move = dict(
        executable="codex", env={}, cwd=str(tmp_path), launch=resolve_launch("codex", {"provider": "gate"}),
        items=history_items([{"role": "user", "content": "hello"}], [], None),
    )

    assert await start_thread(**move) == "moved"
    assert 'model_provider="gate"' in start.await_args.args[0]
    assert requests[0] == ("thread/start", {"cwd": str(tmp_path), "modelProvider": "gate", "model": "glm-5.4"})
    assert requests[1][1]["threadId"] == "moved" and len(requests[1][1]["items"]) == 1

    refusal = CodexServerError("app-server 请求失败")
    refusal.server_message = "unknown provider"
    answers["thread/start"] = refusal
    with pytest.raises(ProviderError, match="无法让 Gate 接着这个对话：unknown provider"):
        await start_thread(**move)
    assert client.close.await_count == 2
