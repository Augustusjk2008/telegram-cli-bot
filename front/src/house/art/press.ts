/*
 * Cut leather. Every shape of the house is drawn through a press: before a lamp it is coloured,
 * with a dark cut edge and light shining through its holes; without one only its lines are seen.
 */

export type Press = {
  c: CanvasRenderingContext2D;
  lit: boolean;
  /** One device pixel, in the units of the drawing. */
  fine: number;
  /** What shines through a hole. */
  silk: string;
  /** The cut edge; without a lamp it is all there is to see. */
  edge: string;
  /** Hides what is behind a piece where no lamp is lit. */
  base: string;
};

export const INK = "#26121a";

export const path = (d: string) => new Path2D(d);

type PieceOptions = {
  /** Width of the dark edge, and of the light line inside it. */
  band?: number;
  gap?: number;
  /** Drawn on the leather and cut off at its edge. */
  inner?: () => void;
};

export function piece(p: Press, shape: Path2D, fill: string, { band = 0.9, gap = 0.7, inner }: PieceOptions = {}) {
  const { c } = p;
  if (!p.lit) {
    c.fillStyle = p.base;
    c.fill(shape);
    if (inner) {
      c.save();
      c.clip(shape);
      inner();
      c.restore();
    }
    c.strokeStyle = p.edge;
    c.lineWidth = Math.max(p.fine, 0.62);
    c.lineJoin = "round";
    c.stroke(shape);
    return;
  }
  c.save();
  c.clip(shape);
  c.fillStyle = fill;
  c.fill(shape);
  inner?.();
  c.lineJoin = "round";
  if (gap >= p.fine * 0.7) {
    c.strokeStyle = p.silk;
    c.lineWidth = 2 * (band + gap);
    c.stroke(shape);
  }
  if (band > 0) {
    c.strokeStyle = p.edge;
    c.lineWidth = 2 * Math.max(band, p.fine * 0.8);
    c.stroke(shape);
  }
  c.restore();
}

/** A faint line where no lamp is lit: detail inside a piece. */
function trace(p: Press, shape: Path2D, strength: number) {
  const { c } = p;
  c.save();
  c.globalAlpha *= strength;
  c.strokeStyle = p.edge;
  c.lineWidth = Math.max(p.fine * 0.8, 0.4);
  c.lineCap = "round";
  c.stroke(shape);
  c.restore();
}

/** A hole: the lamp behind the leather. */
export function hole(p: Press, shape: Path2D) {
  if (!p.lit) return trace(p, shape, 0.5);
  p.c.fillStyle = p.silk;
  p.c.fill(shape);
}

/** A cut line with light in it; left out where it would be finer than the screen. */
export function slit(p: Press, shape: Path2D, width: number) {
  if (width < p.fine * 0.5) return;
  if (!p.lit) return trace(p, shape, 0.5);
  const { c } = p;
  c.save();
  c.lineCap = "round";
  c.lineJoin = "round";
  c.strokeStyle = p.silk;
  c.lineWidth = width;
  c.stroke(shape);
  c.restore();
}

/** A drawn line. */
export function ink(p: Press, shape: Path2D, width: number, color = p.edge) {
  const { c } = p;
  c.save();
  c.lineCap = "round";
  c.lineJoin = "round";
  c.strokeStyle = p.lit ? color : p.edge;
  c.lineWidth = Math.max(p.fine * 0.8, p.lit ? width : Math.min(width, 0.6));
  c.stroke(shape);
  c.restore();
}

/** A spot of colour without an edge. */
export function dab(p: Press, shape: Path2D, color: string) {
  if (!p.lit) return trace(p, shape, 0.7);
  p.c.fillStyle = color;
  p.c.fill(shape);
}

export const ring = (x: number, y: number, r: number) => {
  const shape = new Path2D();
  shape.arc(x, y, r, 0, Math.PI * 2);
  return shape;
};

export const box = (x: number, y: number, width: number, height: number) => {
  const shape = new Path2D();
  shape.rect(x, y, width, height);
  return shape;
};

/** Rings within rings: the sign of light and water all over the house. */
export function rings(x: number, y: number, r: number, count: number) {
  const shape = new Path2D();
  for (let index = 1; index <= count; index += 1) {
    const q = r * index / count;
    shape.moveTo(x + q, y);
    shape.arc(x, y, q, 0, Math.PI * 2);
  }
  return shape;
}

