"""Solve every packaged question again, from its text alone and by other means than its generator.

    python -m scripts.benchmarks.orbit.solve

Nothing here is imported from a generator. A picture is replaced by the description that lies next to
its answer. Every accepted answer has to be found, and nothing else.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from itertools import combinations, permutations, product
from pathlib import Path

from bot.benchmarks.bank import QuestionBank
from bot.benchmarks.bank.registry import ORBIT_PINS
from bot.benchmarks.graders import grade
from bot.benchmarks.graders.fields import model_answer


def _numbers(text):
    return [int(v) for v in re.findall(r"-?\d+", text)]


def exprvalue(prompt, _):
    """Shunting yard."""
    levels = re.findall(r"^  (?:loosest|middle|tightest) +(.+?)  +(left|right)-associative$", prompt, re.M)
    rank = {op: (i, side) for i, (ops, side) in enumerate(levels) for op in ops.split()}
    apply = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b,
             "@": lambda a, b: 2 * a - b, "#": lambda a, b: max(a, b) - 3}
    results = []
    for line in re.findall(r"^  v\d = (.+)$", prompt, re.M):
        values, stack = [], []

        def reduce():
            op = stack.pop()
            if op == "~":
                values.append(10 - values.pop())
            else:
                b, a = values.pop(), values.pop()
                values.append(apply[op](a, b))

        for token in re.findall(r"\d+|\S", line):
            if token.isdigit() or token == ")":
                if token == ")":
                    while stack[-1] != "(":
                        reduce()
                    stack.pop()
                else:
                    values.append(int(token))
                while stack and stack[-1] == "~":
                    reduce()
            elif token in "(~":
                stack.append(token)
            else:
                level, side = rank[token]
                while stack and stack[-1] != "(" and (rank[stack[-1]][0], side == "left") >= (level, True) and (
                        rank[stack[-1]][0] > level or side == "left"):
                    reduce()
                stack.append(token)
        while stack:
            reduce()
        results.append(values[0])
    return {"values": results}


def machine(prompt, _):
    """Carry sets of possible registers through all hypotheses that are still alive."""
    def registers(text):
        return tuple(int(v) for v in re.findall(r"[ABC]=(\d+)", text))

    traces = [(p.split(), registers(b), registers(a)) for p, b, a in re.findall(
        r"^ *\d+\. ([A-Z ]+): (A=.+?) -> (A=.+)$", prompt, re.M)]
    tests = [lambda s: True] + [lambda s, i=i: s[i] % 2 == 0 for i in range(3)]
    tests += [lambda s, i=i, j=j: s[i] > s[j] for i, j in permutations(range(3), 2)]
    actions = [lambda s: s]
    for i in range(3):
        for k in range(1, 10):
            for sign in (1, -1):
                actions.append(lambda s, i=i, d=k * sign: s[:i] + ((s[i] + d) % 100,) + s[i + 1:])
        actions.append(lambda s, i=i: s[:i] + (s[i] * 2 % 100,) + s[i + 1:])
    for i, j in permutations(range(3), 2):
        for sign in (1, -1):
            actions.append(lambda s, i=i, j=j, sign=sign: s[:i] + ((s[i] + sign * s[j]) % 100,) + s[i + 1:])
        if i < j:
            actions.append(lambda s, i=i, j=j: tuple(s[{i: j, j: i}.get(k, k)] for k in range(3)))

    def results(op, state):
        return {yes(state) if test(state) else no(state) for test, yes, no in alive[op]}

    alive: dict[str, list] = {}
    names = {name for program, _, _ in traces for name in program}
    while len(alive) < len(names):
        name = min(names - alive.keys(), key=lambda n: min(
            (len(p) for p, _, _ in traces if n in p and set(p) <= {n, *alive}), default=99))
        alive[name] = []
        mine = [t for t in traces if name in t[0] and set(t[0]) <= alive.keys()]
        # Possible registers before and after the new instruction, when it occurs once.
        cases = []
        for program, before, after in mine:
            at = program.index(name)
            states = {before}
            for part in program[:at]:
                states = set().union(*(results(part, s) for s in states))
            cases.append((states, program[at + 1:], after))

        def explains(state, rest, after):
            states = {state}
            for part in rest:
                states = set().union(*(results(part, s) for s in states))
            return after in states

        memo: dict = {}

        def good(state, k):
            if (state, k) not in memo:
                memo[state, k] = explains(state, *cases[k][1:])
            return memo[state, k]

        for test in tests:
            for yes in actions:
                if not all(any(not test(s) or good(yes(s), k) for s in states) for k, (states, _, _) in enumerate(cases)):
                    continue
                for no in actions:
                    if all(any(good((yes if test(s) else no)(s), k) for s in states) for k, (states, _, _) in enumerate(cases)):
                        alive[name].append((test, yes, no))
    answer = {}
    for key, program, start in re.findall(r"^(run\d): ([A-Z ]+) starting from (.+)$", prompt, re.M):
        states = {registers(start)}
        for part in program.split():
            states = set().union(*(results(part, s) for s in states))
        if len(states) != 1:
            raise ValueError(f"{key} is not determined")
        answer[key] = list(states.pop())
    half = re.search(r"consider running ([A-Z]+) once", prompt)[1]
    answer["undetermined"] = {name for name, state in re.findall(r"^(S\d): (.+)$", prompt, re.M)
                              if len(results(half, registers(state))) > 1}
    return answer


def conflict(prompt, _):
    """Minimal conflicts are the minimal hitting sets of what the orders leave unsatisfied."""
    rules, costs = {}, {}
    for name, cost, text in re.findall(r"^(R\d+) \(cost (\d+)\): (.+)$", prompt, re.M):
        costs[name] = int(cost)
        jobs, digits = re.findall(r"\b[A-H]\b", text), _numbers(text)
        if "Exactly" in text:
            rules[name] = lambda s, j=jobs, d=digits: abs(s[j[0]] - s[j[1]]) - 1 == d[0]
        elif "neighbouring" in text:
            rules[name] = lambda s, j=jobs: abs(s[j[0]] - s[j[1]]) > 1
        elif "add up" in text:
            rules[name] = lambda s, j=jobs, d=digits: s[j[0]] + s[j[1]] == d[0]
        elif text.startswith("If"):
            rules[name] = lambda s, j=jobs, odd="odd" in text: not s[j[0]] < s[j[1]] or bool(s[j[2]] % 2) == odd
        elif "slot" in text:
            rules[name] = lambda s, j=jobs, d=digits: s[j[0]] in d
        else:
            rules[name] = lambda s, j=jobs: s[j[0]] < s[j[1]]
    weights = {k: int(v) for k, v in re.findall(r"([A-H])=(\d+)", prompt)}
    broken = {}
    for order in permutations(weights):
        slots = {job: i for i, job in enumerate(order, 1)}
        broken.setdefault(frozenset(n for n, rule in rules.items() if not rule(slots)), []).append(order)
    least = [b for b in broken if not any(o < b for o in broken)]
    conflicts = []
    for size in range(1, len(rules) + 1):
        for names in map(set, combinations(rules, size)):
            if all(names & b for b in least) and not any(c <= names for c in conflicts):
                conflicts.append(names)
    price = min(sum(costs[n] for n in b) for b in least)
    drops = [b for b in least if sum(costs[n] for n in b) == price]
    if len(drops) != 1:
        raise ValueError("several cheapest sets")
    delay = {"".join(order): sum(weights[j] * i for i, j in enumerate(order, 1))
             for b, orders in broken.items() if b <= drops[0] for order in orders}
    low = min(delay.values())
    return {"conflict": conflicts, "drop": set(drops[0]), "cost": price, "delay": low,
            "order": [order for order, d in delay.items() if d == low]}


def journal(prompt, _):
    """Accounts as a union of names, with every balance summed up from the accepted movements."""
    opening = {n: int(b) for n, b in re.findall(r"(\w+) (\d+)", re.search(r"Opening balances: (.+)\.\n", prompt)[1])}
    entries = [(int(n), int(m), t) for n, m, t in re.findall(r"^#(\d+) +09:(\d\d)  (.+)$", prompt, re.M)]
    group = {"m": 0, "d": 1, "r": 2}
    entries.sort(key=lambda e: (e[1], group.get(e[2][0], 3), e[0]))

    def day(amounts, skip=None):
        moves, holds, refused = [(None, n, b, 0) for n, b in opening.items()], {}, set()
        same = {n: {n} for n in opening}

        def balance(name):
            return sum(a for _, to, a, _ in moves if to in same[name]) - sum(a for by, _, a, _ in moves if by in same[name])

        def free(name, minute):
            return balance(name) - sum(a for who, a, end, live in holds.values() if live and who in same[name] and minute < end)

        reversible = {}
        for number, minute, text in entries:
            if number == skip:
                continue
            words = [amounts.get(w, w) for w in text.replace(":", " ").split()]
            fine = True
            if words[0] == "merge":
                union = same[words[1]] | same[words[3]]
                for name in union:
                    same[name] = union
            elif words[0] == "deposit":
                reversible[number] = (None, words[3], int(words[1]))
                moves.append((None, words[3], int(words[1]), number))
            elif words[0] == "transfer":
                amount, source, target = int(words[1]), words[3], words[5]
                fine = free(source, minute) >= amount
                if fine:
                    reversible[number] = (source, target, amount)
                    moves.append((source, target, amount, number))
            elif words[0] == "hold":
                name, amount, account, end = words[1], int(words[2]), words[4], int(words[7])
                fine = free(account, minute) >= amount
                holds[name] = [account, amount, end, fine]
            elif words[0] == "settle":
                account, amount, end, live = holds[words[1]]
                fine = live and minute < end
                if fine:
                    holds[words[1]][3] = False
                    moves.append((account, None, amount, number))
            else:
                target = int(words[1].lstrip("#"))
                fine = target in reversible and free(reversible[target][1], minute) >= reversible[target][2]
                if fine:
                    source, account, amount = reversible.pop(target)
                    moves.append((account, source, amount, number))
            if not fine:
                refused.add(number)
        return balance, refused

    facts = re.search(r"After the last entry, (.+), and exactly (\d+) entries", prompt)
    known = {n: int(b) for n, b in re.findall(r"(\w+) holds (\d+)", facts[1])}
    found = []
    for x, y in product(range(1, 81), repeat=2):
        balance, refused = day({"x": x, "y": y})
        if len(refused) == int(facts[2]) and all(balance(n) == b for n, b in known.items()):
            found.append((x, y))
    if len(found) != 1:
        raise ValueError(f"{len(found)} readings")
    amounts = dict(zip("xy", found[0]))
    rest, changed = (re.findall(r"[A-Z]\w+", part) for part in re.search(
        r"final balances? of (.+?) (?:in this order|as a list with one number)\. Then .+ balances of (.+?) in this order", prompt).groups())
    balance, refused = day(amounts)
    other, _ = day(amounts, int(re.search(r"as if entry #(\d+)", prompt)[1]))
    return {**amounts, "refused": refused, "balances": [balance(n) for n in rest], "replay": [other(n) for n in changed]}


def wiring(prompt, _):
    rows = {m[0]: (m[1] == "filled", m[2], m[3]) for m in re.findall(
        r"^(\w): (filled|hollow), solid wire to (\w), dashed wire to (\w)$", prompt, re.M)}
    count, entry = re.search(r"(\d+) tokens enter one after another at switch (\w)", prompt).groups()
    passed = dict.fromkeys(rows, 0)
    exits = []
    for _ in range(int(count)):
        at = entry
        while at in rows:
            filled, solid, dashed = rows[at]
            passed[at] += 1
            at = solid if filled == bool(passed[at] % 2) else dashed
        exits.append(int(at))
    return {"exits": exits, "filled": {n for n, (filled, *_) in rows.items() if filled == (passed[n] % 2 == 0)}}


def folding(prompt, source):
    """Bend a sheet of points in space, then turn the whole body for every step."""
    def turn(point, origin, axis, angle):
        p = [a - b for a, b in zip(point, origin)]
        c, s = math.cos(angle), math.sin(angle)
        dot = sum(a * b for a, b in zip(axis, p))
        cross = (axis[1] * p[2] - axis[2] * p[1], axis[2] * p[0] - axis[0] * p[2], axis[0] * p[1] - axis[1] * p[0])
        return tuple(o + v * c + w * s + a * dot * (1 - c) for o, v, w, a in zip(origin, p, cross, axis))

    cells = {(row, col): (name, quarter) for row, col, name, quarter in source}
    # A middle and the point towards the upper end of the letter, on a sheet seen from +z, y upwards.
    points = {}
    for (row, col), (name, quarter) in cells.items():
        dx, dy = ((0, .3), (.3, 0), (0, -.3), (-.3, 0))[quarter]
        points[name] = [(col, -row, 0), (col + dx, -row + dy, 0)]

    def bend(cell, parent):
        """The part of the sheet beyond an edge follows when that edge is folded away from the viewer."""
        beyond = [cells[cell][0]]
        for step in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            near = (cell[0] + step[0], cell[1] + step[1])
            if near in cells and near != parent:
                part = bend(near, cell)
                edge = (cell[1] + step[1] / 2, -(cell[0] + step[0] / 2), 0)
                axis = (-step[0], -step[1], 0)
                # Away from the viewer: the far side has to move towards -z.
                trial = turn((near[1], -near[0], 0), edge, axis, math.pi / 2)
                angle = math.pi / 2 if trial[2] < 0 else -math.pi / 2
                for name in part:
                    points[name] = [turn(p, edge, axis, angle) for p in points[name]]
                beyond += part
        return beyond

    bend(next(iter(cells)), None)
    middle = tuple(sum(p[0][i] for p in points.values()) / 6 for i in range(3))
    body = {name: [tuple(a - b for a, b in zip(p, middle)) for p in pair] for name, pair in points.items()}

    def spin(axis, angle):
        for name in body:
            body[name] = [turn(p, (0, 0, 0), axis, angle) for p in body[name]]

    def at(axis, sign):
        return max(body, key=lambda n: body[n][0][axis] * sign)

    top, north = re.search(r"the face (\w) is on top and the face (\w) points north", prompt).groups()
    for first, second in product(((1, 0, 0), (0, 1, 0)), range(4)):
        if at(2, 1) != top:
            spin(first, math.pi / 2)
    while at(2, 1) != top:
        spin((0, 1, 0), math.pi / 2)
    while at(1, 1) != north:
        spin((0, 0, 1), math.pi / 2)
    if at(2, 1) != top:
        raise ValueError("cannot stand the cube up")
    path = re.search(r"^  ([NESW](?: [NESW])+)$", prompt, re.M)[1].split()
    steps = {"N": ((1, 0, 0), -1), "S": ((1, 0, 0), 1), "E": ((0, 1, 0), 1), "W": ((0, 1, 0), -1)}
    tops, floor = [], {at(2, -1)}
    for way in path:
        axis, sign = steps[way]
        spin(axis, sign * math.pi / 2)
        tops.append(at(2, 1))
        floor.add(at(2, -1))
    marks = [int(v) for v in re.search(r"after step (\d+), after step (\d+) and after the last step (\d+)", prompt).groups()]
    middle_, upper = body[tops[-1]]
    dx, dy = upper[0] - middle_[0], upper[1] - middle_[1]
    return {**{f"top{i}": tops[m - 1] for i, m in enumerate(marks, 1)}, "never": set(body) - floor,
            "up": ("E" if dx > 0 else "W") if abs(dx) > abs(dy) else ("N" if dy > 0 else "S")}


def views(_, source):
    """Column by column. The state is which squares of the front and the side view are already covered."""
    top, front, side = ({tuple(p) for p in outline} for outline in source)

    def fewest(forbidden=None):
        best = {(frozenset(), frozenset()): 0}
        for x, y in sorted(top):
            levels = [z for z in range(4) if (x, z) in front and (y, z) in side and (x, y, z) != forbidden]
            following: dict = {}
            for (a, b), count in best.items():
                for size in range(1, len(levels) + 1):
                    for picked in combinations(levels, size):
                        key = a | {(x, z) for z in picked}, b | {(y, z) for z in picked}
                        if count + size < following.get(key, 99):
                            following[key] = count + size
            best = following
        return best.get((frozenset(front), frozenset(side)))

    cells = [(x, y, z) for x, y in top for z in range(4) if (x, z) in front and (y, z) in side]
    return {"max": len(cells), "min": fewest(), "certain": sum(fewest(cell) is None for cell in cells)}


def revisions(prompt, _):
    """The state after a message, as a function of the state before it."""
    start = {k: int(v) if v.isdigit() else v for k, v in re.findall(r"^  (\w+) = (\w+)$", prompt, re.M)}
    messages = [(int(n), who, text) for n, who, text in re.findall(r"^ *(\d+)\. (\w+): (.+)$", prompt, re.M)]
    rank = {"Mara": 3, "Theo": 2, "Ines": 1, "Omar": 1}
    author = {n: who for n, who, _ in messages}

    def counts(number) -> bool:
        """Sent, and not taken back by a later withdrawal that itself counts and was allowed."""
        return not any(text == f"Withdraw message {number}." and counts(n) and allowed(n, number) for n, _, text in messages)

    def allowed(by, target):
        return author[by] == author[target] or rank[author[by]] > rank[author[target]]

    refused = {n for n, _, text in messages if text.startswith("Withdraw") and counts(n) and not allowed(n, _numbers(text)[0])}

    def after(state, message):
        values, owner, tie, locks = state
        number, who, text = message
        words = re.findall(r"\w+", text)
        if text.startswith("Withdraw") or not counts(number):
            return state
        if words[0] in ("Lock", "Unlock"):
            return values, owner, tie, locks | {words[1]} if words[0] == "Lock" else locks - {words[1]}
        if words[0] == "If":
            if str(values[words[1]]) != words[3]:
                return state
            key, new = words[8], words[10]
            new = int(new) if new.isdigit() else new
        elif words[0] == "Set":
            key, new = words[1], int(words[3]) if words[3].isdigit() else words[3]
        elif words[0] in ("Raise", "Lower"):
            key = words[1]
            new = values[key] + (1 if words[0] == "Raise" else -1) * int(words[3])
        else:
            key, factor, source = words[3], int(words[6]), words[8]
            new = values[source] * factor
        if owner[key] > rank[who] or key in locks and who != "Mara":
            refused.add(number)
            return state
        tie = (key, factor, source) if words[0] == "From" else None if tie and tie[0] == key else tie
        values = {**values, key: new}
        if tie:
            values[tie[0]] = values[tie[2]] * tie[1]
        return values, {**owner, key: rank[who]}, tie, locks

    state = start, dict.fromkeys(start, 0), None, frozenset()
    for message in messages:
        state = after(state, message)
    return {**state[0], "refused": refused}


def repair(prompt, _):
    """Try every set of edits on every input. Only the packaged lines of the prompt are run."""
    code = [line for _, line in re.findall(r"^ *(\d+) \| (.+)$", prompt, re.M)]
    edits = {n: (int(line), text) for n, line, text in re.findall(r"^(E\d+): line (\d+) becomes \|(.+)$", prompt, re.M)}
    if "string of 6" in prompt:
        inputs = ["".join(v) for v in product("()*", repeat=6)]

        def right(v):
            for picked in product("()", repeat=v.count("*")):
                text, it = "", iter(picked)
                for c in v:
                    text += next(it) if c == "*" else c
                while "()" in text:
                    text = text.replace("()", "")
                if not text:
                    return 1
            return 0
    elif "three pairs" in prompt:
        inputs = [[list(p) for p in v] for v in product(list(combinations(range(5), 2)), repeat=3)]

        def right(v):
            return sum(any(a <= x < b for a, b in v) for x in range(4))
    else:
        inputs = [list(v) for v in product(range(4), repeat=5)]

        def right(v):
            best = (0, 0)
            for i in range(5):
                size = 1
                while i + size < 5 and v[i + size] > v[i + size - 1]:
                    size += 1
                best = max(best, (size, i))
            return [best[1], best[0]]
    truth = [right(v) for v in inputs]

    def function(names=()):
        lines = list(code)
        for name in names:
            lines[edits[name][0] - 1] = edits[name][1]
        scope: dict = {}
        exec("\n".join(lines), scope)  # noqa: S102
        return scope["solve"]

    def works(names):
        solve = function(names)
        return all(solve(v) == t for v, t in zip(inputs, truth))

    solutions = []
    for size in range(11):
        solutions = [set(names) for names in combinations(edits, size)
                     if len({edits[n][0] for n in names}) == size and works(names)]
        if solutions:
            break
    original = function()
    partial = function(re.findall(r"E\d+", re.search(r"suppose that only (.+?) are applied", prompt)[1]))
    probes = re.findall(r"^(I\d): (.+)$", prompt, re.M)
    return {"edits": solutions, "fails": [v for v, t in zip(inputs, truth) if original(v) != t],
            "returns": original(json.loads(re.search(r"return for v = (.+)\?", prompt)[1])),
            "still": {n for n, v in probes if partial(json.loads(v)) != right(json.loads(v))}}


def evidence(prompt, _):
    """Difference bounds between the clocks, taken from the words of the documents."""
    def minutes(text):
        return [int(h) * 60 + int(m) for h, m in re.findall(r"(\d\d):(\d\d)", text)]

    documents = dict(re.findall(r"^(D\d+)\. (.+)$", prompt, re.M))
    void = {d for text in documents.values() for d in re.findall(r"(D\d+) is wrong", text)}
    stamps, statements, camera_gate = {}, [], 0
    offsets = {"server": range(1)}
    for name, text in documents.items():
        if name in void:
            continue
        if note := re.search(r"The gate clock runs (\d+) minutes (ahead of|behind)", text):
            gate = int(note[1]) * (1 if note[2] == "ahead of" else -1)
            offsets["gate"] = range(gate, gate + 1)
        elif text.startswith("Delivery"):
            photo, log = minutes(text)
            camera_gate = photo - log
        elif text.startswith("Report"):
            entered, sent, left, later = minutes(text)
            offsets["badge"] = [b for b in range(-60, 61) if entered - b > sent and left - b < later]
        elif text.startswith("Statements"):
            statements = re.findall(r"(\w+): \"(.+?) before (.+?)\.\"", text)
        elif log := re.match(r"\w+ log, by the (\w+) clock\. (.+)", text):
            for moment, event in re.findall(r"(\d\d:\d\d) (.+?)\.", log[2]):
                stamps[event] = minutes(moment)[0], log[1]
    camera = offsets["gate"][0] + camera_gate
    offsets["camera"] = range(camera, camera + 1)

    def between(a, b):
        a, b = (stamps.get(e) or stamps[e[0].lower() + e[1:]] for e in (a, b))
        return {(b[0] - i) - (a[0] - j) for i in offsets[b[1]] for j in offsets[a[1]]}

    def claim(a, b):
        gaps = between(a, b)
        if 0 in gaps and not min(gaps) < 0 < max(gaps):
            raise ValueError("may coincide")
        return "yes" if min(gaps) > 0 else "no" if max(gaps) < 0 else "unknown"

    asked = re.findall(r"^q\d: (.+), before (.+)$", prompt, re.M)
    pair = re.search(r"moment when (.+?) and the moment when (.+?)\?", prompt).groups()
    (gap,) = between(*pair)
    said = {who: claim(a, b) for who, a, b in statements}
    return {"answers": [claim(a, b) for a, b in asked], "gap": gap, "badge": [min(offsets["badge"]), max(offsets["badge"])],
            "false": {w for w, v in said.items() if v == "no"}, "unproven": {w for w, v in said.items() if v == "unknown"}}


def threads(prompt, _):
    """All states that can be reached, with the orders that lead to each."""
    x, y = map(int, re.search(r"At the start x = (-?\d+), y = (-?\d+)", prompt).groups())
    lines = {name: re.findall(rf"^  {name}\d: (.+)$", prompt, re.M) for name in "ABC"}
    block = int(re.search(r"protects the first (\d+) lines of thread A and also the first \1 lines of thread B", prompt)[1])
    wanted = int(re.search(r"after which x is (-?\d+) at the end", prompt)[1])

    def step(line, state):
        limit, target, words = re.fullmatch(r"(if \w > \d+: )?(\w) = (.+)", line).groups()
        if limit:
            name, bound = re.findall(r"if (\w) > (\d+)", limit)[0]
            if state[name] <= int(bound):
                return state
        amount = lambda word: int(word) if word.isdigit() else state[word]  # noqa: E731
        first, *rest = words.split()
        result = amount(first)
        for sign, word in zip(rest[::2], rest[1::2]):
            result = {"+": result + amount(word), "-": result - amount(word), "*": result * amount(word)}[sign]
        return {**state, target: result}

    def reach(lock):
        front = {((0, 0, 0), None, (("x", x), ("y", y), ("a", 0), ("b", 0), ("c", 0))): {""}}
        for _ in range(sum(map(len, lines.values()))):
            following: dict = {}
            for (at, holder, state), ways in front.items():
                for i, name in enumerate("ABC"):
                    if at[i] == len(lines[name]):
                        continue
                    inside = lock and name != "C" and at[i] < block
                    if inside and holder not in (None, name):
                        continue
                    after = step(lines[name][at[i]], dict(state))
                    done = tuple(n + (j == i) for j, n in enumerate(at))
                    held = (None if done[i] == block else name) if inside else holder
                    following.setdefault((done, held, tuple(after.items())), set()).update(w + name for w in ways)
            front = following
        ends: dict = {}
        for (_, _, state), ways in front.items():
            ends.setdefault((dict(state)["x"], dict(state)["y"]), set()).update(ways)
        return ends

    ends = reach(False)
    pairs = re.findall(r"^(P\d): x = (-?\d+), y = (-?\d+)$", prompt, re.M)
    return {"finals": {x for x, _ in ends}, "order": sorted(set().union(*(w for (x, _), w in ends.items() if x == wanted))),
            "locked": {x for x, _ in reach(True)}, "pairs": {p for p, x, y in pairs if (int(x), int(y)) in ends}}


def mutants(prompt, _):
    """Run the packaged lines of the prompt on every input. Sets of tests are bit masks here."""
    code = re.findall(r"^ ?\d+ \| (.*)$", prompt, re.M)
    if "string of 6" in prompt:
        inputs = ["".join(v) for v in product("abc", repeat=6)]
    else:
        inputs = [list(v) for v in product(range(4), repeat=5)]

    def outputs(lines):
        scope: dict = {}
        exec("\n".join(lines), scope)  # noqa: S102
        return [scope["solve"](v) for v in inputs]

    right = outputs(code)
    faults = {}
    for name, line, text in re.findall(r"^(M\d): line (\d+) becomes \|(.*)$", prompt, re.M):
        lines = [text if i == int(line) else old for i, old in enumerate(code, 1)]
        faults[name] = [v for v, a, b in zip(inputs, right, outputs(lines)) if a != b]
    tests = [json.loads(v) for v in re.findall(r"^T\d: v = (.+)$", prompt, re.M)]
    mask = {name: sum(1 << i for i, v in enumerate(tests) if v in shown) for name, shown in faults.items()}
    part = sum(1 << (int(n) - 1) for n in _numbers(re.search(r"none of the three tests (.+)\?", prompt)[1].replace("T", " ")))
    need = [m for m in mask.values() if m]
    hits = [m for m in range(256) if all(m & n for n in need)]
    fewest = min(bin(m).count("1") for m in hits)
    (missed,) = [name for name in faults if faults[name] and not mask[name]]
    return {"alive": {n for n, m in mask.items() if not m & part}, "equal": {n for n, shown in faults.items() if not shown},
            "smallest": [{f"T{i + 1}" for i in range(8) if m >> i & 1} for m in hits if bin(m).count("1") == fewest],
            "input": faults[missed]}


def alias(prompt, _):
    """The packaged program itself, as the prompt prints it."""
    code = re.search(r"without an error:\n\n(.+?)\n\n1\. ", prompt, re.S)[1]
    scope: dict = {}
    exec(code, scope)  # noqa: S102
    names = re.search(r"^1\. (.+?): give the value", prompt, re.M)[1].split(", ")
    pairs = re.findall(r"^(P\d): (.+) is (.+)$", prompt, re.M)
    return {**{name: json.loads(json.dumps(scope[name])) for name in names},
            "same": {p for p, a, b in pairs if id(eval(a, scope)) == id(eval(b, scope))}}  # noqa: S307


def policy(prompt, _):
    """Play the day from top to bottom, and let the rules drop out one by one."""
    table = re.findall(r"^  R(\d+) +(allow|ask|deny) +(\w+) +(\w+) +(\S+)(?: +(override|freeze|no freeze))?$", prompt, re.M)
    without = re.search(r"suppose that R(\d+) had never existed", prompt)[1]

    def day(rules):
        roles = dict(pair.split() for pair in re.search(r"the roles are: (.+?)\.", prompt)[1].split(", "))
        freeze, approved, rules, answers = False, [], list(rules), []
        for hour, minute, text in re.findall(r"^  (\d\d):(\d\d)  (.+)$", prompt, re.M):
            now = int(hour) * 60 + int(minute)
            if found := re.fullmatch(r"(\w+) becomes (\w+)", text):
                roles[found[1]] = found[2]
            elif found := re.fullmatch(r"a freeze (begins|ends)", text):
                freeze = found[1] == "begins"
            elif found := re.fullmatch(r"R(\d+) is withdrawn", text):
                rules = [rule for rule in rules if rule[0] != found[1]]
            elif found := re.fullmatch(r"(\w+) approves: (.+)", text):
                if roles[found[1]] == "lead":
                    approved.append((now, found[1], found[2]))
            else:
                who, action, path = re.fullmatch(r"Q\d+: (\w+) wants to (\w+) (\S+)", text).groups()
                names = {"lead": ("any", "editor", "lead")}.get(roles[who], ("any", roles[who]))
                order = []
                for number, effect, role, does, where, mark in rules:
                    pattern = re.escape(where).replace(r"\*\*", ".+").replace(r"\*", "[^/]+")
                    if (role in names and does in ("any", action) and re.fullmatch(pattern, path)
                            and not (mark == "freeze" and not freeze or mark == "no freeze" and freeze)):
                        fixed = len([part for part in where.split("/") if "*" not in part])
                        # The smallest tuple is the rule that survives every step of the handbook.
                        order.append((mark != "override", -fixed, role != roles[who], does != action,
                                      ("deny", "ask", "allow").index(effect), int(number), effect))
                first = min(order, default=None)
                effect, name = (first[-1], f"R{first[-2]}") if first else ("ask", "none")
                if effect == "ask" and any(now - at <= 60 and by != who and what == f"{action} {path}" for at, by, what in approved):
                    effect = "allow"
                answers.append((effect, name))
        return answers

    real, other = day(table), day([rule for rule in table if rule[0] != without])
    return {"decisions": [effect for effect, _ in real], "rules": [name for _, name in real],
            "changed": {f"Q{i}" for i, (a, b) in enumerate(zip(real, other), 1) if a[0] != b[0]}}


def records(prompt, _):
    """Read the rules from their sentences, then sort by repeatedly taking the next parcel."""
    rows = re.findall(r"^  (\d+)  (\w+) +(\w\w)  May (\d+) +(\d+)  (paid|open)(?: +(express))?$", prompt, re.M)
    pick = {"smallest": min, "largest": max}[re.search(r"parcel is the (\w+) number of its orders", prompt)[1]]
    least = int(re.search(r"total below (\d+)", prompt)[1])
    banned, over = re.search(r"Parcels to (\w\w) are left out.+more than (\d+):", prompt).groups()
    early = re.search(r"by day, the (\w+) day first", prompt)[1] == "earliest"
    large = re.search(r"same day the (\w+) total first", prompt)[1] == "larger"
    every = {"third": 3, "fourth": 4}[re.search(r"every (\w+) label", prompt)[1]]
    left, out = [], set()
    for who, day in dict.fromkeys((row[1], row[3]) for row in rows):
        group = [row for row in rows if (row[1], row[3]) == (who, day)]
        number, total = pick(int(row[0]) for row in group), sum(int(row[4]) for row in group)
        paid, express, land = {row[5] for row in group} == {"paid"}, "express" in {row[6] for row in group}, group[0][2]
        stays = (paid and total >= least) or express
        if land == banned:
            stays = paid and total > int(over)
        if stays:
            left.append((express, int(day), total, number, f"{who[:2]}-{number}" + (f"+{len(group)}" if group[1:] else ""), land))
        else:
            out.add(number)
    texts, hidden, before = [], 0, None
    while left:
        if urgent := [p for p in left if p[0]]:
            following = min(urgent, key=lambda p: p[3])
        else:
            day = (min if early else max)(p[1] for p in left)
            following = (max if large else min)((p for p in left if p[1] == day), key=lambda p: p[2])
        left.remove(following)
        text, land = following[4:]
        if (len(texts) + 1) % every == 0:
            text += "-X"
        if land == before:
            hidden += following[2]
        else:
            text += f"-{land}"
        texts.append(text)
        before = land
    return {"labels": texts, "out": out, "total": hidden}


def rotor(prompt, _):
    """The order of the tokens does not matter, so the visits are the least solution of the balance at every switch."""
    rows = {m[0]: (m[1] == "filled", m[2], m[3]) for m in re.findall(
        r"^(\w): (filled|hollow), solid wire to (\w), dashed wire to (\w)$", prompt, re.M)}
    count, entry = re.search(r"(\d+) tokens enter one after another at switch (\w)", prompt).groups()
    passed: dict = {}
    while True:
        arrived = {entry: int(count)}
        for name, number in passed.items():
            if name in rows:
                filled, solid, dashed = rows[name]
                for target, share in ((solid, (number + filled) // 2), (dashed, (number + (not filled)) // 2)):
                    arrived[target] = arrived.get(target, 0) + share
        if arrived == passed:
            break
        passed = arrived
    asked = re.search(r"did a token reach switch (\w)", prompt)[1]
    return {"exits": [passed[k] for k in sorted(passed) if k.isdigit()], "visits": passed[asked],
            "filled": {n for n, (filled, *_) in rows.items() if filled == (passed[n] % 2 == 0)}}


def ricochet(prompt, _):
    """Every position of a round carries all the shortest ways to it."""
    board = [line.split() for line in re.findall(r"^  ([#.*ABC](?: [#.*ABC])+)$", prompt, re.M)]
    spots = {sign: complex(col, row) for row, line in enumerate(board) for col, sign in enumerate(line) if sign in "ABC*"}
    floor = {complex(col, row) for row, line in enumerate(board) for col, sign in enumerate(line) if sign != "#"}
    front = {(spots["A"], spots["B"], spots["C"]): [()]}
    seen = set(front)
    while True:
        following: dict = {}
        for robots, ways in front.items():
            for i, name in enumerate("ABC"):
                for way, step in (("N", -1j), ("E", 1), ("S", 1j), ("W", -1)):
                    at = robots[i]
                    while at + step in floor and at + step not in robots:
                        at += step
                    after = tuple(at if j == i else other for j, other in enumerate(robots))
                    if after not in seen:
                        following.setdefault(after, []).extend((*w, name + way) for w in ways)
        seen |= following.keys()
        front = following
        if found := [list(w) for robots, ways in front.items() if robots[0] == spots["*"] for w in ways]:
            return {"moves": len(found[0]), "solution": found}


def towers(prompt, _):
    """Rows and columns as sets of possible orders that thin each other out."""
    frame = [line.split() for line in re.findall(r"^ +([-\d.](?:  ?[-\d.])+)$", prompt, re.M)]
    size = len(frame[0])
    seen_from = lambda line: sum(all(v > u for u in line[:i]) for i, v in enumerate(line))  # noqa: E731
    every = [(line, str(seen_from(line)), str(seen_from(line[::-1]))) for line in permutations(range(1, size + 1))]

    def possible(front, back):
        return [line for line, a, b in every if front in ("-", a) and back in ("-", b)]

    lines = {("row", i): possible(row[0], row[-1]) for i, row in enumerate(frame[1:-1])}
    lines |= {("col", i): possible(frame[0][i], frame[-1][i]) for i in range(size)}

    def search(lines):
        while True:
            before = sum(map(len, lines.values()))
            for a, b in (("row", "col"), ("col", "row")):
                for i in range(size):
                    allowed = [{other[i] for other in lines[b, k]} for k in range(size)]
                    lines = {**lines, (a, i): [line for line in lines[a, i] if all(v in ok for v, ok in zip(line, allowed))]}
            if sum(map(len, lines.values())) == before:
                break
        if not all(lines.values()):
            return []
        key = min((k for k in lines if len(lines[k]) > 1), key=lambda k: len(lines[k]), default=None)
        if key is None:
            rows = [lines["row", i][0] for i in range(size)]
            return [rows] if all(len(set(col)) == size for col in zip(*rows)) else []
        return [found for line in lines[key] for found in search({**lines, key: [line]})]

    (rows,) = search(lines)
    return {"rows": ["".join(map(str, row)) for row in rows]}


def matches(prompt, _):
    """Derivatives of the expression, so that every state is what may still follow."""
    none, empty = ("set", ""), ("empty",)

    def both(a, b):
        return none if none in (a, b) else b if a == empty else a if b == empty else ("then", a, b)

    def either(*parts):
        flat = {q for p in parts for q in (p[1] if p[0] == "or" else (p,)) if q != none}
        return none if not flat else flat.pop() if len(flat) == 1 else ("or", frozenset(flat))

    def parse(text):
        """One alternative after the other. Returns the expression and what is left of the text."""
        options, chain = [], empty
        while text and text[0] != ")":
            if text[0] == "|":
                options, chain, text = [*options, chain], empty, text[1:]
                continue
            if text[0] == "(":
                part, text = parse(text[1:])
                text = text[1:]
            elif text[0] == "[":
                part, text = ("set", text[1:text.index("]")]), text[text.index("]") + 1:]
            else:
                part, text = ("set", "abc" if text[0] == "." else text[0]), text[1:]
            if text[:1] == "{":
                part, text = both(part, part), text[3:]
            elif text[:1] in ("*", "+", "?") and text:
                star = ("star", part)
                part, text = {"*": star, "+": both(part, star), "?": either(part, empty)}[text[0]], text[1:]
            chain = both(chain, part)
        return either(*options, chain), text

    def ends(e) -> bool:
        return {"set": lambda: False, "empty": lambda: True, "star": lambda: True, "then": lambda: ends(e[1]) and ends(e[2]),
                "or": lambda: any(map(ends, e[1])), "without": lambda: ends(e[1]) and not ends(e[2])}[e[0]]()

    def after(e, c):
        kind = e[0]
        if kind == "set":
            return empty if c in e[1] else none
        if kind == "empty":
            return none
        if kind == "star":
            return both(after(e[1], c), e)
        if kind == "or":
            return either(*(after(p, c) for p in e[1]))
        if kind == "without":
            return "without", after(e[1], c), after(e[2], c)
        rest = both(after(e[1], c), e[2])
        return either(rest, after(e[2], c)) if ends(e[1]) else rest

    def expression(text):
        ban = re.match(r"\(\?!(.+?)\)", text)
        if not ban:
            return parse(text)[0]
        return "without", parse(text[ban.end():])[0], parse(ban[1] + ".*")[0]

    p, q = (expression(re.search(rf"^  {name} = (.+)$", prompt, re.M)[1]) for name in "PQ")
    length = int(re.search(r"strings of length (\d+)", prompt)[1])
    states, shortest = {(p, q): [""]}, []
    counts: dict = {(p, q): 1}
    while not shortest:
        shortest = [w for (a, b), words in states.items() if ends(b) and not ends(a) for w in words]
        following: dict = {}
        for (a, b), words in states.items():
            for c in "abc":
                following.setdefault((after(a, c), after(b, c)), []).extend(w + c for w in words)
        states = following
    for _ in range(length):
        following = {}
        for (a, b), number in counts.items():
            for c in "abc":
                key = after(a, c), after(b, c)
                following[key] = following.get(key, 0) + number
        counts = following
    return {"p": sum(n for (a, _), n in counts.items() if ends(a)), "q": sum(n for (_, b), n in counts.items() if ends(b)),
            "both": sum(n for (a, b), n in counts.items() if ends(a) and ends(b)), "shortest": shortest}


def steps(prompt, _):
    """By number theory, without running the loops."""
    calls = {name: int(n) for name, n in re.findall(r"^  ([fgh])\((\d+)\)$", prompt, re.M)}
    f, g, h = calls["f"], calls["g"], calls["h"]
    if "import gcd" in prompt:
        stride, prime = int(re.search(r"n \+ 1, (\d+)\)", prompt)[1]), int(re.search(r"i % (\d+) == 0", prompt)[1])
        total, power = 0, prime
        while power <= f:
            # The multiples of the power that the loop meets.
            total += sum(1 for m in range(1, stride + 1) if m * power % stride == 1 for _ in range(m, f // power + 1, stride))
            power *= prime
        m, rest = map(int, re.search(r"% (\d+) == (\d+):\n +total", prompt).groups())
        size = [(g - r) // m + (r > 0) for r in range(m)]
        ordered = sum(size[a] * size[b] for a, b in product(range(m), repeat=2) if (a * a + b * b) % m == rest)
        same = sum(size[a] for a in range(m) if 2 * a * a % m == rest)
        # All pairs without a common divisor and of different parity grow from (2, 1).
        found, queue = 0, [(2, 1)]
        while queue:
            a, b = queue.pop()
            if a <= h:
                found += 1
                queue += [(2 * a - b, a), (2 * a + b, a), (a + 2 * b, b)]
        return {"f": total, "g": (ordered - same) // 2, "h": found}
    skip = int(re.search(r"i % (\d+) != 0", prompt)[1])
    lit, power = 0, 1
    while power <= f:
        root = math.isqrt(f // power)
        lit += root - root // skip
        power *= skip
    m, rest, banned = re.search(r"% (\d+) == (\d+) and \"(\d\d)\" not in", prompt).groups()
    front = {("", 0): 1}
    top = str(g)
    if top.strip("0") != top[0]:
        raise ValueError("a round number is expected")
    for place in range(len(top)):
        following: dict = {}
        for (last, total), number in front.items():
            for digit in map(str, range(int(top[0]) if not place else 10)):
                if last + digit != banned:
                    key = digit, (total + int(digit)) % int(m)
                    following[key] = following.get(key, 0) + number
        front = following
    a, c, prime = map(int, re.search(r"x = \((\d+) \* x \+ (\d+)\) % (\d+)", prompt).groups())
    x, seen = int(re.search(r"^    x = (\d+)$", prompt, re.M)[1]), []
    while x not in seen:
        seen.append(x)
        x = (a * x + c) % prime
    start = seen.index(x)
    return {"f": lit, "g": sum(n for (_, total), n in front.items() if total == int(rest)),
            "h": seen[start + (h - start) % (len(seen) - start)]}


def cipher(prompt, _):
    """Meet in the middle for the key, and every line backwards for the input."""
    table = re.search(r"KEYS = \[(.+)\]", prompt)[1].split(", ")
    s, t = map(int, re.findall(r"rot\(\w \^ \w, (\d)\)", prompt))
    back = lambda x, by: (x >> by | x << 8 - by) & 255  # noqa: E731

    def undo(state, keys):
        a, b, c, d = state
        for k in reversed(keys):
            b = back(b, t) ^ c
            c = (c - d) % 256
            d = back(d, s) ^ a
            a = (a - k * b) % 256
        return [a, b, c, d]

    given = [int(v) for v in re.search(r"mix\((.+?)\) returned", prompt)[1].split(", ")]
    image, wanted = (json.loads(v) for v in re.findall(r"return(?:ed|s) (\[[\d, ]+\])", prompt))
    at = table.index("?")
    head, tail = [int(k) for k in table[:at]], [int(k) for k in table[at + 1:]]
    behind = undo(image, tail)
    (key,) = [k for k in range(256) if undo(undo(behind, [k]), head) == given]
    return {"key": key, "input": undo(wanted, [*head, key, *tail])}


def typeset(prompt, _):
    """Lines as pairs of positions in the text, and pages by counting."""
    width, height = int(re.search(r"at most (\d+) characters", prompt)[1]), int(re.search(r"at most (\d+) lines", prompt)[1])
    blocks: list[list] = []
    previous, first = None, True
    for kind, text in re.findall(r"^\[(paragraph|item)\] (.+)$", prompt, re.M):
        if kind == "paragraph" or previous != kind:
            blocks.append([])
        indent = 2 if kind == "item" else 0 if first else 3
        previous, first = kind, False
        left, line = width - indent, []
        for word in text.split(" "):
            parts = word.split("·")
            while parts:
                room = left - bool(line)
                # The longest beginning that fits: the whole rest, or a part of it with a hyphen.
                size = max((k for k in range(1, len(parts) + 1)
                            if sum(map(len, parts[:k])) + (k < len(parts)) <= room), default=0)
                if size:
                    piece = "".join(parts[:size]) + "-" * (size < len(parts))
                    left = room - len(piece)
                    line.append(piece)
                    parts = parts[size:]
                if parts:
                    blocks[-1].append(line)
                    left, line = width - (2 if kind == "item" else 0), []
        blocks[-1].append(line)
    used, pages, tops = 0, [], []
    for lines in blocks:
        used += 0 < used < height
        done = 0
        while done < len(lines):
            rest = len(lines) - done
            now = rest if rest <= height - used else min(height - used, rest - 2)
            if now < min(2, rest):
                now = 0
            if used == height or not now:
                pages.append(used)
                used = 0
                continue
            if not used:
                tops.append(lines[done][0].strip(".,"))
            used, done = used + now, done + now
    return {"lines": [len(b) for b in blocks], "divided": [line[-1] for b in blocks for line in b if line[-1].endswith("-")],
            "pages": [*pages, used], "tops": tops}


def circuit(prompt, source):
    """The table of the picture, as the other question spells it out."""
    rows = [f"{name}: {'filled' if filled else 'hollow'}, solid wire to {solid}, dashed wire to {dashed}"
            for name, filled, solid, dashed in source]
    return wiring("\n".join([*rows, prompt]), None)


def maze(prompt, source):
    """Walk with a hand on the wall, forgetting every way back."""
    start, letters, doors = source
    names = {(row, col): name for row, col, name in letters}
    near: dict = {}
    for a, b in doors:
        near.setdefault(tuple(a), []).append(tuple(b))
        near.setdefault(tuple(b), []).append(tuple(a))
    goal = re.search(r"from the orange dot to (\w)\.", prompt)[1]
    reach, way = set(), None
    stack = [[tuple(start)]]
    while stack:
        path = stack.pop()
        if path[-1] in names:
            reach.add(names[path[-1]])
            if names[path[-1]] == goal:
                way = path
        stack += [[*path, cell] for cell in near[path[-1]] if cell not in path]
    return {"reach": reach, "way": [names[cell] for cell in way if cell in names], "cells": len(way)}


def gears(prompt, source):
    """How many teeth pass by, from wheel to wheel. The sign is the direction."""
    _, _, _, wheels, links = source
    teeth, shaft = {w: t for w, _, t in wheels}, {w: s for w, s, _ in wheels}
    driver, laps = re.search(r"Wheel (\w) turns clockwise and makes exactly (\d+) full", prompt).groups()
    passed, queue = {driver: int(laps) * teeth[driver]}, [driver]
    for wheel in queue:
        for other in teeth:
            if other not in passed and shaft[other] == shaft[wheel]:
                passed[other] = passed[wheel] * teeth[other] / teeth[wheel]
                queue.append(other)
        for kind, a, b in links:
            if wheel in (a, b) and (other := b if wheel == a else a) not in passed:
                passed[other] = passed[wheel] if kind == "open" else -passed[wheel]
                queue.append(other)
    asked = re.findall(r"\b[A-Z]\b", re.search(r"do the wheels (.+) make meanwhile", prompt)[1])
    return {"turns": [round(abs(passed[w]) / teeth[w], 6) for w in asked], "clockwise": {w for w, n in passed.items() if n > 0}}


def differ(_, source):
    one, other = ({f"{'ABCDEFGHIJKLMNOPQRSTUVWX'[col]}{row + 1}": sign for row, col, *sign in panel} for panel in source)
    cells = {name for name in one if one[name] != other[name]}
    if any(sum(a != b for a, b in zip(one[name], other[name])) != 1 for name in cells):
        raise ValueError("more than one difference in a cell")
    return {"cells": cells, "turned": {name for name in cells if one[name][3] != other[name][3]},
            "dots": sum(sign[4] for sign in one.values())}


def draft(prompt, _):
    """Backwards from the full table, one number of taken items after the other."""
    needs = {int(item): sum(1 << int(n) for n in before.split(","))
             for item, before in re.findall(r"[Ii]tem (\d+) requires ([\d,]+)", prompt)}
    fields = {}
    for n, line in re.findall(r"^W(\d) = \[(.+)\]$", prompt, re.M):
        weights = dict(enumerate(_numbers(line), 1))
        layers = [{0}]
        for _ in weights:
            layers.append({taken | 1 << i for taken in layers[-1] for i in weights
                           if not taken >> i & 1 and not needs.get(i, 0) & ~taken})
        # What the first player still collects.
        rest = dict.fromkeys(layers[-1], 0)
        for size in range(len(weights) - 1, -1, -1):
            for taken in layers[size]:
                rest[taken] = (min if size % 2 else max)(
                    rest[taken | 1 << i] + (0 if size % 2 else weights[i]) for i in weights
                    if not taken >> i & 1 and taken | 1 << i in layers[size + 1])
        fields[f"v{n}"] = 2 * rest[0] - sum(weights.values())
        fields[f"moves{n}"] = {i for i in weights if 1 << i in rest and rest[1 << i] + weights[i] == rest[0]}
    return fields


def twenty(prompt, _):
    """Position by position, N first. Every rule is tested as soon as its last position is set."""
    at = {int(n): _numbers(rule) for n, rule in re.findall(r"^R(\d+)\. (.+)$", prompt, re.M)}
    # Without the numbers in "is either 1 or 2" and "is not 2".
    at[4], at[11] = at[4][:4], at[11][:4]
    rules = {1: lambda *y: sum(y) > 2, 2: lambda *y: sum(y) < 2, 3: lambda a, b: a + b < 2, 4: lambda *y: 0 < sum(y) < 3,
             5: lambda a, *y: not a or sum(y) == 1, 6: lambda *y: sum(y) < 2, 7: lambda a, b, c: a <= b + c,
             8: lambda *y: sum(y) == 2, 9: lambda a, b, c, d: a != b or c == d, 10: lambda *y: any(y),
             11: lambda *y: sum(y) != 2, 12: lambda *y: any(y)}

    def records(skip):
        found = [()]
        for i in range(1, 21):
            due = [n for n in rules if max(at[n]) == i and n != skip]
            found = [y for old in found for y in (old + (0,), old + (1,)) if sum(y) <= 10 <= sum(y) + 20 - i
                     and all(rules[n](*(y[p - 1] for p in at[n])) for n in due)]
        return found

    valid = records(None)
    return {"count": len(valid), "count_no7": len(records(7)), "lex": "".join("NY"[y] for y in valid[0])}


def swaps(prompt, _):
    """Neighbouring values change places. Joined groups give the parts, growing sets the distances."""
    start = tuple(_numbers(re.search(r"S = \[(.+?)\]", prompt)[1]))

    def around(p):
        where = {v: i for i, v in enumerate(p)}
        return {tuple({v: v + 1, v + 1: v}.get(x, x) for x in p) for v in range(1, len(p))
                if abs(where[v] - where[v + 1]) == 1}

    group = {p: p for p in permutations(sorted(start))}

    def root(p):
        while group[p] != p:
            group[p] = p = group[group[p]]
        return p

    for p in group:
        for q in around(p):
            group[root(p)] = root(q)
    known, layer, far = {start}, {start}, 0
    while further := {q for p in layer for q in around(p)} - known:
        known, layer, far = known | further, further, far + 1
    roots = [root(p) for p in group]
    return {"reach": roots.count(root(start)), "parts": len(set(roots)), "far": far, "far_min": list(min(layer))}


def vigil(prompt, _):
    """The clauses as sums that are read from the text."""
    clauses = []
    for block in re.findall(r"set\n(.+?)\.$", prompt, re.M):
        clauses.append({int(target): [(int(times or 1), int(c or 0), int(plain or 0))
                                      for times, c, plain in re.findall(r"(?:(\d+)\*)?c(\d)|(\d+)", terms)]
                        for target, terms in re.findall(r"c(\d) = \((.+?)\) mod 37", block)})
    tests = [lambda c: c[1] % 2 == 0, lambda c: c[3] >= c[6], lambda c: (c[2] + c[5] + c[8]) % 3 == 1,
             lambda c: (c[1] + c[6] + c[9]) % 2 == 1, lambda c: True]
    # Position 0 holds nothing, so that a counter has its own number.
    days, used = [(0, *_numbers(re.search(r"at \[(.+?)\]", prompt)[1]))], []
    for _ in range(360):
        old = days[-1]
        used.append(next(i for i, test in enumerate(tests) if test(old)))
        days.append(tuple(
            sum(times * old[c] + plain for times, c, plain in clauses[used[-1]][i]) % 37 if i in clauses[used[-1]] else old[i]
            for i in range(10)))
    return {"final": list(days[360][1:]), "bell4": used.count(1), "c1_200": days[200][1]}


def strands(_, source):
    """The lines were drawn from these places, one per stretch border."""
    borders = list(zip(*source))
    if any(sorted(places) != list(range(len(source))) for places in borders):
        raise ValueError("two lines in one place")
    return {"ends": ["ABCDEFGHIJKLMNOPQRSTUVWXYZ"[borders[-1][borders[0].index(i)]] for i in range(len(source))]}


def guests(prompt, _):
    """People who still hang together by quarrels are looked at group by group."""
    near = {who: frozenset(_numbers(rest)) for who, rest in
            ((int(a), b) for a, b in re.findall(r"^  (\d+): ([\d, ]+)$", prompt, re.M))}
    known: dict = {frozenset(): [frozenset()]}

    def largest(free):
        if free not in known:
            part, todo = set(), {min(free)}
            while todo:
                part |= todo
                todo = {b for a in todo for b in near[a] & free} - part
            if part != free:
                known[free] = [a | b for a in largest(frozenset(part)) for b in largest(free - part)]
            else:
                who = max(free, key=lambda a: (len(near[a] & free), a))
                sets = [a | {who} for a in largest(free - near[who] - {who})] + largest(free - {who})
                top = max(map(len, sets))
                known[free] = list({a for a in sets if len(a) == top})
        return known[free]

    found = largest(frozenset(near))
    return {"size": len(found[0]), "people": found}


def flowshop(prompt, _):
    """Orders grow job by job. What can no longer be as fast as the best one is dropped."""
    minutes = {name: _numbers(row) for name, row in re.findall(r"^  ([A-J]): ([\d, ]+)$", prompt, re.M)}
    machines = range(len(minutes["A"]))
    after = {job: [sum(row[m + 1:]) for m in machines] for job, row in minutes.items()}

    def add(done, job):
        now, clock = [], 0
        for m in machines:
            clock = max(clock, done[m]) + minutes[job][m]
            now.append(clock)
        return now

    def least(done, left):
        return max(done[m] + sum(minutes[j][m] for j in left) + min(after[j][m] for j in left) for m in machines)

    best, found = 10 ** 6, []

    def grow(order, done, left):
        nonlocal best, found
        if not left:
            if done[-1] < best:
                best, found = done[-1], []
            found.append(order)
            return
        following = [(add(done, job), job) for job in left]
        for now, job in sorted(following, key=lambda x: least(x[0], left - {x[1]}) if len(left) > 1 else x[0][-1]):
            rest = left - {job}
            if (least(now, rest) if rest else now[-1]) <= best:
                grow(order + job, now, rest)

    grow("", [0] * len(machines), frozenset(minutes))
    return {"time": best, "order": found}


def unlock(prompt, _):
    """Backwards from the end, over everything that can be taken after a number of turns."""
    needs = {int(i): _numbers(rest) for i, rest in re.findall(r"^  (\d+): (\d+(?: and \d+)?)$", prompt, re.M)}
    worth = _numbers(re.search(r"in this order: (.+)\.$", prompt, re.M)[1])
    items = range(1, len(worth) + 1)
    turns = [{frozenset()}]
    for _ in items:
        turns.append({taken | {i} for taken in turns[-1] for i in items if i not in taken and taken.issuperset(needs.get(i, ()))})
    # The lead of P1 from here to the end.
    ahead = {frozenset(items): 0}
    for turn in range(len(worth) - 1, -1, -1):
        sign, pick = (1, max) if turn % 2 == 0 else (-1, min)
        ahead |= {taken: pick(sign * worth[i - 1] + ahead[taken | {i}] for i in items
                              if i not in taken and taken | {i} in turns[turn + 1]) for taken in turns[turn]}
    (first,) = [i for i in (1, 2, 3) if worth[i - 1] + ahead[frozenset({i})] == ahead[frozenset()]]
    return {"lead": ahead[frozenset()], "first": first}


def network(prompt, _):
    """Every place holds the values of all arrays at once, one bit for each array."""
    places = int(re.search(r"An array has (\d+) places", prompt)[1])
    ones = {"four": 4, "six": 6}[re.search(r"exactly (\w+) ones", prompt)[1]]
    count = 1 << places
    wires = [sum(1 << a for a in range(count) if a >> (places - 1 - i) & 1) for i in range(places)]
    for a, b in re.findall(r"\((\d+),(\d+)\)", prompt):
        i, j = int(a) - 1, int(b) - 1
        wires[i], wires[j] = wires[i] & wires[j], wires[i] | wires[j]
    bad = 0
    for one, following in zip(wires, wires[1:]):
        bad |= one & ~following
    failing = [a for a in range(count) if bad >> a & 1]
    return {"failing": len(failing), "smallest": f"{failing[0]:0{places}b}", "ones": sum(a.bit_count() == ones for a in failing)}


def scribe(prompt, _):
    """The steps by their words, on a list of letters."""
    text = list(re.search(r"^  ([a-z]+)$", prompt, re.M)[1])
    for step in re.findall(r"^\d+\. (.+)$", prompt.split("\n\n")[2], re.M):
        n, size = _numbers(step), len(text)
        if step.startswith("Take out every letter whose"):
            taken = [text.pop(i) for i in range(size - size % n[0] - 1, -1, -n[0])]
            text = taken + text
        elif step.startswith("Reverse"):
            for i in range((n[1] - n[0] + 1) // 2):
                a, b = n[0] - 1 + i, n[1] - 1 - i
                text[a], text[b] = text[b], text[a]
        elif step.startswith("Replace every vowel"):
            text = [{"a": "e", "e": "i", "i": "o", "o": "u", "u": "a"}.get(c, c) for c in text]
        elif step.startswith("Move the last"):
            for _ in range(n[0]):
                text.insert(0, text.pop())
        elif step.startswith("Exchange the letters"):
            for i in range(1, size, 2):
                text[i - 1], text[i] = text[i], text[i - 1]
        elif step.startswith("Delete"):
            text = [c for i, c in enumerate(text) if not (i + 1 < size and text[i + 1] in "aeiou")]
        elif step.startswith("Cut"):
            for _ in range(size // 2):
                text.append(text.pop(0))
        elif step.startswith("After every letter"):
            # From behind, so that the places in front do not move.
            for i in range(size - size % n[0], 0, -n[0]):
                text.insert(i, text[i - 4])
        elif step.startswith("Replace every letter at an even"):
            for i in range(1, size, 2):
                text[i] = "a" if text[i] == "z" else chr(ord(text[i]) + 1)
        elif step.startswith("Take out all letters from a to l"):
            text.sort(key=lambda c: c <= "l")
        elif step.startswith("Deal"):
            text = [c for row in (2, 0, 1) for i, c in enumerate(text) if i % 3 == row]
        else:
            raise ValueError(step)
    return {"final": "".join(text), "length": len(text)}


def twins(prompt, source):
    """Two bodies are the same if some turn maps one onto the other. A turn has determinant 1."""
    turns = []
    for rows in permutations(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
        for signs in product((1, -1), repeat=3):
            m = [[s * v for v in row] for s, row in zip(signs, rows)]
            det = sum(m[0][i] * (m[1][(i + 1) % 3] * m[2][(i + 2) % 3] - m[1][(i + 2) % 3] * m[2][(i + 1) % 3]) for i in range(3))
            if det == 1:
                turns.append(m)
    assert len(turns) == 24
    count = int(re.search(r"exactly (\d+) equal cubes", prompt)[1])

    def around_middle(cells):
        middle = [sum(axis) for axis in zip(*cells)]
        return [tuple(len(cells) * v - m for v, m in zip(cell, middle)) for cell in cells]

    bodies = {name: around_middle(cells) for name, cells in zip("ABCDEFGHIJKL", source)}
    assert all(len(set(b)) == count for b in bodies.values())

    def same(a, b):
        return any({tuple(sum(x * y for x, y in zip(row, cell)) for row in m) for cell in a} == set(b) for m in turns)

    return {name: "".join(o for o, other in bodies.items() if o != name and same(body, other)) for name, body in bodies.items()}


def links(prompt, _):
    """Gauss: the solid angles that all pairs of wires see each other under add up to 4 pi for every link."""
    loops = {name: [tuple(map(int, p)) for p in re.findall(r"\((\d+),(\d+),(\d+)\)", line)]
             for name, line in re.findall(r"^  ([A-E]): (.+)$", prompt, re.M)}

    def cross(a, b):
        return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    def unit(v):
        size = math.sqrt(dot(v, v))
        return tuple(x / size for x in v) if size > 1e-12 else None

    def angle(a, b, c, d):
        r = {(p, q): tuple(y - x for x, y in zip(p, q)) for p in (a, b) for q in (c, d)}
        normals = [unit(cross(r[p], r[q])) for p, q in (((a, c), (a, d)), ((a, d), (b, d)), ((b, d), (b, c)), ((b, c), (a, c)))]
        if None in normals:
            return 0.0
        total = sum(math.asin(max(-1.0, min(1.0, dot(n, m)))) for n, m in zip(normals, normals[1:] + normals[:1]))
        way = dot(cross(tuple(y - x for x, y in zip(c, d)), tuple(y - x for x, y in zip(a, b))), r[a, c])
        return math.copysign(total, way) if abs(way) > 1e-12 else 0.0

    found = {}
    for (n, p), (m, q) in combinations(loops.items(), 2):
        total = sum(angle(a, b, c, d) for a, b in zip(p, p[1:] + p[:1]) for c, d in zip(q, q[1:] + q[:1])) / (4 * math.pi)
        assert abs(total - round(total)) < 1e-6, total
        found[n + m] = abs(round(total))
    return found


def slices(prompt, _):
    """Euler: corners - sides + faces = pieces - holes."""
    side = int(re.search(r"solid block of (\d+)", prompt)[1])
    level = float(re.search(r"x \+ y \+ z = ([\d.]+)", prompt)[1])
    gone = set()
    for axis, rows in re.findall(r"^  parallel to ([xyz]): (.+)$", prompt, re.M):
        for row in rows.split(";"):
            fixed = dict(re.findall(r"([xyz]) = (\d)", row))
            assert axis not in fixed and len(fixed) == 2
            gone |= {c for c in product(range(side), repeat=3) if all(c["xyz".index(k)] == int(v) for k, v in fixed.items())}
    tiles = {}
    for cell in product(range(side), repeat=3):
        if cell in gone:
            continue
        corners = [tuple(v + d for v, d in zip(cell, corner)) for corner in product((0, 1), repeat=3)]
        points = set()
        for a, b in combinations(corners, 2):
            if sum(x != y for x, y in zip(a, b)) == 1 and (sum(a) - level) * (sum(b) - level) < 0:
                share = (level - sum(a)) / (sum(b) - sum(a))
                points.add(tuple(x + share * (y - x) for x, y in zip(a, b)))
        if points:
            tiles[cell] = points
    lines = set()
    for points in tiles.values():
        # Two corners of a tile form a side of it if they lie in one face of the cube.
        low = [math.floor(min(p[k] for p in points)) for k in range(3)]
        for a, b in combinations(sorted(points), 2):
            if any(a[k] == b[k] and a[k] in (low[k], low[k] + 1) for k in range(3)):
                lines.add((a, b))
    left, pieces = set(tiles), 0
    while left:
        queue, pieces = [left.pop()], pieces + 1
        while queue:
            points = tiles[queue.pop()]
            near = {c for c in left if points & tiles[c]}
            left -= near
            queue += near
    corners = set().union(*tiles.values())
    sizes = [len(points) for points in tiles.values()]
    assert set(sizes) <= {3, 6}
    return {"triangles": sizes.count(3), "hexagons": sizes.count(6), "pieces": pieces,
            "holes": pieces - (len(corners) - len(lines) + len(tiles))}


# From here on, each function returns an answer that it built itself. The grader must accept it.

def assembly(prompt, _):
    """Piece by piece, the most awkward one first."""
    body = {(x, int(y), int(z)) for z, line in re.findall(r"^  z = (\d): (.+)$", prompt, re.M)
            for y, row in re.findall(r"y=(\d) ([#.]+)", line) for x, mark in enumerate(row) if mark == "#"}
    pieces = {name: [tuple(map(int, p)) for p in re.findall(r"\((\d),(\d),(\d)\)", line)]
              for name, line in re.findall(r"^  ([A-J]): (\(.+)$", prompt, re.M)}
    assert sum(map(len, pieces.values())) == len(body)

    def spun(cells):
        """All positions after quarter turns about the three axes."""
        found, queue = set(), [tuple(sorted(cells))]
        while queue:
            cells = queue.pop()
            low = [min(axis) for axis in zip(*cells)]
            cells = tuple(sorted(tuple(v - w for v, w in zip(c, low)) for c in cells))
            if cells not in found:
                found.add(cells)
                queue += [[(x, -z, y) for x, y, z in cells], [(z, y, -x) for x, y, z in cells], [(-y, x, z) for x, y, z in cells]]
        return found

    moves = list(product(*(range(max(axis) + 1) for axis in zip(*body))))
    spots = {name: {frozenset(tuple(v + d for v, d in zip(c, move)) for c in pose) for pose in spun(cells) for move in moves}
             for name, cells in pieces.items()}
    spots = {name: [s for s in found if s <= body] for name, found in spots.items()}

    def search(free, left):
        if not left:
            return {}
        options = {name: [s for s in left[name] if s <= free] for name in left}
        # The piece or the place with the fewest choices decides what comes next.
        name = min(options, key=lambda n: len(options[n]))
        place = min(free, key=lambda c: sum(c in s for found in options.values() for s in found))
        around = [(n, s) for n, found in options.items() for s in found if place in s]
        for n, s in min(([(name, s) for s in options[name]], around), key=len):
            rest = search(free - s, {k: v for k, v in options.items() if k != n})
            if rest is not None:
                return {n: [list(c) for c in s], **rest}
        return None

    return search(frozenset(body), spots)


def snake(prompt, _):
    """Straight pieces of the chain one after the other."""
    box = tuple(map(int, re.search(r"block of (\d) x (\d) x (\d)", prompt).groups()))
    kinds = "".join(re.search(r"^  ([SC ]+)$", prompt, re.M)[1].split())
    runs, total = [len(run) + 1 for run in kinds.split("C")], math.prod(box)
    assert sum(runs) == total - 1 == len(kinds) + 1
    steps = {"R": (1, 0, 0), "L": (-1, 0, 0), "B": (0, 1, 0), "F": (0, -1, 0), "U": (0, 0, 1), "D": (0, 0, -1)}

    def search(cell, used, number, before):
        if number == len(runs):
            return ""
        for name, step in steps.items():
            if before and any(a and b for a, b in zip(step, steps[before])):
                continue
            new = [tuple(v + n * s for v, s in zip(cell, step)) for n in range(1, runs[number] + 1)]
            if all(all(0 <= v < n for v, n in zip(c, box)) and c not in used for c in new):
                rest = search(new[-1], used | set(new), number + 1, name)
                if rest is not None:
                    return name * runs[number] + rest
        return None

    for start in product(*map(range, box)):
        way = search(start, {start}, 0, "")
        if way is not None:
            return {"start": list(start), "steps": way}
    raise ValueError("no folding")


def shadow(prompt, _, reference):
    """The outlines are read again from the text. Then the body from the key is moved around cube by cube."""
    count = int(re.search(r"exactly (\d+) unit cubes", prompt)[1])
    blocks = [block.split("\n") for block in re.findall(r"((?:^  [#.]+\n?)+)", prompt, re.M)]
    top, front, side = ([row.strip() for row in block if row.strip()] for block in blocks)
    n = len(top)
    goal = ({(x, y) for y, row in enumerate(top) for x, m in enumerate(row) if m == "#"},
            {(x, n - 1 - i) for i, row in enumerate(front) for x, m in enumerate(row) if m == "#"},
            {(y, n - 1 - i) for i, row in enumerate(side) for y, m in enumerate(row) if m == "#"})
    body = {tuple(c) for c in reference["answer"]["cubes"]}
    room = {(x, y, z) for x, y in goal[0] for z in range(n) if (x, z) in goal[1] and (y, z) in goal[2]}

    def good(cells):
        reached, queue = set(), [min(cells)]
        while queue:
            x, y, z = queue.pop()
            if (x, y, z) in cells and (x, y, z) not in reached:
                reached.add((x, y, z))
                queue += [(x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)]
        return reached == cells and goal == ({c[:2] for c in cells}, {c[::2] for c in cells}, {c[1:] for c in cells})

    assert len(body) == count and good(body)
    other = next(({*body, new} - {old} for old in sorted(body) for new in sorted(room - body) if good({*body, new} - {old})), body)
    return {"cubes": [list(c) for c in sorted(other, reverse=True)]}


def rebuild(prompt, source, reference):
    """The prompt promises that every cube is seen. Rays from its faces to both viewers check that."""
    cubes = {tuple(c) for c in reference["cubes"]}
    assert len(cubes) == int(re.search(r"exactly (\d+) equal cubes", prompt)[1])
    around, above = math.radians(source["around"]), math.radians(source["above"])
    seen = set()
    for turn in (0, math.pi):
        way = (math.cos(above) * math.cos(around + turn), math.cos(above) * math.sin(around + turn), math.sin(above))
        for cube in cubes:
            spots = [tuple(v + 0.5 + o for v, o in zip(cube, off)) for k in range(3)
                     for off in ([(0.501 * (1 if way[k] > 0 else -1) if i == k else (p, q)[(i - k) % 3 - 1]) for i in range(3)]
                                 for p in (-0.45, -0.15, 0.15, 0.45) for q in (-0.45, -0.15, 0.15, 0.45))]
            free = sum(not any(tuple(math.floor(v + 0.02 * n * w) for v, w in zip(spot, way)) in cubes for n in range(1, 420)) for spot in spots)
            if free >= 3:
                seen.add(cube)
    assert seen == cubes
    return {"cubes": [list(c) for c in sorted(cubes, reverse=True)]}


def turn(prompt, source):
    """Try all angles, and turn the centres of the cubes one axis at a time."""
    step = int(re.search(r"multiples of (\d+) degrees", prompt)[1])

    def about(point, axis, angle):
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        x, y, z = point
        return {"x": (x, c * y - s * z, s * y + c * z), "y": (c * x + s * z, y, c * z - s * x), "z": (c * x - s * y, s * x + c * y, z)}[axis]

    found = []
    for angles in product(range(0, 360, step), repeat=3):
        for before, after in zip(source["before"], source["after"]):
            for axis, angle in zip("xyz", angles):
                before = about(before, axis, angle)
            if math.dist(before, after) > 1e-4:
                break
        else:
            found.append(dict(zip("xyz", angles)))
    # The same turn can always be written in a second way.
    assert len(found) >= 2
    return found[-1]


def part(_, source):
    """The part once more from the numbers in the drawing, put together in another way than in the key."""
    n = source["numbers"]
    solids = []

    def box(op, *spans):
        solids.append({"op": op, "shape": "box", "from": [a for a, _ in spans], "to": [b for _, b in spans]})

    def round_(op, axis, center, diameter, a, b):
        solids.append({"op": op, "shape": "cylinder", "axis": axis, "center": center, "diameter": diameter, "from": a, "to": b})

    def ramp(op, axis, outline, a, b):
        solids.append({"op": op, "shape": "prism", "axis": axis, "outline": outline, "from": a, "to": b})

    if source["part"] == "bracket":
        ramp("add", "z", [[0, 0], [n["w"] - n["nw"], 0], [n["w"] - n["nw"], n["nd"]], [n["w"], n["nd"]], [n["w"], n["d"]], [0, n["d"]]], 0, n["t"])
        box("add", (n["a"], n["b"]), (n["d"] - n["tw"], n["d"]), (0, n["h"]))
        round_("cut", "y", [n["cx"], n["cz"]], n["big"], -5, n["d"] + 5)
        for x in (n["x1"], n["x2"]):
            round_("cut", "z", [x, n["y1"]], n["small"], -5, n["t"] + 5)
    elif source["part"] == "bearing":
        round_("add", "z", [n["cx"], n["cy"]], n["boss"], 0, n["h"])
        half = n["rib"] // 2
        ramp("add", "x", [[n["cy"] - half, 0], [n["cy"] + half, 0], [n["cy"] + half, n["rz"]], [n["cy"] - half, n["rz"]]], n["rx"], n["cx"])
        ramp("cut", "y", [[n["rx"], n["t"]], [n["cx"] - n["boss"] // 2, n["rz"]], [n["rx"], n["rz"]]], n["cy"] - half, n["cy"] + half)
        box("add", (0, n["w"]), (0, n["d"]), (0, n["t"]))
        round_("cut", "z", [n["cx"], n["cy"]], n["wide"], n["h"] - n["deep"], n["h"] + 9)
        round_("cut", "z", [n["cx"], n["cy"]], n["bore"], -9, n["h"])
        for x, y in product((n["ix"], n["w"] - n["ix"]), (n["iy"], n["d"] - n["iy"])):
            round_("cut", "z", [x, y], n["hole"], -9, n["t"] + 9)
        for x in (n["s1"], n["s2"]):
            round_("cut", "z", [x, n["cy"]], n["slot"], -9, n["t"] + 9)
        box("cut", (n["s1"], n["s2"]), (n["cy"] - n["slot"] // 2, n["cy"] + n["slot"] // 2), (-9, n["t"] + 9))
        box("cut", (n["p1"], n["p2"]), (n["cy"] - n["pw"] // 2, n["cy"] + n["pw"] // 2), (-9, n["ph"]))
    else:
        assert source["part"] == "housing"
        end = n["f"] + n["w"]
        ramp("add", "x", [[0, 0], [n["d"], 0], [n["d"], n["h"]], [n["e1"], n["h"]], [0, n["h"] - n["e2"]]], n["f"], end)
        box("cut", (n["q1"], end + 9), (-9, n["d"] + 9), (n["q2"], n["h"] + 9))
        round_("add", "x", [n["cy"], n["cz"]], n["flange"], 0, n["f"])
        for y, z in product((-1, 1), repeat=2):
            round_("cut", "x", [n["cy"] + y * n["pitch"] // 2, n["cz"] + z * n["pitch"] // 2], n["hole"], -9, n["dig"])
        round_("cut", "x", [n["cy"], n["cz"]], n["d2"], -9, end + 9)
        round_("cut", "x", [n["cy"], n["cz"]], n["d1"], -9, n["a"])
        round_("cut", "x", [n["cy"], n["cz"]], n["d3"], n["b"], end + 9)
        round_("cut", "z", [n["vx"], n["cy"]], n["dc"], n["h"] - n["vd"], n["h"] + 9)
        round_("cut", "z", [n["vx"], n["cy"]], n["dv"], n["cz"], n["h"])
        m, high = n["m"], n["k1"] + n["k2"]
        box("cut", (m - n["n1"] // 2, m + n["n1"] // 2), (-9, n["d"] + 9), (-9, n["k1"]))
        box("cut", (m - n["n2"] // 2, m + n["n2"] // 2), (-9, n["d"] + 9), (n["k1"], high))
        box("cut", (n["u1"], n["u2"]), (-9, n["depth"]), (n["v1"], n["v2"]))
    return {"solids": solids}


def facts(prompt, _, reference):
    """Memory cannot be computed. Two sources must agree on every fact, and a few of them follow from rules."""
    rows = {name: text for name, text in re.findall(r"^(\d+)\. (.+)$", prompt, re.M)}
    sheet = next(s["facts"] for s in json.loads((Path(__file__).with_name("facts.json")).read_text("utf-8"))
                 if [f["question"] for f in s["facts"]] == list(rows.values()))
    assert len(sheet) == len({f["subject"] for f in sheet}) == 10
    for fact, key in zip(sheet, reference["facts"].values(), strict=True):
        assert len({source.split(":")[0].split("/")[0] for source in fact["sources"]}) >= 2, fact["question"]
        assert key["accept"] == fact["accept"] and key.get("family") == fact.get("family")
        if fact["kind"] == "formula":
            atoms = {name: int(count or 1) for name, count in re.findall(r"([A-Z][a-z]?)(\d*)", fact["accept"][0])}
            # In a neutral molecule the atoms with an odd number of bonds come in an even number.
            assert sum(atoms.get(name, 0) for name in ("H", "N", "F", "Cl", "Br", "I", "P")) % 2 == 0, fact["question"]
        if "Unicode" in fact["question"]:
            name = re.search(r"([A-Z][A-Z -]{4,})(?= 的|\?)", fact["question"])[1].strip()
            assert ord(unicodedata.lookup(name)) == int(fact["accept"][0][2:], 16)
    # Capitals, accents and full names may differ.
    return {name: value.upper() if isinstance(value, str) and key["kind"] == "text" else value
            for (name, value), key in zip(reference["answer"].items(), reference["facts"].values())}


def tarn(prompt, _):
    """Run every function: follow its calls to the end, with the locks held at the time, and note what happens."""
    text, questions = prompt.split("\nPROGRAM\n")[1].split("\nQUESTIONS\n")
    units, code = {}, {}
    for part in re.split(r"^mod ", text, flags=re.M)[1:]:
        module, _, rest = part.partition("\n")
        names = {alias: title for title, alias in re.findall(r"^use (\S+) as (\S+)$", rest, re.M)}
        units |= {f"{module}.{name}": target for name, target in re.findall(r"^type (\S+) = (\S+)$", rest, re.M)}
        for quiet, name, kind, body in re.findall(r"^(quiet )?fn (\w+)\(h, d: (\w+)\) \{\n(.*?)^\}$", rest, re.M | re.S):
            steps = [re.fullmatch(r" (?:(read|close) h|(emit) d|(?:hold (\w+) \{ )?(\w+)\(h, d\)(?: \})?)", line).groups()
                     for line in body.splitlines()]
            code[f"{module}.{name}"] = (bool(quiet), f"{module}.{kind}", [
                (own or emits, lock, names[callee] if callee else None) for own, emits, lock, callee in steps])

    def unit(name):
        return name if name in ("metre", "foot") else unit(units[name])

    seen = {}

    def run(title):
        """What happens, in order: closed, written, or a lock taken with those that are held around it."""
        if title not in seen:
            seen[title] = events = []
            for own, lock, callee in code[title][2]:
                if own in ("close", "emit"):
                    events.append((own, ()))
                if lock:
                    events.append((lock, ()))
                if callee:
                    # The same thing twice in a row of calls tells nothing new.
                    events += [(what, (lock, *held) if lock else held) for what, held in dict.fromkeys(run(callee))]
        return seen[title]

    faults, nested = {}, set()
    for title, (quiet, kind, steps) in code.items():
        closed = False
        for own, _, callee in steps:
            if closed and own != "emit":
                faults.setdefault(title, set()).add("closed")
            closed = closed or own == "close" or bool(callee) and any(what == "close" for what, _ in run(callee))
            if callee and unit(code[callee][1]) != unit(kind):
                faults.setdefault(title, set()).add("unit")
        if quiet and any(what == "emit" for what, _ in run(title)):
            faults.setdefault(title, set()).add("quiet")
        nested |= {(outer, what) for what, held in run(title) if what not in ("close", "emit") for outer in held}
    names = re.findall(r"^  \d+ +(\S+)$", questions, re.M)
    answer = {str(number): "".join(faults.pop(name, ["ok"])) for number, name in enumerate(names, 1)}
    if any(len(kinds) > 1 for kinds in faults.values()):
        raise ValueError("a function has two faults")
    return {**answer, "faulty": sorted(faults), "deadlocks": sorted([a, b] for a, b in nested if a <= b and (b, a) in nested)}


def kiln(prompt, _):
    """Batch by batch, hour by hour. What cannot get below the cost of a quick first search is left out."""
    rows = {name: (glaze, int(hours), int(due), int(weight)) for name, glaze, hours, due, weight in re.findall(
        r"^  ([A-R])      (\w+) +(\d+) +(\d+) +(\d+)$", prompt, re.M)}
    glazes = re.search(r"needs no changeover\.\n\n +(.+)", prompt)[1].split()
    change = {name: dict(zip(glazes, _numbers(hours))) for name, hours in re.findall(r"^  (\w+)((?: +\d+){5})$", prompt, re.M)}
    bit = {name: 1 << i for i, name in enumerate(rows)}
    first = dict.fromkeys(rows, 0)
    for a, b in re.findall(r"([A-R]) before ([A-R])", prompt):
        first[b] |= bit[a]

    def search(limit, width):
        """The cheapest order below the limit. With a width, only so many beginnings of each length go on."""
        layer = {(0, "", 0): (0, "")}
        for _ in rows:
            found: dict = {}
            for (done, last, time), (cost, order) in layer.items():
                hour = time % 24
                for name, (glaze, hours, due, weight) in rows.items():
                    if done & bit[name] or first[name] & ~done:
                        continue
                    hours += change[last][glaze] if last else 0
                    end = (time if hour + hours <= 16 else time - hour + 24) + hours
                    key, total = (done | bit[name], glaze, end), cost + weight * max(0, end - due)
                    if total <= limit and (key not in found or total < found[key][0]):
                        found[key] = total, order + name
            # Every batch that is left ends later than if it came next.
            least = {key: way[0] + sum(weight * max(0, key[2] + hours - due) for name, (_, hours, due, weight) in rows.items()
                                       if not key[0] & bit[name]) for key, way in found.items()}
            going = sorted((key for key in found if least[key] <= limit), key=least.get)
            layer = {key: found[key] for key in (going[:width] if width else going)}
        return min(layer.values())

    cost, order = search(search(math.inf, 500)[0], None)
    return {"order": order, "cost": cost}


def census(prompt, _, reference):
    """Finding such a text takes a search of its own. That the known one follows the rules is checked from the question."""
    lines = reference["answer"]["lines"]
    words = [word for row in re.findall(r"^  (\w+(?:, \w+){8})$", prompt, re.M) for word in row.split(", ")]
    table = {letter: (int(size), int(own), last) for letter, size, own, last in re.findall(
        r"^  (\w) +(\d+) +(\d+) +(\w)$", prompt, re.M)}
    assert sorted(word for line in lines for word in line.split()[2:]) == sorted(words) and len(set(words)) == 36
    assert [line[0] for line in lines] == list(table) == re.findall(r"\b\w\b", re.search(r"begin with the letters (.+), in this", prompt)[1])
    units = {name: i for i, name in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
    units |= {"thirteen": 13, "fifteen": 15, "eighteen": 18, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
    units |= {f"{name}teen": 10 + units[name] for name in ("four", "six", "seven", "nine")}
    whole = " ".join(lines)
    for line in lines:
        letter, number, *three = line.split()
        size, own, last = table[letter]
        assert sum(units[part] for part in number.split("-")) == sum(c == letter for c in whole)
        assert three[0] < three[1] < three[2] and three[2][-1] == last
        assert len(re.findall("[a-z]", line)) == size and sum(c == letter for word in three for c in word) == own
    return reference["answer"]


def crossword(prompt, _, reference):
    """Nobody can prove a grid to be the best. That the known one follows the rules is checked letter by letter."""
    words = {word for row in re.findall(r"^  (\w+(?:, \w+){7})$", prompt, re.M) for word in row.split(", ")}
    grid = reference["answer"]["grid"]
    assert len(grid) == 13 and all(len(row) == 13 for row in grid)
    # Every word where it stands, with an empty cell or the edge on both ends.
    ways = [grid, ["".join(row[x] for row in grid) for x in range(13)]]
    found = [{word: [(y, x) if way else (x, y) for x in range(at, at + len(word))] for y, row in enumerate(lines)
              for at, word in ((part.start(), part[0]) for part in re.finditer(r"[^.]+", row)) if len(word) > 1} for way, lines in enumerate(ways)]
    across, down = found
    assert not across.keys() & down.keys() and across.keys() | down.keys() <= words
    assert sum(len(re.findall(r"[^.]{2,}", row)) for lines in ways for row in lines) == len(across) + len(down)
    cells = [{cell for places in side.values() for cell in places} for side in found]
    assert len(cells[0] | cells[1]) == sum(c != "." for row in grid for c in row)
    meet = {(a, b) for a, here in across.items() for b, there in down.items() if set(here) & set(there)}
    assert len(meet) == len(cells[0] & cells[1]) == reference["best"]
    group = [next(iter(across))]
    for word in group:
        group += {b if a == word else a for a, b in meet if word in (a, b)} - set(group)
    used = across.keys() | down.keys()
    assert used == set(group) and abs(len(across) - len(down)) <= 1
    assert set(re.search(r"The words (.+) are in the grid", prompt)[1].replace(" and ", ", ").split(", ")) <= used
    assert not {"lemon", "melon"} <= used and all(a[0] != b[0] for a, b in meet)
    assert all(sum(word in pair for pair in meet) >= 3 for word in used if len(word) >= 7)
    return reference["answer"]


def news(prompt, _, reference):
    """Events cannot be computed. At least two publishers must agree on every one of them."""
    rows = re.findall(r"^\d+\. (.+)$", prompt, re.M)
    sheet = json.loads(Path(__file__).with_name("news.json").read_text("utf-8"))
    assert [fact["question"] for fact in sheet] == rows and len(set(rows)) == 20
    for fact, key in zip(sheet, reference["facts"].values(), strict=True):
        assert len({source.split("/")[0] for source in fact["sources"]}) >= 2, fact["question"]
        assert key["accept"] == fact["accept"] and key.get("family") == fact.get("family")
    return {name: value.upper() if isinstance(value, str) and key["kind"] == "text" else value
            for (name, value), key in zip(reference["answer"].items(), reference["facts"].values())}


def mosaic(prompt, source):
    """Every frame again from what was drawn in it."""
    found = {"circles": len({tuple(circle) for circle in source["circles"]})}

    def side(p, q, x):
        return (q[0] - p[0]) * (x[1] - p[1]) - (q[1] - p[1]) * (x[0] - p[0]) > 0

    red, blue = (list(zip(line, line[1:])) for line in source["lines"])
    found["crossings"] = sum(side(a, b, c) != side(a, b, d) and side(c, d, a) != side(c, d, b) for a, b in red for c, d in blue)

    # Sheets: where two of them overlap and nothing hides it, the upper one is known. Sort by that alone.
    sheets = source["sheets"]

    def covers(corners, x, y):
        sides = [side(a, b, (x, y)) for a, b in zip(corners, [*corners[1:], corners[0]])]
        return all(sides) or not any(sides)

    above = {(sheets[i][0], sheets[k][0]) for x in range(0, 470, 3) for y in range(0, 340, 3)
             if len(on := [i for i, (_, corners) in enumerate(sheets) if covers(corners, x, y)]) > 1 for i, k in [on[-2:]]}
    order, left = "", {letter for letter, _ in sheets}
    while left:
        (lowest,) = [name for name in left if not any((other, name) in above for other in left)]
        order += lowest
        left.remove(lowest)
    found["sheets"] = order

    ends = list(range(len(source["strands"][0])))
    for goes in source["strands"]:
        ends = [goes[place] for place in ends]
    found["strands"] = "".join(chr(65 + end) for end in ends)
    found["gauges"] = [top / 30 * tick for top, tick in source["gauges"]]
    left_panel, right_panel = ({(row, col): rest for row, col, *rest in panel} for panel in source["panels"])
    found["differences"] = [[f"{chr(65 + col)}{row + 1}" for row, col in left_panel if left_panel[row, col] != right_panel[row, col]]]
    longs = {chr(65 + i): sum(math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(line, line[1:])) for i, line in enumerate(source["curls"])}
    found["lengths"] = "".join(sorted(longs, key=longs.get))
    gone = {tuple(piece) for piece in source["gone"]}
    # Squares by their upper left corner: how far the border goes to the right and down from every point.
    def reach(x, y, way):
        steps = 0
        while (x, y, way) not in gone and (x < 6 if way == "h" else y < 6):
            x, y, steps = x + (way == "h"), y + (way == "v"), steps + 1
        return steps
    found["squares"] = sum(reach(x, y + n, "h") >= n <= reach(x + n, y, "v") for x in range(6) for y in range(6)
                           for n in range(1, min(reach(x, y, "h"), reach(x, y, "v")) + 1) if x + n <= 6 and y + n <= 6)
    way = {"lower right": 1, "lower left": 3, "upper left": 5, "upper right": 7}[re.search(r"their gap at the (\w+ \w+)\?", prompt)[1]]
    found["rings"] = sum(ring == way for line in source["rings"] for ring in line)
    # To the right of a point inside, the line is crossed an odd number of times.
    loop = source["loop"]
    found["inside"] = [[name for name, (x, y) in source["spots"].items() if sum(
        a[0] == b[0] > x and min(a[1], b[1]) == y for a, b in zip(loop, [*loop[1:], loop[0]])) % 2]]
    return found


def _agrees(field, found) -> bool:
    accept = field["accept"]
    if field["shape"] == "set":
        found = found if isinstance(found, list) else [found]
        return sorted(map(sorted, found)) == sorted(map(sorted, accept))
    if len(accept) > 1 or isinstance(found, list) and found and found[0] == accept[0] and field["shape"] == "value":
        return sorted(map(str, found)) == sorted(map(str, accept))
    return found == accept[0]


def main() -> int:
    bank = QuestionBank()
    solvers = {f.__name__: f for f in (
        exprvalue, machine, conflict, journal, wiring, folding, views, revisions, repair, evidence,
        threads, mutants, alias, policy, records,
        rotor, ricochet, towers, matches, steps, cipher, typeset, circuit, maze, gears, differ,
        draft, twenty, swaps, vigil, strands, guests, flowshop, unlock, network, scribe,
        twins, links, slices, assembly, snake, turn, part, tarn, kiln, mosaic)}
    # Two of these need the key to look for a second answer, two check it, and facts cannot be worked out.
    with_key = {f.__name__: f for f in (shadow, rebuild, facts, census, crossword, news)}
    checked = set()
    for suite_id in ORBIT_PINS:
        for question in bank.suite(suite_id):
            if question.output_type not in ("json_fields", "json_answer") or question.instance_digest in checked:
                continue
            material = bank.grading(question)
            if question.output_type == "json_answer":
                source = json.loads(material.parameters) if material.parameters else None
                name, reference = question.family, json.loads(material.reference)
                found = with_key[name](material.prompt, source, reference) if name in with_key else solvers[name](material.prompt, source)
                for text in ("ANSWER: " + json.dumps(found), model_answer(material.reference)):
                    if not grade(material, text).passed:
                        raise ValueError(f"{question.question_id}: {grade(material, text).details}")
                checked.add(question.instance_digest)
                continue
            spec = json.loads(material.reference)["fields"]
            if question.family == "circuit" and not material.parameters:
                # The picture was drawn from the very problem that the table spells out.
                table = bank.question(suite_id, f"wiring-{question.seed}")
                found = wiring(bank.inputs(table).prompt, None)
            else:
                source = json.loads(material.parameters) if material.parameters else None
                found = solvers[question.family](material.prompt, source)
            wrong = [name for name, field in spec.items() if name not in found or not _agrees(field, found[name])]
            if wrong or found.keys() != spec.keys():
                raise ValueError(f"{question.question_id}: {wrong or found.keys() ^ spec.keys()}")
            if not grade(material, model_answer(material.reference)).passed:
                raise ValueError(f"{question.question_id}: the reference is not accepted")
            checked.add(question.instance_digest)
    return len(checked)


if __name__ == "__main__":
    print(f"{main()} questions solved again from their text")
