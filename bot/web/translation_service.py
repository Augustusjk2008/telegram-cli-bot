"""有界、可取消的聊天翻译及最终回答后台调度。"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, Literal

from aiohttp import ClientError

from bot.async_timeouts import timeout, timeout_at
from bot.web.openai_compatible_client import OpenAICompatibleClient, OpenAICompatibleClientError
from bot.web.cli_prompt import CliPromptError, run_cli_prompt
from bot.web.translation_config import TranslationConfig, TranslationConfigStore
from bot.web.translation_prompt import (
    TranslationReplyError,
    build_translation_input,
    build_translation_prompt,
    parse_translation_reply,
)
from bot.web.translation_failures import (
    TranslationFailure,
    TranslationFailureLog,
    TranslationOrigin,
    get_translation_failure_log,
    is_provider_failure,
)


TranslationUpdate = Callable[[dict[str, Any]], Awaitable[Any]]

logger = logging.getLogger(__name__)

class _TranslationFailure(Exception):
    pass


def source_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_text(raw: Any) -> str:
    if not isinstance(raw, dict) or not isinstance(raw.get("choices"), list) or not raw["choices"]:
        raise _TranslationFailure("invalid_response")
    choice = raw["choices"][0]
    if not isinstance(choice, dict):
        raise _TranslationFailure("invalid_response")
    reason = choice.get("finish_reason")
    if reason in ("length", "max_tokens"):
        raise _TranslationFailure("truncated")
    if reason not in (None, "stop"):
        raise _TranslationFailure("invalid_response")
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("tool_calls") or message.get("refusal"):
        raise _TranslationFailure("invalid_response")
    text = message.get("content")
    if text is None or (isinstance(text, str) and not text.strip()):
        raise _TranslationFailure("empty_response")
    if not isinstance(text, str):
        raise _TranslationFailure("invalid_response")
    return text


class TranslationService:
    def __init__(
        self,
        *,
        config_store: TranslationConfigStore | None = None,
        client: OpenAICompatibleClient | Any | None = None,
        max_concurrency: int = 4,
        max_background_tasks: int = 32,
        failure_log: TranslationFailureLog | None = None,
    ) -> None:
        if max_concurrency < 1 or max_background_tasks < 1:
            raise ValueError("翻译并发数和后台任务数必须大于零")
        self.config_store = config_store if config_store is not None else TranslationConfigStore()
        self.client = client if client is not None else OpenAICompatibleClient()
        self.failure_log = failure_log if failure_log is not None else get_translation_failure_log()
        self._failure_writes: set[asyncio.Future[None]] = set()
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._max_background_tasks = max_background_tasks
        self._requests: set[asyncio.Task[str]] = set()
        self._answer_tasks: dict[tuple[str, str], asyncio.Task[None]] = {}
        self._recent_answers: OrderedDict[tuple[str, str], None] = OrderedDict()
        # (base_url, model) pairs whose API rejected ``response_format``; the prompt alone asks for JSON there.
        self._json_mode_unsupported: set[tuple[str, str]] = set()
        self._closed = False

    async def translate(
        self, text: str, *, config: TranslationConfig, direction: Literal["user", "assistant"],
        origin: TranslationOrigin | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "status": "failed", "target_language": config.target_language(direction),
            "source_digest": source_digest(text),
        }
        if self._closed:
            return {**result, "error": "service_closed"}
        if not config.configured or direction not in ("user", "assistant"):
            return {**result, "error": "invalid_config"}
        if not text.strip():
            return {**result, "error": "empty_source"}
        prompt = build_translation_prompt(config.target_language(direction))
        task = asyncio.create_task(self._request(text, config, prompt))
        self._requests.add(task)
        started = time.monotonic()
        detail = ""
        try:
            async with timeout(config.request_timeout_seconds):
                translated = await task
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            result["error"] = "timeout"
        except _TranslationFailure as exc:
            result["error"] = str(exc)
        except OpenAICompatibleClientError as exc:
            result["error"] = (
                "authentication_error" if exc.status in (401, 403)
                else "invalid_response" if exc.code == "invalid_remote_response"
                else "http_error"
            )
            detail = f"http_status={exc.status}"
        except ClientError as exc:
            result["error"] = "network_error"
            detail = type(exc).__name__
        except CliPromptError as exc:
            result["error"] = exc.code
        except (ValueError, TypeError) as exc:
            result["error"] = "invalid_response"
            detail = type(exc).__name__
        except Exception as exc:
            # 上游异常可能携带认证信息，只保存固定分类和异常类型。
            result["error"] = "translation_error"
            detail = type(exc).__name__
        else:
            result.update(
                status="completed", text=translated,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
        finally:
            if not task.done():
                task.cancel()
                task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
            self._requests.discard(task)
        if result["status"] == "failed":
            self._report_failure(
                direction, config, result["error"], digest=result["source_digest"], origin=origin,
                elapsed=time.monotonic() - started, detail=detail,
            )
        return result

    def _report_failure(
        self, direction: str, config: TranslationConfig, error: str, *, digest: str,
        origin: TranslationOrigin | None, elapsed: float | None = None, detail: str = "",
    ) -> None:
        """Log and record failures of the translation backend; skips and setup problems are not failures."""
        if not is_provider_failure(error):
            return
        method = "cli" if str(config.method or "llm").strip().lower() == "cli" else "llm"
        failure = TranslationFailure(
            direction=direction, method=method,
            backend=(config.cli_type if method == "cli" else config.model) or "",
            error_code=error, detail=detail,
            elapsed_ms=None if elapsed is None else int(elapsed * 1000),
            origin=origin or TranslationOrigin(),
        )
        # 只记录固定分类和非敏感上下文：原文、译文、API Key 和上游异常消息都不进日志；
        # source 摘要前缀可与消息 translation.source_digest 对应。
        parts = [
            f"error={error}", f"direction={direction}", f"method={method}",
            f"backend={failure.backend or '-'}",
        ]
        if failure.origin.bot_alias:
            parts.append(f"bot={failure.origin.bot_alias}")
        if detail:
            parts.append(f"detail={detail}")
        if failure.elapsed_ms is not None:
            parts.append(f"elapsed_ms={failure.elapsed_ms}")
        parts.append(f"source={digest[:12]}")
        logger.warning("聊天翻译失败 %s", " ".join(parts))
        # 写入在线程池里进行，不受调用方取消影响；close() 会等待它们落盘。
        future = asyncio.get_running_loop().run_in_executor(None, self.failure_log.record, failure)
        self._failure_writes.add(future)
        future.add_done_callback(self._failure_writes.discard)

    async def _request(self, text: str, config: TranslationConfig, prompt: str) -> str:
        source = build_translation_input(text)
        async with self._semaphore:
            if str(config.method or "llm").strip().lower() == "cli":
                raw_text, returncode = await run_cli_prompt(
                    cli_type=config.cli_type,
                    cli_path=config.cli_path,
                    cli_params=config.cli_params,
                    prompt_text=f"{prompt}\n\nInput:\n{source}",
                    working_dir=config.cli_working_dir,
                    timeout_seconds=config.request_timeout_seconds,
                )
                if returncode != 0:
                    raise CliPromptError("cli_failed", raw_text.strip() or "CLI 翻译失败")
                if not raw_text.strip() or raw_text.strip() == "(无输出)":
                    raise _TranslationFailure("empty_response")
            else:
                raw_text = _extract_text(await self._post_completion(config, prompt, source))
            try:
                status, translated = parse_translation_reply(raw_text)
            except TranslationReplyError:
                raise _TranslationFailure("invalid_format") from None
            if status == "skip":
                raise _TranslationFailure("translation_skipped")
            if status == "failed":
                raise _TranslationFailure("translation_failed")
            return translated

    async def _post_completion(self, config: TranslationConfig, prompt: str, source: str) -> Any:
        body: dict[str, Any] = {
            "model": config.model,
            "reasoning_effort": config.reasoning_effort,
            "stream": False,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": source},
            ],
        }
        endpoint = (config.base_url.rstrip("/"), config.model)
        if endpoint not in self._json_mode_unsupported:
            try:
                return await self._post(config, {**body, "response_format": {"type": "json_object"}})
            except OpenAICompatibleClientError as exc:
                # Providers without JSON mode reject the field; the prompt still asks for JSON.
                if exc.status not in (400, 422):
                    raise
                raw = await self._post(config, body)
                # Only a request that succeeds without the field shows JSON mode was the problem.
                self._json_mode_unsupported.add(endpoint)
                logger.info("翻译接口不支持 JSON 模式，改为仅由提示词约束 model=%s", config.model or "-")
                return raw
        return await self._post(config, body)

    async def _post(self, config: TranslationConfig, body: dict[str, Any]) -> Any:
        return await self.client.post_chat_completion(
            base_url=config.base_url,
            api_key=config.api_key,
            body=body,
            timeout_seconds=config.request_timeout_seconds,
        )

    def submit_answer(
        self, *, text: str, config: TranslationConfig, message_id: str,
        update: TranslationUpdate, retry: bool = False, bot_alias: str = "",
    ) -> bool:
        if (
            self._closed or not config.translate_assistant_enabled or not config.configured
            or not text.strip() or not message_id
            or len(self._answer_tasks) >= self._max_background_tasks
        ):
            return False
        key = (str(message_id), source_digest(text))
        if key in self._answer_tasks or (not retry and key in self._recent_answers):
            return False
        loop = asyncio.get_running_loop()
        task = loop.create_task(self._run_answer(
            text, config, key[1], update, loop.time() + config.request_timeout_seconds,
            TranslationOrigin(bot_alias=bot_alias, message_id=str(message_id)),
        ))
        self._answer_tasks[key] = task

        def finished(done: asyncio.Task[None]) -> None:
            self._answer_tasks.pop(key, None)
            self._recent_answers[key] = None
            if len(self._recent_answers) > 1024:
                self._recent_answers.popitem(last=False)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(finished)
        return True

    async def _run_answer(
        self, text: str, config: TranslationConfig, digest: str, update: TranslationUpdate,
        deadline: float, origin: TranslationOrigin | None = None,
    ) -> None:
        state: dict[str, Any] = {
            "status": "pending", "target_language": config.assistant_target_language,
            "source_digest": digest,
        }

        try:
            async with timeout_at(deadline):
                if await update(dict(state)) is False:
                    return
                result = await self.translate(text, config=config, direction="assistant", origin=origin)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            result = {**state, "status": "failed", "error": "timeout"}
            self._report_failure(
                "assistant", config, "timeout", digest=digest, origin=origin, detail="answer_deadline",
            )
        except Exception:
            return
        try:
            async with timeout(config.request_timeout_seconds):
                await update(result)
        except asyncio.CancelledError:
            raise
        except Exception:
            # 消息可能已删除或存储不可用；后台写回不影响聊天完成事件。
            return

    async def close(self) -> None:
        self._closed = True
        tasks = [*self._answer_tasks.values(), *self._requests]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._failure_writes:
            await asyncio.gather(*self._failure_writes, return_exceptions=True)
        self._answer_tasks.clear()
        self._requests.clear()
        self._recent_answers.clear()
        await self.client.close()


_translation_service: TranslationService | None = None


def get_translation_service() -> TranslationService:
    global _translation_service
    if _translation_service is None or _translation_service._closed:
        _translation_service = TranslationService()
    return _translation_service
