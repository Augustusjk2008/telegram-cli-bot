"""Permission Handbook: which rule decides a request, when several fit and the situation keeps changing."""

from __future__ import annotations

from collections import Counter

from .item import HARD, Item, chosen, each, ending, rng

PEOPLE = ("Ana", "Ben", "Cleo", "Dev", "Emil")
ROLES = ("lead", "editor", "guest")
ACTIONS = ("read", "write", "run")
PATTERNS = ("**", "src/**", "src/*", "src/core/**", "src/core/*", "src/*/api.py", "src/core/api.py", "docs/**",
            "docs/draft/**", "docs/*/plan.md", "config/*", "config/keys.env", "*/draft/**", "*/core/*")
PATHS = ("src/main.py", "src/core/api.py", "src/core/db/store.py", "src/web/api.py", "src/core/util.py",
         "docs/guide.md", "docs/draft/plan.md", "docs/draft/old/plan.md", "config/app.json", "config/keys.env")
STRICT = {"deny": 0, "ask": 1, "allow": 2}


def clock(minute: int) -> str:
    return f"{minute // 60:02}:{minute % 60:02}"


def fits(pattern: str, path: str) -> bool:
    wanted, parts = pattern.split("/"), path.split("/")
    if wanted[-1] == "**":
        wanted = wanted[:-1]
        if len(parts) <= len(wanted):
            return False
        parts = parts[:len(wanted)]
    return len(wanted) == len(parts) and all(w in ("*", p) for w, p in zip(wanted, parts))


def situation(events, start, minute):
    roles, freeze, gone, approvals = dict(start), False, set(), []
    for at, kind, *rest in events:
        if at > minute:
            break
        if kind == "role":
            roles[rest[0]] = rest[1]
        elif kind == "freeze":
            freeze = rest[0]
        elif kind == "withdraw":
            gone.add(rest[0])
        else:
            who, action, path = rest
            if roles[who] == "lead":
                approvals.append((at, who, action, path))
    return roles, freeze, gone, approvals


def decide(rules, events, start, request, without=None) -> tuple[str, str, bool]:
    """The decision, the rule behind it, and whether an approval turned it."""
    minute, who, action, path = request
    roles, freeze, gone, approvals = situation(events, start, minute)
    role = roles[who]
    left = [rule for rule in rules
            if rule["n"] not in gone and rule["n"] != without
            and rule["role"] in ("any", role, "editor" if role == "lead" else role)
            and rule["action"] in ("any", action) and fits(rule["path"], path)
            and rule["mark"] != ("no freeze" if freeze else "freeze")]
    if any(rule["mark"] == "override" for rule in left):
        left = [rule for rule in left if rule["mark"] == "override"]
    if not left:
        effect, name = "ask", "none"
    else:
        for key in (lambda x: sum(p not in ("*", "**") for p in x["path"].split("/")), lambda x: x["role"] == role,
                    lambda x: x["action"] == action, lambda x: -STRICT[x["effect"]]):
            best = max(map(key, left))
            left = [rule for rule in left if key(rule) == best]
        rule = min(left, key=lambda x: x["n"])
        effect, name = rule["effect"], f"R{rule['n']}"
    turned = effect == "ask" and any(a == action and p == path and w != who and 0 < minute - at <= 60
                                     for at, w, a, p in approvals)
    return "allow" if turned else effect, name, turned


def _rule(r, number) -> dict:
    return {
        "n": number, "effect": r.choices(("allow", "ask", "deny"), (4, 4, 3))[0],
        "role": r.choices(("any", *ROLES), (4, 2, 4, 2))[0], "action": r.choices(("any", *ACTIONS), (3, 2, 4, 2))[0],
        "path": r.choice(PATTERNS), "mark": r.choices(("", "override", "freeze", "no freeze"), (8, 1.2, 2, 2))[0],
    }


def _day(r, requests: int, people, count: int):
    """Events and requests at different minutes between nine and noon."""
    start = dict(zip(people, ["lead", "editor", "guest", r.choice(("lead", "editor")), "editor"]))
    minutes = sorted(r.sample(range(545, 720), requests + 8))
    kinds = ["request"] * requests + ["role", "role", "freeze", "freeze", "withdraw", "approve", "approve", "approve"]
    r.shuffle(kinds)
    wanted = [(minute, r.choice(people), r.choices(ACTIONS, (2, 4, 2))[0], r.choice(PATHS))
              for minute, kind in zip(minutes, kinds) if kind == "request"]
    events, frozen = [], False
    changing = r.sample(people, 2)
    for minute, kind in zip(minutes, kinds):
        if kind == "role":
            who = changing.pop()
            events.append((minute, "role", who, r.choice([role for role in ROLES if role != start[who]])))
        elif kind == "freeze":
            frozen = not frozen
            events.append((minute, "freeze", frozen))
        elif kind == "withdraw":
            events.append((minute, "withdraw", r.randint(1, count)))
        elif kind == "approve":
            _, who, action, path = r.choice(wanted)
            events.append((minute, "approve", r.choice([p for p in people if p != who]), action, path))
    return start, events, wanted


def _says(event) -> str:
    kind, *rest = event[1:]
    return {
        "role": lambda: f"{rest[0]} becomes {rest[1]}", "freeze": lambda: f"a freeze {'begins' if rest[0] else 'ends'}",
        "withdraw": lambda: f"R{rest[0]} is withdrawn", "approve": lambda: f"{rest[0]} approves: {rest[1]} {rest[2]}",
    }[kind]()


