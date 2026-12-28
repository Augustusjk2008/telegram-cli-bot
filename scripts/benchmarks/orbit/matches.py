"""Counting Matches: how many strings a regular expression accepts, without listing them."""

from __future__ import annotations

import re
from itertools import product

from .item import Item, ending, rng, value

# Length of the counted strings.
LENGTHS = (8, 10)


def _piece(r, depth: int) -> str:
    kind = r.choices(("letter", "set", "group"), (4, 3, 6 if depth else 0))[0]
    if kind == "letter":
        text = r.choice("abc")
    elif kind == "set":
        text = r.choice(("[ab]", "[bc]", "[ac]"))
    else:
        text = "(" + "|".join(_chain(r, depth - 1, r.randint(1, 3)) for _ in range(r.randint(1, 2))) + ")"
        if "|" not in text and len(text) < 5:
            return _piece(r, depth)
    return text + r.choices(("", "*", "+", "?", "{2}"), (5, 3, 2, 3, 1))[0]


def _chain(r, depth: int, size: int) -> str:
    return "".join(_piece(r, depth) for _ in range(size))


def _states(accepted: set, limit: int) -> int:
    """How many different continuations the short beginnings have, which is the size of the smallest automaton."""
    tails = ["".join(t) for n in range(5) for t in product("abc", repeat=n)]
    return len({tuple(head + tail in accepted for tail in tails)
                for n in range(limit) for head in map("".join, product("abc", repeat=n))})


SHORT = ["".join(w) for n in range(9) for w in product("abc", repeat=n)]


def _language(pattern: str) -> set | None:
    """The accepted strings of up to 8 letters, or nothing if they make a dull question."""
    fits = re.compile(pattern).fullmatch
    # A quick look first: almost all or almost none is dull.
    if not 20 < sum(map(bool, map(fits, SHORT[-1::-13]))) < 260:
        return None
    accepted = {w for w in SHORT if fits(w)}
    return accepted if 7 <= _states(accepted, 5) <= 14 else None


def _pair(r):
    """P, Q, and the shortest strings that only Q accepts."""
    while True:
        p = _chain(r, 2, r.randint(3, 4))
        if not 12 <= len(p) <= 26 or p.count("(") < 2 or p.count("*") + p.count("+") < 2:
            continue
        first = _language(p)
        for _ in range(40 if first else 0):
            ban = "".join(r.sample("abc", 2)) + r.choice(("", "[ab]", "c?", "+")) + r.choice("abc")
            q = f"(?!.*{ban}){_chain(r, 2, 3)}"
            if not 12 <= len(q) <= 30 or q.count("(") < 3 or (second := _language(q)) is None:
                continue
            only = second - first
            size = min(map(len, only), default=0)
            shortest = sorted(w for w in only if len(w) == size)
            if size >= 3 and len(shortest) <= 6 and len(first & second) > len(second) // 10:
                return p, q, shortest


def make(seed: int) -> Item:
    r = rng("matches", seed)
    length = LENGTHS[seed]
    p, q, shortest = _pair(r)
    one, two = ({w for w in map("".join, product("abc", repeat=length)) if re.fullmatch(x, w)} for x in (p, q))
    both = one & two
    prompt = f"""These two regular expressions use the syntax of Python. A string matches only if the whole string fits, as with re.fullmatch. All strings consist of the letters a, b and c.

  P = {p}
  Q = {q}

1. p: how many strings of length {length} match P?
2. q: how many strings of length {length} match Q?
3. both: how many strings of length {length} match P and also Q?
4. shortest: give a string that matches Q but not P and is as short as possible. If there are several, any of them is accepted.

Every string counts once, no matter in how many ways it fits.""" + ending({"p": 0, "q": 0, "both": 0, "shortest": "abc"})
    return Item(prompt, {"p": value(len(one)), "q": value(len(two)), "both": value(len(both)), "shortest": value(*shortest)})
