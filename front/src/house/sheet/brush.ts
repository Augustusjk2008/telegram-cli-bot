import type { Look } from "../girls/girl";
import type { Palette } from "../stage/palette";
import { ink, type Batch } from "./batch";
import type { Tile } from "./card";
import type { Runs } from "./runs";

/*
 * Draws round the point on which somebody stands: lengths are units, y = 0 is the floor and up is
 * negative. What is written with it lands in the list as pixels of the screen.
 */

export const MONO = '"JetBrains Mono", "Cascadia Mono", "DejaVu Sans Mono", Consolas, monospace';
export const SANS = '"Segoe UI Variable", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", system-ui, sans-serif';

export type Word = { size: number; color: string; font?: string; weight?: number; align?: "left" | "center" | "right"; alpha?: number };

const { round, max } = Math;

export class Brush {
  /** The point on the floor, pixels of the screen to a unit, and to a pixel of the page. */
  x = 0;
  y = 0;
  k = 1;
  dpr = 1;
  /** Lies on top of the transparency of everything. */
  alpha = 1;

  /** `things` has the pictures of what flies through the air: a thing of a girl, so many pixels to a unit. */
  constructor(readonly batch: Batch, readonly runs: Runs, public palette: Palette, private readonly things: (look: Look, name: string, k: number) => Tile | null) {}

  at(x: number, y: number, k: number, alpha = 1) {
    this.x = x;
    this.y = y;
    this.k = k;
    this.alpha = alpha;
    return this;
  }

  fill(x: number, y: number, w: number, h: number, color: string, alpha = 1) {
    const { k } = this;
    const [left, top] = [round(this.x + x * k), round(this.y + y * k)];
    this.batch.fill(left, top, max(1, round(this.x + (x + w) * k) - left), max(1, round(this.y + (y + h) * k) - top), ink(color, alpha * this.alpha));
  }

  frame(x: number, y: number, w: number, h: number, color: string, width: number, alpha = 1) {
    const { k } = this;
    const [left, top] = [round(this.x + x * k), round(this.y + y * k)];
    this.batch.edge(left, top, round(this.x + (x + w) * k) - left, round(this.y + (y + h) * k) - top, ink(color, alpha * this.alpha), max(1, round(width)));
  }

  /** Lines at forty-five degrees, as in the section of something solid. */
  hatch(x: number, y: number, w: number, h: number, color: string, alpha = 1) {
    const { k, dpr } = this;
    const [left, top] = [round(this.x + x * k), round(this.y + y * k)];
    this.batch.hatch(left, top, round(this.x + (x + w) * k) - left, round(this.y + (y + h) * k) - top, ink(color, alpha * this.alpha), 5 * dpr, 0.8 * dpr);
  }

  line(x0: number, y0: number, x1: number, y1: number, color: string, width: number, alpha = 1) {
    const { k } = this;
    this.batch.line(this.x + x0 * k, this.y + y0 * k, this.x + x1 * k, this.y + y1 * k, ink(color, alpha * this.alpha), max(1, width * k));
  }

  /** With a `width` only its edge. */
  oval(x: number, y: number, rx: number, ry: number, color: string, alpha = 1, width = 0) {
    const { k } = this;
    this.batch.oval(this.x + x * k, this.y + y * k, rx * k, ry * k, ink(color, alpha * this.alpha), width * k);
  }

  /** Four points of light. */
  star(x: number, y: number, r: number, color: string, alpha = 1) {
    this.oval(x, y, r, r * 0.2, color, alpha);
    this.oval(x, y, r * 0.2, r, color, alpha);
  }

  /** Something that nobody holds. */
  thing(look: Look, name: string, x: number, y: number, turn: number, size: number, flip = false) {
    const { k } = this;
    const tile = this.things(look, name, k);
    if (!tile) return;
    const [w, h] = [tile.w * size, tile.h * size];
    const cut = flip ? { ...tile, u0: tile.u1, u1: tile.u0 } : tile;
    this.batch.tile(cut, this.x + x * k - w / 2, this.y + y * k - h / 2, w, h, this.alpha, turn);
  }

  /** A word that stands on (x, y); its size is in units, too. */
  word(text: string, x: number, y: number, { size, color, font = MONO, weight = 400, align = "left", alpha = 1 }: Word) {
    const run = this.runs.of(text, { font, size: max(6, round(size * this.k * 2) / 2), weight, color });
    const from = align === "left" ? 0 : align === "center" ? run.w / 2 : run.w;
    this.batch.run(run, round(this.x + x * this.k - from), round(this.y + y * this.k - run.base), alpha * this.alpha);
    return run.w / this.k;
  }
}
