import { blossom, box, cloud, dab, hole, ink, INK, path, piece, ring, rings, sea, shade, slit, type Press } from "./press";

/* Furniture in cut leather. Every piece stands on the floor line at y = 0; a grown person is 100 high. */

export const WOOD = "#6e2f22";
export const DARK_WOOD = "#3f1e1b";
const GOLD = "#e9b14a";
const RED = "#c22a1e";
const JADE = "#7fc4a6";
const PAPER = "#fff3dc";
const BOOKS = ["#2c5f8f", "#c22a1e", "#2f7d5a", "#b9762b", "#6a3f6b", "#e0c48c"];

/** Repeatable chance: the same agent always finds the same things on the shelf. */
export function chance(seed: number) {
  let state = (seed * 2654435761) >>> 0 || 1;
  return () => {
    state ^= state << 13;
    state >>>= 0;
    state ^= state >>> 17;
    state ^= state << 5;
    state >>>= 0;
    return state / 4294967296;
  };
}

function lyingBooks(p: Press, x: number, y: number, width: number, height: number, next: () => number) {
  const count = Math.max(2, Math.min(4, Math.floor((height - 3) / 3)));
  for (let index = 0; index < count; index += 1) {
    const w = width * (0.62 + next() * 0.3);
    const left = x + (width - w) * next();
    const top = y - 3 * (index + 1);
    piece(p, box(left, top, w, 3), BOOKS[Math.floor(next() * BOOKS.length)], { band: 0.35, gap: 0 });
    slit(p, path(`M${left + 1.6} ${top + 1.5}H${left + w - 1}`), 0.5);
  }
}

function standingBooks(p: Press, x: number, y: number, width: number, height: number, next: () => number) {
  for (let left = x + 1; left < x + width - 2.6;) {
    const w = 2.2 + next() * 1.8;
    const h = height * (0.62 + next() * 0.24);
    piece(p, box(left, y - h, w, h), BOOKS[Math.floor(next() * BOOKS.length)], { band: 0.35, gap: 0 });
    slit(p, path(`M${left + 0.5} ${y - h * 0.72}H${left + w - 0.5}`), 0.5);
    left += w + (next() > 0.84 ? 2.6 : 0.1);
  }
}

function scrollPile(p: Press, x: number, y: number, width: number, height: number) {
  const r = Math.min(width / 6.4, height / 4.2);
  for (const [column, row] of [[-1, 0], [0, 0], [1, 0], [-0.5, 1], [0.5, 1]] as const) {
    const u = x + width / 2 + column * r * 2;
    const v = y - r - row * r * 1.74;
    piece(p, ring(u, v, r), PAPER, { band: 0.4, gap: 0 });
    dab(p, ring(u, v, r * 0.36), RED);
  }
}

function vase(p: Press, x: number, y: number, width: number, height: number, next: () => number) {
  const h = height * 0.74;
  const u = x + width / 2;
  piece(p, path(`M${u - 1.7} ${y - h}h3.4c-.4 ${h * 0.22} 3 ${h * 0.2} 3 ${h * 0.5}c0 ${h * 0.24}-1.4 ${h * 0.4}-1.8 ${h * 0.5}h-5.8c-.4-${h * 0.1}-1.8-${h * 0.26}-1.8-${h * 0.5}c0-${h * 0.3} 3.4-${h * 0.28} 3-${h * 0.5}Z`),
    next() > 0.5 ? JADE : "#d8e4e0", { band: 0.4, gap: 0, inner: () => dab(p, blossom(u, y - h * 0.42, 1.7), "#2c5f8f") });
  if (next() > 0.4) {
    ink(p, path(`M${u} ${y - h}c-1-3 1-5 3-7`), 0.5);
    for (const [a, b] of [[1.2, 4.2], [3, 7], [-0.4, 2]] as const) dab(p, blossom(u + a, y - h - b, 1.5), RED);
  }
}

function chest(p: Press, x: number, y: number, width: number, height: number) {
  const w = width * 0.7;
  const h = height * 0.5;
  piece(p, box(x + (width - w) / 2, y - h, w, h), "#b9762b", { band: 0.4, gap: 0 });
  dab(p, ring(x + width / 2, y - h * 0.5, 1.2), GOLD);
}

