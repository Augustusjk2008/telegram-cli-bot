"""Answers that build something. Every solution that keeps the rules counts, not only the one in the key.

All of them name whole numbers in one final JSON object. A wrong shape of the answer is a format error;
a cube outside the body, a piece too many or a step into nothing is only wrong.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from itertools import permutations, product
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, final_object
from .definitions import MAX_CELLS, TURN_LIMIT, TURN_ZERO

Cell = tuple[int, int, int]
STEPS: dict[str, Cell] = {
    "R": (1, 0, 0), "L": (-1, 0, 0), "B": (0, 1, 0), "F": (0, -1, 0), "U": (0, 0, 1), "D": (0, 0, -1),
}


def _reference(material: GradingMaterial, *names: str) -> list[Any]:
    try:
        spec = json.loads(material.reference)
        return [spec[name] for name in names]
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidReference("invalid_reference") from exc


def cells_of(value: Any) -> list[Cell]:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_CELLS:
        raise InvalidAnswer("expected_cubes")
    for cell in value:
        if not isinstance(cell, list) or len(cell) != 3 or any(type(v) is not int or abs(v) > 99 for v in cell):
            raise InvalidAnswer("expected_cubes")
    return [(x, y, z) for x, y, z in value]


def _add(a: Cell, b: Cell) -> Cell:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _corner(cells: Iterable[Cell]) -> frozenset[Cell]:
    cells = list(cells)
    x, y, z = (min(axis) for axis in zip(*cells))
    return frozenset((a - x, b - y, c - z) for a, b, c in cells)


def _poses(cells: list[Cell]) -> set[frozenset[Cell]]:
    """All positions after turning. A turn has determinant 1, a mirror image has not."""
    found = set()
    for order in permutations(range(3)):
        even = sum(order[i] > order[j] for i in range(3) for j in range(i + 1, 3)) % 2 == 0
        for p, q, r in product((1, -1), repeat=3):
            if (p * q * r == 1) == even:
                found.add(_corner((p * c[order[0]], q * c[order[1]], r * c[order[2]]) for c in cells))
    return found


def _joined(cells: set[Cell]) -> bool:
    seen: set[Cell] = set()
    queue = [next(iter(cells))]
    while queue:
        cell = queue.pop()
        if cell not in seen:
            seen.add(cell)
            queue += [n for step in STEPS.values() if (n := _add(cell, step)) in cells]
    return seen == cells


def pieces(material: GradingMaterial, text: str) -> Result:
    """Every piece that lies inside the body, in a turned position and free of earlier pieces, counts by itself."""
    body, given = _reference(material, "body", "pieces")
    answer = final_object(text)
    if not given.keys() & answer.keys():
        raise InvalidAnswer("expected_answer_object")
    free = {tuple(cell) for cell in body}
    checks = {}
    for name, cells in given.items():
        try:
            put = cells_of(answer.get(name))
        except InvalidAnswer:
            put = []
        fits = len(put) == len(cells) and len(set(put)) == len(put) and free.issuperset(put)
        checks[name] = fits and _corner(put) in _poses([(x, y, z) for x, y, z in cells])
        if checks[name]:
            free -= set(put)
    return Result.checks(checks)


def chain(material: GradingMaterial, text: str) -> Result:
    """Credit for the cubes up to the first mistake."""
    box, links = _reference(material, "box", "links")
    answer = final_object(text)
    steps, start = answer.get("steps"), cells_of([answer.get("start")])[0]
    if not isinstance(steps, str) or len(steps) > MAX_CELLS:
        raise InvalidAnswer("expected_steps")
    steps = "".join(steps.upper().split())
    if set(steps) - STEPS.keys():
        raise InvalidAnswer("expected_steps")

    def inside(cell: Cell) -> bool:
        return all(0 <= v < n for v, n in zip(cell, box, strict=True))

    total, used = math.prod(box), [start] if inside(start) else []
    for i, step in enumerate(steps if used else ""):
        cell = _add(used[-1], STEPS[step])
        if i:
            before, way = STEPS[steps[i - 1]], STEPS[step]
            straight, corner = way == before, not any(a and b for a, b in zip(way, before))
            if i > len(links) or not (straight if links[i - 1] == "S" else corner):
                break
        if not inside(cell) or cell in used:
            break
        used.append(cell)
    done = len(used) == total and len(steps) == total - 1
    # A single cube is no achievement.
    return Result(1.0 if done else max(0, len(used) - 2) / total, done, {"checks": {"chain": done}, "cubes": len(used)})


def outlines(material: GradingMaterial, text: str) -> Result:
    size, count, goal = _reference(material, "size", "count", "outlines")
    cells = cells_of(final_object(text).get("cubes"))
    body = set(cells)
    views = {"along_z": (0, 1), "along_y": (0, 2), "along_x": (1, 2)}
    inside = all(0 <= v < size for cell in body for v in cell)
    checks = {
        "cube_count": len(cells) == len(body) == count, "connected": inside and _joined(body),
        **{name: {(c[i], c[k]) for c in body} == {tuple(p) for p in goal[name]} for name, (i, k) in views.items()},
    }
    result = Result.checks(checks)
    # The first two are true for any bar of cubes, so they earn nothing alone.
    return result if result.passed else Result(sum(checks[name] for name in views) / 4, False, result.details)


def cubes(material: GradingMaterial, text: str) -> Result:
    """The share of cubes that both the answer and the body have, of those that at least one has."""
    body = {tuple(cell) for cell in _reference(material, "cubes")[0]}
    cells = cells_of(final_object(text).get("cubes"))
    found = set(cells)
    same = found == body and len(cells) == len(found)
    share = len(found & body) / len(found | body)
    return Result(1.0 if same else min(share, 0.99), same, {
        "checks": {"cubes": same}, "missing": len(body - found), "extra": len(found - body)})


Matrix = list[list[float]]


def _matrix(turn: dict[str, int]) -> Matrix:
    """About x, then about y, then about z, all fixed and counterclockwise for a viewer in front of the arrow."""
    (cx, sx), (cy, sy), (cz, sz) = ((math.cos(math.radians(turn[a])), math.sin(math.radians(turn[a]))) for a in "xyz")
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def turn(material: GradingMaterial, text: str) -> Result:
    """The angle between the right and the given orientation. Different angles can describe the same turn."""
    right = _reference(material, "turn")[0]
    answer = final_object(text)
    given = {axis: answer.get(axis) for axis in "xyz"}
    if any(type(v) is not int or abs(v) > 3600 for v in given.values()):
        raise InvalidAnswer("expected_angles")
    a, b = _matrix(right), _matrix(given)
    trace = sum(a[i][k] * b[i][k] for i in range(3) for k in range(3))
    off = math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1) / 2))))
    passed = off <= TURN_LIMIT
    share = 1.0 if passed else max(0.0, 1 - off / TURN_ZERO)
    return Result(share, passed, {"checks": {"turn": passed}, "off_degrees": round(off, 1)})
