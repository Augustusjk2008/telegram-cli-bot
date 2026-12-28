"""Narrow Column: set a text line by line and page by page, where every single character counts."""

from __future__ import annotations

from .item import Item, each, ending, rng, value

# Width of a line, lines of a page, and the words of the paragraphs. A tuple holds the items of a list.
SHAPES = ((30, 12, (34, 26, (11, 14, 9), 30)), (36, 13, (52, 38, (16, 9, 21, 13), 44, 35)))
# Words with the places where they may be divided.
LONG = ("ware·house", "docu·men·ta·tion", "un·for·tu·nate·ly", "re·spon·si·bil·i·ty", "tem·per·a·ture", "con·struc·tion",
        "main·te·nance", "in·for·ma·tion", "de·liv·ery", "car·pen·ter", "sup·ple·men·ta·ry", "in·de·pend·ent·ly",
        "neigh·bour·hood", "re·place·ment", "cor·re·spon·dence", "ap·prox·i·mate·ly", "ob·ser·va·tion", "tech·ni·cian")
SHORT = ("the", "a", "of", "and", "with", "under", "behind", "every", "door", "light", "old", "new", "keys", "window", "again",
         "after", "until", "paint", "small", "heavy", "left", "right", "never", "always", "table", "north", "wall", "is", "in",
         "to", "no", "crate", "found", "kept", "moved", "early", "late", "still", "water", "floor", "roof", "it", "was")


def _paragraph(r, count: int) -> str:
    words: list[str] = []
    while len(words) < count:
        word = r.choice(LONG) if r.random() < 0.3 else r.choice(SHORT)
        if word not in words[-6:]:
            words.append(word)
    start = True
    for i, word in enumerate(words):
        if start:
            words[i] = word[0].upper() + word[1:]
        start = i == len(words) - 1 or i < len(words) - 3 and not start and r.random() < 0.12
        if start:
            words[i] += "."
        elif 2 < i < len(words) - 3 and r.random() < 0.08:
            words[i] += ","
    return " ".join(words)


def fill(text: str, width: int, first: str, other: str) -> list[str]:
    lines, line, fresh = [], first, True
    for word in text.split():
        whole = word.replace("·", "")
        while True:
            room = width - len(line) - (not fresh)
            if len(whole) <= room:
                line, fresh = line + " " * (not fresh) + whole, False
                break
            pieces = word.split("·")
            for cut in range(len(pieces) - 1, 0, -1):
                head = "".join(pieces[:cut]) + "-"
                if len(head) <= room:
                    line += " " * (not fresh) + head
                    word = "·".join(pieces[cut:])
                    whole = word.replace("·", "")
                    break
            lines.append(line)
            line, fresh = other, True
    return [*lines, line]


def paginate(blocks: list[list[str]], height: int) -> list[list[str]]:
    """Pages of lines. An empty string is the free line between two blocks."""
    pages: list[list[str]] = [[]]
    for lines in blocks:
        if pages[-1]:
            if len(pages[-1]) < height:
                pages[-1].append("")
            if len(pages[-1]) == height:
                pages.append([])
        while lines:
            room = height - len(pages[-1])
            fit = min(room, len(lines))
            if fit < len(lines):
                # At least two lines of a block stay together at the end and at the beginning of a page.
                fit = min(fit, len(lines) - 2)
                if fit < 2:
                    fit = 0
            pages[-1] += lines[:fit]
            lines = lines[fit:]
            if lines:
                pages.append([])
    return pages


def make(seed: int) -> Item:
    r = rng("typeset", seed)
    width, height, sizes = SHAPES[seed]
    while True:
        blocks, shown = [], []
        for size in sizes:
            if isinstance(size, tuple):
                items = [_paragraph(r, count) for count in size]
                blocks.append([line for item in items for line in fill(item, width, "- ", "  ")])
                shown.append("\n".join(f"[item] {item}" for item in items))
            else:
                text = _paragraph(r, size)
                blocks.append(fill(text, width, "", "") if not blocks else fill(text, width, "   ", ""))
                shown.append(f"[paragraph] {text}")
        pages = paginate([list(b) for b in blocks], height)
        lines = [line for block in blocks for line in block]
        divided = [line.split()[-1] for line in lines if line.endswith("-")]
        ends = [len(p) for p in pages]
        tops = [next(w for w in page[0].split() if w != "-").strip(".,") for page in pages]
        if (len(pages) in ((3, 4) if seed == 0 else (5, 6)) and len(divided) >= (5 if seed == 0 else 9) and sum(len(line) == width for line in lines) >= 3
                and any(n < height for n in ends[:-1]) and len({*ends}) >= 3 and not any(top.endswith("-") for top in tops)):
            break
    prompt = f"""A program sets this text in a narrow column with a font in which all characters have the same width. The marks [paragraph] and [item] only show where a paragraph or a list item begins and are not printed. The dots inside words show where a word may be divided and are not printed either.

{chr(10).join(shown)}

Rules for the lines

1. A line holds at most {width} characters. Letters, spaces, commas, full stops and hyphens all count, and so do the spaces at the beginning of a line.
2. Every paragraph and every item begins on a new line. The words follow in their order with one space between them, and as many as possible go on each line.
3. The first line of a paragraph begins with three spaces. Only the first paragraph of the text begins without them.
4. The first line of an item begins with a hyphen and a space. All its other lines begin with two spaces.
5. If the next word does not fit completely, as much of it as possible is still put on the line: it is divided at the last dot at which the first part, together with the hyphen that is printed behind it, fits. The rest begins the next line. If no part fits, the whole word goes to the next line.

Rules for the pages

6. A page holds at most {height} lines. A paragraph is one block, and all items that follow each other directly form one block together.
7. One empty line stands between two blocks. It counts as a line of the page. If the next block begins on a new page only because the page is already full after the previous block, or after the empty line, no empty line is printed at the top of the new page.
8. When a block does not fit completely on the rest of a page, it is divided between two lines so that as many lines as possible stay on the page. But at least two lines of it have to stand on the page before and at least two lines on the page after the division. If this is not possible, the whole block, or everything that is left of it, begins on the next page. The empty line before it then stays on the old page.

1. lines: how many lines does each block have, without empty lines? Give the numbers in the order of the blocks.
2. divided: list the first parts of all divided words in their order, each with its hyphen.
3. pages: how many lines stand on each page? Count the empty lines too, also an empty line at the end of a page.
4. tops: give the first word, or the first part or rest of a word, on each page, without the hyphen and the spaces of an item and without a full stop or a comma.""" + ending(
        {"lines": [0] * len(blocks), "divided": ["exam-", "ques-"], "pages": [0, 0], "tops": ["Word", "word"]})
    return Item(prompt, {"lines": each(map(len, blocks)), "divided": each(divided), "pages": each(ends), "tops": each(tops)})
