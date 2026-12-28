"""Two Panels: find the few places at which two crowded pictures differ."""

from __future__ import annotations

from .item import Item, chosen, ending, rng, value

# Columns, rows, differences, and the size of a cell.
SHAPES = ((10, 7, 5, 58), (15, 10, 8, 58), (24, 18, 12, 40))
KINDS = ("circle", "square", "triangle", "flag", "cross")
COLORS = {"blue": (29, 78, 216), "orange": (194, 65, 12), "green": (21, 128, 61), "black": (17, 24, 39)}


def _glyph(r) -> list:
    """Kind, colour, filled or not, quarter turns, and whether a small dot sits in its corner."""
    kind = r.choice(KINDS)
    return [kind, r.choice(list(COLORS)), r.random() < 0.5, r.randrange(4) if kind in ("triangle", "flag") else 0, r.random() < 0.4]


def _changed(r, glyph) -> tuple[str, list]:
    kind, color, full, turn, dot = glyph
    what = r.choice(["color", "full", "dot", "turn", "turn"] if kind in ("triangle", "flag") else ["color", "full", "dot", "kind"])
    if what == "color":
        color = r.choice([c for c in COLORS if c != color])
    elif what == "full":
        full = not full
    elif what == "dot":
        dot = not dot
    elif what == "turn":
        turn = (turn + r.choice((1, 2, 3))) % 4
    else:
        kind = r.choice([k for k in ("circle", "square", "cross") if k != kind])
    return what, [kind, color, full, turn, dot]


def _draw(sheet, x, y, glyph, cell) -> None:
    """Around a middle. The size follows the cell."""
    kind, name, full, turn, dot = glyph
    color, size, corner = COLORS[name], cell * 15 // 58, cell / 2 - 8

    def at(*points):
        for _ in range(turn):
            points = [(-b, a) for a, b in points]
        return [(x + a, y + b) for a, b in points]

    if kind == "circle":
        sheet.circle(x, y, size, color if full else "white", color, 3)
    elif kind == "square":
        sheet.box(x - size + 1, y - size + 1, 2 * size - 2, 2 * size - 2, color if full else "white", color, 3)
    elif kind == "cross":
        arm = 6
        points = [(-arm, -size), (arm, -size), (arm, -arm), (size, -arm), (size, arm), (arm, arm), (arm, size), (-arm, size),
                  (-arm, arm), (-size, arm), (-size, -arm), (-arm, -arm)]
        _shape(sheet, at(*points), color, full)
    elif kind == "triangle":
        _shape(sheet, at((0, -size), (size, size - 2), (-size, size - 2)), color, full)
    else:
        sheet.line(at((-8, size + 1), (-8, -size)), color, 4)
        _shape(sheet, at((-8, -size), (size - 1, -size + 7), (-8, 1)), color, full)
    if dot:
        sheet.circle(x + corner, y - corner, 4, (17, 24, 39), (17, 24, 39), 1)


def _shape(sheet, points, color, full) -> None:
    if full:
        sheet.polygon(points, color)
    sheet.line([*points, points[0], points[1]], color, 3)


def make(seed: int) -> Item:
    from .draw import FAINT, Sheet

    r = rng("differ", seed)
    columns, rows, count, size = SHAPES[seed]
    left = {(row, col): _glyph(r) for row in range(rows) for col in range(columns)}
    while True:
        cells = r.sample(sorted(left), count)
        changes = {cell: _changed(r, left[cell]) for cell in cells}
        kinds = [what for what, _ in changes.values()]
        if kinds.count("turn") >= 2 and kinds.count("dot") >= 1 and kinds.count("color") in (1, 2) and kinds.count("full") >= 1:
            break
    right = {**left, **{cell: glyph for cell, (_, glyph) in changes.items()}}
    # Panels side by side if they are small, and one above the other if they are wide.
    across = columns * size + 90
    down = rows * size + 80
    beside = columns <= 10
    sheet = Sheet(across * 2 if beside else across, down if beside else down * 2)
    letters = "ABCDEFGHIJKLMNOPQRSTUVWX"[:columns]
    for i, panel in enumerate((left, right)):
        x0, y0 = 60 + across * i * beside, 60 + down * i * (not beside)
        for col in range(columns):
            sheet.text(x0 + (col + 0.5) * size, y0 - 24, letters[col], 22)
        for row in range(rows):
            sheet.text(x0 - 26, y0 + (row + 0.5) * size, str(row + 1), 22)
        for (row, col), glyph in panel.items():
            sheet.box(x0 + col * size, y0 + row * size, size, size, None, FAINT, 1)
        for (row, col), glyph in panel.items():
            _draw(sheet, x0 + (col + 0.5) * size, y0 + (row + 0.5) * size, glyph, size)
    turned = sorted(f"{letters[col]}{row + 1}" for (row, col), (what, _) in changes.items() if what == "turn")
    dots = [sum(glyph[4] for glyph in panel.values()) for panel in (left, right)]
    names = ("left", "right") if beside else ("upper", "lower")
    prompt = f"""The picture shows two panels, one {'beside the other' if beside else 'above the other'}. Both have the columns {letters[0]} to {letters[-1]} and the rows 1 to {rows}, and every cell holds one sign. A sign has a shape, a colour and a direction. It is either filled or only outlined, and it may have a small black dot at its upper right corner.

At a few places, the sign in the {names[1]} panel differs from the sign in the {names[0]} panel in exactly one of these properties. All other cells are equal.

1. cells: name all cells that differ, as the letter of the column and the number of the row.
2. turned: at which of these cells does only the direction differ?
3. dots: how many signs with a small black dot are there in the {names[0]} panel?""" + ending(
        {"cells": ["A1", "B2"], "turned": ["A1"], "dots": 0})
    source = [[[row, col, *glyph] for (row, col), glyph in panel.items()] for panel in (left, right)]
    return Item(prompt, {"cells": chosen([f"{letters[col]}{row + 1}" for row, col in changes]), "turned": chosen(turned),
                         "dots": value(dots[0])}, sheet.png(), source)
