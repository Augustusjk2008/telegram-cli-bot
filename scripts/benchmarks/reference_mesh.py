"""Build trusted OBJ test submissions directly from the frozen part dimensions.

Construct the surfaces as rings and plate quadrants, independently of the
grader's point membership tests. No CAD installation or mesh library is needed.
"""

from __future__ import annotations

from math import asin, cos, pi, sin


def _ring(x, y, radius, *, slot, vertical):
    # Include an exact vertex at each side of the slot on both circular walls.
    cut = asin(slot / (2 * radius))
    quadrant = [cut * i / 4 for i in range(4)]
    quadrant += [cut + (pi/2 - cut) * i / 20 for i in range(20)]
    half = quadrant + [pi/2] + [pi - t for t in reversed(quadrant[1:])]
    angles = half + [pi + t for t in half]
    if vertical:
        angles = [t + pi/2 for t in angles[-24:] + angles[:-24]]
    return [(round(x + radius*cos(t), 8), round(y + radius*sin(t), 8)) for t in angles]


def _rectangle(x0, x1, y0, y1, cx, cy):
    return [(x1, cy), (x1, y1), (cx, y1), (x0, y1), (x0, cy), (x0, y0), (cx, y0), (x1, y0)]


def _quadrant(loop, i):
    n = len(loop) // 4
    return (loop + loop[:1])[i*n:(i+1)*n+1]


def reference_obj(p: dict, *, hole_segments: int = 96) -> bytes:
    vertices = {}
    faces = []

    def face(points, reverse=False):
        ids = [vertices.setdefault(point, len(vertices) + 1) for point in points]
        faces.append("f " + " ".join(map(str, reversed(ids) if reverse else ids)))

    def horizontal(loop, z, down=False):
        face([(*pt, z) for pt in loop], down)

    def wall(u, v, low, high, inward=False):
        face([(*u, low), (*v, low), (*v, high), (*u, high)], inward)

    def extrude(loop, low, high, inward=False):
        for i, v in enumerate(loop):
            wall(loop[i-1], v, low, high, inward)

    w, d, h, cx, cy = p["W"], p["D"], p["H"], p["cx"], p["cy"]
    plate = _rectangle(0, w, 0, d, cx, cy)
    extrude(plate, 0, h)
    a, b = p["pw"]/2, p["pd"]/2
    pocket = _rectangle(cx-a, cx+a, cy-b, cy+b, cx, cy)
    horizontal(pocket, p["ph"], down=True)
    extrude(pocket, 0, p["ph"], inward=True)
    outer = _ring(cx, cy, p["R"], slot=p["sw"], vertical=p["rot"])
    inner = _ring(cx, cy, p["rb"], slot=p["sw"], vertical=p["rot"])

    # Split the top and underside at the four holes. Each polygon has a
    # single perimeter and shares every boundary edge with its neighbor.
    k = p["ins"]
    angles = [i * 2 * pi / hole_segments for i in range(hole_segments)]
    quarter = hole_segments // 4
    for i, (x, y) in enumerate(((w-k, d-k), (k, d-k), (k, k), (w-k, k))):
        hole = [(x + p["rh"] * cos(t), y + p["rh"] * sin(t)) for t in angles]
        extrude(hole, 0, h, inward=True)
        hole = hole[quarter*i:] + hole[:quarter*i]
        start, corner, end = _quadrant(plate, i)
        for z, cutout in ((0, pocket), (h, outer)):
            horizontal([start, corner, end, *reversed(hole[:quarter+1])], z, down=z == 0)
            horizontal([start, hole[0], *reversed(hole[quarter:]), end, *reversed(_quadrant(cutout, i))],
                       z, down=z == 0)

    top = h + p["hb"]
    floor, slot = top - p["db"], top - p["sd"]
    horizontal(inner, floor)
    extrude(outer, h, slot)
    extrude(inner, floor, slot, inward=True)

    def height(u, v):
        offset = (u[0]+v[0])/2 - cx if p["rot"] else (u[1]+v[1])/2 - cy
        return slot if abs(offset) < p["sw"]/2 else top

    # The top annulus steps down over the slot. Join neighboring strips at
    # the four transitions, including the two short ends next to the bore.
    for i, v in enumerate(outer):
        u = outer[i-1]
        z = height(u, v)
        if z == top:
            wall(u, v, slot, top)
            wall(inner[i-1], inner[i], slot, top, inward=True)
        horizontal([u, v, inner[i], inner[i-1]], z)
        following = height(v, outer[(i+1) % len(outer)])
        if following != z:
            wall(inner[i], v, z, following)

    rows = ["v " + " ".join(map(str, point)) for point in vertices]
    return ("\n".join(rows + faces) + "\n").encode("ascii")
