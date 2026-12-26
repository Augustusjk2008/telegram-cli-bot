import { lookOf } from "../girls/cast";
import { MARKS, LIMITS, shareOf } from "../plan";
import { mix, toneColor, type Palette } from "../stage/palette";
import { ink, type Batch } from "./batch";
import { MONO, SANS } from "./brush";
import { Glide, Gliding, LYING, type Paper } from "./glide";
import type { Band, Gauge, Ground, Lead, Orders, Stem } from "./orders";
import type { Run, Runs, Voice } from "./runs";

/*
 * What is drawn round the girls: the lines of time, the lane of everybody with the mark of the last
 * answer, the ways up to the board, and how full the contexts are. As on every good drawing a line
 * is there because it says something; the ones that only help the eye are the faintest.
 */

const { round, max, min, floor, ceil, abs, PI, sin, cos } = Math;

/** Lines between those that have a name, in minutes. */
const BETWEEN = [2, 3, 4, 5, 6, 7, 8, 9, 20, 30, 40, 50, 120, 180, 240, 300, 720, 1080, 2880, 5760, 7200, 8640, 11520, 12960, 14400, 15840, 17280, 18720, 28800, 36000, 57600, 72000];

/** The one ground that everybody at work shares. */
const BOARD = "board";

/** The context grows with nearly every step, by a hair. Up to here its hand jumps there like the cursor it is, instead of keeping the whole page in motion. */
const HAIR = 0.025;
/** Which number of a gauge tells how full it is. */
const SHARE = 4;

/** Closer together than this two lines cannot both have a name, and closer than the other they are only grey. */
const NAMED = 13;
const CROWDED = 6;

/** The line of somebody who cannot go on is broken: so long is a dash with its gap, and so much of it the dash. */
const [DASH, DRAWN] = [12, 7];
/** How wide the tape is that nobody can overlook. */
const TAPE = 7;

/** Where the plan leaves so much room below the oldest line, the plates are far away, and everybody has her name at her feet as well. */
const ROOM = 40;
/** The size of a name at her feet, in pixels, and the least one. */
const [NAME, LEAST_NAME] = [12.5, 10];

type Lane = Stem;
/** Whatever belongs to somebody who is not looked for steps back. */
const dim = ({ faded }: { faded?: boolean }) => faded ? 0.28 : 1;

/** The line of this moment is the strongest one of the drawing. */
const nowInk = ({ light, fg, muted }: Palette) => light ? fg : mix(muted, fg, 0.4);

/** So many times as wide as two feet is the desk of a half figure. */
const DESK = 2.9;

export class Chart {
  private readonly bands = new Gliding<Band & { key: string }>(({ left, right, top, first, last, foot }) => [left, right, top, first, last, foot], [2, 3, 4, 5]);
  private readonly stems = new Gliding<Lane>(({ x, w, y }) => [x, w, y], [2]);
  /** The line of whoever is on the board goes up to there from the mark of her last answer. */
  private readonly rises = new Gliding<{ key: string; up: number }>(({ up }) => [up], [0]);
  /** Whoever has her name at her feet, too. */
  private readonly aloft = new Gliding<{ key: string }>(() => []);
  private readonly leads = new Gliding<Lead>(({ from, turn, to, under = 0 }) => [...from, ...turn, ...to, under], [1, 3, 5]);
  private readonly gauges = new Gliding<Gauge>(({ x, y, r = 0, w = 0, share }) => [x, y, r, w, max(0, share), share < 0 ? 0 : 1], [1]);
  private readonly board = new Gliding<Ground>(({ box }) => [box.x, box.y, box.w, box.h], [1]);
  private readonly grounds = new Gliding<Ground>(({ box }) => [box.x, box.y, box.w, box.h], [1]);
  /** Down to there reaches the paper of the board: to the line 现在, and in an opened agent to its own end. */
  private readonly edge = new Glide([0]);
  private readonly all = [this.bands, this.stems, this.rises, this.aloft, this.leads, this.gauges, this.board, this.grounds, this.edge];
  private dates: readonly string[] = [];
  /** While the board opens and closes, whatever comes or goes on it does so together with the line 现在. */
  paper = LYING;

