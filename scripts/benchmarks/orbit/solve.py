"""Solve every packaged question again, from its text alone and by other means than its generator.

    python -m scripts.benchmarks.orbit.solve

Nothing here is imported from a generator. A picture is replaced by the description that lies next to
its answer. Every accepted answer has to be found, and nothing else.
"""

from __future__ import annotations

import json
import math
import re
from itertools import combinations, permutations, product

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
        jobs, digits = re.findall(r"\b[A-G]\b", text), _numbers(text)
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
    weights = {k: int(v) for k, v in re.findall(r"([A-G])=(\d+)", prompt)}
    broken = {}
    for order in permutations("ABCDEFG"):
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
        exprvalue, machine, conflict, journal, wiring, folding, views, revisions, repair, evidence)}
    checked = 0
    for suite_id in ORBIT_PINS:
        for question in bank.suite(suite_id):
            if question.output_type != "json_fields":
                continue
            material = bank.grading(question)
            spec = json.loads(material.reference)["fields"]
            if question.family == "circuit":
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
            checked += 1
    return checked


if __name__ == "__main__":
    print(f"{main()} questions solved again from their text")