def _wishes(rules, start, events, requests, limit) -> tuple[int, dict]:
    """How many of the wishes for a good question are open, and its answers. Gives up above the limit."""
    found = [decide(rules, events, start, q) for q in requests]
    decisions, names = [f[0] for f in found], [f[1] for f in found]
    marks = {f"R{x['n']}": x["mark"] for x in rules}
    approvals = [e for e in events if e[1] == "approve"]
    in_vain = any(d == "ask" and any(e[3:] == q[2:] and e[0] < q[0] for e in approvals)
                  for d, q in zip(decisions, requests))
    counts = Counter(decisions)
    missing = (
        sum(max(0, 2 - counts[d]) for d in STRICT) + max(0, min(9, len(requests) - 2) - len(set(names)))
        + max(0, names.count("none") - 1) + (not any(f[2] for f in found)) + (not in_vain)
        + (not any(marks.get(n) == "override" for n in names)) + (not any("freeze" in marks.get(n, "") for n in names))
    )
    if missing > limit:
        return missing, {}
    # What somebody gets who skips one part of the handbook has to be wrong somewhere.
    unmarked = [{**x, "mark": ""} for x in rules]
    for rules2, events2 in ((unmarked, events), (rules, [])):
        missing += max(0, 3 - sum(decide(rules2, events2, start, q)[:2] != f[:2] for q, f in zip(requests, found)))
    changed = {name: [i for i, (q, d) in enumerate(zip(requests, decisions), 1)
                      if decide(rules, events, start, q, int(name[1:]))[0] != d] for name in sorted(set(names) - {"none"})}
    without = max(changed, key=lambda name: len(changed[name]), default=None)
    missing += max(0, 2 - len(changed.get(without, ())))
    return missing, {"decisions": decisions, "rules": names, "without": without, "changed": changed.get(without, [])}


def _different(rules) -> int:
    return len({(x["role"], x["action"], x["path"], x["mark"]) for x in rules})


def make(seed: int) -> Item:
    r = rng("policy", seed)
    count, asked = (26, 14) if seed == HARD["policy"] else ((12, 8), (14, 8), (16, 9), (18, 10))[seed % 4]
    people = PEOPLE[:4 if seed % 4 < 2 and seed != HARD["policy"] else 5]
    rules, day = [_rule(r, n) for n in range(1, count + 1)], _day(r, asked, people, count)
    missing, answer = _wishes(rules, *day, 99)
    while missing or _different(rules) < count:
        # Change one rule, or the whole day, and keep what is not worse.
        rules2, day2 = list(rules), day
        if r.random() < 0.8:
            at = r.randrange(count)
            rules2[at] = _rule(r, at + 1)
        else:
            day2 = _day(r, asked, people, count)
        # Two rules with the same conditions are not wanted. A few may be left from the start.
        if _different(rules2) < count and _different(rules2) <= _different(rules):
            continue
        missing2, answer2 = _wishes(rules2, *day2, missing)
        if missing2 <= missing:
            rules, day, missing, answer = rules2, day2, missing2, answer2
    start, events, requests = day
    without, changed = answer["without"], answer["changed"]
    table = "\n".join(f"  R{x['n']:<3} {x['effect']:<6} {x['role']:<7} {x['action']:<6} {x['path']:<16} {x['mark']}".rstrip()
                      for x in rules)
    day = sorted([(e[0], _says(e)) for e in events]
                 + [(q[0], f"Q{i}: {q[1]} wants to {q[2]} {q[3]}") for i, q in enumerate(requests, 1)])
    prompt = f"""A team lets a program decide which requests of its members are allowed. This is its handbook:

1. A rule fits a request if its role, its action and its path all fit. "any" fits every role or every action. In a path, * stands for exactly one part between slashes, and ** at the end stands for one or more parts.
2. What counts is the role that a person has at the time of the request. Rules for editors also fit leads, but rules for leads do not fit editors.
3. A rule marked "freeze" exists only while a freeze is on. A rule marked "no freeze" exists only while no freeze is on.
4. If at least one of the fitting rules is marked "override", all fitting rules without this mark are dropped.
5. Of the rules that are left, only those whose path has the most fixed parts stay. Fixed parts are all parts other than * and **.
6. If several are left and some of them name exactly the person's role, only those stay.
7. If several are left and some of them name exactly the requested action, only those stay.
8. If several are left, deny beats ask, and ask beats allow. If several with the winning decision are left, the one with the lowest number is the deciding rule.
9. If no rule fits, the decision is ask and the deciding rule is "none".
10. If the decision would be ask, it becomes allow when somebody else has approved the same action on exactly the same path at most 60 minutes earlier and was a lead when approving. The deciding rule stays the same.

The rules, with number, decision, role, action, path and mark:

{table}

At 09:00 the roles are: {', '.join(f'{who} {role}' for who, role in start.items())}. No freeze is on. Then this happens:

""" + "\n".join(f"  {clock(minute)}  {text}" for minute, text in day) + f"""

A withdrawn rule no longer exists from that minute on. Requests change nothing.

1. decisions: give the decision for each request from Q1 to Q{asked}, in this order.
2. rules: give the deciding rule for each request from Q1 to Q{asked}, in this order.
3. changed: suppose that {without} had never existed. Which requests would get a different decision?""" + ending(
        {"decisions": ["allow", "deny"], "rules": ["R1", "none"], "changed": ["Q1", "Q2"]})
    return Item(prompt, {"decisions": each(answer["decisions"]), "rules": each(answer["rules"]), "changed": chosen([f"Q{i}" for i in changed])})
