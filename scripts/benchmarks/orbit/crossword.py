"""The Crossword: as many crossings as possible under rules that every single letter has to follow.

Good grids need words that close loops, and one letter in the wrong place makes several rows and columns wrong. Nobody knows the
best grid, so the points compare with the best one of a search that took apart and filled up many million grids.
"""

from __future__ import annotations

from .census import WORDS
from .item import Item, ending, listing, rng

SIZE = 13
NEEDED, APART = ("mountain", "quartz", "velvet", "wizard"), ("lemon", "melon")
# The best grid that the search has found for the words of this draw.
FOUND = ("""
....y.ocean.t
market.a....u
..i.l..spider
..velvet..i.n
o.e.o..l..n.i
a.r.w.lemon.p
s.......o.e..
i..w...quartz
spring..n..u.
...z.lantern.
potato..a..n.
...r.b.winter
.ladder.n..l.
""",)


def make(seed: int) -> Item:
    fixed = (*NEEDED, *APART)
    words = sorted((*fixed, *rng("crossword", seed).sample([word for word in WORDS if word not in fixed], 42)))
    grid = FOUND[seed].split()
    best = crossings(grid)
    listed = "\n".join("  " + ", ".join(words[i:i + 8]) for i in range(0, len(words), 8))
    prompt = f"""Build a crossword in a grid of {SIZE} rows and {SIZE} columns, from words of this list:

{listed}

Write the grid as {SIZE} strings of {SIZE} characters, one for each row from the top. A cell holds a small letter, or a dot if it is empty. Words run from left to right or from top to bottom. Every unbroken run of two or more letters in a row or in a column has to be one word of the list, so words that do not belong together must not touch. Every letter belongs to a word, and no word appears twice. The list does not have to be used up.

A crossing is a cell that belongs to a word across and to a word down. Find a grid with as many crossings as possible.

The grid also follows six rules:
1. All words hang together: from each word one can get to every other one over crossings.
2. The words {listing(NEEDED)} are in the grid.
3. The words {APART[0]} and {APART[1]} are not both in the grid.
4. Two words that cross each other never begin with the same letter.
5. Every word of seven or more letters is crossed at least three times.
6. The number of words across and the number of words down differ by at most one.

Points out of 100: each of the six rules earns 5 points, if there are at least ten words. Up to 70 more are for the crossings: 70 times (1.5 * own / best - 0.5), and never less than 0, where best is the number of crossings in the best grid of a long computer search. Each of these mistakes costs 5 points: a run that is not a word of the list, a word that appears again, a letter without a word, and a row that does not have {SIZE} characters. So check every row and every column before you answer.""" + ending(
        {"grid": ["cabin........", "a............", "..."]})
    return Item(prompt, {}, grader="crossword", reference={
        "answer": {"grid": grid}, "words": words, "needed": list(NEEDED), "apart": list(APART), "best": best})


def crossings(grid: list[str]) -> int:
    """Cells with a neighbour in both directions. In a grid without mistakes these are the crossings."""
    def there(y: int, x: int) -> bool:
        return 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] != "."

    return sum(there(y, x) and (there(y - 1, x) or there(y + 1, x)) and (there(y, x - 1) or there(y, x + 1))
               for y in range(len(grid)) for x in range(len(grid[y])))
