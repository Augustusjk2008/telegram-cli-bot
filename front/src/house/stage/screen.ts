import { ink } from "../sheet/batch";
import { MONO, SANS, type Brush } from "../sheet/brush";
import type { Box, Tone } from "../sheet/orders";
import { LONGEST, type Piece, type Run, type Runs, type Voice } from "../sheet/runs";
import type { LineCount } from "../../chat/workSteps";
import { clock, lasted } from "../clock";
import { NOTHING, type Act, type Doing, type Earlier, type End } from "./act";
import { colored } from "./code";
import type { Spot } from "./caret";
import { barOf, cardOf, LIT, suit, toneColor, type Palette } from "./palette";
import type { Excerpt, LineKind } from "./text";

/*
 * The window beside her shows what the agent works on: the rows of an edit, a command with what it
 * wrote, the part of a file that is read. All of it is real; where nothing is known the window says
 * so by staying empty. As in every terminal the steps before have moved up and stand above it, as
 * long as there is room.
 */

/** Seconds for a row that is struck out, and at most for one that is written. */
const STRIKE = 0.12;
const WRITE = 0.5;
/** An edit is written within so many seconds, however long it is. */
const EDIT = 3;
const READ = 0.42;
/** Rows of a result that appear in a second. */
const FLOW = 40;
/** So many seconds of waiting need no clock. */
const WAITS = 3;
/** In a window that is hardly too low for three rows they stand closer together: so many times their size is what each of them needs. */
const CLOSE = 1.4;
/** Height of one row of marks, with the space below it. */
const MARKS = 18;
/** What stands behind a prompt: a command, or the words that are looked for. */
const ASKS: ReadonlySet<Row["kind"]> = new Set(["command", "sought"]);
/** Whoever comes after this many seconds of a command does not see it being typed. */
const TYPED = 3;

const VERBS: Record<Doing, string> = { think: "", read: "查看", run: "运行", edit: "修改", web: "联网", team: "协作", say: "", plea: "等待批准" };

type Row = {
  kind: LineKind | "branch" | "asked" | "sought";
  text: string;
  no?: number;
  /** A change has its number, in the order in which it is made. */
  change?: number;
  depth?: number;
};
/** Words that are only written when somebody asks for them: most rows of a long result, and most steps before, are never seen. */
type Words = () => Run;
/** The same row, to be written. */
type Set = { row: Row; run: Words; no: Words | null; sign: Words | null };
/** A row of a step before, and what stands at its end. */
type Old = { run: Words; note: Words | null; x: number };
const later = (write: Words): Words => { let run: Run | null = null; return () => run ??= write(); };
const EMPTY: Run = { u0: 0, v0: 0, u1: 0, v1: 0, w: 0, h: 0, base: 0, stops: () => [] };
/** Something is left out here. */
const GAP: Set = { row: { kind: "gap", text: "" }, run: () => EMPTY, no: null, sign: null };

const { abs, max, min, floor, round, ceil } = Math;

/** How many rows have come and how many have gone; nothing is said about none. */
const changed = ({ added, removed }: LineCount) => ([[`+${added}`, true], [`−${removed}`, false]] as [string, boolean][]).filter(([, more]) => (more ? added : removed) > 0);

/** The folders above a file, one below the other. */
function branch(path: string): Row[] {
  const parts = path.split(/[\\/]+/).filter(Boolean).slice(-5);
  return parts.map((part, depth) => ({ kind: "branch", text: depth < parts.length - 1 ? `${part}/` : part, depth }));
}

export class Screen {
  /** 0 is shut, 1 is open. */
  open = 0;
  goal = 0;
  /** It is open, or nearly so: everything in it has its place. */
  get ready() { return this.goal > 0 && this.open > 0.9; }
  act: Act | null = null;
  /** The key has been pressed; before that nothing is known of how it goes. */
  sent = false;
  /** The moment on the clock of this computer. What takes its time is counted by it, whether anybody looks or not. */
  now = 0;
  /** The work was over before the step was, or others came after it: nobody knows how it ended. */
  private cut = false;
  /** From when on the result appears. */
  private flows = Infinity;
  /** How many rows of the change have been made; a part of one is a row that is being written. */
  made = 0;
  changes = 0;
  private added = 0;
  /** She is writing. */
  writing = false;
  /** It has all been written; what becomes known of it later does not have to be. */
  private whole = false;
  /** 1 while it is about what she does now, less when it is only what was there last. */
  private fresh = 1;
  private since = 0;
  private text: Excerpt = NOTHING;
  private rows: Row[] = [];
  private written: Set[] | null = null;
  private earlier: readonly Earlier[] = [];
  private olds: Old[] = [];
  private setFor = "";
  /** Another number means that something else is written in it. */
  private version = 0;
  private box: Box = { x: 0, y: 0, w: 0, h: 0 };
  /** Its size at the end of its way: on the way nothing is written anew. */
  private aim = { w: 0, h: 0 };
  /** Where she stands, and pixels to her units. */
  private origin = { x: 0, y: 0, k: 1 };
  /** It is as high as what is in it, up to the place it has. */
  private tall = 0;
  private dpr = 1;
  private em = 13;
  private runs: Runs | null = null;
  private palette!: Palette;