function shelfFrame(p: Press, width: number, height: number) {
  const w = width / 2;
  piece(p, path(`M${-w - 4} ${-height - 4.6}C${-w - 1} ${-height - 3} ${w + 1} ${-height - 3} ${w + 4} ${-height - 4.6}L${w + 2.6} ${-height}H${-w - 2.6}Z`), DARK_WOOD, { band: 0.5, gap: 0 });
  piece(p, path(`M${-w} ${-height}H${w}V0H${w - 3.4}V-4.6C${w - 8} -8.4 ${8 - w} -8.4 ${3.4 - w} -4.6V0H${-w}Z`), WOOD, { band: 0.7, gap: 0.5 });
}

export type ShelfKind = "books" | "scrolls" | "drawers" | "curios";

/** Where things are looked up. 54 wide and 112 high. */
export function drawShelf(p: Press, kind: ShelfKind, seed: number) {
  const next = chance(seed);
  shelfFrame(p, 54, 108);
  if (kind === "scrolls") {
    // A rack of slanting cells with the ends of rolled scrolls.
    for (let row = 0; row < 7; row += 1) {
      for (let column = 0; column < 4 - (row % 2 ? 1 : 0); column += 1) {
        const x = (column - 1.5 + (row % 2 ? 0.5 : 0)) * 12.4;
        const y = -98 + row * 13;
        hole(p, path(`M${x} ${y - 6}L${x + 6} ${y}L${x} ${y + 6}L${x - 6} ${y}Z`));
        if (next() > 0.16) {
          piece(p, ring(x, y, 3.7), next() > 0.5 ? PAPER : "#e0c48c", { band: 0.45, gap: 0 });
          dab(p, ring(x, y, 1.3), BOOKS[Math.floor(next() * 4)]);
        }
      }
    }
    return;
  }
  if (kind === "drawers") {
    for (let row = 0; row < 8; row += 1) {
      for (let column = 0; column < 4; column += 1) {
        const x = -23.6 + column * 12;
        const y = -104 + row * 11.8;
        const open = next() > 0.93;
        piece(p, box(x, y, 11, 10.6), open ? "#e0c48c" : row % 2 === column % 2 ? "#9a5a2c" : "#84431f", { band: 0.4, gap: 0 });
        ink(p, path(`M${x + 3.8} ${y + 4.4}a1.8 1.8 0 0 0 3.6 0`), 0.6, GOLD);
        hole(p, box(x + 4, y + 1.6, 3.2, 1.3));
      }
    }
    return;
  }
  const cells = kind === "books"
    ? [[-24, 24, 0], [-24, 24, 1], [-24, 24, 2], [-24, 24, 3]].flatMap(([from, to, row]) => {
      const cut = from + (to - from) * (0.36 + next() * 0.28);
      return [[from, cut - 0.9, -104 + row * 24.4, 22], [cut + 0.9, to, -104 + row * 24.4, 22]];
    })
    // The stepped cabinet for old and rare things.
    : [[-24, -6, -104, 30], [-4, 24, -104, 20], [-4, 9, -82, 26], [11, 24, -82, 26], [-24, -6, -72, 16], [-24, 2, -54, 21], [4, 24, -54, 21], [-24, -9, -31, 20], [-7, 24, -31, 20]];
  for (const [from, to, top, height] of cells) {
    const width = to - from;
    hole(p, box(from, top, width, height));
    const y = top + height;
    const pick = next();
    const [x, w] = [from + 1, width - 2];
    if (kind === "books" ? pick < 0.44 : pick < 0.2) standingBooks(p, x, y, w, height, next);
    else if (pick < (kind === "books" ? 0.72 : 0.36)) lyingBooks(p, x, y, w, height, next);
    else if (pick < (kind === "books" ? 0.86 : 0.52)) scrollPile(p, x, y, w, height);
    else if (pick < 0.86) vase(p, x, y, w, height, next);
    else chest(p, x, y, w, height);
  }
}

