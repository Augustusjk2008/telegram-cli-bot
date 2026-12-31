"""The Mosaic: ten small pictures on one sheet, each with one thing to read. Every one of them needs a close look."""

from __future__ import annotations

from math import atan2, cos, degrees, dist, pi, sin

from .differ import _changed, _draw, _glyph
from .item import Item, chosen, ending, rng, value

WIDTH, HEIGHT = 1560, 1500
RED, BLUE, GREY = (200, 30, 45), (29, 78, 216), (100, 116, 139)
PAPERS = ((253, 230, 200), (205, 228, 250), (214, 240, 214))
# Left, top, width and height of each picture.
FRAMES = {1: (10, 10, 506, 360), 2: (526, 10, 506, 360), 3: (1042, 10, 508, 360),
          4: (10, 380, 1022, 360), 5: (1042, 380, 508, 360),
          6: (10, 750, 1022, 370), 7: (1042, 750, 508, 370),
          8: (10, 1130, 506, 360), 9: (526, 1130, 506, 360), 10: (1042, 1130, 508, 360)}


def _circles(r, wide, high) -> list:
    """Only outlines. Two of them never run along each other for long."""
    count, found = r.randint(24, 31), []
    while len(found) < count:
        size = r.choice((r.uniform(12, 30), r.uniform(25, 60), r.uniform(50, 110)))
        x, y = r.uniform(size, wide - size), r.uniform(size, high - size)
        if all(dist((x, y), other[:2]) + abs(size - other[2]) > 16 for other in found):
            found.append((round(x, 1), round(y, 1), round(size, 1)))
    return found


def _smooth(points, steps=14) -> list:
    """A curve through all points."""
    ends = [points[0], *points, points[-1]]
    curve = []
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
        for i in range(steps):
            t = i / steps
            curve.append(tuple(round(0.5 * (2 * q + (s - p) * t + (2 * p - 5 * q + 4 * s - u) * t * t + (3 * q - p - 3 * s + u) * t ** 3), 2)
                               for p, q, s, u in zip(a, b, c, d)))
    return [*curve, points[-1]]


