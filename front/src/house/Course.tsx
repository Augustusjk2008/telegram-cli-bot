import { memo, useMemo, type CSSProperties, type MouseEvent } from "react";
import { STEP_NAMES, type StepKind, type WorkStep } from "../chat/workSteps";
import { kindOf } from "./activity";
import { two } from "./clock";
import { clockTime, fromHost } from "./time";

const SECOND = 1000, MINUTE = 60 * SECOND, HOUR = 60 * MINUTE;

export const KINDS: readonly StepKind[] = ["read", "run", "edit", "web", "team"];
export type StepCounts = Partial<Record<StepKind, number>>;

/** When a turn began and when its answer was complete, by the clock of the host; NaN if nobody knows it. */
export type Bounds = { began: number; ended: number };
export const UNKNOWN: Bounds = { began: NaN, ended: NaN };

/** When each step began and ended, and the time in which all of them lie: from the question to the answer, or up to `now` while the turn is running. */
export function courseOf(steps: readonly WorkStep[], { began, ended }: Bounds, now = NaN) {
  let [first, last, longest] = [Infinity, -Infinity, 0];
  const spans = steps.map((step) => {
    const start = Date.parse(step.call.createdAt ?? "");
    const runs = step.running && now > 0;
    const end = runs ? Math.max(now, start) : Date.parse(step.result?.createdAt ?? "");
    for (const at of [start, end]) if (Number.isFinite(at)) [first, last] = [Math.min(first, at), Math.max(last, at)];
    if (end - start > longest) longest = end - start;
    return { start, runs, end };
  });
  // Nothing but the turn itself is known of one that needed no tools.
  if (!steps.length) [first, last] = [began, ended];
  // Where the steps do not lie between the two, the turn is told by another clock. How long it took is known in full seconds.
  const inside = began <= first && ended >= last - 2 * SECOND;
  // Some hosts write all steps down at one moment. Then there is no axis and no clock time. A few quick ones have taken some time all the same.
  const axis = last - first >= SECOND || (inside && longest >= 20);
  if (inside) [first, last] = [began, Math.max(last, ended)];
  return { spans, axis, from: first, span: last - first };
}

type Place = { index: number; kind: StepKind; bad: boolean; from: number; to: number };

/** Where each step lies, from 0 at the question to 1 at the answer, and those that began first come first. Without an axis they stand in their order, and what she said is none of them. */
function placesOf(steps: readonly WorkStep[], { spans, axis, from, span }: ReturnType<typeof courseOf>) {
  const places: Place[] = [];
  steps.forEach((step, index) => {
    const kind = kindOf(step), { start, end } = spans[index];
    if (!KINDS.includes(kind) || (axis && !Number.isFinite(start))) return;
    places.push({ index, kind, bad: Boolean(step.failed), from: (start - from) / span, to: (Math.max(start, end || 0) - from) / span });
  });
  if (axis) return places.sort((a, b) => a.from - b.from);
  return places.map((place, i) => { const at = (i + 0.5) / places.length; return { ...place, from: at, to: at }; });
}

/** The least width of a mark. */
const MARK = 3;
type Mark = { x: number; w: number; bad: boolean };

/** The marks of one kind on `w` pixels. Where they would touch they are one, so a long turn has no more of them than a short one; those that failed stay their own. */
function marksOf(places: readonly Place[], kind: StepKind, w: number) {
  const marks: Mark[] = [], lasts: Partial<Record<string, Mark>> = {};
  for (const { kind: own, bad, from, to } of places) {
    if (own !== kind) continue;
    const x = from * (w - MARK), right = Math.max(x + MARK, to * w), last = lasts[`${bad}`];
    if (last && x < last.x + last.w + 1) last.w = Math.max(last.w, right - last.x);
    else marks.push(lasts[`${bad}`] = { x, w: right - x, bad });
  }
  return marks;
}

const RASTER = [1, 2, 5, 10, 15, 30].flatMap((n) => [n * SECOND, n * MINUTE]).concat([1, 2, 3, 6, 12, 24, 48, 168].map((n) => n * HOUR)).sort((a, b) => a - b);

