/*
 * What is drawn, as a list of boxes: lines, frames, hatching, words and girls. A list goes to the
 * graphics card in one piece and is painted in the order in which it was written. All lengths are
 * pixels of the screen, and y goes down.
 */

/** Numbers to a box: where it is 4, what is in it 4, its colour 1, how it is drawn 4. */
export const FLOATS = 13;
export const KIND = { fill: 0, edge: 1, tile: 2, run: 3, line: 4, arc: 5, hatch: 6, oval: 7 } as const;

/** A part of a texture, from 0 to 1, and its size in pixels. */
export type Cut = { u0: number; v0: number; u1: number; v1: number; w: number; h: number };

const seen = new Map<string, number>();

/** A colour as the card wants it. `alpha` comes on top of the one in the colour itself. */
export function ink(hex: string, alpha = 1): number {
  const key = alpha === 1 ? hex : `${hex}/${alpha}`;
  let value = seen.get(key);
  if (value === undefined) {
    const part = (at: number) => parseInt(hex.slice(at, at + 2), 16);
    const own = hex.length > 7 ? part(7) / 255 : 1;
    value = (Math.round(255 * own * alpha) << 24 | part(5) << 16 | part(3) << 8 | part(1)) >>> 0;
    if (seen.size > 4000) seen.clear();
    seen.set(key, value);
  }
  return value;
}

export class Batch {
  floats = new Float32Array(FLOATS * 64);
  private colors = new Uint32Array(this.floats.buffer);
  count = 0;
  /** Raised with every change, so that the card knows when to fetch the list again. */
  version = 0;

  clear() {
    this.count = 0;
    this.version += 1;
    return this;
  }

  private put(kind: number, x: number, y: number, hw: number, hh: number, a: number, b: number, c: number, d: number, color: number, turn = 0, p = 0, q = 0) {
    const at = this.count * FLOATS;
    if (at + FLOATS > this.floats.length) {
      const more = new Float32Array(this.floats.length * 2);
      more.set(this.floats);
      this.floats = more;
      this.colors = new Uint32Array(more.buffer);
    }
    const { floats } = this;
    floats[at] = x; floats[at + 1] = y; floats[at + 2] = hw; floats[at + 3] = hh;
    floats[at + 4] = a; floats[at + 5] = b; floats[at + 6] = c; floats[at + 7] = d;
    this.colors[at + 8] = color;
    floats[at + 9] = kind; floats[at + 10] = turn; floats[at + 11] = p; floats[at + 12] = q;
    this.count += 1;
    this.version += 1;
  }

  fill(x: number, y: number, w: number, h: number, color: number, radius = 0) { this.put(KIND.fill, x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, 0, 0, color, 0, radius); }

  /** A frame; its line lies inside the box. */
  edge(x: number, y: number, w: number, h: number, color: number, width = 1, radius = 0) { this.put(KIND.edge, x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, 0, 0, color, 0, width, radius); }

  /** A line, or with a `dash` the part `on` of every so many pixels of it. */
  line(x0: number, y0: number, x1: number, y1: number, color: number, width = 1, dash = 0, on = dash / 2, from = 0) {
    const [dx, dy] = [x1 - x0, y1 - y0];
    let [x, y] = [(x0 + x1) / 2, (y0 + y1) / 2];
    // Upright and level lines cover whole pixels, or they would be soft.
    const half = width % 2 ? 0.5 : 0;
    if (dx === 0) x = Math.floor(x) + half;
    if (dy === 0) y = Math.floor(y) + half;
    this.put(KIND.line, x, y, Math.hypot(dx, dy) / 2, width / 2, dash, on, from, 0, color, Math.atan2(dy, dx));
  }

  /** Part of a ring; 0 is up, and angles grow clockwise. */
  arc(x: number, y: number, radius: number, from: number, to: number, color: number, width = 1) { this.put(KIND.arc, x, y, radius + width, radius + width, radius, from, to, 0, color, 0, width); }

  /** Slanted lines, `step` pixels apart. */
  hatch(x: number, y: number, w: number, h: number, color: number, step: number, width = 1) { this.put(KIND.hatch, x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, 0, 0, color, 0, step, width); }

  oval(x: number, y: number, rx: number, ry: number, color: number, width = 0) { this.put(KIND.oval, x, y, rx, ry, 0, 0, 0, 0, color, 0, width); }

  /** A girl or a thing out of the texture of all girls. Whoever turns `pale` takes on the colour of the paper; nothing behind her shines through. */
  tile({ u0, v0, u1, v1 }: Cut, x: number, y: number, w: number, h: number, alpha = 1, turn = 0, pale = 0, paper = "#ffffff") { this.put(KIND.tile, x + w / 2, y + h / 2, w / 2, h / 2, u0, v0, u1, v1, ink(paper, alpha), turn, pale); }

  /** Words; with `cut` only so many pixels of them, from the left. */
  run({ u0, v0, u1, v1, w, h }: Cut, x: number, y: number, alpha = 1, cut = w) {
    // While a window grows there may be no room for them yet.
    if (cut <= 0) return;
    const part = Math.min(1, cut / w);
    this.put(KIND.run, x + w * part / 2, y + h / 2, w * part / 2, h / 2, u0, v0, u0 + (u1 - u0) * part, v1, ink("#ffffff", alpha));
  }
}
