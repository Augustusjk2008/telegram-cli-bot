"""Reversible Ledger: find two unreadable amounts from later balances, then replay the day with a change."""

from __future__ import annotations

from .item import Item, chosen, each, ending, listing, rng, value

ACCOUNTS = ("Amber", "Birch", "Cedar", "Dune")
PHASE = {"merge": 0, "deposit": 1, "reverse": 2}


def replay(opening, events, skip=()):
    """Balances, refused entries and holds after the last entry. Entries are (number, minute, kind, ...)."""
    balance = dict(opening)
    into: dict[str, str] = {}
    holds: dict[str, list] = {}
    done: dict[int, tuple] = {}
    refused = []

    def owner(name):
        while name in into:
            name = into[name]
        return name

    def free(name, minute):
        return balance[name] - sum(h[1] for h in holds.values() if h[0] == name and h[3] and minute < h[2])

    for event in sorted(events, key=lambda e: (e[1], PHASE.get(e[2], 3), e[0])):
        number, minute, kind, *args = event
        if number in skip:
            continue
        ok = True
        if kind == "merge":
            source, target = map(owner, args)
            balance[target] += balance.pop(source)
            into[source] = target
            for hold in holds.values():
                if hold[0] == source:
                    hold[0] = target
        elif kind == "deposit":
            balance[owner(args[0])] += args[1]
            done[number] = (None, args[0], args[1])
        elif kind == "transfer":
            source, target = owner(args[0]), owner(args[1])
            ok = free(source, minute) >= args[2]
            if ok:
                balance[source] -= args[2]
                balance[target] += args[2]
                done[number] = (args[0], args[1], args[2])
        elif kind == "hold":
            name, account, amount, until = args
            ok = free(owner(account), minute) >= amount
            holds[name] = [owner(account), amount, until, ok]
        elif kind == "settle":
            hold = holds.get(args[0])
            ok = bool(hold and hold[3] and minute < hold[2])
            if ok:
                balance[hold[0]] -= hold[1]
                hold[3] = False
        elif kind == "reverse":
            entry = done.get(args[0])
            ok = bool(entry) and free(owner(entry[1]), minute) >= entry[2]
            if ok:
                balance[owner(entry[1])] -= entry[2]
                if entry[0]:
                    balance[owner(entry[0])] += entry[2]
                del done[args[0]]
        if not ok:
            refused.append(number)
    return balance, refused


def text(event, unknown) -> str:
    number, minute, kind, *a = event
    clock = f"#{number:<2} 09:{minute:02d}  "
    amount = {number: name for name, number in unknown.items()}.get(number)
    if kind == "merge":
        return clock + f"merge {a[0]} into {a[1]}"
    if kind == "deposit":
        return clock + f"deposit {amount or a[1]} to {a[0]}"
    if kind == "transfer":
        return clock + f"transfer {amount or a[2]} from {a[0]} to {a[1]}"
    if kind == "hold":
        return clock + f"hold {a[0]}: {a[2]} on {a[1]} until 09:{a[3]:02d}"
    if kind == "settle":
        return clock + f"settle {a[0]}"
    return clock + f"reverse #{a[0]}"


