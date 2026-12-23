import type { Pose } from "../art/puppet";

/*
 * How people hold themselves. Hands are given from the shoulder, forward and down; an arm is 29 long.
 * `t` runs on for every person, so nobody breathes in time with somebody else.
 */

const { sin, cos, PI } = Math;

const STAND: Pose = { hip: 46, lean: 0, nod: 0, nx: 11, ny: 20, fx: 13, fy: 19, ax: 5, ay: 0, bx: -4, by: 0, sit: 0 };
const SIT: Pose = { ...STAND, hip: 30, sit: 1, nx: 15, ny: 21, fx: 17, fy: 21 };
const KNEEL: Pose = { ...STAND, hip: 16, sit: 2, nx: 13, ny: 20, fx: 15, fy: 20 };

/** Where a hand is wanted, when the pose depends on something in the room. */
export type Grip = { x: number; y: number };

export const POSES = {
  /** Hands in the sleeves. */
  stand: (t) => ({ ...STAND, lean: 0.012 * sin(t * 1.3) }),
  behind: (t) => ({ ...STAND, lean: 0.03 + 0.01 * sin(t * 1.3), nod: 0.08, nx: -8, ny: 24, fx: -5, fy: 25 }),
  chin: (t) => ({ ...STAND, lean: -0.01, nod: 0.13 + 0.05 * sin(t * 0.9), nx: 8.6, ny: -5, fx: 11, fy: 15 }),
  read: (t) => ({ ...STAND, lean: 0.03, nod: 0.2 + 0.05 * sin(t * 1.1), nx: 15, ny: 5, fx: 18, fy: 3 }),
  reach: (t, grip) => ({ ...STAND, hip: 46.6, lean: 0.06, nod: -0.16, nx: grip?.x ?? 20, ny: grip?.y ?? -16, fx: 10, fy: 16, bx: -7 }),
  write: (t) => {
    const u = (t * 0.42) % 1;
    return { ...STAND, lean: 0.17, nod: 0.24 + 0.03 * sin(t), nx: 12 + 8 * u + 1.2 * sin(t * 15), ny: 17 + 1.4 * sin(t * 19), fx: 9, fy: 14 };
  },
  give: (t) => ({ ...STAND, lean: 0.08, nod: 0.08, nx: 25, ny: 6 + sin(t * 2), fx: 11, fy: 17 }),
  point: (t) => ({ ...STAND, lean: 0.02, nod: 0.04 + 0.05 * sin(t * 2.4), nx: 25 + 1.6 * sin(t * 3.1), ny: -6 + 2.4 * sin(t * 2.6), fx: -5, fy: 25 }),
  bow: (t) => ({ ...STAND, lean: 0.42 + 0.02 * sin(t), nod: 0.24, nx: 20, ny: 0, fx: 21, fy: -1 }),
  crank: (t, grip) => ({ ...STAND, lean: 0.1 + 0.05 * sin(t * 5), nod: 0.04, nx: grip?.x ?? 22, ny: grip?.y ?? 18, fx: 9, fy: 20, ax: 8, bx: -8 }),
  watch: (t) => ({ ...STAND, lean: -0.02 + 0.01 * sin(t), nod: 0.08 + 0.05 * sin(t * 0.7), nx: -8, ny: 24, fx: -5, fy: 25 }),
  plea: (t) => ({ ...STAND, hip: 46 + 1.4 * Math.abs(sin(t * 3)), lean: -0.04, nod: -0.14, nx: 15, ny: -15 + 2 * sin(t * 6), fx: 10, fy: 18 }),
  /** Looks up from the work and listens. */
  listen: (t) => ({ ...STAND, lean: -0.05, nod: -0.16 + 0.02 * sin(t * 1.7), nx: 11, ny: 20, fx: 13, fy: 19 }),
  sit: (t) => ({ ...SIT, lean: 0.02 + 0.012 * sin(t * 1.2), nod: 0.05 }),
  sip: (t) => {
    const u = Math.max(0, sin(t * 0.7)) ** 3;
    return { ...SIT, lean: -0.02, nod: 0.04 - 0.12 * u, nx: 14 - 5 * u, ny: 12 - 17 * u, fx: 16, fy: 22 };
  },
  fan: (t) => ({ ...SIT, lean: -0.05, nod: 0.02 + 0.04 * sin(t * 0.8), nx: 13, ny: 8 + sin(t * 3.2), fx: 16, fy: 22 }),
  leaf: (t) => ({ ...SIT, lean: 0.04, nod: 0.2 + 0.04 * sin(t * 0.9), nx: 14, ny: 7, fx: 16, fy: 5 }),
  play: (t) => ({ ...SIT, lean: 0.12 + 0.03 * sin(t * 0.8), nod: 0.16 + 0.06 * sin(t * 0.8), nx: 21 + 5 * sin(t * 1.9), ny: 16 + 1.6 * sin(t * 7), fx: 26 + 2 * cos(t * 1.3), fy: 15 + 1.6 * sin(t * 5) }),
  place: (t) => {
    const u = Math.max(0, sin(t * 0.55)) ** 2;
    return { ...SIT, lean: 0.06 + 0.12 * u, nod: 0.16, nx: 13 + 11 * u, ny: 4 + 11 * u, fx: 14, fy: 22 };
  },
  tend: (t) => ({ ...SIT, lean: 0.13, nod: 0.14 + 0.04 * sin(t), nx: 20 + 1.6 * sin(t * 2), ny: -2, fx: 15, fy: 21 }),
  /** Dozes on the stool; the head sinks and comes up again. */
  doze: (t) => {
    const u = (t * 0.16) % 1;
    const sunk = u < 0.86 ? u / 0.86 : 1 - (u - 0.86) / 0.14;
    return { ...SIT, lean: 0.05 + 0.1 * sunk, nod: 0.16 + 0.34 * sunk, nx: 13, ny: 21, fx: 15, fy: 21 };
  },
  /** Asleep over the desk. */
  sleep: (t) => ({ ...STAND, hip: 40, lean: 0.92 + 0.012 * sin(t * 1.1), nod: 0.42, nx: 17, ny: 6, fx: 21, fy: 5 }),
  kneel: (t) => ({ ...KNEEL, lean: 0.03 + 0.01 * sin(t * 1.3), nod: 0.06 }),
  kneelRead: (t) => ({ ...KNEEL, lean: 0.05, nod: 0.2 + 0.05 * sin(t * 1.1), nx: 14, ny: 4, fx: 17, fy: 2 }),
  kneelWrite: (t) => {
    const u = (t * 0.46) % 1;
    return { ...KNEEL, lean: 0.2, nod: 0.22 + 0.03 * sin(t), nx: 12 + 7 * u + 1.2 * sin(t * 16), ny: 18 + 1.4 * sin(t * 20), fx: 8, fy: 16 };
  },
  kneelThink: (t) => ({ ...KNEEL, lean: -0.01, nod: 0.12 + 0.05 * sin(t * 0.9), nx: 8.6, ny: -5, fx: 11, fy: 16 }),
  kneelTurn: (t) => ({ ...KNEEL, lean: 0.12, nod: 0.12, nx: 16 + 4 * cos(t * 6), ny: 14 + 4 * sin(t * 6), fx: 9, fy: 18 }),
} satisfies Record<string, (t: number, grip?: Grip) => Pose>;