  set({ bands, stems, leads, gauges, grounds, dates, lift }: Orders, time: number, still: boolean) {
    this.dates = dates;
    const paper = this.paper = still ? LYING : this.paperOf(bands, lift);
    this.bands.set(bands.map((band, i) => ({ ...band, key: String(i) })), time, still, lift);
    this.stems.set(stems, time, still, lift, paper);
    this.rises.set(stems.flatMap(({ key, up }) => up === undefined ? [] : [{ key, up }]), time, still, lift, paper);
    this.aloft.set(stems.filter(({ name, up, y, band }) => name && up === undefined && bands[band].foot - bands[band].last > ROOM), time, still);
    this.leads.set(leads, time, still, lift, paper);
    for (const { key, share } of gauges) {
      const at = this.gauges.items.get(key)?.at;
      if (at && share >= 0 && abs(share - at.goal[SHARE]) <= HAIR) at.put(SHARE, share);
    }
    this.gauges.set(gauges, time, still, lift, paper);
    this.board.set(grounds.filter(({ key }) => key === BOARD), time, still, lift);
    this.grounds.set(grounds.filter(({ key }) => key !== BOARD), time, still, lift, paper);
    const board = grounds.find(({ key }) => key === BOARD)?.box;
    const edge = bands[0]?.top ?? (board && board.y + board.h);
    if (edge !== undefined) this.edge.aim([edge + lift], time, still);
  }

  /** Every band takes along what hangs below its upper line, and the first one also what stands above it on the board. */
  private paperOf(bands: Orders["bands"], lift: number): Paper {
    const lines = bands.flatMap(({ top }, i) => {
      const entry = this.bands.items.get(String(i));
      return entry && !entry.leaves ? [{ last: entry.at.goal[2], now: entry.at.now[2], next: top + lift }] : [];
    });
    if (!lines.length) return LYING;
    const at = (y: number, of: "last" | "next") => lines.reduce((found, line) => line[of] <= y ? line : found);
    return {
      now: (y) => { const { now, next } = at(y, "next"); return y + now - next; },
      then: (y) => { const { last, next } = at(y, "last"); return y + next - last; },
    };
  }

  date(since: number, time: number) { for (const list of this.all) list.date(since, time); }
  move(time: number) {
    // Every one of them has to move, so none may be skipped.
    return this.all.map((list) => list.move(time)).includes(true);
  }
  get arrived() { return this.all.every(({ arrived }) => arrived); }

  // ------------------------------------------------------------------ behind the girls