/** Plum blossom of round petals. */
export function blossom(x: number, y: number, r: number, turn = -Math.PI / 2, petals = 5) {
  const shape = new Path2D();
  for (let index = 0; index < petals; index += 1) {
    const angle = turn + index * 2 * Math.PI / petals;
    const u = x + Math.cos(angle) * r * 0.6;
    const v = y + Math.sin(angle) * r * 0.6;
    shape.moveTo(u + r * 0.36, v);
    shape.arc(u, v, r * 0.36, 0, Math.PI * 2);
  }
  return shape;
}

/** Rows of half rings: the sea at the hem of a robe, and the river. */
export function sea(x0: number, x1: number, y: number, r: number, rows = 2, count = 3) {
  const shape = new Path2D();
  for (let row = 0; row < rows; row += 1) {
    for (let x = x0 - r + (row % 2) * r; x <= x1 + r; x += 2 * r) {
      for (let index = 0; index < count; index += 1) {
        const q = r * (1 - index / count) * 0.94;
        const v = y - row * r * 0.62;
        shape.moveTo(x - q, v);
        shape.arc(x, v, q, Math.PI, 0);
      }
    }
  }
  return shape;
}

/** A cloud of two curls. */
export function cloud(x: number, y: number, size: number, flip = 1) {
  const at = (u: number, v: number) => [x + u * size * flip, y + v * size] as const;
  const shape = new Path2D();
  shape.moveTo(...at(-1.5, 0.5));
  shape.bezierCurveTo(...at(-0.9, 0.55), ...at(-0.6, 0.4), ...at(-0.45, 0.1));
  shape.bezierCurveTo(...at(-0.3, -0.5), ...at(0.55, -0.5), ...at(0.5, 0.05));
  shape.bezierCurveTo(...at(0.45, 0.4), ...at(-0.05, 0.35), ...at(0.02, 0.05));
  shape.moveTo(...at(0.45, 0.25));
  shape.bezierCurveTo(...at(0.8, -0.1), ...at(1.35, 0.05), ...at(1.2, 0.42));
  shape.bezierCurveTo(...at(1.1, 0.62), ...at(0.8, 0.55), ...at(0.86, 0.36));
  return shape;
}

/** The same colour in less light. */
export function shade(hex: string, amount: number) {
  const channel = (from: number) => Math.min(255, Math.round(parseInt(hex.slice(from, from + 2), 16) * amount));
  return `#${[1, 3, 5].map((from) => channel(from).toString(16).padStart(2, "0")).join("")}`;
}

export type Reach = readonly [left: number, top: number, right: number, bottom: number];

/** What turns is kept a little larger than the screen needs it, so that it stays sharp at any angle. */
const SPARE = 1.25;

/** Finished carvings at one size: everything is drawn once and then only put somewhere else. */
export class Carvings {
  private readonly kept = new Map<string, { carving: HTMLCanvasElement; reach: Reach }>();

  /** `scale` is the number of device pixels to a unit. */
  constructor(readonly scale: number) {}

  private carving(p: Press, name: string, reach: Reach, scale: number, carve: (p: Press) => void) {
    const key = `${p.lit ? "lit" : p.edge} ${name}`;
    const kept = this.kept.get(key);
    // The wall of a room that has become wider is another one, and takes the place of the last.
    if (kept?.reach.every((value, index) => value === reach[index])) return kept.carving;
    const [left, top, right, bottom] = reach;
    const carving = document.createElement("canvas");
    carving.width = Math.ceil((right - left) * scale - 0.01);
    carving.height = Math.ceil((bottom - top) * scale - 0.01);
    const c = carving.getContext("2d")!;
    c.scale(scale, scale);
    c.translate(-left, -top);
    carve({ ...p, c, fine: 1 / scale });
    this.kept.set(key, { carving, reach });
    return carving;
  }

  /** Something that moves or turns. */
  place(p: Press, name: string, reach: Reach, carve: (p: Press) => void, x: number, y: number, turn = 0) {
    const scale = this.scale * SPARE;
    const carving = this.carving(p, name, reach, scale, carve);
    const { c } = p;
    c.save();
    c.translate(x, y);
    if (turn) c.rotate(turn);
    c.drawImage(carving, reach[0], reach[1], carving.width / scale, carving.height / scale);
    c.restore();
  }

  /** Something that stands still, pixel for pixel. */
  still(p: Press, name: string, reach: Reach, carve: (p: Press) => void) {
    const carving = this.carving(p, name, reach, this.scale, carve);
    p.c.drawImage(carving, reach[0], reach[1], carving.width / this.scale, carving.height / this.scale);
  }
}
