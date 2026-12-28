"""Deterministic text, instruction and image-answer scoring."""

from __future__ import annotations

import json
import re
import unicodedata
from decimal import Decimal, localcontext

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, strict_json
from .definitions import TICKS

_MARKER = re.compile(r"\bANSWER:", re.IGNORECASE | re.ASCII)
_INTEGER = re.compile(r"[+-]?[0-9]+")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")


def _fields(text: str, count: int, pattern: re.Pattern[str]) -> list[str]:
    # Reasoning can precede the required single final answer line.
    final = text.rstrip(" \t\n").rpartition("\n")[2].lstrip(" \t")
    if not _MARKER.match(final) or len(_MARKER.findall(text)) != 1:
        raise InvalidAnswer("expected_single_final_answer")
    values = [item.strip(" \t") for item in final.partition(":")[2].split(",")]
    if len(values) != count or any(len(v) > 32 or not pattern.fullmatch(v) for v in values):
        raise InvalidAnswer("invalid_number_list")
    return values


def numbers(material: GradingMaterial, text: str) -> Result:
    expected = [int(v) for v in material.reference.decode().removeprefix("ANSWER: ").split(",")]
    values = [int(v) for v in _fields(text, len(expected), _INTEGER)]
    if material.question.family == "tangle" and any(not 1 <= v <= len(expected) for v in values):
        raise InvalidAnswer("invalid_endpoint")
    return Result.checks({str(i): a == b for i, (a, b) in enumerate(zip(values, expected, strict=True), 1)})


def dials(material: GradingMaterial, text: str) -> Result:
    if not material.parameters:
        raise InvalidReference("missing_readings")
    readings = json.loads(material.parameters, parse_float=Decimal)
    values = _fields(text, len(readings), _DECIMAL)
    # Preserve the unrounded coordinates. One tick is exactly 1/40 of each scale.
    with localcontext() as context:
        context.prec = 64
        return Result.checks({
            str(i): abs(Decimal(value) - reading) * TICKS <= scale
            for i, (value, (reading, scale)) in enumerate(zip(values, readings, strict=True), 1)
        })


def relevance(material: GradingMaterial, text: str) -> Result:
    text = text.removesuffix("\n")
    if "\n" in text:
        raise InvalidAnswer("expected_single_line")
    answer = strict_json(text)
    if (not isinstance(answer, dict) or list(answer) != ["ids", "net"]
            or type(answer["net"]) is not int or not isinstance(answer["ids"], list)
            or any(not isinstance(key, str) or not re.fullmatch(r"P[0-9]{2}", key) for key in answer["ids"])):
        raise InvalidAnswer("invalid_relevance_object")
    reference = json.loads(material.reference)
    return Result.checks({key: answer[key] == reference[key] for key in ("ids", "net")})


# Extract constraints from the pinned prompts. A valid poem need not resemble the example.
_LINE = re.compile(
    r'Line ([0-9]+) has exactly ([0-9]+) words, word ([0-9]+) is "([a-z]+)", '
    r'and the letter "([a-z])" appears nowhere in the line\.'
)
_COMMAS = re.compile(r"Lines ([0-9, ]+) each contain exactly one comma")
_END = re.compile(r"The last word of line ([0-9]+) has exactly ([0-9]+) letters")


def _words(line: str) -> list[str]:
    if any(char.isspace() and char != " " or unicodedata.category(char).startswith("C") for char in line):
        raise InvalidAnswer("expected_space_separator")
    words = []
    for token in line.split(" "):
        if token:
            word = token.strip(".,!?;:'\"()[]{}‘’“”…—–-")
            if not any(c.isalpha() for c in word):
                raise InvalidAnswer("invalid_word")
            words.append(word)
    if not words:
        raise InvalidAnswer("empty_line")
    return words


def lines(material: GradingMaterial, text: str) -> Result:
    prompt = material.prompt
    rules = _LINE.findall(prompt)
    commas = _COMMAS.search(prompt)
    end = _END.search(prompt)
    if len(rules) != 9 or not commas or not end:
        raise InvalidReference("invalid_line_rules")
    reply = unicodedata.normalize("NFC", text.removesuffix("\n")).split("\n")
    if len(reply) != len(rules):
        raise InvalidAnswer("line_count")
    words = [_words(line) for line in reply]
    checks = {"line_count": True}
    for number, count, position, target, forbidden in rules:
        i = int(number) - 1
        checks[f"line_{number}"] = (
            len(words[i]) == int(count) and words[i][int(position) - 1].casefold() == target
            and forbidden not in reply[i].casefold()
        )
    marked = {int(part) for part in commas[1].split(",")}
    checks["commas"] = all(line.count(",") == int(i in marked) for i, line in enumerate(reply, 1))
    final = words[int(end[1]) - 1][-1]
    checks["last_word"] = sum(c.isalpha() for c in final) == int(end[2])
    checks["no_digits"] = not any(c.isdigit() for c in text)
    return Result.checks(checks)
