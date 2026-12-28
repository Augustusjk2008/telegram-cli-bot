"""Folded Structure: fold a net in the mind, roll the cube, and keep track of a letter's direction."""

from __future__ import annotations

from .item import Item, chosen, ending, rng, value

NETS = (
    ((0, 1), (1, 0), (1, 1), (1, 2), (1, 3), (2, 1)), ((0, 0), (1, 0), (1, 1), (1, 2), (1, 3), (2, 2)),
    ((0, 0), (0, 1), (1, 1), (1, 2), (2, 2), (2, 3)), ((0, 0), (0, 1), (1, 1), (1, 2), (1, 3), (2, 2)),
    ((0, 0), (0, 1), (0, 2), (1, 2), (1, 3), (1, 4)), ((0, 2), (1, 0), (1, 1), (1, 2), (2, 2), (2, 3)),
    ((0, 1), (1, 1), (1, 2), (1, 3), (2, 0), (2, 1)),
)
LETTERS = "AEFGJKLPQRTY"
NORTH, EAST, UP = (0, 1, 0), (1, 0, 0), (0, 0, 1)


def neg(v):
    return tuple(-a for a in v)


def fold(net, turns):
    """Outward normal and the direction of the letter's top for every cell, letters outside."""
    cells = set(net)
    frames = {net[0]: ((1, 0, 0), (0, 1, 0), (0, 0, 1))}
    queue = [net[0]]
    while queue:
        row, col = queue.pop()
        right, up, out = frames[row, col]
        for cell, frame in (
            ((row, col + 1), (neg(out), up, right)), ((row, col - 1), (out, up, neg(right))),
            ((row - 1, col), (right, neg(out), up)), ((row + 1, col), (right, out, neg(up))),
        ):
            if cell in cells and cell not in frames:
                frames[cell] = frame
                queue.append(cell)
    faces = {}
    for cell, (right, up, out) in frames.items():
        faces[cell] = (out, (up, right, neg(up), neg(right))[turns[cell]])
    return faces


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def stand(faces, top, north):
    """Turn the whole cube so that one face looks up and another one looks north."""
    up, ahead = faces[top][0], faces[north][0]
    side = cross(ahead, up)

    def turned(v):
        return tuple(sum(a * b for a, b in zip(v, axis)) for axis in (side, ahead, up))

    return {cell: (turned(out), turned(letter)) for cell, (out, letter) in faces.items()}


ROLL = {
    "E": lambda v: (v[2], v[1], -v[0]), "W": lambda v: (-v[2], v[1], v[0]),
    "N": lambda v: (v[0], v[2], -v[1]), "S": lambda v: (v[0], -v[2], v[1]),
}
COMPASS = {(0, 1, 0): "N", (1, 0, 0): "E", (0, -1, 0): "S", (-1, 0, 0): "W"}


def roll(faces, way):
    return {cell: (ROLL[way](out), ROLL[way](letter)) for cell, (out, letter) in faces.items()}


def facing(faces, direction):
    return next(cell for cell, (out, _) in faces.items() if out == direction)


def make(seed: int) -> Item:
    from .draw import FAINT, Sheet

    r = rng("folding", seed)
    length = (9, 13, 17)[seed % 3]
    while True:
        net = list(r.choice(NETS))
        if r.random() < 0.5:
            net = [(row, -col) for row, col in net]
        for _ in range(r.randrange(4)):
            net = [(col, -row) for row, col in net]
        low = min(a for a, _ in net), min(b for _, b in net)
        net = [(a - low[0], b - low[1]) for a, b in net]
        names = dict(zip(net, r.sample(LETTERS, 6)))
        turns = {cell: r.randrange(4) for cell in net}
        faces = fold(net, turns)
        top = r.choice(net)
        north = r.choice([c for c in net if faces[c][0] not in (faces[top][0], neg(faces[top][0]))])
        now = stand(faces, top, north)
        path, tops, floor = [], [], [facing(now, neg(UP))]
        for _ in range(length):
            back = {"N": "S", "S": "N", "E": "W", "W": "E"}.get(path[-1] if path else "", "")
            path.append(r.choice([w for w in "NESW" if w != back]))
            now = roll(now, path[-1])
            tops.append(facing(now, UP))
            floor.append(facing(now, neg(UP)))
        never = [names[c] for c in net if c not in floor]
        marks = (length // 3, 2 * length // 3, length)
        shown = [tops[m - 1] for m in marks]
        if len({top, *shown}) >= 3 and 1 <= len(never) <= 2 and not any(
                a == b == c == d for a, b, c, d in zip(path, path[1:], path[2:], path[3:])):
            break
    direction = COMPASS[now[shown[-1]][1]]
    size = 130
    rows, cols = max(a for a, _ in net) + 1, max(b for _, b in net) + 1
    sheet = Sheet(cols * size + 80, rows * size + 80)
    for row, col in net:
        x, y = 40 + col * size, 40 + row * size
        sheet.box(x, y, size, size, "white", FAINT, 2)
    for row, col in net:
        for (dr, dc), (a, b) in {(-1, 0): ((0, 0), (1, 0)), (1, 0): ((0, 1), (1, 1)),
                                 (0, -1): ((0, 0), (0, 1)), (0, 1): ((1, 0), (1, 1))}.items():
            if (row + dr, col + dc) not in names:
                sheet.line([(40 + (col + a[0]) * size, 40 + (row + a[1]) * size),
                            (40 + (col + b[0]) * size, 40 + (row + b[1]) * size)], width=5)
        sheet.text(40 + (col + 0.5) * size, 40 + (row + 0.5) * size, names[row, col], 66, turn=turns[row, col])
    prompt = f"""The picture shows the net of a cube. Thin lines are folds, thick lines are the outer edge. Each square carries one letter, and some letters are turned by 90, 180 or 270 degrees. The net is folded so that the letters are on the outside of the cube.

The cube stands on a large floor that is seen from above. North is at the top of this view and east is on the right. At the start the face {names[top]} is on top and the face {names[north]} points north.

The cube then rolls over its bottom edges without sliding, one step for each letter of this sequence (N, E, S and W are the directions in which it rolls):

  {' '.join(path)}

Answer these questions:
- top1, top2, top3: which face is on top after step {marks[0]}, after step {marks[1]} and after the last step {marks[2]}?
- up: after the last step, look at the top face from above. In which direction (N, E, S or W) does the upper end of its letter point? The upper end is the one that is at the top when the letter is read normally.
- never: which faces were never on the floor, neither at the start nor after any step?""" + ending(
        {"top1": "A", "top2": "A", "top3": "A", "up": "N", "never": ["A"]})
    return Item(prompt, {
        **{f"top{i}": value(names[c]) for i, c in enumerate(shown, 1)}, "up": value(direction), "never": chosen(never),
    }, sheet.png(), [[row, col, names[row, col], turns[row, col]] for row, col in net])
