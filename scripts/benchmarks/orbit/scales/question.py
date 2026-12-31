"""The Scales: a program that loads parcels fairly, although it only learns which side of a balance is heavier.

    python -m scripts.benchmarks.orbit.scales.question      measures the reference program again

Nobody can load all cases perfectly with so few weighings, so the points say how good a program is, not whether it is right.
"""

from __future__ import annotations

from importlib import resources
from random import Random
from statistics import median

from ..item import Item, rng

CASES = 30
MEAN, LARGEST = 1000, 5000
# What a reference program reaches in the cases, in millionths: the median over other orders of the same parcels. The first
# version of the question had a weaker program, which one of its first two answers beat by far. A stronger one came for the
# second version, and because it leaves most answers far behind, a doubling costs less there. The cases are the same.
REFERENCES = (
    (106314, 58893, 29315, 5572, 2394, 63384, 52975, 27855, 10026, 2495, 93381, 35422, 21559, 6611, 5443,
     47857, 48196, 27033, 5705, 3209, 78636, 45512, 20816, 10368, 4283, 71702, 53652, 17807, 11429, 4244),
    (63119, 14181, 7389, 664, 1596, 13582, 11549, 7611, 2033, 259, 36501, 6612, 1877, 675, 875,
     6837, 9440, 8527, 856, 498, 24485, 4679, 3307, 1402, 739, 16733, 16284, 2619, 2121, 488),
)
DOUBLING = (15, 10)
TIMES = (2, 3, 4, 6, 8)
EXAMPLE = '''```python
def solve(n, shares, limit, weigh):
    return [0] * n
```'''


def cases(seed: int = 0) -> list[dict]:
    r, found = rng("scales", seed), []
    for i in range(CASES):
        trucks = r.randint(3, 8)
        n = r.randint(max(24, 7 * trucks), 60)
        weights = []
        while len(weights) < n:
            weight = 1 + int(r.expovariate(1 / MEAN))
            if weight <= LARGEST:
                weights.append(weight)
        found.append({"weights": weights, "shares": [r.randint(1, 4) for _ in range(trucks)], "limit": n * TIMES[i % len(TIMES)]})
    return found


def imbalance(case: dict, trucks: list[int]) -> float:
    total, parts = sum(case["weights"]), sum(case["shares"])
    load = [0] * len(case["shares"])
    for weight, truck in zip(case["weights"], trucks, strict=True):
        load[truck] += weight
    return sum(abs(own - total * share / parts) for own, share in zip(load, case["shares"])) / total


def measured(case: dict, solve, rounds: int = 21) -> float:
    """Luck decides a lot in a single game, so this is the median of several."""
    results = []
    for number in range(rounds):
        order = list(range(len(case["weights"])))
        Random(number).shuffle(order)
        weights = [case["weights"][i] for i in order]

        def weigh(left, right):
            more = sum(weights[i] for i in left) - sum(weights[i] for i in right)
            return (more > 0) - (more < 0)

        results.append(imbalance({**case, "weights": weights}, solve(len(weights), case["shares"], case["limit"], weigh)))
    return median(results)


def make(seed: int) -> Item:
    games = cases()
    names = [f"case_{i:02}" for i in range(1, len(games) + 1)]
    source = resources.files(__package__).joinpath("checks.py").read_text("utf-8")
    table = {name: [game["weights"], game["shares"], game["limit"]] for name, game in zip(names, games)}
    head, mark, tail = source.partition("CASES = {}  # Filled in by the generator.\n")
    assert mark
    prompt = f"""Write a Python function that loads parcels onto trucks, although nobody knows what the parcels weigh. It can only compare groups of parcels on a balance.

    def solve(n, shares, limit, weigh):

- n is the number of parcels. They are numbered from 0 to n - 1.
- shares is a list of positive integers, one for each truck. Truck t should carry shares[t] / sum(shares) of the total weight.
- weigh(left, right) compares two groups of parcels. Both are lists of parcel numbers, neither is empty, and no parcel appears twice. It returns -1 if the left group is lighter, 1 if it is heavier, and 0 if both weigh the same.
- limit says how often weigh may be called.
- The function returns a list of n integers: for every parcel, the number of its truck, from 0.

The weights are integers. Each was drawn independently from an exponential distribution with mean {MEAN} and rounded up. Weights above {LARGEST} were drawn again.

The imbalance of a loading is the sum over all trucks of |load - goal|, divided by the total weight, where goal is the share of the truck in the total weight. It should be as small as possible.

The program is tested on {CASES} hidden cases with 24 to 60 parcels, 3 to 8 trucks, shares from 1 to 4, and a limit between {TIMES[0]} * n and {TIMES[-1]} * n. All cases count the same. In every case the imbalance is compared with that of a strong reference program:
- An equal imbalance earns 60 of 100 points, and every doubling costs {DOUBLING[seed]} points, down to 0.
- A smaller one earns 100 - 40 * (own / reference) points.
- A case without a valid result earns nothing. That includes an error, too many weighings, and more than 10 seconds of computing time.

It runs under Python 3.13 on one processor core, with the standard library only. Every case starts the program anew. You cannot test it, so check it with care.

Work this out by reasoning alone. Do not run code or use any tool.
Finish with the complete program in one Python code block, in this form:
{EXAMPLE}"""
    return Item(prompt, {}, grader="scales", checks=(head + f"CASES = {table!r}\n" + tail).encode(), reference={
        **({"step": DOUBLING[seed] / 100} if seed else {}),
        "cases": [{**game, "reference": value} for game, value in zip(games, REFERENCES[seed], strict=True)],
        "checks": [{"id": name, "seconds": 30} for name in names]})


def _measure(case: dict) -> int:
    from .reference import solve

    return round(measured(case, solve) * 1_000_000)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(11) as pool:
        print(tuple(pool.map(_measure, cases())))
