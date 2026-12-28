"""Missing Comparators: which arrays a damaged sorting network leaves unsorted."""

from __future__ import annotations

from itertools import product

from .item import Item, ending, rng, value

# Places, missing steps, and how many arrays may fail.
SHAPES = ((9, 3, (40, 110)), (12, 4, (200, 600)))


def _whole(places: int) -> list[tuple[int, int]]:
    """Batcher's merge exchange. It sorts everything."""
    steps, top = [], 1
    while top * 2 < places:
        top *= 2
    p = top
    while p:
        q, rest, far = top, 0, p
        while far:
            steps += [(i, i + far) for i in range(places - far) if i & p == rest]
            far, q, rest = q - p, q // 2, p
        p //= 2
    return steps


def _run(steps, values) -> list[int]:
    values = list(values)
    for a, b in steps:
        if values[a] > values[b]:
            values[a], values[b] = values[b], values[a]
    return values


def make(seed: int) -> Item:
    r = rng("network", seed)
    places, missing, (least, most) = SHAPES[seed]
    steps, arrays = _whole(places), list(product((0, 1), repeat=places))
    if any(_run(steps, a) != sorted(a) for a in arrays):
        raise ValueError("the whole network does not sort")
    while True:
        gone = r.sample(range(len(steps)), missing)
        left = [step for i, step in enumerate(steps) if i not in gone]
        failing = [a for a in arrays if _run(left, a) != sorted(a)]
        if least <= len(failing) <= most:
            break
    # Steps that do not touch each other can change places. That hides the pattern.
    mixed = []
    while left:
        step = r.choice([s for i, s in enumerate(left) if not any({*s} & {*other} for other in left[:i])])
        left.remove(step)
        mixed.append(step)
    ones = places // 2
    word = {4: "four", 6: "six"}[ones]
    prompt = f"""An array has {places} places, numbered 1 to {places}. A program runs these steps from left to right:

{', '.join(f'({a + 1},{b + 1})' for a, b in mixed)}

A step (i,j) compares the values at the places i and j, and exchanges them if the value at place i is larger than the value at place j. The program was meant to sort every array in ascending order, but some of its steps are missing.

Look at the {2 ** places} arrays that hold only the values 0 and 1.

1. failing: how many of them are not in ascending order after the last step?
2. smallest: write each of these arrays as a string of {places} digits, as it is before the program runs. Which one comes first in alphabetical order?
3. ones: how many of them contain exactly {word} ones?""" + ending({"failing": 0, "smallest": "0" * places, "ones": 0})
    return Item(prompt, {"failing": value(len(failing)), "smallest": value("".join(map(str, min(failing)))),
                         "ones": value(sum(sum(a) == ones for a in failing))})
