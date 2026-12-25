import { clamp, lerp, limb, smoothstep, type P } from "./geo";
import type { Art, Lay, Layer, Mesh, Outfit, Tint } from "./mesh";
import { HANDS, REST, type Face, type Pose, type PoseName } from "./poses";
import { INSTEP, kit, LAP, SHADE, UNIT, type Puppet, type Side } from "./puppet";
import { course, follow, Strand, type Course } from "./strand";

/*
 * A painted girl. Everything about her comes from numbers: the head is a ball that the face slides
 * over, arms and legs reach for points, the skirt gives way to the feet, and what hangs is simulated.
 * One unit is about a ninetieth of her height; her origin is the floor under her.
 */

export type GirlId = "claude" | "codex" | "opencode" | "deepseek" | "antigravity";

export type Look = {
  id: GirlId;
  puppet: Puppet;
  /** Her own atlas, the shared kit, then optional hair and dress atlases. */
  pictures: readonly Art[];
  pictureSources: readonly string[];
  /** The dark line round her. */
  ink: string;
  /** How firmly hair keeps its shape, and how soon it comes to rest. */
  stiff: number;
  damp: number;
  /** Where there is room over her head, beside horns, ears and hats; seen from the middle of it. */
  above: P;
  /** The colours of her clothes, if they are not the painted ones. */
  outfit?: Outfit;
};

/** Something in her hands or beside her: `wide` squeezes it, a `board` is stretched without its corners. */
export type Prop = { name: string; x: number; y: number; turn: number; size: number; wide?: number; board?: { x: number; y: number; w: number; h: number } };
export type Held = (hands: Record<Side, P>) => Prop[];

const { sin, cos, abs, max, min, sqrt, PI } = Math;
/** All were painted looking a little to the right. */
const YAW = 0.42;
/** Holds a single point for a moment. */
const SPOT: [number, number] = [0, 0];

/** What hangs down to the floor lies on it. */
const FLOOR = -0.6;

/** The layers of a thing. Its meshes are those of any girl, for all share the picture. */
export function thing(puppet: Puppet, { name, x, y, turn, size, wide = 1, board }: Prop): Layer[] {
  const mesh = puppet.meshes[`prop-${name}`];
  const { at } = mesh.art;
  if (!board) return [{ mesh: mesh.copy().move([at[0] + at[2] / 2, at[1] + at[3] / 2], [x, y], turn, size * wide, size), sort: "thing" }];
  // The frame of a sign keeps its width, however long the command on it is; its post is as thin as before.
  const edge = 0.8;
  const stretch = (u: number, from: number, long: number, most: number) => u < 0.125 ? from + u / 0.125 * most : u > 0.875 ? from + long - (1 - u) / 0.125 * most : from + most + (u - 0.125) / 0.75 * (long - 2 * most);
  const across = (px: number) => (px - at[0]) / at[2];
  const down = (py: number) => (py - at[1]) / at[3] * 9;
  const post = mesh.copy().bend((px, py, out, i) => { out[i] = x + (across(px) - 0.5) * at[2] * 0.6; out[i + 1] = lerp(board.y + board.h - 1.5, y + 2.6, max(0, down(py) - 5) / 4); });
  const plate = mesh.copy().bend((px, py, out, i) => { out[i] = stretch(across(px), board.x, board.w, at[2] / 8 * edge); out[i + 1] = stretch(min(1, down(py) / 5), board.y, board.h, at[3] / 72 * 5 * edge); });
  return [{ mesh: post, sort: "thing" }, { mesh: plate, sort: "thing" }];
}

export class Girl {
  x = 0;
  /** -1 looks left, 1 looks right; it passes through 0 on the way. */
  facing = 1;
  q: Pose = { ...REST };
  pose: PoseName = "stand";
  face: Face = { eyes: "open", mouth: "smile" };
  time = 0;
  /** How far the hem swings. */
  hem = 0;
  /** What is stuck in her hair and turns there. */
  private spin = 0;
  /** 1 while she works. At 0 nothing about her moves by itself for long. */
  draught = 1;
  held: Held | null = null;
  private readonly strands: { falls: Strand[]; locks: Strand[]; soft: Strand[] };
  private readonly wrists: Record<Side, P> = { near: [0, 0], far: [0, 0] };
  private readonly lockLines: [number, number][][];
  private started = false;
  /** Nobody sees her yet: she is in her pose at once, and her hair where it will hang. */
  laid = false;
  private was = { x: 0, m: 1, v: 0 };

