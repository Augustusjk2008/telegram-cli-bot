import { eyeOf } from "./eyes";
import { Figure } from "./figure";
import { clamp, lerp, smoothstep, type P } from "./geo";
import type { Look, Prop } from "./girl";
import { thing } from "./things";
import { Mesh, type Art, type Lay, type Layer } from "./mesh";
import { halfPose, type ArmsName } from "./halfPoses";
import type { Pose, PoseName } from "./poses";
import type { Lid, Side } from "./puppet";
import { course, evenCourse, follow, Strand, tie, type Course, type Tie } from "./strand";

/*
 * A half figure behind the edge of a desk: drawn like a picture in a book, and moved like the small
 * girls. Her head is as large as theirs, so she fits wherever they do. The arms of every pose were
 * painted for it, whole. What the hands do moves them and the forearms in one piece, and the sleeves
 * stretch between them and her shoulders; what she does next is taken up from below the desk.
 * One unit is about a ninetieth of her height, and her origin lies on the edge, below the middle of her.
 */

/** One arm as it was painted: shoulder, elbow, wrist and the middle of the hand, in pixels of the painting. */
export type ArmLine = readonly [P, P, P, P];
/** The arms of a pose. */
export type Arms = {
  /** Height of the desk in the painting: how far she sinks behind it. */
  desk: number;
  near?: ArmLine;
  far?: ArmLine;
  /** Both arms are one drawing with what they hold: the middle of that, and its outline. */
  grip?: { at: P; round: readonly P[] };
  /** They hang from her and lie nowhere. */
  free?: boolean;
  /** They lie on the desk however she moves: her head rests on them. */
  still?: boolean;
  /** Her hands lie on each other, and neither moves without the other. */
  joined?: boolean;
  /**
   * She lifts high what she holds: how much of that her elbows do, between which heights of the painting
   * her sleeves take it up, and how far along her forearm the cuff begins, which moves like the hand.
   */
  rise?: readonly [share: number, from: number, to: number, cuff: number];
};

/**
 * Something she wears or has grown, with a drawing of its own. It sits on her head, so far in front of
 * its middle (`on`), or on her trunk. With a `line` it swings from the first point of it, otherwise it is stiff.
 * What is `steady` turns about that point, and does not lean as far as her head.
 * `where`: behind all of her hair, behind her clothes, under her front hair or over it.
 */
export type Worn = { part: string; where: "behind" | "back" | "under" | "over"; on?: number; line?: readonly P[]; steady?: P; soft?: number; damp?: number };

export type HalfSketch = {
  art: Art & { lids: Record<Side, Lid> };
  /** Pixels of the painting to a unit, and the point of the desk under her. */
  unit: number;
  origin: P;
  /** The middle of her head, where her neck bends, and how round her face is: half its width, half its height, its depth. */
  head: P;
  neck: P;
  ball: readonly [wide: number, high: number, deep: number];
  waist: P;
  /** How far down her cape reaches: her sleeves keep still under it, and stretch below. */
  hem: number;
  /** Her arms are bare below that: between these heights of the painting they grow longer when her hands go down, and nothing else of them does. */
  bare?: readonly [from: number, to: number];
  /** Long hair behind her, from left to right, and the locks beside her face. */
  falls: readonly (readonly P[])[];
  locks: readonly [readonly P[], readonly P[]];
  worn: readonly Worn[];
  ink: string;
  /** Her lashes have the colours of her painting, not that of the ink. */
  painted?: true;
  brow: string;
  arms: Record<ArmsName, Arms>;
};

const GRID: Record<string, readonly [number, number]> = { backhair: [20, 22], front: [18, 16], head: [12, 12], lockN: [4, 16], lockF: [4, 16], body: [12, 14], lining: [12, 6], bow: [3, 8], earring: [1, 4], tail: [6, 14] };
const gridOf = (name: string): readonly [number, number] => GRID[name] ?? (/white|iris|lash/.test(name) ? [8, 8] : name.startsWith("arms-") ? [18, 14] : [3, 3]);

