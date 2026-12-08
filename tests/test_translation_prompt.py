import json

import pytest

from bot.web.openai_compatible_client import OpenAICompatibleClientError
from bot.web.translation_config import TranslationConfig, TranslationConfigError, TranslationConfigStore
from bot.web.translation_failures import TranslationFailureLog
from bot.web.translation_prompt import (
    TARGET_LANGUAGES,
    TranslationReplyError,
    build_translation_prompt,
    parse_translation_reply,
)
from bot.web.translation_service import TranslationService

_CONFIG = TranslationConfig(
    base_url="https://example.invalid/v1", api_key="fixture", model="fixture-model",
    user_target_language="ja", assistant_target_language="zh-Hant",
)


class _Client:
    def __init__(self, contents, *, reject_json_mode=False):
        self.contents = list(contents)
        self.reject_json_mode = reject_json_mode
        self.bodies = []

    async def post_chat_completion(self, *, body, **_kwargs):
        self.bodies.append(body)
        if self.reject_json_mode and "response_format" in body:
            raise OpenAICompatibleClientError(400, "unknown field response_format")
        return {"choices": [{"message": {"content": self.contents.pop(0)}}]}

    async def close(self):
        return None


@pytest.mark.parametrize(("raw", "expected"), [
    ('{"status": "translated", "translation": "a \\"b\\"\\nc"}', ("translated", 'a "b"\nc')),
    ('```json\n{"status": "skip", "translation": ""}\n```', ("skip", "")),
    (' {"translation": "", "status": "failed"} ', ("failed", "")),
])
def test_reply_parser_accepts_the_reply_object(raw, expected):
    assert parse_translation_reply(raw) == expected


@pytest.mark.parametrize("raw", [
    "Here you go: 你好",
    'Sure! {"status": "translated", "translation": "你好"}',
    '{"status": "translated", "translation": "你好"} {"status": "skip", "translation": ""}',
    '{"status": "translated", "translation": "你好", "note": "x"}',
    '{"status": "done", "translation": "你好"}',
    '{"status": "translated", "translation": "  "}',
    '["translated", "你好"]',
])
def test_reply_parser_rejects_anything_else(raw):
    with pytest.raises(TranslationReplyError):
        parse_translation_reply(raw)


def test_every_target_language_fills_the_prompt():
    for code, (name, _label) in TARGET_LANGUAGES.items():
        prompt = build_translation_prompt(code)
        assert "{target_language}" not in prompt
        assert f"into {name}." in prompt


@pytest.mark.asyncio
async def test_translation_sends_json_input_in_json_mode_and_rejects_bad_format(tmp_path):
    client = _Client(['{"status": "translated", "translation": "こんにちは"}', "こんにちは"])
    log = TranslationFailureLog(tmp_path / "failures.sqlite3")
    service = TranslationService(client=client, failure_log=log)
    try:
        good = await service.translate("你好", config=_CONFIG, direction="user")
        bad = await service.translate("你好", config=_CONFIG, direction="user")
    finally:
        await service.close()

    assert (good["status"], good["text"], good["target_language"]) == ("completed", "こんにちは", "ja")
    assert (bad["status"], bad["error"]) == ("failed", "invalid_format")
    body = client.bodies[0]
    assert body["response_format"] == {"type": "json_object"}
    assert "into Japanese." in body["messages"][0]["content"]
    assert json.loads(body["messages"][1]["content"]) == {"text": "你好"}
    assert log.collect(hours=1)["summary"]["by_error"] == {"invalid_format": 1}


@pytest.mark.asyncio
async def test_json_mode_falls_back_once_the_api_rejects_it(tmp_path):
    reply = '{"status": "translated", "translation": "你好"}'
    client = _Client([reply, reply], reject_json_mode=True)
    service = TranslationService(client=client, failure_log=TranslationFailureLog(tmp_path / "failures.sqlite3"))
    try:
        for _ in range(2):
            result = await service.translate("hello", config=_CONFIG, direction="assistant")
            assert (result["status"], result["target_language"]) == ("completed", "zh-Hant")
    finally:
        await service.close()

    # The first translation learns the API lacks JSON mode; the second goes straight to the plain request.
    assert ["response_format" in body for body in client.bodies] == [True, False, False]


def test_settings_offer_only_target_languages_and_drop_saved_prompts(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"user_prompt": "custom", "assistant_prompt": "custom", "user_target_language": "xx"}))
    store = TranslationConfigStore(path)
    public = store.get_public_config()

    assert (public["user_target_language"], public["assistant_target_language"]) == ("en", "zh-Hans")
    assert [item["code"] for item in public["target_languages"]] == list(TARGET_LANGUAGES)
    assert "user_prompt" not in public
    with pytest.raises(TranslationConfigError):
        store.update({"assistant_target_language": "xx"})

    store.update({"assistant_target_language": "ko", "user_prompt": "ignored"})
    saved = json.loads(path.read_text())
    assert saved["assistant_target_language"] == "ko"
    assert "user_prompt" not in saved and "assistant_prompt" not in saved