  /** Gives it its place, in pixels of the screen, and what it is written with; `aim` is how large it is going to be. */
  place(box: Box, aim: { w: number; h: number }, origin: { x: number; y: number; k: number }, dpr: number, runs: Runs, palette: Palette) {
    this.box = box;
    this.aim = aim;
    this.origin = origin;
    this.dpr = dpr;
    this.runs = runs;
    this.palette = palette;
    const css = aim.w / dpr;
    this.em = css >= 520 ? 13.5 : css >= 330 ? 13 : css >= 240 ? 12 : 11;
    const usual = this.em * 1.58 * dpr;
    const { space } = this;
    this.pitch = space < 3 * usual && space >= 3 * CLOSE * this.em * dpr ? floor(space / 3) : round(usual);
  }

  private get size() { return round(this.em * this.dpr * 2) / 2; }
  /** From one row to the next. */
  private pitch = 20;
  private get head() { return round((this.em + 15) * this.dpr); }
  private get pad() { return round(10 * this.dpr); }
  /** Height that its rows have together. */
  private get space() { return this.aim.h - this.head - round(this.pad * 0.7) - round(4 * this.dpr) - 1; }
  private get fits() { return max(1, floor(this.space / this.pitch)); }

  // ------------------------------------------------------------------ what is in it

  /** Opens it for a step. */
  load(act: Act, text: Excerpt, earlier: readonly Earlier[], time: number) {
    const same = this.act?.step === act.step;
    this.act = act;
    this.goal = 1;
    this.fresh = 1;
    if (!same) {
      this.since = time;
      this.flows = Infinity;
      this.sent = act.running && this.lasts >= TYPED;
      this.made = 0;
      this.writing = this.whole = false;
    }
    this.know(act, text, earlier, time);
  }
  /** More has become known about the same step. */
  renew(act: Act, text: Excerpt, earlier: readonly Earlier[], time: number) {
    if (this.act?.step !== act.step) return;
    this.act = act;
    this.know(act, text, earlier, time);
  }
  private know(act: Act, text: Excerpt, earlier: readonly Earlier[], time: number) {
    // A step that is over without an end never comes here as the one that is shown. Should it ever, nothing is claimed about it.
    this.cut = Boolean(act.unsure) && !act.running;
    // What a command has written while it was running is there already, and does not come in once more at its end.
    const seen = this.sent && this.flows === Infinity ? this.rows.filter(({ kind }) => !ASKS.has(kind)).length : 0;
    this.fill(text, earlier);
    this.outcome(time - seen / FLOW);
  }
  /** What is still in it from the step before: nobody has to wait for it to be written once more. */
  leave(act: Act, text: Excerpt, earlier: readonly Earlier[], time: number) {
    if (this.act?.step === act.step) this.renew(act, text, earlier, time);
    else {
      this.load(act, text, earlier, time);
      this.sent = true;
      this.flows = -Infinity;
      this.rest();
    }
    // Somebody else may have been looked at in the meantime, and then it was shut.
    this.goal = 1;
  }
  /** Nothing has been in it since she was asked, not even the question. */
  get empty() { return !this.act || (this.act.step === "asked" && !this.rows.length); }
  /** The message that she has been given. */
  ask(asked: string, time: number) {
    this.act = { doing: "think", step: "asked", began: 0, took: 0, running: false, failed: false, subject: "", path: "", lines: null };
    this.goal = asked ? 1 : 0;
    this.writing = false;
    this.fresh = 1;
    this.since = time;
    this.text = NOTHING;
    this.rows = asked ? [{ kind: "asked", text: asked.replace(/\s+/g, " ") }] : [];
    this.earlier = [];
    this.written = null;
    this.version += 1;
  }

  /** The key is pressed. What has come of the command is not seen before that. */
  send(time: number) {
    this.sent = true;
    this.outcome(time);
  }
  private outcome(time: number) {
    if (this.act?.doing === "run" && !this.act.running && this.sent && this.flows === Infinity) this.flows = time;
  }
  /** Seconds since the step began. They go on with every full second of the clock, in the same moment as those in the words of the page. */
  get lasts() { const { act, now } = this; return act?.began ? max(0, (now - now % 1000 - act.began) / 1000) : 0; }

  private fill(text: Excerpt, earlier: readonly Earlier[]) {
    this.text = text;
    this.earlier = earlier;
    this.written = null;
    this.version += 1;
    const { act } = this;
    if (!act) return;
    const rows: Row[] = text.lines.map((line) => ({ ...line }));
    this.changes = this.added = 0;
    if (act.doing === "edit") {
      for (const row of rows) if (row.kind === "add" || row.kind === "del") {
        row.change = this.changes;
        this.changes += 1;
        if (row.kind === "add") this.added += 1;
      }
    } else if ((act.doing === "read" || act.doing === "web") && !rows.length) {
      // Before anything has come back, or if nothing has, what is asked for is all that is known.
      if (act.path) rows.push(...branch(act.path));
      else if (act.subject) rows.push({ kind: "sought", text: act.subject.replace(/\s+/g, " ") });
    }
    this.rows = rows;
    if (this.whole) this.made = this.changes;
  }

