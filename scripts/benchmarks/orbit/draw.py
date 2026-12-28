"""Flat, exact pictures. Needs Pillow and the DejaVu font of the system."""

from __future__ import annotations

import io
import math

from PIL import Image, ImageDraw, ImageFont

SCALE = 2
INK = (17, 24, 39)
FAINT = (148, 163, 184)
SOLID = (29, 78, 216)
DASHED = (194, 65, 12)
_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


class Sheet:
    """Coordinates are final pixels. Drawing happens at twice the size."""

    def __init__(self, width: int, height: int):
        self.size = (width, height)
        self.image = Image.new("RGB", (width * SCALE, height * SCALE), "white")
        self.pen = ImageDraw.Draw(self.image)

    def line(self, points, color=INK, width=3.0):
        points = [(x * SCALE, y * SCALE) for x, y in points]
        self.pen.line(points, fill=color, width=round(width * SCALE), joint="curve")

    def polygon(self, points, color):
        self.pen.polygon([(x * SCALE, y * SCALE) for x, y in points], fill=color)

    def circle(self, x, y, radius, fill, outline=INK, width=4):
        box = [(x - radius) * SCALE, (y - radius) * SCALE, (x + radius) * SCALE, (y + radius) * SCALE]
        self.pen.ellipse(box, fill=fill, outline=outline, width=width * SCALE)

    def box(self, x, y, width, height, fill=None, outline=INK, line=3):
        self.pen.rectangle([x * SCALE, y * SCALE, (x + width) * SCALE, (y + height) * SCALE],
                           fill=fill, outline=outline, width=line * SCALE)

    def text(self, x, y, text, size, color=INK, turn=0):
        """Centred on a point. `turn` counts quarter turns clockwise."""
        font = ImageFont.truetype(_FONT, size * SCALE)
        left, top, right, bottom = font.getbbox(text)
        stamp = Image.new("L", (right - left, bottom - top), 0)
        ImageDraw.Draw(stamp).text((-left, -top), text, font=font, fill=255)
        stamp = stamp.rotate(-90 * turn, expand=True)
        at = (round(x * SCALE - stamp.width / 2), round(y * SCALE - stamp.height / 2))
        self.image.paste(Image.new("RGB", stamp.size, color), at, stamp)

    def png(self, colors: int = 64) -> bytes:
        """A small coloured spot in a large picture needs more colours, or it turns grey."""
        out = io.BytesIO()
        self.image.resize(self.size, Image.LANCZOS).quantize(colors).save(out, "PNG", optimize=True)
        return out.getvalue()


def bezier(start, end, count=160):
    """From left to right, level at both ends."""
    reach = (end[0] - start[0]) * 0.45
    points = (start, (start[0] + reach, start[1]), (end[0] - reach, end[1]), end)
    curve = []
    for i in range(count + 1):
        t = i / count
        w = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3)
        curve.append(tuple(sum(a * p[k] for a, p in zip(w, points)) for k in (0, 1)))
    return curve


def dashes(curve, on=16.0, off=9.0):
    pieces, piece, walked = [], [curve[0]], 0.0
    for a, b in zip(curve, curve[1:]):
        walked += math.dist(a, b)
        drawing = walked % (on + off) < on
        if drawing:
            piece.append(b)
        else:
            if len(piece) > 1:
                pieces.append(piece)
            piece = [b]
    if len(piece) > 1:
        pieces.append(piece)
    return pieces