def _meetings(one, other, same=False) -> list:
    """Where two curves cross, with the angle."""
    found = []
    for i, (a, b) in enumerate(zip(one, one[1:])):
        for k, (c, d) in enumerate(zip(other, other[1:])):
            if same and k <= i + 1 or max(a[0], b[0]) < min(c[0], d[0]) or max(c[0], d[0]) < min(a[0], b[0]):
                continue
            ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
            cross = ux * vy - uy * vx
            if not cross:
                continue
            s = ((c[0] - a[0]) * vy - (c[1] - a[1]) * vx) / cross
            t = ((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) / cross
            if 0 <= s < 1 and 0 <= t < 1:
                angle = abs(degrees(atan2(uy, ux) - atan2(vy, vx))) % 180
                found.append((a[0] + s * ux, a[1] + s * uy, min(angle, 180 - angle)))
    return found


def _clear(meetings) -> bool:
    """Every crossing has a clear angle and stands apart from the others."""
    return all(angle > 25 for *_, angle in meetings) and all(
        dist(a[:2], b[:2]) > 13 for i, a in enumerate(meetings) for b in meetings[:i])


def _crossings(r, wide, high) -> tuple:
    """A red and a blue line, point by point, so that no crossing is unclear."""
    while True:
        lines: list = []
        for _ in range(2):
            points = [(r.uniform(12, wide - 12), r.uniform(12, high - 12))]
            for _ in range(300):
                more = [*points, (r.uniform(12, wide - 12), r.uniform(12, high - 12))]
                if dist(*more[-2:]) < 120:
                    continue
                line = _smooth(more)
                if all(5 < x < wide - 5 and 5 < y < high - 5 for x, y in line) and _clear([
                        *_meetings(line, line, True), *(m for other in lines for m in [*_meetings(other, line), *_meetings(other, other, True)])]):
                    points = more
                    if len(points) == 11:
                        break
            lines.append(_smooth(points))
        both = _meetings(*lines)
        # Where the lines come close to each other, they cross.
        if 17 <= len(both) <= 30 and all(dist(p, q) > 7 or any(dist(p, m[:2]) < 22 for m in both) for p in lines[0] for q in lines[1]):
            return lines, len(both)


def _strands(r, wide, high, count=13, stretches=9) -> list:
    """What each place leads to, stretch by stretch."""
    from .strands import _stretch

    return [_stretch(r, count, wide / stretches, high / (count - 1)) for _ in range(stretches)]


def _on(sheet, x, y, room=0.0) -> bool:
    """Whether a point lies on a sheet, this far from its edges."""
    return all((bx - ax) * (y - ay) - (by - ay) * (x - ax) > room * dist((ax, ay), (bx, by))
               for (ax, ay), (bx, by) in zip(sheet, [*sheet[1:], sheet[0]]))


def _top(heap, x, y) -> int | None:
    return next((i for i in reversed(range(len(heap))) if _on(heap[i], x, y)), None)


def _readable(heap) -> bool:
    """For every two sheets that follow each other, 30 pixels of the upper one's edge lie visibly on the lower one."""
    for low, edge in enumerate(heap[1:]):
        seen = 0
        for (ax, ay), (bx, by) in zip(edge, [*edge[1:], edge[0]]):
            long = dist((ax, ay), (bx, by))
            nx, ny = (by - ay) / long * 4, (ax - bx) / long * 4
            for step in range(int(long // 3)):
                x, y = ax + (bx - ax) * step * 3 / long, ay + (by - ay) * step * 3 / long
                seen += _on(heap[low], x, y, 8) and _top(heap, x + nx, y + ny) == low and _top(heap, x - nx, y - ny) == low + 1
        if seen * 3 < 30:
            return False
    return True


def _spots(heap, i, wide, high) -> list:
    """Where the letter of a sheet has room."""
    return [(x, y) for x in range(14, int(wide) - 14, 8) for y in range(14, int(high) - 14, 8) if _on(heap[i], x, y, 15) and all(
        _top(heap, x + dx, y + dy) == i for dx in (-14, 0, 14) for dy in (-14, 0, 14))]


def _sheets(r, wide, high, count=10) -> list:
    """Sheets of paper on a heap. Only one order explains what is on top of what."""
    while True:
        heap: list = []
        for _ in range(400):
            a, b, turn = r.uniform(110, 230), r.uniform(80, 150), r.uniform(0, pi)
            x, y = r.uniform(70, wide - 70), r.uniform(60, high - 60)
            new = [(round(x + sx * a / 2 * cos(turn) - sy * b / 2 * sin(turn), 1), round(y + sx * a / 2 * sin(turn) + sy * b / 2 * cos(turn), 1))
                   for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            if any(not (6 < x < wide - 6 and 6 < y < high - 6) for x, y in new):
                continue
            more = [*heap, new]
            if _readable(more) and all(_spots(more, i, wide, high) for i in range(len(more))):
                heap = more
                if len(heap) == count:
                    letters = r.sample("ABCDEFGHIJKL"[:count], count)
                    return [[letter, sheet, r.choice(_spots(heap, i, wide, high))] for i, (letter, sheet) in enumerate(zip(letters, heap))]


def _long(line) -> float:
    return sum(dist(a, b) for a, b in zip(line, line[1:]))


def _lengths(r, count=7) -> list:
    """Curls that differ by about a tenth in length, whatever space they take."""
    curls, goal = [], r.uniform(170, 190)
    for _ in range(count):
        while True:
            points, x, y, way = [(0.0, 0.0)], 0.0, 0.0, r.uniform(0, 2 * pi)
            for _ in range(r.randint(5, 9)):
                way += r.uniform(-1.9, 1.9)
                step = r.uniform(18, 60)
                x, y = x + step * cos(way), y + step * sin(way)
                points.append((x, y))
            line = _smooth(points)
            size = goal / _long(line)
            xs, ys = ([p[k] * size for p in line] for k in (0, 1))
            if max(xs) - min(xs) < 104 and max(ys) - min(ys) < 125 and not _meetings(line, line, True):
                break
        curls.append([(round(px - (max(xs) + min(xs)) / 2, 2), round(py - (max(ys) + min(ys)) / 2, 2)) for px, py in zip(xs, ys)])
        goal *= r.uniform(1.085, 1.11)
    r.shuffle(curls)
    return curls


def _squares(r, size=6) -> tuple:
    """A grid without some of its pieces, and how many whole squares of any size are left."""
    while True:
        pieces = [(x, y, side) for side in "hv" for x in range(size + (side == "v")) for y in range(size + (side == "h"))]
        gone = set(r.sample(pieces, 17))
        count = sum(all((x + i, y, "h") not in gone and (x + i, y + n, "h") not in gone and (x, y + i, "v") not in gone
                        and (x + n, y + i, "v") not in gone for i in range(n))
                    for n in range(1, size + 1) for x in range(size - n + 1) for y in range(size - n + 1))
        alone = [(x, y) for x in range(size + 1) for y in range(size + 1) if sum(piece in gone for piece in (
            (x, y, "h"), (x - 1, y, "h"), (x, y, "v"), (x, y - 1, "v"))) > 2]
        if 19 <= count <= 30 and not alone:
            return sorted(gone), count


def _loop(r, wide=11, high=7) -> tuple:
    """The way around a tree on a grid is one closed line without crossings."""
    seen, tree, stack = {(0, 0)}, set(), [(0, 0)]
    while stack:
        x, y = stack[-1] if r.random() < 0.6 else r.choice(stack)
        free = [(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if 0 <= x + dx < wide and 0 <= y + dy < high and (x + dx, y + dy) not in seen]
        if not free:
            stack.remove((x, y))
            continue
        new = r.choice(free)
        seen.add(new)
        stack.append(new)
        tree.add(frozenset(((x, y), new)))
    # The four corners around every place, one unit apart. Its line turns or goes on where the tree does.
    follows = {}
    for x in range(wide):
        for y in range(high):
            a, b, c, d = (2 * x, 2 * y), (2 * x + 1, 2 * y), (2 * x + 1, 2 * y + 1), (2 * x, 2 * y + 1)
            up, right, down, left = (frozenset(((x, y), (x + dx, y + dy))) in tree for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)))
            follows[a] = (2 * x, 2 * y - 1) if up else b
            follows[b] = (2 * x + 2, 2 * y) if right else c
            follows[c] = (2 * x + 1, 2 * y + 2) if down else d
            follows[d] = (2 * x - 1, 2 * y + 1) if left else a
    line = [(0, 0)]
    while (step := follows[line[-1]]) != (0, 0):
        line.append(step)
    inside = {(x * 2, y * 2) for x in range(wide) for y in range(high)}
    for pair in tree:
        (ax, ay), (bx, by) = sorted(pair)
        inside.add((ax + bx, ay + by))
    # By the upper left corner of a unit. What touches the border from outside is too easy.
    outside = {(x, y) for x in range(1, 2 * wide - 2) for y in range(1, 2 * high - 2)} - inside
    names = "ABCDEFGHIJKLMN"
    picked = [*r.sample(sorted(inside), 7), *r.sample(sorted(outside), 7)]
    r.shuffle(picked)
    spots = dict(zip(names, picked))
    return line, spots, [name for name in names if spots[name] in inside]


def make(seed: int) -> Item:
    from .draw import FAINT, INK, Sheet

    r = rng("mosaic", seed)
    sheet = Sheet(WIDTH, HEIGHT)
    for number, (x, y, wide, high) in FRAMES.items():
        sheet.box(x, y, wide, high, None, FAINT, 1)
        sheet.text(x + 19, y + 18, str(number), 20, GREY)
    place = {number: (x + 34, y + 14, wide - 46, high - 28) for number, (x, y, wide, high) in FRAMES.items()}

    def moved(number, points, dx=0.0, dy=0.0):
        return [(place[number][0] + dx + x, place[number][1] + dy + y) for x, y in points]

    # 1
    circles = _circles(r, *place[1][2:])
    for x, y, size in circles:
        (at,) = moved(1, [(x, y)])
        sheet.circle(*at, size, None, INK, 2)
    # 2
    lines, meetings = _crossings(r, *place[2][2:])
    for line, color in zip(lines, (RED, BLUE)):
        sheet.line(moved(2, line), color, 2.5)
    # 3
    papers = _sheets(r, *place[3][2:])
    for i, (letter, corners, spot) in enumerate(papers):
        corners = moved(3, corners)
        sheet.polygon(corners, PAPERS[i * 2 % 3])
        sheet.line([*corners, corners[0], corners[1]], INK, 2)
    for letter, _, spot in papers:
        sheet.text(*moved(3, [spot])[0], letter, 19)
    # 4
    goes = _strands(r, 900, 310)
    ways = [[i] for i in range(len(goes[0]))]
    for stretch in goes:
        for way in ways:
            way.append(stretch[way[-1]])
    gap, wide = 310 / (len(ways) - 1), 900 / len(goes)
    for i, way in enumerate(ways):
        sheet.line(moved(4, [((n + t / 40) * wide, gap * (a + (b - a) * (t / 40) ** 2 * (3 - t / 20)))
                             for n, (a, b) in enumerate(zip(way, way[1:])) for t in range(41)], 38, 10), INK, 2.5)
        sheet.text(*moved(4, [(16, 10 + gap * i)])[0], str(i + 1), 17)
        sheet.text(*moved(4, [(956, 10 + gap * i)])[0], "ABCDEFGHIJKLMN"[i], 17)
    # 5
    gauges = [[top, r.randint(3, 27)] for top in r.sample((60, 90, 120, 150, 180, 240), 4)]
    for i, (top, tick) in enumerate(gauges):
        (x, y), = moved(5, [(118 + 226 * (i % 2), 84 + 168 * (i // 2))])

        def spoke(n, start, stop, width, color=INK):
            way = (135 + 270 * n / 30) * pi / 180
            sheet.line([(x + start * cos(way), y + start * sin(way)), (x + stop * cos(way), y + stop * sin(way))], color, width)

        for n in range(31):
            spoke(n, 62 if n % 5 else 56, 72, 1.6 if n % 5 else 2.6)
        spoke(tick, -12, 59, 3, RED)
        sheet.circle(x, y, 5, RED, RED, 1)
        sheet.text(x - 40, y + 68, "0", 15)
        sheet.text(x + 44, y + 68, str(top), 15)
        sheet.text(x - 92, y - 62, "ABCD"[i], 19, GREY)
    # 6
    columns, rows, cell = 12, 8, 38
    left = {(row, col): _glyph(r) for row in range(rows) for col in range(columns)}
    changes = {spot: _changed(r, left[spot]) for spot in r.sample(sorted(left), 8)}
    right = {**left, **{spot: glyph for spot, (_, glyph) in changes.items()}}
    letters = "ABCDEFGHIJKL"
    for i, panel in enumerate((left, right)):
        (x0, y0), = moved(6, [(28 + 496 * i, 26)])
        for col in range(columns):
            sheet.text(x0 + (col + 0.5) * cell, y0 - 14, letters[col], 15)
        for row in range(rows):
            sheet.text(x0 - 15, y0 + (row + 0.5) * cell, str(row + 1), 15)
        for row, col in panel:
            sheet.box(x0 + col * cell, y0 + row * cell, cell, cell, None, FAINT, 1)
        for (row, col), glyph in panel.items():
            _draw(sheet, x0 + (col + 0.5) * cell, y0 + (row + 0.5) * cell, glyph, cell)
    # 7
    curls = _lengths(r)
    middles = [(70 + 114 * i, 92) for i in range(4)] + [(110 + 130 * i, 258) for i in range(3)]
    for i, (line, middle) in enumerate(zip(curls, middles)):
        sheet.line(moved(7, line, *middle), INK, 2.5)
        sheet.text(*moved(7, [(middle[0] - 52, middle[1] - 74)])[0], "ABCDEFG"[i], 17, GREY)
    # 8
    gone, squares = _squares(r)
    for side in "hv":
        for x in range(6 + (side == "v")):
            for y in range(6 + (side == "h")):
                if (x, y, side) not in gone:
                    sheet.line(moved(8, [(x * 52, y * 52), ((x + (side == "h")) * 52, (y + (side == "v")) * 52)], 70, 10), INK, 2.5)
    # 9
    rings = [[r.randrange(8) for _ in range(14)] for _ in range(10)]
    wanted = r.choice((1, 3, 5, 7))
    for row, line in enumerate(rings):
        for col, way in enumerate(line):
            middle = (18 + 32.5 * col, 17 + 33 * row)
            arc = [(11 * cos(a * pi / 180), 11 * sin(a * pi / 180)) for a in range(way * 45 + 28, way * 45 + 333, 8)]
            sheet.line(moved(9, arc, *middle), INK, 3)
    # 10
    loop, spots, inside = _loop(r)
    sheet.line(moved(10, [(x * 21.5, y * 24.5) for x, y in [*loop, loop[0], loop[1]]], 5, 6), INK, 2)
    for name, (x, y) in spots.items():
        sheet.text(*moved(10, [((x + 0.5) * 21.5 + 5, (y + 0.5) * 24.5 + 6)])[0], name, 13, RED)

    corner = {1: "lower right", 3: "lower left", 5: "upper left", 7: "upper right"}[wanted]
    order = sorted(range(len(curls)), key=lambda i: _long(curls[i]))
    prompt = f"""The picture holds ten numbered frames. Each one asks for something else.

1. circles: how many circles are there? They are only outlined, have different sizes and overlap.
2. crossings: how often do the red line and the blue line cross each other? Where a line crosses itself does not count.
3. sheets: a heap of {len(papers)} sheets of paper, each with a letter. Give the letters in the order in which the sheets were laid down, from the lowest to the topmost, as one string.
4. strands: {len(ways)} lines run from the left edge to the right edge and cross many times. At a crossing every line goes on in its direction. At which letters do the lines 1 to {len(ways)} end? Give the letters in this order, as one string.
5. gauges: four gauges with 30 equal steps from 0 to the number at the right end of the scale. Every pointer stands exactly on a mark. Give the values of A, B, C and D.
6. differences: two panels with 12 columns and 8 rows. At a few places the sign in the right panel differs from the one in the left panel, in its shape, its colour, its direction, its filling or the small black dot. Name all these cells, as the letter of the column and the number of the row.
7. lengths: seven curved lines. Give their letters from the shortest to the longest line, measured along the line, as one string.
8. squares: a grid with some missing pieces. How many squares of any size are there whose whole border is drawn? Lines inside a square do not matter.
9. rings: how many rings have their gap at the {corner}?
10. inside: one closed line that never crosses itself. Which letters lie inside it?

Every frame counts the same, and a reading counts only if it is completely right.""" + ending(
        {"circles": 0, "crossings": 0, "sheets": "ABC", "strands": "ABC", "gauges": [0, 0, 0, 0], "differences": ["A1", "B2"],
         "lengths": "ABC", "squares": 0, "rings": 0, "inside": ["A", "B"]})
    fields = {
        "circles": value(len(circles)), "crossings": value(meetings), "sheets": value("".join(letter for letter, *_ in papers)),
        "strands": value("".join("ABCDEFGHIJKLMN"[way[-1]] for way in ways)),
        "gauges": value([top * tick // 30 for top, tick in gauges]),
        "differences": chosen([f"{letters[col]}{row + 1}" for row, col in changes]),
        "lengths": value("".join("ABCDEFG"[i] for i in order)), "squares": value(squares),
        "rings": value(sum(line.count(wanted) for line in rings)), "inside": chosen(inside)}
    return Item(prompt, fields, sheet.png(256), {
        "circles": circles, "lines": lines, "sheets": [[letter, corners] for letter, corners, _ in papers], "strands": goes,
        "gauges": gauges, "panels": [[[row, col, *glyph] for (row, col), glyph in panel.items()] for panel in (left, right)],
        "curls": curls, "gone": gone, "rings": rings, "loop": loop, "spots": spots})
