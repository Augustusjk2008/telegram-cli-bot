import { clamp, lerp, type P } from "./geo";
import { figureOf } from "./bodies";
import type { Figure } from "./figure";
import type { Look } from "./girl";
import { REST, type Face, type Pose, type PoseName } from "./poses";

/*
 * Movement. A script says what somebody does, a pose says how it looks, and springs get her there.
 * The poses are the same for everybody; the springs are not, and that is what makes five characters.
 */

export type Temper = {
  /** How fast a movement arrives (per second), and how it settles: below 1 it overshoots. */
  speed: number;
  settle: number;
  /** Walking: units a second, and how high she bobs. */
  walk: number;
  bob: number;
  /** Hovers this far above the floor instead of walking. */
  float?: number;
  /** Moves in steps, so many a second. */
  beat?: number;
};

/** Seconds to wait; a negative wait ends as soon as something else is wanted. */
export type Script = Generator<number, void, void>;

const { sin, cos, PI, abs, max } = Math;
const KEYS = Object.keys(REST) as (keyof Pose)[];
/** What has to be quick, or slow, compared with the rest of the body. */
const HASTE: Partial<Record<keyof Pose, number>> = { nx: 1.5, ny: 1.5, fx: 1.5, fy: 1.5, lid: 5, gx: 4, gy: 4, ax: 2, ay: 2, bx: 2, by: 2, squash: 2.4, lift: 1.5, blush: 0.6, arms: 6, brow: 2 };
/** How far the end of whatever hangs on it travels, in units: her head with her back, for example. What is left out moves nothing far. */
const LEVER: Partial<Record<keyof Pose, number>> = { nx: 1, ny: 1, fx: 1, fy: 1, ax: 1, ay: 1, bx: 1, by: 1, hip: 1, lift: 1, lean: 45, hr: 22, hp: 14, hy: 12, squash: 90 };
/** Units a second. Hands that type stay below, and a limb that is on its way to another pose is faster only for a fifth of a second. */
const FAST = 36;
/** Seconds for which hair and skirt swing after it. */
const SWING = 0.7;
/** Seconds that a blink takes. */
const BLINK = 0.17;
/** These would look broken if they swung past their aim. */
const FIRM = new Set<keyof Pose>(["lid", "sit", "ax", "ay", "bx", "by", "arms", "gx", "gy", "blush", "brow", "hip"]);

export class Actor {
  readonly girl: Figure;
  pose: PoseName = "stand";
  /** On top of the pose, for what depends on the room. */
  extra: Partial<Pose> | null = null;
  face: Face = { eyes: "open", mouth: "smile" };
  dir: 1 | -1 = 1;
  /** Where she looks, in the room. */
  look: (() => P) | null = null;
  talking = false;
  /** Her own clock, so that two of them never move alike. */
  t: number;
  /** Seconds since she has taken this pose. */
  age = 0;
  /** How fast the fastest part of her moves, in units a second. */
  private rush = 0;
  private readonly v = new Float64Array(KEYS.length);
  private readonly w = new Float64Array(KEYS.length);
  private readonly drag = new Float64Array(KEYS.length);
  private script: Script | null = null;
  private wait = 0;
  private loose = true;
  private target: number | null = null;
  private pace = 0;
  private phase = 0;
  private stride = 0;
  private blink: number;
  private saved = 0;
  private hop: { t: number; high: number } | null = null;

  constructor(look: Look, readonly temper: Temper, seed = 0) {
    KEYS.forEach((key, i) => {
      this.w[i] = 2 * PI * temper.speed * (HASTE[key] ?? 1);
      this.drag[i] = 2 * (FIRM.has(key) ? 1 : temper.settle) * this.w[i];
    });
    this.girl = figureOf(look);
    this.t = seed * 3.7;
    this.girl.time = seed * 2.1;
    this.blink = 0.6 + (seed * 0.77) % 3;
  }