  /** Nothing new is happening in it: whatever was still being written stands there now. */
  rest() {
    this.fresh = 0;
    this.complete();
  }
  /** What was running in it is over, and so is its clock. `end` tells how it went; `null` if nobody knows. */
  halt(end: End | null) {
    const { act } = this;
    if (!act?.running) return;
    this.act = { ...act, running: false, failed: end?.failed ?? false, took: end?.took ?? 0 };
    this.cut = !end;
    if (this.sent) this.flows = -Infinity;
    this.version += 1;
  }
  /** The work is over. */
  stop() {
    this.halt(null);
    this.rest();
  }
  /** Everything stands in it at once. */
  complete(time = -Infinity) {
    this.writing = false;
    this.whole = true;
    this.made = this.changes;
    if (time === -Infinity) return;
    this.open = this.goal;
    this.send(time);
    if (this.flows < Infinity) this.flows = -Infinity;
    this.tall = this.needs(time);
  }
  shut() {
    this.rest();
    this.goal = 0;
  }

  update(dt: number, time: number) {
    this.open += (this.goal - this.open) * min(1, dt * 11);
    if (this.goal && this.open > 0.995) this.open = 1;
    if (this.goal) {
      const needs = this.needs(time);
      this.tall += (needs - this.tall) * (this.open < 0.1 ? 1 : min(1, dt * 12));
      if (abs(needs - this.tall) < 1) this.tall = needs;
    }
    if (!this.writing) return;
    let left = dt;
    while (left > 0 && this.made < this.changes) {
      const row = this.rows.find(({ change }) => change === floor(this.made + 1e-6));
      const long_ = row?.kind === "del" ? STRIKE : min(WRITE, EDIT / max(1, this.added));
      const step = min(left / long_, 1 - (this.made + 1e-6) % 1);
      this.made = min(this.changes, this.made + step);
      left -= max(0.001, step * long_);
    }
    if (this.made >= this.changes) { this.writing = false; this.whole = true; }
  }

  trace(out: number[], time: number) {
    const { act } = this;
    out.push(this.open * 60, this.made * 90, this.fresh * 9, this.version * 9, this.tall);
    if (act?.doing === "run") out.push(!this.sent ? 0 : act.running ? 45 : act.failed ? -90 : 90, min(this.rows.length, this.flown(time)) * 9);
    if (act?.doing === "read" && this.fresh) out.push(this.reading(time) * 9);
    if (this.counts) out.push(floor(this.lasts) * 9);
  }
  /** How many rows of a result have appeared. */
  private flown(time: number) { return floor(max(0, time - this.flows) * FLOW + 1e-6); }
  /** A clock is to be seen in it: how long a command has been running, or anything else of which nobody sees that it takes its time. */
  get counts() {
    const { act } = this;
    if (!act?.running || !act.began || !this.open) return false;
    return act.doing === "run" ? this.sent : this.fresh > 0 && act.doing !== "edit" && (this.awaits || this.lasts >= WAITS);
  }
  /** Sooner or later a clock is to be seen in it. */
  get timed() { const { act } = this; return Boolean(act?.running && act.began && act.doing !== "edit" && this.goal); }
  /** Nothing stands in it but what is asked for. */
  private get asks() { const { rows } = this; return rows.length > 0 && rows.every(({ kind }) => ASKS.has(kind)); }
  /** Somebody looks something up, and nothing has come of it yet: as for a command, the seconds are counted below it. */
  private get awaits() {
    const { act } = this;
    return Boolean(act?.running && (act.doing === "read" || act.doing === "web") && this.asks);
  }

  /** The row that she reads. */
  private reading(time: number) { return min(max(0, this.rows.length - 1), floor((time - this.since) / READ)); }

  // ------------------------------------------------------------------ where the cursor goes

  private spot(x: number, row: number, wide = 0.56): Spot {
    const { origin, box, size, pitch } = this;
    // While the window grows its rows are already those of the end, and the cursor waits in the lowest one that is there.
    const low = box.y + min(box.h, this.tall || box.h) - pitch - 4 * this.dpr;
    const y = min(box.y + this.head + this.pad * 0.7 + row * pitch, max(low, box.y + this.head));
    return { x: (min(x, box.x + box.w - size * wide - 2 * this.dpr) - origin.x) / origin.k, y: (y + pitch * 0.06 - origin.y) / origin.k, w: size * wide / origin.k, h: pitch * 0.88 / origin.k };
  }
  /** Where text begins in a row. */
  private get left() { return this.box.x + this.pad + this.gutter; }
  private gutter = 0;

