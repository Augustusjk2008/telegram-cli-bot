import json
from types import SimpleNamespace

import pytest

from bot.models import GitCommitMessageCliConfig
from bot.prompts import render_prompt
from bot.web import git_service
from bot.web.api_common import WebApiError
from bot.web.git_commit_message import CommitMessageFormatError, parse_commit_message_reply, run_llm_commit_message
from bot.web.openai_compatible_client import OpenAICompatibleClientError


def _reply(**fields):
    return json.dumps({"type": "feat", "scope": "git", "subject": "生成提交说明", "body": [], **fields}, ensure_ascii=False)


@pytest.mark.parametrize(("raw", "expected"), [
    (_reply(), "feat(git): 生成提交说明"),
    (_reply(scope="", body=["校验 JSON 格式", "- 不符合时终止"]), "feat: 生成提交说明\n\n- 校验 JSON 格式\n- 不符合时终止"),
    ("```json\n" + _reply(type="fix") + "\n```", "fix(git): 生成提交说明"),
])
def test_commit_reply_builds_the_conventional_message(raw, expected):
    assert parse_commit_message_reply(raw) == expected


@pytest.mark.parametrize("raw", [
    "<COMMIT_MESSAGE>\nfeat: old format\n</COMMIT_MESSAGE>",
    "Here it is: " + _reply(),
    json.dumps({"type": "feat", "subject": "缺少字段", "body": []}),
    _reply(note="x"),
    _reply(type="feature"),
    _reply(scope="git page"),
    _reply(subject=""),
    _reply(subject="第一行\n第二行"),
    _reply(subject="长" * 101),
    _reply(body="不是列表"),
    _reply(body=["一", "二", "三", "四", "五", "六"]),
    _reply(body=["正常", " "]),
])
def test_commit_reply_rejects_anything_outside_the_format(raw):
    with pytest.raises(CommitMessageFormatError):
        parse_commit_message_reply(raw)


def test_commit_prompt_renders_with_the_json_example():
    prompt = render_prompt(
        "git_commit_message", draft_notice="", truncate_notice="", status_text="M a.py", diff_text="diff",
    )
    assert '{"type": "<type>", "scope": "<scope>", "subject": "<subject>", "body": ["<bullet>"]}' in prompt


@pytest.mark.asyncio
async def test_llm_commit_message_retries_without_json_mode_when_rejected(monkeypatch):
    bodies = []

    class _Client:
        async def post_chat_completion(self, *, body, **_kwargs):
            bodies.append(body)
            if "response_format" in body:
                raise OpenAICompatibleClientError(400, "unsupported response_format")
            return {"choices": [{"message": {"content": _reply()}}]}

        async def close(self):
            return None

    monkeypatch.setattr("bot.web.git_commit_message.OpenAICompatibleClient", _Client)
    config = SimpleNamespace(
        llm_configured=True, base_url="https://example.test/v1", api_key="key", model="m",
        reasoning_effort="none", request_timeout_seconds=5,
    )
    assert await run_llm_commit_message(prompt_text="prompt", config=config) == _reply()
    assert ["response_format" in body for body in bodies] == [True, False]


@pytest.mark.asyncio
async def test_generation_fails_when_the_reply_is_not_the_json_format(monkeypatch, tmp_path):
    class _Manager:
        def get_git_commit_cli_config(self, _alias):
            return GitCommitMessageCliConfig(method="llm", timeout_seconds=5)

    async def old_format_reply(**_kwargs):
        return "<COMMIT_MESSAGE>\nfeat: old format\n</COMMIT_MESSAGE>"

    monkeypatch.setattr(git_service, "get_profile_or_raise", lambda *_args: SimpleNamespace(alias="main"))
    monkeypatch.setattr(git_service, "run_llm_commit_message", old_format_reply)
    monkeypatch.setattr(
        "bot.web.translation_service.get_translation_service",
        lambda: SimpleNamespace(config_store=SimpleNamespace(get_config=lambda: None)),
    )

    with pytest.raises(WebApiError) as exc_info:
        await git_service._generate_git_commit_message_from_context(
            _Manager(), "main", 1, repo_root=str(tmp_path),
            context={"status_text": "M a.py", "diff_text": "diff", "use_staged_diff": True, "diff_truncated": False},
        )
    assert exc_info.value.code == "git_commit_message_parse_failed"
    assert "已终止" in exc_info.value.message
