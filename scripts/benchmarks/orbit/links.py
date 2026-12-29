"""Closed wire loops in space: which of them hold each other, and how often."""

from __future__ import annotations

from itertools import combinations

from .item import Item, ending, rng, value

NAMES = "ABCDE"
SIDE = 9
# Loops, corners that are joined by axis-parallel wire, pairs that are linked, largest linking number.
LEVELS = ((3, 3, 2, 1), (5, 4, 5, 2))


def loop(r, corners):
    """The corner points of a closed wire that only runs parallel to the axes."""
    while True:
        stops = [tuple(r.randrange(SIDE + 1) for _ in range(3)) for _ in range(corners)]
        points = []
        for a, b in zip(stops, stops[1:] + stops[:1]):
            here = list(a)
            for k in r.sample(range(3), 3):
                if here[k] != b[k]:
                    points.append(tuple(here))
                    here[k] = b[k]
        n = len(points)
        straight = [i for i in range(n) if _way(points[i - 1], points[i]) == _way(points[i], points[(i + 1) % n])
                    or _way(points[i - 1], points[i]) == tuple(-v for v in _way(points[i], points[(i + 1) % n]))]
        if not straight and n >= corners * 3 - 1:
            return points


def _way(a, b):
    return tuple((q > p) - (q < p) for p, q in zip(a, b))


def sides(points):
    return list(zip(points, points[1:] + points[:1]))


def touching(s, t) -> bool:
    """Whether two axis-parallel pieces of wire share a point."""
    return all(max(min(a[k], b[k]) for a, b in (s, t)) <= min(max(a[k], b[k]) for a, b in (s, t)) for k in range(3))


def clean(points) -> bool:
    """No loop touches itself."""
    wires = sides(points)
    n = len(wires)
    return not any(touching(wires[i], wires[j]) for i, j in combinations(range(n), 2) if (j - i) % n not in (1, n - 1))


def linking(p, q) -> int:
    """Signed crossings where p runs above q, seen along a slightly tilted z axis."""
    # A tilt too small to pass a grid point, and different in x and y, so that no two wires hide each other.
    ex, ey = 1 / 97, 1 / 1009
    flat = [[(x + ex * z, y + ey * z, z) for x, y, z in points] for points in (p, q)]
    total = 0
    for a, b in sides(flat[0]):
        for c, d in sides(flat[1]):
            u, v = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
            det = u[0] * v[1] - u[1] * v[0]
            if abs(det) < 1e-12:
                continue
            w = (c[0] - a[0], c[1] - a[1])
            s, t = (w[0] * v[1] - w[1] * v[0]) / det, (w[0] * u[1] - w[1] * u[0]) / det
            if 0 < s < 1 and 0 < t < 1 and a[2] + s * (b[2] - a[2]) > c[2] + t * (d[2] - c[2]):
                total += 1 if det > 0 else -1
    return total


def make(seed: int) -> Item:
    r = rng("links", seed)
    count, corners, pairs, most = LEVELS[seed]
    while True:
        loops: list = []
        while len(loops) < count:
            new = loop(r, corners)
            # A loop that holds none of the earlier ones comes last, or there would be too few links.
            if clean(new) and not any(touching(s, t) for old in loops for s in sides(new) for t in sides(old)) and (
                    len(loops) in (0, count - 1) or any(linking(new, old) for old in loops)):
                loops.append(new)
        found = {f"{NAMES[i]}{NAMES[j]}": abs(linking(loops[i], loops[j])) for i, j in combinations(range(count), 2)}
        if sum(map(bool, found.values())) == pairs and max(found.values()) == most:
            break
    wires = "\n".join(f"  {name}: " + " - ".join(f"({x},{y},{z})" for x, y, z in points) for name, points in zip(NAMES, loops))
    prompt = f"""{count} closed loops of thin wire hang in space. Each one runs in straight lines from corner to corner in the order given, and from the last corner back to the first one. All corners have whole-number coordinates (x, y, z). No two loops touch, and no loop touches itself.

{wires}

For every pair of loops, find how often they are linked. This is the absolute value of their linking number: give both loops a direction, look at them from any side where all crossings are clear, and take only the crossings where the first loop passes in front of the second one. Count +1 for each of them where the front wire has to be turned counterclockwise (by less than 180 degrees) to point the same way as the wire behind it, and -1 where it has to be turned clockwise. The absolute value of the sum is the same from every side. It is 0 for two loops that lie apart from each other.

Name every pair by its two letters.""" + ending({name: 0 for name in list(found)[:3]})
    return Item(prompt, {name: value(n) for name, n in found.items()})
