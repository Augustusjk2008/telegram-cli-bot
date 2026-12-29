"""Two pictures of one body from opposite sides: where are all its cubes?"""

from __future__ import annotations

from .blocks import Camera, draw, grow, joined, seen
from .item import Item, ending, rng

# Size of the grid, cubes, whether full 2 x 2 squares are avoided.
LEVELS = (((4, 4, 3), 11, True), ((5, 5, 5), 24, False))
# Any two places of the grid look at least a third of a cube apart from here.
AROUND, ABOVE = 31, 34


def floor(sheet, camera, box, near):
    """The grid that the body stands on, with the numbers of columns and rows on the sides near the viewer."""
    from .draw import FAINT

    width, depth, _ = box
    for i in range(width + 1):
        sheet.line([camera((i, 0, 0)), camera((i, depth, 0))], FAINT, 1.5)
    for j in range(depth + 1):
        sheet.line([camera((0, j, 0)), camera((width, j, 0))], FAINT, 1.5)
    across, along = (depth + 0.45, width + 0.45) if near else (-0.45, -0.45)
    for i in range(width):
        sheet.text(*camera((i + 0.5, across, 0)), f"x{i}", 22)
    for j in range(depth):
        sheet.text(*camera((along, j + 0.5, 0)), f"y{j}", 22)


def make(seed: int) -> Item:
    from .draw import Sheet

    r = rng("rebuild", seed)
    box, count, slim = LEVELS[seed]
    cameras = [Camera(AROUND + turn, ABOVE, 1) for turn in (0, 180)]
    while True:
        cells = grow(r, count, box, slim)
        if any({c[k] for c in cells} != set(range(box[k])) for k in range(3)) or not joined(cells):
            continue
        shares = [seen(cells, camera) for camera in cameras]
        best = [max(s[c] for s in shares) for c in cells]
        only = [sum(s[c] < 0.02 for c in cells) for s in shares]
        # Every cube shows a good part, and neither picture is enough.
        if min(best) >= 0.22 and min(only) >= 2:
            break
    size = 86 if seed else 100
    sheet = Sheet(1480, 860)
    for k, (turn, title) in enumerate(((0, "Picture 1"), (180, "Picture 2: from the opposite side"))):
        camera = Camera(AROUND + turn, ABOVE, size)
        x, y = camera((box[0] / 2, box[1] / 2, box[2] / 2))
        camera.at = (370 + 740 * k - x, 460 - y)
        floor(sheet, camera, box, near=not k)
        draw(sheet, cells, camera)
        sheet.text(370 + 740 * k, 34, title, 26)
    prompt = f"""The two pictures show the same body from two opposite sides, both times from slightly above. It consists of exactly {count} equal cubes in a grid. The numbers at the edge of the floor name the columns x = 0 to {box[0] - 1} and the rows y = 0 to {box[1] - 1}. The height z starts with 0 for the cubes on the floor, and the body reaches up to z = {box[2] - 1}.

The cubes are connected through full faces, but there may be empty places below a cube. Every one of the {count} cubes can be seen at least partly in at least one of the two pictures.

Give the position [x, y, z] of every cube.""" + ending({"cubes": [[0, 0, 0], [0, 0, 1]]})
    return Item(prompt, {}, sheet.png(96), grader="cubes", reference={
        "answer": {"cubes": [list(c) for c in cells]}, "cubes": [list(c) for c in cells]},
                source={"around": AROUND, "above": ABOVE})
