"""Fill a body exactly with given pieces. Any correct solution counts."""

from __future__ import annotations

from itertools import product

from .blocks import add, chiral, joined, placed, poses, shape
from .item import Item, ending, rng

NAMES = "ABCDEFGHIJ"


def body(r, box, holes):
    """A box, or a box with some cubes taken away from its surface."""
    cells = set(product(*map(range, box)))
    while holes:
        cell = r.choice(sorted(cells))
        if joined(cells - {cell}) and sum(v in (0, n - 1) for v, n in zip(cell, box)) >= 2:
            cells.remove(cell)
            holes -= 1
    return cells


def cut(r, cells, sizes):
    """Random connected pieces that fill the body, or None."""
    left, pieces = set(cells), []
    for size in sizes:
        # Start where there is least room, so that no single cube stays alone.
        start = min(sorted(left), key=lambda c: (sum(add(c, s) in left for s in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))), r.random()))
        piece = {start}
        while len(piece) < size:
            around = sorted({n for c in piece for s in range(3) for d in (1, -1)
                             if (n := add(c, tuple(d * (i == s) for i in range(3)))) in left} - piece)
            if not around:
                return None
            piece.add(r.choice(around))
        pieces.append(piece)
        left -= piece
    return pieces


def solutions(cells, pieces, limit):
    """Exact cover: always fill the first empty place, by a piece whose first cube lies there."""
    names = sorted(cells)
    index = {c: i for i, c in enumerate(names)}
    options: list[list] = [[] for _ in names]
    for number, piece in enumerate(pieces):
        for pose in poses(piece):
            for move in product(*(range(max(axis) + 1) for axis in zip(*names))):
                spots = [index.get(add(c, move)) for c in pose]
                if None not in spots:
                    options[min(spots)].append((number, sum(1 << s for s in spots)))
    full, found, used = (1 << len(names)) - 1, [], {}

    def search(filled):
        if filled == full:
            found.append(dict(used))
            return
        for number, mask in options[(~filled & filled + 1).bit_length() - 1]:
            if number not in used and not mask & filled:
                used[number] = mask
                search(filled | mask)
                del used[number]
                if len(found) >= limit:
                    return

    search(0)
    return [{n: [names[i] for i in range(len(names)) if mask >> i & 1] for n, mask in f.items()} for f in found]


# Body, cubes taken away, sizes of the pieces, and how many solutions there may be. A solution of the
# full cube counts 24 times, once for every way to turn the cube.
LEVELS = (((3, 3, 2), 0, (4, 4, 5, 5), (1, 12)), ((3, 3, 3), 0, (4, 4, 4, 5, 5, 5), (24, 48)), ((4, 3, 3), 4, (4, 4, 4, 5, 5, 5, 5), (1, 3)))


def make(seed: int) -> Item:
    r = rng("assembly", seed)
    box, holes, sizes, (low, high) = LEVELS[seed]
    while True:
        cells = body(r, box, holes)
        pieces = cut(r, cells, r.sample(sizes, len(sizes)))
        if not pieces or len({shape(p) for p in pieces}) < len(pieces) or sum(map(chiral, pieces)) < 2:
            continue
        if any(len({c[k] for c in p}) == 1 for p in pieces for k in range(3)) and seed:
            continue
        found = solutions(cells, pieces, high + 1)
        if low <= len(found) <= high:
            break
    r.shuffle(pieces)
    shown = [r.choice(poses(p)) for p in pieces]
    names = NAMES[:len(pieces)]
    layers = []
    for z in range(box[2]):
        rows = ["".join("#" if (x, y, z) in cells else "." for x in range(box[0])) for y in range(box[1])]
        layers.append(f"  z = {z}:  " + "   ".join(f"y={y} {row}" for y, row in enumerate(rows)))
    listing = "\n".join(f"  {name}: " + " ".join(f"({x},{y},{z})" for x, y, z in piece) for name, piece in zip(names, shown))
    prompt = f"""A body is made of unit cubes at whole-number coordinates (x, y, z). In the layers below, # is a cube of the body and . is empty. Each row runs along x, starting at x = 0.

{chr(10).join(layers)}

Fill the body exactly with these {len(pieces)} pieces. Use every piece once. Each piece is listed with the cubes it has in some position:

{listing}

You may move each piece and turn it in space by quarter turns about any axis. A mirror image is not allowed. The pieces must not overlap, must not stick out of the body, and must leave no cube of the body empty. Any correct solution counts.

For every piece, give the cubes of the body that it fills, as [x, y, z].""" + ending(
        {name: [[0, 0, 0], [0, 0, 1]] for name in names[:2]} | {names[2]: [[0, 1, 0], [1, 1, 0]]})
    final = solutions(cells, shown, 1)[0]
    answer = {name: [list(c) for c in final[i]] for i, name in enumerate(names)}
    return Item(prompt, {}, grader="pieces", reference={
        "answer": answer, "body": sorted(map(list, cells)), "pieces": {n: [list(c) for c in placed(p)] for n, p in zip(names, shown)}})
