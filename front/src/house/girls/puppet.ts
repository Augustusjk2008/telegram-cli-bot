import { clamp, lerp, smoothstep, type P } from "./geo";
import { Mesh, type Art } from "./mesh";
import { evenCourse, tie, type Course, type Tie } from "./strand";
import kitData from "./art/kit.json";

/*
 * What does not change about a painting: its parts as meshes, where her joints lie, and which line
 * every corner follows. All girls were painted over the same drawn skeleton, so they share the head,
 * the face, the hands and the size; everything else is measured on the painting, in its pixels.
 */

/** Pixels of the painting to a unit; a girl is about 90 units high. */
export const UNIT = 14.34;
/** Where the shared parts lie: the painting of the first girl. */
const FLOOR: P = [510, 1476];
const HEAD: P = [475, 461];
const NECK: P = [518, 738];

type Lid = { from: number; to: number; top: number[]; low: number[]; lash: { from: number; to: number; line: number[] } };
export type Side = "near" | "far";
export const kit = kitData as unknown as Art & { wrist: P; lids: Record<Side, Lid> };

/** What only she has: a tail, ears, horns, a ribbon. */
export type Extra = {
  part: string;
  /** 0 behind everything, 1 behind the body, 2 on the bare head, 3 under the front hair, 4 on top. */
  depth: 0 | 1 | 2 | 3 | 4;
  /** From its root to its tip. */
  line: readonly P[];
  /** The line it follows on her, if the painting shows it shorter than it is. */
  grown?: readonly P[];
  /** Where it grows: from the body, or on the head, so far in front of its middle. */
  on: "body" | number;
  /** Soft things swing; the number says how firmly they keep their shape. */
  soft?: number;
  damp?: number;
  /** How it moves by itself, and how far. */
  moves?: "wag" | "ear" | "spin";
  much?: number;
  /** An ear on the left or on the right of her head. */
  side?: -1 | 1;
  cloth?: boolean;
};

export type Sketch = {
  art: Art;
  /** The point of the floor under her, and how far her face lies from that of the first girl. */
  floor: P;
  face: P;
  waist: P;
  /** Shoulder, elbow and wrist; hip, knee and ankle. */
  arms: Record<Side, readonly [P, P, P]>;
  legs: Record<Side, readonly [P, P, P]>;
  /** Left and right edge of the skirt at its top and at its hem, and the height of both. */
  skirt: { top: readonly [number, number]; hem: readonly [number, number]; y: readonly [number, number] };
  /** Long hair behind her: courses from the head to the tips, from left to right. */
  falls: readonly (readonly P[])[];
  /** Locks beside the face: near and far. */
  locks: readonly [readonly P[], readonly P[]];
  extras: readonly Extra[];
  /** Colours that differ from the shared parts: how much paler her skin is, her lashes and her brows. */
  skin?: readonly [number, number, number];
  lash?: string;
  brow?: string;
  /** She has ears of another kind, so the shared one is left out. */
  earless?: boolean;
};

const GRID: Record<string, readonly [number, number]> = {
  backhair: [18, 30], fringe: [22, 18], head: [12, 12], lockN: [3, 14], lockF: [3, 14], torso: [8, 10], skirt: [14, 8],
  armN: [6, 16], armF: [6, 16], legN: [2, 12], legF: [2, 12], bootN: [1, 1], bootF: [1, 1], tail: [18, 12], curl: [8, 8], ribbon: [2, 5],
  "prop-sign": [8, 9],
};
const gridOf = (name: string) => GRID[name] ?? (/white|iris|lash/.test(name) ? [8, 8] as const : [2, 2] as const);
/** Held and thrown things, and hands, have no place on her: they are laid wherever they are needed. */
const loose = (name: string) => /^(hand|prop)-/.test(name);

/** Which two courses of the back hair a corner follows, and how much of it still belongs to the head. */
type Hair = { a: number; w: number; head: number; ta: Tie; tb: Tie };
export type SoftExtra = Extra & { course: Course; home: Course; ties: Tie[] };

export class Puppet {
  readonly meshes: Record<string, Mesh> = {};
  readonly ties: Record<string, Tie[]> = {};
  readonly head: { at: P; neck: P };
  readonly waist: P;
  readonly falls: Course[];
  readonly locks: Course[];
  readonly limbs: Record<"armN" | "armF" | "legN" | "legF", Course>;
  readonly arms: Sketch["arms"];
  readonly legs: Sketch["legs"];
  readonly soft: SoftExtra[] = [];
  readonly stiff: (Extra & { root: P })[] = [];
  readonly hair: Hair[] = [];
  /** The part of the fringe that lies over the face: it throws its shape on the forehead, and on nothing else. */
  readonly shade: Mesh;
  readonly lids: Record<Side, Lid>;