  constructor(readonly look: Look) {
    const { falls, locks, soft } = look.puppet;
    const hang = ({ line }: Course) => new Strand(line);
    this.lockLines = locks.map(({ line }) => line.map(() => [0, 0]));
    this.strands = { falls: falls.map(hang), locks: locks.map(hang), soft: soft.map((extra) => hang(extra.home)) };
  }

  /** Mirrors a length that is given for somebody who looks right. */
  get m() { return this.facing < 0 ? -1 : 1; }
  get turnedness() { return smoothstep(abs(this.facing)); }
  private get roll() { return this.q.hr + this.q.lean * 0.55; }

  /** From her to the room. */
  room([x, y]: P): [number, number] { return [this.x + this.m * x, y]; }

  // ------------------------------------------------------------------ the skeleton, on this painting

  /** What is the same for every point of a picture: how far she has turned and bent, and where her neck is. */
  private readonly now = { turned: 1, turn: 0, breath: 1, slack: 1, bs: 0, bc: 1, bx: 0, by: 0, sd: 0, cd: 1, sp: 0, cp: 1, hs: 0, hc: 1, px: 0, py: 0 };

  /** Has to come before any point is laid, whenever something about her may have changed. */
  private fix() {
    const { q, now, look: { puppet: { waist: [wx, wy], head: { neck: [nx, ny] } } } } = this;
    const turned = this.turnedness;
    now.turned = turned;
    // A body is a barrel: when she turns, its middle moves more than its sides.
    now.turn = (sin(q.yaw * turned) - sin(YAW)) * 5.2;
    now.breath = 1 + 0.011 * sin(this.time * 1.9) * (0.5 + 0.5 * this.draught);
    // Tails of a jacket spread over her lap.
    now.slack = lerp(1, 0.45, q.sit);
    now.bs = sin(q.lean);
    now.bc = cos(q.lean);
    now.bx = wx * turned;
    now.by = wy + 33 - q.hip - q.lift;
    const d = q.hy * turned - YAW;
    now.sd = sin(d);
    now.cd = cos(d);
    now.sp = sin(q.hp);
    now.cp = cos(q.hp);
    now.hs = sin(this.roll);
    now.hc = cos(this.roll);
    this.lay(nx, ny, SPOT, 0);
    [now.px, now.py] = SPOT;
  }

  /** From the painting to the pose, for what belongs to the trunk. */
  private readonly lay: Lay = (x, y, out, at) => {
    const { now, look: { puppet: { waist } } } = this;
    const dx = x - waist[0];
    const dy = (y - waist[1]) * (y > waist[1] ? now.slack : now.breath);
    const u = dx / 9;
    const x1 = dx + now.turn * sqrt(max(0, 1 - u * u));
    out[at] = now.bx + x1 * now.bc - dy * now.bs;
    out[at + 1] = now.by + x1 * now.bs + dy * now.bc;
  };
  private body(x: number, y: number): [number, number] {
    this.lay(x, y, SPOT, 0);
    return [SPOT[0], SPOT[1]];
  }

  /** From the painting to the pose, for what belongs to the head; `z` is how far it lies in front of the middle. */
  private put(x: number, y: number, z: number, out: { [at: number]: number }, at: number) {
    const { now, look: { puppet: { head } } } = this;
    const rx = x - head.at[0];
    const dx = head.at[0] + rx * now.cd + z * now.sd - head.neck[0];
    const dy = head.at[1] + (y - head.at[1]) * now.cp + (z * now.cd - rx * now.sd) * now.sp - head.neck[1];
    out[at] = now.px + dx * now.hc - dy * now.hs;
    out[at + 1] = now.py + dx * now.hs + dy * now.hc;
  }
  private onHead(x: number, y: number, z: number): [number, number] {
    this.put(x, y, z, SPOT, 0);
    return [SPOT[0], SPOT[1]];
  }

  /** A point of the head, seen from its middle; the head has a radius of 18. */
  headPoint(x: number, y: number, z = 0): [number, number] {
    const [cx, cy] = this.look.puppet.head.at;
    this.fix();
    return this.onHead(cx + x, cy + y, z);
  }

