"""Five Machines: the order of jobs that is done first, where good orders are easy and the best is not."""

from __future__ import annotations

from itertools import permutations

from .item import Item, ending, rng, value

# Jobs and machines.
SHAPES = ((10, 5),)


def make(seed: int) -> Item:
    import numpy as np

    r = rng("flowshop", seed)
    jobs, machines = SHAPES[seed]
    orders = np.array(list(permutations(range(jobs))), dtype=np.int8)
    while True:
        minutes = np.array([[r.randint(2, 19) for _ in range(machines)] for _ in range(jobs)], dtype=np.int16)
        # No order can beat this: one machine without a pause, and the shortest way to it and from it.
        bound = max(minutes[:, m].sum() + min(minutes[a, :m].sum() + minutes[b, m + 1:].sum()
                                              for a in range(jobs) for b in range(jobs) if a != b) for m in range(machines))
        done = [np.zeros(len(orders), np.int16) for _ in range(machines)]
        for place in range(jobs):
            for m in range(machines):
                done[m] = np.maximum(done[m], done[m - 1] if m else 0) + minutes[orders[:, place], m]
        best = done[-1].min()
        found = orders[done[-1] == best]
        if len(found) <= 12 and best >= bound + 6:
            break
    names = "ABCDEFGHIJ"[:jobs]
    table = "\n".join(f"  {name}: {', '.join(map(str, row))}" for name, row in zip(names, minutes))
    prompt = f"""The jobs A to {names[-1]} each have to pass through {machines} machines, first M1, then M2 and so on up to M{machines}. Every machine works on one job at a time, without interrupting it, and all machines take the jobs in the same order. A job may wait between two machines for as long as necessary. The list shows how many minutes each job needs on M1, M2 and so on:

{table}

M1 starts at minute 0. Choose the order of the jobs so that the last job leaves M{machines} as early as possible.

1. time: the earliest possible minute at which all jobs are done.
2. order: an order that reaches it, as a string of {jobs} letters. If there are several, any of them is accepted.""" + ending(
        {"time": 0, "order": names})
    return Item(prompt, {"time": value(int(best)), "order": value(*("".join(names[j] for j in order) for order in found))})
