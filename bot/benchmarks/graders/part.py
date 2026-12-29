"""Compare two parts that are lists of simple solids. Only the finished shape counts, not its construction."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator
from typing import Any

from ..contracts import GradingMaterial
from .common import InvalidAnswer, InvalidReference, Result, final_object
from .definitions import (
    BOUNDARY_OFFSET_MM, MAX_SIZE_MM, MAX_SOLIDS, PART_FACE_SAMPLES, PART_FACE_SHARE, PART_IOU, PART_SAMPLES,
)

Point = tuple[float, float, float]
Solid = dict[str, Any]
Pair = tuple[Point, Point]
_AXES = "xyz"


def _whole(value: Any) -> int:
    if type(value) is not int or abs(value) > MAX_SIZE_MM:
        raise InvalidAnswer("expected_whole_millimetres")
    return value


def _tuple(value: Any, count: int) -> tuple[int, ...]:
    if not isinstance(value, list) or len(value) != count:
        raise InvalidAnswer("invalid_solid")
    return tuple(_whole(v) for v in value)


def _solid(row: Any) -> Solid:
    if not isinstance(row, dict) or row.get("op") not in ("add", "cut"):
        raise InvalidAnswer("invalid_solid")
    solid: Solid = {"add": row["op"] == "add", "shape": row.get("shape")}
    if solid["shape"] == "box":
        a, b = _tuple(row.get("from"), 3), _tuple(row.get("to"), 3)
        solid["low"], solid["high"] = tuple(map(min, a, b)), tuple(map(max, a, b))
        flat = any(p == q for p, q in zip(a, b))
    elif solid["shape"] in ("cylinder", "prism"):
        if row.get("axis") not in ("x", "y", "z"):
            raise InvalidAnswer("invalid_solid")
        axis = _AXES.index(row["axis"])
        a, b = sorted((_whole(row.get("from")), _whole(row.get("to"))))
        i, j = (k for k in range(3) if k != axis)
        solid.update(axis=axis, i=i, j=j, a=a, b=b)
        flat = a == b
        if solid["shape"] == "cylinder":
            (p, q), size = _tuple(row.get("center"), 2), _whole(row.get("diameter"))
            solid.update(p=p, q=q, r=size / 2)
            flat = flat or size <= 0
            spans = {axis: (a, b), i: (p - size / 2, p + size / 2), j: (q - size / 2, q + size / 2)}
        else:
            outline = row.get("outline")
            if not isinstance(outline, list) or not 3 <= len(outline) <= 24:
                raise InvalidAnswer("invalid_solid")
            points = [_tuple(point, 2) for point in outline]
            solid["edges"] = list(zip(points, points[1:] + points[:1]))
            spans = {axis: (a, b), i: _range(p for p, _ in points), j: _range(q for _, q in points)}
        solid["low"], solid["high"] = (tuple(spans[k][side] for k in range(3)) for side in (0, 1))
    else:
        raise InvalidAnswer("invalid_solid")
    if flat:
        raise InvalidAnswer("flat_solid")
    return solid


def _range(values) -> tuple[int, int]:
    values = list(values)
    return min(values), max(values)


def _contains(solid: Solid, point: Point) -> bool:
    low, high = solid["low"], solid["high"]
    if not (low[0] < point[0] < high[0] and low[1] < point[1] < high[1] and low[2] < point[2] < high[2]):
        return False
    if solid["shape"] == "box":
        return True
    u, v = point[solid["i"]], point[solid["j"]]
    if solid["shape"] == "cylinder":
        return (u - solid["p"]) ** 2 + (v - solid["q"]) ** 2 < solid["r"] ** 2
    inside = False
    for (a, b), (c, d) in solid["edges"]:
        if (b > v) != (d > v) and u < a + (v - b) / (d - b) * (c - a):
            inside = not inside
    return inside


def _material(solids: list[Solid]) -> Callable[[Point], bool]:
    last_first = solids[::-1]

    def filled(point: Point) -> bool:
        # The last solid around a point decides about it.
        return next((solid["add"] for solid in last_first if _contains(solid, point)), False)

    return filled


def _spread(n: int, base: int) -> float:
    """Van der Corput: even, and the same every time."""
    value, scale = 0.0, 1.0
    while n:
        scale /= base
        value += scale * (n % base)
        n //= base
    return value


def _faces(solid: Solid) -> Iterator[list[Pair]]:
    """Points just inside and just outside every face of one solid."""
    e, count = BOUNDARY_OFFSET_MM, PART_FACE_SAMPLES
    grid = [(_spread(n, 2), _spread(n, 3)) for n in range(1, count + 1)]
    low, high = solid["low"], solid["high"]
    if solid["shape"] == "box":
        for k in range(3):
            i, j = (a for a in range(3) if a != k)
            for at, way in ((low[k], -1), (high[k], 1)):
                yield [_pair(k, i, j, at, way * e, low[i] + s * (high[i] - low[i]), low[j] + t * (high[j] - low[j])) for s, t in grid]
        return
    axis, i, j, a, b = (solid[name] for name in ("axis", "i", "j", "a", "b"))
    for at, way in ((a, -1), (b, 1)):
        spots = ((low[i] + _spread(n, 2) * (high[i] - low[i]), low[j] + _spread(n, 3) * (high[j] - low[j])) for n in range(1, 8 * count))
        middle = (a + b) / 2
        cap = [spot for spot in spots if _contains(solid, _point(axis, i, j, middle, *spot))]
        yield [_pair(axis, i, j, at, way * e, u, v) for u, v in cap[:count]]
    if solid["shape"] == "cylinder":
        side = []
        for s, t in grid:
            c, d, along = math.cos(math.tau * s), math.sin(math.tau * s), a + t * (b - a)
            side.append(tuple(_point(axis, i, j, along, solid["p"] + r * c, solid["q"] + r * d) for r in (solid["r"] - e, solid["r"] + e)))
        yield side
        return
    for (p, q), (r, s) in solid["edges"]:
        length = math.hypot(r - p, s - q)
        if length:
            nx, ny = (s - q) / length * e, (p - r) / length * e
            yield [tuple(_point(axis, i, j, a + t * (b - a), p + m * (r - p) + way * nx, q + m * (s - q) + way * ny) for way in (-1, 1))
                   for m, t in grid]


def _point(axis: int, i: int, j: int, along: float, u: float, v: float) -> Point:
    point = [0.0, 0.0, 0.0]
    point[axis], point[i], point[j] = along, u, v
    return point[0], point[1], point[2]


def _pair(axis: int, i: int, j: int, at: float, offset: float, u: float, v: float) -> Pair:
    return _point(axis, i, j, at - offset, u, v), _point(axis, i, j, at + offset, u, v)


def _matches(solids: list[Solid], mine: Callable, other: Callable) -> bool:
    """Whether the other part has every real surface that these solids give to mine."""
    for solid in solids:
        for face in _faces(solid):
            real = [pair for pair in face if mine(pair[0]) != mine(pair[1])]
            # Fewer points say nothing about a face that is almost covered.
            if len(real) >= 4 and sum(mine(p) == other(p) and mine(q) == other(q) for p, q in real) < PART_FACE_SHARE * len(real):
                return False
    return True


def part(material: GradingMaterial, text: str) -> Result:
    try:
        features = {name: [_solid(row) for row in rows] for name, rows in json.loads(material.reference)["features"].items()}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InvalidReference("invalid_part") from exc
    rows = final_object(text).get("solids")
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_SOLIDS:
        raise InvalidAnswer("expected_solids")
    solids = [_solid(row) for row in rows]
    wanted = [solid for group in features.values() for solid in group]
    right, given = _material(wanted), _material(solids)
    added = [solid for solid in (*wanted, *solids) if solid["add"]]
    low = [min(solid["low"][k] for solid in added) for k in range(3)]
    high = [max(solid["high"][k] for solid in added) for k in range(3)]
    both = either = 0
    for n in range(1, PART_SAMPLES + 1):
        point = tuple(a + _spread(n, base) * (b - a) for a, b, base in zip(low, high, (2, 3, 5)))
        a, b = right(point), given(point)
        both += a and b
        either += a or b
    share = both / either if either else 0.0
    checks = {name: _matches(group, right, given) for name, group in features.items()}
    checks["nothing_else"] = share >= PART_IOU and _matches(solids, given, right)
    result = Result.checks(checks)
    return Result(1.0 if result.passed else min(result.fraction * share, 0.99), result.passed, {**result.details, "overlap": round(share, 3)})
