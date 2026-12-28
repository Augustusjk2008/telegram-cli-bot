"""Unlocking: a game of taking items that open others, too large to look at every way it can go."""

from __future__ import annotations

from functools import cache

from .item import Item, ending, rng, value

SHAPES = (24,)


def make(seed: int) -> Item:
    r = rng("unlock", seed)
    count = SHAPES[seed]
    while True:
        needs = {i: sorted(r.sample(range(max(1, i - 6), i), 2 if r.random() < 0.6 else 1)) for i in range(4, count + 1)}
        worth = [0] + [r.randint(1, 15) for _ in range(count)]

        @cache
        def lead(taken: int) -> int:
            """How far the player to move can get ahead from here."""
            return max((worth[i] - lead(taken | 1 << i) for i in range(1, count + 1)
                        if not taken >> i & 1 and all(taken >> n & 1 for n in needs.get(i, ()))), default=0)

        best = lead(0)
        first = [i for i in (1, 2, 3) if worth[i] - lead(1 << i) == best]
        # One right start, and not the one that looks best.
        if 2000 <= lead.cache_info().currsize <= 5000 and len(first) == 1 and worth[first[0]] < max(worth[1:4]):
            break
    rules = "\n".join(f"  {i}: {' and '.join(map(str, before))}" for i, before in needs.items())
    prompt = f"""Two players take turns, and P1 begins. There are {count} items, numbered 1 to {count}. On every turn, the player has to take exactly one item that is available, until all items are taken. The items 1, 2 and 3 are available from the start. Every other item becomes available as soon as certain items have been taken, no matter by whom:

{rules}

The items 1 to {count} have these values, in this order: {', '.join(map(str, worth[1:]))}.

At the end, each player adds up the values of the own items. Both want to be ahead of the other by as much as possible, or behind by as little as possible, and both play perfectly.

1. lead: the total of P1 minus the total of P2. It can be negative.
2. first: the only item with which P1 can begin to reach this result.""" + ending({"lead": 0, "first": 1})
    return Item(prompt, {"lead": value(best), "first": value(first[0])})