/** The desk with its embroidered cloth. 78 wide and 46 high; whoever works at it stands behind the cloth. */
export function drawDesk(p: Press, dye: string, trim: string) {
  for (const side of [-1, 1]) piece(p, path(`M${side * 28} -44H${side * 32.6}L${side * 33.6} 0H${side * 30}Z`), DARK_WOOD, { band: 0.5, gap: 0 });
  piece(p, path("M-29-43H29C29.4-30 30-14 31-2.4C28-.9 25-.9 22-2.2C18-.7 14-.7 10.5-2.2C7-.7 3-.7 0-2.2C-3-.7-7-.7-10.5-2.2C-14-.7-18-.7-22-2.2C-25-.9-28-.9-31-2.4C-30-14-29.4-30-29-43Z"), dye, {
    inner: () => {
      if (p.lit) {
        p.c.fillStyle = trim;
        p.c.fillRect(-32, -13, 64, 14);
        p.c.fillRect(-32, -44, 64, 7.4);
      }
      slit(p, path("M-32-13H32M-32-36.6H32"), 0.55);
      slit(p, sea(-31, 31, -1.4, 4.6, 3, 3), 0.5);
      slit(p, ring(0, -24.6, 8.6), 0.6);
      hole(p, blossom(0, -24.6, 7.4, 0, 8));
      dab(p, ring(0, -24.6, 1.6), trim);
      for (const side of [-1, 1]) slit(p, cloud(side * 18, -24.6, 4.4, side), 0.6);
    },
  });
  piece(p, path("M-33-47H33C35.4-47 37-48.6 38-51.4L39.8-50.4C39.2-45.8 36.4-43 33-43H-33C-36.4-43-39.2-45.8-39.8-50.4L-38-51.4C-37-48.6-35.4-47-33-47Z"), WOOD, { band: 0.6, gap: 0.4 });
}

/** Brushes hanging from their stand, and the ink stone. */
export function drawBrushStand(p: Press) {
  ink(p, path("M-8 0V-19M8 0V-19M-10.4-19C-8-21 8-21 10.4-19"), 1.4, DARK_WOOD);
  ink(p, path("M-10 0H-6M6 0H10"), 1.6, DARK_WOOD);
  for (const [x, length, color] of [[-4.6, 9, "#c22a1e"], [-0.6, 11, "#2c5f8f"], [3.6, 8.4, "#2f7d5a"]] as const) {
    ink(p, path(`M${x}-19.6V${-19.6 + length}`), 1.1, color);
    piece(p, path(`M${x - 0.9} ${-19.6 + length}h1.8c.2 1.6-.2 3-.9 4.4c-.7-1.4-1.1-2.8-.9-4.4Z`), INK, { band: 0, gap: 0 });
  }
}

export function drawInkStone(p: Press) {
  piece(p, path("M-6 0C-6.4-2.6-5.4-3.6-3.6-3.6H4.4C6-3.6 6.6-2.4 6.2 0Z"), INK, { band: 0, gap: 0, inner: () => slit(p, path("M-3-2.2H3.4"), 0.5) });
}

/** Leaves of paper: what the agent still has in mind. `height` is the thickness of the pile. */
export function drawPile(p: Press, height: number, seed: number) {
  if (height < 0.6) return;
  const next = chance(seed);
  const leaves = Math.max(1, Math.round(height / 1.7));
  for (let index = 0; index < leaves; index += 1) {
    const x = -8 + (next() - 0.5) * 2.4;
    const y = -height * (index + 1) / leaves;
    piece(p, box(x, y, 16, height / leaves), index % 5 === 4 ? "#e8b9a4" : index % 2 ? PAPER : "#f1dfb8", { band: 0.3, gap: 0 });
  }
}

export type WindowKind = "moon" | "ice" | "begonia" | "fan";

