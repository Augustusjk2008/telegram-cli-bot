import type { P } from "./geo";

/*
 * A painted part on a small mesh. For every picture the rig says where each corner goes, and the
 * painting bends with it.
 */

export type Rect = readonly [x: number, y: number, w: number, h: number];
/** `src` in the texture, `at` where the part lies in the painting, in units of the girl. */
export type PartArt = { src: Rect; at: Rect };
export type Art = { size: readonly [number, number]; parts: Record<string, PartArt> };

/** Says where a point goes. It writes instead of handing back a pair, because a picture has thousands of points. */
export type Lay = (x: number, y: number, out: { [at: number]: number }, at: number) => void;

export class Mesh {
  /** Where the corners lie in the painting, and where they are now. */
  readonly rest: Float32Array;
  out: Float32Array;
  readonly uv: Float32Array;
  readonly index: Uint16Array;
  readonly corners: number;
  /** Where a corner lies on the part that cuts this one off, in the shared texture. */
  mask: Float32Array | null = null;

  /** `shared` parts come from the texture of all girls; `shift` lays them onto the face of this one. */
  constructor(readonly art: PartArt, size: readonly [number, number], nx: number, ny: number, readonly shared = false, shift: P = [0, 0]) {
    const n = (nx + 1) * (ny + 1);
    this.corners = n;
    this.rest = new Float32Array(n * 2);
    this.uv = new Float32Array(n * 2);
    const { src, at } = art;
    this.art = { src, at: [at[0] + shift[0], at[1] + shift[1], at[2], at[3]] };
    let i = 0;
    for (let row = 0; row <= ny; row += 1) {
      for (let col = 0; col <= nx; col += 1) {
        const [u, v] = [col / nx, row / ny];
        this.rest[i] = this.art.at[0] + at[2] * u;
        this.rest[i + 1] = this.art.at[1] + at[3] * v;
        // Which texture it is travels with the coordinate.
        this.uv[i] = (src[0] + src[2] * u) / size[0] + (shared ? 2 : 0);
        this.uv[i + 1] = (src[1] + src[3] * v) / size[1];
        i += 2;
      }
    }
    this.out = this.rest.slice();
    const index: number[] = [];
    for (let row = 0; row < ny; row += 1) {
      for (let col = 0; col < nx; col += 1) {
        const a = row * (nx + 1) + col;
        index.push(a, a + 1, a + nx + 1, a + 1, a + nx + 2, a + nx + 1);
      }
    }
    this.index = new Uint16Array(index);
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

export type Layer = { mesh: Mesh; mask?: boolean; tint?: Tint };
export type Outfit = { cloth: string; trim: string };
