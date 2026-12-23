import { Carvings, type Press } from "../art/press";
import { drawProp, type Prop } from "../art/props";
import { drawPuppet, type Look, type Pose } from "../art/puppet";
import { blend, CYCLE, POSES, walking, type Gait, type Grip, type PoseName } from "./poses";

/**
 * One beat of a script, in seconds. A negative beat may be cut short as soon as something else is
 * wanted; a positive one is a movement that has to be finished.
 */
export type Beat = number;
export type Script = Generator<Beat, void, void>;

/** Speeds in units per second: a grown person is 100 units high. */
export const STROLL = 27;
export const STRIDE = 52;
export const HURRY = 92;

const ease = (dt: number, tau: number) => 1 - Math.exp(-dt / tau);

/** A puppet with a script: walks, takes things up and strikes poses, one after the other. */
export class Actor {
  dir: 1 | -1 = 1;
  pose: PoseName = "stand";
  gait: Gait = "easy";
  prop: Prop | null = null;
  asleep = false;
  /** Height of the seat: a stool, or the higher chair behind the desk. */
  seat = 30;
  /** Floor under the feet; helpers sit a little nearer to the audience. */
  y = 0;
  /** What the near hand holds on to, in the room. */
  grip: (() => Grip) | null = null;
  /** Holds perfectly still, so that the room need not be drawn again. */
  still = false;
  shown = 1;
  private alpha = 1;
  private flip = 1;
  private t: number;
  private phase = 0;
  private pace = 0;
  private sway = 0;
  private q: Pose = POSES.stand(0);
  private script: Script | null = null;
  private wait = 0;
  private loose = true;
  private target: number | null = null;
  private speed = STRIDE;

  constructor(readonly look: Look, public x: number, readonly size = 1, seed = 0) {
    this.t = seed * 7.3;
  }

  get walking() {
    return this.target !== null;
  }

  get gone() {
    return this.alpha <= 0 && this.shown === 0;
  }

  /** Where they stand, or will stand in a moment. */
  get place() {
    return this.target ?? this.x;
  }

  /** Whether another script may begin without breaking off a movement. */
  get free() {
    return !this.script || this.loose;
  }

  get headY() {
    return this.y - (this.q.hip + 62 * Math.cos(this.q.lean)) * this.size;
  }

  get headX() {
    return this.x + this.dir * 34 * Math.sin(this.q.lean) * this.size;
  }

  play(script: Script) {
    this.script = script;
    this.wait = 0;
    this.loose = true;
    this.target = null;
    this.still = false;
  }

  *go(x: number, speed = STRIDE, gait: Gait = "easy"): Script {
    if (Math.abs(x - this.x) < 2) return;
    this.still = false;
    this.grip = null;
    this.target = x;
    this.speed = speed;
    this.gait = gait;
    while (this.target !== null) yield -0.0001;
  }

  /** Takes the place at once, as when the curtain rises on a play that is already going on. */
  stand(x: number) {
    this.x = x;
    this.target = null;
    this.pace = 0;
    this.flip = this.dir;
    this.alpha = this.shown;
    this.q = this.wanted();
  }

  private wanted(): Pose {
    let grip: Grip | undefined;
    if (this.grip) {
      const at = this.grip();
      // From the room into the puppet's own measure, seen from its shoulder.
      const { hip, lean } = this.q;
      grip = {
        x: (at.x - this.x) * this.dir / this.size + 0.6 - 28 * Math.sin(lean),
        y: (at.y - this.y) / this.size + hip + 28 * Math.cos(lean),
      };
    }
    const pose = (POSES[this.pose] as (t: number, grip?: Grip) => Pose)(this.t, grip);
    return pose.sit === 1 ? { ...pose, hip: this.seat } : pose;
  }

  /** Returns whether anything about the puppet has changed. */
  update(dt: number) {
    const rested = this.still;
    this.wait -= dt;
    while (this.script && this.wait <= 0) {
      const beat = this.script.next();
      if (beat.done === true) {
        this.script = null;
        this.loose = true;
        break;
      }
      this.loose = beat.value < 0;
      this.wait += Math.abs(beat.value);
      if (this.target !== null) break;
    }
    if (this.still) return false;
    // Time passes in long steps while nobody moves; the first movement after it is a short one.
    if (rested) dt = Math.min(dt, 1 / 30);

    this.t += dt;
    this.alpha += Math.sign(this.shown - this.alpha) * Math.min(Math.abs(this.shown - this.alpha), dt * 4);
    let drift = 0;
    if (this.target !== null) {
      const distance = this.target - this.x;
      const step = this.speed * this.size * dt;
      this.pace = Math.min(1, this.pace + dt * 7);
      if (Math.abs(distance) <= step) {
        this.x = this.target;
        this.target = null;
        this.wait = 0;
      } else {
        this.dir = distance > 0 ? 1 : -1;
        this.x += this.dir * step;
      }
      this.phase += Math.min(Math.abs(distance), step) / this.size / CYCLE;
      drift = -4.5 + 2 * Math.sin(this.phase * 4 * Math.PI);
    } else this.pace = Math.max(0, this.pace - dt * 6);
    this.flip += (this.dir - this.flip) * ease(dt, 0.055);

    const goal = this.pace > 0 ? blend(this.wanted(), walking(this.phase, this.gait), this.pace) : this.wanted();
    const next = blend(this.q, goal, ease(dt, this.pace >= 1 ? 0.045 : 0.12));
    drift -= (next.nx - this.q.nx) / dt * 0.035;
    this.sway += (Math.max(-7, Math.min(7, drift)) - this.sway) * ease(dt, 0.13);
    this.q = next;
    return true;
  }

  draw(p: Press, carvings: Carvings) {
    const { c } = p;
    if (this.alpha <= 0) return;
    c.save();
    c.globalAlpha *= this.alpha;
    c.translate(this.x, this.y);
    c.scale(this.flip * this.size, this.size);
    const { prop } = this;
    drawPuppet(p, carvings, this.look, this.q, this.sway, this.asleep, prop ? (hands) => drawProp(p, prop, hands, this.t, this.look.trim) : undefined);
    c.restore();
  }
}