  get free() { return !this.script || this.loose; }
  get walking() { return this.target !== null; }
  get blinking() { return this.blink < BLINK; }
  /** She moves so fast that every picture counts. */
  get lively() { return this.walking || this.hop !== null || this.rush > FAST || this.dir !== this.girl.facing || this.girl.reaching; }
  /** She has just moved, and is still coming to rest. */
  get settling() { return this.age < SWING; }

  play(script: Script) {
    this.script = script;
    this.wait = 0;
    // Free again when the script says so, not before it has begun.
    this.loose = false;
    this.target = null;
    this.extra = null;
    this.look = null;
    this.talking = false;
  }

  strike(pose: PoseName, face: Partial<Face> = {}) {
    if (pose !== this.pose) this.age = 0;
    this.pose = pose;
    Object.assign(this.face, { eyes: "open", mouth: "smile" }, face);
  }

  *go(x: number, pace = 1): Script {
    if (abs(x - this.girl.x) < 1.5) return;
    this.target = x;
    this.pace = pace;
    while (this.target !== null) yield -0.0001;
  }

  jump(high: number) { this.hop = { t: 0, high }; }

  /** As if she had been doing this for a while. */
  settle(seconds = 3) { for (let t = 0; t < seconds; t += 1 / 30) this.update(1 / 30); }

  update(dt: number) {
    const { temper, girl } = this;
    this.wait -= dt;
    while (this.script && this.wait <= 0) {
      const step = this.script.next();
      if (step.done) { this.script = null; this.loose = true; break; }
      const seconds = step.value as number;
      this.loose = seconds < 0;
      this.wait += abs(seconds);
      if (this.target !== null) break;
    }
    this.t += dt;
    this.age += dt;
    // Somebody who moves in steps saves the time up for the next one. At a desk that would leave her arms halfway for all to see.
    if (temper.beat && !girl.desk) {
      this.saved += dt;
      if (this.saved < 1 / temper.beat - 0.001) return;
      dt = this.saved;
      this.saved = 0;
    }
    if (dt <= 0) return;
    this.move(dt);
    girl.facing = clamp(girl.facing + Math.sign(this.dir - girl.facing) * Math.min(abs(this.dir - girl.facing), dt / 0.13), -1, 1);
    const [lean, x] = [girl.q.lean, girl.x];
    this.spring(dt, this.wanted());
    this.close(dt);
    girl.face = this.face;
    girl.pose = this.pose;
    girl.hem = clamp(girl.hem + ((-(girl.x - x) / dt * 0.05 * girl.m - (girl.q.lean - lean) / dt * 1.2) - girl.hem) * Math.min(1, dt * 7), -4, 4);
    girl.update(dt);
  }

  private wanted(): Pose {
    const { temper, girl, t } = this;
    const goal = girl.goal(this.pose, t, this.extra);
    // At a desk she sits like everybody else.
    if (temper.float && !goal.sit && !girl.desk) {
      goal.lift += temper.float + 1.8 * sin(t * 1.5) * girl.draught;
      goal.by += 5;
      goal.bx -= 1.5;
      goal.ay += 1.6;
    }
    if (this.look) {
      const [x, y] = this.look();
      const [hx, hy] = girl.room(girl.headPoint(0, 0));
      const dx = (x - hx) * girl.m / 60;
      const dy = (y - hy) / 60;
      goal.gx = clamp(dx * 1.4, -1, 1);
      goal.gy = clamp(dy * 1.4, -1, 1);
      goal.hp += clamp(dy * 0.22, -0.22, 0.2);
      goal.hy = clamp(0.3 + dx * 0.24, 0.05, 0.55);
    }
    if (this.talking) goal.talk = clamp(0.5 + 0.5 * sin(t * 17) + 0.3 * sin(t * 11.3)) * (sin(t * 2.1) > -0.8 ? 1 : 0);
    return goal;
  }

