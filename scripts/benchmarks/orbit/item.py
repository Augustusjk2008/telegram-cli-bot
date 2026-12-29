"""What every generator returns, and the ending that all prompts share."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from random import Random
from typing import Any


@dataclass
class Item:
    prompt: str
    fields: dict[str, dict]
    image: bytes | None = None
    # The logical content, for a second question about the same problem.
    source: Any = field(default=None, repr=False)
    # A question that asks to build something is checked by rules instead of by named answers.
    grader: str = "fields"
    reference: dict | None = field(default=None, repr=False)


# The hard version of an older family has the seed after its earlier questions.
HARD = {"machine": 3, "conflict": 3, "threads": 3, "circuit": 3, "revisions": 3, "policy": 4, "records": 3}


def value(*accept) -> dict:
    return {"shape": "value", "accept": list(accept)}


def each(items) -> dict:
    """Every position counts by itself."""
    return {"shape": "each", "accept": [list(items)]}


def chosen(*accept) -> dict:
    """Sets, in any order. Several sets may be right."""
    return {"shape": "set", "accept": [sorted(items) for items in accept]}


def rng(family: str, seed: int) -> Random:
    return Random(f"orbit/{family}/{seed}/1.0.0")


def ending(example: dict) -> str:
    return (
        "\n\nWork this out by reasoning alone. Do not run code or use any tool.\n"
        "Finish with one final line that holds a JSON object in exactly this form "
        "(the values here only show the format):\nANSWER: " + json.dumps(example)
    )


def listing(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
