import type { GirlId } from "../girls/girl";
import type { Brush } from "../sheet/brush";
import { mix, penOf } from "./palette";

/*
 * The cursor, her partner: it is where the work is, in her window or as a spinner over her head, and
 * where there is no place for it, it is not to be seen. It is solid while the agent has the word. At
 * rest she may sit on it: then it is hollow, as in every terminal that nobody is typing in.
 */

export type Spot = {
  x: number;
  y: number;
  w: number;
  h: number;
  /** Turns into the spinner of her CLI. */
  spins?: boolean;
  /** She sits on it. */
  behind?: boolean;
  /** Waits for an answer. */
  blinks?: boolean;
};

const { sin, cos, PI, abs, max, min, floor, exp } = Math;
/** How far the spinner reaches from its middle, as a part of its width. */
export const SPINS = 0.62;

export class Caret {
  /** It has a place where it is seen, and how much of it. */
  private there = false;
  private solid = 0;
  private blinks = false;
  private x = 0;
  private y = 0;
  private w = 5;
  private h = 11;
  private spin = 0;
  /** Where she sits on it, or sat last, and how much of that is to be seen. */
  private seat: Spot = { x: 0, y: 0, w: 0, h: 0 };
  private sits = 0;

  constructor(private readonly id: GirlId) {}

  update(dt: number, goal: Spot | null, solid: boolean) {
    if (goal?.behind) this.seat = goal;
    const rest = (goal?.behind ? 1 : 0) - this.sits;
    this.sits += abs(rest) < 0.02 ? rest : rest * min(1, dt * 9);
    this.solid += ((solid ? 1 : 0) - this.solid) * min(1, dt * 6);
    if (goal && !goal.behind) {
      // It hops from one place of work to the next, and keeps close to what moves. When it had none it is simply there.
      const pull = this.there ? 1 - exp(-dt * (abs(goal.x - this.x) < 26 ? 70 : 14)) : 1;
      this.x += (goal.x - this.x) * pull;
      this.y += (goal.y - this.y) * pull;
      this.w += (goal.w - this.w) * pull;
      this.h += (goal.h - this.h) * pull;
      this.spin += ((goal.spins ? 1 : 0) - this.spin) * (this.there ? min(1, dt * 12) : 1);
      this.blinks = Boolean(goal.blinks);
      this.there = true;
    } else this.there = false;
  }

  /** It appears or goes. */
  get fades() { return this.there && this.solid > 0.02 && this.solid < 0.98; }

  trace(out: number[], time: number) {
    const { there, spin } = this;
    out.push(this.sits * 6);
    if (there) out.push(this.x, this.y, this.w, this.h, this.solid * 6, spin > 0.02 ? floor(time * 15) : 0, this.blinks ? floor(time * 1.9) * 9 : 0);
    else out.push(0, 0, 0, 0, 0, 0, 0);
  }

  /** What she sits on. `paint` is how much of her own paint is left: its colour fades with it, and below nothing it is drawn in the ink of her pattern. */
  under(brush: Brush, paint: number) {
    const { seat: { x, y, w, h }, sits } = this;
    if (sits < 0.02) return;
    const { bg, muted, cursor } = brush.palette;
    const left = max(0, paint), color = paint > 0 ? mix(muted, cursor, left) : mix(muted, penOf(brush.palette, true), -paint);
    brush.fill(x, y, w, h, mix(bg, color, 0.16), sits);
    brush.frame(x, y, w, h, color, brush.dpr * (1 + 0.5 * left), sits * (0.6 + 0.4 * left));
  }

  draw(brush: Brush, time: number) {
    if (!this.there) return;
    const { x, y, w, h, solid } = this;
    const { cursor: color } = brush.palette;
    if (this.spin > 0.5) this.drawSpinner(brush, color, x + w / 2, y + h / 2, w * SPINS, time);
    else if (solid > 0.02 && !(this.blinks && floor(time * 1.9) % 2)) brush.fill(x, y, w, h, color, solid);
  }

  /** While the agent thinks, everybody knows it from the spinner of their own CLI. */
  private drawSpinner(brush: Brush, color: string, x: number, y: number, r: number, t: number) {
    const step = floor(t * 7);
    if (this.id === "claude") {
      const long = [0.4, 0.62, 0.85, 1, 0.85, 0.62][step % 6] * r;
      for (let i = 0; i < 8; i += 1) {
        const a = i * PI / 4 + floor(t * 2.3) * 0.2;
        brush.line(x + cos(a) * r * 0.12, y + sin(a) * r * 0.12, x + cos(a) * long, y + sin(a) * long, color, r * 0.24);
      }
    } else if (this.id === "codex") {
      for (let i = 0; i < 3; i += 1) brush.oval(x + (i - 1) * r * 0.86, y - r * 0.3 * max(0, sin(t * 4 - i * 0.9)), r * 0.3, r * 0.3, color, 0.6 + 0.4 * max(0, sin(t * 4 - i * 0.9)));
    } else if (this.id === "antigravity") {
      for (const [i, size] of [[0, 1], [1, 0.62]] as const) {
        const a = t * 2.2 + i * PI;
        brush.star(x + cos(a) * r * 0.62, y + sin(a) * r * 0.34, r * size * (0.8 + 0.2 * sin(t * 5 + i)), color);
      }
    } else if (this.id === "deepseek") {
      for (let i = 0; i < 3; i += 1) {
        const u = (t * 0.7 + i / 3) % 1;
        const size = r * (0.24 + 0.1 * i);
        brush.oval(x + sin(u * 7 + i * 2) * r * 0.4, y + r * (0.9 - 1.8 * u), size, size, color, sin(PI * u), r * 0.16);
      }
    } else {
      const lit = [0, 1, 2, 3, 4, 3, 2, 1][step % 8];
      for (let i = 0; i < 5; i += 1) brush.fill(x - r + i * r * 0.42, y - r * 0.17, r * 0.34, r * 0.34, color, [1, 0.5][abs(i - lit)] ?? 0.2);
    }
  }
}