type Hair = { a: number; w: number; head: number; ta: Tie; tb: Tie };
/** How a corner of an arm moves: 0 goes along with her shoulder, 1 with her hand. `held` is that while the hand is in its place: then there must be no gap where the sleeve touches the forearm. */
type Sleeve = { side: Side; with: number; held: number };
type Set = { drop: number; free: boolean; still: boolean; joined: boolean; rises: boolean; joints: Partial<Record<Side, readonly P[]>>; raised: Partial<Record<Side, boolean>>; grip: P | null; low: number };

const { sin, cos, abs, max, min, sqrt, hypot } = Math;
const SIDES = ["near", "far"] as const;
const YAW = 0.42;
const SPOT: [number, number] = [0, 0];

export class HalfPuppet {
  readonly meshes: Record<string, Mesh> = {};
  readonly head: { at: P; neck: P };
  readonly ball: readonly [number, number, number];
  readonly waist: P;
  readonly falls: Course[];
  readonly locks: Course[];
  readonly worn: (Worn & { course?: Course; ties: Tie[] })[];
  readonly hair: Hair[];
  readonly ties: Record<"lockN" | "lockF", Tie[]>;
  readonly sets: Record<ArmsName, Set>;
  readonly sleeves: Record<string, Sleeve[]> = {};
  /** Whose shape the meshes have at this moment. */
  shown: unknown = null;

  constructor(readonly sketch: HalfSketch) {
    const { art, unit, origin } = sketch;
    const u = ([x, y]: P): P => [(x - origin[0]) / unit, (y - origin[1]) / unit];
    const along = (points: readonly P[], count: number) => evenCourse(points.map(u), count);
    for (const [name, part] of Object.entries(art.parts)) this.meshes[name] = new Mesh(part, art.size, ...gridOf(name));
    this.head = { at: u(sketch.head), neck: u(sketch.neck) };
    this.ball = [sketch.ball[0] / unit, sketch.ball[1] / unit, sketch.ball[2] / unit];
    this.waist = u(sketch.waist);
    this.falls = sketch.falls.map((line) => along(line, 6));
    this.locks = sketch.locks.map((line) => along(line, 6));
    const knot = (name: string, line: Course) => { const { rest, corners } = this.meshes[name]; return Array.from({ length: corners }, (_, i) => tie(line, rest[i * 2], rest[i * 2 + 1])); };
    this.ties = { lockN: knot("lockN", this.locks[0]), lockF: knot("lockF", this.locks[1]) };
    this.worn = sketch.worn.map((item) => { const line = item.line && along(item.line, Math.max(3, item.line.length - 1)); return { ...item, steady: item.steady && u(item.steady), course: line, ties: line ? knot(item.part, line) : [] }; });
    this.hair = this.comb();
    this.sets = Object.fromEntries(Object.entries(sketch.arms).map(([name, arms]) => [name, this.fitted(name, arms, u)])) as Record<ArmsName, Set>;
  }

  private comb(): Hair[] {
    const { falls, meshes: { backhair: { rest, corners } } } = this;
    const top = falls[0].line[0][1];
    return Array.from({ length: corners }, (_, i): Hair => {
      const [x, y] = [rest[i * 2], rest[i * 2 + 1]];
      const at = falls.map(({ line }) => {
        for (let j = 1; j < line.length; j += 1) if (y <= line[j][1]) return lerp(line[j - 1][0], line[j][0], clamp((y - line[j - 1][1]) / (line[j][1] - line[j - 1][1])));
        return line[line.length - 1][0];
      });
      let a = 0;
      while (a < at.length - 2 && x > at[a + 1]) a += 1;
      return { a, w: smoothstep((x - at[a]) / (at[a + 1] - at[a] || 1)), head: 1 - smoothstep((y - top) / 9), ta: tie(falls[a], x, y), tb: tie(falls[a + 1], x, y) };
    });
  }

