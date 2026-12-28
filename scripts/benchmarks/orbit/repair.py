"""Minimal Repair: choose the fewest edits that make a small program right, and show where it fails."""

from __future__ import annotations

from itertools import combinations, product

from .item import Item, chosen, ending, listing, rng, value


def _climb(v):
    blocks = [(b - a, a) for a in range(5) for b in range(a + 1, 6) if all(v[i] < v[i + 1] for i in range(a, b - 1))]
    size, start = max(blocks)
    return [start, size]


def _covered(v):
    return len({x for a, b in v for x in range(a, b)})


def _brackets(v):
    depths = {0}
    for c in v:
        depths = {d + s for d in depths for s in ((1, -1) if c == "*" else (1,) if c == "(" else (-1,)) if d + s >= 0}
    return int(0 in depths)


PROGRAMS = (
    {
        "spec": "The input v is a list of 5 whole numbers from 0 to 3. solve(v) must return [start, size] for the longest block of neighbouring entries in which every entry is larger than the one before it. A single entry is a block of size 1. If several blocks have the greatest size, it must return the one that starts last. Positions start at 0.",
        "inputs": [list(v) for v in product(range(4), repeat=5)], "oracle": _climb,
        "code": ["def solve(v):", "    best = [0, 1]", "    start = 0", "    for i in range(1, len(v)):",
                 "        if v[i] < v[i - 1]:", "            start = i", "        size = i - start",
                 "        if size > best[1]:", "            best = [start, size]", "    return best"],
        "edits": [(2, "    best = [0, 0]"), (3, "    start = 1"), (4, "    for i in range(len(v)):"),
                  (5, "        if v[i] <= v[i - 1]:"), (6, "            start = i - 1"),
                  (7, "        size = i - start + 1"), (8, "        if size >= best[1]:"),
                  (9, "            best = [start, size + 1]"), (10, "    return [best[0], best[1] + 1]"),
                  (5, "        if v[i] == v[i - 1]:")],
    },
    {
        "spec": "The input v is a list of three pairs [a, b] of whole numbers with 0 <= a < b <= 4. Each pair marks the stretch from a to b on a line. solve(v) must return the total length that is covered by at least one stretch.",
        "inputs": [[list(p) for p in v] for v in product([(a, b) for a in range(5) for b in range(a + 1, 5)], repeat=3)],
        "oracle": _covered,
        "code": ["def solve(v):", "    v = sorted(v, key=lambda p: p[1])", "    total = 0", "    left, right = v[0]",
                 "    for a, b in v[1:]:", "        if a > right:", "            total += right - left",
                 "            left, right = a, b", "        else:", "            right = b", "    return total"],
        "edits": [(2, "    v = sorted(v, key=lambda p: p[0])"), (3, "    total = 1"), (6, "        if a >= right:"),
                  (7, "            total += b - a"), (8, "            left, right = a, max(right, b)"),
                  (10, "            right = max(right, b)"), (10, "            left, right = min(left, a), b"),
                  (11, "    return total + right - left"), (11, "    return max(total, right - left)"),
                  (2, "    v = sorted(v, key=lambda p: p[0] - p[1])")],
    },
    {
        "spec": 'The input v is a string of 6 characters, each of them "(", ")" or "*". Every * has to be replaced by either "(" or ")", independently of the others. solve(v) must return 1 if some replacement makes v a correctly nested sequence of brackets, and otherwise 0.',
        "inputs": ["".join(v) for v in product("()*", repeat=6)], "oracle": _brackets,
        "code": ["def solve(v):", "    low = high = 0", "    for c in v:", '        low += 1 if c == "(" else -1',
                 '        high += 1 if c == "(" else -1', "        if high < 1:", "            return 0",
                 "        low = max(low, 0)", "    return 1 if high == 0 else 0"],
        "edits": [(4, '        low += -1 if c == ")" else 1'), (5, '        high += -1 if c == ")" else 1'),
                  (6, "        if low < 0:"), (6, "        if high < 0:"),
                  (8, "        low = low + 2 if low < 0 else low"), (8, "        low = max(low, 1)"),
                  (8, "        low = min(low, high)"), (9, "    return 1 if low == 0 else 0"),
                  (9, "    return 1 if low == high else 0"), (9, "    return 1 if high >= 0 else 0")],
    },
)


def variant(program, picked):
    """Only our own lines are ever run."""
    code = list(program["code"])
    for i in picked:
        line, text = program["edits"][i]
        code[line - 1] = text
    scope: dict = {}
    exec("\n".join(code), scope)  # noqa: S102
    return scope["solve"]


def wrong(program, picked) -> list:
    solve = variant(program, picked)
    return [v for v in program["inputs"] if solve(v) != program["oracle"](v)]


def make(seed: int) -> Item:
    r = rng("repair", seed)
    source = PROGRAMS[seed % len(PROGRAMS)]
    program = {**source, "edits": r.sample(source["edits"], len(source["edits"]))}
    solutions = []
    for size in range(1, 5):
        for picked in combinations(range(10), size):
            if len({program["edits"][i][0] for i in picked}) == size and not wrong(program, picked):
                solutions.append(picked)
        if solutions:
            break
    if size != 3:
        raise ValueError(f"repair {seed} needs {size} edits")
    names = [f"E{i}" for i in range(1, 11)]
    failing = wrong(program, ())
    # Two right edits are still not enough. Which inputs show it?
    partial = max(combinations(solutions[0], 2), key=lambda pair: (0 < len(wrong(program, pair)), -len(wrong(program, pair))))
    left = wrong(program, partial)
    fine = [v for v in program["inputs"] if v not in left and v in failing]
    probes = r.sample(left, min(3, len(left))) + r.sample(fine, 3)
    r.shuffle(probes)
    sample = r.choice([v for v in failing if v not in probes])
    listed = "\n".join(f"{i:2} | {line}" for i, line in enumerate(program["code"], 1))
    edits = "\n".join(f"{n}: line {line} becomes |{text}" for n, (line, text) in zip(names, program["edits"]))
    show = (lambda v: f'"{v}"') if isinstance(sample, str) else str
    prompt = f"""This Python function is wrong.

{listed}

{program['spec']}

These edits are available. Each one replaces a whole line, and at most one edit per line may be used:

{edits}

1. edits: find the smallest set of edits after which solve(v) returns the right result for every allowed input. If several sets of this size work, any of them is accepted.
2. fails: give one allowed input for which the original function, without any edit, returns a wrong result.
3. returns: what does the original function return for v = {show(sample)}?
4. still: suppose that only {listing(names[i] for i in partial)} are applied. For which of these inputs is the result then wrong?

""" + "\n".join(f"I{i}: {show(v)}" for i, v in enumerate(probes, 1)) + ending(
        {"edits": ["E1", "E2"], "fails": "()()()" if isinstance(sample, str) else program["inputs"][0],
         "returns": _format(variant(program, ())(sample)), "still": ["I1"]})
    return Item(prompt, {
        "edits": chosen(*([names[i] for i in s] for s in solutions)), "fails": value(*failing),
        "returns": value(variant(program, ())(sample)),
        "still": chosen([f"I{i}" for i, v in enumerate(probes, 1) if v in left]),
    })


def _format(result):
    return [0, 0] if isinstance(result, list) else 0
