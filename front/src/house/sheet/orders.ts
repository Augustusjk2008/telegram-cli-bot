import type { GirlId } from "../girls/girl";
import type { Act, Earlier } from "../stage/act";
import type { Palette } from "../stage/palette";
import type { Excerpt } from "../stage/text";

/*
 * What the page tells the stage: who is where, and what they do. Plain data, because it travels to a
 * worker. All lengths are pixels of the page, seen from the upper left corner of the sheet. Whatever
 * keeps its key glides from the old place to the new one.
 */

/** Milliseconds and curve of every change of place, on the stage and in the stylesheet. */
export const GLIDE = 480;
export const CURVE = [0.32, 0, 0.1, 1] as const;

export type Box = { x: number; y: number; w: number; h: number };
export type Point = readonly [x: number, y: number];

/** Colour of a line or a mark: what it says about somebody. */
export type Tone = "work" | "plea" | "answer" | "failed" | "rest" | "sleep" | "away";

/** `answer`: something is there to be read. The others say how long ago the last answer was. */
export type Rest = "answer" | "rest" | "sleep" | "away";
/** How a turn went; empty as long as nobody knows, and for good if it was stopped. */
export type Ended = "" | "ok" | "bad";
/** Somebody points at her, or is writing to her. */
export type Attention = "" | "seen" | "spoken";

export type Does =
  /** A step of the agent. The text belongs to it, or to the step before, which is still in the window while she thinks; `earlier` stands above it. Another `turn` is another message. */
  | { kind: "work"; act: Act; before: Act | null; text: Excerpt; earlier: readonly Earlier[]; asked: string; turn: string; fresh: boolean }
  /** Others work for her, and she watches. */
  | { kind: "oversee" }
  | { kind: "idle"; rest: Rest; ended: Ended }
  /** Stands there and shows how it went: a helper that has finished. */
  | { kind: "done"; ended: Ended }
  /** Only her head is seen, in a list: she keeps still. */
  | { kind: "portrait"; awake: boolean }
  /** At the door: she follows what is typed, and looks away from a password. `at` is the place of the field. */
  | { kind: "door"; field: "" | "name" | "password"; failed: boolean; at: Point };

export type Body = {
  key: string;
  girl: GirlId;
  /** Number of the agent; her clothes and her hair go by it. */
  place: number;
  /** The floor under her. */
  x: number;
  y: number;
  /** Pixels to a unit; she is about ninety units tall. */
  unit: number;
  /** How much of her paint is there: 1 all of it, 0 only the drawing, below that nothing but her pattern. */
  finish: number;
  does: Does;
  attention?: Attention;
  /** Pixels she may walk to the left and to the right. */
  walk?: readonly [number, number];
  /** Units from the line of the wall on her left to the one on her right; without it nobody stands beside her. */
  lane?: number;
  /** Where a window may open for her work. */
  window?: Box;
  /** What turns over her head and the letters that rise from whoever sleeps have to stay below this height, or with a radius within the circle whose highest point is there; its middle is above her place. */
  roof?: readonly [y: number, r: number];
  /** Only this much of the page shows her: a portrait, without her cursor. */
  within?: Box;
  /** Whoever has sent for her: a card flies from one to the other, and the answer back. */
  from?: string;
  /** She has been sent for just now: only then the card is seen on its way. */
  called?: boolean;
  /** Does not fit the name that is being looked for. */
  faded?: boolean;
};

/** The chart, or one of its bands: from 现在 at the top down to the oldest line. */
export type Band = {
  left: number;
  right: number;
  /** The line 现在, the lines of one minute and of sixty days, and the top of the plates. */
  top: number;
  first: number;
  last: number;
  foot: number;
};

export type Stem = {
  key: string;
  /** Whose lane it is, and how large she is in it: who sits at a desk has a wide one. */
  girl?: GirlId;
  unit?: number;
  band: number;
  x: number;
  w: number;
  /** Where she stands, or stood before she began to work. */
  y: number;
  tone: Tone;
  /** Under the mark: the time since her last answer. */
  label: string;
  /** Said there as well while the plates are far below. */
  name?: string;
  /** What that time is about, for a lane that is empty because she is at work. */
  about: string;
  faded?: boolean;
  /** The pointer or the keyboard is there. */
  lit?: boolean;
  /** She is on the board: up to there goes her line. */
  up?: number;
  /** There is an answer that nobody has read yet, although she is at work again. */
  news?: boolean;
};

/**
 * From the top of a stem to the place where she works: across to `turn`, up, and across once more if
 * other bays lie between it and the chart. Every way across has a height of its own.
 */
export type Lead = {
  key: string;
  from: Point;
  turn: Point;
  to: Point;
  tone: Tone;
  faded?: boolean;
  /** So far it reaches to both sides under the feet of whoever stands on its end, in pixels; nothing if another line goes on from there. */
  under?: number;
  /** Who stands there: a desk is wider than two feet. */
  girl?: GirlId;
};

/** How full the context is: a dial round her with a radius, or a measured line of a width. */
export type Gauge = { key: string; x: number; y: number; r?: number; w?: number; share: number; tone: Tone; faded?: boolean };

/** The paper of the board with its grid, the tape round a part of it where somebody has to answer, or behind a portrait the tint of whoever is `chosen`. */
export type Ground = { key: string; box: Box; tone?: Tone; chosen?: boolean };

export type Part = {
  bands?: readonly Band[];
  /** What the lines of the chart are called on the right: a clock time or a date; the first one is now. */
  dates?: readonly string[];
  stems?: readonly Stem[];
  leads?: readonly Lead[];
  gauges?: readonly Gauge[];
  grounds?: readonly Ground[];
  bodies?: readonly Body[];
  /** Somebody drags an edge of the page: then everything follows the hand at once. */
  dragged?: boolean;
  /** The host has been silent since then, in milliseconds on the clock of this computer: no clock goes on. */
  asOf?: number;
};

/** What holds for the whole sheet. */
export type Setting = {
  w: number;
  /** Height of the page, and of the window: another window is a new page, but a page that becomes higher only goes on further down. */
  h: number;
  view: number;
  /** Pixels of the screen to one of the page. */
  dpr: number;
  palette: Palette;
  /** Nothing moves; every change is a new picture. */
  still: boolean;
  /** So far above the top of the page the sheet begins; see useWallScroll in HouseApp.tsx. */
  lift: number;
};

export type Orders = Required<Part> & Setting;
