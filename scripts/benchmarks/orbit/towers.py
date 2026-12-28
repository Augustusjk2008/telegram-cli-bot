"""Skyline: a Latin square from a few numbers that count visible towers."""

from __future__ import annotations

from itertools import permutations

from .item import Item, each, ending, rng

SIZE = 6
# How many clues stay at the edge.
CLUES = (12, 10)


def visible(row) -> int:
    count = top = 0
    for height in row:
        if height > top:
            count, top = count + 1, height
    return count


ROWS = [(row, visible(row), visible(row[::-1])) for row in permutations(range(1, SIZE + 1))]


def count(clues, limit=2) -> int:
    """Row by row, as long as every column can still be completed. Clues are {(side, index): number}."""
    def options(front, back, i):
        return [line for line, a, b in ROWS if clues.get((front, i), a) == a and clues.get((back, i), b) == b]

    rows = [options("W", "E", i) for i in range(SIZE)]
    begun = [{line[:n] for line in options("N", "S", i) for n in range(SIZE + 1)} for i in range(SIZE)]
    found = 0

    def descend(i, columns):
        nonlocal found
        if i == SIZE:
            found += 1
            return
        for row in rows[i]:
            longer = [(*column, v) for column, v in zip(columns, row)]
            if all(column in fine for column, fine in zip(longer, begun)):
                descend(i + 1, longer)
                if found >= limit:
                    return

    descend(0, [()] * SIZE)
    return found


def make(seed: int) -> Item:
    r = rng("towers", seed)
    while True:
        grid: list = []
        while len(grid) < SIZE:
            fitting = [row for row, _, _ in ROWS if all(a != b for other in grid for a, b in zip(row, other))]
            grid = [*grid, r.choice(fitting)] if fitting else []
        columns = list(zip(*grid))
        clues = {}
        for i in range(SIZE):
            clues["W", i], clues["E", i] = visible(grid[i]), visible(grid[i][::-1])
            clues["N", i], clues["S", i] = visible(columns[i]), visible(columns[i][::-1])
        if count(clues) != 1:
            continue
        for key in r.sample(sorted(clues), len(clues)):
            less = {k: v for k, v in clues.items() if k != key}
            if len(clues) > CLUES[seed] and count(less) == 1:
                clues = less
        if len(clues) == CLUES[seed]:
            break

    def edge(side):
        return "       " + "  ".join(str(clues.get((side, i), "-")) for i in range(SIZE))

    rows = [f"    {clues.get(('W', i), '-')}  " + "  ".join("." * SIZE) + f"  {clues.get(('E', i), '-')}" for i in range(SIZE)]
    frame = "\n".join([edge("N"), "", *rows, "", edge("S")])
    prompt = f"""Fill a grid of {SIZE} rows and {SIZE} columns with the heights 1 to {SIZE}, so that every height occurs exactly once in every row and exactly once in every column.

Each number is a tower of this height. A number at the edge of the grid tells how many towers can be seen from there along the row or the column: a tower is hidden if a higher one stands anywhere in front of it. A hyphen means that no number is given there.

{frame}

There is exactly one solution. Give its rows from top to bottom, each as a string of {SIZE} digits from left to right.""" + ending(
        {"rows": ["123456"] * SIZE})
    return Item(prompt, {"rows": each("".join(map(str, row)) for row in grid)})