/** The view through a window of the room: night or day, seen through leaves or a lattice. */
export function drawWindow(p: Press, kind: WindowKind, sky: string, moon: string) {
  const shape = kind === "moon" ? ring(0, 0, 25)
    : kind === "ice" ? path("M0-26L22.5-13V13L0 26L-22.5 13V-13Z")
      : kind === "begonia" ? path("M-14-24C-8-29 8-29 14-24C22-23 26-18 25-12C29-6 29 6 25 12C26 18 22 23 14 24C8 29-8 29-14 24C-22 23-26 18-25 12C-29 6-29-6-25-12C-26-18-22-23-14-24Z")
        : path("M-31-10C-18-24 18-24 31-10L18 18C10 10-10 10-18 18Z");
  const frame = new Path2D();
  frame.addPath(shape, new DOMMatrix().scale(1.13));
  piece(p, frame, WOOD, { band: 0.7, gap: 0.6 });
  piece(p, shape, sky, {
    band: 0.8, gap: 0,
    inner: () => {
      if (p.lit) {
        dab(p, ring(8, -8, 9.6), shade(moon, 0.62));
        dab(p, ring(8, -8, 7), shade(moon, 0.82));
        dab(p, ring(8, -8, 4.6), moon);
      } else slit(p, rings(8, -8, 9.6, 3), 0.5);
      if (kind === "ice") {
        ink(p, path("M-24-4L-8-9L2-26M-8-9L-3 4L-19 10M-3 4L10 2L14-13L2-26M14-13L24-8M10 2L16 14L4 26M16 14L24 10M-3 4L-6 17L4 26M-6 17L-19 10"), 1.3, WOOD);
      } else if (kind === "fan") {
        ink(p, path("M-26 6C-12 2-2-2 12-10M-10 1.6C-8-6-6-10-9-15M0-2.6C4 3 10 5 14 4M4-5C5-11 9-14 13-16"), 1.1, INK);
        for (const [x, y] of [[-12, -8], [-7, -13], [10, 4], [12, -15], [15, -11], [-20, 4]] as const) piece(p, path(`M${x} ${y}q4-3.4 7.4 0q-4 3-7.4 0Z`), "#2f7d5a", { band: 0, gap: 0 });
      } else if (kind === "begonia") {
        for (const [x, lean] of [[-13, 2], [-4, -1.4], [6, 1]] as const) ink(p, path(`M${x} 30L${x + lean} -30`), 1.7, "#2f7d5a");
        for (const [x, y, side] of [[-12, -10, 1], [-11, 6, -1], [-5, -16, 1], [-5, 2, -1], [6, -6, 1], [6, 11, -1], [-4, 15, 1]] as const) {
          piece(p, path(`M${x} ${y}q${side * 5}-2 ${side * 10} 3q${side * -6} 1 ${side * -10}-3Z`), "#3f9468", { band: 0, gap: 0 });
          piece(p, path(`M${x} ${y}q${side * 3}-5 ${side * 8}-6q${side * -2} 5 ${side * -8} 6Z`), "#2f7d5a", { band: 0, gap: 0 });
        }
      } else {
        ink(p, path("M-28 16C-16 13-10 6-2 5S12 0 16-14M-10 9C-10 0-14-6-20-10M2 4.6C2-2-2-8-4-14"), 1.5, INK);
        for (const [x, y, r] of [[-19, -10, 3.4], [-12, 0, 2.6], [-4, -14, 3.4], [1, -4, 2.8], [15, -12, 3.6], [10, 1, 2.8], [-16, 13, 2.8]] as const) {
          dab(p, blossom(x, y, r), "#e4583f");
          dab(p, ring(x, y, r * 0.24), GOLD);
        }
      }
    },
  });
}

/** Palace lantern. Hangs from (0, 0); 30 wide, 44 high with its tassels. */
export function drawLantern(p: Press, dye: string, glow: string) {
  ink(p, path("M0 0V7"), 0.9, INK);
  for (const x of [-11.6, 0, 11.6]) {
    ink(p, path(`M${x} 32V${x ? 38 : 40}`), 1.7, RED);
    dab(p, ring(x, x ? 33 : 34, 1.1), GOLD);
  }
  piece(p, path("M-11 14L-13 30H13L11 14Z"), glow, {
    band: 0.7, gap: 0,
    inner: () => {
      ink(p, path("M-3.8 14L-4.6 30M3.8 14L4.6 30M-14 26H14M-14 18H14"), 0.8, RED);
      dab(p, blossom(0, 22, 3), RED);
    },
  });
  piece(p, path("M-15 32H15L13.4 29H-13.4Z"), dye, { band: 0.5, gap: 0 });
  piece(p, path("M-16.6 15.6C-12.6 14-9.6 11.4-8.4 7H8.4C9.6 11.4 12.6 14 16.6 15.6L15.4 17.6H-15.4Z"), dye, { band: 0.6, gap: 0.4 });
}

/** The carved screen under the ceiling, with a bracket hanging down at either side. */
export function drawFascia(p: Press, width: number, dye: string, ends = 34) {
  const drop = 15;
  piece(p, path(
    `M0 0H${width}V${ends}C${width - 4} ${ends - 2} ${width - 5} ${ends - 6} ${width - 4} ${ends - 10}C${width - 11} ${ends - 7} ${width - 14} ${ends - 13} ${width - 11} ${ends - 17}`
    + `C${width - 20} ${ends - 14} ${width - 26} ${drop + 3} ${width - 34} ${drop}H34C26 ${drop + 3} 20 ${ends - 14} 11 ${ends - 17}C14 ${ends - 13} 11 ${ends - 7} 4 ${ends - 10}C5 ${ends - 6} 4 ${ends - 2} 0 ${ends}Z`,
  ), WOOD, {
    band: 0.8, gap: 0.5,
    inner: () => {
      const count = Math.max(4, Math.round(width / 21));
      const step = width / count;
      for (let index = 0; index < count; index += 1) {
        const x = index * step;
        hole(p, box(x + step * 0.1, 3, step * 0.3, 9));
        hole(p, box(x + step * 0.5, 3, step * 0.4, 3.6));
        hole(p, box(x + step * 0.5, 8.4, step * 0.4, 3.6));
      }
      for (const [x, side] of [[0, 1], [width, -1]] as const) {
        slit(p, cloud(x + side * 10, drop + 5, 4.6, side), 0.7);
        dab(p, ring(x + side * 3.4, ends - 12, 1.3), dye);
      }
    },
  });
}

