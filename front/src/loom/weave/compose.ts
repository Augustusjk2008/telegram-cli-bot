import type { WorkStep } from "../../chat/workSteps";
import {
  createDraft, drawLettering, drawSelvedge, drawStep, drawWeft, layoutColumns, type Draft, type StepLayout,
} from "./draft";
import { letterColumn, letterLine } from "./lettering";
import { assignColumns, type FigureStep } from "./columns";

/** Where one step lies in a draft, in rows. */
export type StepBand = { step: WorkStep; top: number; rows: number };

export type WovenTurn = { draft: Draft; bands: StepBand[] };

export type TurnCut = {
  warps: number;
  /** Warps kept free on both sides, for example for the selvedge. */
  left: number;
  right: number;
  columns: number;
  /** Rows per step, one of them plain ground. */
  rows: number;
  selvedge?: number;
  headRows?: number;
  footRows?: number;
};

/** A figure spills over its warp group: the more a step moved, the wider it is woven. */
function figureArea(layout: StepLayout, column: number, weight: number, edge: { left: number; right: number }) {
  const left = layout.columnLeft(column);
  const right = layout.columnRight(column);
  const span = right - left;
  return {
    left: Math.max(edge.left, left - Math.round(span * 0.35 * weight)),
    right: Math.min(edge.right, right + Math.round(span * (0.2 + 0.8 * weight))),
  };
}

/** Weaves the steps of one turn, one band below the other. */
export function weaveTurn(steps: readonly WorkStep[], cut: TurnCut): WovenTurn {
  const head = cut.headRows ?? 4;
  const sayRows = Math.min(3, cut.rows);
  const picks = head + steps.reduce((sum, step) => sum + (step.kind === "say" ? sayRows : cut.rows), 0) + (cut.footRows ?? 4);
  const draft = createDraft(cut.warps, picks);
  const columns = assignColumns(steps, cut.columns);
  const layout = layoutColumns(cut.columns, cut.left, cut.warps - cut.right);
  const edge = cut.warps - (cut.selvedge ?? 0);
  const bands: StepBand[] = [];
  let top = head;
  for (const step of steps) {
    if (step.kind === "say") {
      drawStep(draft, { kind: "say", weight: 1 }, { left: 0, right: edge, top: top + 1, rows: 1 });
      bands.push({ step, top, rows: sayRows });
      top += sayRows;
      continue;
    }
    const figure = Math.max(1, cut.rows - 1);
    // A change is what people look for, so its weft shows across the whole width.
    if (step.kind === "edit") drawWeft(draft, "edit", top, figure, edge, 16);
    const area = figureArea(layout, columns.columnOf(step), step.weight, { left: cut.left, right: cut.warps - cut.right });
    drawStep(draft, { ...step, weight: 1 }, { ...area, top, rows: figure });
    bands.push({ step, top, rows: cut.rows });
    top += cut.rows;
  }
  if (cut.selvedge) drawSelvedge(draft, cut.selvedge, "right");
  return { draft, bands };
}

type Run = { step: FigureStep; count: number };

/** Repeats of the same step on the same target become one longer figure. */
export function condense(steps: readonly FigureStep[], limit: number): Run[] {
  const runs: Run[] = [];
  for (const step of steps) {
    const last = runs[runs.length - 1];
    if (last && last.step.kind === step.kind && last.step.target === step.target && last.step.failed === step.failed) last.count += 1;
    else runs.push({ step, count: 1 });
  }
  // The end of the turn says most about where the work stands.
  return runs.length <= limit ? runs : runs.slice(runs.length - limit);
}

const BANNER_GROUPS = 3;

/** A banner for the wall: the name on top, the latest turn below it. */
export function weaveBanner(name: string, steps: readonly FigureStep[], cut: { warps: number; maxPicks: number; head?: number }): Draft {
  const { warps } = cut;
  const top = 9 + (cut.head ?? 0);
  const longest = Math.max(60, cut.maxPicks * 0.62);
  let threads = Math.max(12, Math.min(36, warps - 6));
  let lettering = letterColumn(name, threads);
  while (lettering.height > longest && threads > 12) {
    threads = Math.max(12, Math.min(threads - 1, Math.floor(threads * longest / lettering.height)));
    lettering = letterColumn(name, threads);
  }
  const start = top + lettering.height + 12;
  const foot = 14;
  const room = Math.max(24, cut.maxPicks - start - foot);
  const runs = condense(steps, Math.floor(room / 4));
  const rows = Math.max(4, Math.min(6, Math.floor(room / Math.max(1, runs.length))));
  const heights = runs.map(({ step, count }) => step.kind === "say" ? 3 : rows + Math.min(2, count - 1) * 2);
  while (heights.length > 0 && heights.reduce((sum, value) => sum + value, 0) > room) {
    heights.shift();
    runs.shift();
  }
  const columns = assignColumns(runs.map((run) => run.step), BANNER_GROUPS);
  const draft = createDraft(warps, start + heights.reduce((sum, value) => sum + value, 0) + foot);
  const layout = layoutColumns(BANNER_GROUPS, 2, warps - 2);
  let at = start;
  runs.forEach(({ step }, index) => {
    if (step.kind === "say") {
      drawStep(draft, { kind: "say", weight: 1 }, { left: 0, right: warps, top: at + 1, rows: 1 });
    } else {
      const area = figureArea(layout, columns.columnOf(step), step.weight, { left: 2, right: warps - 2 });
      drawStep(draft, { ...step, weight: 1 }, { ...area, top: at, rows: heights[index] - 1 });
    }
    at += heights[index];
  });
  drawLettering(draft, lettering, Math.floor((warps - lettering.width) / 2), top);
  return draft;
}

/** The head of a bolt: who wove it, in letters as large as the width allows. */
export function weaveHeading(name: string, cut: { warps: number; selvedge: number; threads: number; footRows: number }) {
  const room = cut.warps - cut.selvedge - 12;
  let threads = cut.threads;
  let lettering = letterLine(name, threads);
  while (lettering.width > room && threads > 12) {
    threads = Math.max(12, Math.min(threads - 1, Math.floor(threads * room / lettering.width)));
    lettering = letterLine(name, threads);
  }
  const labelRow = lettering.height + 15;
  const draft = createDraft(cut.warps, labelRow + cut.footRows);
  drawLettering(draft, lettering, 6, 9);
  drawSelvedge(draft, cut.selvedge, "right");
  return { draft, /** First row under the letters, where the label is sewn on. */ labelRow };
}