/** The full minutes, or whatever fits, between the two ends of `w` pixels: where they are, and what stands there if the ends leave room for it. All times are written alike: a long turn needs no seconds. */
function scaleOf(from: number, span: number, w: number) {
  const brief = span >= HOUR;
  const write = (at: number) => { const time = new Date(at); return brief ? `${two(time.getHours())}:${two(time.getMinutes())}` : clockTime(at); };
  const ends = [write(from), write(from + span)];
  /** Room for a time with some air, and for what stands at both ends. */
  const wide = brief ? 48 : 68;
  const every = RASTER.find((step) => step / span * w >= wide && !(brief && step < MINUTE)) ?? Infinity;
  const zone = new Date(from).getTimezoneOffset() * MINUTE;
  const ticks: { x: number; text: string }[] = [];
  for (let at = Math.ceil((from - zone) / every) * every + zone; at < from + span; at += every) {
    const x = (at - from) / span * w, text = write(at);
    // Right beside an end it would look like a line drawn twice.
    if (x < 8 || x > w - 8) continue;
    ticks.push({ x, text: x >= wide * 1.5 - 8 && x <= w - wide * 1.5 + 8 && !ends.includes(text) ? text : "" });
  }
  return { ends, ticks };
}

/**
 * The course of a turn as an instrument writes it down: a channel for every kind of step, and on it a
 * mark for each of them, from the question to the answer. Without times the steps stand in their order.
 */
export const Course = memo(function Course({ turnId, steps, counts, bounds: { began, ended }, w: whole, onPick }: {
  turnId: string;
  steps: readonly WorkStep[];
  counts: StepCounts;
  bounds: Bounds;
  /** Its whole width. */
  w: number;
  onPick: (index: number) => void;
}) {
  /** The names of the channels, and how many steps each has. */
  const lead = 48 + Math.ceil(7.3 * Math.max(2, ...KINDS.map((kind) => String(counts[kind] ?? "").length)));
  const w = whole - lead;
  const course = useMemo(() => courseOf(steps, { began, ended }), [began, ended, steps]);
  const places = useMemo(() => placesOf(steps, course), [course, steps]);
  const channels = useMemo(() => KINDS.map((kind) => marksOf(places, kind, w)), [places, w]);
  const { axis, from, span } = course;
  const { ends, ticks } = useMemo(
    () => axis ? scaleOf(fromHost(from), span, w) : { ends: places.length > 1 ? ["第 1 步", `第 ${places.length} 步`] : [], ticks: [] },
    [axis, from, places, span, w],
  );
  /** The step of a channel that is nearest to where it was pressed. */
  const pick = (event: MouseEvent<HTMLElement>, kind: StepKind) => {
    const { left, width } = event.currentTarget.getBoundingClientRect(), at = (event.clientX - left) / width;
    let [best, least] = [-1, Infinity];
    for (const place of places) {
      const apart = Math.max(place.from - at, at - place.to, 0);
      if (place.kind === kind && apart < least) [best, least] = [place.index, apart];
    }
    if (best >= 0) onPick(best);
  };
  /** In shares of the paper and of its letters, for whoever enlarges only the words. */
  const share = (x: number) => `${+(x / w * 100).toFixed(3)}%`;
  return (
    <div className="house-course" style={{ "--lead": `${lead / 12}em` } as CSSProperties}>
      <p aria-hidden="true">
        {ends.map((text, i) => <time key={i}>{text}</time>)}
        {ticks.map(({ x, text }) => text ? <time key={x} style={{ left: share(x) }}>{text}</time> : null)}
      </p>
      <ul>
        {KINDS.map((kind, i) => (
          <li key={kind} data-kind={kind} aria-hidden={!counts[kind] || undefined}>
            <span><i className="house-kind" />{STEP_NAMES[kind]}</span>
            <b>{counts[kind]}</b>
            <div key={`${turnId} ${steps.length > 0}`} aria-hidden="true" onClick={counts[kind] ? (event) => pick(event, kind) : undefined}>
              {channels[i].map(({ x, w: wide, bad }) => <i key={`${x} ${bad}`} data-bad={bad || undefined} style={{ left: share(x), width: share(wide) }} />)}
            </div>
          </li>
        ))}
      </ul>
      <div aria-hidden="true">{ticks.map(({ x }) => <i key={x} style={{ left: share(x) }} />)}</div>
    </div>
  );
});