  /** How far a point of the face lies in front of the middle of the head. */
  private depth(x: number, y: number) {
    const { at } = this.look.puppet.head;
    const rx = (x - at[0] - 2) / 18.5;
    const ry = (y - at[1]) / 20;
    return 12.5 * sqrt(max(0, 1 - rx * rx * 0.9 - ry * ry * 0.72));
  }

  private readonly onFace: Lay = (x, y, out, at) => this.put(x, y, this.depth(x, y), out, at);

  /** The front hair is a cap: flat at its outline, high over the forehead. */
  private readonly onCap: Lay = (x, y, out, i) => {
    const { at } = this.look.puppet.head;
    const rx = (x - at[0]) / 18.4;
    const ry = min(0, (y - at[1]) / 18.4);
    this.put(x, y, 14.5 * max(0, 1 - rx * rx - ry * ry), out, i);
  };

  // ------------------------------------------------------------------ time

  update(dt: number) {
    this.time += dt;
    this.spin += dt * 0.25 * this.draught;
    this.fix();
    const { q, m, look, strands, was, time, draught } = this;
    const { falls, locks, soft } = look.puppet;
    const settle = !this.started || this.laid;
    const steps = settle ? 1 : max(1, Math.round(dt * 60));
    // What she does in the room, seen from herself: hair stays behind when she starts, and swings on when she stops.
    const v = settle ? 0 : (this.x - was.x) * m / dt;
    const push: P = settle ? [0, 0] : m !== was.m ? [-30, 0] : [(was.v - v) * 0.42, 0];
    this.was = { x: this.x, m, v };
    const trail = clamp(v * 0.0026, -0.2, 0.2);
    const run = (strand: Strand, [x, y]: P, phase: number, { tilt, stiff, damp, reach, gust, sway }: { tilt: number; stiff: number; damp: number; reach: number; gust: number; sway?: (u: number) => number }) => {
      if (settle) { strand.place(x, y, tilt); return; }
      const draft = (sin(time * 1.1 - phase * 0.55) + 0.5 * sin(time * 2.3 + phase)) * gust * draught - trail;
      const wind = sway ?? ((u: number) => draft * u);
      const blow = wind(1);
      if (!push[0] && strand.carry(x, y, tilt, blow)) return;
      for (let k = 0; k < steps; k += 1) strand.step(dt / steps, x, y, { tilt, stiff, damp, wind, reach, floor: FLOOR, push: k ? [0, 0] : [push[0] * steps * (reach < 0.45 ? 0.7 : 1), 0] });
      strand.watch(dt / steps, tilt, blow);
    };
    const calm = (damp: number) => lerp(8, damp + 0.8, draught);
    const wag = smoothstep(sin(time * 0.55) * 4 - 2.4);
    falls.forEach(({ line: [[x, y]] }, i) => run(strands.falls[i], this.onHead(x, y, -5), i, { tilt: this.roll * 0.4, stiff: look.stiff * 1.15, damp: calm(look.damp), reach: 0.5, gust: 0.042 }));
    locks.forEach(({ line: [[x, y]] }, i) => run(strands.locks[i], this.onHead(x, y, 5), falls.length + i, { tilt: this.roll * 0.75, stiff: look.stiff * 1.9, damp: calm(look.damp), reach: 0.42, gust: 0.028 }));
    soft.forEach((extra, i) => {
      const [x, y] = extra.home.line[0];
      const much = extra.much ?? 0;
      // While she works a wave runs along her tail without end; whoever rests wags it now and then.
      const lively = lerp(0.6 * wag, 1 + 0.5 * clamp(q.blush - 0.6), draught);
      const sway = extra.moves === "wag" ? (u: number) => much * lively * u * (sin(time * 1.6 - u * 1.5) + 0.35 * sin(time * 0.7 - u)) - trail * u - 0.25 * q.sit * u : undefined;
      const root = extra.on === "body" ? this.body(x, y) : this.onHead(x, y, extra.on);
      if (extra.on !== "body") strands.soft[i].fit(root[1], FLOOR);
      run(strands.soft[i], root, i * 2 + 1, {
        tilt: extra.on === "body" ? q.lean * 0.6 : this.roll * (extra.damp ? 1 : 0.75), stiff: extra.soft!, damp: extra.damp ?? calm(look.damp), reach: extra.on === "body" ? 0.55 : 0.42, gust: 0.028, sway,
      });
    });
    this.started = true;
  }

