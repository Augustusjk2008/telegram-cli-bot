"""End connector routes exactly on the outlines that are drawn.

Graphviz clips routes to its own node shapes and the simple layout to rough ones,
so a route can stop short of a slanted or curved outline or run into it.
"""

from __future__ import annotations

Point = tuple[float, float]

MAX_EXTENSION = 0.75


def fit_route(points: list[Point], start_outline: list[Point] | None, end_outline: list[Point] | None) -> list[Point]:
    fitted = list(points)
    if end_outline:
        fitted = _fit_end(fitted, end_outline)
    if start_outline:
        fitted = _fit_end(fitted[::-1], start_outline)[::-1]
    return fitted if len(set(fitted)) >= 2 else list(points)


def _fit_end(points: list[Point], polygon: list[Point]) -> list[Point]:
    if len(points) < 2:
        return points
    if _inside(points[-1], polygon):
        # Cut where the route last enters the outline.
        for index in range(len(points) - 1, 0, -1):
            if not _inside(points[index - 1], polygon):
                hit = _first_hit(points[index - 1], points[index], polygon)
                return points[:index] + [hit] if hit else points
        return points
    # Extend the final segment until it meets the outline.
    (ax, ay), (bx, by) = points[-2], points[-1]
    length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
    if length == 0:
        return points
    far = (bx + (bx - ax) / length * MAX_EXTENSION, by + (by - ay) / length * MAX_EXTENSION)
    hit = _first_hit(points[-1], far, polygon)
    return points[:-1] + [hit] if hit else points


def _inside(point: Point, polygon: list[Point]) -> bool:
    x, y = point
    inside = False
    for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _first_hit(a: Point, b: Point, polygon: list[Point]) -> Point | None:
    """Nearest point to `a` where segment a-b crosses the polygon's boundary."""
    best: float | None = None
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1]):
        ex, ey = x1 - x0, y1 - y0
        denominator = dx * ey - dy * ex
        if abs(denominator) < 1e-12:
            continue
        t = ((x0 - ax) * ey - (y0 - ay) * ex) / denominator
        u = ((x0 - ax) * dy - (y0 - ay) * dx) / denominator
        if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9 and (best is None or t < best):
            best = t
    return None if best is None else (ax + dx * best, ay + dy * best)
