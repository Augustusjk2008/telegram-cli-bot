"""Short facts. A right answer earns a point, a wrong one costs a point, and no answer costs nothing."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, final_object
from .definitions import FACTS_PASS

_UNKNOWN = {"", "unknown", "notsure", "unsure", "idontknow", "dontknow", "na", "none", "null", "不知道", "不清楚", "不确定", "未知"}
_ELEMENT = re.compile(r"([A-Z][a-z]?)(\d*)")


def plain(text: str) -> str:
    """Letters and digits only, without accents, capitals and full-width forms."""
    text = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", text).casefold())
    # The marks of other scripts belong to their letters, accents of Latin ones do not.
    return "".join(c for c in text if c.isalnum())


def _atoms(text: str) -> dict[str, int] | None:
    text = "".join(unicodedata.normalize("NFKC", text).split())
    if not text or _ELEMENT.sub("", text):
        return None
    atoms: dict[str, int] = {}
    for name, count in _ELEMENT.findall(text):
        atoms[name] = atoms.get(name, 0) + int((count or "1")[:6])
    return atoms


def _right(fact: dict[str, Any], given: Any) -> bool | None:
    """None if the model did not commit itself."""
    kind, accept = fact["kind"], fact["accept"]
    if given is None or isinstance(given, str) and plain(given) in _UNKNOWN:
        return None
    if kind == "number":
        if isinstance(given, str):
            digits = given.strip()
            given = int(digits) if re.fullmatch(r"[0-9]{1,9}", digits) else None
        return type(given) is int and given in accept
    if type(given) is int:
        given = str(given)
    if not isinstance(given, str) or len(given) > 200:
        return False
    if kind == "formula":
        return _atoms(given) in [_atoms(value) for value in accept]
    if plain(given) in {plain(value) for value in accept}:
        return True
    if kind == "person":
        # The family name alone is enough, with or without any form of the given names.
        words = [plain(word) for word in given.split()]
        return plain(fact["family"]) in ("".join(words[-n:]) for n in range(1, min(len(words), 4) + 1))
    return False


def facts(material: GradingMaterial, text: str) -> Result:
    try:
        spec = json.loads(material.reference)["facts"]
        rows = {name: (fact, fact["kind"], fact["accept"]) for name, fact in spec.items()}
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidReference("invalid_facts") from exc
    answer = final_object(text)
    if not rows.keys() & answer.keys():
        raise InvalidAnswer("expected_answer_object")
    checks = {name: _right(fact, answer.get(name)) for name, (fact, _, _) in rows.items()}
    right, wrong = (sum(value is outcome for value in checks.values()) for outcome in (True, False))
    share = max(0, right - wrong) / len(checks)
    return Result(share, share >= FACTS_PASS, {"checks": checks, "right": right, "wrong": wrong})
