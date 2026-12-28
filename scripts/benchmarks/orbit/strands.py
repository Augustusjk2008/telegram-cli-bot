"""Strands: lines of one colour that cross again and again. The eye has to stay on the right one."""

from __future__ import annotations

from math import atan2, degrees

from .item import Item, each, ending, rng

# Lines and stretches.
SHAPES = ((20, 9), (26, 12))
WIDTH, MARGIN, TOP = 1560, 70, 50
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# How far a line can go in one stretch, in places. Lines that cross meet at a clear angle.
REACH, ANGLE = 6, 24


def _meet(one, other, wide, gap) -> float | None:
    """The angle at which two lines cross on a stretch. None if they do not."""
    apart, after = other[0] - one[0], other[1] - one[1]
    if apart * after > 0:
        return None
    # Both follow the same bend, so they meet where it has covered this share of the way.
    share = apart / (apart - after)
    low, high = 0.0, 1.0
    for _ in range(40):
        t = (low + high) / 2
        low, high = (t, high) if t * t * (3 - 2 * t) < share else (low, t)
    steep = 6 * low * (1 - low) * gap / wide
    return abs(degrees(atan2((one[1] - one[0]) * steep, 1) - atan2((other[1] - other[0]) * steep, 1)))


def _stretch(r, count, wide, gap) -> list[int]:
    """Where each place leads to. Built line by line, so that every crossing is clear."""
    while True:
        goes: list[int] = []
        for place in range(count):
            free = [to for to in range(count) if to not in goes and abs(to - place) <= REACH and all(
                (angle := _meet((i, old), (place, to), wide, gap)) is None or angle >= ANGLE for i, old in enumerate(goes))]
            if not free:
                break
            # Far ways first, or most lines would just run straight on.
            goes.append(r.choice(sorted(free, key=lambda to: -abs(to - place))[:3]))
        if len(goes) == count and sum(a > b for i, a in enumerate(goes) for b in goes[i + 1:]) >= count * 2:
            return goes


def make(seed: int) -> Item:
    from .draw import Sheet

    r = rng("strands", seed)
    count, stretches = SHAPES[seed]
    gap, wide = 1040 / (count - 1), (WIDTH - 2 * MARGIN) / stretches
    ways = [[place] for place in range(count)]
    for _ in range(stretches):
        goes = _stretch(r, count, wide, gap)
        for way in ways:
            way.append(goes[way[-1]])
    sheet = Sheet(WIDTH, 1040 + 2 * TOP)
    for way in ways:
        points = [(MARGIN + (i + t / 40) * wide, TOP + gap * (a + (b - a) * (t / 40) ** 2 * (3 - t / 20)))
                  for i, (a, b) in enumerate(zip(way, way[1:])) for t in range(41)]
        sheet.line(points, width=3)
    for i in range(count):
        sheet.text(38, TOP + i * gap, str(i + 1), 24)
        sheet.text(WIDTH - 38, TOP + i * gap, LETTERS[i], 24)
    prompt = f"""The picture shows {count} smooth lines of the same colour. They run from the left edge to the right edge and cross each other many times. Every line goes on in its direction at a crossing and never turns off there. The left ends are numbered 1 to {count} from top to bottom, and the right ends have the letters A to {LETTERS[count - 1]}.

ends: at which letter does each line end? Give the letters for the lines 1 to {count}, in this order.""" + ending({"ends": ["A", "B"]})
    return Item(prompt, {"ends": each(LETTERS[way[-1]] for way in ways)}, sheet.png(), ways)
