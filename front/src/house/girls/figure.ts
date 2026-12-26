import { clamp, lerp, smoothstep, type P } from "./geo";
import type { Held, Look, Prop } from "./girl";
import type { Layer } from "./mesh";
import { poseAt, REST, type Face, type Pose, type PoseName } from "./poses";
import type { Side } from "./puppet";
import type { Strand } from "./strand";

/*
 * What the page knows about somebody it draws, however she is built: where she is, what she does and
 * how it blows round her. girl.ts is a small whole figure, half.ts a large one behind a desk.
 */

const { sin, abs, max, min } = Math;

/** How something hangs: how far its root is turned, how firmly it keeps its shape, how soon it rests, how far it swings and how much wind it catches. */
type Hang = { tilt: number; stiff: number; damp: number; reach: number; gust: number; sway?: (u: number) => number };

export abstract class Figure {
  x = 0;
  /** -1 looks left, 1 looks right; it passes through 0 on the way. */
  facing = 1;
  q: Pose = { ...REST };
  pose: PoseName = "stand";
  face: Face = { eyes: "open", mouth: "smile" };
  time = 0;
  /** How far the hem swings. */
  hem = 0;
  /** 1 while she works. At 0 nothing about her moves by itself for long. */
  draught = 1;
  held: Held | null = null;
  /** Nobody sees her yet: she is in her pose at once, and her hair where it will hang. */
  laid = false;
  /** She sits behind the edge of a desk: where her picture ends below, it is cut and has no outline. */
  readonly desk: boolean = false;
  /** Her hands put something away or take up something else, and that is quick. */
  get reaching() { return false; }
  protected started = false;
  protected readonly wrists: Record<Side, P> = { near: [0, 0], far: [0, 0] };
  private was = { x: 0, m: 1, v: 0 };

  constructor(readonly look: Look) {}

  /** Mirrors a length that is given for somebody who looks right. */
  get m() { return this.facing < 0 ? -1 : 1; }
  get turnedness() { return smoothstep(abs(this.facing)); }
  protected get roll() { return this.q.hr + this.q.lean * 0.55; }

  /** From her to the room. */
  room([x, y]: P): [number, number] { return [this.x + this.m * x, y]; }

  /** The pose as numbers; `extra` is what a script wants on top of it. */
  goal(pose: PoseName, t: number, extra: Partial<Pose> | null): Pose { return { ...REST, ...poseAt(pose, t, this.draught), ...extra }; }

  /** A point of the head, seen from its middle; the head has a radius of 18. */
  abstract headPoint(x: number, y: number, z?: number): [number, number];
  abstract update(dt: number): void;
  /** Where everything is, in units: two pictures with the same trace look the same. */
  abstract trace(out: number[]): void;
  /** How far she reaches to the left and to the right of her feet, looking to the right. */
  abstract across(): P;
  /** All of her with what she holds, from back to front. */
  abstract parts(): readonly Layer[];
  props(): Prop[] | undefined { return this.held?.(this.wrists); }

  /** Lets everything that hangs on her follow her for `dt` seconds. */
  protected swing(dt: number, floor: number) {
    const { m, was, time, draught } = this;
    const settle = !this.started || this.laid;
    const steps = settle ? 1 : max(1, Math.round(dt * 60));
    // What she does in the room, seen from herself: hair stays behind when she starts, and swings on when she stops.
    const v = settle ? 0 : (this.x - was.x) * m / dt;
    const push: P = settle ? [0, 0] : m !== was.m ? [-30, 0] : [(was.v - v) * 0.42, 0];
    this.was = { x: this.x, m, v };
    const trail = clamp(v * 0.0026, -0.2, 0.2);
    const run = (strand: Strand, [x, y]: P, phase: number, { tilt, stiff, damp, reach, gust, sway }: Hang) => {
      if (settle) { strand.place(x, y, tilt); return; }
      const draft = (sin(time * 1.1 - phase * 0.55) + 0.5 * sin(time * 2.3 + phase)) * gust * draught - trail;
      const wind = sway ?? ((u: number) => draft * u);
      const blow = wind(1);
      if (!push[0] && strand.carry(x, y, tilt, blow)) return;
      for (let k = 0; k < steps; k += 1) strand.step(dt / steps, x, y, { tilt, stiff, damp, wind, reach, floor, push: k ? [0, 0] : [push[0] * steps * (reach < 0.45 ? 0.7 : 1), 0] });
      strand.watch(dt / steps, tilt, blow);
    };
    this.started = true;
    return { run, trail };
  }
  /** Whoever rests has hair that comes to rest sooner. */
  protected calm(damp: number) { return lerp(8, damp + 0.8, this.draught); }
}
