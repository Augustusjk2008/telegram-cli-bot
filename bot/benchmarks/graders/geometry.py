"""Static, bounded OBJ checks for the machined parts. No renderer or file access."""

from __future__ import annotations

import json
import math
import random
import re
from bisect import bisect_left, bisect_right

from ..contracts import GradingMaterial
from .common import InvalidAnswer, Result
from .definitions import (
    BOUNDARY_OFFSET_MM, FEATURE_SAMPLES, MAX_BOUNDS_ERROR, MIN_FEATURE, MIN_IOU, MIN_SEGMENTS, SAMPLES,
)

Point = tuple[float, float, float]
Face = list[Point]
Box = tuple[Point, Point]
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_INDEX = re.compile(r"-?[0-9]{1,8}")
_MAX_TRIANGLES = 60_000
_MAX_WORK = 20_000_000


def _number(token: str) -> float:
    if len(token) > 48 or not _NUMBER.fullmatch(token):
        raise InvalidAnswer("invalid_coordinate")
    value = float(token)
    if not math.isfinite(value) or abs(value) > 1_000_000:
        raise InvalidAnswer("coordinate_out_of_range")
    return value


def _index(token: str, count: int) -> int:
    if not _INDEX.fullmatch(token):
        raise InvalidAnswer("invalid_obj_index")
    index = int(token)
    if not index or abs(index) > count:
        raise InvalidAnswer("obj_index_out_of_range")
    return index - 1 if index > 0 else count + index


def _vertex(token: str, vertices: list[Point], textures: int, normals: int) -> Point:
    parts = token.split("/")
    if len(parts) > 3 or not parts[-1]:
        raise InvalidAnswer("invalid_face")
    if len(parts) >= 2 and parts[1]:
        _index(parts[1], textures)
    if len(parts) == 3:
        _index(parts[2], normals)
    return vertices[_index(parts[0], len(vertices))]


def _parse(text: str) -> list[Face]:
    vertices: list[Point] = []
    faces = []
    textures = normals = triangles = 0
    if text.count("\n") > 200_000:
        raise InvalidAnswer("too_many_records")
    for line in text.split("\n"):
        if len(line) > 32768:
            raise InvalidAnswer("record_too_long")
        tokens = line.partition("#")[0].split()
        if not tokens:
            continue
        tag, *args = tokens
        if tag == "v":
            if len(args) != 3 or len(vertices) >= 60_000:
                raise InvalidAnswer("invalid_vertex")
            x, y, z = map(_number, args)
            vertices.append((x, y, z))
        elif tag in ("vt", "vn"):
            if not 1 <= len(args) <= 3 or (tag == "vn" and len(args) != 3):
                raise InvalidAnswer("invalid_attribute")
            for value in args:
                _number(value)
            textures += tag == "vt"
            normals += tag == "vn"
        elif tag == "f":
            triangles += len(args) - 2
            if not 3 <= len(args) <= 2048 or triangles > _MAX_TRIANGLES:
                raise InvalidAnswer("invalid_face_size")
            face = [_vertex(value, vertices, textures, normals) for value in args]
            # Coincident vertices can have different texture or normal indices.
            if len(set(face)) != len(face):
                raise InvalidAnswer("degenerate_face")
            faces.append(face)
        elif tag not in {"o", "g", "s", "usemtl", "mtllib"}:
            raise InvalidAnswer("unsupported_obj_record")
        # Group and material names are inert. Never follow external references.
    if not faces:
        raise InvalidAnswer("missing_faces")
    return faces


def _topology(faces: list[Face]) -> str | None:
    # At each vertex, walking from an incoming to an outgoing edge must form
    # exactly one cycle. This also catches two shells touching at a point.
    links: dict[Point, dict[Point, Point]] = {}
    for face in faces:
        for i, vertex in enumerate(face):
            incoming, outgoing = face[i-1], face[(i+1) % len(face)]
            neighbors = links.setdefault(vertex, {})
            if incoming in neighbors:
                return "non_manifold_or_flipped_edge"
            neighbors[incoming] = outgoing
    for neighbors in links.values():
        if set(neighbors) != set(neighbors.values()):
            return "open_edge"
        first = current = next(iter(neighbors))
        for steps in range(1, len(neighbors) + 1):
            current = neighbors[current]
            if current == first:
                if steps != len(neighbors):
                    return "non_manifold_vertex"
                break
    visited = set()
    stack = [next(iter(links))]
    while stack:
        vertex = stack.pop()
        if vertex not in visited:
            visited.add(vertex)
            stack.extend(links[vertex].keys() - visited)
    return None if len(visited) == len(links) else "disconnected_shells"


