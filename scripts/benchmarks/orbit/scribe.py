"""The Scribe: a text without meaning, edited letter by letter in many exact steps."""

from __future__ import annotations

from .item import Item, ending, rng, value

# Letters and steps.
SHAPES = ((110, 18), (170, 26))
VOWELS = "aeiou"


def _steps(size: int, r) -> dict:
    """The kinds of steps. The numbers differ from question to question."""
    start, stop, tail = r.randint(8, 14), size // 2 + r.randint(5, 14), size // 4 + r.randint(1, 9)
    every, copy = r.choice((5, 6)), r.choice((7, 8))
    return {
        "take": (f"Take out every letter whose position is a multiple of {every}. Put these letters at the front, in reverse order.",
                 lambda s: s[every - 1::every][::-1] + "".join(c for i, c in enumerate(s, 1) if i % every)),
        "reverse": (f"Reverse the order of the letters at the positions {start} to {stop}.",
                    lambda s: s[:start - 1] + s[start - 1:stop][::-1] + s[stop:]),
        "vowels": ("Replace every vowel by the next one: a by e, e by i, i by o, o by u, and u by a.",
                   lambda s: s.translate(str.maketrans(VOWELS, VOWELS[1:] + VOWELS[0]))),
        "tail": (f"Move the last {tail} letters to the front, without changing their order.", lambda s: s[-tail:] + s[:-tail]),
        "swap": ("Exchange the letters at the positions 1 and 2, those at 3 and 4, and so on. A last letter without a partner stays.",
                 lambda s: "".join(s[i:i + 2][::-1] for i in range(0, len(s), 2))),
        "delete": ("Delete every letter that is directly followed by a vowel. What follows a letter is judged by the text as it is before this step.",
                   lambda s: "".join(c for c, after in zip(s, s[1:] + "x") if after not in VOWELS)),
        "halves": ("Cut the text into two halves and exchange them. If the number of letters is odd, the first half is the shorter one.",
                   lambda s: s[len(s) // 2:] + s[:len(s) // 2]),
        "copy": (f"After every letter whose position is a multiple of {copy}, insert a copy of the letter that stands three positions before it. Positions are those before this step.",
                 lambda s: "".join(c + s[i - 4] * (i % copy == 0) for i, c in enumerate(s, 1))),
        "next": ("Replace every letter at an even position by the next one in the alphabet, and z by a.",
                 lambda s: "".join(chr((ord(c) - 96) % 26 + 97) if i % 2 == 0 else c for i, c in enumerate(s, 1))),
        "early": ("Take out all letters from a to l and put them at the end, in the order in which they stood.",
                  lambda s: "".join(c for c in s if c > "l") + "".join(c for c in s if c <= "l")),
        "rows": ("Deal the letters to three rows: position 1 to row 1, 2 to row 2, 3 to row 3, 4 to row 1, and so on. Then write row 3, row 1 and row 2 one after another.",
                 lambda s: s[2::3] + s[::3] + s[1::3]),
    }


def make(seed: int) -> Item:
    r = rng("scribe", seed)
    size, count = SHAPES[seed]
    text = "".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(size))
    steps, order = _steps(size, r), []
    while len(order) < count:
        # Only one step in ten shortens the text, so that it stays long.
        name = r.choice([n for n in steps if n not in order[-2:] and (n != "delete" or order.count("delete") < count // 10)])
        order.append(name)
    final = text
    for name in order:
        final = steps[name][1](final)
    listed = "\n".join(f"{i}. {steps[name][0]}" for i, name in enumerate(order, 1))
    prompt = f"""Edit this text of {size} letters in {count} steps. Every step works on the result of the step before it. Positions are counted from 1, from the left.

  {text}

{listed}

1. final: the text after the last step.
2. length: how many letters does it have?""" + ending({"final": "abc", "length": 3})
    return Item(prompt, {"final": value(final), "length": value(len(final))})
