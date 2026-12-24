import { even, type P } from "./geo";

/**
 * Something painted that hangs or stands out: hair, a ribbon, a tail. Its rest is the painting, and
 * only movement takes it away from there. It lives in the frame of the girl, looking to the right;
 * what she does in the room comes in as a push, so nothing has to cross over when she turns round.
 */
export type Swing = {
  /** How far the root is turned; the tip hangs down all the same. */
  tilt: number;
  stiff: number;
  damp: number;
  /** A draught, or the wagging of a tail: an angle for every point, 0 at the root and 1 at the tip. */
  wind: (u: number) => number;
  floor: number;
  /** A sudden change of speed. */
  push: P;
  /** How far the tip may swing from its rest, as an angle. */
  reach: number;
};

export class Strand {
  readonly p: [number, number][] = [];
  private readonly q: [number, number][] = [];
  /** Length and direction of every piece in the painting; 0 is straight down, positive to the right. */
  private readonly seg: number[] = [0];
  private readonly rest: number[] = [0];

  constructor(line: readonly P[]) {
    line.forEach(([x, y], i) => {
      this.p.push([x, y]);
      this.q.push([x, y]);
      if (i === 0) return;
      const [dx, dy] = [x - line[i - 1][0], y - line[i - 1][1]];
      this.seg.push(Math.hypot(dx, dy));
      this.rest.push(Math.atan2(dx, dy));
    });
  }

  /** How long it has hung still, and what pulled at it then. */
  private quiet = 0;
  private held = { x: 0, y: 0, tilt: 0, blow: 0 };

  /** Hair that hangs still goes along with a head that hardly moves, and nothing has to be worked out for it. */
  carry(x: number, y: number, tilt: number, blow: number) {
    const { p, q, held } = this;
    if (this.quiet < 6 || Math.abs(tilt - held.tilt) > 0.005 || Math.abs(blow - held.blow) > 0.002 || Math.abs(x - held.x) + Math.abs(y - held.y) > 0.6) return false;
    const [dx, dy] = [x - p[0][0], y - p[0][1]];
    if (dx || dy) for (let i = 0; i < p.length; i += 1) { p[i][0] += dx; p[i][1] += dy; q[i][0] += dx; q[i][1] += dy; }
    return true;
  }

  /** To be told after every step, with what pulled at it. */
  watch(dt: number, tilt: number, blow: number) {
    const { p, q, held } = this;
    let most = 0;
    for (let i = 1; i < p.length; i += 1) most = Math.max(most, Math.abs(p[i][0] - q[i][0]) + Math.abs(p[i][1] - q[i][1]));
    this.quiet = most < 0.3 * dt ? this.quiet + 1 : 0;
    [held.x, held.y] = p[0];
    held.tilt = tilt;
    held.blow = blow;
  }

  place(x: number, y: number) {
    let [u, v] = [x, y];
    this.p.forEach((p, i) => {
      if (i > 0) { u += Math.sin(this.rest[i]) * this.seg[i]; v += Math.cos(this.rest[i]) * this.seg[i]; }
      p[0] = this.q[i][0] = u;
      p[1] = this.q[i][1] = v;
    });
  }

  step(dt: number, x: number, y: number, { tilt, stiff, damp, wind, floor, push, reach }: Swing) {
    const { p, q, seg, rest } = this;
    const count = p.length - 1;
    const keep = Math.exp(-damp * dt);
    p[0][0] = x;
    p[0][1] = y;
    for (let i = 1; i <= count; i += 1) {
      const u = i / count;
      const vx = (p[i][0] - q[i][0]) * keep + push[0] * u * dt;
      const vy = (p[i][1] - q[i][1]) * keep + push[1] * u * dt;
      q[i][0] = p[i][0];
      q[i][1] = p[i][1];
      const a = rest[i] + tilt * (1 - u) ** 1.3 + wind(u);
      const wx = p[i - 1][0] + Math.sin(a) * seg[i];
      const wy = p[i - 1][1] + Math.cos(a) * seg[i];
      // Solved for the end of the step, so that no stiffness can shake it apart.
      const pull = stiff / (1 + i * 0.3) * dt * dt;
      p[i][0] = (p[i][0] + vx + wx * pull) / (1 + pull);
      p[i][1] = (p[i][1] + vy + wy * pull) / (1 + pull);
    }
    for (let k = 0; k < 3; k += 1) {
      for (let i = 1; i <= count; i += 1) {
        const [dx, dy] = [p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]];
        const d = Math.hypot(dx, dy) || 0.001;
        const f = (d - seg[i]) / d;
        const share = i === 1 ? 1 : 0.6;
        p[i][0] -= dx * f * share;
        p[i][1] -= dy * f * share;
        p[i - 1][0] += dx * f * (1 - share);
        p[i - 1][1] += dy * f * (1 - share);
      }
      p[0][0] = x;
      p[0][1] = y;
      // What lies on the floor stays where it is.
      for (let i = 1; i <= count; i += 1) if (p[i][1] > floor) { p[i][1] = floor; q[i][0] += (p[i][0] - q[i][0]) * 0.5; q[i][1] = floor; }
    }
    // Hair swings; it does not fly. What has reached its limit loses its speed there, softly.
    for (let i = 1; i <= count; i += 1) {
      if (p[i][1] > floor - 1) break;
      const a = rest[i] + tilt * (1 - i / count) ** 1.3;
      const angle = Math.atan2(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]) - a;
      const off = Math.atan2(Math.sin(angle), Math.cos(angle));
      const most = reach * (0.35 + 0.65 * i / count);
      const soft = most * Math.tanh(off / most);
      if (Math.abs(off - soft) < 0.01) continue;
      const [nx, ny] = [p[i - 1][0] + Math.sin(a + soft) * seg[i], p[i - 1][1] + Math.cos(a + soft) * seg[i]];
      q[i][0] += (nx - p[i][0]) * 0.8;
      q[i][1] += (ny - p[i][1]) * 0.8;
      p[i][0] = nx;
      p[i][1] = ny;
    }
  }
}