  private fitted(name: string, { desk, grip, free = false, still = false, joined = false, rise, ...sides }: Arms, u: (at: P) => P): Set {
    const { unit, origin } = this.sketch, hem = (this.sketch.hem - origin[1]) / unit;
    const joints: Set["joints"] = {}, raised: Set["raised"] = {};
    for (const side of SIDES) {
      const painted = sides[side]?.map(u);
      if (painted) { joints[side] = painted; raised[side] = painted[3][1] < painted[1][1] - 12; }
    }
    // How deep they have to sink until nobody sees a hand any more.
    const tops = [...SIDES.flatMap((side) => joints[side]?.slice(1).map(([, y]) => 9 - y) ?? []), ...grip?.round.map((at) => 4 - u(at)[1]) ?? []];
    const drop = (origin[1] - desk) / unit, low = free ? 0 : max(0, ...tops) - drop;
    for (const [whole, kind] of [`arms-${name}`, `arms-${name}N`, `arms-${name}F`].flatMap((whole) => ["", "-over", "-fore", "-top", "-ink"].map((kind) => [whole, kind]))) {
      const part = whole + kind, mesh = this.meshes[part], over = this.meshes[`${whole}-top`];
      if (!mesh) continue;
      /** How far it is to the forearm that is drawn in front of her. */
      const apart = (x: number, y: number) => over ? over.index.reduce((least, i) => min(least, hypot(over.rest[i * 2] - x, over.rest[i * 2 + 1] - y)), Infinity) : Infinity;
      this.sleeves[part] = Array.from({ length: mesh.corners }, (_, i): Sleeve => {
        const [x, y] = [mesh.rest[i * 2], mesh.rest[i * 2 + 1]];
        const side = !joints.near || /F$/.test(whole) ? "far" : !joints.far || /[a-z]N$/.test(whole) || x < this.head.neck[0] ? "near" : "far";
        const [, [ex, elbow], [wx, wrist]] = joints[side]!;
        // Hands and what they hold stay in one piece.
        if (still && kind !== "-fore" || kind === "-top" || kind === "-ink") return { side, with: 1, held: 1 };
        // What her dress has of a sleeve goes along with her dress.
        if (still || kind === "-over") return { side, with: 0, held: 0 };
        const { bare } = this.sketch, own = bare ? clamp((y * unit + origin[1] - bare[0]) / (bare[1] - bare[0])) : clamp((y - hem) / (elbow - hem));
        if (bare && !rise) return { side, with: own, held: own };
        if (!rise) return { side, with: own, held: max(own, clamp((y - hem) / 7) * clamp(2 - apart(x, y) / 1.6)) };
        // From her elbow to her cuff a forearm goes along with the hand more and more.
        const [share, from, to, cuff] = rise, along = ((x - ex) * (wx - ex) + (y - elbow) * (wrist - elbow)) / ((wx - ex) ** 2 + (wrist - elbow) ** 2);
        return kind ? { side, with: 1, held: lerp(share, 1, clamp(along / cuff)) } : { side, with: own, held: share * clamp((y * unit + origin[1] - from) / (to - from)) };
      });
    }
    return { drop, free, still, joined, rises: !!rise, joints, raised, grip: grip ? u(grip.at) : null, low };
  }
}

/** Seconds to put away what the hands do, and to take up the next thing. */
const [DOWN, UP] = [0.17, 0.26];

export class Half extends Figure {
  readonly half: HalfPuppet;
  override readonly desk = true;
  arms: ArmsName = "hang";
  /** 0: the hands are where the pose has them, 1: they are below the desk. */
  private away = 0;
  private readonly falls: Strand[];
  private readonly locks: Strand[];
  private readonly hung: (Strand | null)[];
  private readonly lockLines: [number, number][][];
  private version = 0;
  private drawn: { version: number; layers: readonly Layer[] } | null = null;