  /** Where everything is, in units: two pictures with the same trace look the same. */
  trace(out: number[]) {
    const { q, face, strands, time, draught, look: { puppet: { stiff, meshes } } } = this;
    const [hx, hy] = this.headPoint(0, 0);
    out.push(this.x + hx * this.m, hy, this.facing * 12, this.roll * 22, q.hy * 12, q.hp * 14, q.lid * 7, q.gx * 1.5, q.gy * 1.3, q.brow * 2, q.talk * 4,
      q.nx, q.ny, q.fx, q.fy, q.ax, q.ay, q.bx, q.by, q.hip, q.lift, q.squash * 90, q.arms * 4, q.blush, this.hem, face.eyes.length * 5, face.mouth.length * 5, sin(time * 1.9) * 0.4 * draught);
    for (const list of Object.values(strands)) for (const { p } of list) { const [tip, middle] = [p[p.length - 1], p[p.length >> 1]]; out.push(tip[0], tip[1], middle[0], middle[1]); }
    for (const { part, moves, side, much } of stiff) {
      const [, , w, h] = meshes[part].art.at;
      if (moves === "spin") out.push(this.spin * w / 2);
      if (moves === "ear") out.push(this.ear(side, much) * max(w, h));
    }
  }

  // ------------------------------------------------------------------ the parts

  /** The GPU needs the skeleton, before it is applied to any corners. */
  skeleton() { this.fix(); return this.now; }
  get hanging() { return this.strands; }
  get ornament() { return this.roll + this.spin; }
  /** Ears twitch now and then, and droop when she is worried. */
  ear(side = 1, much = 0) {
    const { q, time, draught } = this;
    return side * (max(0, -q.brow) * 0.34 - max(0, q.brow) * 0.06 + much * (max(0, sin(time * 1.7 + side)) ** 14 + 0.18 * sin(time * 1.1 + side)) * (0.3 + 0.7 * draught));
  }
  props() { return this.held?.(this.wrists); }

  /** Keep a lock off the face. */
  hang(strand: Strand, rest: Course, side = 0): Course {
    const line = side ? this.lockLines[side < 0 ? 0 : 1] : strand.p;
    if (side) {
      for (let i = 0; i < line.length; i += 1) {
        line[i][0] = strand.p[i][0];
        line[i][1] = strand.p[i][1];
      }
      const [nx, ny] = this.look.puppet.head.neck;
      this.put(nx, ny, 6, SPOT, 0);
      const chin = SPOT[1] + 1;
      let aside = 0;
      for (let j = 1; j < line.length; j += 1) {
        this.put(rest.line[j][0], rest.line[j][1], 4, SPOT, 0);
        const [ex, ey] = SPOT;
        // Below her chin it swings back, but without a corner.
        aside = ey > chin ? aside * 0.55 : (line[j][0] - ex) * side < -0.7 ? ex - side * 0.7 - line[j][0] : 0;
        line[j][0] += aside;
      }
    }
    return course(line, strand.hanging);
  }

  private along(name: string, now: Course, ties = this.look.puppet.ties[name]) {
    const mesh = this.look.puppet.meshes[name];
    mesh.out.fill(0);
    for (let i = 0; i < ties.length; i += 1) follow(now, ties[i], mesh.out, i * 2);
    return mesh;
  }

  /** Long hair gathers on the floor instead of falling through it. */
  private static gather(mesh: Mesh) {
    const { out } = mesh;
    for (let i = 1; i < out.length; i += 2) if (out[i] > -7) out[i] = -7 + 6.4 * Math.tanh((out[i] + 7) / 6.4);
    return mesh;
  }

