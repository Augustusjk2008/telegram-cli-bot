"""Edit single values of a JSON file with comments without rewriting the rest of it.

Agents keep their settings in hand-edited files, so an edit replaces only the text of the
value it is about. Every edit is parsed again and compared with the expected result before
it is returned.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


class JsoncError(ValueError):
    """The text is not JSON with comments, or an edit cannot be placed in it."""


@dataclass
class _Node:
    kind: str  # "object", "array" or "scalar"
    start: int
    end: int
    value: Any = None
    members: list["_Member"] = field(default_factory=list)
    items: list["_Node"] = field(default_factory=list)

    def python(self) -> Any:
        if self.kind == "object":
            return {member.key: member.value.python() for member in self.members}
        if self.kind == "array":
            return [item.python() for item in self.items]
        return self.value


@dataclass
class _Member:
    key: str
    start: int
    value: _Node


_SCALAR_RE = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")
_STRING_RE = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"')
_MAX_DEPTH = 200


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text

    def skip(self, index: int) -> int:
        """Move past whitespace and comments."""
        text, size = self.text, len(self.text)
        while index < size:
            char = text[index]
            if char in " \t\r\n\ufeff":
                index += 1
            elif text.startswith("//", index):
                newline = text.find("\n", index)
                index = size if newline < 0 else newline + 1
            elif text.startswith("/*", index):
                close = text.find("*/", index + 2)
                if close < 0:
                    raise JsoncError("注释没有结束")
                index = close + 2
            else:
                break
        return index

    def fail(self, index: int) -> JsoncError:
        line = self.text.count("\n", 0, index) + 1
        return JsoncError(f"第 {line} 行不是有效的 JSON")

    def value(self, index: int, depth: int = 0) -> _Node:
        if depth > _MAX_DEPTH:
            raise JsoncError("嵌套层级过深")
        index = self.skip(index)
        char = self.text[index:index + 1]
        if char == "{":
            return self.object(index, depth)
        if char == "[":
            return self.array(index, depth)
        if char == '"':
            text, end = self.string(index)
            return _Node("scalar", index, end, text)
        match = _SCALAR_RE.match(self.text, index)
        if match is None:
            raise self.fail(index)
        return _Node("scalar", index, match.end(), json.loads(match.group()))

    def string(self, index: int) -> tuple[str, int]:
        match = _STRING_RE.match(self.text, index)
        if match is None:
            raise self.fail(index)
        try:
            return json.loads(match.group()), match.end()
        except json.JSONDecodeError as exc:
            raise self.fail(index) from exc

    def object(self, start: int, depth: int) -> _Node:
        node = _Node("object", start, start)
        index = self.skip(start + 1)
        while self.text[index:index + 1] != "}":
            key_start = index
            key, index = self.string(index)
            index = self.skip(index)
            if self.text[index:index + 1] != ":":
                raise self.fail(index)
            value = self.value(index + 1, depth + 1)
            node.members.append(_Member(key, key_start, value))
            index = self.separator(value.end, "}")
        node.end = index + 1
        return node

    def array(self, start: int, depth: int) -> _Node:
        node = _Node("array", start, start)
        index = self.skip(start + 1)
        while self.text[index:index + 1] != "]":
            item = self.value(index, depth + 1)
            node.items.append(item)
            index = self.separator(item.end, "]")
        node.end = index + 1
        return node

    def separator(self, index: int, close: str) -> int:
        """Move past a comma, which may also trail the last element."""
        index = self.skip(index)
        char = self.text[index:index + 1]
        if char == ",":
            return self.skip(index + 1)
        if char != close:
            raise self.fail(index)
        return index


def _parse(text: str) -> _Node:
    parser = _Parser(text)
    if parser.skip(0) >= len(text):
        # An empty settings file is an empty object to every agent.
        return _Node("empty", len(text), len(text))
    root = parser.value(0)
    if parser.skip(root.end) < len(text):
        raise parser.fail(parser.skip(root.end))
    if root.kind != "object":
        raise JsoncError("配置文件的最外层必须是对象")
    return root


def loads(text: str) -> dict[str, Any]:
    root = _parse(text)
    return {} if root.kind == "empty" else root.python()


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _line_indent(text: str, index: int) -> str | None:
    """The whitespace before ``index`` when nothing else precedes it on its line."""
    line_start = text.rfind("\n", 0, index) + 1
    before = text[line_start:index]
    return before if not before.strip(" \t\ufeff") else None


def _indent_unit(text: str, root: _Node) -> str:
    for member in root.members:
        indent = _line_indent(text, member.start)
        if indent:
            return indent
    return "  "


def _render(value: Any, unit: str, indent: str, newline: str) -> str:
    rendered = json.dumps(value, ensure_ascii=False, indent=unit)
    return rendered.replace("\n", f"{newline}{indent}")


def _comma_after(parser: _Parser, index: int) -> int | None:
    index = parser.skip(index)
    return index if parser.text[index:index + 1] == "," else None


def _insert(text: str, node: _Node, key: str, value: Any, unit: str) -> str:
    newline = _newline(text)
    base = _line_indent(text, node.start)
    if base is None:
        # The object starts behind its key, whose line carries the indentation.
        line_start = text.rfind("\n", 0, node.start) + 1
        base = re.match(r"[ \t]*", text[line_start:]).group()
    entry_key = f"{json.dumps(key, ensure_ascii=False)}: "
    if not node.members:
        indent = base + unit
        inner = text[node.start + 1:node.end - 1].rstrip()
        entry = f"{newline}{indent}{entry_key}{_render(value, unit, indent, newline)}{newline}{base}"
        return text[:node.start + 1] + inner + entry + text[node.end - 1:]

    last = node.members[-1]
    comma = _comma_after(_Parser(text), last.value.end)
    # A file that ends its lists with a comma keeps doing so.
    trailing = "" if comma is None else ","
    if "\n" not in text[node.start:last.value.end]:
        separator = " " if comma is not None else ", "
        at = last.value.end if comma is None else comma + 1
        return f"{text[:at]}{separator}{entry_key}{json.dumps(value, ensure_ascii=False)}{trailing}{text[at:]}"

    indent = _line_indent(text, last.start)
    if indent is None:
        indent = base + unit
    entry = f"{indent}{entry_key}{_render(value, unit, indent, newline)}{trailing}"
    # A comment on the last line belongs to the last member, so the new one goes below it.
    after = last.value.end if comma is None else comma + 1
    line_end = text.find("\n", after)
    if line_end < 0 or line_end >= node.end:
        line_end = node.end - 1
    rest_of_line = text[after:line_end].rstrip("\r")
    head = text[:last.value.end] + "," + text[last.value.end:after] if comma is None else text[:after]
    if _Parser(text).skip(after) < line_end or line_end == node.end - 1:
        # Something other than a comment follows on this line: break it here.
        return f"{head}{newline}{entry}{newline}{base}{text[after:].lstrip()}"
    return f"{head}{rest_of_line}{newline}{entry}{text[after + len(rest_of_line):]}"


def _holds_only(text: str, node: _Node, position: int) -> bool:
    """Whether an object has nothing beside this member, not even a comment."""
    member = node.members[position]
    comma = _comma_after(_Parser(text), member.value.end)
    after = member.value.end if comma is None else comma + 1
    return len(node.members) == 1 and not (text[node.start + 1:member.start] + text[after:node.end - 1]).strip()


def _remove(text: str, node: _Node, position: int) -> str:
    if _holds_only(text, node, position):
        return f"{text[:node.start]}{{}}{text[node.end:]}"
    member = node.members[position]
    start, end = member.start, member.value.end
    comma = _comma_after(_Parser(text), end)
    if comma is not None:
        end = comma + 1
    elif position > 0:
        # The previous member must not keep a comma that nothing follows.
        previous = _comma_after(_Parser(text), node.members[position - 1].value.end)
        if previous is not None:
            text = text[:previous] + text[previous + 1:]
            start, end = start - 1, end - 1
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end >= 0 and not text[line_start:start].strip() and not re.sub(r"//.*|/\*.*?\*/", "", text[end:line_end]).strip():
        return text[:line_start] + text[line_end + 1:]
    if comma is None:
        return text[:start].rstrip(" ") + text[end:]
    return text[:start] + text[end:].lstrip(" ")


def _find(node: _Node, key: str) -> int | None:
    # Duplicate keys: the last one is the one a JSON reader keeps.
    return next((index for index in range(len(node.members) - 1, -1, -1) if node.members[index].key == key), None)


def set_value(text: str, path: Sequence[str], value: Any) -> str:
    """Return ``text`` with ``path`` set, creating missing objects on the way."""
    root = _parse(text)
    expected = {} if root.kind == "empty" else root.python()
    _set_in(expected, path, deepcopy(value))
    if root.kind == "empty":
        return json.dumps(expected, ensure_ascii=False, indent=2) + _newline(text)
    unit = _indent_unit(text, root)
    node = root
    for depth, key in enumerate(path):
        if node.kind != "object":
            raise JsoncError(f"{'.'.join(path[:depth])} 不是对象")
        position = _find(node, key)
        if position is None:
            missing: Any = value
            for name in reversed(path[depth + 1:]):
                missing = {name: missing}
            return _checked(_insert(text, node, key, missing, unit), expected)
        node = node.members[position].value
    line_start = text.rfind("\n", 0, node.start) + 1
    indent = re.match(r"[ \t]*", text[line_start:]).group()
    return _checked(text[:node.start] + _render(value, unit, indent, _newline(text)) + text[node.end:], expected)


def delete_value(text: str, path: Sequence[str], *, prune_empty: bool = False) -> str:
    """Return ``text`` without ``path``; optionally also without parents this empties."""
    root = _parse(text)
    if root.kind == "empty":
        return text
    chain: list[tuple[_Node, int]] = []
    node = root
    for key in path:
        position = _find(node, key) if node.kind == "object" else None
        if position is None:
            return text
        chain.append((node, position))
        node = node.members[position].value
    while prune_empty and len(chain) > 1 and _holds_only(text, *chain[-1]):
        chain.pop()
    expected = root.python()
    target = expected
    for key in path[:len(chain) - 1]:
        target = target[key]
    target.pop(path[len(chain) - 1], None)
    parent, position = chain[-1]
    return _checked(_remove(text, parent, position), expected)


def _set_in(target: dict[str, Any], path: Sequence[str], value: Any) -> None:
    for depth, key in enumerate(path[:-1]):
        child = target.setdefault(key, {})
        if not isinstance(child, dict):
            raise JsoncError(f"{'.'.join(path[:depth + 1])} 不是对象")
        target = child
    target[path[-1]] = value


def _checked(text: str, expected: dict[str, Any]) -> str:
    if loads(text) != expected:
        raise JsoncError("无法安全地修改该配置文件")
    return text
