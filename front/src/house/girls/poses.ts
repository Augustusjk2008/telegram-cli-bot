import { lerp } from "./geo";

/*
 * What she does, as numbers. All poses are written for somebody who looks to the right; the springs
 * of an actor get her there.
 */

export type Eyes = "open" | "happy" | "closed" | "tight" | "blank";
export type Mouth = "smile" | "flat" | "open" | "o" | "cat" | "wave" | "pout" | "grin";
export type Face = { eyes: Eyes; mouth: Mouth };

export type Pose = {
  hip: number; lean: number; yaw: number;
  /** The head: turned, bowed, tilted. */
  hy: number; hp: number; hr: number;
  /** Hands from their shoulders: near (in front of the body) and far. */
  nx: number; ny: number; fx: number; fy: number;
  /** Feet from under the hip. */
  ax: number; ay: number; bx: number; by: number;
  lift: number; squash: number; sit: number;
  lid: number; gx: number; gy: number; brow: number; talk: number; blush: number;
  /** 1: the far arm lies in front of the body; -1: the near arm is behind it. */
  arms: number;
};

export const REST: Pose = {
  hip: 33, lean: 0, yaw: 0.42, hy: 0.42, hp: 0, hr: 0,
  nx: -1.5, ny: 18.6, fx: 2.5, fy: 18.6, ax: -4, ay: 0, bx: 4.4, by: 0,
  lift: 0, squash: 1, sit: 0, lid: 1, gx: 0, gy: 0, brow: 0, talk: 0, blush: 0.5, arms: 0,
};

const { sin, PI, abs, max, floor } = Math;
const pulse = (t: number, n = 3) => max(0, sin(t)) ** n;
/*
 * Nobody who rests sways without end: they sit still, do something for a moment, and are still again.
 * That is how people do it, and a pane in which nothing moves costs nothing.
 */
/** Swells for `long` seconds out of every `every`. */
const bout = (t: number, every: number, long: number) => { const u = t % every; return u < long ? sin(PI * u / long) ** 2 : 0; };
/** Something between -1 and 1 that is another every so many seconds. */
const glance = (t: number, every: number, which = 0) => (floor(t / every) * 0.618034 + which * 0.37) % 1 * 2 - 1;
/** Breath of somebody asleep: in, slowly out, and a pause. */
const breath = (t: number) => { const u = t % 6; return u < 1.5 ? sin(PI * u / 3) ** 2 : u < 3.7 ? sin(PI * (3.7 - u) / 4.4) ** 2 : 0; };
type PoseAt = (t: number, draught: number) => Partial<Pose>;