  constructor(look: Look) {
    super(look);
    this.half = look.half!;
    this.locks = this.half.locks.map(({ line }) => new Strand(line));
    this.hung = this.half.worn.map(({ course: rest }) => rest ? new Strand(rest.line) : null);
    this.lockLines = this.half.locks.map(({ line }) => line.map(() => [0, 0]));
    this.falls = this.half.falls.map(({ line }) => new Strand(line));
  }

  goal(pose: PoseName, t: number, extra: Partial<Pose> | null): Pose { return halfPose(pose, t, this.draught, extra, this.arms, (arms) => this.half.sets[arms].drop); }

  // ------------------------------------------------------------------ the skeleton, on this painting

  private readonly now = { turn: 0, breath: 1, bs: 0, bc: 1, by: 0, sd: 0, cd: 1, sp: 0, cp: 1, hs: 0, hc: 1, px: 0, py: 0 };
  private fix() {
    const { q, now, half: { waist: [, wy], head: { neck: [nx, ny] } } } = this;
    const turned = this.turnedness;
    now.turn = (sin(q.yaw * turned) - sin(YAW)) * 4;
    now.breath = 1 + 0.009 * sin(this.time * 1.9) * (0.5 + 0.5 * this.draught);
    [now.bs, now.bc] = [sin(q.lean), cos(q.lean)];
    now.by = wy + 33 - q.hip - q.lift * 0.7; // Nobody jumps higher than she is painted under the desk.
    const d = clamp(q.hy * turned - YAW, -0.34, 0.2);
    [now.sd, now.cd, now.sp, now.cp] = [sin(d), cos(d), sin(q.hp), cos(q.hp)];
    [now.hs, now.hc] = [sin(this.roll), cos(this.roll)];
    this.lay(nx, ny, SPOT, 0);
    now.px = SPOT[0] + q.fore;
    // Quick as she is when she sits up, her neck does not get longer.
    now.py = SPOT[1] + max(q.nod, -0.6);
  }

  /** From the painting to the pose, for what belongs to the trunk. */
  private readonly lay: Lay = (x, y, out, at) => {
    const { now, half: { waist: [wx] } } = this;
    const [, wy] = this.half.waist;
    const dx = x - wx, dy = (y - wy) * now.breath;
    const u = dx / 30;
    const x1 = dx + now.turn * sqrt(max(0, 1 - u * u));
    out[at] = wx + x1 * now.bc - dy * now.bs;
    out[at + 1] = now.by + x1 * now.bs + dy * now.bc;
  };
  private body([x, y]: P): [number, number] {
    this.lay(x, y, SPOT, 0);
    return [SPOT[0], SPOT[1]];
  }

  /** From the painting to the pose, for what belongs to the head; `z` is how far it lies in front of the middle. */
  private put(x: number, y: number, z: number, out: { [at: number]: number }, at: number) {
    const { now, half: { head } } = this;
    const rx = x - head.at[0];
    const dx = head.at[0] + rx * now.cd + z * now.sd - head.neck[0];
    const dy = head.at[1] + (y - head.at[1]) * now.cp + (z * now.cd - rx * now.sd) * now.sp - head.neck[1];
    out[at] = now.px + dx * now.hc - dy * now.hs;
    out[at + 1] = now.py + dx * now.hs + dy * now.hc;
  }
  private onHead([x, y]: P, z: number): [number, number] {
    this.put(x, y, z, SPOT, 0);
    return [SPOT[0], SPOT[1]];
  }
  headPoint(x: number, y: number, z = 0): [number, number] {
    const [cx, cy] = this.half.head.at;
    this.fix();
    return this.onHead([cx + x, cy + y], z);
  }
  /** On her head, but turned back about `at` by a part of what her head leans. */
  private upright(at: P, z: number): Lay {
    const [cx, cy] = this.onHead(at, z), turn = -0.6 * this.roll, [s, c] = [sin(turn), cos(turn)];
    return (x, y, out, j) => {
      this.put(x, y, z, out, j);
      const dx = out[j] - cx, dy = out[j + 1] - cy;
      out[j] = cx + dx * c - dy * s;
      out[j + 1] = cy + dx * s + dy * c;
    };
  }
  private readonly onFace: Lay = (x, y, out, at) => {
    const { head: { at: [cx, cy] }, ball: [wide, high, deep] } = this.half;
    const rx = (x - cx) / wide, ry = (y - cy) / high;
    this.put(x, y, deep * sqrt(max(0, 1 - rx * rx * 0.8 - ry * ry * 0.7)), out, at);
  };
  /** The front hair is a cap: flat at its outline, high over the forehead. */
  private readonly onCap: Lay = (x, y, out, at) => {
    const { head: { at: [cx, cy] }, ball: [wide, high, deep] } = this.half;
    const rx = (x - cx) / (wide * 1.25), ry = min(0, (y - cy) / high);
    this.put(x, y, deep * 1.1 * max(0, 1 - rx * rx - ry * ry), out, at);
  };

