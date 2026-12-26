import { lerp } from "./geo";
import type { Prop } from "./girl";
import type { Layer } from "./mesh";
import type { Puppet } from "./puppet";

const { max, min } = Math;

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