  armJoints(which: Side) {
    const { q, look: { puppet } } = this;
    const near = which === "near";
    const [shoulder, elbow, wrist] = puppet.arms[which];
    const calm = 1 - this.turnedness;
    const [gx, gy] = near ? [lerp(q.nx, -2, calm), lerp(q.ny, 18.6, calm)] : [lerp(q.fx, 2, calm), lerp(q.fy, 18.6, calm)];
    const from = this.body(shoulder[0], shoulder[1]);
    // An arm that hangs or lies across her body bends outwards, one that reaches forward bends down.
    const side = near ? 1 : clamp((gx + (14 - gy) * 0.6 - 5) / 3, -1, 1);
    const { middle: [ex, ey], end: [wx, wy] } = limb(from, [from[0] + gx, from[1] + gy], Math.hypot(elbow[0] - shoulder[0], elbow[1] - shoulder[1]), Math.hypot(wrist[0] - elbow[0], wrist[1] - elbow[1]), side);
    // The elbow is a bend, not a corner.
    const bent: P = [lerp(ex, (from[0] + wx) / 2, 0.16), lerp(ey, (from[1] + wy) / 2, 0.16)];
    const now = course([from, [lerp(from[0], ex, 0.52), lerp(from[1], ey, 0.52)], bent, [lerp(ex, wx, 0.48), lerp(ey, wy, 0.48)], [wx, wy]]);
    const name = near ? "armN" : "armF";
    // Hands are painted hanging straight down. The thumb points to her body while an arm hangs, and up when it reaches forward.
    const turn = Math.atan2(wy - ey, wx - ex) - PI / 2;
    const hand = (HANDS[this.pose] ?? HANDS.stand!)[near ? 0 : 1];
    const flip = !near && (hand === "open" || hand === "fist") && abs(turn) < 0.9 ? -1 : 1;
    this.wrists[which] = [wx, wy];
    return { name, now, wx, wy, turn, flip, hand };
  }

  private arm(which: Side, light: number): Layer[] {
    const { name, now, wx, wy, turn, flip, hand } = this.armJoints(which);
    const { look: { puppet } } = this;
    const near = which === "near";
    const palm = puppet.meshes[`hand-${hand}`];
    // Both hands may be the same picture, and the second one needs corners of its own.
    return [
      { mesh: (near ? palm : palm.copy()).move(kit.wrist, [wx, wy], turn, flip, 1), tint: { light, gain: puppet.sketch.skin } },
      { mesh: this.along(name, now), tint: { light, cloth: true }, sort: which },
    ];
  }

  legJoints(which: Side) {
    const { q, look: { puppet }, turnedness: t } = this;
    const near = which === "near";
    const [hip0, knee, ankle] = puppet.legs[which];
    const middle = (puppet.legs.near[2][0] + puppet.legs.far[2][0]) / 2;
    const hip: P = [hip0[0], hip0[1] + 33 - q.hip - q.lift];
    const step = near ? lerp(-4, q.ax, t) : lerp(4, q.bx, t);
    const up = near ? q.ay : q.by;
    // The painted feet stand a little wider than the poses say.
    const foot: P = [middle * (1 - q.sit) + step * lerp(1.3, 1.06, q.sit), ankle[1] - up - q.lift];
    const [a, b] = [Math.hypot(knee[0] - hip0[0], knee[1] - hip0[1]), Math.hypot(ankle[0] - knee[0], ankle[1] - knee[1])];
    // A knee under a skirt only shows when she sits: legs get shorter rather than bent.
    const bone = min(1, Math.hypot(foot[0] - hip[0], foot[1] - hip[1]) * lerp(1.012, 1.16, q.sit) / (a + b));
    const { middle: [ex, ey], end: [wx, wy] } = limb(hip, foot, a * bone, b * bone, -1, 1.4);
    const bent: P = [lerp(ex, (hip[0] + wx) / 2, 0.12), lerp(ey, (hip[1] + wy) / 2, 0.12)];
    const turn = min(0.5, up * 0.06);
    const now = course([hip, bent, [lerp(ex, wx, 0.5), lerp(ey, wy, 0.5)], [wx, wy], [wx - sin(turn) * INSTEP, wy + cos(turn) * INSTEP]]);
    const name = near ? "legN" : "legF";
    return { name, now, wx, wy, ankle, turn };
  }

  private leg(which: Side, light: number): Layer[] {
    const { name, now, wx, wy, ankle, turn } = this.legJoints(which);
    const { look: { puppet } } = this;
    const near = which === "near";
    return [
      { mesh: this.along(name, now), tint: { light, cloth: true }, sort: which },
      { mesh: puppet.meshes[near ? "bootN" : "bootF"].move(ankle, [wx, wy], turn), tint: { light }, sort: "boot" },
    ];
  }

