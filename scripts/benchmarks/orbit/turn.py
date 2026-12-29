"""One body before and after a turn in space. Which turn was it?"""

from __future__ import annotations

import math

from .blocks import Camera, draw, grow, poses, seen
from .item import Item, ending, rng

CAMERA = (-62, 24)
# Steps of the angles, and about how many axes the body turns.
LEVELS = ((90, 2), (45, 2), (15, 3))


def matrix(angles):
    """First about x, then about y, then about z. The axes stay where they are."""
    result = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    for k, angle in enumerate(angles):
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        i, j = (k + 1) % 3, (k + 2) % 3
        turn = [[float(a == b) for b in range(3)] for a in range(3)]
        turn[i][i], turn[i][j], turn[j][i], turn[j][j] = c, -s, s, c
        result = tuple(tuple(sum(turn[a][k] * result[k][b] for k in range(3)) for b in range(3)) for a in range(3))
    return result


def make(seed: int) -> Item:
    from .draw import DASHED, INK, SOLID, Sheet

    r = rng("turn", seed)
    step, axes = LEVELS[seed]
    camera = Camera(*CAMERA, 1)
    while True:
        cells = grow(r, 7, (3, 3, 3))
        if len(poses(cells)) < 24 or any(len({c[k] for c in cells}) < 2 for k in range(3)):
            continue
        angles = [0, 0, 0]
        for k in r.sample(range(3), axes):
            angles[k] = r.randrange(step, 360, step)
        if seed and all(a % 90 == 0 for a in angles) or seed == 2 and any(a % 45 == 0 for a in angles):
            continue
        after = matrix(angles)
        if min(seen(cells, camera).values()) >= 0.3 and min(seen(cells, camera, after).values()) >= 0.25:
            break
    sheet = Sheet(1480, 800)
    middle = [sum(c[k] + 0.5 for c in cells) / len(cells) for k in range(3)]
    for k, title in enumerate(("before", "after")):
        turned = matrix(angles) if k else matrix((0, 0, 0))
        view = Camera(*CAMERA, 118)
        x, y = view([sum(a * b for a, b in zip(row, middle)) for row in turned])
        view.at = (370 + 740 * k - x, 420 - y)
        draw(sheet, cells, view, turned)
        sheet.text(370 + 740 * k, 36, title, 28)
    # The axes, away from the bodies.
    view = Camera(*CAMERA, 96, (740, 690))
    for axis, name, color in (((1, 0, 0), "x", DASHED), ((0, 1, 0), "y", SOLID), ((0, 0, 1), "z", INK)):
        tip = view(axis)
        sheet.line([view((0, 0, 0)), tip], color, 5)
        ux, uy = tip[0] - view.at[0], tip[1] - view.at[1]
        length = math.hypot(ux, uy)
        ux, uy = ux / length, uy / length
        sheet.polygon([(tip[0] + 14 * ux, tip[1] + 14 * uy), (tip[0] - 8 * uy, tip[1] + 8 * ux), (tip[0] + 8 * uy, tip[1] - 8 * ux)], color)
        sheet.text(tip[0] + 32 * ux, tip[1] + 32 * uy, name, 26, color)
    prompt = f"""The picture shows the same rigid body, built from 7 equal cubes, before and after it was turned in space. The viewer and the axes x, y and z in the middle are the same both times. Each arrow points along the positive direction of its axis: x and y lie level, and z points straight up. In both pictures every cube can be seen at least partly.

The body was turned first about the x axis by the angle x, then about the y axis by the angle y, and then about the z axis by the angle z. The axes stay fixed in space and do not move with the body. A positive angle is counterclockwise for someone who looks against the arrow, so that the arrow points at them. For example, 90 degrees about z turns the direction of x into the direction of y.

All three angles are multiples of {step} degrees, and an angle may be 0. Different angles can lead to the same final position. Any answer that leads to the position in the picture counts. The place of the body in the picture has no meaning, only how it is turned.""" + ending({"x": 0, "y": 90, "z": 180})
    turn = dict(zip("xyz", angles))
    moved = [[round(sum(a * (v + 0.5) for a, v in zip(row, c)), 6) for row in after] for c in cells]
    return Item(prompt, {}, sheet.png(128), grader="turn", reference={"answer": turn, "turn": turn},
                source={"before": [[v + 0.5 for v in c] for c in cells], "after": moved, "step": step})
