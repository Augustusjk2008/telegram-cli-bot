"""The very hard questions. Hardly any answer to them is perfect, so the points say how far one came."""

from __future__ import annotations

import json
import re
from collections import Counter
from math import log2
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, final_object
from .definitions import (CENSUS_POINTS, CROSSWORD_LONG, CROSSWORD_POINTS, CROSSWORD_WORDS, KILN_POINTS, KILN_SLOPE, SCALES_EQUAL,
                          SCALES_PASS, SCALES_STEP)

_BLOCK = re.compile(r"^[ \t]*```(?:python|py)?[ \t]*\n(.*?)^[ \t]*```[ \t]*$", re.IGNORECASE | re.MULTILINE | re.DOTALL)
_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
          "eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_NUMBERS = {word: number for number, word in enumerate(_SMALL)} | {
    word + (f"-{_SMALL[one]}" if one else ""): 10 * ten + one for ten, word in enumerate(_TENS, 2) for one in range(10)}


def _reference(material: GradingMaterial) -> dict[str, Any]:
    try:
        return json.loads(material.reference)
    except ValueError as exc:
        raise InvalidReference("invalid_reference") from exc


def _firing(plan: dict[str, Any], order: str) -> int:
    """What an order costs, hour by hour as the question describes it."""
    time = cost = 0
    last = None
    for name in order:
        batch = plan["batches"][name]
        need = batch["hours"] + (plan["changeover"][last][batch["glaze"]] if last else 0)
        if time % plan["day"] + need > plan["open"]:
            time = (time // plan["day"] + 1) * plan["day"]
        time, last = time + need, batch["glaze"]
        cost += batch["weight"] * max(0, time - batch["due"])
    return cost


def kiln(material: GradingMaterial, text: str) -> Result:
    """An order of batches: whether it is allowed, whether its cost is known, and how close it is to the best one."""
    reference = _reference(material)
    try:
        plan, best = reference["plan"], reference["answer"]["cost"]
        names, before, slope = sorted(plan["batches"]), plan["before"], reference.get("slope", KILN_SLOPE)
    except (KeyError, TypeError) as exc:
        raise InvalidReference("invalid_plan") from exc
    answer = final_object(text)
    order = answer.get("order")
    if not isinstance(order, str):
        raise InvalidAnswer("expected_answer_object")
    order = "".join(order.split()).upper()
    if sorted(order) != names or any(order.index(a) > order.index(b) for a, b in before):
        return Result(0, False, {"checks": {"order": False, "cost": False}, "best": best})
    cost = _firing(plan, order)
    known = type(answer.get("cost")) is int and answer["cost"] == cost
    allowed, stated, close = KILN_POINTS
    points = allowed + stated * known + close * max(0.0, 1 - slope * (1 - best / cost))
    return Result(points / sum(KILN_POINTS), known and cost == best,
                  {"checks": {"order": True, "cost": known}, "value": cost, "best": best})


def census(material: GradingMaterial, text: str) -> Result:
    """Lines that count their own letters. Every number is held against the text as it was given."""
    reference = _reference(material)
    try:
        rules, unused = reference["rules"], set(reference["words"])
    except (KeyError, TypeError) as exc:
        raise InvalidReference("invalid_rules") from exc
    given = final_object(text).get("lines")
    if not isinstance(given, list) or not all(isinstance(line, str) for line in given) or len(given) > len(rules):
        raise InvalidAnswer("expected_answer_object")
    lines = [line.casefold().split() for line in given]
    letters = "".join(c for line in lines for word in line for c in word if c.isalpha())
    counts, rows = {}, {}
    for i, (letter, rule) in enumerate(rules.items()):
        line = lines[i] if i < len(lines) else []
        shaped = len(line) == 5 and line[0] == letter and line[1] in _NUMBERS
        words = line[2:]
        counts[letter] = shaped and _NUMBERS[line[1]] == letters.count(letter)
        rows[letter] = (
            shaped and len({*words}) == 3 and unused.issuperset(words) and words == sorted(words)
            and sum(c.isalpha() for word in line for c in word) == rule["letters"]
            and "".join(words).count(letter) == rule["own"] and words[-1].endswith(rule["last"]))
        unused.difference_update(words)
    number, numbers, line, every = CENSUS_POINTS
    right = sum(counts.values()), sum(rows.values())
    done = [value == len(rules) for value in right]
    points = number * right[0] + numbers * done[0] + line * right[1] + every * done[1]
    return Result(points / 100, all(done), {"checks": {
        **{f"number.{letter}": value for letter, value in counts.items()}, **{f"line.{letter}": value for letter, value in rows.items()}}})


def _runs(rows: list[str]) -> list[tuple[str, list[tuple[int, int]]]]:
    """The unbroken runs of two or more letters in every row, with their places."""
    return [(found[0], [(y, x) for x in range(*found.span())]) for y, row in enumerate(rows) for found in re.finditer("[a-z]{2,}", row)]


def crossword(material: GradingMaterial, text: str) -> Result:
    """A grid of words: its mistakes, the rules that it follows, and how many crossings it has against the best known one."""
    reference = _reference(material)
    try:
        words, needed, apart, best = set(reference["words"]), reference["needed"], reference["apart"], reference["best"]
        size = len(reference["answer"]["grid"])
    except (KeyError, TypeError) as exc:
        raise InvalidReference("invalid_rules") from exc
    given = final_object(text).get("grid")
    if not isinstance(given, list) or not all(isinstance(row, str) for row in given) or not 0 < len(given) <= size:
        raise InvalidAnswer("expected_answer_object")
    given += [""] * (size - len(given))
    mistakes = sum(len(row) != size for row in given)
    rows = [re.sub("[^a-z]", ".", row.casefold())[:size].ljust(size, ".") for row in given]
    across = _runs(rows)
    down = [(word, [(y, x) for x, y in cells]) for word, cells in _runs(["".join(column) for column in zip(*rows)])]
    placed: dict[str, int] = {}
    # By cell, the right words across and down.
    lies: list[dict[tuple[int, int], str]] = [{}, {}]
    for way, runs in enumerate((across, down)):
        for word, cells in runs:
            if word not in words or word in placed:
                mistakes += 1
                continue
            placed[word] = way
            lies[way].update(dict.fromkeys(cells, word))
    in_run = {cell for _, cells in (*across, *down) for cell in cells}
    mistakes += sum(c != "." and (y, x) not in in_run for y, row in enumerate(rows) for x, c in enumerate(row))
    crossed = [(lies[0][cell], lies[1][cell]) for cell in lies[0].keys() & lies[1].keys()]
    times = Counter(word for pair in crossed for word in pair)
    reached = set(list(placed)[:1])
    while more := {word for pair in crossed if reached.intersection(pair) for word in pair} - reached:
        reached |= more
    rules = {
        "connected": len(reached) == len(placed),
        "needed": all(word in placed for word in needed),
        "apart": not all(word in placed for word in apart),
        "initials": all(a[0] != b[0] for a, b in crossed),
        "long": all(times[word] >= 3 for word in placed if len(word) >= CROSSWORD_LONG),
        "balance": abs(len(placed) - 2 * sum(placed.values())) <= 1,
    }
    if len(placed) < CROSSWORD_WORDS:
        rules = dict.fromkeys(rules, False)
    rule, close, off = CROSSWORD_POINTS
    points = rule * sum(rules.values()) + close * min(1.0, max(0.0, 1.5 * len(crossed) / best - 0.5)) - off * mistakes
    return Result(max(0.0, points) / 100, points >= 100,
                  {"checks": {"runs": not mistakes, **rules}, "mistakes": mistakes, "crossings": len(crossed), "most_crossings": best})


def written_program(answer: str) -> bytes | None:
    """The last code block of an answer, or None."""
    blocks = _BLOCK.findall(answer.replace("\r\n", "\n"))
    return blocks[-1].encode("utf-8", "replace") if blocks else None


def scales(material: GradingMaterial, text: str) -> Result:
    """The loadings that a program made in a container, against those of the reference program."""
    reference = _reference(material)
    try:
        observed = json.loads(text)
        step = reference.get("step", SCALES_STEP)
        cases = {check["id"]: case for check, case in zip(reference["checks"], reference["cases"], strict=True)}
        if not observed:
            raise InvalidAnswer("expected_program")
        shares, errors = {}, {}
        for name, case in cases.items():
            seen = observed[name]
            share, error = (0.0, seen["error"]) if "error" in seen else _loading(case, seen["value"], step)
            shares[name] = round(share, 4)
            if error:
                errors[name] = str(error)[:200]
        result = sum(shares.values()) / len(shares)
    except InvalidAnswer:
        raise
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        raise InvalidReference("invalid_observations") from exc
    details: dict[str, Any] = {"checks": {name: share >= SCALES_EQUAL for name, share in shares.items()}, "cases": shares}
    if errors:
        # Cases usually fail for the same reason.
        found = Counter(errors.values())
        details["reason"] = f"{found.most_common(1)[0][0]} ({len(errors)}/{len(shares)})"
    return Result(result, result >= SCALES_PASS, details)


def _loading(case: dict[str, Any], trucks: Any, step: float) -> tuple[float, str]:
    """What one loading is worth, or why it is worth nothing."""
    weights, parts = case["weights"], case["shares"]
    if not isinstance(trucks, list) or len(trucks) != len(weights) or not all(type(t) is int and 0 <= t < len(parts) for t in trucks):
        return 0.0, "invalid loading"
    total = sum(weights)
    load = [0] * len(parts)
    for weight, truck in zip(weights, trucks):
        load[truck] += weight
    ratio = sum(abs(own - total * part / sum(parts)) for own, part in zip(load, parts)) / total / (case["reference"] / 1_000_000)
    return max(0.0, SCALES_EQUAL - step * log2(ratio)) if ratio >= 1 else 1 - (1 - SCALES_EQUAL) * ratio, ""
