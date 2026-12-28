"""Questions that DeepSeek V4.1 Flash wrote, word for word. It gave no answers: they are computed here."""

from __future__ import annotations

from collections import deque
from functools import cache
from itertools import combinations, permutations

from .item import Item, chosen, each, value

TEXTS = {
    # The Prerequisite Draft
    "draft": """Twelve items numbered 1 through 12 are drafted under the following prerequisite constraints. An item may be taken only after all its listed prerequisites have already been taken:
Item 4 requires 1; item 5 requires 1,2; item 6 requires 3; item 7 requires 2,3; item 8 requires 4,5; item 9 requires 5,6; item 10 requires 7,8; item 11 requires 8,9; item 12 requires 9,10.
Items 1, 2, and 3 have no prerequisites.

Players P1 and P2 alternate turns, with P1 moving first. On a turn, the player takes one available item and adds its weight to their own score. All twelve items are eventually taken. Both players play optimally to maximize their own final score; because the total weight is fixed, this is equivalent to P1 maximizing P1score − P2score and P2 minimizing it.

Two weight assignments are used (item 1 through item 12 in order):
W1 = [4, 9, 2, 7, 5, 8, 6, 3, 10, 1, 12, 11]
W2 = [6, 1, 8, 3, 12, 2, 9, 5, 4, 11, 7, 12]

For W1, determine:
- `v1`: the final value of P1score − P2score under optimal play.
- `moves1`: the increasing list of all first moves by P1 (item numbers) for which, if P1 makes that move and both players then play optimally, the final value of P1score − P2score is `v1`.

For W2, determine `v2`, the same optimal final value, and `moves2`, the increasing list of all optimal first moves for P1 under W2.

Work this out by reasoning alone. Do not run code or use any tool.
Finish with one final line that holds a JSON object in exactly this form (the values here only show the format):
ANSWER: {"v1": 0, "moves1": [0], "v2": 0, "moves2": [0]}""",
    # The Twenty-Position Record
    "twenty": """Each of positions 1 through 20 contains either Y or N, and exactly ten positions contain Y. A record is valid if it satisfies all twelve rules:
R1. At least three of positions 1,4,9,13,18 contain Y.
R2. At most one of positions 2,5,10 contains Y.
R3. If position 3 contains Y, then position 8 contains N.
R4. The number of Y's among positions 6,11,15,20 is either 1 or 2.
R5. If position 7 contains Y, then exactly one of positions 12,16,19 contains Y.
R6. At most one of positions 4,12,17 contains Y.
R7. If position 9 contains Y and position 14 contains N, then position 2 contains Y.
R8. Exactly two of positions 5,8,13,18 contain Y.
R9. If positions 10 and 15 have the same letter, then positions 1 and 16 have the same letter.
R10. If position 6 contains N, then at least one of positions 11,17,20 contains Y.
R11. The number of Y's among positions 2,7,12,19 is not 2.
R12. If position 3 contains N, then at least one of positions 4,14,18 contains Y.

Determine:
- `count`: the number of valid records.
- `count_no7`: the number of records that satisfy exactly ten positions with Y and satisfy every rule above except that R7 is omitted.
- `lex`: the lexicographically smallest valid record, written as a 20-character string from position 1 to position 20, where N is considered smaller than Y; if there are no valid records, write the empty string.

Work this out by reasoning alone. Do not run code or use any tool.
Finish with one final line that holds a JSON object in exactly this form (the values here only show the format):
ANSWER: {"count": 0, "count_no7": 0, "lex": "x"}""",
    # Adjacent Consecutive Swaps
    "swaps": """Let G be the graph whose vertices are all 7! = 5040 permutations of (1,2,3,4,5,6,7), written as lists [p1,p2,...,p7]. Two vertices are adjacent if one is obtained from the other by swapping two adjacent entries whose values x and y satisfy |x − y| = 1. A move traverses one edge. The distance between two vertices in the same connected component is the minimum number of moves between them.

For the starting permutation S = [2,1,4,3,7,6,5], determine:
- `reach`: the number of vertices in the connected component containing S.
- `parts`: the total number of connected components of G.
- `far`: the maximum distance from S to any vertex in S's component.
- `far_min`: the lexicographically smallest vertex in S's component among those at distance exactly `far` from S, written as a list [d1,...,d7]; lists are compared at the first position where they differ.

Work this out by reasoning alone. Do not run code or use any tool.
Finish with one final line that holds a JSON object in exactly this form (the values here only show the format):
ANSWER: {"reach": 0, "parts": 0, "far": 0, "far_min": [0,0,0,0,0,0,0]}""",
    # The Nine-Bell Vigil
    "vigil": """Nine counters c1,...,c9 start, respectively, at [17, 4, 29, 12, 33, 8, 21, 1, 26]. Each counter always holds an integer from 0 to 36. Whenever a counter is assigned an expression below, the result is reduced modulo 37 to a number in 0 through 36. Within a day, every test and every right-hand side uses the counter values from the start of that day, so all assignments in the chosen clause are simultaneous.

On each day 1 through 360, clauses A through E are tested in order, and the first clause whose condition is true is applied. Exactly one clause is applied per day, and its named bell is rung once.

A. If c1 is even: ring bell 2; set
   c1 = (c1 + c4 + 5) mod 37, c5 = (2*c5 + c2) mod 37, c9 = (c9 + c1 + 1) mod 37.
B. Otherwise, if c3 ≥ c6: ring bell 4; set
   c3 = (c3 + c7 + 2) mod 37, c4 = (c4 + 2*c8 + 1) mod 37, c6 = (c6 + c2 + 3) mod 37.
C. Otherwise, if (c2 + c5 + c8) mod 3 = 1: ring bell 7; set
   c2 = (c2 + c8 + 4) mod 37, c5 = (c5 + c3 + c1) mod 37, c7 = (c7 + 2*c9) mod 37.
D. Otherwise, if c1 + c6 + c9 is odd: ring bell 1; set
   c1 = (2*c1 + c7 + 1) mod 37, c4 = (c4 + c5) mod 37, c8 = (c8 + c6 + c3) mod 37.
E. Otherwise: ring bell 9; set
   c1 = (c1 + c2 + 2) mod 37, c2 = (c2 + c3 + 5) mod 37, c9 = (c9 + c8 + 7) mod 37.

After day 360, determine:
- `final`: the list [c1,...,c9].
- `bell4`: the number of days on which bell 4 was rung.
- `c1_200`: the value of c1 after the update for day 200.

Work this out by reasoning alone. Do not run code or use any tool.
Finish with one final line that holds a JSON object in exactly this form (the values here only show the format):
ANSWER: {"final": [0], "bell4": 0, "c1_200": 0}""",
}


