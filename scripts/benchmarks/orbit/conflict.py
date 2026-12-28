"""Broken Specification: find why a plan is impossible, drop the cheapest rules, then plan again."""

from __future__ import annotations

from functools import lru_cache
from itertools import combinations, permutations

from .item import HARD, Item, chosen, ending, rng, value

JOBS = "ABCDEFG"


def holds(rule, slot):
    """For one order, or for all of them if the slots are arrays."""
    kind = rule[0]
    if kind == "before":
        return slot[rule[1]] < slot[rule[2]]
    if kind == "apart":
        return abs(slot[rule[1]] - slot[rule[2]]) == rule[3] + 1
    if kind == "away":
        return abs(slot[rule[1]] - slot[rule[2]]) != 1
    if kind == "in":
        return (slot[rule[1]] == rule[2][0]) | (slot[rule[1]] == rule[2][1])
    if kind == "sum":
        return slot[rule[1]] + slot[rule[2]] == rule[3]
    if kind == "if":
        return (slot[rule[1]] > slot[rule[2]]) | (slot[rule[3]] % 2 == rule[4])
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


def _rule(r, jobs):
    kind = r.choice(["before", "before", "apart", "away", "in", "sum", "if", "if"])
    x, y, z = r.sample(jobs, 3)
    if kind == "before":
        return kind, x, y
    if kind == "apart":
        return kind, *sorted((x, y)), r.randint(1, 3)
    if kind == "away":
        return kind, *sorted((x, y))
    if kind == "in":
        return kind, x, tuple(sorted(r.sample(range(1, len(jobs) + 1), 2)))
    if kind == "sum":
        return kind, *sorted((x, y)), r.randint(5, 11)
    return kind, x, y, z, r.randint(0, 1)


@lru_cache
def every(count: int):
    """All orders, and for each of them the slot of every job."""
    import numpy as np

    orders = np.array(list(permutations(range(count))))
    return orders, orders.argsort(axis=1).T + 1


def solve(rules, costs, weights, jobs, wanted):
    """All minimal conflicts, the cheapest rules to drop with their cost, and the best order afterwards with its delay.

    None unless exactly the wanted number of rules has to go and one single order is best.
    """
    import numpy as np

    orders, slots = every(len(jobs))
    slot = dict(zip(jobs, slots))
    mask = sum(np.asarray(holds(rule, slot), dtype=np.int64) << i for i, rule in enumerate(rules))
    everything = (1 << len(rules)) - 1
    found = np.unique(mask)
    top = [int(m) for m in found if np.count_nonzero(found & m == m) == 1]

    def feasible(subset):
        return any(subset & m == subset for m in top)

    price = {m: sum(costs[i] for i in range(len(rules)) if not m >> i & 1) for m in top}
    best = min(price.values())
    kept = [m for m in top if price[m] == best]
    if len(kept) != 1 or len(rules) - kept[0].bit_count() != wanted:
        return None
    delay = sum(weights[job] * slot[job] for job in jobs)
    fine = mask & kept[0] == kept[0]
    low = int(delay[fine].min())
    best_orders = ["".join(jobs[j] for j in order) for order in orders[fine & (delay == low)]]
    if len(best_orders) != 1:
        return None
    conflicts: list[int] = []
    for size in range(1, len(rules) + 1):
        for picked in combinations(range(len(rules)), size):
            subset = sum(1 << i for i in picked)
            if not any(c & subset == c for c in conflicts) and not feasible(subset):
                conflicts.append(subset)
    return conflicts, everything & ~kept[0], best, best_orders[0], low


def make(seed: int) -> Item:
    r = rng("conflict", seed)
    hard = seed == HARD["conflict"]
    jobs, count = (JOBS + "H", 14) if hard else (JOBS, (9, 10, 11)[seed % 3])
    while True:
        rules = []
        while len(rules) < count:
            rule = _rule(r, jobs)
            if not any(rule[0] == other[0] and set(rule[1:3]) == set(other[1:3]) for other in rules):
                rules.append(rule)
        costs = [r.randint(2, 9) for _ in rules]
        weights = dict(zip(jobs, r.sample(range(1, 13), len(jobs))))
        if not (solved := solve(rules, costs, weights, jobs, 3 if hard else 2)):
            continue
        conflicts, dropped, best, order, delay = solved
        if 2 <= len(conflicts) <= (12 if hard else 5) and min(c.bit_count() for c in conflicts) >= 3:
            break
    names = [f"R{i}" for i in range(1, count + 1)]

    def pick(mask):
        return [name for i, name in enumerate(names) if mask >> i & 1]

    listed = "\n".join(f"{n} (cost {c}): {text(rule)}" for n, c, rule in zip(names, costs, rules))
    prompt = f"""{'Eight' if hard else 'Seven'} jobs A to {jobs[-1]} have to run one after another in slots 1 to {len(jobs)}, one job in each slot. The planner received these rules:

{listed}

No order satisfies all of them. Answer three questions.

1. Find a minimal conflict: a set of rules that no order can satisfy together, while leaving out any one rule of the set makes the others satisfiable together. Any minimal conflict is accepted.

2. Some rules have to be dropped so that all remaining rules can be satisfied together. Dropping a rule costs the amount given with it. Find the cheapest set of rules to drop, and its total cost. A dropped rule may be broken or may still happen to hold.

3. After dropping exactly those rules, find the order that has the lowest delay and satisfies every remaining rule. The delay is the sum over all jobs of the job's weight times its slot number. The weights are {', '.join(f'{job}={weights[job]}' for job in jobs)}. Give the order as one string of {'eight' if hard else 'seven'} letters from slot 1 to slot {len(jobs)}, and its delay.""" + ending(
        {"conflict": ["R1", "R2"], "drop": ["R1"], "cost": 0, "order": jobs, "delay": 0})
    return Item(prompt, {
        "conflict": chosen(*(pick(c) for c in conflicts)), "drop": chosen(pick(dropped)), "cost": value(best),
        "order": value(order), "delay": value(delay),
    })