export type MachineKind = "mill" | "spindle" | "water" | "type";

/** Axle of every machine above its floor point, and the length of its crank. */
export const AXLE = 54;
export const CRANK = 7.6;

const CRATE = "#9a5a2c";

function wheel(p: Press, r: number, spokes: number, teeth: number, wood: string) {
  const { c } = p;
  const around = (count: number, draw: () => void) => {
    for (let index = 0; index < count; index += 1) {
      c.save();
      c.rotate(index * 2 * Math.PI / count);
      draw();
      c.restore();
    }
  };
  around(teeth, () => piece(p, box(-1.7, -r - 2.6, 3.4, 4), wood, { band: 0.4, gap: 0 }));
  around(spokes, () => piece(p, path(`M-1.5 0L-1.1 ${-r + 3}H1.1L1.5 0Z`), wood, { band: 0.4, gap: 0 }));
  const inside = r - 4.4;
  const rim = ring(0, 0, r);
  rim.moveTo(inside, 0);
  rim.arc(0, 0, inside, 0, Math.PI * 2, true);
  piece(p, rim, wood, { band: 0.7, gap: 0.5 });
  piece(p, ring(0, 0, r * 0.22), GOLD, { band: 0.6, gap: 0 });
}

type Wheel = {
  /** Axle from the floor point of the machine, reach of the wheel, and turns for one turn of the crank. */
  x: number;
  y: number;
  r: number;
  ratio: number;
  draw: (p: Press, dye: string) => void;
};

type Machine = { base: (p: Press, dye: string) => void; wheels: readonly Wheel[] };

const TRESTLE = (p: Press) => {
  piece(p, path("M-3.4-56L-15 0H-10L0-46L10 0H15L3.4-56Z"), DARK_WOOD, { band: 0.5, gap: 0 });
  piece(p, path("M-17-3H17V0H-17Z"), DARK_WOOD, { band: 0.4, gap: 0 });
};

/** Machines that run commands. The wheels turn for as long as a command does. */
export const MACHINES: Record<MachineKind, Machine> = {
  mill: {
    base: (p) => {
      TRESTLE(p);
      piece(p, path("M21 0L25.6-30H28.4L33 0H29.6L27-13L24.4 0Z"), DARK_WOOD, { band: 0.5, gap: 0 });
    },
    wheels: [
      { x: 27, y: -30, r: 14, ratio: -1.9, draw: (p, dye) => wheel(p, 10, 5, 10, dye) },
      { x: 0, y: -AXLE, r: 24, ratio: 1, draw: (p) => wheel(p, 20, 8, 18, CRATE) },
    ],
  },
  spindle: {
    base: (p) => {
      TRESTLE(p);
      ink(p, path(`M0 ${-AXLE - 21}C16 ${-AXLE - 22} 24-60 27-31M0 ${-AXLE + 21}C14-30 20-28 26-27`), 0.6);
      piece(p, path("M20 0L24-31H30L34 0H30L28-10H26L24 0Z"), DARK_WOOD, { band: 0.5, gap: 0 });
    },
    wheels: [
      {
        x: 27, y: -29, r: 8, ratio: -4,
        draw: (p, dye) => {
          piece(p, path("M-6-2.4C-2-4 2-4 6-2.4V2.4C2 4-2 4-6 2.4Z"), dye, { band: 0.4, gap: 0 });
          slit(p, path("M-3-3V3M0-3.4V3.4M3-3V3"), 0.4);
        },
      },
      { x: 0, y: -AXLE, r: 23, ratio: 1, draw: (p) => wheel(p, 21, 12, 0, CRATE) },
    ],
  },
  // Buckets on a wheel over a trough, as in the old clock towers.
  water: {
    base: (p) => {
      TRESTLE(p);
      piece(p, path("M-26-14H26L23 0H-23Z"), "#2c6e8f", { band: 0.6, gap: 0.4, inner: () => slit(p, sea(-28, 28, -3, 4.4, 3, 3), 0.5) });
    },
    wheels: [{
      x: 0, y: -AXLE, r: 27, ratio: 1,
      draw: (p, dye) => {
        for (let index = 0; index < 10; index += 1) {
          p.c.save();
          p.c.rotate(index * Math.PI / 5);
          piece(p, path("M-3.4-25H3.4L4.4-19H-2.4Z"), dye, { band: 0.4, gap: 0 });
          p.c.restore();
        }
        wheel(p, 20, 10, 0, CRATE);
      },
    }],
  },
  // The turning table of a printer: movable type in rings.
  type: {
    base: (p) => {
      TRESTLE(p);
      piece(p, path("M18 0V-20H38V0H34V-14H22V0Z"), DARK_WOOD, { band: 0.5, gap: 0 });
      for (let index = 0; index < 4; index += 1) piece(p, box(20.5 + (index % 2), -22.4 - index * 1.9, 15, 1.9), PAPER, { band: 0.3, gap: 0 });
    },
    wheels: [{
      x: 0, y: -AXLE, r: 26, ratio: 1,
      draw: (p) => piece(p, ring(0, 0, 24), CRATE, {
        inner: () => {
          for (const [r, count] of [[20, 24], [14.6, 16], [9.4, 10]]) {
            for (let index = 0; index < count; index += 1) {
              p.c.save();
              p.c.rotate(index * 2 * Math.PI / count);
              hole(p, box(-1.7, -r - 1.7, 3.4, 3.6));
              p.c.restore();
            }
          }
          dab(p, ring(0, 0, 4.4), GOLD);
        },
      }),
    }],
  },
};

