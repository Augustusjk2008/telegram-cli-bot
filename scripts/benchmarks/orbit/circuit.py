"""Route Tracing: tokens run through switches that flip. Once as a picture, once as a table."""

from __future__ import annotations

import math

from .item import HARD, Item, chosen, each, ending, rng

# Columns of switches, exits and tokens.
SHAPES = (((1, 2, 3), 4, 7), ((1, 2, 4, 3), 5, 10), ((1, 2, 4, 4), 5, 12))
LARGE = ((1, 2, 4, 5, 4), 6, 16)
RADIUS = 34

RULES = """Every switch has one solid and one dashed outgoing wire. A switch is either filled or hollow. When a token reaches a filled switch, it leaves through the solid wire. When it reaches a hollow switch, it leaves through the dashed wire. Right after a token has left, the switch changes: filled becomes hollow, and hollow becomes filled.

{count} tokens enter one after another at switch {entry}. Each one runs all the way to a numbered exit before the next one enters. The switches keep their state between tokens."""


def run(entry, wires, filled, count):
    filled = set(filled)
    exits = []
    for _ in range(count):
        at = entry
        while at in wires:
            solid = at in filled
            filled ^= {at}
            at = wires[at][0 if solid else 1]
        exits.append(at)
    return exits, filled


def _graph(r, layers, exits):
    letters = r.sample("ABDEFGHKLMNPRTVWX", sum(layers))
    columns = []
    for size in layers:
        columns.append([letters.pop() for _ in range(size)])
    columns.append(list(range(1, exits + 1)))
    wires = {}
    for left, right in zip(columns, columns[1:]):
        while True:
            chosen_ = {name: r.sample(right, 2) for name in left}
            if {t for pair in chosen_.values() for t in pair} == set(right):
                break
        wires.update(chosen_)
    return columns, wires


def _layout(r, columns, wires, width, height):
    place = {}
    for i, names in enumerate(columns):
        x = 110 + i * (width - 220) / (len(columns) - 1)
        gap = (height - 120) / len(names)
        for k, name in enumerate(names):
            place[name] = (x + (r.uniform(-22, 22) if 0 < i < len(columns) - 1 else 0),
                           60 + gap * (k + 0.5) + r.uniform(-0.12, 0.12) * gap)
    curves = {}
    arriving = {}
    for name, pair in wires.items():
        for side, target in enumerate(pair):
            arriving.setdefault(target, []).append((place[name][1], name, side))
    for name, pair in wires.items():
        x, y = place[name]
        upper = min(range(2), key=lambda s: place[pair[s]][1])
        for side, target in enumerate(pair):
            angle = math.radians(-30 if side == upper else 30)
            start = (x + RADIUS * math.cos(angle), y + RADIUS * math.sin(angle))
            row = sorted(arriving[target])
            slot = row.index((y, name, side)) - (len(row) - 1) / 2
            tx, ty = place[target]
            turn = math.radians(slot * min(34, 110 / max(1, len(row))))
            end = (tx - (RADIUS + 5) * math.cos(turn), ty + (RADIUS + 5) * math.sin(turn))
            curves[name, side] = (start, end)
    return place, curves


def _readable(lines) -> bool:
    """No two wires may run on top of each other."""
    import numpy as np

    paths = np.array([curve[4:-4:4] for curve in lines.values()])
    steps = np.diff(paths, axis=1)
    angles = np.arctan2(steps[..., 1], steps[..., 0])
    paths, lengths = paths[:, :-1], np.hypot(steps[..., 0], steps[..., 1])
    for i in range(len(paths)):
        for j in range(i + 1, len(paths)):
            gap = np.hypot(*(paths[i][:, None] - paths[j][None]).transpose(2, 0, 1))
            near = gap.argmin(axis=1)
            along = np.abs(angles[i] - angles[j][near]) < 0.3
            if lengths[i][(gap.min(axis=1) < 11) & along].sum() > 30:
                return False
    return True


def _picture(place, lines, wires, filled, size) -> bytes:
    from .draw import DASHED, INK, SOLID, Sheet, dashes

    sheet = Sheet(*size)
    for (_, side), curve in lines.items():
        color = DASHED if side else SOLID
        body = curve[:-4]
        for piece in dashes(body) if side else [body]:
            sheet.line(piece, color, 4)
        (ax, ay), (bx, by) = curve[-12], curve[-1]
        angle = math.atan2(by - ay, bx - ax)
        sheet.polygon([(bx, by)] + [
            (bx - 17 * math.cos(angle + turn), by - 17 * math.sin(angle + turn)) for turn in (0.42, -0.42)], color)
    for name, (x, y) in place.items():
        if name in wires:
            sheet.circle(x, y, RADIUS, INK if name in filled else "white")
            sheet.text(x, y, name, 32, "white" if name in filled else INK)
        else:
            sheet.box(x - 30, y - 30, 60, 60, "white")
            sheet.text(x, y, str(name), 32)
    return sheet.png()


def _size(seed: int) -> tuple[int, int]:
    return (1800, 1200) if seed == HARD["circuit"] else (1500, 900)


def _problem(seed: int):
    """The picture and the table share one problem, so it has to be drawable for both."""
    from .draw import bezier

    layers, exits, count = LARGE if seed == HARD["circuit"] else SHAPES[seed % 3]
    r = rng("circuit", seed)
    while True:
        columns, wires = _graph(r, layers, exits)
        filled = {name for name in wires if r.random() < 0.5}
        results, after = run(columns[0][0], wires, filled, count)
        # Every exit gets a token, and the state at the end is neither the first one nor its opposite.
        if len(set(results)) != exits or not 2 <= len(after ^ filled) <= len(wires) - 2:
            continue
        for _ in range(12):
            place, ends = _layout(r, columns, wires, *_size(seed))
            lines = {key: bezier(*pair) for key, pair in ends.items()}
            if _readable(lines):
                return columns[0][0], wires, filled, count, results, after, place, lines


def _fields(results, after):
    return {"exits": each(results), "filled": chosen(after)}


QUESTION = "\n\nGive the exits of the tokens in the order in which they entered, and all switches that are filled after the last token."


def make(seed: int) -> Item:
    entry, wires, filled, count, results, after, place, lines = _problem(seed)
    prompt = ("The picture shows a network of switches, drawn as circles with letters, and numbered exits, drawn as squares. "
              "Wires run from left to right and end in an arrowhead. Solid wires are blue, dashed wires are orange. "
              "Wires that cross are not connected. A filled circle is black, a hollow circle is white.\n\n"
              + RULES.format(count=count, entry=entry) + QUESTION
              + ending({"exits": [1] * count, "filled": ["A", "B"]}))
    # The smaller ones exist as tables too.
    source = [[name, name in filled, *pair] for name, pair in wires.items()] if seed == HARD["circuit"] else None
    return Item(prompt, _fields(results, after), _picture(place, lines, wires, filled, _size(seed)), source)


def make_table(seed: int) -> Item:
    entry, wires, filled, count, results, after, _, _ = _problem(seed)
    r = rng("wiring", seed)
    rows = [f"{name}: {'filled' if name in filled else 'hollow'}, solid wire to {solid}, dashed wire to {dashed}"
            for name, (solid, dashed) in wires.items()]
    r.shuffle(rows)
    prompt = ("This table describes a network of switches, which have letters, and exits, which have numbers.\n\n"
              + "\n".join(rows) + "\n\n" + RULES.format(count=count, entry=entry) + QUESTION
              + ending({"exits": [1] * count, "filled": ["A", "B"]}))
    return Item(prompt, _fields(results, after))