/** Hands from the shoulders: forward and down; an arm is 19 long. */
export const POSES = {
  stand: (t) => ({ hip: 33 + 0.28 * sin(t * 1.9), hr: 0.02 * sin(t * 0.8) }),
  chin: (t) => ({ nx: 9.2, ny: -1.6, fx: -9, fy: 9.6, arms: 1, hp: -0.1 + 0.02 * sin(t), hr: -0.1 + 0.03 * sin(t * 0.7), gx: 0.5, gy: -0.8, lean: -0.02 }),
  crossed: (t) => ({ nx: 10, ny: 8, fx: -10, fy: 7, arms: 1, lid: 0.72, hp: 0.05, bx: 5, by: 1.5 * pulse(t * 7) }),
  behind: () => ({ nx: -3, ny: 14, fx: -4, fy: 14, arms: -1, hp: 0.13, lean: 0.05, gy: 0.4 }),
  reach: () => ({ nx: -3, ny: 17, fx: 13, fy: -18, hip: 35, ay: 2, lean: 0.07, hp: -0.24, gy: -0.7, gx: 0.6 }),
  read: (t) => {
    // The eyes follow a line, jump back and take the next.
    const u = (t * 0.8) % 1;
    const row = Math.floor(t * 0.8) % 4;
    return { nx: 13.5, ny: 7.4, fx: 10, fy: 8, hp: 0.14 + row * 0.02, gy: 0.35 + row * 0.12, gx: -0.35 + 1.1 * Math.min(1, u * 1.15), lean: 0.02 };
  },
  type: (t) => {
    const burst = sin(t * 1.7) > -0.72 ? 1 : 0;
    return { nx: 13 + 1.8 * sin(t * 9.1), ny: 8.6 + burst * 1.9 * max(0, sin(t * 23)), fx: 12 + 1.8 * sin(t * 7.7 + 1), fy: 7.2 + burst * 1.9 * max(0, sin(t * 23 + PI)), lean: 0.12, hp: 0.07 + 0.02 * sin(t * 3), gx: 0.7, gy: burst ? 0.35 : -0.25, brow: 0.6, hip: 32.4 };
  },
  windup: () => ({ nx: -15, ny: -12, fx: 9, fy: 9, lean: -0.09, hp: -0.1, hip: 34.4 }),
  strike: () => ({ nx: 15, ny: 11, fx: -5, fy: 15, lean: 0.2, hp: 0.14, squash: 0.95, brow: 0.8, gx: 0.6, gy: 0.5 }),
  watch: (t) => ({ nx: -2, ny: 18, fx: 3, fy: 18, lean: 0.09 + 0.01 * sin(t), hp: 0, gx: 0.8, gy: -0.1 }),
  cheer: (t) => ({ nx: -16, ny: -14 + sin(t * 9), fx: 17, fy: -14 - sin(t * 9), hp: -0.12, blush: 0.9, hr: 0.05 * sin(t * 9) }),
  pump: (t) => ({ nx: -3, ny: 11, fx: 18, fy: -13 + 2.4 * abs(sin(t * 7)), lean: 0.04, hp: -0.06, brow: 0.8, blush: 0.8 }),
  startled: (t) => ({ nx: -11, ny: 4, fx: 11, fy: 4, squash: 0.93, lean: -0.13, hp: -0.06, brow: -0.8, hr: 0.05 * sin(t * 40) }),
  sigh: () => ({ nx: 0, ny: 18.8, fx: 4, fy: 18.8, hip: 31.4, lean: 0.1, hp: 0.26, lid: 0.5, brow: -0.6, gy: 0.6 }),
  windback: () => ({ nx: -17, ny: -10, fx: 9, fy: 5, lean: -0.16, hp: -0.12, gx: 0.8, gy: -0.6, ax: -7, bx: 6 }),
  throw: () => ({ nx: 21, ny: 2, fx: -7, fy: 12, lean: 0.2, hp: -0.1, gx: 0.9, gy: -0.6, ax: -8, bx: 7 }),
  shade: (t) => ({ nx: -3, ny: 14, fx: -4, fy: 14, arms: -1, hip: 35.4 + 0.5 * sin(t * 6), lean: 0.12, hp: -0.16, gx: 0.9, gy: -0.7 }),
  hips: (t) => ({ nx: -3, ny: 11, fx: 5, fy: 11, lean: -0.03, hp: 0.02, hr: 0.03 * sin(t * 1.1) }),
  point: (t) => ({ nx: -3, ny: 11, fx: 23, fy: -3 + 1.4 * sin(t * 5), lean: 0.06, gx: 0.8, brow: 0.5 }),
  palm: (t) => ({ nx: -3, ny: 12, fx: 21 + 1.5 * sin(t * 2.7), fy: 1 + 2.6 * sin(t * 2.7 + 1), hr: 0.05 * sin(t * 2), hp: 0.02 }),
  show: (t) => ({ nx: 13, ny: 8.6, fx: 10, fy: 8.6, hr: 0.03 + 0.1 * sin(t * 2.6) * bout(t, 14, 3), hp: 0.03, blush: 0.9, lean: 0.03 }),
  plea: (t) => ({ nx: -4, ny: 10, fx: 17, fy: -4, hp: -0.06, brow: -0.9, gy: -0.1, hr: 0.05 * sin(t * 2.5), lift: 2.4 * abs(sin(t * 5)) }),
  listen: () => ({ hp: -0.12, lean: -0.05, hr: 0.06, brow: 0.3, gy: 0.1 }),
  sit: (t) => {
    const swing = 2.2 * sin(t * 3.1) * bout(t, 15, 3.4);
    return { hip: 19, sit: 1, ax: 8 + swing, bx: 12 - swing, ay: 1, by: 1, nx: 5, ny: 14, fx: 7, fy: 14, lean: 0.03, hr: 0.06 * glance(t, 7.3), gx: 0.8 * glance(t, 4.1), gy: -0.15 + 0.35 * glance(t, 4.1, 1) };
  },
  sitread: (t) => {
    // Eyes read in jumps, three to a line.
    const u = floor((t * 0.28 % 1) * 3) / 2;
    return { hip: 19, sit: 1, ax: 9, bx: 12, nx: 11, ny: 6, fx: 9, fy: 7, hp: 0.17, gy: 0.5, gx: -0.35 + u, lid: 0.86 };
  },
  sip: (t) => {
    const u = bout(t, 14, 2.6);
    return { hip: 19, sit: 1, ax: 9, bx: 12, nx: lerp(11, 9, u), ny: lerp(8, -5, u), fx: 7, fy: 13, hp: 0.05 - 0.16 * u, lid: 1 - 0.95 * u, gx: 0.7 * glance(t, 4.7), gy: 0.3 * glance(t, 4.7, 1) };
  },
  doze: (t) => {
    const u = (t * 0.2) % 1;
    const sunk = u < 0.84 ? u / 0.84 : 1 - (u - 0.84) / 0.16;
    return { hip: 19, sit: 1, ax: 9, bx: 12, nx: 5, ny: 14, fx: 7, fy: 14, lean: 0.05 + 0.1 * sunk, hp: 0.1 + 0.26 * sunk, hr: 0.05 + 0.14 * sunk, lid: 0 };
  },
  stretch: (t) => ({ nx: -15.5, ny: -14.5, fx: 16, fy: -15, hip: 34.6 + 0.4 * sin(t * 5), lean: -0.05, hp: -0.18, hr: 0.05 * sin(t * 2), blush: 0.8 }),
  /** Against her cursor, as against a post. */
  lean: (t) => ({ nx: 10, ny: 8.4, fx: -10, fy: 7.4, arms: 1, lean: -0.15, hp: 0.04, hr: -0.05 + 0.05 * glance(t, 8.2), ax: 1, bx: 8, by: 2 * abs(sin(t * 5.2)) * bout(t, 16, 2.6), gx: 0.8 * glance(t, 4.4), gy: -0.2 }),
  /** On the floor against her cursor: awake, and asleep. */
  floor: (t) => {
    const swing = 1.8 * sin(t * 2.6) * bout(t, 16, 3.6);
    return { hip: 9, sit: 1, ax: 13 + swing, bx: 17 - swing, nx: 6, ny: 13, fx: 8, fy: 13, lean: -0.17, hp: -0.06, hr: -0.1 + 0.05 * glance(t, 7.7), gx: 0.6 * glance(t, 4.6), gy: -0.5 };
  },
  sleep: (t) => ({ hip: 9, sit: 1, ax: 13, bx: 17, nx: 6, ny: 13, fx: 8, fy: 13, lean: -0.2 + 0.024 * breath(t), hp: 0.16, hr: -0.22, lid: 0 }),
  /** Sits on it, with her head sunk. */
  nap: (t) => ({ hip: 19, sit: 1, ax: 9, bx: 12, nx: 5, ny: 14, fx: 7, fy: 14, lean: 0.1 - 0.024 * breath(t), hp: 0.28, hr: 0.17, lid: 0 }),
  /** Holds her knees: awake, and asleep. */
  hug: (t) => ({ hip: 9, sit: 1, ax: 11, bx: 14.5, nx: 12, ny: 7, fx: 13, fy: 8, lean: 0.08 + 0.05 * sin(t * 2.2) * bout(t, 16, 4.2), hp: 0.02, hr: 0.08 + 0.06 * glance(t, 8.1), gx: 0.7 * glance(t, 4.9), gy: -0.1 }),
  curl: (t) => ({ hip: 9, sit: 1, ax: 11, bx: 14.5, nx: 12, ny: 7, fx: 13, fy: 8, lean: 0.15 - 0.024 * breath(t), hp: 0.3, hr: 0.2, lid: 0 }),
  /** Sits beside it and pats it. */
  pat: (t) => {
    const u = t % 9;
    return { hip: 9, sit: 1, ax: 13, bx: 16, nx: 6, ny: 13, fx: 18.5, fy: 1.5 + (u < 2.6 ? 3 * sin(PI * u / 0.65) ** 2 : 0), lean: 0.05, hp: 0.13, hr: 0.05 + 0.05 * glance(t, 7), gx: 0.7, gy: 0.5, blush: 0.95 };
  },
  /** Lies in the air as on a sofa. */
  hover: (t, draught) => ({
    lift: 12 + (draught ? 2.6 * sin(t * 1.3) : 1.6 * sin(t * 0.6)), hip: 22, sit: 0.55, ax: 6 + draught * sin(t), ay: 4, bx: 12, by: 8 + draught * sin(t * 1.2),
    nx: 9.4, ny: -4, fx: -8, fy: 8, arms: 1, hr: -0.1 + 0.06 * (draught ? sin(t * 0.9) : glance(t, 6.4)), lean: -0.12, gx: 0.4, gy: -0.7,
  }),
} satisfies Record<string, PoseAt>;

export type PoseName = keyof typeof POSES;
export const poseAt = (name: PoseName, t: number, draught: number) => (POSES[name] as PoseAt)(t, draught);

export type Hand = "open" | "fist" | "point" | "palm" | "flat" | "pinch";
/** What her hands do in a pose, near and far; they hang open in all others. */
export const HANDS: Partial<Record<PoseName, readonly [Hand, Hand]>> = {
  stand: ["open", "open"],
  chin: ["fist", "open"], crossed: ["open", "fist"], reach: ["open", "point"], read: ["pinch", "pinch"], type: ["flat", "flat"],
  windup: ["flat", "fist"], strike: ["flat", "open"], cheer: ["fist", "fist"], pump: ["open", "fist"], windback: ["pinch", "open"],
  hips: ["fist", "fist"], point: ["fist", "point"], palm: ["open", "palm"], show: ["pinch", "pinch"], plea: ["open", "fist"],
  sitread: ["pinch", "pinch"], sip: ["fist", "open"], stretch: ["fist", "fist"], lean: ["open", "fist"], pat: ["open", "flat"],
};