  // ------------------------------------------------------------------ time

  update(dt: number) {
    this.time += dt;
    this.version += 1;
    const wanted = halfPose.arms(this.pose, this.arms, this.held?.(this.wrists)[0]?.name);
    if (this.laid || !this.started) { this.arms = wanted; this.away = 0; }
    else if (wanted !== this.arms) {
      this.away = this.half.sets[this.arms].free ? 1 : min(1, this.away + dt / DOWN);
      if (this.away >= 1) this.arms = wanted;
    } else this.away = max(0, this.away - dt / UP);
    this.fix();
    const { look, half } = this;
    const { run } = this.swing(dt, Infinity);
    half.falls.forEach(({ line: [root] }, i) => run(this.falls[i], this.onHead(root, -4), i, { tilt: this.roll * 0.4, stiff: look.stiff * 1.15, damp: this.calm(look.damp), reach: 0.4, gust: 0.03 }));
    half.locks.forEach(({ line: [root] }, i) => run(this.locks[i], this.onHead(root, 4), this.falls.length + i, { tilt: this.roll * 0.6, stiff: look.stiff * 1.7, damp: this.calm(look.damp), reach: 0.4, gust: 0.022 }));
    half.worn.forEach(({ course: rest, on, soft = 110, damp }, i) => {
      if (rest) run(this.hung[i]!, on === undefined ? this.body(rest.line[0]) : this.onHead(rest.line[0], on), i * 2 + 1, { tilt: on === undefined ? this.q.lean : this.roll * 0.3, stiff: soft, damp: damp ?? this.calm(look.damp), reach: 0.42, gust: 0.03 });
    });
  }
  override get reaching() { return this.away > 0 || halfPose.arms(this.pose, this.arms, this.held?.(this.wrists)[0]?.name) !== this.arms; }

  trace(out: number[]) {
    const { q, face, time, draught } = this;
    const [hx, hy] = this.headPoint(0, 0);
    out.push(this.x + hx * this.m, hy, this.facing * 12, this.roll * 22, q.hy * 9, q.hp * 9, q.lid * 5, q.gx * 1.5, q.gy * 1.3, q.brow * 2, q.talk * 3, q.nx, q.ny, q.fx, q.fy, q.tilt * 14, q.hip, q.lift, q.squash * 90,
      face.eyes.length * 5, face.mouth.length * 5, sin(time * 1.9) * 0.35 * draught, this.arms.length * 7 + this.arms.charCodeAt(0), this.away * 40, this.held ? 5 : 0);
    for (const strand of [...this.falls, ...this.locks, ...this.hung]) if (strand) { const { p } = strand, [tip, middle] = [p[p.length - 1], p[p.length >> 1]]; out.push(tip[0], tip[1] * 0.3, middle[0], middle[1]); }
  }

  // ------------------------------------------------------------------ the parts

  private along(name: string, now: Course, ties: readonly Tie[]) {
    const mesh = this.half.meshes[name];
    mesh.out.fill(0);
    for (let i = 0; i < ties.length; i += 1) follow(now, ties[i], mesh.out, i * 2);
    return mesh;
  }

