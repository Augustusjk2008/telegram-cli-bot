"""Find a connected body of a given size with three given outlines. Any correct body counts."""

from __future__ import annotations

from itertools import product

from .blocks import STEPS, add, joined
from .item import Item, ending, rng

# Side of the grid, and how many more cubes than the largest outline the body may need.
LEVELS = ((4, 3), (5, 5))


def outlines(cells):
    return {(x, y) for x, y, _ in cells}, {(x, z) for x, _, z in cells}, {(y, z) for _, y, z in cells}


def thin(r, cells, goal):
    """Take cubes away as long as the outlines and the connection stay."""
    cells, before = set(cells), None
    while cells != before:
        before = set(cells)
        for cell in r.sample(sorted(cells), len(cells)):
            rest = cells - {cell}
            if outlines(rest) == goal and joined(rest):
                cells = rest
    return cells


def smallest(r, start, goal, box, rounds):
    """Thin out again and again after adding some cubes. The result is small, not proven smallest."""
    best = current = thin(r, start, goal)
    room = {c for c in product(*map(range, box)) if (c[0], c[1]) in goal[0] and (c[0], c[2]) in goal[1] and (c[1], c[2]) in goal[2]}
    for _ in range(rounds):
        more = set(current)
        for _ in range(r.randint(2, 6)):
            around = sorted({n for c in more for s in STEPS if (n := add(c, s)) in room} - more)
            if around:
                more.add(r.choice(around))
        current = thin(r, more, goal)
        if len(current) <= len(best):
            best = current
        else:
            current = best
    return best


def make(seed: int) -> Item:
    r = rng("shadow", seed)
    n, extra = LEVELS[seed]
    box = (n, n, n)
    while True:
        cells = {tuple(r.randrange(v) for v in box)}
        while len(cells) < n * n:
            new = add(r.choice(sorted(cells)), r.choice(STEPS))
            if all(0 <= v < n for v in new):
                cells.add(new)
        goal = outlines(cells)
        sizes = [len(g) for g in goal]
        if min(sizes) < n * n * 0.45 or max(sizes) > n * n * 0.72 or any(len({p[k] for p in g}) < n for g in goal for k in (0, 1)):
            continue
        best = smallest(r, cells, goal, box, 200)
        if len(best) <= max(sizes) + extra:
            break
    top, front, side = goal

    def grid(filled, down):
        return ["  " + "".join("#" if filled(i, k) else "." for i in range(n)) for k in down]

    levels = range(n - 1, -1, -1)
    prompt = f"""Find a body made of exactly {len(best)} unit cubes at positions [x, y, z] with x, y and z from 0 to {n - 1}. The cubes must be connected through full faces: from every cube you can reach every other one by stepping between cubes that share a face. Cubes may hang in the air as long as the body is connected.

Its outlines are given from three directions. # means that at least one cube lies on that line of sight, and . means that there is none.

Seen along z. The first row is y = 0, and each row runs from x = 0 to x = {n - 1}:
{chr(10).join(grid(lambda i, k: (i, k) in top, range(n)))}

Seen along y. The first row is z = {n - 1}, the last one z = 0, and each row runs from x = 0 to x = {n - 1}:
{chr(10).join(grid(lambda i, k: (i, k) in front, levels))}

Seen along x. The first row is z = {n - 1}, the last one z = 0, and each row runs from y = 0 to y = {n - 1}:
{chr(10).join(grid(lambda i, k: (i, k) in side, levels))}

Any body that meets all conditions counts. Give the positions of all its cubes.""" + ending({"cubes": [[0, 0, 0], [0, 0, 1]]})
    return Item(prompt, {}, grader="outlines", reference={
        "answer": {"cubes": sorted(map(list, best))}, "size": n, "count": len(best),
        "outlines": {name: sorted(map(list, g)) for name, g in zip(("along_z", "along_y", "along_x"), goal)}})
