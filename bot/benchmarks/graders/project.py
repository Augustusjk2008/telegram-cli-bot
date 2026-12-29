"""A repaired project: what its hidden checks observed, against what they should have observed."""

from __future__ import annotations

import json
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidReference, Result


def _plain(value: Any) -> str:
    """Numbers and truth values stay apart, which Python alone would call equal."""
    return json.dumps(value, sort_keys=True)


def project(material: GradingMaterial, text: str) -> Result:
    """The untouched project has nothing, and the perfect one everything. Breaking what worked costs as much as a repair gains."""
    try:
        checks = json.loads(material.reference)["checks"]
        observed = json.loads(text)
        right = {check["title"]: "value" in observed[check["id"]]
                 and _plain(observed[check["id"]]["value"]) == _plain(check["expected"]) for check in checks}
        broken = [check["title"] for check in checks if check["broken"]]
        working = [check["title"] for check in checks if not check["broken"]]
        repaired, damaged = sum(right[title] for title in broken), [title for title in working if not right[title]]
        share = max(0, repaired - len(damaged)) / len(broken)
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        raise InvalidReference("invalid_observations") from exc
    return Result(share, all(right.values()), {
        "checks": {title: right[title] for title in (*broken, *working)}, "repaired": repaired, "broken": len(broken),
        "damaged": damaged,
    })
