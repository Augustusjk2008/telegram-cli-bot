"""Git commit message 生成 helper。"""

from __future__ import annotations

import copy
import json
import re
from typing import Any
from uuid import uuid4

from bot.agent_providers.choices import settings_form
from bot.agent_providers.codex_models import cached_codex_native_models, is_codex_official_default
from bot.cli_params import (
    CliParamsConfig,
    get_cli_model_options,
    get_default_params,
    get_params_schema,
    normalize_cli_model_options,
)
from bot.config import CLI_MODEL_OPTIONS
from bot.models import BotProfile, GitCommitMessageCliConfig
from bot.prompts import render_prompt
from bot.web.openai_compatible_client import OpenAICompatibleClient, OpenAICompatibleClientError
from bot.web.structured_reply import StructuredReplyError, load_json_object_reply

DIFF_CHAR_LIMIT = 40 * 1024
COMMIT_TYPES = frozenset({
    "feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert",
})
COMMIT_SUBJECT_MAX_CHARS = 100
COMMIT_BODY_MAX_BULLETS = 5
_COMMIT_REPLY_KEYS = frozenset({"type", "scope", "subject", "body"})
_COMMIT_SCOPE_RE = re.compile(r"[A-Za-z0-9._/-]*")
DIFF_SECTION_RE = re.compile(r"(?m)^diff --git ")
DIFF_SECTION_MIN_CHARS = 160


async def run_codex_server_commit_message(
    *,
    resolved_cli: str,
    prompt_text: str,
    repo_root: str,
    env: dict[str, str],
    params_config: CliParamsConfig,
) -> tuple[str, int]:
    """Run one isolated turn; the caller owns timeout, quota capture and parsing."""
    from bot.codex_server.runtime import CodexServerRegistry, CodexServerRuntimeRequest

    registry = CodexServerRegistry()
    request = CodexServerRuntimeRequest(
        owner_key=(0, 0, "git-commit-message"),
        conversation_id=uuid4().hex,
        command=resolved_cli,
        cwd=repo_root,
        env=dict(env),
        params_config=copy.deepcopy(params_config),
    )
    try:
        runtime = await registry.open_or_create(request)
        lines = [json.dumps(event, ensure_ascii=False) async for event in runtime.stream_turn(prompt_text)]
        if runtime.returncode is None:
            raise RuntimeError("codex server ended without a completed Git commit message turn")
        return "\n".join(lines), runtime.returncode
    finally:
        await registry.aclose()


def build_git_commit_cli_config(profile: BotProfile, config: GitCommitMessageCliConfig) -> dict[str, Any]:
    resolved_cli_type = str(config.cli_type or profile.cli_type or "").strip().lower()
    schema = _apply_cli_model_options(get_params_schema(resolved_cli_type), resolved_cli_type)
    return {
        "method": str(config.method or "cli").strip().lower() or "cli",
        "cli_type": resolved_cli_type,
        "cli_path": str(config.cli_path or "").strip(),
        "params": settings_form(resolved_cli_type, config.cli_params.get_params(resolved_cli_type), schema),
        "defaults": get_default_params(resolved_cli_type),
        "schema": schema,
    }


def _extract_chat_completion_text(raw: Any) -> str:
    if not isinstance(raw, dict) or not isinstance(raw.get("choices"), list) or not raw["choices"]:
        return ""
    choice = raw["choices"][0]
    if not isinstance(choice, dict):
        return ""
    message = choice.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            item.get("text", "").strip()
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str) and item.get("text", "").strip()
        ]
        return "\n".join(parts).strip()
    return ""


async def run_llm_commit_message(*, prompt_text: str, config: Any, timeout_seconds: float | None = None) -> str:
    if not getattr(config, "llm_configured", False):
        raise ValueError("未配置可用的 LLM API，请先在聊天翻译设置中填写 Base URL、API Key 和模型")
    client = OpenAICompatibleClient()
    body: dict[str, Any] = {
        "model": config.model,
        "reasoning_effort": config.reasoning_effort,
        "stream": False,
        "messages": [
            {"role": "user", "content": prompt_text},
        ],
    }

    async def post(request_body: dict[str, Any]) -> Any:
        return await client.post_chat_completion(
            base_url=config.base_url,
            api_key=config.api_key,
            body=request_body,
            timeout_seconds=timeout_seconds if timeout_seconds is not None else config.request_timeout_seconds,
        )

    try:
        try:
            raw = await post({**body, "response_format": {"type": "json_object"}})
        except OpenAICompatibleClientError as exc:
            # Providers without JSON mode reject the field; the prompt still requires JSON.
            if exc.status not in (400, 422):
                raise
            raw = await post(body)
    finally:
        await client.close()
    text = _extract_chat_completion_text(raw)
    if not text:
        raise ValueError("LLM API 未返回有效的 commit message")
    return text


