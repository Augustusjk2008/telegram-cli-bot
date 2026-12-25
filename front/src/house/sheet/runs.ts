import type { Cut } from "./batch";
import type { Canvas, Drawing } from "./card";

/*
 * Words as pictures. Every line of text is written once, in its size and colours, into a texture that
 * all of them share; after that it costs as much as any other box. Typing uncovers it from the left.
 */

export type Voice = {
  /** A family as the browser knows it. */
  font: string;
  size: number;
  weight?: number;
  color: string;
};
export type Piece = { text: string; color?: string; weight?: number };
export type Run = Cut & {
  /** From its top to the line it stands on. */
  base: number;
  /** Where every letter ends, for whoever types; only asked for when it is needed. */
  stops: () => readonly number[];
};

/** The page and a worker have different ones, and both write. */
type Pen = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;
/** Size of the texture: enough for the words of three large windows. A card that cannot have so much gives less height. */
const WIDE = 2048;
const HIGH = 4096;
/** A clear pixel all round, so that neighbours never shine through. */
const GAP = 1;
/** Pixels of the longest line that keeps its end. */
export const LONGEST = WIDE - 2 * GAP - 2;

/** Some signs take two places in a text, and nobody may cut between them. */
const whole = (text: string, at: number) => at > 0 && at < text.length && text.charCodeAt(at) >= 0xdc00 && text.charCodeAt(at) <= 0xdfff ? at - 1 : at;

export function blank(w: number, h: number): Canvas {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  return Object.assign(document.createElement("canvas"), { width: w, height: h });
}

/** Counted on for every new texture, so that nobody takes the words of a card that is gone for those of the next one. */
let generations = 0;

export class Runs {
  private readonly page = blank(WIDE, 128);
  private readonly pen = this.page.getContext("2d", { willReadFrequently: true }) as Pen;
  private readonly known = new Map<string, Run>();
  private x = 0;
  private y = 0;
  private shelf = 0;
  private readonly high: number;
  /** Another number means that all runs from before are gone. */
  generation = generations += 1;
  /** Everything in the texture belongs to one picture. A line that finds no more room is left out then, for it would take the place of another one. */
  sealed = false;

  constructor(private readonly card: Pick<Drawing, "runs" | "write" | "limit">) {
    this.high = Math.min(HIGH, card.limit ?? HIGH);
    card.runs(WIDE, this.high);
  }

  forget() {
    this.known.clear();
    this.x = this.y = this.shelf = 0;
    this.generation = generations += 1;
  }

  of(text: string, voice: Voice): Run { return this.line([{ text }], voice); }

  /** Writes something that nobody sees, so that the browser has the letters at hand. */
  learn(text: string, { font, size, weight = 400 }: Voice) {
    this.pen.font = `${weight} ${size}px ${font}`;
    this.pen.fillText(text, 0, size);
  }

  measure(text: string, { font, size, weight = 400 }: Voice) {
    this.pen.font = `${weight} ${size}px ${font}`;
    return this.pen.measureText(text).width;
  }