  private skirt(): Layer {
    const { q, look: { puppet }, turnedness: t, time, draught } = this;
    const { sketch: { skirt: { top, hem, y: [y0, y1] }, floor }, waist: [wx, wy] } = puppet;
    const unit = (value: number, axis: 0 | 1) => (value - floor[axis]) / UNIT;
    const [xl0, xr0, xl1, xr1] = [unit(top[0], 0), unit(top[1], 0), unit(hem[0], 0), unit(hem[1], 0)];
    const [t0, t1] = [unit(y0, 1), unit(y1, 1)];
    const [, py] = this.body(wx, wy);
    const lean = q.lean * 0.35;
    const spread = max(0, abs(q.bx - q.ax) - 9) * 0.35 * (1 - q.sit);
    const [lapL, lapR, short] = puppet.sketch.skirt.lap ?? LAP;
    const [left, right] = [lerp(xl1 - spread, lapL, q.sit), lerp(xr1 + spread, lapR, q.sit)];
    const turn = (sin(q.yaw * t) - sin(YAW)) * 5;
    return { tint: { cloth: true }, sort: "skirt", mesh: puppet.meshes.skirt.bend((x, y, out, i) => {
      const k = (y - t0) / (t1 - t0);
      const f = clamp(k, -0.2, 1.3);
      const [l, r] = [lerp(xl0, xl1, f), lerp(xr0, xr1, f)];
      const w = (x - l) / (r - l);
      const swing = this.hem * f * f * 1.1 + 0.35 * sin(time * 1.6 + w * 4) * f * f * draught;
      const nx = lerp(lerp(xl0, left, f), lerp(xr0, right, f), w) + swing + turn * sqrt(max(0, 1 - (w * 2 - 1) ** 2)) * (1 - f * 0.4) - lean * (k * (t1 - t0));
      // Over her knees the cloth lies flat first and then falls.
      out[i] = nx;
      const low = py + (y - wy) * lerp(1, short, q.sit) + q.sit * (w * f * 1.6 - 0.4 * f) + 0.25 * sin(time * 1.6 + w * 5) * f * draught;
      out[i + 1] = low > -3.2 ? -3.2 + 2.9 * Math.tanh((low + 3.2) / 2.9) : low;
    }) };
  }

  private hair(): Layer {
    const { look: { puppet }, strands } = this;
    const mesh = puppet.meshes.backhair;
    const [cx, cy] = puppet.head.at;
    const now = puppet.falls.map((rest, i) => this.hang(strands.falls[i], rest));
    const { rest, out } = mesh;
    out.fill(0);
    puppet.hair.forEach(({ a, w, head, ta, tb }, i) => {
      const j = i * 2;
      if (head < 1) {
        if (w < 1) follow(now[a], ta, out, j, (1 - w) * (1 - head));
        if (w > 0) follow(now[a + 1], tb, out, j, w * (1 - head));
      }
      if (head > 0) {
        // Along the outline of the head front and back hair are the same hair, so there it has no depth.
        const dx = rest[j] - cx;
        const dy = rest[j + 1] - cy;
        this.put(rest[j], rest[j + 1], dy < 0 ? -5 * max(0, 1 - sqrt(dx * dx + dy * dy * 0.9409) / 18.4) : -4 * smoothstep(dy / 8), SPOT, 0);
        out[j] += SPOT[0] * head;
        out[j + 1] += SPOT[1] * head;
      }
    });
    return { mesh: Girl.gather(mesh), sort: "hair" };
  }

  /** The lock beside her face. */
  private lock(which: Side): Layer {
    const { look: { puppet: { locks } }, strands } = this;
    const [name, i, side] = which === "near" ? ["lockN", 0, -1] as const : ["lockF", 1, 1] as const;
    return { mesh: Girl.gather(this.along(name, this.hang(strands.locks[i], locks[i], side))), sort: "strand" };
  }

