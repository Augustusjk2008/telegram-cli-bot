"""Gear Train: wheels that touch, share a shaft or are joined by belts, open or crossed."""

from __future__ import annotations

import math
from fractions import Fraction

from .item import Item, chosen, each, ending, rng

# Shafts, belts among them, shafts with a second wheel, and asked wheels.
SHAPES = ((8, 2, 2, 3), (13, 4, 4, 4))
SIZE = (1500, 950)
TEETH = (12, 16, 18, 20, 24, 30, 32, 36, 40, 48)


def radius(teeth: int) -> float:
    return teeth * 2.6


def _place(r, count, belts, doubles):
    """Shafts as {name: (x, y)}, wheels as {name: (shaft, teeth)}, and links as (kind, wheel, wheel)."""
    letters = iter(r.sample("ABCDEFGHJKLMNPRSTUVWX", count + doubles))
    width, height = SIZE
    first = next(letters)
    wheels = {first: (0, r.choice(TEETH[3:7]))}
    shafts, links = [(r.uniform(150, 500), r.uniform(250, height - 250))], []
    kinds = ["belt"] * belts + ["mesh"] * (count - 1 - belts)
    r.shuffle(kinds)
    seconds = set(r.sample(range(1, count - 1), doubles))

    def reach(shaft):
        return max(radius(teeth) for s, teeth in wheels.values() if s == shaft)

    for number, kind in enumerate(kinds, 1):
        for _ in range(80):
            # The newest shafts are preferred, so that long chains appear.
            source = r.choice(list(wheels)[-3:])
            shaft, teeth = wheels[source]
            if any(source in link[1:] for link in links) and r.random() < 0.6:
                continue
            new, angle = r.choice(TEETH), r.uniform(0, 2 * math.pi)
            big = radius(teeth) == reach(shaft)
            if kind == "mesh" and not big or kind == "belt" and any(source in link[1:] and link[0] != "mesh" for link in links):
                # The small wheel of a pair lies on top of the large one, so only a belt can reach it.
                continue
            apart = radius(teeth) + radius(new) if kind == "mesh" else reach(shaft) + radius(new) + r.uniform(90, 260)
            x, y = shafts[shaft][0] + apart * math.cos(angle), shafts[shaft][1] + apart * math.sin(angle)
            space = radius(new) + 25
            if not (space < x < width - space and space < y < height - space):
                continue
            if any(math.dist((x, y), at) < reach(i) + radius(new) + 24 for i, at in enumerate(shafts) if (i, kind) != (shaft, "mesh")):
                continue
            how = kind if kind == "mesh" else r.choice(("open", "crossed"))
            if kind == "belt" and not _clear(shafts, reach, wheels, links, shafts[shaft], (x, y), max(radius(teeth), radius(new)), shaft):
                continue
            if kind == "mesh" and any(link[0] != "mesh" and _near((x, y), *(shafts[wheels[w][0]] for w in link[1:]))
                                      < radius(new) + max(radius(wheels[w][1]) for w in link[1:]) + 12 for link in links):
                continue
            break
        else:
            return None
        name = next(letters)
        shafts.append((x, y))
        wheels[name] = (number, new)
        links.append((how, source, name))
        if number in seconds:
            smaller = [t for t in TEETH if t <= new - 16]
            if not smaller:
                return None
            wheels[next(letters)] = (number, r.choice(smaller))
    return shafts, wheels, links


def _near(point, a, b) -> float:
    """Distance of a point from the stretch between two others."""
    length = math.dist(a, b) ** 2
    t = max(0, min(1, sum((p - q) * (s - q) for p, q, s in zip(point, a, b)) / length))
    return math.dist(point, [q + t * (s - q) for q, s in zip(a, b)])


def _clear(shafts, reach, wheels, links, a, b, half, own) -> bool:
    """A belt keeps away from all other wheels and belts."""
    if any(_near(at, a, b) < reach(i) + half + 12 for i, at in enumerate(shafts) if i != own):
        return False
    for kind, one, other in links:
        if kind != "mesh":
            ends = [shafts[wheels[w][0]] for w in (one, other)]
            steps = [[p + k / 20 * (q - p) for p, q in zip(*ends)] for k in range(21)]
            wide = max(radius(wheels[w][1]) for w in (one, other))
            if own not in (wheels[one][0], wheels[other][0]) and min(_near(p, a, b) for p in steps) < half + wide + 10:
                return False
    return True


def turns(wheels, links, driver) -> dict[str, Fraction]:
    """Turns of every wheel for one clockwise turn of the driver. Negative means the other direction."""
    speed = {driver: Fraction(1)}
    while len(speed) < len(wheels):
        for name, (shaft, _) in wheels.items():
            for other, (other_shaft, _) in wheels.items():
                if name in speed and shaft == other_shaft:
                    speed[other] = speed[name]
        for kind, a, b in links:
            for one, other in ((a, b), (b, a)):
                if one in speed and other not in speed:
                    speed[other] = speed[one] * wheels[one][1] / wheels[other][1] * (1 if kind == "open" else -1)
    return speed