  draw(batch: Batch, runs: Runs, palette: Palette, d: number, width: number) {
    const { fg, muted } = palette;
    const line = max(1, round(d * 0.75));
    for (const { item, at: { now: [x, y, w, , alpha] } } of this.board.items.values()) this.ground(batch, palette, item, x * d, y * d, w * d, max(0, this.edge.now[0] - y) * d, alpha, d);
    for (const { item, at: { now: [x, y, w, h, alpha] } } of this.grounds.items.values()) this.ground(batch, palette, item, x * d, y * d, w * d, h * d, alpha, d);

    const small = (color: string, weight = 400): Voice => ({ font: SANS, size: round(11 * d * 2) / 2, weight, color });
    for (const [, { item: band, at: { now: [left, right, top, first, last, foot, alpha] } }] of this.bands.items) {
      const [l, r] = [left * d, right * d];
      const y = (minutes: number) => (first + (last - first) * shareOf(minutes)) * d;
      const names = left > 30;
      // The margins with the scale lie on the picture of the theme like a ruler, but without an edge of their own.
      if (names) {
        const soft = 5 * d;
        batch.fill(0, top * d, l - 4 * soft, (foot - top) * d, ink(palette.bg, 0.55 * alpha));
        batch.fill(r + 4 * soft, top * d, width - r - 4 * soft, (foot - top) * d, ink(palette.bg, 0.55 * alpha));
        for (let i = 0; i < 8; i += 1) for (const from of [l + (i - 4) * soft, r + (3 - i) * soft]) batch.fill(from, top * d, soft, (foot - top) * d, ink(palette.bg, 0.55 * (1 - (i + 0.5) / 8) * alpha));
      }
      // Where the lines lie close together only some of them have a name: first of all the two limits.
      const named: number[] = LIMITS.map(y);
      for (const [i, [minutes, name]] of MARKS.entries()) {
        const strong = LIMITS.includes(minutes);
        const at = y(minutes);
        // On a phone there is no room for their names, and a line without one says nothing. Where the scale is short only the two limits are left.
        if (!names || (!strong && (last - first) / MARKS.length < CROWDED)) continue;
        batch.line(l, at, r, at, ink(fg, (strong ? 0.42 : 0.15) * alpha), line);
        batch.line(l - 9 * d, at, l, at, ink(fg, 0.7 * alpha), line);
        if (!strong && named.some((other) => Math.abs(other - at) < NAMED * d)) continue;
        named.push(at);
        const label = runs.of(name, small(strong ? fg : muted, strong ? 600 : 400));
        batch.run(label, round(l - 13 * d - label.w), round(at - label.h * 0.52), alpha);
        const date = this.dates[i + 1];
        if (date) batch.run(runs.of(date, { font: MONO, size: round(10.5 * d * 2) / 2, color: muted }), round(r + 7 * d), round(at - 7.5 * d), alpha);
      }
      if (names) {
        batch.line(l, first * d, l, last * d, ink(fg, 0.7 * alpha), line);
        if ((last - first) / MARKS.length > NAMED) for (const minutes of BETWEEN) { const at = y(minutes); batch.line(l - 5 * d, at, l, at, ink(fg, 0.4 * alpha), line); }
      }
      // 现在: where the head of the page or the board ends and the past begins.
      const from = top * d;
      batch.fill(0, round(from) - round(d), width, max(2, round(1.5 * d)), ink(nowInk(palette), alpha));
      batch.line(0, foot * d, width, foot * d, ink(fg, 0.5 * alpha), line);
    }

    for (const { item, at: { now: [x, w, y, alpha] } } of this.stems.items.values()) {
      const entry = this.bands.items.get(String(item.band));
      const [up, seen] = this.rises.items.get(item.key)?.at.now ?? [y, 0];
      if (entry) this.lane(batch, palette, item, entry.at.now, [x, w, y, up], alpha * dim(item), seen, d);
    }
    for (const { item, at: { now: [x0, y0, x1, y1, x2, y2, under, alpha] } } of this.leads.items.values()) {
      const color = ink(toneColor(palette, item.tone), alpha * dim(item));
      const wide = max(2, round(2 * d)), half = floor(wide / 2);
      const [from, turn, to, low, high, end, sole] = [x0, x1, x2, y0, y1, y2, under * (item.girl && lookOf(item.girl).half ? DESK : 1)].map((value) => round(value * d));
      const broken = item.tone === "plea";
      const across = (a: number, b: number, at: number) => {
        // Where it runs on the line 现在 it is the thicker one.
        const more = abs(at - round(this.edge.now[0] * d)) <= 2 * d ? round(d) : 0;
        if (broken) batch.line(min(a, b), at + wide / 2, max(a, b), at + wide / 2, color, wide + more, DASH * d, DRAWN * d);
        else batch.fill(min(a, b) - half, at - ceil(more / 2), Math.abs(b - a) + wide, wide + more, color);
      };
      const up = (at: number, bottom: number, top: number) => {
        if (broken) batch.line(at, top, at, bottom, color, wide, DASH * d, DRAWN * d);
        else batch.fill(at - half, top, wide, max(0, bottom - top), color);
      };
      // Whoever works stands on its end with both feet. If the way comes in level with them, both are one line.
      const straight = turn === to, start = straight ? from : turn;
      const level = sole > 0 && (straight ? low : high) === end;
      if (!straight || !level) across(from, turn, low);
      up(turn, low, high);
      if (!straight && !level) across(turn, to, high);
      up(to, high, end);
      if (sole) across(level ? min(start, to - sole) : to - sole, level ? max(start, to + sole) : to + sole, end);
    }
    for (const { item, at: { now: [x, y, r, w, share, known, alpha] } } of this.gauges.items.values()) {
      if (item.r) this.dial(batch, runs, palette, item, x * d, y * d, r * d, share, alpha * dim(item), known, d);
      else this.ruler(batch, palette, x * d, y * d, w * d, share, alpha * dim(item), d);
    }
  }