/** The handle on the axle, drawn over the wheel. */
export function drawCrank(p: Press, angle: number) {
  const x = Math.cos(angle) * CRANK;
  const y = Math.sin(angle) * CRANK;
  ink(p, path(`M0 0L${x} ${y}`), 2.2, INK);
  piece(p, ring(x, y, 1.9), RED, { band: 0.5, gap: 0 });
}

/** A door curtain in two halves; `open` 0 hangs still, 1 lets someone through. 28 wide, 122 high. */
export function drawDoor(p: Press, dye: string, trim: string, open: number) {
  for (const side of [-1, 1]) {
    const reach = 13 * (1 - open * 0.62);
    const hem = side * (13.4 - reach) + side * open * 3;
    piece(p, path(`M${side * 13.4} -116H0C${side * (1 + open * 4)} -80 ${hem} -60 ${hem} -30C${hem} -18 ${hem + side} -8 ${hem} -3L${side * 13.4} -2Z`), side < 0 ? dye : shade(dye, 0.84), {
      band: 0.7, gap: 0.5,
      inner: () => {
        if (p.lit) {
          p.c.fillStyle = trim;
          p.c.fillRect(-14, -13, 28, 13);
        }
        slit(p, path("M-14-13H14"), 0.5);
        slit(p, sea(-14, 14, -2, 3.6, 3, 3), 0.45);
        hole(p, blossom(side * (8 + open * 2), -70, 3.6));
        slit(p, cloud(side * 7, -42, 3.4, side), 0.55);
        slit(p, cloud(side * 7, -97, 3.4, side), 0.55);
      },
    });
  }
  piece(p, path("M-17.6-124H17.6V-116H-17.6Z"), WOOD, { band: 0.5, gap: 0, inner: () => { for (const x of [-11, 0, 11]) dab(p, blossom(x, -120, 2.6), GOLD); } });
  for (const x of [-17.6, 13.6]) piece(p, box(x, -116, 4, 116), WOOD, { band: 0.5, gap: 0 });
}

/** A round drum stool. */
export function drawStool(p: Press, dye: string) {
  piece(p, path("M-9.6-24C-13-18-13-8-9.6 0H9.6C13-8 13-18 9.6-24Z"), dye, {
    band: 0.6, gap: 0.4,
    inner: () => {
      slit(p, path("M-13-20H13M-13-4H13"), 0.5);
      hole(p, blossom(0, -12, 5));
      for (const x of [-8.6, 8.6]) hole(p, ring(x, -12, 1.3));
    },
  });
  piece(p, path("M-10.6-26.6H10.6L9.8-23.4H-9.8Z"), WOOD, { band: 0.4, gap: 0 });
}

/** A dust sheet hides everything about a thing but its shape. */
function dustSheet(outline: string, folds: string) {
  const shape = path(outline);
  const lines = path(folds);
  return (p: Press) => piece(p, shape, PAPER, { band: 0.5, gap: 0, inner: () => slit(p, lines, 0.6) });
}

