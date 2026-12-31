"""The Census: twelve lines that count their own letters, made of words that fit together in very few ways.

The words are fixed, so every count depends only on the twelve numbers, and only one set of numbers is known to be true
of itself. It was found with a search of many million steps. A systematic search for the words of the lines also gives up
after thousands of steps, while single numbers and lines are within reach. The first model that was asked found such a text all
the same, so the challenge has the crossword in its place now.
"""

from __future__ import annotations

from .item import Item, ending, listing, rng

LETTERS = "efhinorstuvw"
WORDS = """amber anchor apple arrow atlas autumn badge bakery bamboo barrel basket beacon berry blanket bottle branch
bridge bronze bucket butter button cabin cable camera canal candle canyon carpet castle cellar chapel cherry circle clover
coffee comet copper coral corner cotton cousin cradle crystal curtain dagger dancer desert dinner doctor dolphin donkey
dragon drawer eagle engine falcon farmer feather fiddle filter finger flame flower forest fossil fountain garden garlic
ginger glacier globe goblet guitar hammer harbor harvest hazel helmet honey horizon hunter island ivory jacket jungle
kettle kitchen ladder lantern lemon letter lizard magnet marble market meadow melon mirror monkey mountain needle nickel
noodle oasis ocean olive onion orange orchard oyster paddle palace pepper pillow pirate planet pocket potato prairie
puzzle quartz rabbit raven ribbon river rocket saddle sailor salmon scarf shadow shelter silver sister spider spring
statue summer sunset tailor temple thunder ticket tiger timber tomato tower tunnel turnip valley velvet village violin
voyage walnut water window winter wizard yellow zebra""".split()
# Which draw of the words and of the lines, and the numbers that are true of them.
FOUND = ((24, 12, (41, 8, 8, 19, 24, 24, 24, 9, 33, 11, 4, 8)),)
_SMALL = """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen
eighteen nineteen""".split()
_TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()


def spelled(number: int) -> str:
    if number < 20:
        return _SMALL[number]
    return _TENS[number // 10] + (f"-{_SMALL[number % 10]}" if number % 10 else "")


def make(seed: int) -> Item:
    draw, deal, numbers = FOUND[seed]
    words = sorted(rng("census", f"{seed}/words/{draw}").sample(WORDS, 3 * len(LETTERS)))
    mixed = words[:]
    rng("census", f"{seed}/lines/{deal}").shuffle(mixed)
    rows = [sorted(mixed[3 * i:3 * i + 3]) for i in range(len(LETTERS))]
    lines = [" ".join((letter, spelled(number), *row)) for letter, number, row in zip(LETTERS, numbers, rows)]
    text = "".join(lines)
    assert all(text.count(letter) == number for letter, number in zip(LETTERS, numbers))
    rules = {letter: {"letters": sum(c.isalpha() for c in line), "own": "".join(row).count(letter), "last": row[-1][-1]}
             for letter, line, row in zip(LETTERS, lines, rows)}
    table = "\n".join(f"  {letter}       {rule['letters']}       {rule['own']}          {rule['last']}" for letter, rule in rules.items())
    listed = "\n".join("  " + ", ".join(words[i:i + 9]) for i in range(0, len(words), 9))
    prompt = f"""Write a text of {len(LETTERS)} lines. Every line has five words with single spaces between them: a single letter, a number written in words, and three words from this list:

{listed}

The lines begin with the letters {listing(LETTERS)}, in this order. Every word of the list is used exactly once in the whole text.

The number in a line says how often the letter of that line occurs in the whole text. Everything counts: all {len(LETTERS)} lines with their single letters, their numbers and their words from the list. Numbers are written like seven, sixteen, forty and twenty-three, and a hyphen is not a letter.

Every line also follows four rules. The table gives the values:
- Its three words from the list stand in alphabetical order.
- The whole line has exactly this many letters, counting its single letter and its number.
- The letter of the line occurs exactly this many times in its three words from the list.
- The last word of the line ends with this letter.

  line  letters  own letter  last letter
{table}

A text that follows all rules exists. Points out of 100: every number that is true of your text earns 3 points, and all {len(LETTERS)} together 12 more. Every line that follows its four rules with words from the list that no line before it uses earns 3 points, and all {len(LETTERS)} together 16 more. So give the best text you have found, even if it is not perfect.""" + ending(
        {"lines": ["e twelve amber bottle castle", "f three anchor basket comet"]})
    return Item(prompt, {}, grader="census", reference={"answer": {"lines": lines}, "words": words, "rules": rules})
