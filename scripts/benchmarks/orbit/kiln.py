"""The Kiln: one order for many batches, where every good order can still be improved.

The best order is known for certain, from all sets of batches that can come first. By hand nobody gets through them, so the
points depend on how close an order comes.
"""

from __future__ import annotations

from .item import Item, ending, listing, rng

BATCHES, OPEN, DAY = 18, 16, 24
GLAZES = ("amber", "blue", "clear", "green", "white")
LETTERS = "ABCDEFGHIJKLMNOPQR"
# How much of the points for the cost every percent above the best one takes. Both models that tried the first version found
# the same good order, so the second one is stricter. The batches are the same.
SLOPES = (2.5, 4)


def draw(r) -> dict:
    change = {a: {b: 0 if a == b else r.choice((1, 2, 3, 4, 6, 8)) for b in GLAZES} for a in GLAZES}
    glaze = [GLAZES[i % len(GLAZES)] for i in range(BATCHES)]
    r.shuffle(glaze)
    hours = [r.randint(2, 9) for _ in range(BATCHES)]
    order = r.sample(range(BATCHES), BATCHES)
    before: set[tuple[int, int]] = set()
    while len(before) < BATCHES // 2:
        before.add(tuple(sorted(r.sample(range(BATCHES), 2), key=order.index)))
    total = sum(hours) + 2 * BATCHES
    due = [max(own + 2, round(r.uniform(0.1, 0.75) * total)) for own in hours]
    weight = [r.choice((1, 1, 2, 2, 3, 4, 5)) for _ in range(BATCHES)]
    return {
        "batches": {LETTERS[i]: {"glaze": glaze[i], "hours": hours[i], "due": due[i], "weight": weight[i]} for i in range(BATCHES)},
        "changeover": change, "before": sorted([LETTERS[a], LETTERS[b]] for a, b in before), "open": OPEN, "day": DAY,
    }


def best_order(plan: dict) -> tuple[int, str]:
    """Over all sets of finished batches: the ways to end with a glaze that no other way beats in time and cost."""
    rows = [plan["batches"][name] for name in LETTERS]
    needs = [sum(1 << LETTERS.index(a) for a, b in plan["before"] if b == name) for name in LETTERS]
    layer: dict = {(0, None): [(0, 0, "")]}
    for _ in rows:
        found: dict = {}
        for (done, last), ways in layer.items():
            for i, row in enumerate(rows):
                if done >> i & 1 or needs[i] & ~done:
                    continue
                need = (plan["changeover"][last][row["glaze"]] if last else 0) + row["hours"]
                into = found.setdefault((done | 1 << i, row["glaze"]), [])
                for time, cost, order in ways:
                    start = time if time % DAY + need <= OPEN else (time // DAY + 1) * DAY
                    end = start + need
                    into.append((end, cost + row["weight"] * max(0, end - row["due"]), order + LETTERS[i]))
        layer = {}
        for key, ways in found.items():
            kept = layer[key] = []
            for way in sorted(ways):
                if not kept or way[1] < kept[-1][1]:
                    kept.append(way)
    _, cost, order = min((way for ways in layer.values() for way in ways), key=lambda way: way[1:])
    return cost, order


def make(seed: int) -> Item:
    plan, slope = draw(rng("kiln", "0/0")), SLOPES[seed]
    cost, order = best_order(plan)
    batches = "\n".join(f"  {name}      {row['glaze']:<6} {row['hours']:>4} {row['due']:>6} {row['weight']:>6}"
                        for name, row in plan["batches"].items())
    change = "\n".join(f"  {a:<6}" + "".join(f"{plan['changeover'][a][b]:>7}" for b in GLAZES) for a in GLAZES)
    pairs = listing(f"{a} before {b}" for a, b in plan["before"])
    prompt = f"""A kiln fires {BATCHES} batches one after another, each exactly once. Every batch has a glaze, a firing time in hours, a due hour and a weight:

  batch  glaze  time    due weight
{batches}

If two batches in a row have different glazes, the kiln needs a changeover between them. This table gives its hours, from the glaze of the row to the glaze of the column. The first batch of all needs no changeover.

        {"".join(f"{name:>7}" for name in GLAZES)}
{change}

Time is counted in hours from 0. Of every {DAY} hours the kiln works only during the first {OPEN}: from hour 0 to {OPEN}, from {DAY} to {DAY + OPEN}, and so on. A changeover and the firing after it follow each other without a pause and lie in one and the same working period. If both together no longer fit into the current period, both wait for the start of the next one. Otherwise everything starts as early as possible.

Some batches have to be fired before others, not necessarily directly before them: {pairs}.

A batch that ends after its due hour costs its weight for every hour that it is late. A batch that ends in time costs nothing. Find an order with a total cost that is as low as possible.

1. order: the batches in the order of firing, as a string of {BATCHES} letters.
2. cost: the total cost of this order.

Points out of 100: 10 for an order that follows the rules above, 10 more if you state its cost correctly, and up to 80 for how low its cost is. These are 80 times ({slope} * best / cost - {slope - 1}), and never less than 0, where best is the lowest cost that is possible. You do not have to prove anything, so give the best order you have found.""" + ending(
        {"order": LETTERS, "cost": 0})
    return Item(prompt, {}, grader="kiln", reference={"answer": {"order": order, "cost": cost}, "plan": plan, **({"slope": slope} if seed else {})})
