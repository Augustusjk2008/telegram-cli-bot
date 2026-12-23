import type { StepKind } from "../../chat/workSteps";
import type { Lettering } from "./lettering";

/*
 * A draft is the point paper of one piece of cloth: which thread lies on top at every crossing of a
 * warp (column) and a weft (row, one "pick"). The renderer turns it into lit yarn.
 */

export type { StepKind };

/** Weft yarns. The order is the palette order of the renderer. */
export const WEFT_YARNS = ["ground", "read", "run", "edit", "web", "team", "say", "selvedge"] as const;
export type WeftYarn = typeof WEFT_YARNS[number];

export type Draft = {
  warps: number;
  picks: number;
  /**
   * One byte per crossing, row by row. Bit 0: the weft lies on top. Bit 1: the weft is missing and
   * the warps are bare. Bits 2-4: weft yarn. Bit 5: the warp here is a selvedge warp.
   */
  cells: Uint8Array;
};

export type DraftStep = {
  kind: StepKind;
  /** Warp group this step works on. */
  column: number;
  /** Share of the group's width the figure fills, 0-1. */
  weight: number;
  failed?: boolean;
};

const WEFT_ON_TOP = 1;
const WEFT_MISSING = 2;
const YARN_SHIFT = 2;
const SELVEDGE_WARP = 32;

const YARN_INDEX = Object.fromEntries(WEFT_YARNS.map((yarn, index) => [yarn, index])) as Record<WeftYarn, number>;

/** Ground: an eight-shaft warp satin. The dye shows, the weft only pricks through. */
function groundOnTop(x: number, y: number) {
  return (x * 3 + y) % 8 === 0;
}

/**
 * The three foundation weaves carry the three common kinds of work, so a step can be told by its
 * structure as well as its colour: reading is plain weave, running is twill, editing is satin.
 */
function figureOnTop(kind: StepKind, x: number, y: number) {
  switch (kind) {
    case "read": return (x + y) % 2 === 0;
    case "run": return (x + y) % 4 !== 0;
    case "edit": return (x * 3 + y) % 8 !== 0;
    case "web": return (x + y * 3) % 4 < 2;
    case "team": return (Math.abs((x % 12) - 6) + y) % 4 !== 0;
    case "say": return x % 8 < 5;
  }
}

export function createDraft(warps: number, picks: number): Draft {
  const cells = new Uint8Array(warps * picks);
  for (let y = 0; y < picks; y += 1) {
    for (let x = 0; x < warps; x += 1) {
      cells[y * warps + x] = groundOnTop(x, y) ? WEFT_ON_TOP : 0;
    }
  }
  return { warps, picks, cells };
}

function setCell(draft: Draft, x: number, y: number, onTop: boolean, yarn: WeftYarn) {
  if (x < 0 || x >= draft.warps || y < 0 || y >= draft.picks) return;
  const index = y * draft.warps + x;
  draft.cells[index] = (draft.cells[index] & SELVEDGE_WARP)
    | (onTop ? WEFT_ON_TOP : 0)
    | (YARN_INDEX[yarn] << YARN_SHIFT);
}

/** The finished edge: undyed warps in plain weave, with a pair of dyed ones as the maker's stripe. */
export function drawSelvedge(draft: Draft, width: number, side: "left" | "right") {
  for (let y = 0; y < draft.picks; y += 1) {
    for (let index = 0; index < width; index += 1) {
      const x = side === "left" ? index : draft.warps - 1 - index;
      const stripe = index === width - 3 || index === width - 4;
      const onTop = (x + (y >> 1)) % 2 === 0;
      draft.cells[y * draft.warps + x] = (stripe ? 0 : SELVEDGE_WARP)
        | (onTop ? WEFT_ON_TOP : 0)
        | (YARN_INDEX.selvedge << YARN_SHIFT);
    }
  }
}

/** A float longer than this would snag, so the weaver ties it down once in between. */
const LONGEST_FLOAT = 11;

/** Letters float over the ground, as on a woven label; only long strokes are tied down. */
export function drawLettering(draft: Draft, lettering: Lettering, left: number, top: number, yarn: WeftYarn = "say") {
  for (let y = 0; y < lettering.height; y += 1) {
    let start = 0;
    while (start < lettering.width) {
      if (!lettering.bits[y * lettering.width + start]) {
        start += 1;
        continue;
      }
      let end = start;
      while (end < lettering.width && lettering.bits[y * lettering.width + end]) end += 1;
      for (let x = start; x < end; x += 1) {
        const tied = end - start > LONGEST_FLOAT && x > start + 2 && x < end - 3 && groundOnTop(left + x, top + y);
        setCell(draft, left + x, top + y, !tied, yarn);
      }
      start = end;
    }
  }
}

/**
 * The pattern weft runs behind the ground from edge to edge and shows at every `every`-th warp, so a
 * row keeps its colour outside its figure. `every` is a multiple of the eight ground shafts.
 */
export function drawWeft(draft: Draft, yarn: WeftYarn, top: number, rows: number, right: number, every: number) {
  for (let y = top; y < top + rows; y += 1) {
    for (let x = 0; x < right; x += 1) {
      if ((x * 3 + y) % every === 0) setCell(draft, x, y, true, yarn);
    }
  }
}

function noise(x: number, y: number) {
  const value = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return value - Math.floor(value);
}

/** Weaves one step into rows `top` to `top + rows` between two warps. */
export function drawStep(
  draft: Draft,
  step: Pick<DraftStep, "kind" | "weight" | "failed">,
  area: { left: number; right: number; top: number; rows: number },
) {
  const width = Math.max(2, Math.round((area.right - area.left) * Math.min(1, Math.max(0, step.weight))));
  for (let row = 0; row < area.rows; row += 1) {
    const y = area.top + row;
    for (let x = area.left; x < area.left + width; x += 1) {
      setCell(draft, x, y, figureOnTop(step.kind, x, y), step.kind);
      if (step.failed) {
        // A failed step is a torn weft: bare warps in the middle, frayed towards both ends.
        const fromEdge = Math.min(x - area.left, area.left + width - 1 - x) / Math.max(1, width / 2);
        if (noise(x, y * 0.5) < 0.25 + fromEdge * 1.1) {
          draft.cells[y * draft.warps + x] = WEFT_MISSING;
        }
      }
    }
  }
}

export type StepLayout = {
  /** First warp and width of every column. */
  columnLeft: (column: number) => number;
  columnRight: (column: number) => number;
};

/** Divides the warps between the columns; every column keeps one free warp to its right. */
export function layoutColumns(columns: number, left: number, right: number): StepLayout {
  const count = Math.max(1, columns);
  const width = right - left;
  const edge = (column: number) => left + Math.round((width * column) / count);
  return {
    columnLeft: edge,
    columnRight: (column) => {
      const end = edge(column + 1);
      return end - edge(column) > 3 ? end - 1 : end;
    },
  };
}