export const drawCoveredDesk = dustSheet(
  "M-45.5 0C-44.6-18-43.6-34-42-49C-40-54-37-58-34-61C-30-64-24-64-20.6-61C-17-57-14-53-8-51.6C0-50.4 8-51 13-55C16-58 16.6-66 19-68.6"
    + "C23-71.6 31-71.6 35-68.4C38-65 39.6-57 42-50C43.8-34 44.8-18 45.6 0C40-2.8 35 .6 29-1.2C23-3 17 .4 11-1.2C4-3-2 .4-8-1.2C-14-3-20 .4-26-1.2C-32-2.8-38 .4-45.5 0Z",
  "M-33-59C-35-40-36-20-36.4-5M-21-59C-17-42-19-22-17-6M-4-50C-3-36-5-20-3-7M18-65C14-44 16-24 13.4-6M35-66C37-46 36-24 38-5",
);
export const drawCoveredMachine = dustSheet(
  "M-32 0C-30-20-30-44-27-62C-22-80-10-84.5 0-84.5C12-84.5 22-78 26-64C29-52 34-42 38-34C40-22 40.6-10 41.4 0"
    + "C36-2.6 31 .4 26-1.2C20-3 14 .4 8-1C2-2.6-4 .4-10-1.2C-16-2.6-22 .4-32 0Z",
  "M-9-80C-15-56-17-30-18-6M5-82C10-60 7-34 9-8M20-73C26-50 25-28 28-8",
);

export type PastimeKind = "tea" | "go" | "zither" | "bonsai" | "bird" | "fish";

/** What stands on the desk in the hours without work. */
export function drawPastime(p: Press, kind: PastimeKind, dye: string) {
  const { c } = p;
  c.save();
  c.translate(0, 26);
  if (kind === "tea") {
    piece(p, path("M-9-26.4C-12-29-12-34-7.6-36H-1.4C3-34 3-29 0-26.4Z"), dye, { band: 0.5, gap: 0.3, inner: () => slit(p, path("M-12-31.6H4"), 0.4) });
    ink(p, path("M1.6-33C4-34 5-35 5.6-37M-10-34C-14-35-14-29-10.4-29"), 1.2);
    piece(p, path("M-6.4-36C-6-38-3-38-2.6-36Z"), GOLD, { band: 0.3, gap: 0 });
    for (const x of [9.6, 15]) piece(p, path(`M${x - 2}-29.6H${x + 2}C${x + 2}-27.6 ${x + 1}-26.2 ${x}-26.2S${x - 2}-27.6 ${x - 2}-29.6Z`), PAPER, { band: 0.4, gap: 0 });
  } else if (kind === "go") {
    piece(p, path("M-13-30H13V-26.4H-13Z"), "#d9a552", { band: 0.5, gap: 0, inner: () => slit(p, path("M-13-28.2H13"), 0.3) });
    for (const [x, dark] of [[-9, 1], [-5.6, 0], [-1.6, 1], [2.4, 1], [6, 0]] as const) piece(p, path(`M${x - 1.5}-30.2C${x - 1.5}-31.6 ${x + 1.5}-31.6 ${x + 1.5}-30.2Z`), dark ? INK : PAPER, { band: dark ? 0 : 0.3, gap: 0 });
    for (const side of [-1, 1]) piece(p, path(`M${side * 16 - 2.6}-29.4H${side * 16 + 2.6}L${side * 16 + 2}-26.2H${side * 16 - 2}Z`), side < 0 ? INK : "#d8e4e0", { band: 0.4, gap: 0 });
  } else if (kind === "zither") {
    piece(p, path("M-24-28.6C-20-31.6 14-32.6 25-30.6L26-27.2C12-26.6-14-26.6-23.6-26.8Z"), DARK_WOOD, { band: 0.5, gap: 0, inner: () => { for (const y of [-29.8, -28.9, -28]) slit(p, path(`M-22 ${y}H24`), 0.26); for (let x = -16; x < 20; x += 6) dab(p, ring(x, -30.3, 0.5), GOLD); } });
    ink(p, path("M-23-26.6C-24-24-22-22.6-23-20.6"), 0.9, RED);
  } else if (kind === "bonsai") {
    piece(p, path("M-10-31H10L7.6-26.2H-7.6Z"), "#2c6e8f", { band: 0.5, gap: 0.3 });
    ink(p, path("M-1-31C-4-38 5-41 1-48M0-39C-5-42-9-42-11-45M2-43C7-44 9-46 12-47"), 1.7, "#6b3b24");
    for (const [x, y, r] of [[1, -50, 6.6], [-11, -47, 5.4], [12, -49, 5.4]] as const) piece(p, path(`M${x - r} ${y + 2}C${x - r} ${y - r * 0.6} ${x - r * 0.3} ${y - r} ${x} ${y - r * 0.8}C${x + r * 0.5} ${y - r} ${x + r} ${y - r * 0.4} ${x + r} ${y + 2}Z`), "#2f7d5a", { band: 0.5, gap: 0, inner: () => slit(p, sea(x - r, x + r, y + 2, 2.6, 3, 2), 0.35) });
  } else if (kind === "bird") {
    ink(p, path("M0-26.4V-29"), 1, DARK_WOOD);
    piece(p, path("M-10-29H10V-31H-10Z"), DARK_WOOD, { band: 0.3, gap: 0 });
    ink(p, path("M-9-31V-41C-9-50 9-50 9-41V-31M-6-31V-46M-3-31V-48M0-31V-51M3-31V-48M6-31V-46M-9-38H9"), 0.6, DARK_WOOD);
    piece(p, path("M-3.4-34C-4-37-1-39 1-37.6C3-40 5-38 4.6-36.6L6.4-36L4.2-35.4C3-33-1-32.6-3.4-34L-7-32.8Z"), GOLD, { band: 0.4, gap: 0 });
  } else {
    piece(p, path("M-7-42C-12-38-12-30-7-26.4H7C12-30 12-38 7-42Z"), "#bfe0d6", { band: 0.6, gap: 0, inner: () => { slit(p, sea(-12, 12, -36, 3, 1, 2), 0.4); } });
    for (const [x, y, side] of [[-2, -33, 1], [3.6, -30, -1]] as const) piece(p, path(`M${x + side * 4} ${y}C${x + side * 2} ${y - 2.4} ${x - side * 1} ${y - 2} ${x - side * 2} ${y}L${x - side * 5} ${y - 2}V${y + 2}L${x - side * 2} ${y}C${x - side} ${y + 2} ${x + side * 2} ${y + 2.4} ${x + side * 4} ${y}Z`), RED, { band: 0, gap: 0 });
  }
  c.restore();
}

