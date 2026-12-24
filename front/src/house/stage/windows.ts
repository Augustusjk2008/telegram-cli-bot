import { clamp, smoothstep, type P } from "../girls/geo";
import type { Act } from "./act";
import type { Palette } from "./palette";
import { noise, SANS, write } from "./shapes";

/*
 * What she works on opens beside her as a window: the file in its folders, the text being changed, the
 * command. Words appear in it only if they are known; everything else is a bar.
 */

export type Kind = "tree" | "editor" | "shell";

type Row = { text: string; depth: number };

const { max, min, floor, ceil, sin } = Math;
const MOST_ADDED = 4;
const MOST_REMOVED = 2;
/** One dot for every second, so many to a row. */
const DOTS = 12;

/** The folders above a file, and the file among others whose names nobody has asked for; `most` rows of it. */
function branch(path: string, name: string, most: number): { rows: Row[]; picked: number } {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  // A search has no folders; what it looks for stands above what it finds.
  if (parts.at(-1) !== name) return { rows: [{ text: name, depth: 0 }, ...Array.from({ length: 5 }, () => ({ text: "", depth: 1 }))].slice(0, most), picked: 0 };
  const folders = parts.slice(-1 - clamp(most - 2, 0, 3), -1);
  const depth = folders.length;
  const other = { text: "", depth };
  return { rows: [...folders.map((folder, i) => ({ text: `${folder}/`, depth: i })), other, { text: name, depth }, other, other].slice(0, max(most, depth + 2)), picked: depth + 1 };
}

