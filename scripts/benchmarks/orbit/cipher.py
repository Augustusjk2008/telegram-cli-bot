"""Backwards: find a lost constant from one example, then undo the program."""

from __future__ import annotations

from .item import Item, ending, rng, value

LINES = ("a = (a + {k} * b) % 256", "d = rot(d ^ a, {s})", "c = (c + d) % 256", "b = rot(b ^ c, {t})")


def rot(x, s):
    return (x << s | x >> 8 - s) & 255


def run(state, keys, s, t):
    a, b, c, d = state
    for k in keys:
        a = (a + k * b) % 256
        d = rot(d ^ a, s)
        c = (c + d) % 256
        b = rot(b ^ c, t)
    return [a, b, c, d]


def make(seed: int) -> Item:
    r = rng("cipher", seed)
    rounds, lost = 6, r.choice((2, 3))
    while True:
        s, t = r.sample((2, 3, 5, 6), 2)
        keys = [r.randrange(3, 256, 2) for _ in range(rounds)]
        shown, secret = ([r.randrange(256) for _ in range(4)] for _ in range(2))
        image = run(shown, keys, s, t)
        fitting = [k for k in range(256) if run(shown, [*keys[:lost], k, *keys[lost + 1:]], s, t) == image]
        if fitting == [keys[lost]]:
            break
    table = ", ".join("?" if i == lost else str(k) for i, k in enumerate(keys))
    body = "\n".join(f"        {line}" for line in LINES).format(k="k", s=s, t=t)
    prompt = f"""This Python program mixes four numbers from 0 to 255.

def rot(x, s):
    return (x << s | x >> 8 - s) & 255

KEYS = [{table}]

def mix(a, b, c, d):
    for k in KEYS:
{body}
    return [a, b, c, d]

The entry of KEYS that is shown as ? is a whole number from 0 to 255 and cannot be read any more. It is known that

  mix({', '.join(map(str, shown))}) returned {image}

1. key: what is the missing entry of KEYS?
2. input: which numbers [a, b, c, d] have to be passed to mix so that it returns {run(secret, keys, s, t)}?""" + ending(
        {"key": 0, "input": [0, 0, 0, 0]})
    return Item(prompt, {"key": value(keys[lost]), "input": value(secret)})