  private eye(which: Side): Layer[] {
    const { q, face, look: { puppet } } = this;
    const { meshes, sketch: { lash: stroke } } = puppet;
    const part = (name: string) => meshes[`eye${which === "near" ? "N" : "F"}-${name}`];
    const ink: Tint = { flat: stroke };
    const kind = face.eyes === "open" && q.lid < 0.12 ? "asleep" : face.eyes === "closed" ? "asleep" : face.eyes;
    if (kind !== "open") return [{ mesh: part(kind).bend(this.onFace), tint: ink, sort: "ink" }];
    const lid = clamp(q.lid, 0.1, 1.06);
    const { from, to, low, top, lash: { from: lf, to: lt, line } } = puppet.lids[which];
    const along = (a: number, b: number, list: number[], x: number) => { const u = clamp((x - a) / (b - a)) * (list.length - 1); const i = min(list.length - 2, Math.floor(u)); return lerp(list[i], list[i + 1], u - i); };
    // Closing, the lashes come down from their arch onto a calm line just above the lower lid.
    const floor = low.reduce((sum, y) => sum + y, 0) / low.length;
    const arch = (x: number) => lerp(lerp(floor, along(from, to, low, x), 0.55) - 0.9, along(lf, lt, line, x), lid);
    const cut = (x: number) => lid > 0.97 ? along(from, to, top, x) : max(along(from, to, top, x), arch(x));
    const [white, iris] = [part("white"), meshes[which === "near" ? "irisN" : "irisF"]];
    const clip = (mesh: Mesh, ox: number, oy: number, size: readonly [number, number], mask?: Mesh) => {
      const { at, src } = mesh.art;
      for (let i = 0; i < mesh.corners * 2; i += 2) {
        const x = mesh.rest[i] + ox;
        const y = max(mesh.rest[i + 1] + oy, min(cut(x), at[1] + at[3] + oy));
        mesh.uv[i + 1] = (src[1] + (y - oy - at[1]) / at[3] * src[3]) / size[1];
        if (mask) {
          const { at: ma, src: ms } = mask.art;
          mesh.mask![i] = (ms[0] + (x - ma[0]) / ma[2] * ms[2]) / kit.size[0];
          mesh.mask![i + 1] = (ms[1] + (y - ma[1]) / ma[3] * ms[3]) / kit.size[1];
        }
        this.onFace(x, y, mesh.out, i);
      }
      return mesh;
    };
    iris.mask ??= new Float32Array(iris.corners * 2);
    return [{ mesh: clip(white, 0, 0, kit.size) }, { mesh: clip(iris, q.gx * 1.15, q.gy * 0.95, this.look.pictures[0].size, white), mask: true, sort: "mark" },
      { mesh: part("low").bend(this.onFace), tint: { ...ink, alpha: 0.6 }, sort: "ink" }, { mesh: part("lash").bend((x, y, out, i) => this.onFace(x, y + arch(x) - along(lf, lt, line, x), out, i)), tint: ink, sort: "ink" }];
  }

  private mouth(): Layer {
    const { q, face, look: { puppet: { meshes } } } = this;
    const talk = q.talk > 0.05;
    const mesh = meshes[`mouth-${talk ? "talk" : face.mouth}`] ?? meshes["mouth-smile"];
    const { at } = mesh.art;
    const top = at[1] + at[3] * 0.2;
    const open = talk ? 0.35 + 0.75 * q.talk : 1;
    return { mesh: mesh.bend((x, y, out, i) => this.onFace(x, top + (y - top) * open, out, i)), sort: "mark" };
  }

  private brow(which: Side): Layer {
    const { q: { brow: b }, look: { puppet: { meshes, sketch } } } = this;
    const mesh = meshes[which === "near" ? "eyeN-brow" : "eyeF-brow"];
    const { at } = mesh.art;
    const inner = which === "near" ? 1 : -1;
    return { tint: { alpha: 0.92, flat: sketch.brow }, sort: "ink", mesh: mesh.bend((x, y, out, i) => {
      const w = ((x - at[0]) / at[2] * 2 - 1) * inner;
      this.put(x, y + b * w * 0.95 + abs(b) * (b > 0 ? 0.35 : -0.55), this.depth(x, y) + 1, out, i);
    }) };
  }