def _events(r, count):
    minutes = sorted(r.choice(range(1, 56)) for _ in range(count))
    # Some entries share a minute, so the order inside a minute matters.
    for i in r.sample(range(1, count), 4):
        minutes[i] = minutes[i - 1]
    minutes.sort()
    events, letters, merged = [], iter("HJKLMN"), None
    merge_at = r.randrange(count // 2, count - 3)
    open_holds: list[str] = []
    for number, minute in enumerate(minutes, 1):
        kind = r.choices(["deposit", "transfer", "hold", "settle", "reverse"], [3, 6, 3, 2, 3])[0]
        if number == merge_at:
            merged = r.sample(ACCOUNTS, 2)
            events.append((number, minute, "merge", *merged))
            continue
        old = [e[0] for e in events if e[2] in ("deposit", "transfer")]
        if kind == "settle" and not open_holds or kind == "reverse" and not old:
            kind = "transfer"
        if kind == "deposit":
            events.append((number, minute, kind, r.choice(ACCOUNTS), r.randint(5, 60)))
        elif kind == "transfer":
            pair = r.sample(ACCOUNTS, 2)
            while merged and set(pair) == set(merged):
                pair = r.sample(ACCOUNTS, 2)
            events.append((number, minute, kind, *pair, r.randint(5, 70)))
        elif kind == "hold":
            name = next(letters, None)
            if name is None:
                return None
            open_holds.append(name)
            events.append((number, minute, kind, name, r.choice(ACCOUNTS), r.randint(10, 50), min(59, minute + r.randint(4, 20))))
        elif kind == "settle":
            events.append((number, minute, kind, open_holds.pop(r.randrange(len(open_holds)))))
        else:
            events.append((number, minute, kind, r.choice(old)))
    return events


def fill(events, unknown, amounts):
    """The same day with other amounts for the unreadable entries."""
    at = {unknown[name]: amount for name, amount in amounts.items()}
    return [(*e[:-1], at[e[0]]) if e[0] in at else e for e in events]


def make(seed: int) -> Item:
    r = rng("journal", seed)
    count = (14, 17, 20)[seed % 3]
    while True:
        opening = {name: r.randint(30, 90) for name in ACCOUNTS}
        events = _events(r, count)
        if not events:
            continue
        balance, refused = replay(opening, events)
        shared = [e for e in events if e[2] in ("deposit", "transfer")]
        early = [e[0] for e in shared if e[0] <= count // 2 and e[0] not in refused]
        if len(early) < 3 or not 3 <= len(refused) <= 5 or not any(events[n - 1][2] == "reverse" for n in refused):
            continue
        first, second = sorted(r.sample(early, 2))
        unknown = {"x": first, "y": second}
        true = {"x": events[first - 1][-1], "y": events[second - 1][-1]}
        # Two of the final balances are enough, together with the number of refused entries.
        shown = sorted(r.sample(sorted(balance), 2))
        fitting = []
        for x in range(1, 81):
            for y in range(1, 81):
                other, no = replay(opening, fill(events, unknown, {"x": x, "y": y}))
                if len(no) == len(refused) and all(other[name] == balance[name] for name in shown):
                    fitting.append((x, y))
            if len(fitting) > 1:
                break
        if fitting != [(true["x"], true["y"])]:
            continue
        changes = []
        # Reversing an entry that was never written is not covered by the rules.
        reversed_ = {e[3] for e in events if e[2] == "reverse"}
        for number in range(1, count):
            if events[number - 1][2] == "transfer" and number not in {*refused, *reversed_, first, second}:
                other, no = replay(opening, events, {number})
                if len(set(no) ^ set(refused)) >= 2:
                    changes.append((number, other))
        if changes:
            break
    without, after = r.choice(changes)
    rest = sorted(set(balance) - set(shown))
    gone = next(e[3] for e in events if e[2] == "merge")
    remaining = sorted(balance)
    ask = (f"the final balances of {listing(rest)} in this order" if len(rest) > 1
           else f"the final balance of {rest[0]} as a list with one number")
    log = "\n".join(text(e, unknown) for e in events)
    prompt = f"""A small bank keeps this journal for one day. Opening balances: {listing(f'{n} {b}' for n, b in opening.items())}.

{log}

Two amounts are unreadable and appear as x and y. Both are whole numbers from 1 to 80.

Rules
- The free amount of an account is its balance minus all holds that are active on it.
- A deposit is always accepted.
- A transfer or a hold is accepted only if the account that pays or is held has at least that amount free. Otherwise it is refused and changes nothing.
- An accepted hold is active from its own entry until just before the minute it ends. From that minute on it no longer counts.
- "settle H" pays out hold H: if H is active, its amount leaves the balance and the hold ends. If H was refused, has ended or was settled before, the entry is refused.
- "reverse #n" undoes an accepted deposit or transfer that has not been reversed yet: the receiving account gives the amount back, to the paying account in the case of a transfer. It is refused if the receiving account does not have that amount free, or if #n was refused or already reversed.
- "merge P into Q" moves the balance and the holds of P to Q. Every later mention of P, and every reversal of an earlier entry with P, then means Q. A merge is always accepted.
- Entries of the same minute are processed in this order: merges, deposits, reversals, and then all others. Within each group the smaller number comes first.

After the last entry, {listing(f'{n} holds {balance[n]}' for n in shown)}, and exactly {len(refused)} entries were refused.

Find x and y, the numbers of all refused entries, and {ask}. Then replay the day as if entry #{without} had never been written, with the same x and y, and give the final balances of {listing(remaining)} in this order.""" + ending(
        {"x": 1, "y": 1, "refused": [1, 2], "balances": [0] * len(rest), "replay": [0] * len(remaining)})
    assert gone not in balance
    return Item(prompt, {
        "x": value(true["x"]), "y": value(true["y"]), "refused": chosen(refused),
        "balances": each(balance[n] for n in rest), "replay": each(after[n] for n in remaining),
    })
