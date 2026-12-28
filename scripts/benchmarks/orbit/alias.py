"""Shared Objects: a Python program in which several names mean the same list."""

from __future__ import annotations

from .item import Item, chosen, each, ending, rng, value

PROGRAMS = (
    ("""def push(v, box=[]):
    box.append(v)
    return box

def turn(v):
    v += [v[0]]
    v = v[1:]
    v.append({k0})
    return v

a = [{n0}, {n1}, {n2}]
b = a
c = a[:]
d = [a, c] * 2
b += [{n3}]
c = c + [{n4}]
d[1].append({n5})
a = turn(b)
e = push(a[0])
d[2][1] = e
f = push(len(d[0]))
b[2:4] = [f[-1], c]
d[3][0] = d[0][-1]
c.insert(1, push({n6})[0])
g = [x for x in d if x is not b]
g[0].pop()
d[1] = d[1] + g[1][:1]
h = e
e = e[::-1]
h[0] = {n7}""",
     ("a", "b", "c", "d", "e"), ("b", "d[0]", "d[1]", "d[2]", "d[3]", "g[0]", "g[1]", "h", "f", "e", "b[1]", "b[3]", "c")),
    ("""grid = [[{n0}] * 2] * 2 + [[{n1}, {n2}]]
rows = list(grid)
grid[0][1] = {n3}
grid[1] = grid[1] + [{n4}]
rows[1].append({n5})
for row in rows:
    row[0] += 1
rows[2:] = [grid[1], rows[2]]

jobs = []
for i in range(3):
    jobs.append(lambda k, j=i: rows[j][0] * k + len(rows[i]))
early = [job(2) for job in jobs]
i = 0
late = [job(1) for job in jobs]

def make(seen):
    def step(v, log=[]):
        log.append(v)
        seen.append(v + seen[-1])
        return seen if v % 2 else log
    return step

s, t = make(rows[2]), make(rows[2][:])
p = s({odd})
q = t({even})
u = s({even2})
w = t({odd2})
rows[3] += u
u.append(len(p))""",
     ("grid", "rows", "early", "late", "q", "u", "w"),
     ("grid[0]", "grid[1]", "grid[2]", "rows[0]", "rows[1]", "rows[2]", "rows[3]", "p", "q", "u", "w")),
    ("""class Box:
    seen = []

    def __init__(self, items, seen=None):
        self.items = items
        if seen is not None:
            self.seen = seen

    def put(self, v):
        self.items += [v]
        self.seen.append(len(self.items))
        return self

    def twin(self):
        return Box(self.items[:], self.seen)

def feed(source, out):
    for v in source:
        if v % 2:
            out.append(v)
        yield v + len(out)

base = [{n0}, {n1}, {n2}]
p = Box(base)
q = Box(base + [])
r = p.twin().put({n3})
q.put({n4}).put({n5})
p.items = p.items + [{n6}]
p.put({n7})
odd = []
flow = feed(base, odd)
first = next(flow)
base.append({k0})
base[1:2] = []
later = list(flow)
q.seen = q.seen + [first]
q.put(later[0])
r.seen.append(0)
steps = iter(q.items)
sums = [x + y for x, y in zip(steps, steps)]
parts = sorted((r.items, p.items, base), key=len)
parts[0].append(parts[-1][0])
marks = [x.seen for x in (p, q, r)]
marks[0] = marks[0][::2]
marks[2] += marks[0][:2]
pair = [parts[1]] * 2
pair[0] = pair[0] + [len(sums)]
pair[1] += pair[0][:1]
box = r.twin()
box.items = pair[1]
box.put(len(odd)).seen = marks[1]
q.items[:2] = [r.items.pop(), base.pop(0)]
last = [q.items, box.seen[:]]""",
     ("base", "odd", "later", "sums", "parts", "marks", "pair", "last"),
     ("p.items", "q.items", "r.items", "box.items", "base", "parts[0]", "parts[1]", "parts[2]", "pair[0]", "pair[1]",
      "p.seen", "q.seen", "r.seen", "box.seen", "Box.seen", "marks[0]", "marks[1]", "marks[2]", "last[0]", "last[1]")),
)


def run(code: str) -> dict:
    """Only our own programs are ever run."""
    scope: dict = {}
    exec(code, scope)  # noqa: S102
    return scope


def make(seed: int) -> Item:
    r = rng("alias", seed)
    text, asked, places = PROGRAMS[seed % len(PROGRAMS)]
    while True:
        digits = r.sample(range(2, 10), 8)
        code = text.format(**{f"n{i}": v for i, v in enumerate(digits)}, k0=r.randint(10, 19), odd=r.choice([3, 5, 7]),
                           even=r.choice([4, 6]), even2=r.choice([2, 8]), odd2=r.choice([9, 11]))
        scope = run(code)
        pairs = [(one, other) for i, one in enumerate(places) for other in places[i + 1:]]
        same = [p for p in pairs if eval(p[0], scope) is eval(p[1], scope)]  # noqa: S307
        differ = [p for p in pairs if p not in same]
        if len(same) >= 3 and len(differ) >= 5:
            break
    size = min(len(same), 4)
    pairs = r.sample(same, size) + r.sample(differ, 8 - size)
    r.shuffle(pairs)
    prompt = f"""This Python 3 program runs from top to bottom without an error:

{code}

1. {', '.join(asked)}: give the value of each of these variables at the end. Write lists as JSON lists, also inside other lists.
2. same: for which of these pairs does "left is right" hold at the end, so that both sides are the very same object?

""" + "\n".join(f"P{i}: {one} is {other}" for i, (one, other) in enumerate(pairs, 1)) + ending(
        {**{name: [1, [2, 3]] for name in asked}, "same": ["P1", "P2"]})
    return Item(prompt, {
        **{name: value(scope[name]) for name in asked},
        "same": chosen([f"P{i}" for i, pair in enumerate(pairs, 1) if pair in same]),
    })
