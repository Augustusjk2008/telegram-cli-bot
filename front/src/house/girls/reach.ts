import { lerp } from "./geo";
import type { Figure } from "./figure";
import { Girl, type Prop } from "./girl";
import { Half } from "./half";
import type { Mesh } from "./mesh";
import { kit, LAP, UNIT, type Puppet } from "./puppet";
import type { Course } from "./strand";

/*
 * How much room she takes at this moment. Her place in the shared texture is exactly that large, so
 * nothing of her may lie outside, and what is empty costs time for every picture. Points on her head
 * and body go along with it; whatever follows a line is as wide as its painting is around that line.
 */

/** The widest painted part of its kind, in units from its line to its outermost pixel. */
const WIDE = { arm: 5.5, leg: 4.2, lock: 5.4, soft: 7.4, side: 7.2, inner: 2, tip: 4 };
/** Painted things are round: so much of the corners of their frame is empty. */
const CORNER = 0.16;

type Fixed = readonly [x: number, y: number, z: number];
type Measure = { falls: readonly number[]; locks: readonly number[]; head: Fixed[]; body: Fixed[]; spin: (readonly [x: number, y: number, z: number, r: number])[]; hands: Record<string, readonly number[]>; boots: readonly (readonly number[])[]; skirt: readonly number[] };
const measures = new WeakMap<Puppet, Measure>();

function frame({ art: { at: [x, y, w, h] } }: Mesh, z: number): Fixed[] {
  const [dx, dy] = [w * CORNER, h * CORNER];
  return [[x + dx, y, z], [x + w - dx, y, z], [x + w, y + dy, z], [x + w, y + h - dy, z], [x + w - dx, y + h, z], [x + dx, y + h, z], [x, y + h - dy, z], [x, y + dy, z]];
}

function measure(puppet: Puppet): Measure {
  const { meshes, sketch, soft, stiff, legs, falls, locks, hair } = puppet;
  const head = [...frame(meshes[sketch.earless ? "bald" : "head"], 0), ...frame(meshes.fringe, 0)];
  const body = frame(meshes.torso, 0);
  const spin: Measure["spin"] = [];
  // What hangs begins somewhere above its line, and there it is fixed.
  const roots = (mesh: Mesh, z: number): Fixed[] => { const { at: [x, y, w] } = mesh.art; return [[x, y, z], [x + w, y, z]]; };
  head.push(...roots(meshes.backhair, -5), ...roots(meshes.lockN, 5), ...roots(meshes.lockF, 5));
  for (const { part, on } of soft) if (on !== "body") head.push(...roots(meshes[part], on));
  for (const { part, on, moves } of stiff) {
    const mesh = meshes[part];
    const { at: [x, y, w, h] } = mesh.art;
    if (moves === "spin") spin.push([x + w / 2, y + h / 2, Number(on), Math.max(w, h) / 2]);
    else head.push(...frame(mesh, Number(on)));
  }
  const around = (mesh: Mesh, [px, py]: readonly [number, number]) => { const { at: [x, y, w, h] } = mesh.art; return [x - px, y - py, x + w - px, y + h - py]; };
  // Hair may be painted longer than the line it follows, and what is left over goes on in the same direction.
  const beyond = ({ rest, corners }: Mesh, { line }: Course, share: (corner: number) => number = () => 1) => {
    const [x, y] = line[line.length - 1];
    let far = 0;
    for (let i = 0; i < corners; i += 1) if (rest[i * 2 + 1] > y && share(i) > 0.2) far = Math.max(far, Math.hypot(rest[i * 2] - x, rest[i * 2 + 1] - y));
    return far;
  };
  const { skirt: { top, hem, lap = LAP }, floor } = sketch;
  const across = (x: number) => (x - floor[0]) / UNIT;
  return {
    head, body, spin,
    falls: falls.map((fall, i) => beyond(meshes.backhair, fall, (corner) => { const { a, w } = hair[corner]; return a === i ? 1 - w : a + 1 === i ? w : 0; })),
    locks: [beyond(meshes.lockN, locks[0]), beyond(meshes.lockF, locks[1])],
    hands: Object.fromEntries(Object.keys(meshes).filter((name) => name.startsWith("hand-")).map((name) => [name.slice(5), around(meshes[name], kit.wrist)])),
    boots: [around(meshes.bootN, legs.near[2]), around(meshes.bootF, legs.far[2])],
    skirt: [Math.min(across(top[0]), across(hem[0])), Math.max(across(top[1]), across(hem[1])), meshes.skirt.art.at[1], meshes.skirt.art.at[1] + meshes.skirt.art.at[3], ...lap, meshes.skirt.art.at[0], meshes.skirt.art.at[0] + meshes.skirt.art.at[2]],
  };
}

