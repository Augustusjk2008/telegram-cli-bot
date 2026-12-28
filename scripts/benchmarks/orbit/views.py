"""Reading a technical drawing: how many cubes can hide behind three outlines."""

from __future__ import annotations

from itertools import product

from .item import Item, ending, rng, value

NX, NY, NZ = 4, 3, 4


def silhouettes(cells):
    return {(x, y) for x, y, _ in cells}, {(x, z) for x, _, z in cells}, {(y, z) for _, y, z in cells}


def largest(top, front, side):
    return {(x, y, z) for x, y, z in product(range(NX), range(NY), range(NZ))
            if (x, y) in top and (x, z) in front and (y, z) in side}


def smallest(top, front, side) -> int:
    """Level by level. The state is which places of the top view already have a cube."""
    places = sorted(top)
    best = {0: 0}
    for z in range(NZ):
        columns, rows = {x for x, k in front if k == z}, {y for y, k in side if k == z}
        usable = [i for i, (x, y) in enumerate(places) if x in columns and y in rows]
        options: dict[int, int] = {}
        for bits in range(1 << len(usable)):
            picked = [places[i] for k, i in enumerate(usable) if bits >> k & 1]
            if {x for x, _ in picked} == columns and {y for _, y in picked} == rows:
                options[sum(1 << i for k, i in enumerate(usable) if bits >> k & 1)] = len(picked)
        # More cubes than needed on a level only help if they cover something new.
        following: dict[int, int] = {}
        for state, count in best.items():
            for mask, size in options.items():
                key = state | mask
                if count + size < following.get(key, 99):
                    following[key] = count + size
        best = following
    return best[(1 << len(places)) - 1]


def make(seed: int) -> Item:
    from .draw import FAINT, INK, Sheet

    r = rng("views", seed)
    while True:
        cells = {c for c in product(range(NX), range(NY), range(NZ)) if r.random() < 0.27}
        top, front, side = silhouettes(cells)
        full = largest(top, front, side)
        if silhouettes(full) != (top, front, side) or not 9 <= len(top) <= 11 or not 9 <= len(front) <= 13 or not 7 <= len(side) <= 10:
            continue
        if any(not {x for x, z in front if z == k} for k in range(NZ)):
            continue
        sure = [c for c in full if silhouettes(full - {c}) != (top, front, side)]
        low = smallest(top, front, side)
        if 3 <= len(sure) <= 7 and len(full) - low >= 6 and low >= 10:
            break
    size, sheet = 80, Sheet(1200, 470)

    def panel(left, title, across, down, filled):
        height = len(down) * size
        base = 420 - 30 - height
        sheet.text(left + len(across) * size / 2, 40, title, 24)
        for i, name in enumerate(across):
            sheet.text(left + (i + 0.5) * size, base + height + 24, name, 22)
        for k, name in enumerate(down):
            sheet.text(left - 24, base + (k + 0.5) * size, name, 22)
            for i in range(len(across)):
                sheet.box(left + i * size, base + k * size, size, size,
                          (71, 85, 105) if filled(i, k) else "white", INK if filled(i, k) else FAINT, 2)

    columns, rows, levels = "1234", "PQR", "4321"
    panel(70, "from above", columns, rows, lambda i, k: (i, k) in top)
    panel(490, "from the front", columns, levels, lambda i, k: (i, NZ - 1 - k) in front)
    panel(900, "from the side", rows, levels, lambda i, k: (i, NZ - 1 - k) in side)
    prompt = """Unit cubes are placed in a grid with columns 1 to 4, rows P, Q and R, and levels 1 (lowest) to 4 (highest). Each position holds one cube or nothing. Cubes may float: a cube does not need another one below it.

The picture shows the outlines of the same arrangement from three directions, with the grid names along the edges. A dark square means that at least one cube lies somewhere on that line of sight. A white square means that there is none.

- max: the largest possible number of cubes.
- min: the smallest possible number of cubes.
- certain: the number of positions that hold a cube in every arrangement with these three outlines.""" + ending(
        {"max": 0, "min": 0, "certain": 0})
    return Item(prompt, {"max": value(len(full)), "min": value(low), "certain": value(len(sure))}, sheet.png(),
                [sorted(outline) for outline in (top, front, side)])
