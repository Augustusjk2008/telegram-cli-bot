"""Strict parsing of model replies that must be exactly one JSON object."""

from __future__ import annotations

import json
import re
from typing import Any

_FENCED_REPLY = re.compile(r"\A```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\Z", re.DOTALL | re.IGNORECASE)


class StructuredReplyError(ValueError):
    """The reply is not the required JSON object."""


def load_json_object_reply(raw: str, *, keys: frozenset[str]) -> dict[str, Any]:
    """Return the reply object, which must have exactly ``keys``.

    A single surrounding ```json fence is tolerated; any other text around the
    object is rejected.
    """
    reply = str(raw or "").strip()
    fenced = _FENCED_REPLY.match(reply)
    if fenced:
        reply = fenced.group(1).strip()
    try:
        data = json.loads(reply)
    except ValueError:
        raise StructuredReplyError("回复不是单个 JSON 对象") from None
    if not isinstance(data, dict):
        raise StructuredReplyError("回复不是单个 JSON 对象")
    if set(data) != keys:
        raise StructuredReplyError(f"回复必须且只能包含字段 {', '.join(sorted(keys))}")
    return data
