"""Independent oracles for the frozen programming questions. No code evaluation."""

from __future__ import annotations

from collections import Counter, defaultdict
import re


def _expression(source: str, table: dict) -> int | None:
    """Use an operator stack, separate from the original recursive parser."""
    values, operators = [], []

    def reduce_one():
        op = operators.pop()
        b = values.pop()
        if op == "~":
            values.append(-b % 10007)
        else:
            a = values.pop()
            result = {
                "+": a+b, "-": a-b, "*": a*b, "@": 3*a+b, "#": abs(a-b),
                "&": max(a, b) - min(a, b) % 7,
            }[op]
            values.append(result % 10007)

    needs_value = True
    for token in re.findall(r"[0-9]+|[^ ]", source):
        if needs_value:
            if token in ("~", "("):
                operators.append(token)
            elif token.isdecimal():
                values.append(int(token) % 10007)
                needs_value = False
            else:
                return None
        elif token == "!":
            values[-1] = sum(map(int, str(values[-1])))
        elif token == ")":
            while operators and operators[-1] != "(":
                reduce_one()
            if not operators:
                return None
            operators.pop()
        elif token in table:
            rank, assoc = table[token]
            while operators and operators[-1] != "(":
                prior = 4 if operators[-1] == "~" else table[operators[-1]][0]
                if prior < rank or (prior == rank and assoc == "right"):
                    break
                if prior == rank and assoc == "non":
                    return None
                reduce_one()
            operators.append(token)
            needs_value = True
        else:
            return None
    if needs_value or "(" in operators:
        return None
    while operators:
        reduce_one()
    return values[0]


def expression_outputs(prompt: str, inputs: list) -> list:
    levels = re.findall(r"level (\d)[^:\n]*: (.) and (.), (\w+)-associative", prompt)
    table = {op: (int(level), assoc) for level, a, b, assoc in levels for op in (a, b)}
    if len(table) != 6:
        raise ValueError("missing operator table")
    return [_expression(s, table) for s in inputs]


def ledger_outputs(prompt: str, inputs: list) -> list:
    def parameter(pattern):
        return int(re.search(pattern, prompt)[1])

    ttl = parameter(r"t < s \+ (\d+)")
    limit = parameter(r"available - n >= -(\d+)")
    daily = parameter(r"at most (\d+)")
    rate = parameter(r"n\*(\d+)/1000")

    def replay(events):
        # Reconstruct daily spending from the withdrawal journal. Transfers
        # clear undo history without resetting that journal.
        amounts = Counter()
        history = defaultdict(list)
        withdrawals = {}
        holds = {}
        flags = []
        for index, (t, op, key, *args) in enumerate(events):
            holds = {h: row for h, row in holds.items() if row[0] > t}

            def available(account):
                return amounts[account] - sum(n for _, owner, n in holds.values() if owner == account)

            accepted = False
            if op == "dep":
                amounts[key] += args[0]
                history[key].append((index, args[0]))
                accepted = True
            elif op == "wd":
                spent = sum(n for day, owner, n in withdrawals.values() if owner == key and day == t // 100)
                if spent + args[0] <= daily and args[0] <= available(key) + limit:
                    amounts[key] -= args[0]
                    withdrawals[index] = (t // 100, key, args[0])
                    history[key].append((index, -args[0]))
                    accepted = True
            elif op == "mv":
                dest, n = args
                charge = n + (n * rate + 999) // 1000
                if dest != key and charge <= available(key):
                    amounts[key] -= charge
                    amounts[dest] += n
                    history[key].clear()
                    history[dest].clear()
                    accepted = True
            elif op == "hold":
                owner, n = args
                if key not in holds and n <= available(owner):
                    holds[key] = (t + ttl, owner, n)
                    accepted = True
            elif op == "take" and key in holds and args[0] <= holds[key][2]:
                amounts[holds.pop(key)[1]] -= args[0]
                accepted = True
            elif op == "undo" and history[key]:
                old, delta = history[key][-1]
                if delta < 0 or delta <= available(key) + limit:
                    history[key].pop()
                    amounts[key] -= delta
                    withdrawals.pop(old, None)
                    accepted = True
            flags.append(accepted)
        return {"ok": flags, "balances": {a: n for a, n in amounts.items() if n}}

    return [replay(events) for events in inputs]
