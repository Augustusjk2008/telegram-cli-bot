import { clamp, lerp } from "./geo";
import type { Lay, Layer, Mesh, Tint } from "./mesh";
import type { Face, Pose } from "./poses";
import type { Lid, Side } from "./puppet";

/** What an eye is made of: its parts, how its lids run, the ink of its lines, and the sizes of the pictures that white and iris are in. */
export type Eye = { meshes: Record<string, Mesh>; lids: Record<Side, Lid>; ink: string | undefined; sizes: { white: readonly [number, number]; iris: readonly [number, number] }; onFace: Lay; mask?: Layer["mask"] };

/** The layers of an open or a closed eye. The lid comes down over the painting, and the iris looks round behind it. */
export function eyeOf({ meshes, lids, ink: stroke, sizes, onFace, mask: cutter = true }: Eye, which: Side, q: Pick<Pose, "lid" | "gx" | "gy">, face: Face): Layer[] {
  const part = (name: string) => meshes[`eye${which === "near" ? "N" : "F"}-${name}`];
  const ink: Tint = { flat: stroke };
  const kind = face.eyes === "open" && q.lid < 0.12 ? "asleep" : face.eyes === "closed" ? "asleep" : face.eyes;
  if (kind !== "open") return [{ mesh: part(kind).bend(onFace), tint: ink, sort: "ink" }];
  const lid = clamp(q.lid, 0.1, 1.06);
  const { from, to, low, top, lash: { from: lf, to: lt, line } } = lids[which];
  const along = (a: number, b: number, list: number[], x: number) => { const u = clamp((x - a) / (b - a)) * (list.length - 1); const i = Math.min(list.length - 2, Math.floor(u)); return lerp(list[i], list[i + 1], u - i); };
  // Closing, the lashes come down from their arch onto a calm line just above the lower lid.
  const floor = low.reduce((sum, y) => sum + y, 0) / low.length;
  const arch = (x: number) => lerp(lerp(floor, along(from, to, low, x), 0.55) - 0.9, along(lf, lt, line, x), lid);
  const cut = (x: number) => lid > 0.97 ? along(from, to, top, x) : Math.max(along(from, to, top, x), arch(x));
  const [white, iris] = [part("white"), meshes[which === "near" ? "irisN" : "irisF"]];
  const clip = (mesh: Mesh, ox: number, oy: number, size: readonly [number, number], mask?: Mesh) => {
    const { at, src } = mesh.art;
    for (let i = 0; i < mesh.corners * 2; i += 2) {
      const x = mesh.rest[i] + ox;
      const y = Math.max(mesh.rest[i + 1] + oy, Math.min(cut(x), at[1] + at[3] + oy));
      mesh.uv[i + 1] = (src[1] + (y - oy - at[1]) / at[3] * src[3]) / size[1];
      if (mask) {
        const { at: ma, src: ms } = mask.art;
        mesh.mask![i] = (ms[0] + (x - ma[0]) / ma[2] * ms[2]) / sizes.white[0];
        mesh.mask![i + 1] = (ms[1] + (y - ma[1]) / ma[3] * ms[3]) / sizes.white[1];
      }
      onFace(x, y, mesh.out, i);
    }
    return mesh;
  };
  iris.mask ??= new Float32Array(iris.corners * 2);
  return [{ mesh: clip(white, 0, 0, sizes.white) }, { mesh: clip(iris, q.gx * 1.15, q.gy * 0.95, sizes.iris, white), mask: cutter, sort: "mark" },
    { mesh: part("low").bend(onFace), tint: { ...ink, alpha: 0.6 }, sort: "ink" }, { mesh: part("lash").bend((x, y, out, i) => onFace(x, y + arch(x) - along(lf, lt, line, x), out, i)), tint: ink, sort: "ink" }];
}