/** A line and the directions between its pieces. */
export type Course = { line: readonly P[]; angles: number[] };

export function course(line: readonly P[]): Course {
  const angles: number[] = [];
  for (let i = 0; i < line.length - 1; i += 1) {
    let a = Math.atan2(line[i + 1][0] - line[i][0], line[i + 1][1] - line[i][1]);
    // Without jumps at the joints.
    if (i > 0) {
      while (a - angles[i - 1] > Math.PI) a -= Math.PI * 2;
      while (a - angles[i - 1] < -Math.PI) a += Math.PI * 2;
    }
    angles.push(a);
  }
  return { line, angles };
}

export const evenCourse = (points: readonly P[], count: number) => course(even(points, count));

/** Where a corner of a mesh is tied to a line. All that does not change with the line is worked out once, for there are thousands of corners. */
export type Tie = {
  /** The four joints whose soft course the corner lies on, and what each of them weighs. */
  h: number; i: number; j: number; k: number;
  kh: number; ki: number; kj: number; kk: number;
  /** How far off the course it lies. */
  ex: number; ey: number;
  /** The painted direction there, and the two pieces between which it lies now. */
  angle: number; a: number; b: number; u: number;
};

export function tie({ line, angles }: Course, x: number, y: number): Tie {
  let best = Infinity;
  let [s, ox, oy] = [0, 0, 0];
  for (let i = 1; i < line.length; i += 1) {
    const [ax, ay] = line[i - 1];
    const [dx, dy] = [line[i][0] - ax, line[i][1] - ay];
    const u = Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
    const [px, py] = [x - ax - dx * u, y - ay - dy * u];
    const d = px * px + py * py;
    if (d < best - 1e-9) { best = d; [s, ox, oy] = [i - 1 + u, px, py]; }
  }
  const n = line.length - 1;
  const i = Math.min(n - 1, Math.floor(s));
  const u = s - i;
  // A soft course through the joints instead of corners.
  const [u2, u3] = [u * u, u * u * u];
  const [h, j, k] = [Math.max(0, i - 1), i + 1, Math.min(n, i + 2)];
  const [kh, ki, kj, kk] = [-0.5 * u3 + u2 - 0.5 * u, 1.5 * u3 - 2.5 * u2 + 1, -1.5 * u3 + 2 * u2 + 0.5 * u, 0.5 * u3 - 0.5 * u2];
  const soft = (axis: 0 | 1) => line[h][axis] * kh + line[i][axis] * ki + line[j][axis] * kj + line[k][axis] * kk;
  // Directions belong to the middle of a piece.
  const last = angles.length - 1;
  const at = Math.min(last, Math.max(0, s - 0.5));
  const a = Math.max(0, Math.min(last - 1, Math.floor(at)));
  const b = Math.min(last, a + 1);
  return {
    h, i, j, k, kh, ki, kj, kk,
    // The painted course is soft in the same way, so that rest stays rest.
    ex: ox + line[i][0] + (line[j][0] - line[i][0]) * u - soft(0),
    ey: oy + line[i][1] + (line[j][1] - line[i][1]) * u - soft(1),
    angle: angles[a] + (angles[b] - angles[a]) * (at - a), a, b, u: at - a,
  };
}

/** Adds to `out` where a tied corner has gone, now that the line has moved from its painted course. */
export function follow({ line, angles }: Course, t: Tie, out: Float32Array, at: number, weight = 1) {
  const turn = t.angle - angles[t.a] - (angles[t.b] - angles[t.a]) * t.u;
  const cos = Math.cos(turn);
  const sin = Math.sin(turn);
  const h = line[t.h];
  const i = line[t.i];
  const j = line[t.j];
  const k = line[t.k];
  out[at] += (h[0] * t.kh + i[0] * t.ki + j[0] * t.kj + k[0] * t.kk + t.ex * cos - t.ey * sin) * weight;
  out[at + 1] += (h[1] * t.kh + i[1] * t.ki + j[1] * t.kj + k[1] * t.kk + t.ex * sin + t.ey * cos) * weight;
}