  /** The board: paper with a fine grid that ends in the line of this moment. Or a part of it, taped off. */
  private ground(batch: Batch, palette: Palette, { tone, chosen }: Ground, x: number, y: number, w: number, h: number, alpha: number, d: number) {
    if (tone && chosen) { batch.fill(x, y, w, h, ink(tone === "plea" ? palette.alarm : toneColor(palette, tone), (palette.light ? tone === "plea" ? 0.24 : 0.13 : 0.2) * alpha)); return; }
    if (tone) {
      // The grid would flicker between the slanted lines. Words stand on them, so they are fainter than in the lane.
      batch.fill(x, y, w, h - round(d), ink(palette.bg, alpha));
      this.barred(batch, palette, x, y, w, h, alpha * 0.6, d);
      this.tape(batch, palette, x, y, w, alpha, d);
      this.tape(batch, palette, x, y + h - round(TAPE * d) - round(d), w, alpha, d);
      return;
    }
    const step = 24 * d;
    const faint = ink(palette.fg, (palette.light ? 0.055 : 0.05) * alpha);
    for (let at = x; at <= x + w; at += step) batch.fill(round(at), y, 1, h, faint);
    for (let at = y + h; at > y; at -= step) batch.fill(x, round(at), w, 1, faint);
    batch.fill(x, round(y + h) - round(d), w, max(2, round(1.5 * d)), ink(nowInk(palette), alpha));
  }

  /** Nothing goes on here before somebody has answered: hatched, as a drawing marks what is closed, and with tape at its edges. */
  private barred(batch: Batch, { alarm, light }: Palette, x: number, y: number, w: number, h: number, alpha: number, d: number) {
    batch.fill(x, y, w, h, ink(alarm, (light ? 0.13 : 0.08) * alpha));
    batch.hatch(x, y, w, h, ink(alarm, (light ? 0.34 : 0.24) * alpha), 9 * d, 2.4 * d);
  }
  private tape(batch: Batch, { alarm, alarmText }: Palette, x: number, y: number, w: number, alpha: number, d: number) {
    batch.fill(x, round(y), w, round(TAPE * d), ink(alarm, alpha));
    batch.hatch(x, round(y), w, round(TAPE * d), ink(alarmText, alpha), 11 * d, 5.5 * d);
  }

  private lane(batch: Batch, palette: Palette, { tone, lit, girl, unit = 1 }: Lane, [, , top, , , foot]: readonly number[], [x, w, y, up]: readonly number[], alpha: number, seen: number, d: number) {
    const color = toneColor(palette, tone);
    const active = tone === "work" || tone === "plea" || tone === "answer" || tone === "failed";
    const [left, right] = [round((x - w / 2) * d), round((x + w / 2) * d)];
    batch.fill(left, top * d, 1, (foot - top) * d, ink(palette.fg, 0.08 * alpha));
    batch.fill(right, top * d, 1, (foot - top) * d, ink(palette.fg, 0.08 * alpha));
    const plea = tone === "plea";
    if (plea) {
      this.barred(batch, palette, left + 1, top * d, right - left - 1, (foot - top) * d, alpha, d);
      this.tape(batch, palette, left + 1, foot * d - round(TAPE * d), right - left - 1, alpha, d);
    }
    if ((active && !plea) || lit) batch.fill(left + 1, top * d, right - left - 1, (foot - top) * d, ink(active && !plea ? color : palette.fg, ((active && !plea ? 0.09 : 0) + (lit ? 0.05 : 0)) * alpha));
    const middle = round(x * d);
    const wide = active ? max(2, round(2 * d)) : max(1, round(d));
    const strong = active ? 1 : tone === "rest" ? 0.55 : 0.4;
    if (tone === "away") batch.line(middle, y * d, middle, foot * d, ink(color, strong * alpha), 1, 5 * d, 2.5 * d);
    else for (const [from, to, here] of [[up, y, seen], [y, foot, 1]]) {
      if (plea) batch.line(middle, from * d, middle, to * d, ink(color, alpha * here), wide, DASH * d, DRAWN * d);
      else batch.fill(middle - floor(wide / 2), from * d, wide, max(0, to - from) * d, ink(color, strong * alpha * here));
    }
    // The floor she stands on, or stood on, with the mark of her last answer. Whoever has never answered stands on her plate.
    if (y > foot - 1) return;
    const half = round((girl && lookOf(girl).half ? min(w / 2 - 1, 44 * unit) : min(w * 0.3, 24)) * d);
    const floorAt = round(y * d);
    if (tone === "away") batch.line(middle - half, floorAt, middle + half, floorAt, ink(color, 0.9 * alpha), max(1, round(d)), 5 * d, 3 * d);
    else batch.fill(middle - half, floorAt, half * 2, active ? max(2, round(2 * d)) : max(1, round(1.3 * d)), ink(color, (active ? 1 : 0.75) * alpha));
    const r = 3.4 * d;
    const paper = ink(palette.bg, alpha);
    if (active) { batch.oval(middle, floorAt + d, r * 1.25, r * 1.25, paper); batch.oval(middle, floorAt + d, r * 1.25, r * 1.25, ink(color, alpha), 1.6 * d); }
    else if (tone === "rest") batch.fill(middle - r, floorAt + d * 0.6 - r, r * 2, r * 2, ink(color, 0.85 * alpha));
    else { batch.oval(middle, floorAt + d * 0.6, r, r, paper); batch.oval(middle, floorAt + d * 0.6, r, r, ink(color, alpha), 1.3 * d); }
  }

