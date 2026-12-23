import { useContext, useLayoutEffect, useRef } from "react";
import { STEP_NAMES } from "../chat/workSteps";
import { clothColors } from "./dyes";
import { SchemeContext, useDevicePixelRatio } from "./environment";
import { createDraft, drawStep, type StepKind } from "./weave/draft";
import { devicePitch, renderCloth } from "./weave/renderer";

const WARPS = 13;
const PICKS = 6;

/** A snippet of cloth in the weave of one kind of step, used wherever the kinds are explained. */
export function Swatch({ kind, dye }: { kind: StepKind; dye: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const dpr = useDevicePixelRatio();
  const scheme = useContext(SchemeContext);
  const pitch = devicePitch(2, dpr) / dpr;
  useLayoutEffect(() => {
    if (!canvas.current) return;
    const draft = createDraft(WARPS, PICKS);
    if (kind === "say") drawStep(draft, { kind, weight: 1 }, { left: 0, right: WARPS, top: 3, rows: 1 });
    else drawStep(draft, { kind, weight: 1 }, { left: 0, right: WARPS, top: 0, rows: PICKS });
    renderCloth(canvas.current, {
      width: WARPS * pitch, height: PICKS * pitch, dpr, pitch: 2, pieces: [{ draft, top: 0 }], ...clothColors(dye, scheme),
    });
  }, [dpr, dye, kind, pitch, scheme]);
  return <canvas ref={canvas} aria-hidden="true" className="loom-swatch" style={{ width: WARPS * pitch, height: PICKS * pitch }} />;
}

export type StepCounts = Partial<Record<StepKind, number>>;

const ORDER: StepKind[] = ["read", "run", "edit", "web", "team"];

export function countSteps(steps: readonly { kind: StepKind }[]): StepCounts {
  const counts: StepCounts = {};
  for (const { kind } of steps) counts[kind] = (counts[kind] ?? 0) + 1;
  return counts;
}

/** Remarks are part of the cloth, but they are not steps. */
export function totalSteps(counts: StepCounts) {
  return ORDER.reduce((sum, kind) => sum + (counts[kind] ?? 0), 0);
}

/** "查看 21  运行 13  修改 9", each with its weave: the figures explain the cloth. */
export function StepLegend({ counts, dye, short }: {
  counts: StepCounts;
  dye: string;
  /** Leaves the names to the weaves where space is tight; they are still read out. */
  short?: boolean;
}) {
  return (
    <ul className="loom-legend">
      {ORDER.filter((kind) => counts[kind]).map((kind) => (
        <li key={kind}>
          <Swatch kind={kind} dye={dye} />
          <span className={short ? "sr-only" : undefined}>{STEP_NAMES[kind]}</span>
          <b>{counts[kind]}</b>
        </li>
      ))}
    </ul>
  );
}
