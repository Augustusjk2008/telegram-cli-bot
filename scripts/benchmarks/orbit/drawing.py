"""Workshop drawings of parts that are given as a list of simple solids. Needs numpy.

Every pixel of a view follows one ray through the part. A line is drawn where the surfaces that the
ray meets change their depth or their direction, so a drawing cannot disagree with its part.
"""

from __future__ import annotations

import math

import numpy as np

from .draw import INK, SCALE, Sheet

AXES = "xyz"
GREY = (71, 85, 105)
HIDDEN = (100, 116, 139)
DIM = (29, 78, 216)
# Right, up and into the page, as axis and direction.
VIEWS = {"top": ((0, 1), (1, 1), (2, -1)), "front": ((0, 1), (2, 1), (1, 1)),
         "right": ((1, 1), (2, 1), (0, -1)), "left": ((1, -1), (2, 1), (0, 1))}


def _spans(solid, u, v, axes):
    """Where the rays enter and leave one solid along the depth axis, with the normals there."""
    iu, iv, k = axes
    lo, hi = np.full(u.shape, np.inf), np.full(u.shape, np.inf)
    first, last = (np.zeros((3, *u.shape)) for _ in range(2))
    at = {iu: u, iv: v}
    if solid["shape"] == "box":
        a, b = solid["from"], solid["to"]
        hit = (u > a[iu]) & (u < b[iu]) & (v > a[iv]) & (v < b[iv])
        lo[hit], hi[hit], first[k], last[k] = a[k], b[k], -1, 1
        return lo, hi, first, last
    axis = AXES.index(solid["axis"])
    p, q = [a for a in range(3) if a != axis]
    if axis == k:
        if solid["shape"] == "cylinder":
            hit = np.hypot(at[p] - solid["center"][0], at[q] - solid["center"][1]) < solid["diameter"] / 2
        else:
            hit = np.ones(u.shape, bool)
            for (a, b), (c, d) in _edges(solid["outline"]):
                hit &= (c - a) * (at[q] - b) - (d - b) * (at[p] - a) > 0
        lo[hit], hi[hit], first[k], last[k] = solid["from"], solid["to"], -1, 1
        return lo, hi, first, last
    # The ray crosses the solid from the side. `w` is the other direction of its outline.
    w = q if p == k else p
    long = (at[axis] > solid["from"]) & (at[axis] < solid["to"])
    if solid["shape"] == "cylinder":
        center = dict(zip((p, q), solid["center"]))
        r, off = solid["diameter"] / 2, at[w] - center[w]
        hit = long & (np.abs(off) < r)
        half = np.sqrt(np.maximum(r * r - off * off, 0))
        lo[hit], hi[hit] = (center[k] - half)[hit], (center[k] + half)[hit]
        for normal, sign in ((first, -1), (last, 1)):
            normal[w], normal[k] = off / r, sign * half / r
        return lo, hi, first, last
    near, far = np.full(u.shape, -np.inf), np.full(u.shape, np.inf)
    ok = long.copy()
    for (a, b), (c, d) in _edges(solid["outline"]):
        # Outward normal of a side that runs counterclockwise in (p, q).
        n = dict(zip((p, q), (d - b, a - c)))
        size = math.hypot(*n.values())
        rest = (a * (d - b) + b * (a - c)) - n[w] * at[w]
        if n[k] == 0:
            ok &= rest > 0
            continue
        depth = rest / n[k]
        side, normal, better = (far, last, depth < far) if n[k] > 0 else (near, first, depth > near)
        side[better] = depth[better]
        normal[w][better], normal[k][better] = n[w] / size, n[k] / size
    ok &= near < far
    lo[ok], hi[ok] = near[ok], far[ok]
    return lo, hi, first, last


def _edges(outline):
    points = [tuple(p) for p in outline]
    area = sum(a * d - b * c for (a, b), (c, d) in zip(points, points[1:] + points[:1]))
    points = points if area > 0 else points[::-1]
    return list(zip(points, points[1:] + points[:1]))