def _picture(shafts, wheels, links) -> bytes:
    from .draw import DASHED, INK, Sheet

    # Cut to the wheels, and as large as a picture may be.
    sizes = [max(radius(teeth) for s, teeth in wheels.values() if s == i) + 20 for i in range(len(shafts))]
    left, top = (min(at[k] - size for at, size in zip(shafts, sizes)) for k in (0, 1))
    right, bottom = (max(at[k] + size for at, size in zip(shafts, sizes)) for k in (0, 1))
    zoom = min(1500 / (right - left), 1100 / (bottom - top), 1.6)
    shafts = [((x - left) * zoom, (y - top) * zoom) for x, y in shafts]
    sheet = Sheet(round((right - left) * zoom), round((bottom - top) * zoom))
    belts = []
    order = sorted(wheels, key=lambda w: -wheels[w][1])
    for name in order:
        shaft, teeth = wheels[name]
        x, y = shafts[shaft]
        size = radius(teeth) * zoom
        second = any(other != name and s == shaft and t > teeth for other, (s, t) in wheels.items())
        points = []
        for i in range(teeth * 4):
            angle = 2 * math.pi * i / (teeth * 4)
            far = size + (3 if i % 4 in (0, 1) else -4)
            points.append((x + far * math.cos(angle), y + far * math.sin(angle)))
        sheet.polygon(points, (203, 213, 225) if second else (241, 245, 249))
        sheet.line([*points, points[0]], INK, 2)
    for kind, a, b in links:
        if kind == "mesh":
            continue
        (xa, ya), (xb, yb) = shafts[wheels[a][0]], shafts[wheels[b][0]]
        ra, rb = (radius(wheels[w][1]) * zoom + 2 for w in (a, b))
        gap, along = math.dist((xa, ya), (xb, yb)), math.atan2(yb - ya, xb - xa)
        for side in (1, -1):
            # The tangent touches both wheels on the same side, or on opposite sides if the belt is crossed.
            lean = math.acos((ra - rb if kind == "open" else ra + rb) / gap)
            one = along + side * lean
            other = one if kind == "open" else one + math.pi
            belts.append([(xa + ra * math.cos(one), ya + ra * math.sin(one)),
                          (xb + rb * math.cos(other), yb + rb * math.sin(other))])
            sheet.line(belts[-1], DASHED, 5)
    for name in order:
        shaft, teeth = wheels[name]
        x, y = shafts[shaft]
        others = [t for other, (s, t) in wheels.items() if s == shaft and other != name]
        if others and others[0] < teeth:
            # The label of the large wheel stands on its free ring, away from the belts.
            ring = (radius(teeth) + radius(others[0])) / 2 * zoom
            spots = [(x + ring * math.sin(i * math.pi / 6), y - ring * math.cos(i * math.pi / 6)) for i in range(12)]
            x, y = max(spots, key=lambda at: min([round(_near(at, *belt)) for belt in belts] + [60]))
        sheet.text(x, y - 9, name, 20)
        sheet.text(x, y + 11, str(teeth), 16)
    return sheet.png()


def make(seed: int) -> Item:
    r = rng("gears", seed)
    count, belts, doubles, asked = SHAPES[seed]
    while True:
        built = _place(r, count, belts, doubles)
        if not built:
            continue
        shafts, wheels, links = built
        rings = [(t, u) for s, t in wheels.values() for z, u in wheels.values() if s == z and t > u]
        if any(radius(t) - radius(u) < 40 for t, u in rings) or {k for k, *_ in links} != {"mesh", "open", "crossed"}:
            continue
        driver = next(iter(wheels))
        speed = turns(wheels, links, driver)
        used = {w for link in links for w in link[1:]}
        # Behind a second wheel or a belt, so that the answer needs the way there.
        ends = [w for w in wheels if w in used and w != driver and not any(w == link[1] for link in links)]
        whole = math.lcm(*(abs(speed[w]).denominator for w in ends))
        clockwise = [w for w in wheels if speed[w] > 0 and w != driver]
        through = sum(1 for k, a, b in links if a in wheels and any(
            s == wheels[a][0] and o != a and o in used for o, (s, _) in wheels.items()))
        if len(ends) >= asked and whole <= 1440 and 3 <= len(clockwise) <= len(wheels) - 4 and through >= doubles - 1:
            break
    chosen_ = sorted(r.sample(ends, asked))
    laps = whole * r.choice([k for k in (1, 2, 3, 5) if whole * k <= 2000 and whole * k >= min(120, whole * 5)] or [1])
    prompt = f"""The picture shows a gear train. Every wheel has a letter and its number of teeth. Two wheels whose edges touch are in mesh. A small darker wheel on top of a larger one is fixed to it, so both turn together on the same shaft. Orange lines are toothed belts: a belt runs around two wheels, and the wheels pass one tooth for each tooth of the other, as if they were in mesh, only the direction depends on the belt. If the two lines of a belt cross, its wheels turn in opposite directions, otherwise in the same direction. A belt that reaches a small wheel on top of a larger one runs around the small wheel only.

Wheel {driver} turns clockwise and makes exactly {laps} full turns.

1. turns: how many full turns do the wheels {', '.join(chosen_[:-1])} and {chosen_[-1]} make meanwhile? Give the numbers in this order.
2. clockwise: which wheels turn clockwise? Name all of them, including {driver}.""" + ending(
        {"turns": [0] * asked, "clockwise": ["A", "B"]})
    source = [driver, laps, chosen_, [[w, s, t] for w, (s, t) in wheels.items()], [list(link) for link in links]]
    return Item(prompt, {"turns": each(int(abs(speed[w]) * laps) for w in chosen_), "clockwise": chosen([driver, *clockwise])},
                _picture(shafts, wheels, links), source)
