"""An ordered set of (key, row number) pairs, kept in a B+ tree.

Keys are tuples of sort keys (values.sort_key). A bound may be shorter than a key: it then stands before all keys that
begin with it. With TOP at its end, it stands behind them.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterator

FANOUT = 64
TOP = (3,)

Entry = tuple[tuple, int]


class _Leaf:
    __slots__ = ("entries", "next", "previous")

    def __init__(self, entries: list[Entry]) -> None:
        self.entries = entries
        self.next: _Leaf | None = None
        self.previous: _Leaf | None = None


class _Branch:
    """bounds[i] is not greater than anything in children[i + 1], and greater than everything in children[i]."""

    __slots__ = ("bounds", "children")

    def __init__(self, bounds: list[Entry], children: list) -> None:
        self.bounds = bounds
        self.children = children


class Tree:
    def __init__(self) -> None:
        self._root: _Leaf | _Branch = _Leaf([])
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def add(self, key: tuple, row: int) -> None:
        split = self._add(self._root, (key, row))
        if split is not None:
            self._root = _Branch([split[0]], [self._root, split[1]])

    def _add(self, node: _Leaf | _Branch, entry: Entry) -> tuple | None:
        """Returns the first entry of the new node and the node, if this one had to be split."""
        if isinstance(node, _Leaf):
            position = bisect_left(node.entries, entry)
            if position < len(node.entries) and node.entries[position] == entry:
                return None
            node.entries.insert(position, entry)
            self._size += 1
            return self._split_leaf(node) if len(node.entries) > FANOUT else None
        position = bisect_right(node.bounds, entry)
        split = self._add(node.children[position], entry)
        if split is None:
            return None
        node.bounds.insert(position, split[0])
        node.children.insert(position + 1, split[1])
        return self._split_branch(node) if len(node.children) > FANOUT else None

    @staticmethod
    def _split_leaf(node: _Leaf) -> tuple:
        middle = len(node.entries) // 2
        right = _Leaf(node.entries[middle:])
        del node.entries[middle:]
        right.previous, right.next = node, node.next
        if node.next is not None:
            node.next.previous = right
        node.next = right
        return right.entries[0], right

    @staticmethod
    def _split_branch(node: _Branch) -> tuple:
        middle = len(node.children) // 2
        bound = node.bounds[middle - 1]
        right = _Branch(node.bounds[middle:], node.children[middle:])
        del node.bounds[middle - 1:], node.children[middle:]
        return bound, right

    def remove(self, key: tuple, row: int) -> None:
        entry, path, node = (key, row), [], self._root
        while isinstance(node, _Branch):
            position = bisect_right(node.bounds, entry)
            path.append((node, position))
            node = node.children[position]
        position = bisect_left(node.entries, entry)
        if position == len(node.entries) or node.entries[position] != entry:
            return
        del node.entries[position]
        self._size -= 1
        if node.entries or not path:
            return
        if node.previous is not None:
            node.previous.next = node.next
        if node.next is not None:
            node.next.previous = node.previous
        while path:
            branch, position = path.pop()
            del branch.children[position]
            if branch.bounds:
                del branch.bounds[max(position - 1, 0)]
            if branch.children:
                break
        while isinstance(self._root, _Branch) and len(self._root.children) == 1:
            self._root = self._root.children[0]

    def scan(self, low: tuple = (), high: tuple | None = None, reverse: bool = False) -> Iterator[Entry]:
        """The entries from low up to, but not including, high."""
        if reverse:
            yield from self._backwards(low, high)
            return
        leaf: _Leaf | None = self._leaf((low,))
        position = bisect_left(leaf.entries, (low,))
        while leaf is not None:
            for entry in leaf.entries[position:]:
                if high is not None and entry[0] >= high:
                    return
                yield entry
            leaf, position = leaf.next, 0

    def _backwards(self, low: tuple, high: tuple | None) -> Iterator[Entry]:
        leaf: _Leaf | None = self._leaf(None if high is None else (high,))
        position = len(leaf.entries) if high is None else bisect_left(leaf.entries, (high,))
        while leaf is not None:
            for entry in reversed(leaf.entries[:position]):
                if entry[0] < low:
                    return
                yield entry
            leaf = leaf.previous
            position = len(leaf.entries) if leaf is not None else 0

    def _leaf(self, entry: tuple | None) -> _Leaf:
        """The leaf in which the entry would be, or the last one."""
        node = self._root
        while isinstance(node, _Branch):
            node = node.children[-1 if entry is None else bisect_right(node.bounds, entry)]
        return node
