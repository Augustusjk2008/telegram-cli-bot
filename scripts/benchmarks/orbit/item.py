"""What every generator returns, and the ending that all prompts share."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from random import Random
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo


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
    # Work with tools: which ones, the files as a ZIP, the source of the hidden checks.
    tool_policy: str = "no_tools"
    project: bytes | None = field(default=None, repr=False)
    checks: bytes | None = field(default=None, repr=False)
    # Without it, the build decides.
    seconds: int | None = None
    # How long this variant of the question is, in thousands of tokens, if it comes in several lengths.
    level: int | None = None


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


def bundle(files: Mapping[str, bytes], compress: bool = False) -> bytes:
    """A ZIP that depends on nothing but the files. Compressed, it also depends on zlib."""
    out = io.BytesIO()
    kind = ZIP_DEFLATED if compress else ZIP_STORED
    with ZipFile(out, "w", kind, compresslevel=9) as archive:
        for name in sorted(files):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = kind, 0o100644 << 16
            archive.writestr(info, files[name])
    return out.getvalue()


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
