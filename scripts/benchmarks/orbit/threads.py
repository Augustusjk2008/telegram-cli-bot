"""Interleavings: a few atomic lines in several threads, and everything that can come out in the end."""

from __future__ import annotations

from collections import defaultdict

from .item import HARD, Item, chosen, ending, listing, rng, value

SIZES = ((5, 5), (3, 3, 3), (4, 3, 3))


def _line(r, own: str) -> str:
    k = r.randint(1, 4)
    return r.choice([
        f"{own} = x", f"{own} = y", f"x = {own} + {k}", f"y = {own} + {k}", f"x = x + {own}", f"y = y + {own}",
        "x = x + y", f"x = x + {k}", "y = 2 * y", f"if x > {k + 2}: y = y + {k}", f"if y > {k}: x = x - 1",
        f"{own} = {own} + x",
    ])


def _program(r, sizes) -> list[list[str]]:
    threads = []
    for own, size in zip("abc", sizes):
        # Reading into an own variable first is what lets a thread work with an old value.
        lines = [f"{own} = {r.choice('xy')}"]
        while len(lines) < size:
            line = _line(r, own)
            if line != lines[-1]:
                lines.append(line)
        threads.append(lines)
    return threads


def orders(sizes) -> list[str]:
    """Every order in which the threads can take turns."""
    found = [("", tuple(sizes))]
    for _ in range(sum(sizes)):
        found = [(text + "ABC"[i], left[:i] + (left[i] - 1,) + left[i + 1:])
                 for text, left in found for i in range(len(left)) if left[i]]
    return [text for text, _ in found]


def run(threads, order: str, start) -> tuple[int, int]:
    state = {"x": start[0], "y": start[1], "a": 0, "b": 0, "c": 0}
    at = dict.fromkeys("ABC", 0)
    for name in order:
        exec(threads["ABC".index(name)][at[name]], {}, state)  # noqa: S102
        at[name] += 1
    return state["x"], state["y"]


def _results(threads, start) -> set:
    """What can come out, without the orders that lead there."""
    front = {((0,) * len(threads), (*start, 0, 0, 0))}
    for _ in range(sum(map(len, threads))):
        following = set()
        for at, values in front:
            for i, lines in enumerate(threads):
                if at[i] < len(lines):
                    state = dict(zip("xyabc", values))
                    exec(lines[at[i]], {}, state)  # noqa: S102
                    following.add((at[:i] + (at[i] + 1,) + at[i + 1:], tuple(state[name] for name in "xyabc")))
        front = following
    return {values[:2] for _, values in front}


def _reached(threads, start) -> dict[tuple, list[str]]:
    """All orders by their result. Orders with the same beginning share the work for it."""
    found = defaultdict(list)

    def walk(order, at, state):
        if len(order) == sum(map(len, threads)):
            found[state["x"], state["y"]].append(order)
        for i, lines in enumerate(threads):
            if at[i] < len(lines):
                after = dict(state)
                exec(lines[at[i]], {}, after)  # noqa: S102
                walk(order + "ABC"[i], at[:i] + (at[i] + 1,) + at[i + 1:], after)

    walk("", (0,) * len(threads), {"x": start[0], "y": start[1], "a": 0, "b": 0, "c": 0})
    return found


def _locked(order: str, block: int) -> bool:
    """The first lines of A and those of B are never mixed."""
    first = {name: [i for i, c in enumerate(order) if c == name][:block] for name in "AB"}
    return first["A"][-1] < first["B"][0] or first["B"][-1] < first["A"][0]


def make(seed: int) -> Item:
    r = rng("threads", seed)
    hard = seed == HARD["threads"]
    sizes = (4, 4, 4) if hard else SIZES[seed % len(SIZES)]
    most = 14 if hard else 9
    every = orders(sizes)
    sample = r.sample(every, min(len(every), 120))
    while True:
        threads, start = _program(r, sizes), (r.randint(0, 3), r.randint(1, 3))
        code = [[compile(line, "thread", "exec") for line in lines] for lines in threads]
        # A quick look first. Most programs have too few or too many results.
        if not (8 if hard else 5) <= len({run(code, order, start)[0] for order in sample}) <= most:
            continue
        if hard:
            ends = _results(code, start)
            if not 10 <= len({x for x, _ in ends}) <= most or len(ends) > 60:
                continue
        reached = _reached(code, start)
        finals = {x for x, _ in reached}
        block = 3
        locked = {x for (x, _), found in reached.items() if any(_locked(order, block) for order in found)}
        by_x = {x: [order for (x2, _), found in reached.items() if x2 == x for order in found] for x in finals}
        rare = min(finals, key=lambda x: (len(by_x[x]), x))
        possible = sorted(reached)
        ys = {y for _, y in possible}
        absent = sorted((x, y) for x in finals for y in ys if (x, y) not in reached)
        if ((10 if hard else 6) <= len(finals) <= most and 3 <= len(locked) <= len(finals) - 2 and 1 <= len(by_x[rare]) <= 24
                and rare not in locked and 8 <= len(possible) <= (60 if hard else 24) and len(absent) >= 6):
            break
    size = r.randint(3, 5)
    pairs = r.sample(possible, size) + r.sample(absent, 8 - size)
    r.shuffle(pairs)
    blocks = "\n\n".join(f"Thread {name}\n" + "\n".join(f"  {name}{i}: {line}" for i, line in enumerate(lines, 1))
                         for name, lines in zip("ABC", threads))
    others = "" if len(sizes) == 2 else " Thread C does not use the lock and may still run at any time."
    prompt = f"""{'Two' if len(sizes) == 2 else 'Three'} threads run at the same time and share the variables x and y. The variables {listing('abc'[:len(sizes)])} each belong to the thread of the same letter.

At the start x = {start[0]}, y = {start[1]}, and {listing('abc'[:len(sizes)])} are 0.

{blocks}

Every thread runs its own lines from top to bottom, once. One line, including a whole "if" line, happens in a single step that nothing can interrupt. Between two lines of one thread, the other threads may run any number of their lines. All threads run to their end.

1. finals: list every value that x can have at the end.
2. order: give one order of steps after which x is {rare} at the end. Write it as a string with one thread letter per step, {sum(sizes)} letters in total. If several orders are possible, any of them is accepted.
3. locked: now a lock protects the first {block} lines of thread A and also the first {block} lines of thread B. While one of these two blocks has begun and is not finished, the other one cannot begin. The lines after a block are not protected.{others} List every value that x can now have at the end.
4. pairs: without the lock again, which of these results are possible at the end?

""" + "\n".join(f"P{i}: x = {x}, y = {y}" for i, (x, y) in enumerate(pairs, 1)) + ending(
        {"finals": [0, 1], "order": "".join(n * s for n, s in zip("ABC", sizes)), "locked": [0], "pairs": ["P1", "P2"]})
    return Item(prompt, {
        "finals": chosen(finals), "order": value(*sorted(by_x[rare])), "locked": chosen(locked),
        "pairs": chosen([f"P{i}" for i, pair in enumerate(pairs, 1) if pair in reached]),
    })
