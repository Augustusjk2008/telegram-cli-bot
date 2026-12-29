"""Several bodies in different positions: which are the same, and which are mirror images?"""

from __future__ import annotations

from .blocks import Camera, draw, chiral, grow, mirrored, placed, poses, seen, shape
from .item import Item, ending, rng, value

NAMES = "ABCDEFGHIJKL"
# Cubes, columns and rows of the picture, how often each shape appears: (as it is, mirrored).
LEVELS = ((6, 4, 2, ((2, 2), (3, 1))), (8, 4, 3, ((3, 2), (2, 2), (2, 1))))
VIEW = (-58, 28)


def near(cells, r):
    """A shape that differs from the first one by the place of a single cube."""
    while True:
        for cell in r.sample(cells, len(cells)):
            rest = [c for c in cells if c != cell]
            for _ in range(20):
                a = r.choice(rest)
                k, s = r.randrange(3), r.choice((1, -1))
                new = tuple(v + s * (i == k) for i, v in enumerate(a))
                if new not in cells:
                    yield placed([*rest, new])


def make(seed: int) -> Item:
    from .draw import FAINT, Sheet

    r = rng("twins", seed)
    count, columns, rows, plan = LEVELS[seed]
    camera = Camera(*VIEW, 1)

    def clear(cells):
        return min(seen(cells, camera).values()) >= 0.3

    from .blocks import joined
    while True:
        kinds = [grow(r, count, (4, 4, 4))]
        if not chiral(kinds[0]) or any(len({c[k] for c in kinds[0]}) < 2 for k in range(3)):
            continue
        for other in near(kinds[0], r):
            if len(kinds) == len(plan):
                break
            taken = {shape(k) for k in kinds} | {shape(mirrored(k)) for k in kinds}
            if joined(other) and chiral(other) and shape(other) not in taken and max(map(max, other)) < 4:
                kinds.append(other)
        figures = []
        for kind, (same, mirror) in zip(kinds, plan):
            for body, times in ((kind, same), (mirrored(kind), mirror)):
                usable = [p for p in poses(body) if clear(p)]
                if len(usable) < times:
                    break
                figures += [(shape(body), p) for p in r.sample(usable, times)]
        if len(figures) == columns * rows:
            break
    r.shuffle(figures)
    wide, high, size = 360, 340, 62
    sheet = Sheet(wide * columns, high * rows)
    for i, (_, cells) in enumerate(figures):
        left, top = wide * (i % columns), high * (i // columns)
        sheet.box(left, top, wide, high, None, FAINT, 1)
        view = Camera(*VIEW, size)
        spots = [view((x + a, y + b, z + c)) for x, y, z in cells for a in (0, 1) for b in (0, 1) for c in (0, 1)]
        middle = [(min(v) + max(v)) / 2 for v in zip(*spots)]
        view.at = (left + wide / 2 + 14 - middle[0], top + high / 2 - middle[1])
        draw(sheet, cells, view)
        sheet.text(left + 26, top + 28, NAMES[i], 30)
    names = NAMES[:len(figures)]
    partners = {a: "".join(b for b, other in zip(names, figures) if b != a and other[0] == mine[0]) for a, mine in zip(names, figures)}
    prompt = f"""The picture shows {len(figures)} bodies, {names[0]} to {names[-1]}. Each one is built from exactly {count} equal cubes, and every cube can be seen at least partly. All bodies are shown from the same direction.

Two bodies are the same if one of them can be turned in space so that it looks exactly like the other one. A mirror image is not the same, unless it can also be reached by turning.

For every body, give the letters of all other bodies that are the same as it, in alphabetical order and without spaces. Give an empty string "" if there is none.""" + ending({"A": "CD", "B": "", "C": "AD"})
    return Item(prompt, {name: value(v) for name, v in partners.items()}, sheet.png(96),
                source=[[list(c) for c in cells] for _, cells in figures])
