"""What a CLI said about its own failure, fit to be stored and shown to the account that asked."""

from __future__ import annotations

import re
from collections.abc import Mapping

from bot.config import _redact_log_text

# Failures without a reason of their own. Only for them does it help what the program printed as errors.
UNEXPLAINED = {"cli_failed", "incomplete_protocol"}
_MAX_TEXT = 2_000
_MAX_LINES = 10
_HIDDEN = "[REDACTED]"
_CONTROL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|[^\S\n ]|[\x00-\x09\x0b-\x1f\x7f-\x9f]")
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL", re.IGNORECASE)
_SECRETS = (
    (re.compile(r"(?i)\b(bearer\s+|basic\s+)[\w.~+/=-]{8,}"), rf"\1{_HIDDEN}"),
    # As a service quotes the key it has refused, and as JSON.
    (re.compile(r"(?i)((?:api[ _-]?key|token|secret|password|credential)s?\b[^:=\n]{0,20}[:=]\s*[\"'`]?)(?=[\w.*-]*\d)[\w.*-]{8,}"),
     rf"\1{_HIDDEN}"),
    (re.compile(r"\b(?:sk|pk|rk|ak|gsk|xai|ghp|gho|github_pat)[-_][\w-]{8,}|\bAIza[\w-]{20,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+"), _HIDDEN),
    (re.compile(r"([a-z][a-z0-9+.-]*://)[^/\s@]+@", re.IGNORECASE), r"\1"),
    (re.compile(r"(?i)([?&][\w-]*(?:key|token|secret|password|signature)=)[^&\s\"']+"), rf"\1{_HIDDEN}"),
)


def last_lines(output: str) -> str:
    """Where a program that failed says why. What it logged before is left out."""
    return "\n".join([line for line in output.splitlines() if line.strip()][-_MAX_LINES:])


def error_summary(text: str, env: Mapping[str, str]) -> str | None:
    """Without credentials, neither those of the launch nor what looks like one, and never at length."""
    text = _CONTROL.sub(" ", text.replace("\r\n", "\n"))
    for name, value in env.items():
        if len(value) >= 8 and _SECRET_NAME.search(name):
            text = text.replace(value, _HIDDEN)
    text = _redact_log_text(text)
    for pattern, shown in _SECRETS:
        text = pattern.sub(shown, text)
    text = text.strip()
    if len(text) > _MAX_TEXT:
        # A long text quotes something. What went wrong stands at its start or its end.
        text = f"{text[:_MAX_TEXT // 2].rstrip()}\n…\n{text[-_MAX_TEXT // 2:].lstrip()}"
    return text or None
