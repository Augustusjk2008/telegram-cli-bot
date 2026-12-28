"""Unknown Machine: infer hidden instructions from traces, then predict, and notice what stays open."""

from __future__ import annotations

from itertools import permutations

from .item import HARD, Item, chosen, ending, rng, value

REG = "ABC"
PAIRS = tuple(permutations(range(3), 2))
TESTS = (("always",), *(("even", r) for r in range(3)), *(("gt", r, s) for r, s in PAIRS))
ACTIONS = (
    ("none",), *(("add", r, k) for r in range(3) for k in (*range(-9, 0), *range(1, 10))),
    *(("plus", r, s) for r, s in PAIRS), *(("minus", r, s) for r, s in PAIRS),
    *(("double", r) for r in range(3)), *(("swap", r, s) for r, s in PAIRS if r < s),
)


def test(rule, state) -> bool:
    kind = rule[0]
    return kind == "always" or (state[rule[1]] % 2 == 0 if kind == "even" else state[rule[1]] > state[rule[2]])


def act(action, state) -> tuple[int, ...]:
    kind, s = action[0], list(state)
    if kind == "add":
        s[action[1]] += action[2]
    elif kind == "plus":
        s[action[1]] += s[action[2]]
    elif kind == "minus":
        s[action[1]] -= s[action[2]]
    elif kind == "double":
        s[action[1]] *= 2
    elif kind == "swap":
        s[action[1]], s[action[2]] = s[action[2]], s[action[1]]
    return tuple(v % 100 for v in s)


def step(op, state):
    return act(op[1] if test(op[0], state) else op[2], state)


def hypotheses():
    for rule in TESTS:
        for first in ACTIONS:
            for second in ACTIONS if rule[0] != "always" else (("none",),):
                yield rule, first, second


def run(ops, program, state):
    for name in program:
        state = step(ops[name], state)
    return state


def outcomes(candidates, state) -> set:
    return {step(op, state) for op in candidates}


def fits(candidates, name, program, before, after) -> bool:
    """Whether a hypothesis for `name`, with any known candidate for the others, explains a trace."""
    states = {before}
    for part in program:
        states = {out for s in states for out in outcomes(candidates[part], s)}
    return after in states


def learn(traces, order):
    """Candidates by instruction. Every trace mentions at most one instruction that is not known yet."""
    known: dict[str, list] = {}
    for name in order:
        mine = [t for t in traces if name in t[0] and set(t[0]) <= {name, *known}]
        # The cheapest trace first: one that shows the instruction alone.
        mine.sort(key=lambda t: len(t[0]))
        left = list(hypotheses())
        for program, before, after in mine:
            left = [op for op in left if fits({**known, name: [op]}, name, program, before, after)]
        known[name] = left
    return known


def _op(r):
    interesting = [a for a in ACTIONS if a[0] not in ("none",)]
    while True:
        op = (r.choice(TESTS[1:]), r.choice(interesting), r.choice(interesting))
        if op[1][0] != op[2][0]:
            return op


def _state(r):
    return tuple(r.randrange(100) for _ in range(3))


def _show(state) -> str:
    return f"A={state[0]} B={state[1]} C={state[2]}"


