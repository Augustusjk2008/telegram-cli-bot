import { CURVE, GLIDE } from "./orders";

/*
 * Numbers on their way from one value to another. All that change at the same moment arrive at the
 * same moment, on the curve that the stylesheet uses for the words of the page, whatever else
 * changes in between.
 */

const [X1, Y1, X2, Y2] = CURVE;
const along = (a: number, b: number, t: number) => 3 * a * t * (1 - t) ** 2 + 3 * b * t * t * (1 - t) + t ** 3;

/** Most of what moves has set off together, and has come equally far. */
let [asked, told] = [0, 0];
/** The cubic Bézier curve of a stylesheet: how far something has come after a share of its time. */
export function curve(share: number) {
  if (share <= 0) return 0;
  if (share >= 1) return 1;
  if (share === asked) return told;
  let [low, high] = [0, 1];
  for (let i = 0; i < 18; i += 1) {
    const middle = (low + high) / 2;
    if (along(X1, X2, middle) < share) low = middle;
    else high = middle;
  }
  [asked, told] = [share, along(Y1, Y2, (low + high) / 2)];
  return told;
}

/** The start of a number that has arrived. */
const THERE = -Infinity;

export class Glide {
  readonly now: number[];
  private to: readonly number[];
  private readonly from: number[];
  private readonly since: number[];

  constructor(values: readonly number[]) {
    this.now = [...values];
    this.from = [...values];
    this.to = values;
    this.since = values.map(() => THERE);
  }

  /**
   * Sends it to new values; at once if nothing is to move. A number with another goal sets off from wherever it is.
   * All others go on as before, or somebody whose paint fades a little would fall behind her neighbours on the way.
   */
  aim(values: readonly number[], time: number, still: boolean) {
    for (let i = 0; i < values.length; i += 1) {
      if (still) this.now[i] = values[i];
      else if (values[i] === this.to[i]) continue;
      this.from[i] = this.now[i];
      this.since[i] = still ? THERE : time;
    }
    this.to = values;
  }

  /** Puts one of the numbers there at once. */
  put(i: number, value: number) {
    this.now[i] = value;
    this.since[i] = THERE;
    this.to = this.to.map((goal, k) => k === i ? value : goal);
  }

  /** What has set off since a moment did so at this one. */
  date(since: number, time: number) { this.since.forEach((start, i) => { if (start >= since) this.since[i] = time; }); }

  get arrived() { return this.since.every((start) => start === THERE); }
  get goal() { return this.to; }

  /** Moves it to where it is at this time, in milliseconds; tells whether anything has changed. */
  move(time: number) {
    let moved = false;
    for (let i = 0; i < this.now.length; i += 1) {
      if (this.since[i] === THERE) continue;
      const share = (time - this.since[i]) / GLIDE;
      if (share >= 1) this.since[i] = THERE;
      this.now[i] = share >= 1 ? this.to[i] : this.from[i] + (this.to[i] - this.from[i]) * curve(share);
      moved = true;
    }
    return moved;
  }
}

/** The paper itself may be on its way: `now` tells where something is that will be at a height, and `then` where something will be that was at one. */
export type Paper = { now: (y: number) => number; then: (y: number) => number };
export const LYING: Paper = { now: (y) => y, then: (y) => y };

/** Things with keys, each with its numbers: whoever is new appears, whoever has gone fades. Both move with the paper meanwhile. */
export class Gliding<T extends { key: string }> {
  readonly items = new Map<string, { item: T; at: Glide; leaves: boolean }>();

  /** `heights` are those of the numbers that count from the top of the page. */
  constructor(private readonly numbers: (item: T) => readonly number[], private readonly heights: readonly number[] = []) {}

  /** The page begins `lift` pixels below the top of the sheet. */
  set(list: readonly T[], time: number, still: boolean, lift = 0, paper = LYING) {
    const present = new Set(list.map(({ key }) => key));
    for (const [key, entry] of this.items) {
      if (present.has(key)) continue;
      entry.leaves = true;
      if (still) this.items.delete(key);
      else entry.at.aim([...this.moved(entry.at.goal, paper.then), 0], time, false);
    }
    for (const item of list) {
      const values = [...this.numbers(item), 1];
      for (const i of this.heights) values[i] += lift;
      const entry = this.items.get(item.key);
      if (entry) {
        entry.item = item;
        entry.leaves = false;
        entry.at.aim(values, time, still);
      } else {
        const at = new Glide([...this.moved(values, paper.now), 0]);
        at.aim(values, time, still);
        this.items.set(item.key, { item, at, leaves: false });
      }
    }
  }

  /** All numbers but the last one, which tells how much of it is seen. */
  private moved(values: readonly number[], to: (y: number) => number) {
    const moved = values.slice(0, -1);
    for (const i of this.heights) moved[i] = to(moved[i]);
    return moved;
  }

  date(since: number, time: number) { for (const { at } of this.items.values()) at.date(since, time); }

  /** Tells whether anything has moved. */
  move(time: number) {
    let moved = false;
    for (const [key, { at, leaves }] of this.items) {
      moved = at.move(time) || moved;
      if (leaves && at.arrived) this.items.delete(key);
    }
    return moved;
  }
  get arrived() { return [...this.items.values()].every(({ at }) => at.arrived); }
}
