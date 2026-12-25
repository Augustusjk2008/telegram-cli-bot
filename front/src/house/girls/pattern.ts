/*
 * What is left of somebody who has been gone for weeks: no paint, only her pattern. Every part has one
 * tone, and the same thin line runs round each of them, as on a sheet of parts to be cut out.
 * girls/bend.ts lays it on the graphics card, sheet/flat.ts without one, and the finish draws the lines.
 */

export type Sort = "hair" | "strand" | "skin" | "torso" | "near" | "far" | "skirt" | "boot" | "own" | "thing"
  /** Ink that lies on whatever is there: lashes, brows and wire. */
  | "ink"
  /** The same where it was painted dark: a mouth. */
  | "mark"
  /** Shadows and blushes are paint, and gone. */
  | "none";

/** The tone of a part, from paper to ink, and its number, by which the next part is told from it. */
export const PATTERN: Partial<Record<Sort, readonly [tone: number, number: number]>> = {
  hair: [0.8, 0.1], strand: [0.8, 0.2], skin: [0, 0.3], torso: [0.3, 0.4], near: [0.3, 0.5], far: [0.3, 0.6], skirt: [0.45, 0.7], boot: [1, 0.8], own: [0.55, 0.9], thing: [0.3, 1],
};