def make(seed: int) -> Item:
    r = rng("machine", seed)
    names = r.sample(["VEX", "ZIM", "ORB", "TAL", "QUO", "NIB", "KEF", "DRU"], 6 if seed == HARD["machine"] else 4)
    # The hard version has two more instructions that never run alone.
    alone, second, hidden, *more, half = names
    size = 10 if seed == HARD["machine"] else (5, 6, 7)[seed % 3]
    while True:
        ops = {name: _op(r) for name in names}
        traces = []

        def add(program, wanted=None):
            for _ in range(500):
                before = _state(r)
                if wanted is None or wanted(before):
                    traces.append((program, before, run(ops, program, before)))
                    return

        for truth in (True, False):
            for _ in range(3):
                add((alone,), lambda s, t=truth: test(ops[alone][0], s) is t)
        for truth in (True, False):
            for _ in range(3):
                add((alone, second), lambda s, t=truth: test(ops[second][0], step(ops[alone], s)) is t)
        for truth in (True, False):
            for _ in range(3):
                program = (hidden, second) if truth else (second, hidden)
                add(program, lambda s, t=truth, p=program: test(
                    ops[hidden][0], s if p[0] == hidden else step(ops[second], s)) is t)
        for known_, new in zip((hidden, *more), more):
            for truth in (True, False):
                for _ in range(3):
                    program = (known_, new) if truth else (new, known_)
                    add(program, lambda s, t=truth, p=program, n=new: test(
                        ops[n][0], s if p[0] == n else step(ops[p[0]], s)) is t)
        add((alone, hidden, second))
        # The last instruction only ever shows one of its two branches.
        for _ in range(4):
            add((half,), lambda s: test(ops[half][0], s))
        known = learn(traces, names)
        if any(len(known[name]) > 40 for name in names[:-1]):
            continue

        def predictable(program, state):
            for name in program:
                results = outcomes(known[name], state)
                if len(results) != 1:
                    return None
                state = results.pop()
            return state

        runs = []
        for _ in range(4000):
            program = [r.choice(names) for _ in range(size)]
            if len(set(program)) < len(names) or any(a == b for a, b in zip(program, program[1:])):
                continue
            state = _state(r)
            final = predictable(program, state)
            if final:
                runs.append((program, state, final))
            if len(runs) == 3:
                break
        states = [_state(r) for _ in range(40)]
        open_ = [s for s in states if len(outcomes(known[half], s)) > 1][:3]
        closed = [s for s in states if len(outcomes(known[half], s)) == 1][:3]
        if len(runs) == 3 and len(open_) == 3 and len(closed) == 3:
            break
    probes = open_ + closed
    r.shuffle(probes)
    r.shuffle(traces)
    log = "\n".join(f"{i:2}. {' '.join(p)}: {_show(b)} -> {_show(a)}" for i, (p, b, a) in enumerate(traces, 1))
    asked = "\n".join(f"run{i}: {' '.join(p)} starting from {_show(s)}" for i, (p, s, _) in enumerate(runs, 1))
    prompt = f"""A small machine has three registers A, B and C. Each holds an integer from 0 to 99, and all arithmetic wraps around modulo 100, so 95 + 8 gives 3 and 2 - 5 gives 97.

It knows {'six' if more else 'four'} instructions: {listing_names(names)}. The meaning of each instruction is fixed but unknown. Every one of them has the form

  if TEST then FIRST else SECOND

TEST is one of: "a given register is even", "one given register is greater than another given register", or "always true". It reads the registers as they are before the instruction changes anything.
FIRST and SECOND are each one of: do nothing; add a constant from 1 to 9 to one register; subtract a constant from 1 to 9 from one register; add one register to another; subtract one register from another; double one register; swap two registers.

The machine was observed {len(traces)} times. Each line shows the instructions that ran from left to right, the registers before the first one and the registers after the last one. Registers between two instructions were not recorded.

{log}

1. Predict the registers A, B, C at the end of each of these programs. The observations determine all three results.

{asked}

2. The observations do not determine everything about {half}. For each of the following states, consider running {half} once. Name every state for which rules that agree with all observations still allow more than one result.

""" + "\n".join(f"S{i}: {_show(s)}" for i, s in enumerate(probes, 1)) + ending(
        {"run1": [0, 0, 0], "run2": [0, 0, 0], "run3": [0, 0, 0], "undetermined": ["S1"]})
    fields = {f"run{i}": value(list(final)) for i, (_, _, final) in enumerate(runs, 1)}
    fields["undetermined"] = chosen([f"S{i}" for i, s in enumerate(probes, 1) if s in open_])
    return Item(prompt, fields)


def listing_names(names) -> str:
    return ", ".join(sorted(names)[:-1]) + " and " + sorted(names)[-1]