  /** The end of what has been written so far. */
  get end(): Spot {
    const { made } = this;
    const change = min(this.changes - 1, floor(made));
    const shown = this.shown(0);
    const found = max(0, shown.findIndex(({ row }) => row.change === change));
    const set = shown[found];
    const at = found + this.above(shown.length);
    if (!set) return this.spot(this.left, at);
    const part = min(1, made - change);
    const run = set.run();
    if (set.row.kind === "del") return this.spot(this.left + run.w * part, at);
    const stops = run.stops();
    const letters = round(part * stops.length);
    return this.spot(this.left + (letters ? stops[letters - 1] : 0), at);
  }
  /** Behind a command or what is looked for, and later where a terminal would write on: below what the command has written, and behind the last row of everything else. */
  prompt(time: number): Spot {
    const { act, left, size } = this;
    const shown = this.shown(time);
    const above = this.above(shown.length);
    const behind = (at: number) => this.spot(left + (shown[at]?.run().w ?? 0) + size * 0.3, above + max(0, at));
    if (act?.doing === "edit" && this.changes) return this.end;
    if (act?.doing === "plea") {
      const question = this.question(above + shown.length);
      if (question) return this.spot(left - this.gutter + question.run.w + size * 0.3, question.row);
    }
    const asked = shown.filter(({ row }) => ASKS.has(row.kind)).length;
    if (act?.doing === "run" ? act.running || !this.sent : asked) return behind((asked || shown.length) - 1);
    const next = above + shown.length;
    // While the window grows not all of its rows are there, and if the output fills it to its last row there is none left for the cursor.
    const there = min(this.fits, floor((min(this.box.h, this.tall || this.box.h) - this.head - round(this.pad * 0.7) - round(4 * this.dpr)) / this.pitch));
    return act?.doing === "run" && next < there ? this.spot(left, next) : behind(min(shown.length, there - above) - 1);
  }
  /** What the user is asked, below the row `next`, and between which rows the cursor stands beside it; `null` if there is no room for it. */
  private question(next: number) {
    const { runs, palette, size, pitch, dpr, head, pad } = this;
    if (!runs) return null;
    const run = runs.of("允许吗？", { font: SANS, size: size * 1.3, weight: 700, color: palette.warn });
    const top = head + round(pad * 0.7) + next * pitch + round(pitch * 0.3);
    return top + run.h <= min(this.box.h, this.tall || this.box.h) - round(4 * dpr) ? { run, top, row: next + 0.3 + run.h / pitch / 2 - 0.5 } : null;
  }
  /** In front of the row that is read; where only its name is known, or what is looked for, behind that. */
  line(time: number): Spot {
    const shown = this.shown(time);
    const last = shown.at(-1);
    const above = this.above(shown.length);
    if (!last) return this.spot(this.left, above);
    if (last.row.kind === "branch" || ASKS.has(last.row.kind)) return this.spot(this.left + last.run().w + this.size * 0.3, above + shown.length - 1);
    const at = above + max(0, shown.findIndex(({ row }) => row === this.rows[this.reading(time)]));
    return this.spot(this.box.x + this.pad * 0.3, at, 0.3);
  }
  /** Its nearest edge, for whoever reaches for something in it. */
  get edge(): readonly [number, number] { const { origin, box } = this; return [(box.x + 4 * this.dpr - origin.x) / origin.k, (box.y + min(min(box.h, this.tall) * 0.45, this.head + 3 * this.pitch) - origin.y) / origin.k]; }
  /** Its upper right corner: the way out. */
  get corner(): readonly [number, number] { const { origin, box } = this; return [(box.x + box.w - origin.x) / origin.k, (box.y - origin.y) / origin.k]; }

  // ------------------------------------------------------------------ drawing

