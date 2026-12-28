"""Too Slow to Run: what a loop returns when nobody can wait for it."""

from __future__ import annotations

from math import gcd, isqrt

from .item import Item, ending, rng, value


def strip(n, p, step):
    """How often p divides the numbers 1, 1 + step, ... up to n, all together."""
    total = 0
    for i in range(1, n + 1, step):
        while i % p == 0:
            i //= p
            total += 1
    return total


def lamps(n, skip):
    lit = [0] * (n + 1)
    for i in range(1, n + 1):
        if i % skip:
            for j in range(i, n + 1, i):
                lit[j] ^= 1
    return sum(lit)


def digits(n, m, rest, banned):
    return sum(sum(map(int, str(i))) % m == rest and banned not in str(i) for i in range(n))


def pairs(n, m, rest):
    count = [0] * m
    for i in range(1, n + 1):
        count[i * i % m] += 1
    ordered = sum(count[a] * count[(rest - a) % m] for a in range(m))
    same = sum(2 * i * i % m == rest for i in range(1, n + 1))
    return (ordered - same) // 2


def coprime(n, odd):
    return sum(gcd(a, b) == 1 and (a + b) % 2 == odd for a in range(1, n + 1) for b in range(1, a))


def walk(n, a, c, m, start):
    """n steps at once: x -> a * x + c, squared again and again."""
    f, x = (a, c), start
    while n:
        if n & 1:
            x = (f[0] * x + f[1]) % m
        f = f[0] * f[0] % m, (f[0] * f[1] + f[1]) % m
        n >>= 1
    return x


def make(seed: int) -> Item:
    r = rng("steps", seed)
    if seed == 0:
        p, step, n = r.choice((3, 7)), 4, r.randint(2_000_000, 4_000_000)
        m, rest, n2 = r.choice((20, 24)), r.randint(1, 11), r.randint(300_000, 900_000)
        while pairs(200, m, rest) in (0, 200 * 199 // 2):
            rest += 1
        n3 = r.randint(48, 58)
        code = f"""from math import gcd

def f(n):
    total = 0
    for i in range(1, n + 1, {step}):
        while i % {p} == 0:
            i //= {p}
            total += 1
    return total

def g(n):
    total = 0
    for i in range(1, n + 1):
        for j in range(1, i):
            if (i * i + j * j) % {m} == {rest}:
                total += 1
    return total

def h(n):
    total = 0
    for a in range(1, n + 1):
        for b in range(1, a):
            if gcd(a, b) == 1 and (a + b) % 2 == 1:
                total += 1
    return total"""
        calls = {"f": (n, strip(n, p, step)), "g": (n2, pairs(n2, m, rest)), "h": (n3, coprime(n3, 1))}
    else:
        skip, n = r.choice((2, 3)), r.randint(200_000, 400_000)
        m, rest, banned, n2 = 7, r.randint(1, 6), str(r.randint(1, 9)) + str(r.randint(1, 9)), 100_000 * r.randint(4, 9)
        a, c, start = r.choice((7, 13, 17, 23)), r.choice((3, 9, 11)), r.randint(2, 40)
        m3, n3 = r.choice((1009, 2003, 3001)), r.randint(10 ** 14, 10 ** 15)
        code = f"""def f(n):
    lamps = [0] * (n + 1)
    for i in range(1, n + 1):
        if i % {skip} != 0:
            for j in range(i, n + 1, i):
                lamps[j] = 1 - lamps[j]
    return sum(lamps)

def g(n):
    total = 0
    for i in range(n):
        s = str(i)
        if sum(map(int, s)) % {m} == {rest} and "{banned}" not in s:
            total += 1
    return total

def h(n):
    x = {start}
    for _ in range(n):
        x = ({a} * x + {c}) % {m3}
    return x"""
        calls = {"f": (n, lamps(n, skip)), "g": (n2, digits(n2, m, rest, banned)), "h": (n3, walk(n3, a, c, m3, start))}
        assert calls["f"][1] != isqrt(n)
    prompt = f"""These are three Python functions.

{code}

What do these calls return?

""" + "\n".join(f"  {name}({n})" for name, (n, _) in calls.items()) + ending(dict.fromkeys(calls, 0))
    return Item(prompt, {name: value(result) for name, (_, result) in calls.items()})