  // ------------------------------------------------------------------ in front of them

  /** What the first line is called, the time since every last answer, where a neighbour cannot cover it, and a card where one has been put down that nobody has read. */
  notes(batch: Batch, runs: Runs, palette: Palette, d: number) {
    const { bg, fg, muted, accent } = palette;
    const [, first] = this.bands.items.entries().next().value ?? [];
    if (first && first.at.now[0] > 30) {
      // Ways up to the board lead past it, between this and the bays.
      const { at: { now: [left, right, top, , , , alpha] } } = first;
      const y = round((top + 5) * d);
      const name = (text: string, voice: Voice, x: (w: number) => number) => {
        const run = runs.of(text, voice);
        batch.fill(x(run.w) - 3 * d, y, run.w + 6 * d, run.h, ink(bg, 0.86 * alpha), 2 * d);
        batch.run(run, x(run.w), y, alpha);
      };
      name("现在", { font: SANS, size: round(11 * d * 2) / 2, weight: 700, color: accent }, (w) => round((left - 18) * d - w));
      if (this.dates[0]) name(this.dates[0], { font: MONO, size: round(11 * d * 2) / 2, weight: 700, color: accent }, () => round((right + 7) * d));
    }
    for (const { item, at: { now: [x, w, y, alpha] } } of this.stems.items.values()) {
      if (!item.label) continue;
      // It is about the last answer, and only one that nobody has read is the news here: whoever works or waits says so elsewhere.
      const news = item.tone === "answer" ? palette.green : item.tone === "failed" ? palette.red : "";
      const run = runs.of(item.label, { font: SANS, size: round(11.5 * d * 2) / 2, weight: news ? 700 : 500, color: news || (item.tone === "rest" ? fg : muted) });
      const strong = alpha * dim(item);
      let top = round((y + 6) * d);
      const small = (color: string): Voice => ({ font: SANS, size: round(10.5 * d * 2) / 2, weight: 400, color });
      const patch = (wide: number, high: number, seen: number) => batch.fill(round(x * d - wide / 2) - 3 * d, top + d, wide + 6 * d, high - 2 * d, ink(bg, 0.94 * seen), 2 * d);
      const say = (words: Run, seen: number) => batch.run(words, round(x * d - words.w / 2), top, seen);
      const [aloft] = this.aloft.items.get(item.key)?.at.now ?? [0];
      if (item.name && aloft > 0) {
        const voice = (size: number): Voice => ({ font: SANS, size: round(size * d * 2) / 2, weight: 600, color: item.tone === "rest" || news ? fg : muted });
        // Smaller where the lane is narrow, for a cut name is hardly one.
        const fits = min(1, (w - 2) * d / runs.of(item.name, voice(NAME)).w);
        const own = voice(max(LEAST_NAME, NAME * fits));
        const name = runs.of(runs.clip(item.name, own, w * d), own);
        patch(name.w, name.h, strong * aloft);
        say(name, strong * aloft);
        top += round((name.h - 3 * d) * aloft);
      }
      // In the lane of somebody at work stands nobody, and a time alone would look as if it were about the work. The card of a new answer says so itself.
      if (item.up !== undefined && !item.news) {
        const about = runs.of(item.about, small(muted));
        const both = about.h - round(2 * d);
        // Where her plate begins right below the mark they stand above it.
        const foot = this.bands.items.get(String(item.band))?.at.now[5] ?? Infinity;
        if (foot * d < top + both + run.h) top = round((y - 7) * d) - both - run.h;
        patch(max(about.w, run.w), both + run.h, strong);
        say(about, strong);
        top += both;
      } else patch(run.w, run.h, strong);
      say(run, strong);
      if (item.news) this.card(batch, runs, palette, round(x * d), round(y * d), strong, d);
    }
  }

