import { TALL, type Frame } from "./stage/RoomCanvas";

/*
 * The wall of panes, as a terminal tiles them: everybody has the same size, the largest at which all
 * of them fit, and rows and columns with work in them take room from the others. Which place somebody
 * has never depends on who works.
 */

/** Units a pane needs across: whoever works has windows beside her. */
const WORKING = 178;
const RESTING = 98;
/** Wider pictures look empty, and so do wider panes; without enough agents the wall stays narrower than the window. */
export const MOST_WIDTH = 420;
const [WIDEST_WORKING, WIDEST_RESTING] = [320, 180];
/** Units a pane needs in height as long as nobody jumps or holds up a sign. */
const LOW = 104;
/** The two lines of a pane with its border, and the space between panes, in CSS pixels. */
const LINES = 48;
const GAP = 8;
/** CSS pixels to a unit. A smaller wall could not be read and scrolls instead; a larger one shows how the girls are painted. */
const [LEAST, MOST] = [1.05, 2.6];
/** So many columns and rows can fill with work before everything has to become smaller. */
const RESERVED = 3;
/** Windows narrower than this have two columns, or three for so many agents, and whoever works takes all of them. */
const PHONE = 620;
const MANY = 8;

export type Wall = {
  across: number;
  frame: Omit<Frame, "dpr">;
  /** CSS pixels. */
  most: number;
  columns: string;
  rows: string;
  /** Height of the stage in CSS pixels, where the rows do not give it. */
  stage: { busy: number; idle: number } | null;
};

const { max, min, ceil, floor } = Math;

export function layOut({ width, height, count, busy }: { width: number; height: number; count: number; busy: readonly number[] }): Wall {
  if (width < PHONE) {
    const across = count > MANY ? 3 : 2;
    const unit = (width - GAP * (across - 1)) / across / RESTING;
    return { across, most: width, frame: { width: floor(width / unit), unit }, columns: `repeat(${across}, minmax(0, 1fr))`, rows: "", stage: { busy: TALL * unit, idle: LOW * unit } };
  }
  const fit = (across: number, wide: number, high: number) => {
    const rows = ceil(count / across);
    return [
      (width - GAP * (across - 1)) / (WORKING * wide + RESTING * (across - wide)),
      (height - GAP * (rows - 1) - LINES * rows) / (TALL * high + LOW * (rows - high)),
    ];
  };
  let across = 1;
  let best = [0, 0];
  for (let next = 1; next <= count; next += 1) {
    const [wide, high] = fit(next, min(RESERVED, next), min(RESERVED, ceil(count / next)));
    const unit = min(MOST, wide, max(LEAST, high));
    if (unit > best[0] + 1e-6 || (unit > best[0] - 1e-6 && high > best[1] && best[1] < LEAST)) {
      best = [unit, high];
      across = next;
    }
  }
  const down = ceil(count / across);
  const columns = new Set(busy.map((place) => place % across));
  const rows = new Set(busy.map((place) => floor(place / across)));
  const wide = max(min(RESERVED, across), columns.size);
  const [byWidth, byHeight] = fit(across, wide, max(min(RESERVED, down), rows.size));
  const unit = min(MOST, byWidth, max(LEAST, byHeight));
  // The narrowest a column with work can become is how wide a picture may be.
  const narrowest = (width - GAP * (across - 1)) * WORKING / (WORKING * wide + RESTING * (across - wide));
  const heights = Array.from({ length: down }, (_, at) => (rows.has(at) ? TALL : LOW) * unit + LINES);
  const spare = max(0, height - GAP * (down - 1) - heights.reduce((sum, value) => sum + value, 0));
  const more = min(spare / down, LOW * unit * 0.2);
  return {
    across,
    most: floor((WIDEST_WORKING * columns.size + WIDEST_RESTING * (across - columns.size)) * unit + GAP * (across - 1)),
    frame: { width: max(WORKING, min(MOST_WIDTH, floor(narrowest / unit))), unit },
    columns: Array.from({ length: across }, (_, at) => columns.has(at) ? `minmax(${(WORKING * unit).toFixed(1)}px, ${WORKING}fr)` : `minmax(0px, ${RESTING}fr)`).join(" "),
    rows: heights.map((value) => `${(value + more).toFixed(1)}px`).join(" "),
    stage: null,
  };
}
