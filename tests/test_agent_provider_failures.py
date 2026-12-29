"""Why a turn failed when the service is the reason, read from what the real CLIs print."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bot.agent_providers.catalog import OFFICIAL
from bot.agent_providers.failures import CliFailure, classify_failure, error_text, failure_of_turn, parse_reset_time
from bot.agent_providers.health import ProviderHealth
from bot.agent_providers.store import ProviderStore


NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(("text", "kind", "resets_at"), [
    # Claude Code
    ("You've hit your 5-hour limit · resets 8:50am (Europe/Berlin)", "usage_limit", "2026-12-10T07:50"),
    ("You've hit your weekly limit · resets Dec 11, 6pm (Europe/Berlin)", "usage_limit", "2026-12-11T17:00"),
    ("You've reached your Fable limit. Switch to another model, or manage usage credits at https://x", "usage_limit", None),
    ("API Error: 402 Insufficient Balance", "balance", None),
    ("API Error: 403 用户额度不足, 剩余额度: 0", "balance", None),
    ("Not logged in · Please run /login", "auth", None),
    ("API Error: 401 invalid token", "auth", None),
    ('Failed to authenticate. API Error: 401 {"error":{"message":"invalid token","type":"new_api_error"}}', "auth", None),
    ("There's an issue with the selected model (glm-5.4). It may not exist or you may not have access to it.", "model", None),
    # Codex
    ("You've hit your usage limit. Try again at Dec 20th, 2026 8:02 PM (UTC).", "usage_limit", "2026-12-20T20:02"),
    ("unexpected status 402 Payment Required: Insufficient Balance, url: http://127.0.0.1/v1/responses", "balance", None),
    ("unexpected status 401 Unauthorized: invalid token, url: http://127.0.0.1/v1/responses", "auth", None),
    ("unexpected status 404 Not Found: The model `gpt-9` does not exist or you do not have access to it.", "model", None),
    ("Missing environment variable: `OPENAI_API_KEY`.", "auth", None),
    ("Selected model is at capacity. Please try a different model.", "busy", None),
    ("We’re currently experiencing high demand, which may cause temporary errors.", "busy", None),
    # OpenCode
    ("usage limit reached (weekly, resets in 2d 3h). To keep going now, an owner or admin can turn on", "usage_limit", "2026-12-11T15:00"),
    ("Model unavailable: gate/kimi-k3", "model", None),
    ("Invalid model reference: kimi-k3", "model", None),
    ("Authentication Fails, Your api key: ****0000 is invalid", "auth", None),
    ("The engine is currently overloaded, please try again later", "busy", None),
    # DeepSeek Harness
    ('llm-deepseek: no API key for provider route "deepseek-official"; store DEEPSEEK_API_KEY', "auth", None),
    ('llm-pi-ai: no credential for provider route "g"; its profile resolves G_KEY, which is not set', "auth", None),
    ('no adapter registered for provider "gone"', "model", None),
    ('402: {"message":"Insufficient Balance","type":"insufficient_balance"}\ndsh: QUOTA: 402', "balance", None),
    # Antigravity
    ("generating and executing: Error 403, Message: no access, Status: PERMISSION_DENIED, Details: []", "auth", None),
    ("Error 400, Message: API key not valid. Please pass a valid API key., Status: INVALID_ARGUMENT", "auth", None),
    ("Error 404, Message: models/gemini-9 is not found for API version v1beta, Status: NOT_FOUND", "model", None),
    ("Error 429, Message: Resource has been exhausted (e.g. check quota)., Status: RESOURCE_EXHAUSTED", "usage_limit", None),
    ("You have exhausted your quota on this model.", "usage_limit", None),
    ("Error 503, Message: Try later., Status: UNAVAILABLE, Details: []", "busy", None),
    # GLM states Beijing time.
    ("已达到 5 小时的使用上限。您的限额将在 2026-12-09 22:30:00 重置。", "usage_limit", "2026-12-09T14:30"),
    ("已达到 5 小时的使用上限。您的限额将在 2026-02-31 22:30:00 重置。", "usage_limit", None),
])
def test_the_reason_and_the_end_of_a_limit_are_recognised(text, kind, resets_at):
    failure = classify_failure("命令退出码 1", text, at=NOW, provider="gate")
    assert (failure.kind, failure.provider) == (kind, "gate")
    assert failure.resets_at == (datetime.fromisoformat(f"{resets_at}:00+00:00") if resets_at else None)


@pytest.mark.parametrize("text", [
    "", "命令退出码 1", "fatal: not a git repository",
    # Written next to every answer of an unlisted model, and by an MCP server that wants a sign-in.
    "[claude-code:unknown_model] rate limit of this model is unknown",
    "2026-12-09T12:00:00Z ERROR rmcp: authentication failed for server docs",
    # Other programs have accounts, limits and overloads of their own.
    "remote: Invalid username or token.\nfatal: Authentication failed for 'https://github.com/x/y.git/'",
    "npm error 429 Too Many Requests - GET https://registry.npmjs.org/x",
    "You are not logged into any GitHub hosts.",
    "SyntaxError: invalid token '}' (main.py, line 3)",
    "error: call of overloaded 'f(int)' is ambiguous",
    "cp: error writing 'x': Disk quota exceeded",
    # The task quotes such a message; what ended the turn stands at its start or its end.
    f"{'x' * 900} insufficient balance {'y' * 900}",
])
def test_other_errors_stay_ordinary(text):
    assert classify_failure(text) is None


def test_the_error_is_found_among_the_events_of_a_cli():
    lines = [
        {"type": "result", "is_error": True, "result": "API Error: 401 invalid token"},
        {"type": "status", "reason": {"kind": "error", "error": {"message": "Insufficient Balance"}}},
        {"type": "error", "message": "stream closed"},
    ]
    output = [json.dumps(line) for line in lines]
    assert error_text(output[0]) == "API Error: 401 invalid token"
    assert error_text("\n".join(output[:2])) == "Insufficient Balance"
    assert error_text("\n".join([*output, "node: warning"])) == "stream closed"
    assert error_text("dsh: cannot start\n") == "dsh: cannot start"


def test_a_stored_turn_keeps_its_reason_without_diagnostics():
    failure = CliFailure("usage_limit", provider="gate")
    assert failure.error_code == "cli_usage_limit@gate"
    # Named chats store no diagnostics; their notice alone still names the end of the limit.
    stored = failure_of_turn(failure.error_code, "usage limit reached (5-hour, resets in 1h)", NOW.isoformat())
    assert stored.to_payload() == {"kind": "usage_limit", "provider": "gate", "resets_at": "2026-12-09T13:00:00+00:00"}
    assert failure_of_turn("cli_auth", "").to_payload() == {"kind": "auth"}
    # The turn itself found no such reason, so its text only mentions one.
    assert failure_of_turn("error", "Not logged in") is None


def test_an_unclear_end_of_a_limit_is_left_open():
    assert parse_reset_time("resets 6pm (Nowhere/City)", NOW) is None
    assert parse_reset_time("resets Feb 31, 6pm (UTC)", NOW) is None
    assert parse_reset_time("try again in 99999999999999d", NOW) is None
    # A notice from December that names a day in January.
    december = datetime(2026, 12, 30, tzinfo=timezone.utc)
    assert parse_reset_time("resets Jan 2, 6pm (UTC)", december) == datetime(2027, 1, 2, 18, tzinfo=timezone.utc)


def test_the_state_of_a_service_ends_with_its_limit(tmp_path: Path):
    health = ProviderHealth(ProviderStore(tmp_path))
    limit = "You've hit your 5-hour limit"
    health.record("claude", OFFICIAL, CliFailure("usage_limit", limit, datetime(2999, 1, 1, tzinfo=timezone.utc)))
    health.record("claude", "gate", CliFailure("usage_limit", limit, datetime(2020, 1, 1, tzinfo=timezone.utc)))
    health.record("codex", "gate", None)
    # An overloaded service says nothing about the next hour.
    health.record("codex", "gate", CliFailure("busy", "overloaded"))

    again = ProviderHealth(ProviderStore(tmp_path))

    assert (again.get("claude", OFFICIAL)["state"], again.get("claude", OFFICIAL)["limit"]) == ("usage_limit", "5-hour")
    assert again.get("claude", "gate") is None
    assert again.get("codex", "gate")["state"] == "ok"
    again.forget("gate")
    assert again.get("codex", "gate") is None and again.get("claude", OFFICIAL)