export function clock(seconds: number) {
  const whole = floor(seconds);
  return whole < 60 ? `${whole}s` : `${floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

export class Win {
  /** 0 is shut, 1 is open; `goal` is where it is on its way to. */
  open = 0;
  goal = 0;
  act: Act | null = null;
  /** Moment at which the command began, and how long it took once it is over. */
  began = 0;
  private took: number | null = null;
  /** The key has been pressed; before that nothing is known of how it goes. */
  sent = false;
  /** How far the change has been written: rows struck out and rows added. */
  page = { removed: 0, added: 0, struck: 0, written: 0 };
  private rows: Row[] = [];
  picked = 0;

  constructor(
    readonly kind: Kind, readonly x: number, readonly y: number, readonly w: number, readonly h: number,
    /** Size of its letters; a window that is too small for any has bars alone. */
    private readonly em: number, private readonly worded: boolean, private readonly seed: number,
  ) {}

  private get head() { return this.em * 1.9; }
  private get pitch() { return this.em * 1.62; }
  /** From one dot to the next, and how many fit into a row. */
  private get step() { return min((this.w - this.em * 2) / DOTS, this.em * 0.98); }
  private get across() { return floor((this.w - this.em * 3.7) / this.step); }
  /** The line a row of text stands on. */
  row(i: number) { return this.y + this.head + this.pitch * (i + 1) - this.em * 0.3; }
  /** Where the cursor stands in a row. */
  at(i: number, x = 0) { return { x: min(this.x + this.em + x, this.x + this.w - this.em), y: this.row(i) - this.em * 0.98, w: this.em * 0.62, h: this.em * 1.24 }; }
  /** The file she reaches for, and the cursor in front of its name. */
  get spot(): P { return [this.x + this.em * 1.4, this.row(this.picked) - this.em * 0.3]; }
  get mark() { return this.at(this.picked, this.em * (this.rows[this.picked].depth * 1.1 - 0.82)); }
  /** Where a terminal writes on once a command is over: below its last dots. */
  get prompt() { return this.at(2 + floor(ceil(min(60, this.took ?? 0) / this.across) * this.step / this.pitch)); }

  /** Opens it for something new. */
  load(act: Act, time: number) {
    this.act = act;
    this.goal = 1;
    if (this.kind === "tree") ({ rows: this.rows, picked: this.picked } = branch(act.path, act.subject, this.fits));
    this.began = time - act.age;
    this.took = null;
    this.sent = act.age >= 3;
    // One row above the change stays, so in a small window less of the change is shown.
    const room = max(2, this.fits - 1);
    const { added, removed } = act.lines ?? { added: MOST_ADDED - 1, removed: 1 };
    const gone = min(MOST_REMOVED, removed, added ? room - 1 : room);
    this.page = { added: min(MOST_ADDED, added, room - gone), removed: gone, struck: 0, written: 0 };
  }

  update(dt: number, time: number) {
    this.open += (this.goal - this.open) * min(1, dt * 11);
    if (this.kind === "shell" && this.act && !this.act.running && this.took === null) this.took = max(0, time - this.began);
  }

  trace(out: number[], time: number) {
    const { page, act } = this;
    out.push(this.open * this.h, page.struck * 40, page.written * 60);
    if (this.kind === "shell" && act && this.goal) out.push(!this.sent ? 0 : act.running ? floor(time - this.began) * 5 : act.failed ? -9 : 9);
  }

  /** Rows of text above the ones that change, as many as there is room for. */
  private get above() { return clamp(this.fits - this.page.removed - this.page.added, 1, 3); }
  private get fits() { return floor((this.h - this.head) / this.pitch); }
  /** How wide a row of the file is, as a share of the window. */
  private long(i: number) { return 0.3 + 0.55 * noise(i, this.seed + (this.act?.subject.length ?? 0)); }
  /** Where the last letter of the change stands. */
  get end() {
    const { page: { removed, written } } = this;
    const row = max(0, ceil(written) - 1);
    return this.at(this.above + removed + row, this.em * 1.2 + (this.w - this.em * 4) * this.long(20 + row) * (written - row));
  }

  draw(c: CanvasRenderingContext2D, palette: Palette, k: number, time: number) {
    const { x, w, em, kind, act } = this;
    if (!act) return;
    const h = this.h * smoothstep(this.open);
    const y = this.y + (this.h - h) / 2;
    const fine = max(0.4, 1 / k);
    const inner = w - em * 2;
    c.save();
    c.beginPath();
    c.rect(x - fine, y - fine, w + fine * 2, h + fine * 2);
    c.clip();
    c.globalAlpha = 0.93;
    c.fillStyle = palette.panel;
    c.fillRect(x, y, w, h);
    c.globalAlpha = 1;
    c.strokeStyle = palette.border;
    c.lineWidth = max(0.5, 1 / k);
    c.strokeRect(x, y, w, h);
    c.fillStyle = palette.border;
    c.fillRect(x, this.y + this.head, w, fine);

    const bar = (i: number, from: number, long: number, color: string, alpha = 0.42) => {
      c.globalAlpha = alpha;
      c.fillStyle = color;
      c.fillRect(x + em + from, this.row(i) - em * 0.62, max(0, min(long, inner - from)), em * 0.5);
      c.globalAlpha = 1;
    };
    const stripe = (i: number, color: string, alpha = 1) => {
      c.globalAlpha = alpha;
      c.fillStyle = color;
      c.fillRect(x + fine, this.row(i) - em * 1.14, w - fine * 2, this.pitch);
      c.globalAlpha = 1;
    };
    const title = (text: string, note = "") => {
      const line = this.y + em * 1.33;
      const size = em * 0.96;
      const taken = note ? write(c, note, x + w - em, line, { size, color: palette.muted, align: "right" }) + em : 0;
      write(c, text, x + em, line, { size, color: palette.muted, font: SANS, most: inner - taken });
    };
    const small = () => {
      c.globalAlpha = 0.5;
      c.fillStyle = palette.muted;
      c.fillRect(x + em, this.y + em * 0.7, w * 0.3, em * 0.5);
      c.globalAlpha = 1;
    };

    if (kind === "tree") {
      if (this.worded) title("文件");
      else small();
      this.rows.forEach(({ text, depth }, i) => {
        const from = depth * em * 1.1;
        const picked = i === this.picked;
        if (picked) stripe(i, palette.accent, 0.2);
        if (text && this.worded) write(c, text, x + em + from, this.row(i), { size: em, color: picked ? palette.accent : palette.fg, most: inner - from });
        else bar(i, from, inner * (0.4 + 0.35 * noise(i, this.seed)), picked ? palette.accent : palette.fg, picked ? 0.9 : 0.3);
      });
    } else if (kind === "editor") {
      if (this.worded) title(act.subject);
      else small();
      const { removed, added, struck, written } = this.page;
      const from = em * 1.2;
      const { above } = this;
      const row = (i: number, n: number, color: string, share = 1, alpha = 0.42) => bar(i, from + (n % 3 ? em : 0), (inner - from - em) * this.long(n) * share, color, alpha);
      for (let i = 0; i < above; i += 1) row(i, i, palette.fg);
      for (let i = 0; i < removed; i += 1) {
        const gone = clamp(struck - i);
        if (gone > 0) stripe(above + i, palette.delBg);
        row(above + i, 10 + i, gone > 0 ? palette.del : palette.fg, 1, gone > 0 ? 0.75 : 0.42);
        if (gone > 0 && this.worded) write(c, "−", x + em * 0.7, this.row(above + i), { size: em, color: palette.del });
      }
      for (let i = 0; i < added && i < written; i += 1) {
        const share = clamp(written - i);
        stripe(above + removed + i, palette.addBg);
        c.globalAlpha = 0.85;
        c.fillStyle = palette.add;
        c.fillRect(x + em + from, this.row(above + removed + i) - em * 0.62, (w - em * 4) * this.long(20 + i) * share, em * 0.5);
        c.globalAlpha = 1;
        if (this.worded) write(c, "+", x + em * 0.7, this.row(above + removed + i), { size: em, color: palette.add });
      }
    } else {
      const seconds = !this.sent ? 0 : this.took ?? time - this.began;
      if (this.worded) title("终端", seconds >= 1 ? clock(seconds) : "");
      else small();
      if (this.worded) write(c, `$ ${act.subject}`, x + em, this.row(0), { size: em, color: palette.fg, most: inner });
      else bar(0, 0, inner * 0.8, palette.fg, 0.7);
      // One dot for every second that has really gone by, a new sheet with every minute.
      const color = act.running ? palette.accent : act.failed ? palette.red : palette.green;
      const count = floor(seconds) > 60 && act.running ? floor(seconds) % 60 : min(60, floor(seconds));
      const { step, across } = this;
      const left = x + em * 2.7;
      c.fillStyle = color;
      for (let i = 0; i < count; i += 1) {
        const down = this.row(1) + floor(i / across) * step;
        if (down > this.y + this.h - em) break;
        const last = act.running && i === count - 1;
        c.globalAlpha = last ? 0.5 + 0.5 * sin(time * 6) ** 2 : 0.85;
        c.fillRect(left + (i % across) * step, down, step * 0.56, step * 0.56);
      }
      c.globalAlpha = 1;
      if (!act.running && this.sent) write(c, act.failed ? "✗" : "✓", x + em * 0.9, this.row(1) + step * 0.6, { size: em * 1.25, color });
    }
    c.restore();
  }
}