  /** Its rows for this size and in these colours. The cursor needs them as well, and it may ask first. */
  private get sets(): Set[] {
    const { runs, palette, aim, act, dpr } = this;
    if (!runs) return [];
    const key = `${runs.generation} ${round(aim.w)} ${this.fits} ${palette.bg}${palette.fg}${palette.accent}`;
    if (this.written && this.setFor === key) return this.written;
    this.setFor = key;
    // Every one of the rows of a file is lit once.
    const usual = act?.doing === "read" ? suit(palette, "read") : palette;
    const { fg, muted, accent, red, add, del } = usual;
    const voice: Voice = { font: MONO, size: this.size, color: fg };
    const numbers = this.rows.some(({ no }) => no !== undefined);
    const signs = this.rows.some(({ kind }) => kind === "add" || kind === "del");
    const digits = numbers ? max(...this.rows.map(({ no }) => String(no ?? "").length)) : 0;
    const letter = runs.measure("0", voice);
    this.gutter = ceil((numbers ? digits * letter + 12 * dpr : 0) + (signs ? letter + 9 * dpr : 0));
    const room = min(LONGEST, aim.w - 2 * this.pad - this.gutter);
    const sets: Set[] = [];
    const plus = later(() => runs.of("+", { ...voice, color: add, weight: 700 }));
    const minus = later(() => runs.of("−", { ...voice, color: del, weight: 700 }));
    // What has to be allowed says that it goes on, also where there is a single row for it.
    const goes = act?.doing === "plea" && this.fits < 4 && (this.rows.length > 1 || this.text.more);
    for (const row of this.rows) {
      if (row.kind === "gap") { sets.push({ ...GAP, row }); continue; }
      if (ASKS.has(row.kind)) {
        // One command has one prompt, however many rows it takes. Below them there is still room for its seconds.
        const own = { ...voice, weight: 600 };
        const most = min(4, max(1, this.fits - 2));
        for (const text of runs.wrap(goes ? `${row.text} …` : row.text, own, room - 2 * letter, most)) {
          const before = row.kind === "sought" ? "" : sets.length ? "  " : "$ ";
          sets.push({ row, run: later(() => runs.line([{ text: before, color: muted }, { text }], own)), no: null, sign: null });
        }
        continue;
      }
      if (row.kind === "asked" || row.kind === "prose") {
        const own = { ...voice, size: voice.size + dpr, font: SANS };
        for (const text of runs.wrap(row.text, own, room, this.fits)) sets.push({ row, run: later(() => runs.of(text, own)), no: null, sign: null });
        continue;
      }
      const pieces = (): Piece[] => row.kind === "output" || row.kind === "error" ? [{ text: row.text, color: row.kind === "error" ? red : fg }]
        : row.kind === "file" ? [{ text: row.text, color: accent, weight: 600 }]
        : row.kind === "branch" ? [{ text: `${"  ".repeat(row.depth ?? 0)}${row.text}`, color: row.text.endsWith("/") ? muted : accent }]
        : row.kind === "hit" ? hit(row.text, usual)
        // A refused change shows what it looked for, but that is not what is in the file.
        : row.kind === "text" && act?.doing === "edit" && act.failed ? [{ text: row.text, color: muted }]
        : colored(row.text, row.kind === "add" || row.kind === "del" ? suit(palette, row.kind) : usual);
      sets.push({
        row, run: later(() => { const own = [...pieces(), ...(goes ? [{ text: " …", color: muted }] : [])]; return runs.line(own.length ? fitting(runs, own, voice, room, muted) : [{ text: " " }], voice); }),
        no: numbers && row.no !== undefined ? later(() => runs.of(String(row.no), { ...voice, color: muted })) : null,
        sign: row.kind === "add" ? plus : row.kind === "del" ? minus : null,
      });
    }
    this.written = sets;
    const past = suit(palette, "past");
    this.olds = this.earlier.flatMap((step) => this.recall(step, runs, { ...voice, color: past.fg }, past, min(LONGEST, aim.w - 2 * this.pad)));
    return sets;
  }

  /** A step before: a row with what it was and how it ended, and the rows that are left of it. */
  private recall({ doing, subject, path, lines, failed, took, text }: Earlier, runs: Runs, voice: Voice, palette: Palette, room: number): Old[] {
    const { muted, fg, add, del, red } = palette;
    const notes: Piece[] = failed ? [{ text: `✗${took ? ` ${lasted(took)}` : ""}`, color: red }]
      : doing === "edit" && lines ? changed(lines).map(([words, more], i) => ({ text: `${i ? " " : ""}${words}`, color: more ? add : del }))
      : took ? [{ text: lasted(took), color: muted }] : [];
    const note = notes.length ? later(() => runs.line(notes, voice)) : null;
    const title = later(() => {
      const verb = doing === "run" ? "$ " : VERBS[doing] ? `${VERBS[doing]} ` : "";
      const name = runs.clip((path || subject).replace(/\s+/g, " "), voice, room - runs.measure(verb, voice) - (note ? note().w + 2 * voice.size : 0), Boolean(path));
      return runs.line([{ text: verb, color: muted }, { text: name, color: fg, weight: 600 }], voice);
    });
    const indent = round(runs.measure("  ", voice));
    return [
      { run: title, note, x: 0 },
      ...text.map(({ kind, text: words, no }): Old => {
        const pieces = (): Piece[] => kind === "add" || kind === "del" ? [{ text: kind === "add" ? "+ " : "− ", color: kind === "add" ? add : del }, ...colored(words, palette)]
          : kind === "error" ? [{ text: words, color: red }] : kind === "output" ? [{ text: words, color: fg }]
          : kind === "hit" ? hit(words, palette) : [...(no === undefined ? [] : [{ text: `${no}  `, color: muted }]), ...colored(words, palette)];
        return { run: later(() => runs.line(fitting(runs, pieces(), voice, room - indent, muted), voice)), note: null, x: indent };
      }),
    ];
  }

  /** Rows of marks below what is still going on, one for each minute; 0 where nothing is counted. */
  private get minutes() { const { act } = this; return (act?.doing === "run" && act.running) || this.awaits ? floor(this.lasts / 60) + 1 : 0; }
  /** So many rows are kept free below: for the marks of its seconds, for the question, for the line that breaks off, or for the cursor where a terminal waits for the next command. */
  private get below() {
    const { act, pitch, dpr, minutes } = this;
    return minutes ? min(5, 1 + ceil(minutes * MARKS * dpr / pitch)) : act?.doing === "plea" ? 2 : this.text.more || (act?.doing === "run" && this.sent) ? 1 : 0;
  }
  /** So many rows of the steps before are still to be seen above `count` rows of this one. */
  private above(count: number) { return max(0, min(this.olds.length, this.fits - count - this.below)); }
  private needs(time: number) {
    const { aim, head, pad, pitch, dpr } = this;
    if (!this.runs) return aim.h;
    const count = this.shown(time).length;
    const rows = this.above(count) + count;
    // Marks are lower than rows. With them a window is hardly ever empty, and otherwise it has room for three rows at least.
    const inside = this.minutes ? min(rows + this.below, rows + 0.5 + this.minutes * MARKS * dpr / pitch) : max(3, rows + this.below);
    return min(aim.h, head + round(pad * 0.7) + round(inside * pitch) + round(10 * dpr));
  }

