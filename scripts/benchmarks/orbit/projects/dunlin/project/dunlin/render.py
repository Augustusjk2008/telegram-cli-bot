"""Turns names, values and expressions back into SQL, for the catalog and for dumps."""

from __future__ import annotations

import re
from typing import Any

from . import nodes as n
from .errors import Unsupported
from .lexer import RESERVED
from .values import as_text

_PLAIN = re.compile(r"[a-z_][a-z0-9_]*")


def name(text: str) -> str:
    if _PLAIN.fullmatch(text) and text not in RESERVED:
        return text
    return '"' + text.replace('"', '""') + '"'


def names(texts: Any) -> str:
    return ", ".join(map(name, texts))


def value(item: Any) -> str:
    if item is None:
        return "NULL"
    return "'" + item.replace("'", "''") + "'" if isinstance(item, str) else as_text(item)


def expression(node: n.Expression) -> str:
    """SQL that is read as the same expression again."""
    if isinstance(node, n.Literal):
        return value(node.value)
    if isinstance(node, n.Column):
        return name(node.name) if node.table is None else f"{name(node.table)}.{name(node.name)}"
    if isinstance(node, n.Unary):
        return f"{node.operator.upper()} {_operand(node.operand)}"
    if isinstance(node, n.Binary):
        return f"{_operand(node.left)} {node.operator.upper()} {_operand(node.right)}"
    if isinstance(node, n.Is):
        return f"{_operand(node.left)} IS {'NOT ' * node.negated}{_operand(node.right)}"
    if isinstance(node, n.Between):
        return f"{_operand(node.operand)} {'NOT ' * node.negated}BETWEEN {_operand(node.low)} AND {_operand(node.high)}"
    if isinstance(node, n.Like):
        escape = f" ESCAPE {_operand(node.escape)}" if node.escape else ""
        return f"{_operand(node.operand)} {'NOT ' * node.negated}LIKE {_operand(node.pattern)}{escape}"
    if isinstance(node, n.InList):
        return f"{_operand(node.operand)} {'NOT ' * node.negated}IN ({', '.join(map(expression, node.items))})"
    if isinstance(node, n.Cast):
        return f"CAST({expression(node.operand)} AS {node.kind})"
    if isinstance(node, n.Case):
        parts = ["CASE"] if node.operand is None else ["CASE", expression(node.operand)]
        for condition, result in node.branches:
            parts += ["WHEN", expression(condition), "THEN", expression(result)]
        if node.otherwise is not None:
            parts += ["ELSE", expression(node.otherwise)]
        return " ".join([*parts, "END"])
    if isinstance(node, n.Call) and node.window is None and node.filter is None and not node.star:
        return f"{name(node.name)}({', '.join(map(expression, node.arguments))})"
    raise Unsupported("this expression cannot be part of the schema")


def _operand(node: n.Expression) -> str:
    text = expression(node)
    return text if isinstance(node, (n.Literal, n.Column, n.Cast, n.Call, n.Case)) else f"({text})"