  /** How many of `count` letters fit. It feels its way forward, for a text may be as long as a book, and a line of it never is. */
  private fitting(count: number, part: (count: number) => string, voice: Voice, width: number) {
    let [low, high] = [0, Math.min(count, 64)];
    while (high < count && this.measure(part(high), voice) <= width) [low, high] = [high, Math.min(count, high * 2)];
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if (this.measure(part(middle), voice) <= width) low = middle;
      else high = middle - 1;
    }
    return low;
  }

  /** As much of the text as fits, ending in an ellipsis; `tail` keeps the end of it instead of the beginning. */
  clip(text: string, voice: Voice, width: number, tail = false): string {
    if (text.length < 256 && this.measure(text, voice) <= width) return text;
    const part = (count: number) => count >= text.length ? text : tail ? `…${text.slice(whole(text, text.length - count))}` : `${text.slice(0, whole(text, count))}…`;
    const low = this.fitting(text.length, part, voice, width);
    if (low === text.length) return text;
    if (low === 0) return "";
    const kept = part(low);
    if (!tail) return kept;
    // A path begins at one of its folders. If not even the last one fits, its name alone does, or as much of its beginning as there is room for.
    const slash = kept.search(/[\\/](?=[^\\/])/);
    return slash > 0 ? `…${kept.slice(slash)}` : this.clip(text.slice(Math.max(0, text.search(/[^\\/]+[\\/]*$/))), voice, width);
  }

  /** The text in at most so many lines; it breaks at a blank, unless that would leave most of a line empty. */
  wrap(text: string, voice: Voice, width: number, most: number): string[] {
    const lines: string[] = [];
    let rest = text;
    while (rest && lines.length < most) {
      if (lines.length === most - 1) { lines.push(this.clip(rest, voice, width)); break; }
      const low = Math.max(1, this.fitting(rest.length, (count) => rest.slice(0, count), voice, width));
      const blank = low < rest.length ? rest.lastIndexOf(" ", low) : -1;
      const end = blank > low * 0.35 ? blank : whole(rest, low) || Math.min(2, rest.length);
      lines.push(rest.slice(0, end));
      rest = rest.slice(end).trimStart();
    }
    return lines;
  }

  /** A line of several colours. */
  line(pieces: readonly Piece[], { font, size, weight = 400, color }: Voice): Run {
    const key = `${size}|${weight}|${color}|${font}|${pieces.map((piece) => `${piece.color ?? ""}~${piece.weight ?? ""}~${piece.text}`).join("|")}`;
    const run = this.known.get(key);
    if (run) return run;
    const { pen } = this;
    const style = (piece: Piece) => `${piece.weight ?? weight} ${size}px ${font}`;
    const widths = pieces.map((piece) => { pen.font = style(piece); return pen.measureText(piece.text).width; });
    const w = Math.min(WIDE - 2 * GAP, Math.max(1, Math.ceil(widths.reduce((sum, one) => sum + one, 0)) + 2));
    const h = Math.ceil(size * 1.5);
    if (this.x + w + GAP * 2 > WIDE) { this.x = 0; this.y += this.shelf; this.shelf = 0; }
    const base = Math.round(size * 1.12);
    if (this.y + h + GAP * 2 > this.high) {
      if (this.sealed) {
        const none: Run = { u0: 0, v0: 0, u1: 0, v1: 0, w: 0, h, base, stops: () => [] };
        this.known.set(key, none);
        return none;
      }
      this.forget();
    }
    // The "!" over her head may be many times as high as a row. A page that has grown is empty.
    if (this.page.height < h + 2 * GAP) this.page.height = h + 2 * GAP;
    pen.clearRect(0, 0, w + 2 * GAP, h + 2 * GAP);
    pen.textBaseline = "alphabetic";
    let at = GAP;
    pieces.forEach((piece, i) => {
      pen.font = style(piece);
      pen.fillStyle = piece.color ?? color;
      pen.fillText(piece.text, at, GAP + base);
      at += widths[i];
    });
    const [x, y] = [this.x, this.y];
    this.card.write(this.page, x, y, w + 2 * GAP, h + 2 * GAP);
    this.x += w + 2 * GAP;
    this.shelf = Math.max(this.shelf, h + 2 * GAP);
    let stops: number[] | null = null;
    const made: Run = {
      u0: (x + GAP) / WIDE, v0: (y + GAP) / this.high, u1: (x + GAP + w) / WIDE, v1: (y + GAP + h) / this.high, w, h, base,
      stops: () => stops ??= pieces.flatMap((piece, i) => {
        const from = widths.slice(0, i).reduce((sum, one) => sum + one, 0);
        pen.font = style(piece);
        let read = "";
        return Array.from(piece.text, (letter) => from + pen.measureText(read += letter).width);
      }),
    };
    this.known.set(key, made);
    return made;
  }
}