  private move(dt: number) {
    const { temper, girl } = this;
    this.stride = max(0, this.stride - dt * 7);
    if (this.target === null) return;
    const distance = this.target - girl.x;
    const step = temper.walk * this.pace * dt;
    if (abs(distance) > 1) this.dir = distance > 0 ? 1 : -1;
    this.stride = Math.min(1, this.stride + dt * 14);
    this.phase += Math.min(step, abs(distance)) / 17;
    if (abs(distance) > step) { girl.x += Math.sign(distance) * step; return; }
    girl.x = this.target;
    this.target = null;
    this.wait = 0;
  }

  /** The walk, laid over the pose. */
  private walk(goal: Pose) {
    const { temper, stride, phase } = this;
    if (temper.float) {
      goal.lean = lerp(goal.lean, 0.2, stride);
      goal.bx -= 4 * stride;
      goal.ax -= 3 * stride;
      goal.by += 3 * stride;
      return;
    }
    const foot = (at: number) => {
      const u = ((at % 1) + 1) % 1;
      return u < 0.55 ? [4.4 - 8.8 * u / 0.55, 0] : [-4.4 + 8.8 * (u - 0.55) / 0.45, 3.6 * sin(PI * (u - 0.55) / 0.45)];
    };
    const [ax, ay] = foot(phase);
    const [bx, by] = foot(phase + 0.5);
    const swing = sin(2 * PI * phase);
    Object.assign(goal, { ax: lerp(goal.ax, ax - 1.5, stride), ay: ay * stride, bx: lerp(goal.bx, bx + 1.5, stride), by: by * stride });
    goal.hip = lerp(goal.hip, 32.6 + temper.bob * abs(cos(2 * PI * phase)), stride);
    goal.lean += 0.06 * stride;
    if (this.pose === "stand") { goal.nx = -swing * 6; goal.fx = swing * 6; }
    goal.hr += 0.03 * swing * stride * (0.4 + temper.bob);
  }

  /** Down before up, and down again on landing. */
  private leap(dt: number, goal: Pose) {
    const { hop } = this;
    if (!hop) return;
    hop.t += dt;
    const u = hop.t;
    if (u < 0.13) { goal.squash = 0.86; goal.hip -= 3; }
    else if (u < 0.55) { goal.lift += hop.high * sin(PI * (u - 0.13) / 0.42); goal.squash = 1.05; goal.ay += 3; goal.by += 5; }
    else if (u < 0.68) { goal.squash = 0.88; goal.hip -= 2; }
    else this.hop = null;
  }

  private spring(dt: number, goal: Pose) {
    const { girl, girl: { q }, v } = this;
    if (this.stride > 0) this.walk(goal);
    this.leap(dt, goal);
    const steps = girl.laid ? 0 : Math.ceil(dt * 90);
    const h = dt / steps;
    this.rush = 0;
    for (let k = 0; k < KEYS.length; k += 1) {
      const key = KEYS[k];
      const w = this.w[k];
      const target = goal[key];
      if (!steps) { q[key] = target; v[k] = 0; continue; }
      let value = q[key], speed = v[k];
      // Keep the substeps in doubles, without looking up the property for each one.
      const hold = 1 + this.drag[k] * h + w * w * h * h;
      for (let i = 0; i < steps; i += 1) {
        speed = (speed + w * w * (target - value) * h) / hold;
        value += speed * h;
      }
      q[key] = value;
      v[k] = speed;
      this.rush = max(this.rush, abs(speed) * (LEVER[key] ?? 0));
    }
    q.lift = max(0, q.lift);
  }

  private close(dt: number) {
    const { girl: { q, draught }, t } = this;
    this.blink -= dt;
    if (this.blink < BLINK && this.blink > 0) q.lid = Math.min(q.lid, abs(this.blink - BLINK / 2) / (BLINK / 2));
    else if (this.blink <= 0) this.blink = (1.6 + (t * 7.31 % 1) * 3.8 * (t % 5 < 0.7 ? 0.06 : 1)) * (draught ? 1 : 2.4);
  }
}
