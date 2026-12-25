import type { P } from "./geo";
import type { Sort } from "./pattern";

/*
 * A painted part on a small mesh. For every picture the rig says where each corner goes, and the
 * painting bends with it.
 */

type Rect = readonly [x: number, y: number, w: number, h: number];
/** `src` in the texture, `at` where the part lies in the painting, in units of the girl. */
export type PartArt = {
  src: Rect;
  at: Rect;
  /** Which of her pictures it is in, and how large that one is, if it is not her own. */
  picture?: number;
  size?: readonly [number, number];
  /** Joints or middle line as they were painted, in pixels of the large painting, if they lie elsewhere than hers. */
  line?: readonly P[];
};
export type Art = { size: readonly [number, number]; parts: Record<string, PartArt> };

/** Says where a point goes. It writes instead of handing back a pair, because a picture has thousands of points. */
export type Lay = (x: number, y: number, out: { [at: number]: number }, at: number) => void;

/** Two triangles for every field of a grid. */
const woven = new Map<string, Uint16Array>();
function weave(nx: number, ny: number) {
  const known = woven.get(`${nx} ${ny}`);
  if (known) return known;
  const index = new Uint16Array(nx * ny * 6);
  for (let row = 0, at = 0; row < ny; row += 1) {
    for (let col = 0; col < nx; col += 1, at += 6) {
      const a = row * (nx + 1) + col;
      index.set([a, a + 1, a + nx + 1, a + 1, a + nx + 2, a + nx + 1], at);
    }
  }
  woven.set(`${nx} ${ny}`, index);
  return index;
}

export class Mesh {
  /** Where the corners lie in the painting, and where they are now. */
  readonly rest: Float32Array;
  out: Float32Array;
  readonly uv: Float32Array;
  readonly index: Uint16Array;
  readonly corners: number;
  /** Where a corner lies on the part that cuts this one off, in the shared texture. */
  mask: Float32Array | null = null;
  readonly picture: number;

  /** `shared` parts come from the texture of all girls; `shift` lays them onto the face of this one. */
  constructor(public art: PartArt, size: readonly [number, number], nx: number, ny: number, readonly shared = false, shift: P = [0, 0]) {
    const n = (nx + 1) * (ny + 1);
    this.corners = n;
    this.picture = art.picture ?? (shared ? 1 : 0);
    this.rest = new Float32Array(n * 2);
    this.uv = new Float32Array(n * 2);
    const { src, at } = art;
    this.art = { ...art, src, at: [at[0] + shift[0], at[1] + shift[1], at[2], at[3]] };
    const sourceSize = art.size ?? size;
    let i = 0;
    for (let row = 0; row <= ny; row += 1) {
      for (let col = 0; col <= nx; col += 1) {
        const [u, v] = [col / nx, row / ny];
        this.rest[i] = this.art.at[0] + at[2] * u;
        this.rest[i + 1] = this.art.at[1] + at[3] * v;
        // Which texture it is travels with the coordinate.
        this.uv[i] = (src[0] + src[2] * u) / sourceSize[0] + (shared ? 2 : 0);
        this.uv[i + 1] = (src[1] + src[3] * v) / sourceSize[1];
        i += 2;
      }
    }
    this.out = this.rest.slice();
    this.index = weave(nx, ny);
  }

  /** A second one of the same part, for a picture that shows it twice. */
  copy(): Mesh { return Object.assign(Object.create(Mesh.prototype) as Mesh, this, { out: this.out.slice() }); }

  /** `where` writes both numbers of a corner to `out`, from `at` on. */
  bend(where: Lay) {
    const { rest, out, corners } = this;
    for (let i = 0; i < corners * 2; i += 2) where(rest[i], rest[i + 1], out, i);
    return this;
  }

  /** Moves it in one piece: its point `from` goes to `to`. */
  move([fx, fy]: P, [tx, ty]: P, turn: number, sx = 1, sy = sx) {
    const { rest, out, corners } = this;
    const [s, c] = [Math.sin(turn), Math.cos(turn)];
    for (let i = 0; i < corners * 2; i += 2) {
      const dx = (rest[i] - fx) * sx;
      const dy = (rest[i + 1] - fy) * sy;
      out[i] = tx + dx * c - dy * s;
      out[i + 1] = ty + dx * s + dy * c;
    }
    return this;
  }

  /** Put a shoe's lowest painted pixel on the girl's floor. */
  dropToFloor() {
    let bottom = -Infinity;
    for (let i = 1; i < this.rest.length; i += 2) bottom = Math.max(bottom, this.rest[i]);
    for (let i = 1; i < this.rest.length; i += 2) { this.rest[i] -= bottom; this.out[i] -= bottom; }
    const at = this.art.at;
    this.art = { ...this.art, at: [at[0], at[1] - bottom, at[2], at[3]] };
  }
}

export type Tint = {
  light?: number;
  alpha?: number;
  /** One flat colour instead of the painted ones: for shadows, and for strokes that take her colour. */
  flat?: string;
  /** Red, green and blue made a little stronger, for skin that is paler than the shared one. */
  gain?: readonly [number, number, number];
  /** Belongs to her clothes, which can have other colours. */
  cloth?: boolean;
};

/** `sort` is what it is in her pattern: skin, if nothing else is said. */
export type Layer = { mesh: Mesh; mask?: boolean; tint?: Tint; sort?: Sort };
export type Outfit = { cloth: string; trim: string };

type Rgba = readonly [number, number, number, number];
const NOTHING: Rgba = [0, 0, 0, 0];
const known = new Map<string, Rgba>();
/** `#rrggbb` for the graphics card; transparent if there is none. */
export function rgba(hex: string | undefined): Rgba {
  if (!hex) return NOTHING;
  let value = known.get(hex);
  if (!value) {
    const part = (at: number) => parseInt(hex.slice(at, at + 2), 16) / 255;
    known.set(hex, value = [part(1), part(3), part(5), 1]);
  }
  return value;
}
