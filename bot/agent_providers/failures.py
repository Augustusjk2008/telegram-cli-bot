"""Recognise why a turn failed when the reason is the service and not the task.

The kinds decide which way out a client offers: another service, a new sign-in, another key
or another model. Everything else stays an ordinary error.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo


KIND_USAGE_LIMIT = "usage_limit"
KIND_BALANCE = "balance"
KIND_AUTH = "auth"
KIND_MODEL = "model"
KIND_BUSY = "busy"
FAILURE_KINDS = (KIND_USAGE_LIMIT, KIND_BALANCE, KIND_AUTH, KIND_MODEL, KIND_BUSY)

# ``turns.error_code`` holds ``cli_<kind>@<service>``, so a chat that keeps no diagnostics
# still knows the kind, and a client knows which service to avoid.
ERROR_CODE_PREFIX = "cli_"
_MAX_TEXT = 1200


@dataclass(frozen=True)
class CliFailure:
    kind: str
    # The sentence that was recognised. It names no path, key or request, so every chat may show it.
    excerpt: str = ""
    resets_at: datetime | None = None
    # The service that failed, by the name clients choose it by.
    provider: str = ""

    @property
    def error_code(self) -> str:
        return f"{ERROR_CODE_PREFIX}{self.kind}" + (f"@{self.provider}" if self.provider else "")

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind}
        if self.provider:
            payload["provider"] = self.provider
        if self.resets_at is not None:
            payload["resets_at"] = self.resets_at.isoformat()
        return payload


def _rule(kind: str, *patterns: str) -> tuple[str, re.Pattern[str]]:
    return kind, re.compile("|".join(f"(?:{pattern})" for pattern in patterns), re.IGNORECASE)


_RULES = (
    _rule(
        KIND_BALANCE,
        r"insufficient[_ ](?:balance|quota|funds|credits?)",
        r"credit balance is too low",
        r"exceeded your current quota",
        r"quota is not enough",
        r"402 payment required",
        r"(?:账户|用户|账号)?(?:余额|额度)不足",
        r"已欠费",
    ),
    _rule(
        KIND_USAGE_LIMIT,
        r"you(?:'|’)ve (?:hit|reached) your [^\n.·\"]{0,60}limit[^\n\"]{0,160}",
        r"usage limit (?:has been )?reached[^\n\"]{0,120}",
        r"usage[_ ]?limit[_ ]?(?:reached|exceeded)",
        r"you have exhausted your (?:quota|capacity)[^\n\"]{0,120}",
        r"\bquota (?:limit )?reached\b[^\n\"]{0,120}",
        r"status: resource_exhausted\b",
        r"(?:已达到|已达|达到|超出|超过)[^\n。\"]{0,30}(?:使用上限|用量上限|额度上限|使用限额|限额)[^\n\"]{0,80}",
    ),
    _rule(
        KIND_AUTH,
        r"\bnot logged in\b(?! to\b)",
        r"please run /login",
        r"(?:invalid|incorrect|missing|expired)[ _](?:x-)?api[ _-]?key",
        r"authentication[_ ](?:error|fail(?:ed|s))\b(?! for\b)",
        r"oauth token (?:has )?(?:expired|been revoked)",
        r"access token could not be refreshed",
        r"401 unauthorized",
        r"status: (?:unauthenticated|permission_denied)\b",
        r"api key not valid",
        r"(?:^|\n|auth: )401: ",
        r"failed to authenticate\.",
        r"provider\.auth\b",
        # Compilers write "invalid token '}'" and "invalid token at line 3".
        r"(?<!syntaxerror: )\binvalid (?:access |auth )?token\b(?! (?:in\b|at\b|['\"`]))",
        r"no (?:api key|credential) for provider",
        r"missing_credential",
        r"missing environment variable: ",
        r"(?:无效的|未提供)令牌",
        r"令牌(?:已过期|状态不可用|验证)",
        r"身份验证失败",
        r"api ?key (?:无效|已失效|不正确)",
    ),
    _rule(
        KIND_MODEL,
        r"model[_ ]not[_ ](?:found|exist)",
        r"there's an issue with the selected model",
        r"model unavailable",
        r"\bmodels/[\w.-]+ is not found\b",
        r"invalid model reference",
        r"model [`'\"]?[\w./~:\[\]-]+[`'\"]? (?:does not exist|not found|is not supported|is not available)",
        r"[`'\"][\w./~:\[\]-]+[`'\"] model is not supported",
        r"unknown[_ ]model",
        r"has no configured model",
        r"no adapter registered for provider",
        r"no available channel for model",
        r"(?:无可用渠道|模型不存在|不支持该模型)",
    ),
    _rule(
        KIND_BUSY,
        r"selected model is at capacity",
        r"experiencing high demand",
        r"status: unavailable\b",
        # In C++ a function is overloaded too.
        r"\boverloaded(?:_error)?\b(?! (?:function|method|operator|constructor|member|template|['\"`‘“]))",
        r"too many requests",
        r"rate[_ ]limit(?:_error|ed|_exceeded| exceeded| reached)",
    ),
)
# Lines that are not about the service: what a CLI logs next to its answer, for example about
# an MCP server that wants a sign-in, notices that accompany every run of an unlisted model,
# and what Git and npm print.
_LOG_LINE = re.compile(
    r"^(?:\d{4}-\d\d-\d\dT\S+\s+(?:ERROR|WARN|INFO|DEBUG)\b|\[claude-code:[a-z_]+\]"
    r"|(?:remote|fatal): |npm (?:ERR!|error|WARN|warn)\b).*$",
    re.MULTILINE,
)


def classify_failure(*texts: Any, at: datetime | None = None, provider: str = "") -> CliFailure | None:
    """Classify the error of a failed turn from its texts, the most telling one first.

    Only what the CLI reports as an error belongs here: an answer may quote any of these
    messages. ``at`` is when it failed and ``provider`` the service it used.
    """
    for text in texts:
        failure = _classify(str(text or ""), at)
        if failure is not None:
            return replace(failure, provider=provider)
    return None


def _classify(text: str, at: datetime | None) -> CliFailure | None:
    cleaned = _LOG_LINE.sub("", text).strip()
    if not cleaned:
        return None
    # A long text quotes something, such as a request. What ended the turn stands at its
    # start or its end.
    if len(cleaned) > _MAX_TEXT:
        cleaned = f"{cleaned[:_MAX_TEXT // 2]}\n{cleaned[-_MAX_TEXT // 2:]}"
    for kind, pattern in _RULES:
        match = pattern.search(cleaned)
        if match is None:
            continue
        excerpt = " ".join(match.group().split())[:240]
        resets_at = parse_reset_time(cleaned[match.start():], at) if kind == KIND_USAGE_LIMIT else None
        return CliFailure(kind, excerpt, resets_at)
    return None


def error_text(output: str) -> str:
    """The last error in what a CLI printed: of its JSON events, or else the last plain line."""
    plain = ""
    for line in reversed(str(output or "").strip().splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            plain = plain or line.strip()
            continue
        message = _event_error(event)
        if message:
            return message
    return plain


def _event_error(event: Any) -> str:
    if not isinstance(event, dict):
        return ""
    if event.get("is_error") and isinstance(event.get("result"), str):
        return event["result"].strip()
    holders = [event.get("error"), (event.get("reason") or {}).get("error") if isinstance(event.get("reason"), dict) else None]
    for holder in holders:
        message = holder.get("message") if isinstance(holder, dict) else holder
        if isinstance(message, str) and message.strip():
            return message.strip()
    message = event.get("message")
    return message.strip() if event.get("type") == "error" and isinstance(message, str) else ""


def failure_of_turn(error_code: Any, error_message: Any, at: Any = None) -> CliFailure | None:
    """The failure of a stored turn, when its service was the reason."""
    code = str(error_code or "")
    kind, _, provider = code.removeprefix(ERROR_CODE_PREFIX).partition("@")
    if not code.startswith(ERROR_CODE_PREFIX) or kind not in FAILURE_KINDS:
        return None
    moment = None
    if isinstance(at, str) and at:
        try:
            moment = datetime.fromisoformat(at)
        except ValueError:
            moment = None
    recognised = classify_failure(error_message, at=moment)
    if recognised is None or recognised.kind != kind:
        recognised = CliFailure(kind)
    return replace(recognised, provider=provider)


_MONTHS = {
    name: index for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1,
    )
}
_CLOCK_RE = re.compile(
    r"(?:resets?|try again)(?: at| on)?\s+"
    r"(?:(?P<month>[a-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?:(?P<year>\d{4}),?\s+)?(?:at\s+)?)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)"
    r"(?:\s*\((?P<zone>[\w/+-]+)\))?",
    re.IGNORECASE,
)
_CHINESE_RESET_RE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)?)\s*(?:后)?(?:重置|刷新|恢复)")
_DURATION_RE = re.compile(r"(?:resets?|try again) in ((?:\s*\d+\s*(?:d|h|m|s)[a-z]*,?)+)", re.IGNORECASE)
_DURATION_PART_RE = re.compile(r"(\d+)\s*(d|h|m|s)", re.IGNORECASE)


def parse_reset_time(text: str, at: datetime | None = None) -> datetime | None:
    """When a limit ends, read from the notice; ``None`` when it does not say or is unclear."""
    now = at if at is not None and at.tzinfo is not None else datetime.now(timezone.utc)
    match = _DURATION_RE.search(text)
    if match is not None:
        units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        seconds = sum(int(count) * units[unit.lower()] for count, unit in _DURATION_PART_RE.findall(match.group(1)))
        try:
            return (now + timedelta(seconds=seconds)).astimezone(timezone.utc)
        except OverflowError:
            return None
    match = _CHINESE_RESET_RE.search(text)
    if match is not None:
        try:
            # Chinese services state Beijing time.
            moment = datetime.fromisoformat(match.group(1)).replace(tzinfo=timezone(timedelta(hours=8)))
        except ValueError:
            return None
        return moment.astimezone(timezone.utc)
    match = _CLOCK_RE.search(text)
    if match is None:
        return None
    return _next_clock_time(match.groupdict(), now)


def _next_clock_time(parts: Mapping[str, str | None], now: datetime) -> datetime | None:
    try:
        # Without a named zone the CLI printed the machine's own time.
        zone = ZoneInfo(parts["zone"]) if parts["zone"] else None
        local = now.astimezone(zone)
        hour = int(parts["hour"] or 0) % 12 + (12 if str(parts["half"]).lower() == "pm" else 0)
        moment = local.replace(hour=hour, minute=int(parts["minute"] or 0), second=0, microsecond=0)
        if parts["month"]:
            month = _MONTHS[parts["month"].lower()]
            moment = moment.replace(month=month, day=int(parts["day"] or 1), year=int(parts["year"] or local.year))
            if not parts["year"] and moment < local - timedelta(days=180):
                # A December notice that names a day in January.
                moment = moment.replace(year=local.year + 1)
        elif moment <= local:
            moment += timedelta(days=1)
    except (KeyError, ValueError, OSError):
        # An unknown zone (Windows may lack the database) or an impossible date.
        return None
    return moment.astimezone(timezone.utc)