let [x0, y0, x1, y1] = [0, 0, 0, 0];
const add = (x: number, y: number, r = 0) => {
  if (x - r < x0) x0 = x - r;
  if (x + r > x1) x1 = x + r;
  if (y - r < y0) y0 = y - r;
  if (y + r > y1) y1 = y + r;
};
/** What is long enough lies on the floor, and never under it. */
const hang = ([x, y]: readonly [number, number], r: number, low = Math.min(r, WIDE.soft)) => { add(x - r, y - low); add(x + r, Math.min(0, y + low)); };
/** The corners of a rectangle that is turned round the origin of its numbers. */
const turned = (px: number, py: number, box: readonly number[], turn: number, flip = 1) => {
  const [s, c] = [Math.sin(turn), Math.cos(turn)];
  for (let i = 0; i < 4; i += 1) {
    const x = box[i & 1 ? 2 : 0] * flip, y = box[i & 2 ? 3 : 1];
    add(px + x * c - y * s, py + x * s + y * c);
  }
};

const things = (puppet: Puppet, { name, x, y, turn, size, wide = 1, board }: Prop) => {
  const mesh = puppet.meshes[`prop-${name}`];
  if (!mesh) return;
  const [w, h] = [mesh.art.at[2] * size * wide / 2, mesh.art.at[3] * size / 2];
  if (board) { add(board.x, board.y); add(board.x + board.w, board.y + board.h); add(x, y + 3, 2); }
  else turned(x, y, [-w, -h, w, h], turn);
};

/** Left, top, right and bottom, in units from the floor under her, as if she looked to the right. */
export function reach(girl: Figure): readonly [number, number, number, number] {
  // All that is seen of a half figure has been laid already, and the desk cuts her off.
  if (girl instanceof Half) { const [a, b, c, d] = girl.extent(); return [a - 2.2, b - 1.6, c + 2.2, d]; }
  return girl instanceof Girl ? roomOf(girl) : [0, 0, 0, 0];
}

function roomOf(girl: Girl): readonly [number, number, number, number] {
  const { look: { puppet }, q, hanging: { falls, locks, soft } } = girl;
  let own = measures.get(puppet);
  if (!own) measures.set(puppet, own = measure(puppet));
  const b = girl.skeleton();
  const { waist: [wx, wy], head: { at: [hx, hy], neck: [nx, ny] } } = puppet;
  [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];

  const head = (x: number, y: number, z: number, r = 0) => {
    const rx = x - hx;
    const dx = hx + rx * b.cd + z * b.sd - nx;
    const dy = hy + (y - hy) * b.cp + (z * b.cd - rx * b.sd) * b.sp - ny;
    add(b.px + dx * b.hc - dy * b.hs, b.py + dx * b.hs + dy * b.hc, r);
  };
  for (const [x, y, z] of own.head) head(x, y, z);
  for (const [x, y, z, r] of own.spin) head(x, y, z, r);
  for (const [x, y] of own.body) {
    const [dx, dy] = [x - wx, (y - wy) * b.breath];
    add(b.bx + dx * b.bc - dy * b.bs, b.by + dx * b.bs + dy * b.bc, Math.abs(b.turn));
  }

  const tip = (p: readonly (readonly [number, number])[], beyond: number) => {
    const [[ax, ay], [bx, by]] = [p[p.length - 2], p[p.length - 1]];
    const more = beyond / (Math.hypot(bx - ax, by - ay) || 1);
    hang([bx + (bx - ax) * more, by + (by - ay) * more], WIDE.tip);
  };
  falls.forEach(({ p }, i) => {
    for (const point of p) hang(point, i === 0 || i === falls.length - 1 ? WIDE.side : WIDE.inner);
    tip(p, own.falls[i]);
  });
  locks.forEach(({ p }, i) => {
    for (const point of p) hang(point, WIDE.lock);
    tip(p, own.locks[i]);
  });
  soft.forEach(({ p }, i) => { for (const point of p) hang(point, puppet.soft[i].wide ?? WIDE.soft); });

  for (const side of ["near", "far"] as const) {
    const arm = girl.armJoints(side), leg = girl.legJoints(side);
    for (const [x, y] of arm.now.line) add(x, y, WIDE.arm);
    for (const [x, y] of leg.now.line) add(x, y, WIDE.leg);
    turned(arm.wx, arm.wy, own.hands[arm.hand], arm.turn, arm.flip);
    turned(leg.wx, leg.wy, own.boots[side === "near" ? 0 : 1], leg.turn);
  }

  // The skirt opens with her steps and lies on her lap when she sits.
  const [left, right, top, low, lapL, lapR, short, painted0, painted1] = own.skirt;
  const spread = Math.max(0, Math.abs(q.bx - q.ax) - 9) * 0.35 * (1 - q.sit);
  const sway = Math.abs(girl.hem) * 1.1 + Math.abs(b.turn) + Math.abs(q.lean) * 0.35 * (low - top) + 0.6;
  // Hems are wider than the lines at which their sides were measured.
  const over = Math.max(left - painted0, painted1 - right, 0) * lerp(1, 0.9, q.sit);
  const down = b.by + (low - wy) * lerp(1, short, q.sit) + q.sit * 1.6 + 0.4;
  add(lerp(left - spread, lapL, q.sit) - sway - over, Math.min(0, down));
  add(lerp(right + spread, lapR, q.sit) + sway + over, Math.min(0, down));

  for (const prop of girl.props() ?? []) things(puppet, prop);
  // Hardly anything lies under the floor, and filtering takes a little more room.
  return [x0 - 0.8, y0 - 0.8, x1 + 1.2, Math.min(y1, 5) + 1.8];
}
