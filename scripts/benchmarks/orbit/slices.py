"""Cut a drilled block of cubes with a slanted plane, and describe the cut face."""

from __future__ import annotations

from itertools import combinations, product

from .blocks import STEPS, add
from .item import Item, ending, listing, rng, value

SIDE = 5
AXES = "xyz"


def tiles(solid, level):
    """The cubes that x + y + z = level + 1/2 cuts: a triangle near a corner, or a hexagon through the middle."""
    return {c: "hexagon" if sum(c) == level - 1 else "triangle" for c in solid if level - 2 <= sum(c) <= level}


def groups(cells) -> int:
    left, count = set(cells), 0
    while left:
        queue, count = [left.pop()], count + 1
        while queue:
            cell = queue.pop()
            for step in STEPS:
                if (n := add(cell, step)) in left:
                    left.remove(n)
                    queue.append(n)
    return count


def corners_only(solid, level) -> bool:
    """Whether two parts of the cut face, or two gaps in it, meet in a single point."""
    # A point of the cut face lies on a cube edge, and up to four cubes share that edge.
    for x, y, z in product(range(-1, SIDE + 1), repeat=3):
        for k in range(3):
            i, j = [a for a in range(3) if a != k]
            around = []
            for p, q in ((0, 0), (1, 0), (1, 1), (0, 1)):
                cube = [x, y, z]
                cube[i] += p
                cube[j] += q
                around.append(tuple(cube))
            # The edge itself runs along axis k and is cut where its two ends lie on both sides of the plane.
            if sum(around[2]) != level:
                continue
            a, b, c, d = (cube in solid for cube in around)
            if a == c and b == d and a != b:
                return True
    return False


def make(seed: int) -> Item:
    r = rng("slices", seed)
    level = 7
    while True:
        tunnels = set()
        while len(tunnels) < 10:
            tunnels.add((r.choice(AXES), r.randrange(SIDE), r.randrange(SIDE)))
        solid = set()
        for cell in product(range(SIDE), repeat=3):
            if not any(tuple(v for a, v in zip(AXES, cell) if a != axis) == (p, q) for axis, p, q in tunnels):
                solid.add(cell)
        cut = tiles(solid, level)
        if corners_only(solid, level):
            continue
        around = {c for c in product(range(-3, SIDE + 3), repeat=3) if level - 2 <= sum(c) <= level}
        found = {"triangles": sum(v == "triangle" for v in cut.values()), "hexagons": sum(v == "hexagon" for v in cut.values()),
                 "pieces": groups(cut), "holes": groups(around - cut.keys()) - 1}
        if found["pieces"] >= 2 and found["holes"] >= 2 and min(sum(a == axis for a, _, _ in tunnels) for axis in AXES) >= 2:
            break
    names = {"x": "y = {} and z = {}", "y": "x = {} and z = {}", "z": "x = {} and y = {}"}
    lines = "\n".join(f"  parallel to {axis}: " + "; ".join(names[axis].format(p, q) for a, p, q in sorted(tunnels) if a == axis)
                      for axis in AXES)
    prompt = f"""A solid block of {SIDE} x {SIDE} x {SIDE} unit cubes fills the space where x, y and z lie between 0 and {SIDE}. The cube called (i, j, k) reaches from x = i to i + 1, from y = j to j + 1 and from z = k to k + 1, so i, j and k run from 0 to {SIDE - 1}.

{len(tunnels)} straight square tunnels go right through the block. Each one takes away a full row of {SIDE} cubes. A row is given by the two numbers that its cubes share:

{lines}

Now the plane x + y + z = {level}.5 cuts what is left of the block. Every cube that is still there and is hit by the plane shows a triangle or a hexagon in the cut face. Two of these belong to the same piece if they share a side.

Find:
- triangles: how many triangles the cut face consists of
- hexagons: how many hexagons
- pieces: into how many separate pieces the cut face falls
- holes: how many gaps in the cut face are completely surrounded by it. A gap that reaches the outer edge of the cut face does not count.

No two pieces and no two gaps touch each other in just a point.""" + ending({"triangles": 0, "hexagons": 0, "pieces": 0, "holes": 0})
    return Item(prompt, {name: value(n) for name, n in found.items()})
