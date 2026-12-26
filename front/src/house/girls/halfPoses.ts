import { clamp } from "./geo";
import type { Pose, PoseName } from "./poses";
import { REST } from "./poses";

/*
 * What a half figure does: the same poses as poses.ts, by the same names, for somebody at a desk.
 * Legs and steps have no meaning here. `nx` … `fy` move the hands away from where they were painted,
 * and what both hands hold is moved by the near one.
 */

/** Which painted arms there are; "hang" are those of the picture she was made after. */
export type ArmsName = "hang" | "type" | "fold" | "chin" | "tea" | "code" | "answer" | "book" | "palm" | "fist" | "sleep";

const { sin, max, abs, PI, floor } = Math;
const bout = (t: number, every: number, long: number) => { const u = t % every; return u < long ? sin(PI * u / long) ** 2 : 0; };
const glance = (t: number, every: number, which = 0) => (floor(t / every) * 0.618034 + which * 0.37) % 1 * 2 - 1;
const breath = (t: number) => { const u = t % 6; return u < 1.5 ? sin(PI * u / 3) ** 2 : u < 3.7 ? sin(PI * (3.7 - u) / 4.4) ** 2 : 0; };

/** `hands`: the painted arms, or whatever she has in her hands already. */
type Half = Partial<Pose> & { hands?: ArmsName };
type At = (t: number, draught: number) => Half;

const watching: At = (t) => ({ hands: "fold", hr: 0.03 * glance(t, 5.3), hp: 0.02, gx: 0.75, gy: -0.1 });
const HALVES: Record<PoseName, At> = {
  stand: (t) => ({ hands: "hang", hr: 0.02 * sin(t * 0.8), gx: 0.3 * glance(t, 4.7) }),
  chin: (t) => ({ hands: "chin", hp: -0.04 + 0.015 * sin(t), hr: -0.05 + 0.02 * sin(t * 0.7), gx: 0.6, gy: -0.8 }),
  behind: (t) => ({ hands: "chin", hp: 0.04, hr: 0.03 * sin(t * 0.7), gx: -0.3, gy: 0.4 }),
  crossed: (t) => ({ ...watching(t, 1), lid: 0.8 }),
  watch: watching,
  hips: watching,
  shade: (t) => ({ ...watching(t, 1), hp: -0.1, gx: 0.9, gy: -0.7 }),
  reach: () => ({ hands: "palm", hp: -0.06, gx: 0.7, gy: -0.5, lean: 0.03 }),
  read: (t) => {
    const u = (t * 0.8) % 1, row = floor(t * 0.8) % 4;
    return { hands: "code", hp: 0.07 + row * 0.012, gy: 0.4 + row * 0.12, gx: -0.35 + 1.1 * Math.min(1, u * 1.15), nx: 0, ny: 0.3 * sin(t * 1.3) };
  },
  type: (t) => {
    const burst = sin(t * 1.7) > -0.72 ? 1 : 0;
    return { hands: "type", nx: 1.4 * sin(t * 5.1), ny: -burst * 1.5 * max(0, sin(t * 21)), fx: 1.4 * sin(t * 4.3 + 1), fy: -burst * 1.5 * max(0, sin(t * 21 + PI)), lean: 0.03, hp: 0.05 + 0.012 * sin(t * 3), gx: 0.6, gy: burst ? 0.35 : -0.2, brow: 0.4 };
  },
  windup: () => ({ hands: "type", ny: -3.4, nx: -1, hp: -0.03, gx: 0.6 }),
  strike: () => ({ hands: "type", ny: 0.4, nx: 1.5, hp: 0.07, hip: 32.2, gx: 0.6, gy: 0.3 }),
  cheer: (t) => ({ hands: "fist", hp: -0.05, hr: 0.04 * sin(t * 8), fy: -1.6 * abs(sin(t * 8)) }),
  pump: (t) => ({ hands: "fist", hp: -0.03, brow: 0.3, fy: -2.2 * abs(sin(t * 7)) }),
  startled: (t) => ({ lean: -0.05, hp: -0.04, brow: -0.8, hr: 0.02 * sin(t * 40), hip: 33.8 }),
  sigh: () => ({ hp: 0.13, lid: 0.55, brow: -0.6, gy: 0.6, hip: 31.6 }),
  windback: () => ({ hands: "palm", fx: -5, fy: 5, lean: -0.05, hp: -0.04, gx: 0.8, gy: -0.6 }),
  throw: () => ({ hands: "palm", fx: 3, fy: -2, lean: 0.06, hp: -0.04, gx: 0.9, gy: -0.6 }),
  point: (t) => ({ hands: "palm", fy: 0.8 * sin(t * 5), gx: 0.8, brow: 0.2 }),
  palm: (t) => ({ hands: "palm", fx: 1.2 * sin(t * 2.7), fy: 1.8 * sin(t * 2.7 + 1), hr: 0.03 * sin(t * 2), hp: 0.01 }),
  show: (t) => ({ hands: "answer", hr: 0.02 + 0.05 * sin(t * 2.6) * bout(t, 14, 3), hp: 0.02 }),
  plea: (t) => ({ hands: "fist", hp: -0.03, brow: -0.8, hr: 0.03 * sin(t * 2.5), fy: -1.4 * abs(sin(t * 3)) }),
  listen: () => ({ hp: -0.06, hr: 0.05, brow: 0.2, gy: 0.1 }),
  sit: (t) => ({ hands: "fold", hr: 0.04 * glance(t, 7.3), gx: 0.8 * glance(t, 4.1), gy: -0.1 + 0.3 * glance(t, 4.1, 1) }),
  sitread: (t) => { const u = floor((t * 0.28 % 1) * 3) / 2; return { hands: "book", hp: 0.09, gy: 0.5, gx: -0.35 + u, lid: 0.86 }; },
  sip: (t) => { const u = bout(t, 14, 3.2); return { hands: "tea", ny: -14 * u, tilt: 0.05 * u, hp: 0.02 + 0.05 * u, lid: 1 - 0.95 * u, gx: 0.7 * glance(t, 4.7), gy: 0.3 * glance(t, 4.7, 1) }; },
  stretch: (t) => ({ hands: "hang", hip: 34.4 + 0.3 * sin(t * 5), hp: -0.1, hr: 0.04 * sin(t * 2) }),
  lean: (t) => ({ hands: "chin", hp: 0.02, hr: -0.04 + 0.03 * glance(t, 8.2), gx: 0.8 * glance(t, 4.4), gy: -0.2 }),
  floor: (t) => ({ hands: "fold", hip: 30, hr: -0.04 + 0.04 * glance(t, 7.7), gx: 0.6 * glance(t, 4.6), gy: -0.4 }),
  hug: (t) => ({ hands: "chin", hr: 0.03 * glance(t, 8.1), gx: 0.7 * glance(t, 4.9), gy: -0.1 }),
  sleep: (t) => ({ hands: "sleep", lid: 0, hr: 0.3, hp: 0.06, hip: 28, nod: 27 - 0.3 * breath(t), fore: 1 }),
  curl: (t) => ({ hands: "sleep", lid: 0, hr: 0.24, hp: 0.08, hip: 28, nod: 27 - 0.3 * breath(t), fore: 1.6 }),
  nap: (t) => ({ hands: "sleep", lid: 0, hr: 0.36, hp: 0.05, hip: 28.4, nod: 26.4 - 0.3 * breath(t), fore: 0 }),
  hover: (t) => ({ hands: "chin", hr: -0.05 + 0.03 * sin(t * 0.9), gx: 0.4, gy: -0.7 }),
};