  /** The rows that are to be seen now, and no more of them than fit. What is left out for that is a row that breaks off. */
  private shown(time: number): Set[] {
    const { act } = this;
    const rows = this.sets;
    const { more } = this.text, asks = act?.doing === "plea";
    // The last row says that it goes on, if nobody has told how. Above a question that is one of the rows.
    const fits = max(1, this.fits - (more && !asks ? 1 : 0));
    if (act?.doing === "edit") {
      const now = floor(this.made + 1e-6);
      const seen = rows.filter(({ row }) => row.kind !== "add" || (row.change! <= now && (row.change! < now || this.made < this.changes)) || this.made >= this.changes);
      if (seen.length <= fits) return seen;
      // It moves by whole rows, as a terminal does, and keeps the change in sight.
      const at = max(0, seen.findIndex(({ row }) => row.change === min(now, this.changes - 1)));
      // An empty row behind it is of no use to anybody, and where there are only one or two rows they are for the change itself.
      const from = max(0, min(seen.length - fits, at - fits + (fits > 2 && seen[at + 1]?.row.text.trim() ? 2 : 1)));
      return seen.slice(from, from + fits);
    }
    if (act?.doing === "run" || this.awaits) {
      const commands = rows.filter(({ row }) => ASKS.has(row.kind));
      const written = rows.slice(commands.length, act!.running && (this.sent || this.awaits) ? undefined : commands.length + this.flown(time));
      // Below a command that is still running its seconds are counted.
      const room = act!.running ? max(1, fits - 2) : fits;
      if (commands.length + written.length <= room) return [...commands, ...written];
      const head = commands.slice(0, max(1, written.length ? floor(room / 3) : room - 1));
      const left = room - head.length - 1;
      return [...head, GAP, ...(left > 0 ? written.filter(({ row }) => row.kind !== "gap").slice(-left) : [])].slice(0, room);
    }
    if (act?.doing === "read" && rows.length > fits && this.rows[0]?.kind !== "branch") {
      const from = max(0, min(rows.length - fits, this.reading(time) - fits + min(2, fits)));
      return rows.slice(from, from + fits);
    }
    // Below what has to be allowed stands the question.
    const room = asks ? max(1, fits - 2) : fits;
    // Of the folders above a file only the file itself, where there is no room for more.
    if (room === 1 && this.rows[0]?.kind === "branch") return rows.slice(-1);
    if (more && !asks) return rows.slice(0, room);
    if (rows.length <= room && !more) return rows;
    // Where not all of it fits, the first to go is the line that breaks off above it, and then what stands above the first change, if that would not be seen.
    const lead = rows[0]?.row.kind === "gap" ? 1 : 0;
    if (rows.length - lead <= room && !more) return rows.slice(lead);
    const change = rows.findIndex(({ sign }) => sign);
    const from = change - lead > room - 2 ? change : lead;
    const kept = rows.slice(from, from + max(1, room - 1));
    // No two of these lines follow each other.
    while (kept.at(-1)?.row.kind === "gap") kept.pop();
    return [...kept, GAP].slice(0, room);
  }

  draw(brush: Brush, tone: Tone, time: number) {
    const { act, dpr, size, pitch, pad, head } = this;
    if (!act || this.open < 0.02) return;
    const { batch, runs, palette, alpha } = brush;
    const { light, fg } = palette;
    const card = cardOf(palette);
    const box = { x: round(this.box.x), y: round(this.box.y), w: round(this.box.w), h: round(min(this.box.h, this.tall) * this.open) };
    const { x, y, w, h } = box;
    const color = ink(toneColor(palette, tone), alpha);
    const plea = act.doing === "plea";
    // A card on the drawing: its shadow is hatched, like every shadow of a drawing. On a dark one it is only darker. On a phone it would reach the edge of the glass.
    const off = round((w < 300 * dpr ? 4 : 6) * dpr);
    if (light) batch.hatch(x + off, y + off, w, h, ink(fg, 0.34 * alpha), 4.5 * dpr, dpr);
    else batch.fill(x + off, y + off, w, h, ink("#000000", 0.42 * alpha));
    batch.fill(x, y, w, h, ink(card, alpha));
    // While she thinks about it, it is still there, but not what she does now.
    const bar = barOf(palette, !this.fresh);
    batch.fill(x, y, w, min(h, head), ink(plea ? palette.alarm : bar.ground, alpha));
    if (h > head) this.body(brush, box, time);
    batch.edge(x, y, w, h, ink(plea ? palette.warn : light ? bar.ground : palette.border, alpha), max(1, round(dpr)) * (plea ? 2 : 1));
    if (!plea) batch.fill(x, y, w, max(2, round(2 * dpr)), color);
    if (h < head) return;

    const line = y + round(head / 2 - size * 0.76 + dpr);
    const own: Voice = { font: SANS, size, weight: 600, color: plea ? palette.alarmText : bar.text };
    let from = x + pad;
    const verb = VERBS[act.doing] || (act.step === "asked" ? "收到" : "");
    if (verb) { const run = runs.of(verb, own); batch.run(run, from, line, alpha); from += run.w + round(9 * dpr); }
    let to = x + w - pad;
    for (const [text, tint] of this.notes(palette).reverse()) {
      const run = runs.of(text, { font: MONO, size, weight: 600, color: plea ? palette.alarmText : tint });
      to -= run.w;
      batch.run(run, to, line, alpha);
      to -= round(8 * dpr);
    }
    // What is asked for is in the row below, as a command is. Of a command that writes a file the title says which, and so it does for a change that waits.
    const name = act.doing === "run" || (this.asks && act.doing !== "edit") ? "" : act.path || act.subject;
    if (name && to - from > 40 * dpr) {
      const title: Voice = { font: MONO, size, color: plea ? palette.alarmText : bar.text };
      batch.run(runs.of(runs.clip(name, title, to - from, Boolean(act.path)), title), from, line, alpha);
    }
  }

