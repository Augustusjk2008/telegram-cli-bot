"""Mutants: small faults in a right function, and which tests notice them."""

from __future__ import annotations

from itertools import combinations, product

from .item import Item, chosen, ending, listing, rng, value

PROGRAMS = (
    {
        "about": "v is a list of 5 whole numbers from 0 to 3",
        "inputs": [list(v) for v in product(range(4), repeat=5)], "show": str,
        "code": ["def solve(v):", "    best = 0", "    rises = 0", "    low = v[0]", "    for p in v[1:]:",
                 "        if p - low > best:", "            best = p - low", "            rises += 1",
                 "        elif p < low:", "            low = p", "            rises = 0",
                 "    return 10 * best + rises"],
        "faults": [(2, "    best = 1"), (4, "    low = 0"), (5, "    for p in v:"), (5, "    for p in v[1:4]:"),
                   (6, "        if p - low >= best:"), (6, "        if p > low + best and p > low:"),
                   (7, "            best = p"), (7, "            best += 1"), (8, "            rises = 1"),
                   (9, "        elif p <= low:"), (9, "        elif p < low and rises < 3:"),
                   (9, "        elif p < low and best < 3:"), (10, "            low = low - 1"),
                   (10, "            low = min(low, p)"), (12, "    return 10 * best + min(rises, 2)")],
    },
    {
        "about": "v is a string of 6 characters, each of them a, b or c",
        "inputs": ["".join(v) for v in product("abc", repeat=6)], "show": lambda v: f'"{v}"',
        "code": ["def solve(v):", "    out = []", "    gone = 0", "    for c in v:", "        if out and out[-1] == c:",
                 "            out.pop()", "            gone += 1", '        elif gone >= 2 and c == "a":',
                 "            gone = 0", "        else:", "            out.append(c)",
                 '    return "".join(out) + str(gone)'],
        "faults": [(5, "        if c in out:"), (5, "        if len(out) > 1 and out[-1] == c:"),
                   (5, "        if out[-1:] == [c]:"), (6, "            out = []"), (6, "            out = out[:-1]"),
                   (7, "            gone += 2"), (8, '        elif gone == 2 and c == "a":'),
                   (8, '        elif gone >= 2 and c == "a" and out != ["a"]:'),
                   (8, '        elif gone > 2 and c == "a":'), (8, '        elif gone >= 2 and c == "a" and out:'),
                   (8, '        elif gone >= 2 and c != "b":'), (9, "            gone -= 2"),
                   (9, "            gone = len(out)"), (11, "            out.insert(0, c)"),
                   (7, "            gone = min(gone + 1, 3)")],
    },
)


def results(program, fault=None) -> list:
    """Only our own lines are ever run."""
    code = list(program["code"])
    if fault:
        code[fault[0] - 1] = fault[1]
    scope: dict = {}
    exec("\n".join(code), scope)  # noqa: S102
    return [scope["solve"](v) for v in program["inputs"]]


def make(seed: int) -> Item:
    r = rng("mutants", seed)
    program = PROGRAMS[seed % len(PROGRAMS)]
    inputs, right = program["inputs"], results(program)
    exposed = {fault: {i for i, (a, b) in enumerate(zip(right, results(program, fault), strict=True)) if a != b}
               for fault in program["faults"]}
    while True:
        faults = sorted(r.sample(program["faults"], 9))
        tests = r.sample(range(len(inputs)), 8)
        never = [i for i, f in enumerate(faults) if not exposed[f]]
        missed = [i for i, f in enumerate(faults) if exposed[f] and not exposed[f] & set(tests)]
        seen = [i for i, f in enumerate(faults) if exposed[f] & set(tests)]
        if len(never) != 2 or len(missed) != 1 or len(exposed[faults[missed[0]]]) > 80:
            continue
        smallest = []
        for size in range(1, 9):
            smallest = [picked for picked in combinations(range(8), size)
                        if all(exposed[faults[i]] & {tests[t] for t in picked} for i in seen)]
            if smallest:
                break
        part = r.sample(range(8), 3)
        alive = [i for i, f in enumerate(faults) if not exposed[f] & {tests[t] for t in part}]
        if size in (3, 4) and len(smallest) <= 4 and 4 <= len(alive) <= 7:
            break
    show = program["show"]
    part.sort()
    prompt = f"""The input of this Python function, {program['about']}.

{chr(10).join(f'{i:2} | {line}' for i, line in enumerate(program['code'], 1))}

Below are nine mutants. Each mutant is the same function with exactly one line replaced:

{chr(10).join(f'M{i}: line {line} becomes |{text}' for i, (line, text) in enumerate(faults, 1))}

And these are eight tests, each with its input:

{chr(10).join(f'T{i}: v = {show(inputs[t])}' for i, t in enumerate(tests, 1))}

A test exposes a mutant if the mutant returns something else for its input than the original function does.

1. alive: which mutants are exposed by none of the three tests {listing(f'T{t + 1}' for t in part)}?
2. equal: which mutants cannot be exposed by any allowed input at all?
3. smallest: find the smallest set of tests that together expose every mutant that the eight tests expose. If several sets of this size work, any of them is accepted.
4. input: exactly one mutant is exposed by none of the eight tests although some other allowed input exposes it. Give one input that exposes it.""" + ending(
        {"alive": ["M1", "M2"], "equal": ["M1"], "smallest": ["T1", "T2"], "input": inputs[0]})
    names = lambda picked: [f"M{i + 1}" for i in picked]  # noqa: E731
    return Item(prompt.replace("The input of this Python function, v is", "The input v of this Python function is"), {
        "alive": chosen(names(alive)), "equal": chosen(names(never)),
        "smallest": chosen(*([f"T{t + 1}" for t in picked] for picked in smallest)),
        "input": value(*(inputs[i] for i in sorted(exposed[faults[missed[0]]]))),
    })