  /** It stands on the mark of the answer, on a short stem. */
  private card(batch: Batch, runs: Runs, { bg, green }: Palette, x: number, y: number, alpha: number, d: number) {
    const run = runs.of("新回复", { font: SANS, size: round(11.5 * d * 2) / 2, weight: 600, color: bg });
    // The stem covers the line that goes up to the board, and ends where the mark begins.
    const [w, h, up, wide] = [run.w + round(8 * d), run.h + round(2 * d), round(8 * d), max(2, round(2 * d)) + 2];
    const [left, top] = [x - (w >> 1), y - up - h];
    batch.fill(x - (wide >> 1), y - up, wide, up - round(3 * d), ink(green, alpha));
    batch.fill(left, top, w, h, ink(green, alpha));
    batch.run(run, left + round(4 * d), top + round(d), alpha);
  }

  // ------------------------------------------------------------------ how full the context is

  /** Three quarters of a ring; in the gap below she stands. */
  private dial(batch: Batch, runs: Runs, palette: Palette, { tone }: Gauge, x: number, y: number, r: number, share: number, whole: number, known: number, d: number) {
    const { fg, muted, cursor } = palette;
    const color = toneColor(palette, tone);
    const [from, sweep] = [-0.75 * PI, 1.5 * PI];
    const angle = (part: number) => from + sweep * part;
    batch.oval(x, y, r * 0.86, r * 0.86, ink(color, 0.055 * whole));
    batch.arc(x, y, r * 0.86, angle(0), angle(1), ink(fg, 0.28 * whole), max(1, d * 0.75));
    // As long as nobody knows how full it is there is no scale.
    const alpha = whole * known;
    if (!alpha) return;
    for (const [dx, dy] of [[1, 0], [0, 1]]) batch.line(x - dx * r * 1.12, y - dy * r * 0.98, x + dx * r * 1.12, y + dy * r * 0.8, ink(fg, 0.16 * alpha), 1, 14 * d, 10 * d);
    batch.arc(x, y, r, angle(0), angle(1), ink(fg, 0.2 * alpha), 3 * d);
    for (let i = 0; i <= 50; i += 1) {
      const a = angle(i / 50);
      const ten = i % 5 === 0;
      const [inner, outer] = [r * (ten ? 0.895 : 0.93), r * 0.965];
      const past = i / 50 <= share;
      batch.line(x + sin(a) * inner, y - cos(a) * inner, x + sin(a) * outer, y - cos(a) * outer, ink(past ? color : fg, (past ? 0.95 : 0.42) * alpha), ten ? 1.8 * d : d);
      if (i % 10) continue;
      const label = runs.of(String(i * 2), { font: MONO, size: round(11 * d * 2) / 2, color: muted });
      // Outside of the ring, because inside are her hair and what floats over her head. The first and the last stand below its ends.
      const [at, down] = i % 50 ? [r + 14 * d, 0] : [r * 0.95, 11 * d];
      batch.run(label, round(x + sin(a) * at - label.w / 2), round(y - cos(a) * at - label.h / 2 + down), alpha);
    }
    batch.arc(x, y, r, angle(0), angle(share), ink(color, alpha), 4 * d);
    // The hand of the dial is the cursor: here it is now.
    const [a, inner, outer] = [angle(share), r - 9 * d, r + 6 * d];
    batch.line(x + sin(a) * inner, y - cos(a) * inner, x + sin(a) * outer, y - cos(a) * outer, ink(cursor, alpha), 6 * d);
  }

  private ruler(batch: Batch, { fg, cursor }: Palette, x: number, y: number, w: number, share: number, alpha: number, d: number) {
    const thin = max(1, round(d * 0.75));
    batch.fill(x, round(y), w, thin, ink(fg, 0.35 * alpha));
    for (let i = 0; i <= 20; i += 1) {
      const high = (i % 10 === 0 ? 6 : i % 2 === 0 ? 4 : 2.5) * d;
      batch.fill(round(x + (w - thin) * i / 20), round(y) - high, thin, high, ink(fg, 0.45 * alpha));
    }
    // In ink, for right above it stands in the colour of the state what she does, and it would look like the progress of that.
    batch.fill(x, round(y - 1.5 * d), w * share, round(3 * d), ink(fg, 0.8 * alpha));
    batch.fill(round(x + w * share - 1.5 * d), round(y - 5 * d), round(3 * d), round(8 * d), ink(cursor, alpha));
  }
}