/** The low table of a helper, with its own small light. */
export function drawLowTable(p: Press, dye: string) {
  piece(p, path("M-13-17H13L12-14H-12Z"), WOOD, { band: 0.4, gap: 0 });
  piece(p, path("M-11.4-14H11.4C11.6-9 12-4 12.4 0H-12.4C-12-4-11.6-9-11.4-14Z"), dye, { band: 0.6, gap: 0.4, inner: () => { slit(p, sea(-13, 13, 0, 3, 2, 3), 0.4); } });
}

/** A hanging picture: 22 wide, 58 high, hung at (0, 0). */
export function drawPicture(p: Press, subject: number) {
  ink(p, path("M-9 4L0-3L9 4"), 0.5);
  piece(p, path("M-12 4H12V7H-12Z"), DARK_WOOD, { band: 0.3, gap: 0 });
  piece(p, box(-10, 7, 20, 48), subject % 2 ? "#cfe0d6" : "#e8b9a4", { band: 0.5, gap: 0 });
  piece(p, box(-7.6, 14, 15.2, 32), PAPER, {
    band: 0.4, gap: 0,
    inner: () => {
      if (subject % 4 === 0) {
        for (const [x, y, r] of [[-4, 47, 9], [5, 47, 7], [0, 47, 5]] as const) dab(p, path(`M${x - r} ${y}L${x} ${y - r * 1.9}L${x + r} ${y}Z`), "#6fa2a6");
        dab(p, ring(3, 20, 2.4), RED);
      } else if (subject % 4 === 1) {
        ink(p, path("M-3 46C-4 38 0 32 4 24M-2 40C-6 34-7 30-6 26M0 33C4 32 6 30 7 26"), 0.9, "#2f7d5a");
        dab(p, blossom(4, 23, 2.6), "#8a4c86");
      } else if (subject % 4 === 2) {
        for (let index = 0; index < 4; index += 1) ink(p, path(`M${4.6 - index * 3.2} 18V${40 - index * 4}`), 1.2, INK);
        dab(p, box(-6, 40, 2.6, 2.6), RED);
      } else {
        dab(p, path("M-5 32C-1 26 4 27 5 31L7 29V35L5 33C3 37-2 38-5 32Z"), "#e4583f");
        ink(p, path("M-6 42C-2 40 2 44 6 41"), 0.5, "#2c6e8f");
      }
    },
  });
  piece(p, path("M-12 55H12V58H-12Z"), DARK_WOOD, { band: 0.3, gap: 0 });
}