  /** At the right end of the title: how it ended, how long it has been going on, or how much has been changed. */
  private notes(palette: Palette): [string, string][] {
    const { act } = this;
    if (!act || (act.doing === "run" && !this.sent)) return [];
    const { text, good, bad } = barOf(palette, !this.fresh);
    const size = act.lines ? changed(act.lines).map(([words, more]): [string, string] => [words, more ? good : bad]) : [];
    if (this.counts) return [...(act.doing === "plea" ? size : []), [clock(this.lasts), text]];
    if (this.cut) return [];
    const took = act.took ? lasted(act.took) : "";
    if (act.failed) return [[took ? `✗ 失败 · ${took}` : "✗ 失败", bad]];
    if (act.doing === "edit" && act.lines) return size;
    return act.doing === "run" && !act.running ? [[`✓ ${took || "完成"}`, good]] : [];
  }

  private body(brush: Brush, { x, y, w, h }: Box, time: number) {
    const { act, dpr, size, pitch, pad, head, gutter } = this;
    const { batch, runs, palette, alpha } = brush;
    const top = y + head + round(pad * 0.7);
    const bottom = y + h - round(4 * dpr);
    const left = x + pad;
    const room = w - 2 * pad - gutter;
    const shown = this.shown(time);
    const signs = shown.some(({ sign }) => sign);
    const change = floor(this.made + 1e-6);
    const above = this.above(shown.length);
    this.olds.slice(this.olds.length - above).forEach((old, i) => {
      if (top + (i + 1) * pitch > bottom) return;
      const [run, note] = [old.run(), old.note?.()];
      const line = top + i * pitch + round((pitch - run.h) / 2);
      batch.run(run, left + old.x, line, alpha, min(run.w, w - 2 * pad - old.x - (note ? note.w + size : 0)));
      if (note) batch.run(note, x + w - pad - note.w, line, alpha);
    });
    // Where nothing is known of this step but its title, there is nothing to set apart.
    if (above && shown.length + this.below && top + above * pitch < bottom) batch.fill(x + dpr, top + above * pitch - max(1, round(dpr / 2)), w - 2 * dpr, max(1, round(dpr)), ink(palette.border, alpha));
    shown.forEach(({ row, no, sign, ...set }, i) => {
      const line = top + (above + i) * pitch;
      if (line + pitch > bottom) return;
      if (row.kind === "gap") { this.broken(brush, left, line, w - 2 * pad, i + 1 === shown.length); return; }
      const run = set.run();
      const written = row.change === undefined ? 1 : row.change < change ? 1 : row.change === change ? this.made - change : 0;
      if (row.kind === "add" || (row.kind === "del" && written > 0)) {
        batch.fill(x + dpr, line, w - 2 * dpr, pitch, ink(row.kind === "add" ? palette.addBg : palette.delBg, alpha));
        batch.fill(x + dpr, line, round(3 * dpr), pitch, ink(row.kind === "add" ? palette.add : palette.del, alpha));
      } else if (act?.doing === "read" && this.fresh && row === this.rows[this.reading(time)] && row.kind !== "branch" && !ASKS.has(row.kind)) {
        batch.fill(x + dpr, line, w - 2 * dpr, pitch, ink(palette.accent, LIT * alpha));
      }
      const base = line + round((pitch - run.h) / 2);
      if (no) batch.run(no(), left + gutter - (signs ? round(size * 0.6 + 9 * dpr) : 0) - round(12 * dpr) - no().w, base, alpha);
      if (sign && written > 0) batch.run(sign(), left + gutter - round(size * 0.6 + 7 * dpr), base, alpha);
      let cut = min(run.w, room);
      if (row.kind === "add" && written < 1) { const stops = run.stops(); const letters = round(written * stops.length); cut = min(cut, letters ? stops[letters - 1] + 1 : 0); }
      // Struck out is only what has really gone; what waits for a yes is still there.
      const struck = row.kind === "del" && written > 0 && act?.doing === "edit";
      if (cut > 0) batch.run(run, left + gutter, base, alpha, cut);
      if (struck) {
        // It goes through the words, not through what they are indented by.
        const indent = row.text.search(/\S/);
        const from = indent > 0 ? run.stops()[indent - 1] ?? 0 : 0;
        // Once it has been struck the ground and the sign say so, and the words can be read again: the stroke goes with the next row, or at the end with its own.
        const stays = this.writing ? 1 - min(1, max(0, row.change === this.changes - 1 ? written * 2 - 1 : this.made - row.change! - 1)) : 0;
        if (stays) batch.fill(left + gutter + from, line + round(pitch * 0.52), max(0, min(room, run.w) * written - from), max(1, round(dpr)), ink(palette.del, 0.6 * stays * alpha));
      }
    });
    const next = top + (above + shown.length) * pitch;
    if (act?.doing === "plea") {
      const question = this.question(above + shown.length);
      if (question) batch.run(question.run, left, y + question.top, alpha);
    }
    if ((act?.doing === "run" || this.awaits) && this.counts) this.seconds(brush, left, next + round(pitch * 0.5), w - 2 * pad, bottom, y + this.needs(time) - round(4 * dpr));
    else if (this.text.more && act?.doing !== "plea" && shown.at(-1)?.row.kind !== "gap" && next + pitch <= bottom && this.made >= this.changes && (act?.doing !== "run" || time > this.flows)) this.broken(brush, left, next, w - 2 * pad, true);
  }