def _plane(face: Face) -> tuple[float, float, float, float]:
    # Newell's method handles concave n-gons from the original exports.
    a = b = c = 0.0
    x0, y0, z0 = face[-1]
    for x, y, z in face:
        a += (y0 - y) * (z0 + z)
        b += (z0 - z) * (x0 + x)
        c += (x0 - x) * (y0 + y)
        x0, y0, z0 = x, y, z
    norm = math.hypot(a, b, c)
    d = a*x0 + b*y0 + c*z0
    if norm < 1e-9 or any(abs(a*x + b*y + c*z - d) > 1e-4 * norm for x, y, z in face):
        raise InvalidAnswer("degenerate_or_nonplanar_face")
    return a, b, c, d


def _covers(face: Face, x: float, y: float) -> bool:
    inside = False
    x0, y0, _ = face[-1]
    for x1, y1, _ in face:
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            inside = not inside
        x0, y0 = x1, y1
    return inside


def _occupancy(faces: list[Face], samples: list[Point]) -> tuple[list[bool], float]:
    # Cast upward rays. Index samples by X to avoid a faces × samples matrix.
    indices = sorted(range(len(samples)), key=lambda i: samples[i][0])
    xs = [samples[i][0] for i in indices]
    inside = [False] * len(samples)
    volume = 0.0
    work = 0
    for face in faces:
        a, b, c, d = _plane(face)
        volume += d / 6
        if not c:
            continue
        fx, fy, _ = zip(*face)
        low, high = min(fy), max(fy)
        start, stop = bisect_left(xs, min(fx)), bisect_right(xs, max(fx))
        work += stop - start
        if work > _MAX_WORK:
            raise InvalidAnswer("mesh_work_limit")
        for j in range(start, stop):
            i = indices[j]
            x, y, z = samples[i]
            if low <= y <= high and (d - a*x - b*y) / c > z:
                work += len(face)
                if work > _MAX_WORK:
                    raise InvalidAnswer("mesh_work_limit")
                if _covers(face, x, y):
                    inside[i] = not inside[i]
    return inside, volume


def _features(p: dict) -> dict[str, Box]:
    w, d, h, inset = p["W"], p["D"], p["H"], p["ins"]
    cx, cy, top = p["cx"], p["cy"], h + p["hb"]
    r = p["rh"] + 2
    areas = {
        f"hole{i}{j}": ((x-r, y-r, 0.2), (x+r, y+r, h-0.2))
        for i, x in enumerate((inset, w-inset)) for j, y in enumerate((inset, d-inset))
    }
    r = p["rb"] + 2
    areas["bore"] = ((cx-r, cy-r, top-p["db"]-3), (cx+r, cy+r, top-0.2))
    r = p["R"] + 2
    areas["boss"] = ((cx-r, cy-r, h), (cx+r, cy+r, top-p["sd"]))
    a, b = p["pw"]/2 + 3, p["pd"]/2 + 3
    areas["pocket"] = ((cx-a, cy-b, 0.1), (cx+a, cy+b, p["ph"]+2))
    a, b = p["R"]+3, p["sw"]/2 + 2
    if p["rot"]:
        a, b = b, a
    areas["slot"] = ((cx-a, cy-b, top-p["sd"]-2), (cx+a, cy+b, top-0.2))
    return areas


