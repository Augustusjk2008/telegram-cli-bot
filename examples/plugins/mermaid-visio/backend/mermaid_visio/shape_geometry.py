"""Visio Geometry sections for each Mermaid node kind.

Every coordinate is written as a value plus a formula in terms of the shape's
Width and Height, so outlines keep their proportions when resized in Visio.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SIN_45 = 0.7071067811865476


def fmt(value: float) -> str:
    return f"{float(value):.6f}".rstrip("0").rstrip(".") or "0"


@dataclass(frozen=True)
class Expr:
    """`w * Width + h * Height + k`, in inches."""

    w: float = 0.0
    h: float = 0.0
    k: float = 0.0

    def __add__(self, other: "Expr") -> "Expr":
        return Expr(self.w + other.w, self.h + other.h, self.k + other.k)

    def __sub__(self, other: "Expr") -> "Expr":
        return Expr(self.w - other.w, self.h - other.h, self.k - other.k)

    def __mul__(self, factor: float) -> "Expr":
        return Expr(self.w * factor, self.h * factor, self.k * factor)

    def value(self, width: float, height: float) -> float:
        return self.w * width + self.h * height + self.k

    def formula(self) -> str:
        text = ""
        for coefficient, name in ((self.w, "Width"), (self.h, "Height"), (self.k, "")):
            if abs(coefficient) < 1e-12:
                continue
            magnitude = fmt(abs(coefficient))
            if not name:
                term = magnitude
            elif magnitude == "1":
                term = name
            else:
                term = f"{name}*{magnitude}"
            sign = "-" if coefficient < 0 else "+"
            text += (sign if text or coefficient < 0 else "") + term
        return text or "0"


ZERO = Expr()
W = Expr(w=1)
H = Expr(h=1)


def K(value: float) -> Expr:
    return Expr(k=value)


Row = tuple[str, dict[str, object]]


def _move(x: Expr, y: Expr) -> Row:
    return "MoveTo", {"X": x, "Y": y}


def _line(x: Expr, y: Expr) -> Row:
    return "LineTo", {"X": x, "Y": y}


def _arc(x: Expr, y: Expr, through: tuple[Expr, Expr], ratio: tuple[float, str] = (1.0, "1")) -> Row:
    """Elliptical arc to (x, y) passing through `through`; ratio is major/minor axis."""
    return "EllipticalArcTo", {"X": x, "Y": y, "A": through[0], "B": through[1], "C": (0.0, "0"), "D": ratio}


def _ellipse(inset: float = 0.0) -> Row:
    return "Ellipse", {
        "X": W * 0.5,
        "Y": H * 0.5,
        "A": W - K(inset),
        "B": H * 0.5,
        "C": W * 0.5,
        "D": H - K(inset),
    }


def _polygon(*points: tuple[Expr, Expr]) -> list[Row]:
    return [_move(*points[0]), *(_line(*point) for point in points[1:]), _line(*points[0])]


def _rounded_rect(r: Expr) -> list[Row]:
    c = r * (1 - SIN_45)  # distance from a corner to the middle of its arc, per axis
    return [
        _move(r, ZERO),
        _line(W - r, ZERO),
        _arc(W, r, (W - c, c)),
        _line(W, H - r),
        _arc(W - r, H, (W - c, H - c)),
        _line(r, H),
        _arc(ZERO, H - r, (c, H - c)),
        _line(ZERO, r),
        _arc(r, ZERO, (c, c)),
    ]


def _sections(kind: str, width: float, height: float) -> list[tuple[list[Row], bool]]:
    """(rows, no_fill) per Geometry section."""
    rect = _polygon((ZERO, ZERO), (W, ZERO), (W, H), (ZERO, H))
    if kind == "rounded":
        return [(_rounded_rect(K(min(0.1, height / 4, width / 4))), False)]
    if kind == "stadium":
        return [(_rounded_rect(H * 0.5 if width >= height else W * 0.5), False)]
    if kind == "subroutine":
        inset = K(min(0.08, width / 8))
        return [(rect, False), ([_move(inset, ZERO), _line(inset, H), _move(W - inset, ZERO), _line(W - inset, H)], True)]
    if kind == "database":
        ry = H * 0.15
        ratio = (width * 0.5 / (height * 0.15), "Width*0.5/(Height*0.15)")
        body = [
            _move(ZERO, H - ry),
            _arc(W, H - ry, (W * 0.5, H), ratio),
            _line(W, ry),
            _arc(ZERO, ry, (W * 0.5, ZERO), ratio),
            _line(ZERO, H - ry),
        ]
        lip = [_move(ZERO, H - ry), _arc(W, H - ry, (W * 0.5, H - ry * 2), ratio)]
        return [(body, False), (lip, True)]
    if kind == "circle":
        return [([_ellipse()], False)]
    if kind == "double_circle":
        return [([_ellipse()], False), ([_ellipse(min(0.08, width / 6))], True)]
    if kind == "asymmetric":
        return [(_polygon((ZERO, ZERO), (W, ZERO), (W, H), (ZERO, H), (H * 0.5, H * 0.5)), False)]
    if kind == "decision":
        return [(_polygon((W * 0.5, ZERO), (W, H * 0.5), (W * 0.5, H), (ZERO, H * 0.5)), False)]
    if kind == "hexagon":
        m = H * 0.25
        return [(_polygon((m, ZERO), (W - m, ZERO), (W, H * 0.5), (W - m, H), (m, H), (ZERO, H * 0.5)), False)]
    offset = H * 0.3
    if kind == "lean_right":
        return [(_polygon((ZERO, ZERO), (W - offset, ZERO), (W, H), (offset, H)), False)]
    if kind == "lean_left":
        return [(_polygon((offset, ZERO), (W, ZERO), (W - offset, H), (ZERO, H)), False)]
    if kind == "trapezoid":
        return [(_polygon((ZERO, ZERO), (W, ZERO), (W - offset, H), (offset, H)), False)]
    if kind == "trapezoid_alt":
        return [(_polygon((offset, ZERO), (W - offset, ZERO), (W, H), (ZERO, H)), False)]
    return [(rect, False)]


def geometry_xml(kind: str, width: float, height: float, *, no_line: bool = False) -> str:
    chunks = []
    for index, (rows, no_fill) in enumerate(_sections(kind, width, height)):
        lines = [
            f'      <Section N="Geometry" IX="{index}">',
            f'        <Cell N="NoFill" V="{1 if no_fill else 0}"/>',
            f'        <Cell N="NoLine" V="{1 if no_line else 0}"/>',
            '        <Cell N="NoShow" V="0"/>',
        ]
        for row_index, (row_type, cells) in enumerate(rows, start=1):
            lines.append(f'        <Row T="{row_type}" IX="{row_index}">')
            for name, cell in cells.items():
                if isinstance(cell, Expr):
                    value, formula = cell.value(width, height), cell.formula()
                else:
                    value, formula = cell  # type: ignore[misc]
                lines.append(f'          <Cell N="{name}" V="{fmt(value)}" F="{formula}"/>')
            lines.append("        </Row>")
        lines.append("      </Section>")
        chunks.append("\n".join(lines))
    return "\n".join(chunks)


def outline(kind: str, width: float, height: float) -> list[tuple[float, float]]:
    """The first Geometry section as a closed polygon in local coordinates.

    Arcs are approximated by their through-point and ellipses by 32 points, which is
    close enough to end connector routes on the drawn outline.
    """
    rows, _no_fill = _sections(kind, width, height)[0]
    points: list[tuple[float, float]] = []
    for row_type, cells in rows:
        if row_type == "Ellipse":
            return [
                (width / 2 + width / 2 * math.cos(step * math.pi / 16), height / 2 + height / 2 * math.sin(step * math.pi / 16))
                for step in range(32)
            ]
        value = {name: cell.value(width, height) for name, cell in cells.items() if isinstance(cell, Expr)}
        if row_type == "EllipticalArcTo":
            points.append((value["A"], value["B"]))
        points.append((value["X"], value["Y"]))
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    return points
