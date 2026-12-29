"""Read a workshop drawing and rebuild the part from simple solids."""

from __future__ import annotations

from .item import Item, ending, rng


def box(op, a, b):
    return {"op": op, "shape": "box", "from": list(a), "to": list(b)}


def cylinder(op, axis, center, diameter, a, b):
    return {"op": op, "shape": "cylinder", "axis": axis, "center": list(center), "diameter": diameter, "from": a, "to": b}


def prism(op, axis, outline, a, b):
    return {"op": op, "shape": "prism", "axis": axis, "outline": [list(p) for p in outline], "from": a, "to": b}


def even(r, low, high):
    return 2 * r.randint(low // 2, high // 2)


def bracket(r):
    """A base with a wall at its back: three outside views."""
    from .draw import Sheet
    from .drawing import View

    w, d, t = even(r, 104, 124), even(r, 62, 74), even(r, 10, 16)
    tw, h = even(r, 10, 16), even(r, 58, 70)
    a, b = even(r, 12, 20), w - even(r, 28, 38)
    cx, cz, big = (a + b) // 2 + even(r, 4, 8), h - even(r, 18, 24), even(r, 16, 22)
    x1, x2, y1, small = even(r, 18, 24), w - even(r, 44, 50), even(r, 22, 28), even(r, 8, 12)
    nw, nd = even(r, 22, 30), even(r, 16, 24)
    features = {
        "base": [box("add", (0, 0, 0), (w, d, t))], "wall": [box("add", (a, d - tw, t), (b, d, h))],
        "bore": [cylinder("cut", "y", (cx, cz), big, d - tw, d)],
        "holes": [cylinder("cut", "z", (x, y1), small, 0, t) for x in (x1, x2)],
        "notch": [box("cut", (w - nw, 0, 0), (w, nd, t))],
    }
    solids = [s for group in features.values() for s in group]
    sheet, s = Sheet(1360, 1180), 4.7
    top = View(sheet, solids, "top", (0, w, 0, d), (160, 530), s, hidden=False)
    top.title("TOP VIEW", w / 2, d + 24, "xy")
    top.across(0, x1, y1 - 40, y1 - small / 2)
    top.across(x1, x2, y1 - 40, y1 - small / 2)
    top.across(w - nw, w, d + 8, (nd, d))
    top.upward(0, y1, -10, x1 - small / 2)
    top.upward(0, d, -22, 0)
    top.upward(0, nd, w + 9, (w, w))
    top.upward(d - tw, d, w + 9, (b, b))
    top.note(x2 + small * 0.36, y1 + small * 0.36, x2 + 16, y1 + 15, f"2 x Ø{small} through")
    for x in (x1, x2):
        top.middle(x, y1, small / 2 + 4)
    front = View(sheet, solids, "front", (0, w, 0, h), (160, 1050), s)
    front.title("FRONT VIEW", w / 2, h + 15, "xz")
    front.across(0, w, -21, 0)
    front.across(0, a, -10, (0, t), before=True)
    front.across(a, cx, -10, (t, cz - big / 2))
    front.across(cx, b, -10, (cz - big / 2, t))
    front.upward(0, t, -10, 0)
    front.upward(0, h, -22, (0, a))
    front.upward(0, cz, w + 9, (w, cx + big / 2))
    front.note(cx + big * 0.36, cz + big * 0.36, cx + big / 2 + 22, h + 6, f"Ø{big} through")
    front.middle(cx, cz, big / 2 + 5)
    side = View(sheet, solids, "right", (0, d, 0, h), (920, 1050), s)
    side.title("VIEW FROM THE RIGHT", d / 2, h + 15, "yz")
    side.across(d - tw, d, -10, (t, 0))
    side.upward(0, t, d + 10, d)
    return features, sheet, {"w": w, "d": d, "t": t, "tw": tw, "h": h, "a": a, "b": b, "cx": cx, "cz": cz, "big": big,
                             "x1": x1, "x2": x2, "y1": y1, "small": small, "nw": nw, "nd": nd}


def bearing(r):
    """A plate with a bored boss, a sloping rib, a round slot and a pocket from below: top view and section."""
    from .draw import Sheet
    from .drawing import View

    w, d, t, h = even(r, 160, 180), even(r, 84, 96), even(r, 16, 22), even(r, 56, 68)
    cx, cy = even(r, 70, 80), even(r, 38, 50)
    boss, bore = even(r, 40, 48), even(r, 16, 20)
    wide, deep = bore + even(r, 8, 12), even(r, 10, 16)
    ix, iy, hole = even(r, 12, 16), even(r, 12, 16), even(r, 8, 12)
    rx, rz, rib = even(r, 8, 14), h - even(r, 8, 14), even(r, 8, 14)
    s1, s2, slot = w - even(r, 48, 54), w - even(r, 24, 28), even(r, 12, 16)
    p1, p2, pw, ph = cx - even(r, 34, 40), cx - even(r, 14, 18), even(r, 24, 36), even(r, 6, 10)
    features = {
        "base": [box("add", (0, 0, 0), (w, d, t))], "boss": [cylinder("add", "z", (cx, cy), boss, t, h)],
        "rib": [prism("add", "y", ((rx, t), (cx, t), (cx, rz), (cx - boss // 2, rz)), cy - rib // 2, cy + rib // 2)],
        "bore": [cylinder("cut", "z", (cx, cy), bore, 0, h)],
        "counterbore": [cylinder("cut", "z", (cx, cy), wide, h - deep, h)],
        "holes": [cylinder("cut", "z", (x, y), hole, 0, t) for x in (ix, w - ix) for y in (iy, d - iy)],
        "slot": [box("cut", (s1, cy - slot // 2, 0), (s2, cy + slot // 2, t)),
                 cylinder("cut", "z", (s1, cy), slot, 0, t), cylinder("cut", "z", (s2, cy), slot, 0, t)],
        "pocket": [box("cut", (p1, cy - pw // 2, 0), (p2, cy + pw // 2, ph))],
    }
    solids = [s for group in features.values() for s in group]
    sheet, s = Sheet(1360, 1240), 5.4
    top = View(sheet, solids, "top", (0, w, 0, d), (240, 640), s)
    top.title("TOP VIEW", w / 2, d + 16, "xy")
    top.across(0, ix, d + 7, (d, d - iy + hole / 2))
    top.across(w - ix, w, d + 7, (d - iy + hole / 2, d))
    top.upward(0, iy, -9, (0, ix - hole / 2))
    top.upward(d - iy, d, -9, (ix - hole / 2, 0))
    top.upward(0, d, -34, 0)
    top.upward(0, cy, -23, (0, cx - boss / 2))
    top.upward(cy - rib // 2, cy + rib // 2, -9, rx)
    top.upward(cy - pw // 2, cy + pw // 2, p1 - 7, p1, shift=-34)
    top.upward(cy - slot // 2, cy + slot // 2, w + 9, s2)
    top.note(ix + hole * 0.36, iy - hole * 0.36, ix + 30, iy - 4, f"4 x Ø{hole} through")
    top.note(cx + boss * 0.36, cy + boss * 0.36, cx + boss / 2 + 12, d - 8, f"Ø{boss}")
    top.middle(cx, cy, boss / 2 + 4)
    for x in (ix, w - ix):
        for y in (iy, d - iy):
            top.middle(x, y, hole / 2 + 3)
    for x in (s1, s2):
        top.middle(x, cy, slot / 2 + 2)
    top.plane((-1, cy), (w + 1, cy), "A", (0, -1))
    cut = View(sheet, solids, "front", (0, w, 0, h), (240, 1090), s, cut=cy, hidden=False)
    cut.title("SECTION A-A", w * 0.82, h + 9, "xz")
    cut.across(0, w, -21, 0)
    cut.across(0, cx, -13, (0, 0))
    cut.across(0, rx, t + 9, (t, t))
    cut.across(s1, s2, t + 9, t)
    cut.across(s2, w, t + 9, t)
    cut.across(p1, p2, -6, 0)
    cut.across(p2, cx, -6, 0)
    cut.upward(0, ph, p1 - 7, p1)
    cut.upward(0, t, w + 9, w)
    cut.upward(0, h, w + 21, (w, cx + boss / 2))
    cut.upward(0, rz, -14, (0, cx - boss / 2))
    cut.upward(h - deep, h, cx + boss / 2 + 9, (cx + wide / 2, cx + boss / 2))
    cut.across(cx - wide / 2, cx + wide / 2, h + 7, h, text=f"Ø{wide}")
    cut.note(cx + bore / 2, t + 12, cx + boss / 2 + 24, t + 24, f"Ø{bore} through")
    return features, sheet, {"w": w, "d": d, "t": t, "h": h, "cx": cx, "cy": cy, "boss": boss, "bore": bore, "wide": wide, "deep": deep,
                             "ix": ix, "iy": iy, "hole": hole, "rx": rx, "rz": rz, "rib": rib, "s1": s1, "s2": s2, "slot": slot,
                             "p1": p1, "p2": p2, "pw": pw, "ph": ph}


def housing(r):
    """A block with crossing stepped bores, a flange, a T-slot, a sloping edge and a pocket: five views."""
    from .draw import Sheet
    from .drawing import View

    f, w, d, h = even(r, 10, 14), even(r, 104, 112), even(r, 70, 76), even(r, 78, 84)
    cy, cz = even(r, 32, 36), even(r, 40, 44)
    flange, hole, dig = 2 * min(cy, h - cz) - even(r, 4, 6), even(r, 6, 8), even(r, 12, 18)
    pitch = 2 * int((flange / 2 - hole / 2 - 3) / 2 ** 0.5)
    d1, d2, d3 = even(r, 24, 28), even(r, 16, 20), even(r, 26, 30)
    a, b = f + even(r, 24, 30), f + w - even(r, 20, 26)
    dv, dc, vd = even(r, 8, 12), even(r, 18, 22), even(r, 8, 12)
    q1, q2 = f + w - even(r, 24, 28), h - even(r, 8, 12)
    vx = q1 - dc // 2 - even(r, 6, 10)
    e1, e2 = even(r, 16, 20), even(r, 12, 18)
    m, n1, n2, k1, k2 = f + even(r, 34, 40), even(r, 10, 14), even(r, 24, 30), even(r, 6, 8), even(r, 6, 8)
    u2 = f + w - even(r, 8, 12)
    u1, v1, depth = u2 - even(r, 20, 26), even(r, 10, 14), even(r, 8, 12)
    v2 = v1 + even(r, 14, 18)
    features = {
        "block": [box("add", (f, 0, 0), (f + w, d, h))], "flange": [cylinder("add", "x", (cy, cz), flange, 0, f)],
        "step": [box("cut", (q1, 0, q2), (f + w, d, h))],
        "slope": [prism("cut", "x", ((0, h), (e1, h), (0, h - e2)), f, f + w)],
        "left_bore": [cylinder("cut", "x", (cy, cz), d1, 0, a)], "bore": [cylinder("cut", "x", (cy, cz), d2, a, b)],
        "right_bore": [cylinder("cut", "x", (cy, cz), d3, b, f + w)],
        "top_bore": [cylinder("cut", "z", (vx, cy), dv, cz, h)], "counterbore": [cylinder("cut", "z", (vx, cy), dc, h - vd, h)],
        "slot": [box("cut", (m - n1 // 2, 0, 0), (m + n1 // 2, d, k1 + k2)), box("cut", (m - n2 // 2, 0, k1), (m + n2 // 2, d, k1 + k2))],
        "pocket": [box("cut", (u1, 0, v1), (u2, depth, v2))],
        "holes": [cylinder("cut", "x", (cy + i * pitch // 2, cz + j * pitch // 2), hole, 0, dig) for i in (1, -1) for j in (1, -1)],
    }
    solids = [s for group in features.values() for s in group]
    sheet, s = Sheet(1760, 1260), 4.2
    end, px = f + w, u2 - 4

    top = View(sheet, solids, "top", (0, end, 0, d), (170, 480), s, hidden=False)
    top.title("TOP VIEW", end / 2, d + 25, "xy")
    top.across(0, f, d + 8, (cy + flange / 2, d), before=True)
    top.across(q1, end, d + 8, d)
    top.across(0, vx, d + 16, (cy + flange / 2, cy + dc / 2))
    top.upward(0, d, -22, f)
    top.upward(0, cy, -10, (f, vx - dc / 2))
    top.upward(0, e1, end + 10, q1)
    top.middle(vx, cy, dc / 2 + 5)
    top.plane((-3, cy), (end + 3, cy), "A", (0, -1))

    cut = View(sheet, solids, "front", (0, end, 0, h), (170, 1070), s, cut=cy, hidden=False)
    cut.title("SECTION A-A", end * 0.3, h + 26, "xz")
    cut.across(0, end, -32, (cz - flange / 2, 0))
    cut.across(0, a, h + 9, (cz + flange / 2, cz + d1 / 2))
    cut.across(b, end, h + 9, (cz + d3 / 2, q2))
    cut.across(0, m, -23, (cz - flange / 2, 0))
    cut.across(m - n1 / 2, m + n1 / 2, -7, 0, before=True)
    cut.across(m - n2 / 2, m + n2 / 2, -15, k1)
    cut.upward(0, k1, m + n2 / 2 + 6, (m + n1 / 2, m + n2 / 2))
    cut.upward(0, k1 + k2, m + n2 / 2 + 16, (m + n1 / 2, m + n2 / 2))
    cut.upward(0, q2, end + 10, end)
    cut.upward(0, h, end + 22, (end, q1))
    cut.upward(0, cz, -11, (f, 0))
    cut.across(vx - dc / 2, vx + dc / 2, h + 18, h, text=f"Ø{dc}")
    cut.upward(h - vd, h, vx - dc / 2 - 9, vx - dc / 2)
    cut.note(vx - dv / 2, h - vd - 5, vx - dv / 2 - 17, h - vd - 5, f"Ø{dv}")
    cut.upward(cz - d1 / 2, cz + d1 / 2, f + (a - f) * 0.45, a, text=f"Ø{d1}")
    cut.upward(cz - d2 / 2, cz + d2 / 2, a + (b - a) * 0.3, b, text=f"Ø{d2}")
    cut.upward(cz - d3 / 2, cz + d3 / 2, b + (end - b) * 0.55, end, text=f"Ø{d3}")

    side = View(sheet, solids, "right", (0, d, 0, h), (850, 480), s, cut=px, hidden=False)
    side.title("SECTION B-B", d / 2, h + 21, "yz")
    side.across(0, depth, -9, 0)
    side.across(0, e1, h + 7, h)
    side.upward(h - e2, h, -9, (0, e1))

    left = View(sheet, solids, "left", (-d, 0, 0, h), (850, 1070), s, hidden=False)
    left.title("VIEW FROM THE LEFT", d / 2, h + 16, "yz")
    left.across(cy - pitch / 2, cy + pitch / 2, -10, cz - pitch / 2)
    left.upward(cz - pitch / 2, cz + pitch / 2, d + 10, cy + pitch / 2)
    left.note(cy - flange * 0.354, cz - flange * 0.354, -20, 10, f"Ø{flange}")
    left.note(cy - pitch / 2 - hole * 0.35, cz + pitch / 2 - hole * 0.35, -20, cz + 7, f"4 x Ø{hole}")
    left.note(cy - pitch / 2 - hole * 0.35, cz + pitch / 2 - hole * 0.35, -20, cz + 1, f"{dig} deep")
    for i in (1, -1):
        for j in (1, -1):
            left.middle(cy + i * pitch / 2, cz + j * pitch / 2, hole / 2 + 3)

    front = View(sheet, solids, "front", (0, end, 0, h), (1250, 480), s * 0.86, hidden=False)
    front.title("FRONT VIEW", end / 2, h + 16, "xz")
    front.across(u1, u2, -12, v1)
    front.across(u2, end, -12, (v1, 0))
    front.upward(0, v1, end + 9, (end, u2), before=True)
    front.upward(v1, v2, end + 9, u2)
    front.plane((px, h + 5), (px, -28), "B", (-1, 0))
    return features, sheet, {"f": f, "w": w, "d": d, "h": h, "cy": cy, "cz": cz, "flange": flange, "pitch": pitch, "hole": hole, "dig": dig,
                             "d1": d1, "d2": d2, "d3": d3, "a": a, "b": b, "vx": vx, "dv": dv, "dc": dc, "vd": vd, "e1": e1, "e2": e2,
                             "m": m, "n1": n1, "n2": n2, "k1": k1, "k2": k2, "q1": q1, "q2": q2, "u1": u1, "u2": u2, "v1": v1, "v2": v2,
                             "depth": depth}


PARTS = (bracket, bearing, housing)


def make(seed: int) -> Item:
    features, sheet, numbers = PARTS[seed](rng("part", seed))
    solids = [s for group in features.values() for s in group]
    sections = " A section shows the part cut open along the marked plane, seen in the direction of the arrows, and cut material is hatched." if seed else ""
    through = " The slot in the bottom runs along y through the whole part." if seed == 2 else ""
    hidden = " Dashed lines are edges that lie hidden behind material." if seed < 2 else ""
    prompt = f"""The picture is a workshop drawing of one part. All sizes are in millimetres and are whole numbers. Every view names its axes: x runs to the right, y runs away from the viewer of the front, and z runs up. The origin is the left, front, lowest corner of the smallest box around the whole part, so no coordinate of the part is negative.{sections}{hidden} Thin lines of short and long dashes mark centres. Ø stands for a diameter.{through}

Describe the part as a list of simple solids that are applied one after the other. "add" adds material, and "cut" takes material away from everything before it.

- box: "from" and "to" are two opposite corners [x, y, z], the smaller coordinates first.
- cylinder: "axis" is "x", "y" or "z". "center" gives the other two coordinates of the axis line in alphabetical order, for example [x, z] for axis "y". "from" and "to" are the ends along the axis.
- prism: a polygon that is stretched along "axis". "outline" lists its corners in order, each with the other two coordinates in alphabetical order. "from" and "to" are the ends along the axis.

All numbers in your answer must be whole. Use at most 40 solids. Only the shape of the finished part counts, not how you divide it.""" + ending({"solids": [
        box("add", (0, 0, 0), (50, 30, 10)), cylinder("cut", "z", (12, 15), 8, 0, 10), prism("add", "y", ((0, 10), (20, 10), (0, 25)), 5, 9)]})
    return Item(prompt, {}, sheet.png(128), grader="part", reference={"answer": {"solids": solids}, "features": features},
                source={"part": PARTS[seed].__name__, "numbers": numbers})