  /** A lock keeps off her face. */
  private beside(i: 0 | 1): Course {
    const { locks: { [i]: rest }, head: { neck } } = this.half;
    const strand = this.locks[i], line = this.lockLines[i], side = i ? 1 : -1;
    strand.p.forEach(([x, y], j) => { line[j][0] = x; line[j][1] = y; });
    const chin = this.onHead(neck, 4)[1];
    let aside = 0;
    for (let j = 1; j < line.length; j += 1) {
      const [ex, ey] = this.onHead(rest.line[j], 4);
      aside = ey > chin ? aside * 0.55 : (line[j][0] - ex) * side < -0.7 ? ex - side * 0.7 - line[j][0] : 0;
      line[j][0] += aside;
    }
    return course(line);
  }

  private backHair(): Layer {
    const { half: { meshes: { backhair: mesh }, hair, head: { at: [cx, cy] }, ball: [wide] } } = this;
    const now = this.falls.map(({ p }) => course(p));
    const { rest, out } = mesh;
    out.fill(0);
    hair.forEach(({ a, w, head, ta, tb }, i) => {
      const j = i * 2;
      if (head < 1) {
        if (w < 1) follow(now[a], ta, out, j, (1 - w) * (1 - head));
        if (w > 0) follow(now[a + 1], tb, out, j, w * (1 - head));
      }
      if (head > 0) {
        const dx = rest[j] - cx, dy = rest[j + 1] - cy;
        this.put(rest[j], rest[j + 1], dy < 0 ? -4 * max(0, 1 - hypot(dx, dy) / (wide * 1.3)) : -4 * smoothstep(dy / 8), SPOT, 0);
        out[j] += SPOT[0] * head;
        out[j + 1] += SPOT[1] * head;
      }
    });
    return { mesh, sort: "hair" };
  }

  /** How all that goes along with a hand is turned and moved: sine and cosine, and where the painting's origin is then. */
  private carried(side: Side, arms = this.arms): readonly [s: number, c: number, x: number, y: number] {
    const { q, half: { sets } } = this;
    const { drop, free, still, joined, joints, raised, grip, low } = sets[arms];
    // How far her hands are below their place.
    const sunk = smoothstep(this.away) * low, down = drop + sunk;
    if (still || joined) return [0, 1, 0, down];
    // What the hands of the next pose do is not for those that are on the way out.
    const own = 1 - smoothstep(this.away * 2);
    if (grip) {
      const [s, c] = [sin(q.tilt * own), cos(q.tilt * own)], [x, y] = grip;
      return [s, c, x + q.nx * own - x * c + y * s, y + down + q.ny * own - x * s - y * c];
    }
    const [ox, oy] = side === "near" ? [q.nx, q.ny] : [q.fx, q.fy];
    if (!free && !raised[side]) return [0, 1, ox * own, down + oy * own];
    // An arm in the air goes along with her, and comes and goes below her shoulder.
    const [shoulder, elbow] = joints[side]!, [sx, sy] = this.body(shoulder);
    return [0, 1, sx - shoulder[0] + ox * own + (shoulder[0] - elbow[0]) * smoothstep(this.away) * (free ? 0 : 0.8), sy - shoulder[1] + oy * own + sunk];
  }
  /** Where a painted point is that goes along with the hand. */
  private hand(side: Side, [px, py]: P): P {
    const [s, c, x, y] = this.carried(side);
    return [x + px * c - py * s, y + px * s + py * c];
  }

