"""Broken Specification: find why a plan is impossible, drop the cheapest rules, then plan again."""

from __future__ import annotations

from itertools import combinations, permutations

from .item import Item, chosen, ending, rng, value

JOBS = "ABCDEFG"


def holds(rule, slot) -> bool:
    kind = rule[0]
    if kind == "before":
        return slot[rule[1]] < slot[rule[2]]
    if kind == "apart":
        return abs(slot[rule[1]] - slot[rule[2]]) == rule[3] + 1
    if kind == "away":
        return abs(slot[rule[1]] - slot[rule[2]]) != 1
    if kind == "in":
        return slot[rule[1]] in rule[2]
    if kind == "sum":
        return slot[rule[1]] + slot[rule[2]] == rule[3]
    if kind == "if":
        return slot[rule[1]] > slot[rule[2]] or slot[rule[3]] % 2 == rule[4]
    raise ValueError(kind)


def text(rule) -> str:
    kind = rule[0]
    if kind == "before":
        return f"{rule[1]} runs earlier than {rule[2]}."
    if kind == "apart":
        return f"Exactly {rule[3]} job{'s' if rule[3] > 1 else ''} run{'' if rule[3] > 1 else 's'} between {rule[1]} and {rule[2]}, in either order."
    if kind == "away":
        return f"{rule[1]} and {rule[2]} are not in neighbouring slots."
    if kind == "in":
        return f"{rule[1]} runs in slot {rule[2][0]} or slot {rule[2][1]}."
    if kind == "sum":
        return f"The slot numbers of {rule[1]} and {rule[2]} add up to {rule[3]}."
    return f"If {rule[1]} runs earlier than {rule[2]}, then {rule[3]} runs in an {'odd' if rule[4] else 'even'} slot."


def _rule(r):
    kind = r.choice(["before", "before", "apart", "away", "in", "sum", "if", "if"])
    x, y, z = r.sample(JOBS, 3)
    if kind == "before":
        return kind, x, y
    if kind == "apart":
        return kind, *sorted((x, y)), r.randint(1, 3)
    if kind == "away":
        return kind, *sorted((x, y))
    if kind == "in":
        return kind, x, tuple(sorted(r.sample(range(1, 8), 2)))
    if kind == "sum":
        return kind, *sorted((x, y)), r.randint(5, 11)
    return kind, x, y, z, r.randint(0, 1)


def solve(rules, costs, weights):
    """All minimal conflicts, the cheapest rules to drop, and the best orders afterwards."""
    masks: dict[int, list] = {}
    for order in permutations(JOBS):
        slot = {job: i for i, job in enumerate(order, 1)}
        mask = sum(1 << i for i, rule in enumerate(rules) if holds(rule, slot))
        masks.setdefault(mask, []).append(order)
    everything = (1 << len(rules)) - 1
    top = [m for m in masks if not any(m != n and m & n == m for n in masks)]

    def feasible(subset):
        return any(subset & m == subset for m in top)

    conflicts: list[int] = []
    for size in range(1, len(rules) + 1):
        for picked in combinations(range(len(rules)), size):
            subset = sum(1 << i for i in picked)
            if not any(c & subset == c for c in conflicts) and not feasible(subset):
                conflicts.append(subset)
    price = {m: sum(costs[i] for i in range(len(rules)) if not m >> i & 1) for m in top}
    best = min(price.values())
    kept = [m for m in top if price[m] == best]
    plans = []
    for m in kept:
        scored = [(sum(weights[job] * i for i, job in enumerate(order, 1)), order)
                  for mask, orders in masks.items() if mask & m == m for order in orders]
        low = min(scored)[0]
        plans.append((everything & ~m, low, [order for score, order in scored if score == low]))
    return conflicts, best, plans


def make(seed: int) -> Item:
    r = rng("conflict", seed)
    count = (9, 10, 11)[seed % 3]
    while True:
        rules = []
        while len(rules) < count:
            rule = _rule(r)
            if not any(rule[0] == other[0] and set(rule[1:3]) == set(other[1:3]) for other in rules):
                rules.append(rule)
        costs = [r.randint(2, 9) for _ in rules]
        weights = dict(zip(JOBS, r.sample(range(1, 13), len(JOBS))))
        conflicts, best, plans = solve(rules, costs, weights)
        sizes = [c.bit_count() for c in conflicts]
        if (conflicts and 2 <= len(conflicts) <= 5 and min(sizes) >= 3 and len(plans) == 1
                and plans[0][0].bit_count() == 2 and len(plans[0][2]) == 1):
            break
    dropped, objective, orders = plans[0]
    names = [f"R{i}" for i in range(1, count + 1)]

    def pick(mask):
        return [name for i, name in enumerate(names) if mask >> i & 1]

    listed = "\n".join(f"{n} (cost {c}): {text(rule)}" for n, c, rule in zip(names, costs, rules))
    prompt = f"""Seven jobs A to G have to run one after another in slots 1 to 7, one job in each slot. The planner received these rules:

{listed}

No order satisfies all of them. Answer three questions.

1. Find a minimal conflict: a set of rules that no order can satisfy together, while leaving out any one rule of the set makes the others satisfiable together. Any minimal conflict is accepted.

2. Some rules have to be dropped so that all remaining rules can be satisfied together. Dropping a rule costs the amount given with it. Find the cheapest set of rules to drop, and its total cost. A dropped rule may be broken or may still happen to hold.

3. After dropping exactly those rules, find the order that has the lowest delay and satisfies every remaining rule. The delay is the sum over all jobs of the job's weight times its slot number. The weights are {', '.join(f'{job}={weights[job]}' for job in JOBS)}. Give the order as one string of seven letters from slot 1 to slot 7, and its delay.""" + ending(
        {"conflict": ["R1", "R2"], "drop": ["R1"], "cost": 0, "order": "ABCDEFG", "delay": 0})
    return Item(prompt, {
        "conflict": chosen(*(pick(c) for c in conflicts)), "drop": chosen(pick(dropped)), "cost": value(best),
        "order": value(*("".join(order) for order in orders)), "delay": value(objective),
    })
