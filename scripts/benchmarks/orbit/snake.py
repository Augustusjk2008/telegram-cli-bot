"""Fold a chain of cubes on an elastic string into a block. Any correct folding counts."""

from __future__ import annotations

from itertools import product

from .blocks import add
from .item import Item, ending, rng

MOVES = {"R": (1, 0, 0), "L": (-1, 0, 0), "B": (0, 1, 0), "F": (0, -1, 0), "U": (0, 0, 1), "D": (0, 0, -1)}


def walk(r, box):
    """A path through every cube of the box, by random search with a look at dead ends."""
    total = box[0] * box[1] * box[2]

    def free(cell, used):
        around = (add(cell, step) for step in MOVES.values())
        return [n for n in around if n not in used and all(0 <= v < m for v, m in zip(n, box))]

    while True:
        path = [tuple(r.randrange(n) for n in box)]
        used = set(path)
        while len(path) < total:
            ways = free(path[-1], used)
            if not ways:
                break
            path.append(min(ways, key=lambda c: (len(free(c, used)), r.random())))
            used.add(path[-1])
        if len(path) == total:
            return path


def links(path) -> str:
    """For every inner cube: S if the string goes straight through, C if it leaves around a corner."""
    ways = [tuple(b - a for a, b in zip(p, q)) for p, q in zip(path, path[1:])]
    return "".join("S" if a == b else "C" for a, b in zip(ways, ways[1:]))


def corners(box) -> list[tuple]:
    """One cell of every kind that the symmetries of the block turn into each other, and how many there are."""
    kinds: dict[tuple, list] = {}
    for cell in product(*map(range, box)):
        # The distance to the nearer side, with equal sides of the block in any order.
        key = tuple(sorted((n, min(v, n - 1 - v)) for v, n in zip(cell, box)))
        kinds.setdefault(key, []).append(cell)
    return [(cells[0], len(cells)) for cells in kinds.values()]


def foldings(kinds, box, limit) -> int | None:
    """In how many ways the chain folds into the box, symmetric ones included. None if that takes too long."""
    total, count, budget = box[0] * box[1] * box[2], 0, 600_000

    def search(cell, used, way) -> int:
        nonlocal budget
        budget -= 1
        if len(used) == total:
            return 1
        if budget < 0:
            return 0
        kind, ways = kinds[len(used) - 2] if way else None, 0
        for step in (way,) if kind == "S" else MOVES.values():
            if kind == "C" and any(a and b for a, b in zip(step, way)):
                continue
            new = add(cell, step)
            if new not in used and all(0 <= v < m for v, m in zip(new, box)):
                used.add(new)
                ways += search(new, used, step)
                used.remove(new)
        return ways

    for cell, same in corners(box):
        count += same * search(cell, {cell}, None)
        if budget < 0 or count > limit:
            return None
    return count


# Block, most foldings that may exist (with all symmetric ones), fewest straight links.
LEVELS = (((3, 3, 2), 40, 5), ((3, 3, 3), 96, 7))


def make(seed: int) -> Item:
    r = rng("snake", seed)
    box, most, straight = LEVELS[seed]
    while True:
        path = walk(r, box)
        kinds = links(path)
        if kinds.count("S") < straight:
            continue
        if foldings(kinds, box, most):
            break
    total = len(path)
    letters = {step: name for name, step in MOVES.items()}
    moves = "".join(letters[tuple(b - a for a, b in zip(p, q))] for p, q in zip(path, path[1:]))
    prompt = f"""{total} unit cubes, numbered 1 to {total}, are threaded on an elastic string like beads, so that cube n and cube n + 1 always touch with a full face. For every cube except the first and the last one it is fixed how the string runs through it: S means that it leaves opposite to where it entered, so the chain goes straight on. C means that it leaves through a side face, so the chain makes a right-angled turn there. The direction of each turn is free.

The kinds of cube 2 to cube {total - 1}, in this order:

  {" ".join(kinds[i:i + 5] for i in range(0, len(kinds), 5))}

Fold the chain into a solid block of {box[0]} x {box[1]} x {box[2]} cubes. The positions in the block are [x, y, z] with x from 0 to {box[0] - 1}, y from 0 to {box[1] - 1} and z from 0 to {box[2] - 1}. Any correct folding counts.

Give the position of cube 1 and the {total - 1} steps from each cube to the next one, as one string of letters:
R = x + 1, L = x - 1, B = y + 1, F = y - 1, U = z + 1, D = z - 1.""" + ending({"start": [0, 0, 0], "steps": "RUB"})
    return Item(prompt, {}, grader="chain", reference={
        "answer": {"start": list(path[0]), "steps": moves}, "box": list(box), "links": kinds})
