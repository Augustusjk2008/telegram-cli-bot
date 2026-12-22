import type { CSSProperties } from "react";
import { YARNS } from "./dyes";
import type { StepKind } from "./weave/draft";

/**
 * Someone is working: a shuttle goes to and fro in the loose warps and lays a thread with every pass.
 * It carries the yarn of the step at hand, and undyed yarn while there is none.
 */
export function Shuttle({ kind, start = 0 }: {
  kind?: StepKind;
  /** Where in its cycle it starts, 0 to 1, so that the shuttles on the wall do not move in step. */
  start?: number;
}) {
  return (
    <span className="loom-shed" style={{ "--loom-yarn": YARNS[kind ?? "selvedge"], "--loom-start": -start } as CSSProperties} aria-hidden="true">
      <span className="loom-weft" />
      <span className="loom-shuttle" />
    </span>
  );
}
