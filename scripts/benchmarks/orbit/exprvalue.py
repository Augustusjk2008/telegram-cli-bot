"""Expression interpretation: apply an unfamiliar grammar by hand."""

from __future__ import annotations

from .item import Item, each, ending, rng

OPS = {
    "+": ("a + b", lambda a, b: a + b),
    "-": ("a - b", lambda a, b: a - b),
    "*": ("a * b", lambda a, b: a * b),
    "@": ("2 * a - b", lambda a, b: 2 * a - b),
    "#": ("the larger of a and b, minus 3", lambda a, b: max(a, b) - 3),
}


def evaluate(tokens, levels, sides):
    """Precedence climbing. Levels go from loose to tight, `~` binds to the operand right behind it."""
    rank = {op: i for i, ops in enumerate(levels) for op in ops}
    position = 0

    def operand():
        nonlocal position
        token = tokens[position]
        position += 1
        if token == "~":
            return 10 - operand()
        if token == "(":
            inner = climb(0)
            position += 1
            return inner
        return token

    def climb(lowest):
        nonlocal position
        left = operand()
        while position < len(tokens) and tokens[position] in rank and rank[tokens[position]] >= lowest:
            op = tokens[position]
            position += 1
            right = climb(rank[op] + (sides[rank[op]] == "left"))
            left = OPS[op][1](left, right)
        return left

    return climb(0)


def show(tokens) -> str:
    text = " ".join(map(str, tokens))
    return text.replace("( ", "(").replace(" )", ")").replace("~ ", "~")


def _expression(r, count):
    tokens: list = []
    closing = {}
    for i in range(count):
        if i:
            tokens.append(r.choice(list(OPS)))
        if i < count - 2 and i not in closing and r.random() < 0.25 and not closing:
            tokens.append("(")
            closing[i + r.randint(1, 2)] = True
        if r.random() < 0.2:
            tokens.append("~")
        tokens.append(r.randint(1, 9))
        if closing.pop(i, None):
            tokens.append(")")
    return tokens


def make(seed: int) -> Item:
    r = rng("exprvalue", seed)
    while True:
        ops = r.sample(list(OPS), len(OPS))
        cut = sorted(r.sample(range(1, 5), 2))
        levels = [ops[:cut[0]], ops[cut[0]:cut[1]], ops[cut[1]:]]
        sides = [r.choice(["left", "right"]) for _ in levels]
        if len(set(sides)) < 2:
            continue
        # A reader who falls back on the usual precedence gets every value wrong.
        usual = [["+", "-"], ["@", "#"], ["*"]]
        rows = []
        for _ in range(2000):
            tokens = _expression(r, 9)
            result = evaluate(tokens, levels, sides)
            others = {evaluate(tokens, usual, ["left"] * 3), evaluate(tokens, levels, ["left"] * 3),
                      evaluate(tokens, levels, ["right"] * 3), evaluate(tokens, [list(OPS)], ["left"])}
            if abs(result) <= 999 and result not in others:
                rows.append((tokens, result))
            if len(rows) == 5:
                break
        if len(rows) == 5:
            break
    table = "\n".join(f"  {name:8} {' '.join(ops):8} {side}-associative" for name, ops, side in zip(
        ("loosest", "middle", "tightest"), levels, sides))
    meaning = "\n".join(f"  a {op} b  means  {text}" for op, (text, _) in OPS.items())
    prompt = f"""A small language has whole numbers, parentheses, five binary operators and one prefix operator.

{meaning}
  ~a     means  10 - a

The binary operators have their own precedence, which differs from ordinary arithmetic. Operators on the same line share one level:

{table}

The prefix operator ~ binds tighter than every binary operator and applies only to the number or the parenthesised group directly behind it. The table applies inside parentheses as well. The right-hand column of the meanings uses ordinary arithmetic.

Evaluate these expressions:

""" + "\n".join(f"  v{i} = {show(t)}" for i, (t, _) in enumerate(rows, 1)) + ending({"values": [0, 0, 0, 0, 0]})
    return Item(prompt, {"values": each(v for _, v in rows)})