/** What a script says about hands, hips and feet was meant for a small girl who stands. */
const KEPT: readonly (keyof Pose)[] = ["hy", "hr", "yaw", "lid", "gx", "gy", "brow", "talk", "blush"];

const armsOf = (pose: PoseName, now: ArmsName, held?: string): ArmsName => {
  const { hands: arms = now } = HALVES[pose](0, 0);
  // The sheet in her hands shows what she has been given.
  return arms === "code" || arms === "answer" ? held === "answer" ? "answer" : held === "code" ? "code" : arms : arms;
};

/** The pose as numbers. `drop` tells how far she sinks behind the desk for the arms she has. */
export const halfPose = Object.assign((pose: PoseName, t: number, draught: number, extra: Partial<Pose> | null, now: ArmsName, drop: (arms: ArmsName) => number): Pose => {
  const goal: Pose = { ...REST, nx: 0, ny: 0, fx: 0, fy: 0, ax: 0, bx: 0 };
  const half = HALVES[pose](t, draught);
  const { hands: _, ...numbers } = half;
  Object.assign(goal, numbers);
  goal.hip -= drop(armsOf(pose, now));
  if (extra) {
    for (const key of KEPT) if (extra[key] !== undefined) goal[key] = extra[key]!;
    // How low she hangs her head is told in halves: hers is not as large for her neck as theirs.
    if (extra.hp !== undefined) goal.hp = clamp(extra.hp * 0.5, -0.12, 0.16);
  }
  return goal;
}, { arms: armsOf });