  /** The arms of the pose: what lies behind her clothes, and what lies in front of her. */
  private reached(): [back: Layer[], over: Layer[], front: Layer[]] {
    const { lay, half: { sets, meshes, sleeves } } = this;
    const { joints, free, still, raised, rises } = sets[this.arms], loose = smoothstep(this.away * 3);
    // While her hands are below the desk her arms hang: a sleeve that was painted bent cannot follow them so far.
    // One that leads to a raised hand has to be there as soon as that is seen, or she would have a third arm.
    const from = (side: Side) => raised[side] ? 1.5 : 0;
    const between = (side: Side) => free ? 0 : smoothstep(this.away * 4 - from(side)), own = (side: Side) => free || still ? 1 : 1 - smoothstep(this.away * 4 - from(side) - 0.6);
    const carried = [this.carried("near"), this.carried("far"), ...free || !this.away ? [] : [this.carried("near", "hang"), this.carried("far", "hang")]];
    for (const side of SIDES) if (joints[side]) { const [, , w, h] = joints[side]!; this.wrists[side] = this.hand(side, [lerp(w[0], h[0], 0.6), lerp(w[1], h[1], 0.6)]); }
    const laid = (part: string, arms = this.arms, alpha = 1): Layer[] => {
      const mesh = meshes[part];
      if (!mesh || alpha <= 0) return [];
      const { rest, out } = mesh, corners = sleeves[part];
      const [near, far] = [carried[arms === this.arms ? 0 : 2], carried[arms === this.arms ? 1 : 3]];
      for (let i = 0; i < corners.length; i += 1) {
        const j = i * 2, { side, with: own, held } = corners[i], w = lerp(held, own, loose), px = rest[j], py = rest[j + 1];
        if (w < 1) lay(px, py, out, j);
        if (w <= 0) continue;
        const [s, c, x, y] = side === "near" ? near : far;
        out[j] = lerp(w < 1 ? out[j] : 0, x + px * c - py * s, w);
        out[j + 1] = lerp(w < 1 ? out[j + 1] : 0, y + px * s + py * c, w);
      }
      return [{ mesh, tint: { cloth: true, alpha }, sort: /N(?:-\w+)?$/.test(part) ? "near" : "far" }];
    };
    const name = `arms-${this.arms}`;
    return [
      [...laid("arms-hangF", "hang", between("far")), ...laid("arms-hangN", "hang", between("near")), ...laid(`${name}F`, this.arms, own("far")), ...laid(name, this.arms, own("near")), ...laid(`${name}N`, this.arms, own("near"))],
      laid(`${name}F-over`, this.arms, own("far")).concat(laid(`${name}-over`, this.arms, own("far"))),
      // A sleeve before her clothes gives way to the hanging one like any other; a forearm is there as long as its hand.
      [...laid(`${name}F-top`), ...still ? [] : laid(`${name}-fore`, this.arms, rises ? 1 : own("near")), ...laid(`${name}-top`), ...still ? laid(`${name}-fore`) : [], ...laid(`${name}-ink`), ...laid(`${name}N-fore`, this.arms, own("near")), ...laid(`${name}N-top`)],
    ];
  }

  /** Where the middle of what she holds is now, in units. */
  get gripped(): P | null {
    const { grip } = this.half.sets[this.arms];
    return grip && this.hand("near", grip);
  }

  /** What was painted into her hands is no extra thing. Her keys lie on the desk for as long as her hands are there. */
  props(): Prop[] {
    // She has to have the hand up that holds it.
    const things = this.held?.(this.wrists).filter(({ name }) => (name === "sign" && this.arms === "fist") || (name === "plane" && this.arms === "palm")) ?? [];
    return this.arms === "type" ? [...things, { name: "keys", x: 0.6, y: lerp(-3.2, 14, smoothstep(this.away)), turn: 0, size: 1.5 }] : things;
  }