  /** Ears, horns, tails and ribbons that lie at this depth. */
  private extras(depth: number): Layer[] {
    const { look: { puppet }, strands } = this;
    const out: Layer[] = [];
    puppet.soft.forEach((extra, i) => {
      if (extra.depth !== depth) return;
      const mesh = this.along(extra.part, this.hang(strands.soft[i], extra.home), extra.ties);
      out.push({ mesh: Girl.gather(mesh), tint: { cloth: extra.cloth }, sort: "strand" });
    });
    for (const { depth: at, part, root, on, moves, much, side, cloth } of puppet.stiff) {
      if (at !== depth) continue;
      const z = on as number;
      const mesh = puppet.meshes[part];
      if (moves === "spin") {
        const { at: [x, y, w, h] } = mesh.art;
        const middle: P = [x + w / 2, y + h / 2];
        out.push({ mesh: mesh.move(middle, this.onHead(middle[0], middle[1], z), this.roll + this.spin), tint: { cloth }, sort: "own" });
        continue;
      }
      const turn = moves === "ear" ? this.ear(side, much) : 0;
      const [s, c] = [sin(turn), cos(turn)];
      out.push({ tint: { cloth }, sort: part === "glasses" ? "ink" : "own", mesh: mesh.bend((x, y, laid, i) => {
        const dx = x - root[0];
        const dy = y - root[1];
        this.put(root[0] + dx * c - dy * s, root[1] + dx * s + dy * c, z, laid, i);
      }) });
    }
    return out;
  }

  /** All parts from back to front; what she holds lies between the two lists. */
  private layers(): [Layer[], Layer[]] {
    this.fix();
    const { q, look: { puppet } } = this;
    const { meshes, sketch } = puppet;
    const far = this.arm("far", 0.94);
    const near = this.arm("near", 1);
    // The far arm reaches forward over her lap, but its shoulder is behind her.
    const ahead = q.arms > -0.5 && q.fx > 4 && q.fy > -6;
    // On its way up or down an arm passes behind the head, never across the eyes.
    const passes = q.arms >= -0.5 && q.ny < 3 && q.nx > -12.5 && q.nx < 4.5;
    const back: Layer[] = [...this.extras(0), this.hair(), ...this.extras(1)];
    if (q.arms < 0.5 && !ahead) back.push(...far);
    if (q.arms < -0.5) back.push(...near);
    back.push(...this.leg("far", 0.9), ...this.leg("near", 1), this.skirt(), ...ahead ? far : [], { mesh: meshes.torso.bend(this.lay), tint: { cloth: true }, sort: "torso" });
    if (q.arms >= 0.5 && !ahead) back.push(...far);
    if (passes) back.push(...near);

    back.push({ mesh: meshes[sketch.earless ? "bald" : "head"].bend(this.onFace), tint: { gain: sketch.skin } }, ...this.extras(2));
    for (const name of ["blushN", "blushF"]) back.push({ mesh: meshes[name].bend(this.onFace), tint: { alpha: clamp(0.35 + q.blush * 0.85) }, sort: "none" });
    back.push({ mesh: puppet.shade.bend((x, y, out, i) => { this.onCap(x, y, out, i); out[i] += SHADE[0]; out[i + 1] += SHADE[1]; }), mask: true, tint: { alpha: 0.3, flat: "#db7359" }, sort: "none" });
    back.push(...this.eye("far"), ...this.eye("near"), { mesh: meshes.nose.bend(this.onFace) }, this.mouth());
    back.push(this.lock("far"), this.lock("near"), ...this.extras(3), { mesh: meshes.fringe.bend(this.onCap), sort: "hair" });
    back.push(this.brow("near"), this.brow("far"), ...this.extras(4));
    return [back, !passes && q.arms >= -0.5 ? near : []];
  }

  /** How far she reaches to the left and to the right of her feet, looking to the right. Her face and her clothes are never outermost, and need not be laid for it. */
  across(): P {
    this.fix();
    const layers = [...this.arm("far", 1), ...this.arm("near", 1), ...this.leg("far", 1), ...this.leg("near", 1), this.hair(), this.lock("far"), this.lock("near"), ...[0, 1, 2, 3, 4].flatMap((depth) => this.extras(depth)), ...this.held?.(this.wrists).flatMap((prop) => thing(this.look.puppet, prop)) ?? []];
    let [from, to] = [0, 0];
    for (const { mesh: { out } } of layers) for (let i = 0; i < out.length; i += 2) {
      if (out[i] < from) from = out[i];
      if (out[i] > to) to = out[i];
    }
    return [from, to];
  }

  /** All of her with what she holds, from back to front. */
  parts(): Layer[] {
    const [back, front] = this.layers();
    const held = this.held?.(this.wrists).flatMap((prop) => thing(this.look.puppet, prop)) ?? [];
    return [...back, ...held, ...front];
  }
}
