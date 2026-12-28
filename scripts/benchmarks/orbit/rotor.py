"""Returning Tokens: far too many tokens to follow one by one, and wires that lead back."""

from __future__ import annotations

from .circuit import RULES
from .item import Item, chosen, each, ending, rng, value

# Switches, wires that lead back, exits, and the range of the number of tokens.
SHAPES = ((6, 2, 3, (2_000, 9_999)), (9, 4, 4, (20_000, 99_999)))


def run(entry, wires, filled, count):
    """Token by token."""
    filled, visits, exits = set(filled), dict.fromkeys(wires, 0), {}
    for _ in range(count):
        at = entry
        while at in wires:
            visits[at] += 1
            solid = at in filled
            filled ^= {at}
            at = wires[at][0 if solid else 1]
        exits[at] = exits.get(at, 0) + 1
    return visits, exits, filled


def _graph(r, size, back, exits):
    names = r.sample("ABDEFGHKLMNPRTVWX", size)
    goals = [*names, *range(1, exits + 1)]
    returning = set(r.sample([(i, k) for i in range(2, size) for k in range(2)], back))
    wires = {}
    for i, name in enumerate(names):
        wires[name] = [r.choice(names[:i]) if (i, k) in returning else r.choice(goals[i + 1:i + 6]) for k in range(2)]
    return names, wires


def make(seed: int) -> Item:
    r = rng("rotor", seed)
    size, back, exits, (low, high) = SHAPES[seed]
    while True:
        names, wires = _graph(r, size, back, exits)
        targets = {t for pair in wires.values() for t in pair}
        if any(a == b for a, b in wires.values()) or targets < {*names[1:], *range(1, exits + 1)}:
            continue
        filled = {name for name in names if r.random() < 0.5}
        trial = run(names[0], wires, filled, 400)[0]
        if not all(60 < n < 1600 for n in trial.values()) or sum(trial.values()) < 400 * size / 2:
            continue
        count = r.randint(low, high)
        visits, ends, after = run(names[0], wires, filled, count)
        if len(ends) == exits and 2 <= len(after) <= size - 2 and 2 <= len(after ^ filled) <= size - 2:
            break
    busy = max(names[1:], key=lambda n: (visits[n], n))
    rows = [f"{name}: {'filled' if name in filled else 'hollow'}, solid wire to {solid}, dashed wire to {dashed}"
            for name, (solid, dashed) in wires.items()]
    r.shuffle(rows)
    prompt = ("This table describes a network of switches, which have letters, and exits, which have numbers. "
              "Some wires lead back, so a token can reach the same switch several times.\n\n"
              + "\n".join(rows) + "\n\n" + RULES.format(count=count, entry=names[0]) + f"""

1. exits: how many tokens left through each exit? Give the numbers for the exits 1 to {exits}, in this order.
2. visits: how many times in total did a token reach switch {busy}?
3. filled: which switches are filled after the last token?""" + ending(
                  {"exits": [0] * exits, "visits": 0, "filled": ["A", "B"]}))
    return Item(prompt, {"exits": each(ends[i] for i in range(1, exits + 1)), "visits": value(visits[busy]),
                         "filled": chosen(after)})
