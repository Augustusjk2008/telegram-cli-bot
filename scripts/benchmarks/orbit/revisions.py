"""Changing Requirements: a specification, many messages about it, and rules about whose word counts."""

from __future__ import annotations

from .item import HARD, Item, chosen, ending, rng, value

RANK = {"Mara": 3, "Theo": 2, "Ines": 1, "Omar": 1}
NUMBERS = {"retries": (2, 9), "timeout": (20, 90), "workers": (2, 16), "batch": (10, 80), "cache": (64, 256)}
WORDS = {"mode": ("fast", "safe", "dry"), "log": ("quiet", "normal", "verbose"),
         "region": ("north", "south", "west"), "backup": ("on", "off")}


def withdrawn(messages) -> tuple[set, set]:
    """Which messages count as never sent, and which withdrawals are refused. The last word comes first."""
    gone: set[int] = set()
    refused: set[int] = set()
    for number, author, op in reversed(messages):
        if op[0] != "withdraw" or number in gone:
            continue
        target = messages[op[1] - 1][1]
        if author == target or RANK[author] > RANK[target]:
            gone.add(op[1])
        else:
            refused.add(number)
    return gone, refused


def settle(start, messages):
    gone, refused = withdrawn(messages)
    values, setter = dict(start), dict.fromkeys(start, 0)
    ties: dict[str, tuple] = {}
    locked: set[str] = set()

    def update():
        for key, (source, factor) in ties.items():
            values[key] = values[source] * factor

    for number, author, op in messages:
        if number in gone or op[0] == "withdraw":
            continue
        kind, key = op[0], op[1]
        if kind in ("lock", "unlock"):
            (locked.add if kind == "lock" else locked.discard)(key)
            continue
        if kind == "if":
            if values[key] != op[2]:
                continue
            key = op[3]
        if RANK[author] < setter[key] or key in locked and author != "Mara":
            refused.add(number)
            continue
        if kind == "tie":
            ties[key] = op[2], op[3]
        else:
            new = {"set": lambda: op[2], "change": lambda: values[key] + op[2], "if": lambda: op[4]}[kind]()
            ties.pop(key, None)
            values[key] = new
        setter[key] = RANK[author]
        update()
    return values, refused, gone


def text(number, author, op) -> str:
    kind = op[0]
    if kind == "set":
        body = f"Set {op[1]} to {op[2]}."
    elif kind == "change":
        body = f"{'Raise' if op[2] > 0 else 'Lower'} {op[1]} by {abs(op[2])}."
    elif kind == "if":
        body = f"If {op[1]} is {op[2]} at this point, set {op[3]} to {op[4]}."
    elif kind == "tie":
        body = f"From now on, {op[1]} is always {op[3]} times {op[2]}."
    elif kind == "lock":
        body = f"Lock {op[1]}."
    elif kind == "unlock":
        body = f"Unlock {op[1]}."
    else:
        body = f"Withdraw message {op[1]}."
    return f"{number:2}. {author}: {body}"


def _messages(r, count, start):
    messages = []
    for number in range(1, count + 1):
        author = r.choices(list(RANK), [2, 3, 3, 3])[0]
        kind = r.choices(["set", "change", "if", "tie", "lock", "withdraw"], [6, 5, 3, 1.5, 1.5, 3 if number > 4 else 0])[0]
        numeric, word = r.choice(list(NUMBERS)), r.choice(list(WORDS))
        locked = [m[2][1] for m in messages if m[2][0] == "lock"]
        if kind == "set":
            key = r.choice([numeric, word])
            op = ("set", key, r.randint(*NUMBERS[key]) if key in NUMBERS else r.choice(WORDS[key]))
        elif kind == "change":
            low, high = NUMBERS[numeric]
            op = ("change", numeric, r.choice([1, 1, -1]) * max(1, r.randint(1, (high - low) // 4 + 1)))
        elif kind == "if":
            other = r.choice([k for k in (*NUMBERS, *WORDS) if k != word])
            op = ("if", word, r.choice(WORDS[word]), other,
                  r.randint(*NUMBERS[other]) if other in NUMBERS else r.choice(WORDS[other]))
        elif kind == "tie":
            source = r.choice([k for k in NUMBERS if k != numeric])
            if any(m[2][0] == "tie" for m in messages):
                op = ("change", source, r.randint(1, 5))
            else:
                op = ("tie", numeric, source, r.randint(2, 4))
        elif kind == "lock":
            author = "Mara"
            op = ("unlock", locked[0]) if locked and r.random() < 0.6 else ("lock", r.choice([numeric, word]))
        else:
            candidates = [m[0] for m in messages if m[2][0] not in ("lock", "unlock")]
            back = [m[0] for m in messages if m[2][0] == "withdraw"]
            op = ("withdraw", r.choice(back) if back and r.random() < 0.5 else r.choice(candidates))
        messages.append((number, author, op))
    return messages


def make(seed: int) -> Item:
    r = rng("revisions", seed)
    count = 44 if seed == HARD["revisions"] else (16, 20, 24)[seed % 3]
    start = {**{k: r.randint(*v) for k, v in NUMBERS.items()}, **{k: r.choice(v) for k, v in WORDS.items()}}
    while True:
        messages = _messages(r, count, start)
        values, refused, gone = settle(start, messages)
        kinds = [m[2][0] for m in messages]
        twice = any(m[2][0] == "withdraw" and messages[m[2][1] - 1][2][0] == "withdraw" and m[0] not in refused | gone
                    for m in messages)
        naive = dict(start)
        for _, _, op in messages:
            if op[0] == "set":
                naive[op[1]] = op[2]
            elif op[0] == "change":
                naive[op[1]] += op[2]
        # Reading only the last mention of a setting has to go wrong often.
        if (twice and 4 <= len(refused) <= (16 if seed == HARD["revisions"] else 7) and "tie" in kinds and "lock" in kinds and "unlock" in kinds
                and kinds.count("if") >= 2 and sum(naive[k] != values[k] for k in values) >= 4
                and all(v > 0 for v in values.values() if isinstance(v, int))
                and sum(values[k] != start[k] for k in values) >= 6):
            break
    listed = "\n".join(f"  {k} = {v}" for k, v in start.items())
    prompt = f"""A service starts with these settings:

{listed}

The team then sends numbered messages, in this order:

{chr(10).join(text(*m) for m in messages)}

Rules
- Mara ranks above Theo. Theo ranks above Ines and Omar, who have the same rank.
- Messages take effect in their order. "Raise", "lower" and "if" look at the values at that point.
- A message that would change a setting is refused if the last accepted message that changed this setting came from someone of a higher rank. The starting values can be changed by everybody.
- While a setting is locked, every change to it by anyone except Mara is refused. Locking and unlocking are not changes.
- If the condition of an "if" message does not hold, the message has no effect and is not refused. If it holds, the message counts as a change of the setting that it sets.
- "From now on, P is always N times Q" is a change of P. P then follows every later change of Q, without counting as changed again. This ends when a later accepted message changes P.
- A message may be withdrawn by its author or by someone of a higher rank. Otherwise the withdrawal is refused.
- A withdrawn message counts as never sent, and everything is worked out again without it. A withdrawal can itself be withdrawn, and the message it was about then counts again.

Give the final value of every setting. Also list the numbers of all messages that are refused in the final result. Withdrawn messages do not belong in this list.""" + ending(
        {**{k: 1 if k in NUMBERS else WORDS[k][0] for k in start}, "refused": [1, 2]})
    return Item(prompt, {**{k: value(v) for k, v in values.items()}, "refused": chosen(refused)})