class View:
    """One view on the sheet. `at` is the pixel of the corner (left, low) of the drawn region, in mm."""

    def __init__(self, sheet: Sheet, solids, name: str, region, at, scale: float, cut: int | None = None, hidden=True):
        self.sheet, self.scale = sheet, scale
        (ru, su), (rv, sv), (rk, sk) = VIEWS[name]
        self.mirror = su
        left, right, low, high = region
        self.left, self.low, self.at = left, low, at
        step = 1 / (scale * SCALE)
        # Half a pixel beside whole millimetres, so that no ray runs inside a face.
        across = np.arange(left - 3, right + 3, step) + step * 0.37
        down = np.arange(high + 3, low - 3, -step) + step * 0.41
        gu, gv = np.meshgrid(across, down)
        spans = [_spans(s, gu * su, gv * sv, (ru, rv, rk)) for s in solids]
        depths = np.stack([d for lo, hi, _, _ in spans for d in (lo, hi)])
        if sk < 0:
            depths = np.where(np.isinf(depths), np.inf, -depths)
        if cut is not None:
            depths = np.maximum(depths, cut * sk)
        order = np.argsort(depths, axis=0, kind="stable")
        depths = np.take_along_axis(depths, order, 0)
        normals = np.stack([n for _, _, a, b in spans for n in (a, b)])
        inside = np.zeros(gu.shape, bool)
        count = np.zeros(gu.shape, int)
        depth, normal = np.zeros((10, *gu.shape), "f4"), np.zeros((10, 3, *gu.shape), "f4")
        self.cut = np.zeros(gu.shape, bool)
        for i in range(len(depths) - 1):
            with np.errstate(invalid="ignore"):
                middle = (depths[i] + depths[i + 1]) / 2
                wide = (depths[i + 1] - depths[i] > 1e-7) & np.isfinite(depths[i])
            if not wide.any():
                continue
            real = middle * sk
            now = np.zeros(gu.shape, bool)
            for solid, (lo, hi, _, _) in zip(solids, spans):
                with np.errstate(invalid="ignore"):
                    within = (real > lo) & (real < hi)
                now = now | within if solid["op"] == "add" else now & ~within
            now = np.where(wide, now, inside)
            flip = now != inside
            where = np.nonzero(flip)
            depth[(count[where], *where)] = depths[i][where]
            picked = normals[(order[i][where], slice(None), *where)]
            if cut is not None:
                fresh = depths[i][where] <= cut * sk + 1e-7
                self.cut[tuple(w[fresh] for w in where)] = now[tuple(w[fresh] for w in where)]
                picked = picked.copy()
                picked[fresh] = np.eye(3)[rk]
            normal[(count[where], slice(None), *where)] = picked
            count[where] += 1
            inside = now
        used = int(count.max())
        depth, normal = depth[:used], normal[:used]
        visible = self._lines(count > 0, depth[:1], normal[:1], rk, step)
        every = self._lines(count, depth, normal, rk, step) if hidden else np.zeros(gu.shape, bool)
        cutting = self._change(self.cut)
        self._paint(visible | cutting, every, gu.shape)

    @staticmethod
    def _change(values):
        edge = np.zeros(values.shape[-2:], bool)
        for axis in (-1, -2):
            a, b = (np.take(values, range(k, values.shape[axis] - 1 + k), axis) for k in (0, 1))
            differs = a != b
            edge[:differs.shape[-2], :differs.shape[-1]] |= differs
        return edge

    @staticmethod
    def _lines(count, depth, normal, k, step):
        """Neighbours that no single smooth surface can explain."""
        edge = View._change(count)
        for axis in (-1, -2):
            size = depth.shape[axis] - 1
            d0, d1 = (np.take(depth, range(i, size + i), axis) for i in (0, 1))
            n0, n1 = (np.take(normal, range(i, size + i), axis) for i in (0, 1))
            # A surface and its back count as the same direction.
            bend = np.abs((n0 * n1).sum(1)) < 0.985
            slope = np.minimum(np.abs(n0[:, k]), np.abs(n1[:, k]))
            jump = np.abs(d1 - d0) > 0.15 + 3 * step / np.maximum(slope, 0.02)
            steep = slope < 0.35
            found = (jump | bend & ~steep).any(0)
            edge[:found.shape[0], :found.shape[1]] |= found
        return edge

    def _paint(self, visible, every, shape):
        from PIL import Image, ImageFilter

        x, y = (round(v) for v in ((self.at[0] - 3 * self.scale) * SCALE, (self.at[1] + 3 * self.scale) * SCALE - shape[0]))
        rows, columns = np.indices(shape)

        def stamp(mask, color, size):
            image = Image.fromarray((mask * 255).astype("uint8"))
            if size > 1:
                image = image.filter(ImageFilter.MaxFilter(size))
            self.sheet.image.paste(Image.new("RGB", image.size, color), (x, y), image)

        stamp(self.cut & ((rows + columns) % 26 < 3), GREY, 1)
        near = np.asarray(Image.fromarray((visible * 255).astype("uint8")).filter(ImageFilter.MaxFilter(9))) > 0
        stamp(every & ~near & ((rows + columns) % 24 < 14), HIDDEN, 3)
        stamp(visible, INK, 5)

    def __call__(self, u, v):
        return self.at[0] + (u * self.mirror - self.left) * self.scale, self.at[1] - (v - self.low) * self.scale

    # Dimensions. Positions are in mm along the axes of the part.

    def _arrow(self, tip, way):
        (x, y), (dx, dy) = tip, way
        self.sheet.polygon([(x, y), (x - 11 * dx - 3.6 * dy, y - 11 * dy + 3.6 * dx), (x - 11 * dx + 3.6 * dy, y - 11 * dy - 3.6 * dx)], DIM)

    def _label(self, x, y, text, size=19):
        wide = len(text) * size * 0.72 + 6
        self.sheet.box(x - wide / 2, y - size * 0.62, wide, size * 1.24, "white", "white", 0)
        self.sheet.text(x, y, text, size, DIM)

    def across(self, a, b, at, start, shift=0.0, text=None, before=False):
        """From a to b along the horizontal axis, drawn at height `at`. The help lines start at `start`."""
        starts = start if isinstance(start, tuple) else (start, start)
        (x0, y), (x1, _) = self(a, at), self(b, at)
        for x, s, value in ((x0, starts[0], a), (x1, starts[1], b)):
            edge = self(value, s)[1]
            way = 1 if y > edge else -1
            self.sheet.line([(x, edge + 5 * way), (x, y + 6 * way)], DIM, 1.2)
        self._span((x0, y), (x1, y), (1, 0), shift, before, text or f"{abs(b - a):g}")

    def upward(self, a, b, at, start, shift=0.0, text=None, before=False):
        """From a to b along the vertical axis, drawn beside the part at the place `at`."""
        starts = start if isinstance(start, tuple) else (start, start)
        (x, y0), (_, y1) = self(at, a), self(at, b)
        for y, s, value in ((y0, starts[0], a), (y1, starts[1], b)):
            edge = self(s, value)[0]
            way = 1 if x > edge else -1
            self.sheet.line([(edge + 5 * way, y), (x + 6 * way, y)], DIM, 1.2)
        self._span((x, y0), (x, y1), (0, -1), shift, before, text or f"{abs(b - a):g}")

    def _span(self, a, b, way, shift, before, text):
        if (b[0] - a[0]) * way[0] + (b[1] - a[1]) * way[1] < 0:
            a, b = b, a
        length = math.dist(a, b)
        room = 30 if way[0] else 26
        need = len(text) * 14 + 30 if way[0] else 48
        dx, dy = way
        if length >= need:
            self.sheet.line([a, b], DIM, 1.4)
            self._arrow(a, (-dx, -dy))
            self._arrow(b, way)
            middle = ((a[0] + b[0]) / 2 + shift * dx, (a[1] + b[1]) / 2 + shift * dy)
        else:
            # Too narrow: the arrows point from outside, and the number stands beside them.
            self.sheet.line([(a[0] - room * dx, a[1] - room * dy), a], DIM, 1.4)
            self.sheet.line([b, (b[0] + room * dx, b[1] + room * dy)], DIM, 1.4)
            self._arrow(a, way)
            self._arrow(b, (-dx, -dy))
            away = room + (len(text) * 7 + 6 if way[0] else 12)
            end, sign = (a, -1) if before else (b, 1)
            middle = (end[0] + sign * (away + shift) * dx, end[1] + sign * (away + shift) * dy)
        self._label(*middle, text)

    def note(self, u, v, tu, tv, text):
        """An arrow to a point of the part, with a text at its other end."""
        tip, end = self(u, v), self(tu, tv)
        length = math.dist(tip, end)
        self.sheet.line([end, tip], DIM, 1.4)
        self._arrow(tip, ((tip[0] - end[0]) / length, (tip[1] - end[1]) / length))
        self._label(*end, text)

    def middle(self, u, v, reach):
        """The centre lines of something round."""
        for a, b in (((u - reach, v), (u + reach, v)), ((u, v - reach), (u, v + reach))):
            self._chain(self(*a), self(*b))

    def _chain(self, a, b):
        length = math.dist(a, b)
        way, done = ((b[0] - a[0]) / length, (b[1] - a[1]) / length), 0.0
        while done < length:
            for size in (14, 0, 3):
                if size:
                    end = min(length, done + size)
                    self.sheet.line([(a[0] + way[0] * done, a[1] + way[1] * done), (a[0] + way[0] * end, a[1] + way[1] * end)], HIDDEN, 1.1)
                done += size or 4
            done += 4

    def plane(self, a, b, name, look):
        """Where a section runs, with arrows in the direction of view. `look` points along the page."""
        p, q = self(*a), self(*b)
        self._chain(p, q)
        for x, y in (p, q):
            self.sheet.line([(x, y), (x + 26 * look[0], y + 26 * look[1])], INK, 2.4)
            self.sheet.polygon([(x + 36 * look[0], y + 36 * look[1]), (x + 24 * look[0] - 6 * look[1], y + 24 * look[1] + 6 * look[0]),
                                (x + 24 * look[0] + 6 * look[1], y + 24 * look[1] - 6 * look[0])], INK)
            self.sheet.text(x - 16 * look[0], y - 16 * look[1], name, 22, INK)

    def title(self, text, u, v, names):
        """The name of the view and its two axes."""
        x, y = self(u, v)
        self.sheet.text(x, y, text, 20, INK)
        half = len(text) * 7 + 44
        x0, y0 = x - half, y + 8
        self.sheet.line([(x0, y0), (x0 + 24 * self.mirror, y0)], INK, 2)
        self.sheet.line([(x0, y0), (x0, y0 - 24)], INK, 2)
        self.sheet.polygon([(x0 + 31 * self.mirror, y0), (x0 + 22 * self.mirror, y0 - 5), (x0 + 22 * self.mirror, y0 + 5)], INK)
        self.sheet.polygon([(x0, y0 - 31), (x0 - 5, y0 - 22), (x0 + 5, y0 - 22)], INK)
        self.sheet.text(x0 + 24 * self.mirror, y0 + 15, names[0], 17, INK)
        self.sheet.text(x0 - 13, y0 - 24, names[1], 17, INK)