def build_commit_message_prompt(
    *,
    status_text: str,
    diff_text: str,
    use_staged_diff: bool,
    diff_truncated: bool,
) -> str:
    draft_notice = (
        ""
        if use_staged_diff
        else "Note: There are no staged changes; this draft is based only on unstaged/untracked content.\n"
    )
    truncate_notice = "Note: The Git diff has been truncated.\n" if diff_truncated else ""
    return render_prompt(
        "git_commit_message",
        draft_notice=draft_notice,
        truncate_notice=truncate_notice,
        status_text=status_text.strip() or "(empty)",
        diff_text=diff_text.strip() or "(empty)",
    )


def truncate_diff_text(text: str, *, limit: int = DIFF_CHAR_LIMIT) -> tuple[str, bool]:
    cleaned = str(text or "")
    if len(cleaned) <= limit:
        return cleaned, False

    matches = list(DIFF_SECTION_RE.finditer(cleaned))
    if len(matches) < 2:
        return cleaned[:limit].rstrip() + "\n\n...[truncated]", True

    preamble = cleaned[: matches[0].start()]
    sections = [
        cleaned[match.start() : matches[index + 1].start() if index + 1 < len(matches) else None]
        for index, match in enumerate(matches)
    ]
    max_sections = max(1, limit // DIFF_SECTION_MIN_CHARS)
    if len(sections) > max_sections:
        last_index = len(sections) - 1
        if max_sections == 1:
            sections = [sections[0]]
        else:
            sections = [
                sections[round(index * last_index / (max_sections - 1))]
                for index in range(max_sections)
            ]

    separator_chars = len(sections)
    preamble_budget = max(
        0,
        limit - len(sections) * DIFF_SECTION_MIN_CHARS - separator_chars,
    )
    preamble_part = preamble[:preamble_budget].rstrip()
    remaining = max(0, limit - len(preamble_part) - separator_chars)
    section_budgets = [0] * len(sections)
    active = list(range(len(sections)))
    while remaining > 0 and active:
        share = max(1, remaining // len(active))
        next_active: list[int] = []
        for position, index in enumerate(active):
            available = len(sections[index]) - section_budgets[index]
            take = min(available, share, remaining)
            section_budgets[index] += take
            remaining -= take
            if section_budgets[index] < len(sections[index]):
                next_active.append(index)
            if remaining == 0:
                next_active.extend(active[position + 1 :])
                break
        active = next_active
    section_parts = [
        section[:section_budgets[index]].rstrip()
        for index, section in enumerate(sections)
    ]
    result = "\n".join(part for part in [preamble_part, *section_parts] if part)
    return result[:limit].rstrip() + "\n\n...[truncated]", True


class CommitMessageFormatError(ValueError):
    """The generated reply does not follow the commit message JSON format."""


def _single_line(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise CommitMessageFormatError(f"{field_name} 必须是文本")
    text = value.strip()
    if "\n" in text or "\r" in text:
        raise CommitMessageFormatError(f"{field_name} 必须是单行文本")
    return text


def parse_commit_message_reply(raw: str) -> str:
    """Build the commit message from a reply that must follow the JSON format in the prompt."""
    try:
        data = load_json_object_reply(raw, keys=_COMMIT_REPLY_KEYS)
    except StructuredReplyError as exc:
        raise CommitMessageFormatError(str(exc)) from None
    commit_type = data["type"]
    if commit_type not in COMMIT_TYPES:
        raise CommitMessageFormatError("type 不是允许的提交类型")
    scope = _single_line(data["scope"], "scope")
    if not _COMMIT_SCOPE_RE.fullmatch(scope):
        raise CommitMessageFormatError("scope 只能包含字母、数字、.、_、/ 和 -")
    subject = _single_line(data["subject"], "subject")
    if not subject:
        raise CommitMessageFormatError("subject 不能为空")
    if len(subject) > COMMIT_SUBJECT_MAX_CHARS:
        raise CommitMessageFormatError(f"subject 超过 {COMMIT_SUBJECT_MAX_CHARS} 个字符")
    body = data["body"]
    if not isinstance(body, list) or len(body) > COMMIT_BODY_MAX_BULLETS:
        raise CommitMessageFormatError(f"body 必须是最多 {COMMIT_BODY_MAX_BULLETS} 条的列表")
    bullets = []
    for item in body:
        bullet = _single_line(item, "body 条目")
        if bullet.startswith(("- ", "* ")):
            bullet = bullet[2:].strip()
        if not bullet:
            raise CommitMessageFormatError("body 条目不能为空")
        bullets.append(bullet)
    header = f"{commit_type}({scope}): {subject}" if scope else f"{commit_type}: {subject}"
    if not bullets:
        return header
    return header + "\n\n" + "\n".join(f"- {bullet}" for bullet in bullets)


def _apply_cli_model_options(schema: dict[str, Any], cli_type: str) -> dict[str, Any]:
    next_schema = copy.deepcopy(schema)
    model_field = next_schema.get("model")
    if (
        cli_type in ("codex", "codex_server")
        and is_codex_official_default()
        and (native := cached_codex_native_models())
    ):
        model_options = normalize_cli_model_options([model.id for model in native])
    else:
        model_options = get_cli_model_options(CLI_MODEL_OPTIONS, cli_type) or normalize_cli_model_options([])
    if isinstance(model_field, dict) and model_options:
        model_field["enum"] = model_options
    return next_schema