  constructor(readonly sketch: Sketch) {
    const { floor, face } = sketch;
    const u = ([x, y]: P): P => [(x - floor[0]) / UNIT, (y - floor[1]) / UNIT];
    const three = (points: readonly [P, P, P]): [P, P, P] => [u(points[0]), u(points[1]), u(points[2])];
    const shift: P = [(face[0] + FLOOR[0] - floor[0]) / UNIT, (face[1] + FLOOR[1] - floor[1]) / UNIT];
    const course = (points: readonly P[], count: number) => evenCourse(points.map(u), count);
    this.head = { at: u([HEAD[0] + face[0], HEAD[1] + face[1]]), neck: u([NECK[0] + face[0], NECK[1] + face[1]]) };
    this.waist = u(sketch.waist);
    this.falls = sketch.falls.map((line) => course(line, 6));
    this.locks = sketch.locks.map((line) => course(line, 5));
    this.arms = { near: three(sketch.arms.near), far: three(sketch.arms.far) };
    this.legs = { near: three(sketch.legs.near), far: three(sketch.legs.far) };
    this.limbs = { armN: course(sketch.arms.near, 4), armF: course(sketch.arms.far, 4), legN: course(sketch.legs.near, 4), legF: course(sketch.legs.far, 4) };

    const cut = (name: string, art: Art, shared: boolean, by: P = [0, 0]) => { const [nx, ny] = gridOf(name); this.meshes[name] = new Mesh(art.parts[name], art.size, nx, ny, shared, by); };
    for (const name of Object.keys(kit.parts)) cut(name, kit, true, loose(name) ? undefined : shift);
    for (const name of Object.keys(sketch.art.parts)) cut(name, sketch.art, false);

    const knot = (name: string, line: Course) => { const { rest, corners } = this.meshes[name]; return Array.from({ length: corners }, (_, i) => tie(line, rest[i * 2], rest[i * 2 + 1])); };
    this.ties.lockN = knot("lockN", this.locks[0]);
    this.ties.lockF = knot("lockF", this.locks[1]);
    for (const [name, line] of Object.entries(this.limbs)) this.ties[name] = knot(name, line);
    for (const extra of sketch.extras) {
      if (extra.soft === undefined) this.stiff.push({ ...extra, root: u(extra.line[0]) });
      else { const count = extra.part === "tail" ? 7 : 3; const line = course(extra.line, count); this.soft.push({ ...extra, course: line, home: extra.grown ? course(extra.grown, count) : line, ties: knot(extra.part, line) }); }
    }
    this.lids = { near: moved(kit.lids.near, shift), far: moved(kit.lids.far, shift) };
    this.shade = shadeOf(sketch, this.meshes[sketch.earless ? "bald" : "head"]);
    this.comb();
  }

  private comb() {
    const { falls, hair, meshes: { backhair: { rest, corners } } } = this;
    const top = falls[0].line[0][1];
    for (let i = 0; i < corners; i += 1) {
      const [x, y] = [rest[i * 2], rest[i * 2 + 1]];
      const at = falls.map(({ line }) => {
        for (let j = 1; j < line.length; j += 1) if (y <= line[j][1]) return lerp(line[j - 1][0], line[j][0], clamp((y - line[j - 1][1]) / (line[j][1] - line[j - 1][1])));
        return line[line.length - 1][0];
      });
      let a = 0;
      while (a < at.length - 2 && x > at[a + 1]) a += 1;
      hair.push({ a, w: smoothstep((x - at[a]) / (at[a + 1] - at[a] || 1)), head: 1 - smoothstep((y - top + 1) / 11), ta: tie(falls[a], x, y), tb: tie(falls[a + 1], x, y) });
    }
  }
}

/** How far the shadow of the fringe falls. */
export const SHADE: P = [0.25, 1.25];

function shadeOf({ art }: Sketch, head: Mesh) {
  const { src: [sx, sy, sw, sh], at: [x, y, w, h] } = art.parts.fringe;
  const { src: [hx, hy, hw, hh], at: [u, v, uw, vh] } = head.art;
  const [x0, y0] = [Math.max(x, u - SHADE[0]), Math.max(y, v - SHADE[1])];
  const [x1, y1] = [Math.min(x + w, u + uw - SHADE[0]), Math.min(y + h, v + vh - SHADE[1])];
  const mesh = new Mesh({ src: [sx + (x0 - x) / w * sw, sy + (y0 - y) / h * sh, (x1 - x0) / w * sw, (y1 - y0) / h * sh], at: [x0, y0, x1 - x0, y1 - y0] }, art.size, 16, 14);
  mesh.mask = mesh.rest.map((value, i) => i % 2 === 0 ? (hx + (value + SHADE[0] - u) / uw * hw) / kit.size[0] : (hy + (value + SHADE[1] - v) / vh * hh) / kit.size[1]);
  return mesh;
}

const moved = ({ from, to, top, low, lash }: Lid, [dx, dy]: P): Lid => ({
  from: from + dx, to: to + dx, top: top.map((y) => y + dy), low: low.map((y) => y + dy),
  lash: { from: lash.from + dx, to: lash.to + dx, line: lash.line.map((y) => y + dy) },
});
