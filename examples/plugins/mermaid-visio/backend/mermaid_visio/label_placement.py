"""Place edge labels beside their own route.

Graphviz's orthogonal router ignores label positions (it warns that orthogonal
edges do not handle edge labels), so its `lp` can sit next to a different line.
Labels are therefore placed here, from the routes alone: beside a segment of the
label's own route, clear of every line, node and previously placed label.
"""

from __future__ import annotations

import unicodedata

Point = tuple[float, float]
Box = tuple[float, float, float, float]

LINE_HEIGHT = 0.17
LABEL_GAP = 0.05


def text_size(text: str) -> tuple[float, float]:
    """Approximate extent of `text` at the 12 pt drawing font, in inches."""
    lines = text.split("\n") or [""]
    width = max(sum(0.17 if unicodedata.east_asian_width(char) in "WF" else 0.09 for char in line) for line in lines)
    return width, LINE_HEIGHT * len(lines)


def label_size(label: str) -> tuple[float, float]:
    width, height = text_size(label)
    return max(0.3, min(3.0, width + 0.12)), height + 0.08


def label_box(center: Point, size: tuple[float, float]) -> Box:
    (x, y), (width, height) = center, size
    return x - width / 2, y - height / 2, x + width / 2, y + height / 2


def place_label(route: list[Point], size: tuple[float, float], routes: list[list[Point]], occupied: list[Box]) -> Point:
    """Centre of a label beside `route`; falls back to the middle of its longest segment."""
    segments = sorted(_segments(route), key=_length, reverse=True)
    if not segments:
        return route[0] if route else (0.0, 0.0)
    width, height = size
    lines = [segment for other in routes for segment in _segments(other)]
    for (x0, y0), (x1, y1) in segments:
        mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
        if abs(x1 - x0) < abs(y1 - y0):
            offset = LABEL_GAP + width / 2
            candidates = [(mid_x + offset, mid_y), (mid_x - offset, mid_y)]
        else:
            offset = LABEL_GAP + height / 2
            candidates = [(mid_x, mid_y + offset), (mid_x, mid_y - offset)]
        for candidate in candidates:
            box = label_box(candidate, size)
            if not any(_overlaps(box, other) for other in occupied) and not any(segment_crosses_box(box, a, b) for a, b in lines):
                return candidate
    (x0, y0), (x1, y1) = segments[0]
    return (x0 + x1) / 2, (y0 + y1) / 2


def _segments(route: list[Point]) -> list[tuple[Point, Point]]:
    return [(a, b) for a, b in zip(route, route[1:]) if a != b]


def _length(segment: tuple[Point, Point]) -> float:
    (x0, y0), (x1, y1) = segment
    return abs(x1 - x0) + abs(y1 - y0)


def _overlaps(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def segment_crosses_box(box: Box, a: Point, b: Point) -> bool:
    """Liang-Barsky test: does segment a-b pass through `box`?"""
    min_x, min_y, max_x, max_y = box
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    t_enter, t_exit = 0.0, 1.0
    for p, q in ((-dx, x0 - min_x), (dx, max_x - x0), (-dy, y0 - min_y), (dy, max_y - y0)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t_enter = max(t_enter, t)
        else:
            t_exit = min(t_exit, t)
        if t_enter > t_exit:
            return False
    return True
