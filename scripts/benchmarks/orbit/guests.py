"""The Large Table: the most people of whom no two have quarrelled."""

from __future__ import annotations

from .item import Item, chosen, ending, rng, value

# People and quarrels.
SHAPES = ((50, 140),)


def largest(near: list[int]) -> tuple[int, list[int]]:
    """Every largest group, as bits. Branches on whoever has quarrelled with most of the others."""
    best, found = 0, []

    def descend(free: int, group: int, size: int):
        nonlocal best, found
        if size + free.bit_count() < best:
            return
        most, who, rest = 0, -1, free
        while rest:
            i = (rest & -rest).bit_length() - 1
            rest &= rest - 1
            if (n := (near[i] & free).bit_count()) > most:
                most, who = n, i
        if who < 0:
            size, group = size + free.bit_count(), group | free
            if size > best:
                best, found = size, []
            if size == best:
                found.append(group)
            return
        descend(free & ~near[who] & ~(1 << who), group | 1 << who, size + 1)
        descend(free & ~(1 << who), group, size)

    descend((1 << len(near)) - 1, 0, 0)
    return best, found


def _obvious(r, near) -> int:
    """What inviting whoever has the fewest quarrels left leads to."""
    free, size = (1 << len(near)) - 1, 0
    while free:
        left = {i: (near[i] & free).bit_count() for i in range(len(near)) if free >> i & 1}
        who = r.choice([i for i, n in left.items() if n == min(left.values())])
        free &= ~(near[who] | 1 << who)
        size += 1
    return size


def make(seed: int) -> Item:
    r = rng("guests", seed)
    people, quarrels = SHAPES[seed]
    while True:
        pairs: set = set()
        while len(pairs) < quarrels:
            pairs.add(tuple(sorted(r.sample(range(people), 2))))
        near = [0] * people
        for a, b in pairs:
            near[a] |= 1 << b
            near[b] |= 1 << a
        if min(n.bit_count() for n in near) < 3:
            continue
        size, groups = largest(near)
        if len(groups) <= 12 and max(_obvious(r, near) for _ in range(200)) < size:
            break

    def names(bits):
        return [i + 1 for i in range(people) if bits >> i & 1]

    rows = "\n".join(f"  {i + 1}: {', '.join(map(str, names(near[i])))}" for i in range(people))
    prompt = f"""{people} people are numbered 1 to {people}. This list names, after each number, everybody with whom this person has quarrelled. Quarrels are mutual.

{rows}

Invite as many people as possible, so that no two of them have quarrelled with each other.

1. size: how many people can be invited at most?
2. people: the numbers of such a largest group. If there are several, any of them is accepted.""" + ending(
        {"size": 2, "people": [1, 2]})
    return Item(prompt, {"size": value(size), "people": chosen(*map(names, groups))})