  /** Where something is left out stands the thin line with a kink at which a drawing breaks off. In the `last` row the cursor may stand before it. */
  private broken({ batch, palette, alpha }: Brush, x: number, top: number, w: number, last: boolean) {
    const { dpr, pitch, size } = this;
    const [from, middle, y, wide, high] = [x + (last ? round(size * 1.2) : 0), round(x + w / 2), top + round(pitch / 2), 3 * dpr, 4 * dpr];
    const points = [[from, y], [middle - 2 * wide, y], [middle - wide, y - high], [middle + wide, y + high], [middle + 2 * wide, y], [x + w, y]] as const;
    points.slice(1).forEach(([x1, y1], i) => batch.line(points[i][0], points[i][1], x1, y1, ink(palette.muted, 0.7 * alpha), max(1, round(dpr))));
  }

  /** A command or a search that is still running: one mark for every second that has gone by, a new row with every minute. The window ends at `bottom`, and will end at `last` when it has grown. */
  private seconds({ batch, palette, alpha }: Brush, x: number, y: number, w: number, bottom: number, last: number) {
    const { dpr, lasts } = this;
    const step = w / 60;
    const high = round(MARKS / 2 * dpr);
    const rows = max(1, floor((last - y) / (high * 2)));
    const minute = floor(lasts / 60);
    const first = max(0, minute - rows + 1);
    const gone = floor(lasts);
    for (let m = first; m <= minute; m += 1) {
      const top = y + (m - first) * high * 2;
      if (top + high > bottom) break;
      for (let s = 0; s < 60; s += 1) {
        const past = m * 60 + s < gone;
        const tall = s % 10 === 0 ? high : round(high * 0.6);
        batch.fill(round(x + s * step), top + high - tall, max(1, round(step * (past ? 0.52 : 0.24))), tall, ink(past ? palette.accent : palette.fg, (past ? 0.95 : 0.2) * alpha));
      }
    }
  }
}

/** As much of a line as there is room for, letter by letter; where something is missing it ends in dots. */
function fitting(runs: Runs, pieces: readonly Piece[], voice: Voice, room: number, color: string): readonly Piece[] {
  const wide = (text: string, weight = voice.weight) => runs.measure(text, { ...voice, weight });
  if (pieces.reduce((sum, { text, weight }) => sum + wide(text, weight), 0) <= room) return pieces;
  const kept: Piece[] = [];
  let left = room - wide("…");
  for (const piece of pieces) {
    const own = wide(piece.text, piece.weight);
    if (own > left) {
      const letters = Array.from(piece.text);
      let [low, high] = [0, letters.length];
      while (low < high) {
        const middle = (low + high + 1) >> 1;
        if (wide(letters.slice(0, middle).join(""), piece.weight) <= left) low = middle;
        else high = middle - 1;
      }
      kept.push({ ...piece, text: letters.slice(0, low).join("") });
      break;
    }
    kept.push(piece);
    left -= own;
  }
  return [...kept, { text: "…", color }];
}

/** The place in front of a hit stands out from the line that was found. The time in front of a line of a log is none. */
function hit(text: string, { accent, muted, fg }: Palette): Piece[] {
  const place = /^((?:[a-z]:(?=[\\/]))?[^\s:]+)(:\d+[:-])/i.exec(text);
  if (!place || !/\p{L}/u.test(place[1].replace(/\d[Tt]\d+$/, ""))) return [{ text, color: fg }];
  return [{ text: place[1], color: accent }, { text: place[2], color: muted }, { text: text.slice(place[0].length), color: fg }];
}
