import { expect, test } from "vitest";
import { Actor } from "../house/girls/actor";
import { lookOf, TEMPERS, type GirlId } from "../house/girls/cast";
import type { Half } from "../house/girls/half";

const POSES = ["stand", "type", "watch", "chin", "sip", "read", "show", "sitread", "palm", "cheer", "sleep", "startled", "windup"] as const;

const GIRLS = ["claude", "codex", "opencode", "deepseek", "antigravity"] as const;

const seated = (id: GirlId) => {
  const actor = new Actor(lookOf(id), TEMPERS[id], 1);
  const girl = actor.girl as Half;
  return { actor, girl, names: new Map(Object.entries(girl.half.meshes).map(([name, mesh]) => [mesh, name])) };
};

test.each(GIRLS)("no part of the arms of %s is torn while she changes from one pose to another", (id) => {
  const { actor, girl, names } = seated(id);
  const worst = { hand: 0, sleeve: 0 };
  for (const from of POSES) for (const to of POSES) {
    if (from === to) continue;
    actor.strike(from);
    actor.settle(1);
    actor.strike(to);
    for (let frame = 0; frame < 40; frame += 1) {
      actor.update(1 / 60);
      for (const { mesh: { index, rest, out }, mesh } of girl.parts()) {
        const name = names.get(mesh);
        if (!name?.startsWith("arms-")) continue;
        const kind = /-(?:top|ink)$/.test(name) ? "hand" : "sleeve";
        for (let i = 0; i < index.length; i += 3) for (const [p, q] of [[0, 1], [1, 2]]) {
          const [a, b] = [index[i + p] * 2, index[i + q] * 2];
          // What is under the desk is not seen.
          if (out[a + 1] > 0 && out[b + 1] > 0) continue;
          worst[kind] = Math.max(worst[kind], Math.hypot(out[a] - out[b], out[a + 1] - out[b + 1]) / Math.hypot(rest[a] - rest[b], rest[a + 1] - rest[b + 1]));
        }
      }
    }
  }
  // Hands never change their shape. In films a sleeve looks right up to a little over 4; torn ones reached 54.
  expect(worst.hand).toBeLessThan(1.05);
  expect(worst.sleeve).toBeLessThan(4.5);
});

test.each(GIRLS)("however high %s jumps, her hair and her dress go on below the desk", (id) => {
  const { actor, girl, names } = seated(id);
  /** Where the painting of a part ends below, column by column. */
  const ends = (part: string) => {
    const { mesh } = girl.parts().find(({ mesh }) => names.get(mesh) === part)!;
    const { nx, ny, out, art: { rim } } = mesh;
    const bands = rim!.length / 4;
    return Array.from({ length: bands }, (_, i) => {
      const [from, to] = rim!.slice((bands + i) * 2, (bands + i) * 2 + 2);
      const [u, v] = [(i + 0.5) / bands * nx, to / 1000 * ny];
      const [col, row] = [Math.floor(u), Math.min(ny - 1, Math.floor(v))];
      const y = (c: number, r: number) => out[(r * (nx + 1) + c) * 2 + 1];
      return to > from ? (y(col, row) * (row + 1 - v) + y(col, row + 1) * (v - row)) * (col + 1 - u) + (y(col + 1, row) * (row + 1 - v) + y(col + 1, row + 1) * (v - row)) * (u - col) : 0;
    });
  };
  actor.strike("cheer");
  actor.settle(2);
  const deep = ["backhair", "body"].map((part) => [part, ends(part).map((y, i) => y > 7 ? i : -1).filter((i) => i >= 0)] as const);
  for (const [, columns] of deep) expect(columns.length).toBeGreaterThan(16);
  actor.jump(13);
  for (let frame = 0; frame < 60; frame += 1) {
    actor.update(1 / 60);
    for (const [part, columns] of deep) {
      const now = ends(part);
      for (const i of columns) expect(now[i], `${part}, column ${i}, frame ${frame}`).toBeGreaterThan(0);
    }
  }
});
