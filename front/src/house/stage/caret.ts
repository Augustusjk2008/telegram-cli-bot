import type { GirlId } from "../girls/cast";
import type { Palette } from "./palette";
import { star } from "./shapes";

/*
 * The cursor, her partner: it is always where the work is. As in every terminal it is solid while the
 * agent has the word and hollow while nobody is typing.
 */

export type Spot = {
  x: number;
  y: number;
  w: number;
  h: number;
  /** Turns into the spinner of her CLI. */
  spins?: boolean;
  /** She sits on it or leans on it. */
  behind?: boolean;
  /** Waits for an answer. */
  blinks?: boolean;
};

const { sin, cos, PI, abs, max, min, floor, exp } = Math;

export class Caret {
  behind = false;
  private blinks = false;
  private x = 0;
  private y = 0;
  private w = 5;
  private h = 11;
  private hollow = 1;
  private spin = 0;
  private started = false;

  constructor(private readonly id: GirlId) {}

  update(dt: number, goal: Spot, solid: boolean) {
    // It hops from one place of work to the next, and keeps close to what moves.
    const pull = this.started ? 1 - exp(-dt * (abs(goal.x - this.x) < 26 ? 70 : 14)) : 1;
    this.started = true;
    this.x += (goal.x - this.x) * pull;
    this.y += (goal.y - this.y) * pull;
    this.w += (goal.w - this.w) * pull;
    this.h += (goal.h - this.h) * pull;
    this.spin += ((goal.spins ? 1 : 0) - this.spin) * min(1, dt * 12);
    this.hollow += ((solid ? 0 : 1) - this.hollow) * min(1, dt * 6);
    this.behind = Boolean(goal.behind);
    this.blinks = Boolean(goal.blinks);
  }

  trace(out: number[], time: number) {
    out.push(this.x, this.y, this.w, this.h, this.hollow * 6, this.spin > 0.02 ? floor(time * 15) : 0, this.blinks ? floor(time * 1.9) * 9 : 0);
  }

  draw(c: CanvasRenderingContext2D, palette: Palette, k: number, time: number) {
    const { x, y, w, h, hollow } = this;
    if (this.spin > 0.5) return this.drawSpinner(c, palette.cursor, x + w / 2, y + h / 2, w * 0.62, time);
    if (this.blinks && floor(time * 1.9) % 2) return undefined;
    c.save();
    if (hollow < 0.98) {
      c.globalAlpha = 1 - hollow;
      c.fillStyle = palette.cursor;
      c.fillRect(x, y, w, h);
    }
    if (hollow > 0.02) {
      // Just enough colour in it for somebody to sit on.
      c.globalAlpha = hollow * 0.16;
      c.fillStyle = palette.cursor;
      c.fillRect(x, y, w, h);
      c.globalAlpha = hollow;
      c.strokeStyle = palette.cursor;
      c.lineWidth = max(1.1, 1.4 / k);
      c.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    }
    c.restore();
  }

  /** While the agent thinks, everybody knows it from the spinner of their own CLI. */
  private drawSpinner(c: CanvasRenderingContext2D, color: string, x: number, y: number, r: number, t: number) {
    const line = (from: number, to: number, a: number) => {
      c.beginPath();
      c.moveTo(x + cos(a) * from, y + sin(a) * from);
      c.lineTo(x + cos(a) * to, y + sin(a) * to);
      c.stroke();
    };
    c.save();
    c.fillStyle = color;
    c.strokeStyle = color;
    c.lineCap = "round";
    const step = floor(t * 7);
    if (this.id === "claude") {
      c.lineWidth = r * 0.24;
      for (let i = 0; i < 8; i += 1) line(r * 0.16, [0.4, 0.62, 0.85, 1, 0.85, 0.62][step % 6] * r, i * PI / 4 + floor(t * 2.3) * 0.2);
    } else if (this.id === "codex") {
      for (let i = 0; i < 3; i += 1) {
        c.globalAlpha = 0.25 + 0.75 * max(0, sin(t * 4 - i * 0.9));
        c.beginPath();
        c.arc(x + (i - 1) * r * 0.78, y, r * 0.26, 0, PI * 2);
        c.fill();
      }
    } else if (this.id === "antigravity") {
      for (const [i, size] of [[0, 1], [1, 0.62]] as const) {
        const a = t * 2.2 + i * PI;
        c.fill(star(x + cos(a) * r * 0.62, y + sin(a) * r * 0.34, r * size * (0.7 + 0.2 * sin(t * 5 + i)), 0, 0.26));
      }
    } else if (this.id === "deepseek") {
      c.lineWidth = r * 0.2;
      for (let i = 0; i < 3; i += 1) {
        const u = (t * 0.7 + i / 3) % 1;
        c.globalAlpha = sin(PI * u);
        c.beginPath();
        c.arc(x + sin(u * 7 + i * 2) * r * 0.4, y + r * (0.9 - 1.8 * u), r * (0.18 + 0.1 * i), 0, PI * 2);
        c.stroke();
      }
    } else {
      const lit = [0, 1, 2, 3, 4, 3, 2, 1][step % 8];
      for (let i = 0; i < 5; i += 1) {
        c.globalAlpha = [1, 0.5][abs(i - lit)] ?? 0.2;
        c.fillRect(x - r + i * r * 0.42, y - r * 0.17, r * 0.34, r * 0.34);
      }
    }
    c.restore();
  }
}
