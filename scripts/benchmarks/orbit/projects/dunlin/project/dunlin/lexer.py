"""Turns SQL into tokens."""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from .errors import SyntaxProblem

_TOKEN = re.compile(r"""
    (?P<space>\s+|--[^\n]*|/\*.*?\*/)
  | (?P<number>(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?(?!\w))
  | (?P<string>'(?:[^']|'')*'(?!'))
  | (?P<quoted>"(?:[^"]|"")+"(?!"))
  | (?P<name>[^\W0-9]\w*)
  | (?P<operator><>|!=|<=|>=|==|\|\||[-+*/%=<>(),.;?])
  | (?P<open>(?:'|"|/\*).*)
  | (?P<wrong>.)
""", re.VERBOSE | re.DOTALL)

# These cannot be used as names without quotes.
RESERVED = frozenset("""
    all and as between by case cast check constraint create cross default delete distinct drop else end escape except
    exists foreign from full group having in inner insert intersect into is join left like limit not null offset on or
    order outer primary references returning right select set table then union unique update values when where with
""".split())


class Token(NamedTuple):
    kind: str  # word, name, number, string, operator or end
    value: Any
    start: int
    stop: int


def tokens(sql: str) -> list[Token]:
    """A word may be a keyword or a name, a name is one in quotes."""
    found = []
    for match in _TOKEN.finditer(sql):
        text, kind = match[0], match.lastgroup
        if kind == "space":
            continue
        if kind in ("open", "wrong"):
            raise SyntaxProblem(f"cannot read {text[:20]} at {match.start()}")
        if kind == "number":
            value = int(text) if text.isdigit() else float(text)
        elif kind == "string":
            value = text[1:-1].replace("''", "'")
        elif kind == "quoted":
            kind, value = "name", text[1:-1].replace('""', '"')
        elif kind == "name":
            kind, value = "word", text.lower()
        else:
            value = {"!=": "<>", "==": "="}.get(text, text)
        found.append(Token(kind, value, match.start(), match.end()))
    found.append(Token("end", None, len(sql), len(sql)))
    return found


def split(sql: str) -> tuple[list[str], str]:
    """The statements that end with a semicolon, and the rest."""
    parts, start, empty = [], 0, True
    for match in _TOKEN.finditer(sql):
        if match[0] == ";":
            if not empty:
                parts.append(sql[start:match.start()].strip())
            start, empty = match.end(), True
        elif match.lastgroup != "space":
            empty = False
    return parts, "" if empty else sql[start:]


def statements(sql: str) -> list[str]:
    parts, rest = split(sql)
    return [*parts, rest] if rest else parts
