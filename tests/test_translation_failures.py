import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import make_mocked_request

import bot.web.translation_service as translation_service_module
from bot.web.api_common import WebApiError
from bot.web.auth_store import CAP_ADMIN_OPS
from bot.web.openai_compatible_client import OpenAICompatibleClientError
from bot.web.server import WebApiServer
from bot.web.translation_config import TranslationConfig
from bot.web.translation_failures import (
    TranslationFailure,
    TranslationFailureLog,
    TranslationOrigin,
    get_translation_failure_log,
)
from bot.web.translation_service import TranslationService

_CONFIG = TranslationConfig(base_url="https://example.invalid", api_key="sk-fixture-secret", model="fixture-model")


class _Client:
    def __init__(self, *, content: str = "", error: Exception | None = None) -> None:
        self.content = content
        self.error = error

    async def post_chat_completion(self, **_kwargs):
        if self.error is not None:
            raise self.error
        return {"choices": [{"message": {"content": self.content}}]}

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_provider_failure_is_recorded_without_text_or_credentials(tmp_path, caplog):
    log = TranslationFailureLog(tmp_path / "failures.sqlite3")
    service = TranslationService(
        client=_Client(error=OpenAICompatibleClientError(401, "bad key sk-fixture-secret")), failure_log=log,
    )
    try:
        with caplog.at_level(logging.WARNING, logger=translation_service_module.__name__):
            result = await service.translate(
                "private source text", config=_CONFIG, direction="assistant",
                origin=TranslationOrigin(bot_alias="main", message_id="msg_1"),
            )
    finally:
        await service.close()

    assert result["error"] == "authentication_error"
    data = log.collect(hours=1)
    assert data["summary"]["total"] == 1
    assert data["summary"]["by_bot"] == {"main": 1}
    item = data["items"][0]
    assert {key: item[key] for key in ("bot_alias", "message_id", "direction", "method", "backend", "error_code", "detail")} == {
        "bot_alias": "main", "message_id": "msg_1", "direction": "assistant", "method": "llm",
        "backend": "fixture-model", "error_code": "authentication_error", "detail": "http_status=401",
    }
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "error=authentication_error" in logged
    for leaked in ("private source text", "sk-fixture-secret", "bad key"):
        assert leaked not in logged
        assert leaked not in json.dumps(data)


@pytest.mark.asyncio
async def test_skips_and_setup_problems_are_not_recorded(tmp_path, caplog):
    log = TranslationFailureLog(tmp_path / "failures.sqlite3")
    service = TranslationService(client=_Client(content='{"status": "skip", "translation": ""}'), failure_log=log)
    try:
        with caplog.at_level(logging.WARNING, logger=translation_service_module.__name__):
            skipped = await service.translate("already translated", config=_CONFIG, direction="user")
            unconfigured = await service.translate("hello", config=TranslationConfig(), direction="user")
    finally:
        await service.close()

    assert (skipped["error"], unconfigured["error"]) == ("translation_skipped", "invalid_config")
    assert not log.db_path.exists()
    assert log.collect()["summary"]["total"] == 0
    assert not caplog.records


def test_failure_record_window_and_retention(tmp_path):
    log = TranslationFailureLog(tmp_path / "failures.sqlite3")
    now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
    for age, error in ((timedelta(days=40), "timeout"), (timedelta(days=2), "http_error"),
                       (timedelta(hours=3), "timeout"), (timedelta(hours=1), "network_error")):
        log.record(TranslationFailure(direction="user", method="llm", backend="m", error_code=error), now=now - age)

    day = log.collect(hours=24, now=now)
    assert day["summary"]["by_error"] == {"network_error": 1, "timeout": 1}
    assert [item["error_code"] for item in day["items"]] == ["network_error", "timeout"]
    assert day["summary"]["latest_at"] == (now - timedelta(hours=1)).isoformat()
    assert log.collect(hours=24 * 30, now=now)["summary"]["total"] == 3
    # The 40-day-old record was pruned when newer ones were written.
    with closing(sqlite3.connect(log.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM translation_failures").fetchone()[0] == 3


@pytest.mark.asyncio
async def test_admin_translation_errors_endpoint_requires_admin_ops():
    get_translation_failure_log().record(
        TranslationFailure(direction="user", method="cli", backend="codex", error_code="cli_failed"),
    )
    request = make_mocked_request("GET", "/api/admin/translation-errors?hours=24&limit=5")
    server = SimpleNamespace(_with_capability=AsyncMock())
    response = await WebApiServer.admin_translation_error_stats(server, request)

    assert server._with_capability.await_args.args[1] == CAP_ADMIN_OPS
    data = json.loads(response.text)["data"]
    assert data["summary"]["by_error"] == {"cli_failed": 1}

    server._with_capability = AsyncMock(side_effect=WebApiError(403, "forbidden", "需要管理员权限"))
    with pytest.raises(WebApiError):
        await WebApiServer.admin_translation_error_stats(server, request)
