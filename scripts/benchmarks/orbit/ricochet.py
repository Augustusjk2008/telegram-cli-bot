"""Sliding Robots: the shortest solution of a puzzle in which every robot is also an obstacle."""

from __future__ import annotations

from .item import Item, ending, rng, value

WAYS = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}
# Side of the board, blocked cells, and the length of the shortest solution.
SHAPES = ((8, 9, 6), (10, 13, 8), (11, 10, 11))


def search(size, blocked, start, deepest):
    """Breadth first. The distance of every position, and the moves that led there on a shortest way."""
    free = [[(row, col) not in blocked for col in range(size)] for row in range(size)]
    seen, front, came = {start: 0}, [start], {}
    for depth in range(1, deepest + 1):
        following = []
        for state in front:
            for i, robot in enumerate("ABC"):
                others = state[:i] + state[i + 1:]
                for way, (dr, dc) in WAYS.items():
                    row, col = state[i]
                    while (0 <= row + dr < size and 0 <= col + dc < size and free[row + dr][col + dc]
                           and (row + dr, col + dc) not in others):
                        row, col = row + dr, col + dc
                    if (row, col) == state[i]:
                        continue
                    new = (*state[:i], (row, col), *state[i + 1:])
                    if new not in seen:
                        seen[new] = depth
                        following.append(new)
                    if seen[new] == depth:
                        came.setdefault(new, []).append((state, robot + way))
        front = following
    return seen, came


def solutions(came, state) -> list[list[str]]:
    if state not in came:
        return [[]]
    return [[*way, move] for before, move in came[state] for way in solutions(came, before)]


def make(seed: int) -> Item:
    r = rng("ricochet", seed)
    size, walls, length = SHAPES[seed]
    cells = [(row, col) for row in range(size) for col in range(size)]
    while True:
        *blocked, a, b, c = r.sample(cells, walls + 3)
        start = (a, b, c)
        seen, came = search(size, set(blocked), start, length)
        first: dict = {}
        for state, depth in seen.items():
            first[state[0]] = min(depth, first.get(state[0], 99))
        good = []
        for target in (cell for cell, depth in first.items() if depth == length and cell not in start):
            found = [way for state, depth in seen.items() if state[0] == target and depth == length
                     for way in solutions(came, state)]
            if len(found) <= 12 and all({m[0] for m in way} == set("ABC") for way in found):
                good.append((target, sorted(found)))
        if good:
            break
    target, found = r.choice(good)
    marks = {**dict.fromkeys(blocked, "#"), a: "A", b: "B", c: "C", target: "*"}
    board = "\n".join("  " + " ".join(marks.get((row, col), ".") for col in range(size)) for row in range(size))
    prompt = f"""Three robots A, B and C stand on a board of {size} by {size} cells. North is at the top and east is on the right. Cells with # are blocked. The star marks the target. It is an ordinary free cell that robots can also slide across.

{board}

In one move, one robot starts in one of the four directions N, E, S or W and slides on until the next cell is blocked, holds another robot or lies outside the board. It cannot stop earlier. A robot that cannot leave its cell in a direction cannot make this move. The robots move one after another, in any order, and each may move several times.

Robot A has to come to a stop on the target, with as few moves as possible. Moves of B and C count as well.

1. moves: the smallest possible number of moves in total.
2. solution: the moves of a shortest solution in their order, each as the letter of the robot followed by the direction. Any shortest solution is accepted.""" + ending(
        {"moves": 2, "solution": ["AN", "BE"]})
    return Item(prompt, {"moves": value(length), "solution": value(*found)})