export type PoseName = keyof typeof POSES;

/** One stride of the near foot, and the whole cycle it belongs to: a foot rests for 60 % of the way. */
const STEP = 20;
export const CYCLE = STEP / 0.6;

function foot(phase: number): [forward: number, up: number] {
  const u = ((phase % 1) + 1) % 1;
  if (u < 0.6) return [STEP / 2 - STEP * u / 0.6, u > 0.46 ? (u - 0.46) / 0.14 * 1.6 : 0];
  const v = (u - 0.6) / 0.4;
  return [-STEP / 2 + STEP * v * v * (3 - 2 * v), 1.6 * (1 - v) + 3.4 * sin(PI * v)];
}

export type Gait = "easy" | "behind" | "carry";

/** Walking. The feet are tied to the distance, so they never slide. */
export function walking(phase: number, gait: Gait): Pose {
  const [ax, ay] = foot(phase);
  const [bx, by] = foot(phase + 0.5);
  const swing = sin(2 * PI * phase);
  const base: Pose = { ...STAND, hip: 45.6 + 0.7 * cos(4 * PI * (phase - 0.3)), lean: 0.05, nod: 0.02 * sin(4 * PI * phase), ax: ax + 1, ay, bx: bx + 1, by, nx: 7 - swing * 8, ny: 23, fx: 9 + swing * 8, fy: 23 };
  if (gait === "behind") return { ...base, nx: -8, ny: 24, fx: -5, fy: 25, nod: 0.1 };
  if (gait === "carry") return { ...base, nx: 14, ny: 9, fx: 17, fy: 7 };
  return base;
}

export function blend(from: Pose, to: Pose, amount: number): Pose {
  const next = { ...from };
  for (const key of Object.keys(to) as (keyof Pose)[]) next[key] = key === "sit" ? to.sit : from[key] + (to[key] - from[key]) * amount;
  return next;
}
