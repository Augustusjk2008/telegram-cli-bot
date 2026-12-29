"""Arrangements of unit cubes: how to turn, compare, grow and draw them."""

from __future__ import annotations

import math
from itertools import permutations, product

STEPS = tuple(tuple(s * (i == k) for i in range(3)) for k in range(3) for s in (1, -1))


def add(a, b):
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _even(order) -> bool:
    return sum(order[i] > order[j] for i in range(3) for j in range(i + 1, 3)) % 2 == 0


# The 24 ways to turn a cube. A mirror image is none of them.
TURNS = tuple((order, signs) for order in permutations(range(3)) for signs in product((1, -1), repeat=3)
              if (signs[0] * signs[1] * signs[2] == 1) == _even(order))


def turned(cells, turn):
    (a, b, c), (p, q, r) = turn
    return [(p * cell[a], q * cell[b], r * cell[c]) for cell in cells]


def placed(cells):
    """Moved to the corner of the grid, and sorted."""
    low = [min(axis) for axis in zip(*cells)]
    return tuple(sorted((x - low[0], y - low[1], z - low[2]) for x, y, z in cells))


def poses(cells) -> list[tuple]:
    return sorted({placed(turned(cells, turn)) for turn in TURNS})


def shape(cells) -> tuple:
    """The same for every pose of one shape."""
    return poses(cells)[0]


def mirrored(cells):
    return [(-x, y, z) for x, y, z in cells]


def chiral(cells) -> bool:
    return shape(cells) != shape(mirrored(cells))


def joined(cells) -> bool:
    cells = set(cells)
    seen, queue = set(), [next(iter(cells))]
    while queue:
        cell = queue.pop()
        if cell in seen:
            continue
        seen.add(cell)
        queue += [n for step in STEPS if (n := add(cell, step)) in cells]
    return seen == cells


def grow(r, count, box=(4, 4, 4), slim=True):
    """A connected arrangement. Slim ones avoid full 2 x 2 squares, so they read as a figure."""
    while True:
        cells = {tuple(r.randrange(n) for n in box)}
        for _ in range(400):
            if len(cells) == count:
                return sorted(cells)
            new = add(r.choice(sorted(cells)), r.choice(STEPS))
            if new in cells or not all(0 <= v < n for v, n in zip(new, box)):
                continue
            if slim and any(all(add(add(new, tuple(p * i for i in a)), tuple(q * i for i in b)) in cells
                                for p, q in ((1, 0), (0, 1), (1, 1)))
                            for a in STEPS for b in STEPS if sum(x * y for x, y in zip(a, b)) == 0):
                continue
            cells.add(new)


class Camera:
    """Parallel projection. `around` and `above` say in degrees from where the viewer looks at the origin."""

    def __init__(self, around: float, above: float, size: float, at=(0.0, 0.0)):
        a, e = math.radians(around), math.radians(above)
        self.toward = (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))
        self.right = (-math.sin(a), math.cos(a), 0.0)
        self.up = (-math.sin(e) * math.cos(a), -math.sin(e) * math.sin(a), math.cos(e))
        self.size, self.at = size, at

    def __call__(self, point):
        x, y = (sum(a * b for a, b in zip(point, axis)) for axis in (self.right, self.up))
        return self.at[0] + x * self.size, self.at[1] - y * self.size

    def depth(self, point):
        return sum(a * b for a, b in zip(point, self.toward))


def apply(matrix, v):
    return tuple(sum(a * b for a, b in zip(row, v)) for row in matrix)


SAME = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def faces(cells, camera, matrix=SAME):
    """The faces that look at the viewer, from back to front: cell, corners, normal."""
    cells = set(cells)
    outward = [(step, apply(matrix, step)) for step in STEPS]
    outward = [(step, normal) for step, normal in outward if camera.depth(normal) > 1e-9]
    # Of two cubes in one grid, the one with the nearer centre is never hidden by the other.
    for cell in sorted(cells, key=lambda c: camera.depth(apply(matrix, tuple(v + 0.5 for v in c)))):
        for step, normal in outward:
            if add(cell, step) in cells:
                continue
            k = next(i for i in range(3) if step[i])
            i, j = (k + 1) % 3, (k + 2) % 3
            corners = []
            for p, q in ((0, 0), (1, 0), (1, 1), (0, 1)):
                corner = [0, 0, 0]
                corner[k], corner[i], corner[j] = cell[k] + (step[k] > 0), cell[i] + p, cell[j] + q
                corners.append(camera(apply(matrix, corner)))
            yield cell, corners, normal


LIGHT = (0.42, 0.24, 0.87)


def tone(normal, color=(96, 165, 250)):
    # The second part keeps two sides apart that both lie in the shade.
    light = 0.45 + 0.55 * max(0.0, sum(a * b for a, b in zip(normal, LIGHT))) + 0.1 * abs(normal[0])
    return tuple(min(255, round(c * light + 40 * light)) for c in color)


def draw(sheet, cells, camera, matrix=SAME, color=(96, 165, 250), width=2.2):
    for _, corners, normal in faces(cells, camera, matrix):
        sheet.polygon(corners, tone(normal, color))
        sheet.line([*corners, corners[0], corners[1]], width=width)


def seen(cells, camera, matrix=SAME, scale=24) -> dict:
    """How much of every cube the picture shows, as a share of one full face."""
    from PIL import Image, ImageDraw

    flat = Camera(0, 0, scale)
    flat.toward, flat.right, flat.up, flat.at = camera.toward, camera.right, camera.up, (400, 400)
    image = Image.new("I", (800, 800), 0)
    pen, names = ImageDraw.Draw(image), sorted(cells)
    for cell, corners, _ in faces(cells, flat, matrix):
        pen.polygon(corners, fill=names.index(cell) + 1)
    count = [0] * (len(names) + 1)
    for value, n in _histogram(image):
        count[value] = n
    return {cell: count[i + 1] / scale ** 2 for i, cell in enumerate(names)}


def _histogram(image):
    from collections import Counter

    return Counter(image.getdata()).items()
