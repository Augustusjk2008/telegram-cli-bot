"""Separate Gardens: a drawn maze that falls into parts, so the eye has to follow the walls."""

from __future__ import annotations

from .item import Item, chosen, each, ending, rng, value

# Columns, rows, parts, letters, and the size of a cell.
SHAPES = ((16, 10, 3, 9, 52), (26, 16, 4, 14, 52), (50, 32, 4, 18, 30))


def _parts(r, columns, rows, count):
    """A forest: every cell belongs to one part, and there is exactly one way between two cells of a part."""
    cells = [(row, col) for row in range(rows) for col in range(columns)]
    part = {cell: i for i, cell in enumerate(r.sample(cells, count))}
    active, open_ = list(part), set()
    while active:
        # Mostly the newest cell, which makes long and winding ways.
        at = len(active) - 1 if r.random() < 0.75 else r.randrange(len(active))
        row, col = active[at]
        free = [c for c in ((row + 1, col), (row - 1, col), (row, col + 1), (row, col - 1))
                if 0 <= c[0] < rows and 0 <= c[1] < columns and c not in part]
        if not free:
            active.pop(at)
            continue
        new = r.choice(free)
        part[new] = part[row, col]
        open_.add(frozenset(((row, col), new)))
        active.append(new)
    return part, open_


def way(open_, start, goal) -> list:
    trail = {start: None}
    queue = [start]
    for cell in queue:
        for row, col in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            new = (cell[0] + row, cell[1] + col)
            if frozenset((cell, new)) in open_ and new not in trail:
                trail[new] = cell
                queue.append(new)
    path = [goal]
    while path[-1] != start:
        path.append(trail[path[-1]])
    return path[::-1]


def make(seed: int) -> Item:
    from .draw import DASHED, SOLID, Sheet

    r = rng("maze", seed)
    columns, rows, count, size, cell = SHAPES[seed]
    while True:
        part, open_ = _parts(r, columns, rows, count)
        sizes = [list(part.values()).count(i) for i in range(count)]
        if min(sizes) < columns * rows // (count * 2):
            continue
        start = r.choice([c for c in part if part[c] == 0])
        goals = [c for c in part if part[c] == 0 and c != start]
        far = max(goals, key=lambda c: len(way(open_, start, c)))
        path = way(open_, start, far)
        if len(path) < columns + rows:
            continue
        # Some letters lie on the way, some in dead ends beside it, and the rest in the other parts.
        on = r.sample(path[2:-2], 3 if seed == 0 else 4)
        beside = [c for c in goals if c not in path]
        inside = r.sample(beside, 1 if seed == 0 else 2) if len(beside) >= 2 else []
        outside = r.sample([c for c in part if part[c]], size - len(on) - len(inside) - 1)
        if inside and len({part[c] for c in outside}) == count - 1:
            break
    names = r.sample("ABCDEFGHJKLMNPRTUVXYZ", size)
    places = dict(zip([far, *on, *inside, *outside], names))
    order = [places[c] for c in path if c in places]
    sheet = Sheet(columns * cell + 60, rows * cell + 60)
    for row in range(rows + 1):
        for col in range(columns):
            if row in (0, rows) or frozenset(((row - 1, col), (row, col))) not in open_:
                sheet.line([(30 + col * cell, 30 + row * cell), (30 + (col + 1) * cell, 30 + row * cell)], width=4)
    for col in range(columns + 1):
        for row in range(rows):
            if col in (0, columns) or frozenset(((row, col - 1), (row, col))) not in open_:
                sheet.line([(30 + col * cell, 30 + row * cell), (30 + col * cell, 30 + (row + 1) * cell)], width=4)
    sheet.circle(30 + (start[1] + 0.5) * cell, 30 + (start[0] + 0.5) * cell, min(14, cell // 2 - 3), DASHED, DASHED)
    for (row, col), name in places.items():
        sheet.text(30 + (col + 0.5) * cell, 30 + (row + 0.5) * cell, name, min(28, cell - 4), SOLID)
    prompt = f"""The picture shows a maze from above. The black lines are walls that cannot be crossed. An orange dot marks the start, and the blue letters mark places on the floor. Letters are no obstacles. The maze consists of several parts that are completely separated by walls.

1. reach: which letters can be reached from the orange dot?
2. way: follow the way from the orange dot to {places[far]}. It is the only one that does not turn back. Which letters lie on this way? Give them in the order in which they are passed, with {places[far]} as the last one.
3. cells: how many cells does this way have? The maze is built from a grid of {columns} by {rows} equal square cells. Count the cell with the orange dot and the cell with {places[far]} as well.""" + ending(
        {"reach": ["A", "B"], "way": ["A", "B"], "cells": 0})
    source = [start, sorted([row, col, name] for (row, col), name in places.items()), sorted(sorted(pair) for pair in open_)]
    return Item(prompt, {"reach": chosen([n for c, n in places.items() if part[c] == 0]), "way": each(order),
                         "cells": value(len(path))}, sheet.png(256 if cell < 52 else 64), source)