  /** Her face, and her lashes for themselves: they are drawn over her hair, or half of what an eye tells would be hidden. */
  private eyesAndMouth(): [face: Layer[], lashes: Layer[]] {
    const { q, face, onFace, half: { meshes, sketch: { ink, painted, art } } } = this;
    const eye = (side: Side) => eyeOf({ meshes, lids: art.lids, ink, sizes: { white: art.size, iris: art.size }, onFace, mask: "own" }, side, q, face);
    const talk = q.talk > 0.05;
    const mouth = meshes[`mouth-${talk ? "talk" : face.mouth}`] ?? meshes[face.mouth === "cat" ? "mouth-smile" : "mouth-flat"];
    const { at } = mouth.art;
    const top = at[1] + at[3] * 0.2, open = talk ? 0.35 + 0.75 * q.talk : 1;
    const [far, near] = [eye("far"), eye("near")];
    // A closed eye is a stroke of ink for everybody.
    const lashes = [far.pop()!, near.pop()!].map((lash) => painted && (lash.mesh === meshes["eyeN-lash"] || lash.mesh === meshes["eyeF-lash"]) ? { ...lash, tint: undefined } : lash);
    return [[...far, ...near, { mesh: mouth.bend((x, y, out, i) => onFace(x, top + (y - top) * open, out, i)), sort: "mark" }], lashes];
  }

  private brow(which: Side): Layer {
    const { q: { brow: b }, half: { meshes, sketch, head: { at: [cx, cy] }, ball: [wide, high, deep] } } = this;
    const mesh = meshes[which === "near" ? "eyeN-brow" : "eyeF-brow"];
    const { at } = mesh.art;
    const inner = which === "near" ? 1 : -1;
    return { tint: { alpha: 0.85, flat: sketch.brow }, sort: "ink", mesh: mesh.bend((x, y, out, i) => {
      const w = ((x - at[0]) / at[2] * 2 - 1) * inner;
      const rx = (x - cx) / wide, ry = (y - cy) / high;
      this.put(x, y + b * w * 0.6 + abs(b) * (b > 0 ? 0.25 : -0.4), deep * sqrt(max(0, 1 - rx * rx * 0.8 - ry * ry * 0.7)) + 0.6, out, i);
    }) };
  }

  parts(): readonly Layer[] {
    const { half, version } = this;
    // All of one kind share their meshes: they have her shape only until somebody else is laid.
    if (this.drawn?.version === version && half.shown === this) return this.drawn.layers;
    this.fix();
    const { meshes, ties } = half;
    const [back, over, arms] = this.reached();
    // Her head lies on her arms when she sleeps, and her hair falls over them.
    const [under, front] = half.sets[this.arms].still ? [arms, []] : [[], arms];
    const [face, lashes] = this.eyesAndMouth();
    const worn = (where: Worn["where"]) => half.worn.flatMap(({ part, where: own, on, steady, ties: knots }, i): Layer[] => own !== where ? [] : [{
      mesh: this.hung[i] ? this.along(part, course(this.hung[i]!.p), knots) : meshes[part].bend(on === undefined ? this.lay : steady ? this.upright(steady, on) : (x, y, out, j) => this.put(x, y, on, out, j)), sort: "own",
    }]);
    const layers: Layer[] = [
      ...worn("behind"), this.backHair(), ...worn("back"), ...meshes.lining ? [{ mesh: meshes.lining.bend(this.lay), tint: { cloth: true }, sort: "torso" } as const] : [], ...back, { mesh: meshes.body.bend(this.lay), tint: { cloth: true }, sort: "torso" }, ...over, ...under,
      { mesh: this.along("lockF", this.beside(1), ties.lockF), sort: "strand" }, { mesh: this.along("lockN", this.beside(0), ties.lockN), sort: "strand" },
      { mesh: meshes.head.bend(this.onFace) }, { mesh: meshes.nose.bend(this.onFace) }, ...face, ...worn("under"),
      { mesh: meshes.front.bend(this.onCap), sort: "hair" }, ...lashes, this.brow("near"), this.brow("far"), ...worn("over"),
      ...this.props().flatMap((prop) => thing(this.look.puppet, prop)), ...front,
    ];
    half.shown = this;
    this.drawn = { version, layers };
    return layers;
  }

  /** Left, top, right and bottom of all that is seen above the desk. */
  extent(): readonly [number, number, number, number] {
    const box: [number, number, number] = [Infinity, 0, -Infinity];
    for (const { mesh } of this.parts()) mesh.bound(box);
    return [...box, 0];
  }
  across(): P { const [from, , to] = this.extent(); return [from, to]; }
}