def _probes(p: dict, name: str, box: Box, rng: random.Random) -> list[Point]:
    """Keep volume samples, then straddle each measured surface in pairs.

    Most of the slot box lies inside the bore or outside the boss. Uniform
    sampling alone barely distinguishes a shallow slot from the correct one.
    """
    lo, hi = box
    samples = [tuple(rng.uniform(a, b) for a, b in zip(lo, hi)) for _ in range(FEATURE_SAMPLES // 3)]
    cx, cy, top = p["cx"], p["cy"], p["H"] + p["hb"]
    for i in range(FEATURE_SAMPLES // 3):
        side = 1 if i % 2 else -1
        u, v = rng.uniform(-0.9, 0.9), rng.uniform(-0.9, 0.9)
        angle = rng.random() * math.tau
        for offset in (-BOUNDARY_OFFSET_MM, BOUNDARY_OFFSET_MM):
            if name.startswith("hole"):
                radius = p["rh"] + offset
                x = (lo[0] + hi[0])/2 + radius * math.cos(angle)
                y = (lo[1] + hi[1])/2 + radius * math.sin(angle)
                z = (1 + u) * p["H"]/2
            elif name == "boss":
                radius = p["R"] + offset
                x, y = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
                z = p["H"] + (1 + v) * (p["hb"] - p["sd"])/2
            elif name == "bore":
                if i % 2:
                    radius, z = p["rb"] + offset, top - (p["db"] + p["sd"])/2
                else:
                    radius, z = abs(u) * p["rb"], top - p["db"] + offset
                x, y = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
            elif name == "pocket":
                a, b = p["pw"]/2, p["pd"]/2
                x = cx + (side * (a + offset) if i % 3 == 0 else a*u)
                y = cy + (side * (b + offset) if i % 3 == 1 else b*v)
                z = p["ph"] + offset if i % 3 == 2 else p["ph"]/2
            else:
                # Probe both ends on the annulus, clear of the circular walls.
                along = side * (p["R"] + p["rb"])/2
                if i % 4 < 2:
                    across, z = u * p["sw"]/2, top - p["sd"] + offset
                else:
                    across = math.copysign(p["sw"]/2 + offset, u)
                    z = top - (1 + v) * p["sd"]/2
                dx, dy = (across, along) if p["rot"] else (along, across)
                x, y = cx + dx, cy + dy
            samples.append((x, y, z))
    return samples


def _expected(p: dict, point: Point) -> bool:
    """Analytical solid membership in the drawing's millimetre coordinates."""
    x, y, z = point
    w, d, h = p["W"], p["D"], p["H"]
    dx, dy = abs(x-p["cx"]), abs(y-p["cy"])
    radius2 = dx*dx + dy*dy
    top = h + p["hb"]
    if not (0 <= x <= w and 0 <= y <= d and 0 <= z <= top):
        return False
    if z > h and radius2 > p["R"]**2:
        return False
    if z >= top-p["db"] and radius2 <= p["rb"]**2:
        return False
    if z >= top-p["sd"] and (dx if p["rot"] else dy) <= p["sw"]/2:
        return False
    if z <= p["ph"] and dx <= p["pw"]/2 and dy <= p["pd"]/2:
        return False
    return (min(x, w-x)-p["ins"])**2 + (min(y, d-y)-p["ins"])**2 > p["rh"]**2


def _rim_segments(p: dict, vertices: set[Point]) -> dict[str, int]:
    # The lower rims are uninterrupted, including beneath the slot. Count
    # distinct angular positions, ignoring duplicate normals and unused vertices.
    k = p["ins"]
    rims = {
        f"hole{i}{j}": (cx, cy, 0, p["rh"])
        for i, cx in enumerate((k, p["W"]-k)) for j, cy in enumerate((k, p["D"]-k))
    }
    rims["bore"] = (p["cx"], p["cy"], p["H"] + p["hb"] - p["db"], p["rb"])
    rims["boss"] = (p["cx"], p["cy"], p["H"], p["R"])
    return {
        name: len({
            round(math.atan2(y-cy, x-cx), 5) for x, y, z in vertices
            if abs(z-height) < BOUNDARY_OFFSET_MM and abs(math.hypot(x-cx, y-cy)-r) < BOUNDARY_OFFSET_MM
        })
        for name, (cx, cy, height, r) in rims.items()
    }


def solid(material: GradingMaterial, text: str) -> Result:
    faces = _parse(text)
    issue = _topology(faces)
    if issue:
        return Result(0, False, {"topology": False, "reason": issue})
    p = json.loads(material.reference)
    size = (p["W"], p["D"], p["H"] + p["hb"])
    vertices = {vertex for face in faces for vertex in face}
    extents = zip(*vertices)
    error = max(max(abs(min(axis)), abs(max(axis) - length)) / length for axis, length in zip(extents, size))
    bounds = error <= MAX_BOUNDS_ERROR
    rng = random.Random(0)
    areas = _features(p)
    samples = [tuple(rng.uniform(-0.08*n, 1.08*n) for n in size) for _ in range(SAMPLES)]
    for name, box in areas.items():
        samples.extend(_probes(p, name, box, rng))
    actual, volume = _occupancy(faces, samples)
    if volume <= 0:
        return Result(0, False, {"topology": False, "reason": "inward_or_empty"})
    pairs = [(got, _expected(p, point)) for got, point in zip(actual, samples, strict=True)]
    body = pairs[:SAMPLES]
    iou = sum(a and b for a, b in body) / max(1, sum(a or b for a, b in body))
    features = {}
    for i, name in enumerate(areas):
        start = SAMPLES + i * FEATURE_SAMPLES
        features[name] = sum(a == b for a, b in pairs[start:start+FEATURE_SAMPLES]) / FEATURE_SAMPLES
    segments = _rim_segments(p, vertices)
    matched = sum(
        value >= MIN_FEATURE and (name not in segments or segments[name] >= MIN_SEGMENTS)
        for name, value in features.items()
    ) / len(features)
    return Result(
        0.4*iou + 0.4*matched + 0.1*bounds + 0.1, bounds and iou >= MIN_IOU and matched == 1,
        {"topology": True, "iou": iou, "features": features, "rim_segments": segments, "bounds_error": error},
    )