def draft() -> dict:
    """Minimax over the sets of items that are taken."""
    needs = {4: (1,), 5: (1, 2), 6: (3,), 7: (2, 3), 8: (4, 5), 9: (5, 6), 10: (7, 8), 11: (8, 9), 12: (9, 10)}
    fields = {}
    for n, weights in enumerate(((4, 9, 2, 7, 5, 8, 6, 3, 10, 1, 12, 11), (6, 1, 8, 3, 12, 2, 9, 5, 4, 11, 7, 12)), 1):
        @cache
        def lead(taken):
            """How far the player to move can get ahead from here."""
            return max((weights[i - 1] - lead(taken | {i}) for i in range(1, 13)
                        if i not in taken and taken.issuperset(needs.get(i, ()))), default=0)
        best = lead(frozenset())
        fields[f"v{n}"] = value(best)
        fields[f"moves{n}"] = chosen([i for i in (1, 2, 3) if weights[i - 1] - lead(frozenset({i})) == best])
    return fields


def twenty() -> dict:
    """All 184,756 records with ten Y."""
    valid, without7 = [], 0
    for places in combinations(range(1, 21), 10):
        yes = set(places)

        def n(*some):
            return len(yes.intersection(some))

        if (n(1, 4, 9, 13, 18) >= 3 and n(2, 5, 10) <= 1 and n(3, 8) < 2 and n(6, 11, 15, 20) in (1, 2)
                and (7 not in yes or n(12, 16, 19) == 1) and n(4, 12, 17) <= 1 and n(5, 8, 13, 18) == 2
                and ((10 in yes) != (15 in yes) or (1 in yes) == (16 in yes)) and n(6, 11, 17, 20)
                and n(2, 7, 12, 19) != 2 and n(3, 4, 14, 18)):
            without7 += 1
            if 9 not in yes or 14 in yes or 2 in yes:
                valid.append("".join("NY"[i in yes] for i in range(1, 21)))
    return {"count": value(len(valid)), "count_no7": value(without7), "lex": value(min(valid))}


def swaps() -> dict:
    """Breadth-first search from every permutation that no earlier search reached."""
    def around(p):
        for i in range(6):
            if abs(p[i] - p[i + 1]) == 1:
                yield p[:i] + (p[i + 1], p[i]) + p[i + 2:]

    def distances(start):
        far, line = {start: 0}, deque([start])
        while line:
            for q in around(p := line.popleft()):
                if q not in far:
                    far[q] = far[p] + 1
                    line.append(q)
        return far

    seen, parts = set(), 0
    for p in permutations(range(1, 8)):
        if p not in seen:
            seen.update(distances(p))
            parts += 1
    mine = distances((2, 1, 4, 3, 7, 6, 5))
    far = max(mine.values())
    return {"reach": value(len(mine)), "parts": value(parts), "far": value(far),
            "far_min": value(list(min(p for p, d in mine.items() if d == far)))}


def vigil() -> dict:
    """Day by day."""
    c1, c2, c3, c4, c5, c6, c7, c8, c9 = 17, 4, 29, 12, 33, 8, 21, 1, 26
    bell4 = 0
    for day in range(1, 361):
        if c1 % 2 == 0:
            c1, c5, c9 = c1 + c4 + 5, 2 * c5 + c2, c9 + c1 + 1
        elif c3 >= c6:
            bell4 += 1
            c3, c4, c6 = c3 + c7 + 2, c4 + 2 * c8 + 1, c6 + c2 + 3
        elif (c2 + c5 + c8) % 3 == 1:
            c2, c5, c7 = c2 + c8 + 4, c5 + c3 + c1, c7 + 2 * c9
        elif (c1 + c6 + c9) % 2:
            c1, c4, c8 = 2 * c1 + c7 + 1, c4 + c5, c8 + c6 + c3
        else:
            c1, c2, c9 = c1 + c2 + 2, c2 + c3 + 5, c9 + c8 + 7
        c1, c2, c3, c4, c5, c6, c7, c8, c9 = (c % 37 for c in (c1, c2, c3, c4, c5, c6, c7, c8, c9))
        if day == 200:
            early = c1
    return {"final": each([c1, c2, c3, c4, c5, c6, c7, c8, c9]), "bell4": value(bell4), "c1_200": value(early)}


def make(family: str) -> Item:
    return Item(TEXTS[family], {"draft": draft, "twenty": twenty, "swaps": swaps, "vigil": vigil}[family]())
