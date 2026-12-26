import type { Band, Box } from "./sheet/orders";

/*
 * Where everything is: the lanes of the chart, the board above them, and the places in an opened
 * agent. The words of the page and the stage under them are laid out by the same numbers, so nothing
 * has to be measured. All of them are CSS pixels.
 */

/** The lines of the chart, in minutes since the last answer. The distances between them are the same. */
export const MARKS = [
  [1, "1 分"], [10, "10 分"], [60, "1 时"], [360, "6 时"], [1440, "1 天"], [4320, "3 天"], [10080, "7 天"], [20160, "14 天"], [43200, "30 天"], [86400, "60 天"],
] as const;
/** At these two rest becomes sleep, and sleep becomes absence. */
export const LIMITS: readonly number[] = [1440, 43200];

const GUTTER = 48;
/** Windows narrower than this are phones. */
export const PHONE = 640;
/** Height of the head of the page; below this width it has a second line, in the stylesheet as well. */
const headOf = (w: number) => w < 1020 ? 84 : 48;
/** The narrowest and the widest lane: under the narrowest the times of two neighbours just do not touch. */
const [LEAST, MOST] = [53, 210];
const LEAST_ON_PHONE = 58;
/** Units from the floor to over the head of somebody who stands, and to over a jump or a raised sign. */
const TALL = 92;
const HIGH = 104;
/** Pixels from the line of one minute to that of sixty days: what the girls leave to it, and what the names of the two limits need. */
const SCALE = 90;
const NAMED = 30;
/** Below the oldest line, for the words under a mark: the time, and where the chart is so high that a plate is far away the name as well. */
const [NOTE, NOTES] = [25, 42];
const HIGH_CHART = 440;
/** The squares of the paper on the board; see `ground` in sheet/chart.ts. */
export const SQUARE = 24;
/** The height of a plate with a name in one line, and in two. */
const PLATE = [65, 81];
const PLATE_ON_PHONE = [61, 77];
/** Whoever stands in an upper row has her line as a floor; so thick it is, and the bay below begins under it. */
export const FLOOR = 5;

export type Lane = { x: number; w: number; band: number };
type BaySize = "wide" | "middle" | "small";
/** Who is in a bay: work of the agent's own with something said, and how many others beside it or for it. `blank` if there is nothing to be seen of that work yet. */
export type Crew = { own: boolean; said: boolean; others: number; blank?: boolean };
export type Bay = {
  alias: string;
  size: BaySize;
  /** Its floor is the line 现在, or the head of the row below it; the lowest row is 0. */
  box: Box;
  row: number;
  /** The words above or beside her; over a bay that is not wide they have one or two `lines`. */
  head: Box;
  lines: 1 | 2;
  girl: { x: number; y: number; unit: number };
  /** The context as a dial round her, where there is room for one. */
  dial: { x: number; y: number; r: number } | null;
  /** Real text; there is none if only others work for her. */
  window: Box | null;
  /** What she has said last. */
  say: Box | null;
  /** Further chats and helpers; `short` ones have a single line and nobody standing in front of it. */
  rows: readonly Box[];
  short: boolean;
  /** How many of them there is no room for, and where that is said. */
  hidden: number;
  more: Box | null;
  /** The last steps of the turn. */
  steps: Box | null;
};
export type WallPlan = {
  w: number;
  /** More than the window has if not everything fits. */
  h: number;
  bands: readonly Band[];
  lanes: readonly Lane[];
  /** Pixels to a unit for whoever stands on the chart. */
  unit: number;
  plate: number;
  /** All names have the same size, in pixels, and room for so many lines. */
  names: { size: number; lines: number };
  board: Box | null;
  bays: readonly Bay[];
};

const { max, min, ceil, floor, round, log } = Math;
const clamp = (value: number, from: number, to: number) => max(from, min(to, value));

/** 0 at one minute, 1 at sixty days. */
export function shareOf(minutes: number) {
  if (!(minutes > MARKS[0][0])) return 0;
  for (let i = 1; i < MARKS.length; i += 1) {
    const [to] = MARKS[i];
    const [from] = MARKS[i - 1];
    if (minutes <= to) return (i - 1 + log(minutes / from) / log(to / from)) / (MARKS.length - 1);
  }
  return 1;
}
export const heightOf = ({ first, last }: Band, minutes: number) => first + (last - first) * shareOf(minutes);

/** How much of her paint is left after so many minutes. */
const PAINT = [[60, 1], [360, 0.88], [1440, 0.74], [4320, 0.5], [10080, 0.36], [20160, 0.2], [43200, 0.06]] as const;
export function finishOf(minutes: number) {
  if (minutes <= PAINT[0][0]) return 1;
  for (let i = 1; i < PAINT.length; i += 1) {
    const [[from, a], [to, b]] = [PAINT[i - 1], PAINT[i]];
    if (minutes <= to) return a + (b - a) * log(minutes / from) / log(to / from);
  }
  return -1;
}

const APART = 14;
/** Height of a row with a single line. */
const SHORT = 19;
/** Places for so many rows, side by side only if they would become too low otherwise. */
function spread({ x, y, w, h }: Box, count: number, least: number, most: number, narrow: number) {
  for (let across = 1; ; across += 1) {
    const each = (w - APART * (across - 1)) / across;
    const high = min(most, floor(h / ceil(count / across)));
    const last = (w - APART * across) / (across + 1) < narrow;
    if (high < least && !last) continue;
    const size = max(least, high);
    const fits = min(count, max(1, floor(h / size)) * across);
    return {
      rows: Array.from({ length: fits }, (_, i): Box => ({ x: x + (i % across) * (each + APART), y: y + floor(i / across) * size, w: each, h: size })),
      high: ceil(fits / across) * size,
    };
  }
}
/** Everybody has to be named: if there is no room for two lines each, one line has to do. */
function rowsIn(box: Box, count: number, least: number, most: number): { rows: readonly Box[]; short: boolean; hidden: number; more: Box | null; high: number } {
  if (!count) return { rows: [], short: false, hidden: 0, more: null, high: 0 };
  const full = spread(box, count, least, most, 164);
  if (full.rows.length === count) return { ...full, short: false, hidden: 0, more: null };
  const { rows, high } = spread(box, count, SHORT, SHORT, 112);
  if (rows.length === count) return { rows, high, short: true, hidden: 0, more: null };
  return { rows: rows.slice(0, -1), high, short: true, hidden: count - rows.length + 1, more: rows[rows.length - 1] };
}

/** Narrower than this a bay names her in a second line. Over an opened agent stands no name. */
const ONE_LINE = 680;

/** The least height of a window with six rows in it. Its letters go by its width, see `place` in stage/screen.ts. */
function sixRows(w: number) {
  const em = w >= 520 ? 13.5 : w >= 330 ? 13 : w >= 240 ? 12 : 11;
  return 6 * 1.62 * em + em + 27;
}

/** Splits a bay between her, her window and those who work beside her or for her. So much of it `under` its upper edge is the floor of those above. */
export function bayOf(alias: string, box: Box, { own, said, others, blank }: Crew, only: BaySize | "" = "", row = 0, phone = false, under = 0): Bay {
  const { x, y, w, h } = box;
  // A window in which nothing would stand yet leaves its place to the others. A phone has room for everybody.
  const opens = own && !(blank && others && !phone);
  const size = only || (w >= 1080 ? "wide" : w >= 560 ? "middle" : "small");
  const floorAt = y + h;
  if (size === "wide") {
    const intro = clamp(w * 0.18, 220, 300);
    const unit = min(3.1, (h - 34) / HIGH);
    const r = min(h / 2 - 12, 158);
    const girl = { x: x + intro + 26 + r, y: floorAt, unit };
    const left = girl.x + r + 34;
    const right = x + w;
    const steps = opens && w >= 1240 ? clamp(w * 0.235, 320, 420) : 0;
    const beside = steps || (others ? clamp(w * 0.235, 270, 420) : 0);
    const window = opens ? { x: left, y: y + 18, w: right - left - (beside ? beside + 32 : 0), h: h - 36 } : null;
    const from = window ? window.x + window.w + 32 : left;
    const { high, ...crowd } = rowsIn({ x: from, y: y + 18, w: right - from, h: h - 36 }, others, 34, 50);
    const rest = h - 36 - high - (high ? 14 : 0);
    // They are written on the squares of the paper, so their lines are its lines.
    const squares = floor((rest + 18) / SQUARE);
    return {
      alias, size, box, row, lines: 2, girl, window, ...crowd, dial: { x: girl.x, y: floorAt - h / 2, r },
      head: { x, y: y + 18, w: intro, h: 124 }, say: own ? { x, y: y + 18 + 134, w: intro, h: h - 36 - 134 } : null,
      steps: steps && squares > 3 ? { x: from, y: floorAt + 1 - squares * SQUARE, w: right - from, h: (squares - 1) * SQUARE } : null,
    };
  }
  const small = size === "small";
  const lines = small || (!only && w < ONE_LINE) ? 2 : 1;
  const head = { x, y: y + under + 10, w, h: lines === 1 ? 34 : phone ? 49 : 46 };
  // On a phone the others take the whole width, above her and her window.
  const over = phone ? rowsIn({ x, y: head.y + head.h + 5, w, h: others * 36 }, others, 36, 36) : null;
  const from = head.y + head.h + 6 + (over ? over.high : 0);
  const unit = min(small ? 2.05 : 2.7, (floorAt - 12 - from) / (TALL + 5), w * (small ? 0.34 : 0.3) / 62);
  const girl = { x: x + 34 * unit + 4, y: floorAt, unit };
  const left = girl.x + 36 * unit + 8;
  const wide = x + w - left;
  // The line of her context gets more air where six rows are left for a window with her words below it. All windows of a row begin at one height.
  const top = from + (phone || floorAt - 12 - from - 58 >= sixRows(wide) ? 6 : 0);
  const room = floorAt - 12 - top;
  let strip = own && said ? others && !over && room < 220 ? 26 : 44 : 0;
  // Beside others a window has at least two or three lines under its title. If that names more of them, it gives up one of these, or what she has said is left out.
  const beside = (line: number, least: number) => rowsIn({ x: left, y: 0, w: wide, h: max(SHORT, room - line - least) }, others, 32, small ? 38 : 44);
  let crowd = over ? { ...over, high: 0 } : beside(strip, opens ? 92 : 0);
  if (opens && crowd.hidden) for (const [line, least] of [[strip, 84], [0, 92], [0, 84]]) {
    const closer = beside(line, least);
    if (closer.hidden < crowd.hidden) [crowd, strip] = [closer, line];
  }
  const { rows, more, short, hidden, high: crowded } = crowd;
  const below = crowded ? crowded + 6 : 0;
  // Its shadow lies between it and her words, so there is more air as well.
  const high = room - below - strip;
  const window = opens ? { x: left, y: top, w: wide, h: high - (strip ? clamp(high - sixRows(wide), 0, 8) : 0) } : null;
  const down = (part: Box): Box => over ? part : ({ ...part, y: part.y + (own ? floorAt - 12 - crowded : top) });
  return {
    alias, size, box, row, head, lines, girl, window, dial: null, short, hidden, steps: null,
    say: strip ? { x: left, y: top + room - below - strip + 6, w: wide, h: strip - 6 } : null,
    rows: rows.map(down), more: more && down(more),
  };
}

/** Up to so many signs a name counts as short. */
const BRIEF = 5;
/** A small picture, also a flag or one that is made of several. */
const EMOJI = /(?:\p{RI}{2}|\p{Emoji_Presentation}|\p{Extended_Pictographic}\ufe0f)(?:\ufe0f|\p{EMod}|\u200d\p{Extended_Pictographic})*/gu;
const broadOf = (name: string) => {
  let sum = 0;
  const signs = name.replace(EMOJI, () => { sum += 1.3; return ""; });
  for (const sign of signs) sum += sign > "\u2e7f" || (sign >= "\u2190" && sign <= "\u2bff") ? 1 : /[A-Z@%&mw]/.test(sign) ? 0.86 : 0.6;
  return sum;
};
/** How wide names are at most, as a share of their size: each of them, the widest, and the widest short one. */
export function broadsOf(names: readonly string[]) {
  const broads = names.map(broadOf);
  return { broads, widest: max(0, ...broads), short: max(0, ...broads.filter((_, i) => Array.from(names[i]).length <= BRIEF)) };
}
/** What a name leaves free at the edges of its lane. A plate, whose edges lie on whole pixels, has a little less room for the names that break. */
const EDGES = 5;
/** Whether a name stands in one line of its lane. */
export const inOneLine = (broad: number, size: number, lane: number) => broad * size <= lane - EDGES;
/** The words of a name, if two lines of its lane hold them; if they do not, it breaks wherever a line ends. */
export function wordsOf(name: string, size: number, lane: number): readonly string[] {
  if (typeof Intl.Segmenter !== "function") return [name];
  const words: string[] = [];
  let alone = false;
  for (const { segment, isWordLike } of new Intl.Segmenter("zh", { granularity: "word" }).segment(name)) {
    const last = words.length - 1;
    const single = Boolean(isWordLike) && Array.from(segment).length === 1;
    // A hyphen or a bracket stays with the word before it. Signs that stand alone are mostly a word that the browser does not know.
    if (last >= 0 && (!isWordLike || (alone && single && inOneLine(broadOf(words[last] + segment), size, lane)))) words[last] += segment;
    else words.push(segment);
    alone = single;
  }
  let [lines, used] = [1, 0];
  for (const word of words) {
    const wide = broadOf(word);
    if (!inOneLine(wide, size, lane)) return [name];
    if (inOneLine(used + wide, size, lane)) used += wide;
    else [lines, used] = [lines + 1, wide];
  }
  return lines > 2 ? [name] : words;
}
/** One size for the names of a wall, in pixels: the largest at which every short one stands in one line, or the usual one if they would become too small for that. `short` is the widest of these. */
function nameSize(short: number, lane: number, phone: boolean) {
  const usual = phone ? 12.5 : 13;
  const size = min(usual, floor((lane - EDGES) / short * 2) / 2);
  return size < 11 ? usual : size;
}

/** The height of a single row of bays, and of each of several. The least one is for windows in which somebody's name would be below the edge otherwise. */
const ONE_ROW = { least: 250, most: 340 };
const ROW = { least: 214, most: 236 };
/** The least width of a bay, for the same windows and for all others, and what lies between two. */
const BAY = { least: 270, usual: 380, gap: 28 };
/** The way to an upper row goes up so far beside the bays of the lower ones: in the middle between two, and just past the word 现在 before the first. Every further row needs more room there. */
export const WAY = { beside: 14, apart: 4 };

/** `busy` are those at work, in the order of their lanes; `widest` is the widest name, and `short` the widest of the short ones, see `nameSize`. */
export function planWall({ w, h }: { w: number; h: number }, count: number, busy: readonly ({ alias: string } & Crew)[], widest = Infinity, short = min(widest, BRIEF)): WallPlan {
  const phone = w < PHONE;
  const headline = headOf(w);
  const gutter = phone ? 8 : GUTTER;
  const inner = w - 2 * gutter;
  const down = max(1, ceil(count / max(1, floor(inner / (phone ? LEAST_ON_PHONE : LEAST)))));
  const across = max(1, ceil(count / down));
  const wide = min(MOST, inner / across);
  const size = nameSize(short, wide, phone);
  const names = { size, lines: inOneLine(widest, size, wide) ? 1 : 2 };
  const plate = (phone ? PLATE_ON_PHONE : PLATE)[names.lines - 1];

  const small = min(wide / 49, phone ? 0.86 : 1);
  // So much of the window is left for the board if everybody on the chart is as small as may be.
  const spare = h - headline - down * (small * TALL + 14 + (phone ? 0 : NAMED) + NOTE + plate);
  const split = (perRow: number) => {
    const rows = ceil(busy.length / perRow);
    const { least, most } = rows > 1 ? ROW : { ...ONE_ROW, most: clamp(h * 0.4, ONE_ROW.least, ONE_ROW.most) };
    const fits = spare >= rows * least;
    return { rows, fits, each: fits ? min(most, spare / rows) : most };
  };
  const perRow = phone ? 1 : clamp(floor(inner / BAY.usual), 1, 4);
  const [usual, closer] = [split(perRow), split(perRow + 1)];
  const { rows, each } = !phone && !usual.fits && closer.fits && (inner + BAY.gap) / (perRow + 1) - BAY.gap >= BAY.least ? closer : usual;
  // All rows have the same columns, so the ways of the upper ones find a gap in those below.
  const columns = ceil(busy.length / max(1, rows));
  // A phone scrolls anyway, so nobody is left out there.
  const highOf = ({ own, said, others }: Crew) => (own ? 245 : 153) + (own && said ? 52 : 0) + others * 36;
  const lines = Array.from({ length: rows }, (_, i) => {
    const list = busy.slice(i * columns, (i + 1) * columns);
    const floors = i ? FLOOR : 0;
    return { list, floors, high: phone ? max(...list.map(highOf)) + floors : each };
  });
  const board = lines.reduce((sum, { high }) => sum + high, 0);

  // On the chart they are as large as their lanes and the scale of time allow, and smaller if that spares the page from scrolling.
  const free = (h - headline - board) / down - plate;
  const unit = clamp(min(wide / 49, (free - 14 - SCALE - NOTE) / TALL), small, 2.3);
  const head = unit * TALL + 14;
  // On a phone there is no room for a scale, and heights without one look like a mistake. There they all stand on one floor, and their paint and the words tell the time.
  const band = max(free, head + (phone ? 0 : NAMED) + NOTE) + plate;
  const note = band - plate >= HIGH_CHART ? NOTES : NOTE;

  const bays: Bay[] = [];
  const ways = phone ? 0 : max(0, rows - 2) * WAY.apart;
  const gap = BAY.gap + ways;
  const part = (inner + BAY.gap) / columns - gap;
  let y = headline;
  for (const [line, { list, floors, high }] of lines.entries()) {
    list.forEach(({ alias, ...crew }, i) => bays.push(bayOf(alias, { x: gutter + ways + i * (part + gap), y, w: part, h: high }, crew, "", rows - 1 - line, phone, floors)));
    y += high;
  }
  const left = gutter + max(0, (inner - wide * across) / 2);
  return {
    w,
    h: max(h, round(headline + board + band * down)),
    unit,
    plate,
    names,
    bands: Array.from({ length: down }, (_, i) => {
      const top = headline + board + band * i;
      const foot = top + band - plate;
      return { left: gutter, right: w - gutter, top, first: phone ? foot - note : top + head, last: foot - note, foot };
    }),
    lanes: Array.from({ length: count }, (_, i) => ({ x: left + (i % across + 0.5) * wide, w: wide, band: floor(i / across) })),
    board: busy.length ? { x: 0, y: headline, w, h: board } : null,
    bays,
  };
}

/** Height of the head of the page over an opened agent, on phones too. */
export const BAR = 48;
/** The list of everybody beside an opened agent: its width, and how high a line is. From `two` on it has two rows; `head` is the name of a group. */
export const LIST = { w: 204, head: 18, least: 26, two: 31, most: 40 };

/** Between the first line and the head of the page, and under the last one. */
const [LEDGE, FOOT] = [4, 10];
/** So many stand together. Those with news or work keep two rows where there is not enough room for two in every line. */
export type ListGroup = { count: number; news: boolean };
export type ListPlan = {
  /** Where everybody stands in the window as long as nothing is scrolled, and the name of every group. */
  lines: readonly Box[];
  heads: readonly Box[];
  /** Height of the list in the window, and of everything in it: more than that if it has to be scrolled. */
  view: number;
  whole: number;
};
/** A line for everybody. Below the least height of a line the list goes on under the window. A group without anybody has no name. */
export function planList(high: number, groups: readonly ListGroup[]): ListPlan {
  const view = max(0, high - BAR);
  const headOf = ({ count }: ListGroup) => count ? LIST.head : 0;
  const room = groups.reduce((left, group) => left - headOf(group), view - LEDGE - FOOT);
  const all = groups.reduce((sum, { count }) => sum + count, 0);
  const news = groups.reduce((sum, group) => sum + (group.news ? group.count : 0), 0);
  const each = clamp(room / max(1, all), LIST.two, LIST.most);
  const calm = clamp((room - news * each) / max(1, all - news), LIST.least, each);
  const lines: Box[] = [];
  const heads: Box[] = [];
  let y = BAR + LEDGE;
  for (const group of groups) {
    heads.push({ x: 0, y, w: LIST.w, h: headOf(group) });
    y += headOf(group);
    const h = group.news ? each : calm;
    for (let i = 0; i < group.count; i += 1, y += h) lines.push({ x: 0, y, w: LIST.w, h });
  }
  const whole = y - BAR + FOOT;
  // Sums of fractions do not make a list scroll.
  return { lines, heads, view, whole: whole - view < 1 ? view : whole };
}
/** How far the list has to be scrolled to show a line: as little as possible from `top` on, with a neighbour in sight, or without a `top` to its middle. */
export function scrollTo({ lines, view, whole }: ListPlan, index: number, top?: number) {
  const { y, h } = lines[index] ?? { y: BAR, h: 0 };
  const above = y - BAR;
  return round(clamp(top === undefined ? above + (h - view) / 2 : clamp(top, above + 2 * h + LEDGE - view, above - h - LEDGE), 0, whole - view));
}

/** Her pane gets its part of the width beside the list, and at least so much that she and her window can stand in it. */
const LEAST_PANE = 280;
export const paneWidth = (w: number, share: number) => max(LEAST_PANE, round((w - LIST.w) * share));

export type RoomPlan = {
  /** Everything about the agent, below the head of the page. */
  pane: Box;
  /** Where she stands, with her window. */
  bay: Bay;
  /** On a phone: what she does, in one line under her, and in a higher one what she has said below that. */
  line: Box | null;
  /** The turn that is being read: its question and its sums; beside her while nobody works. */
  turn: Box | null;
  /** Its steps. */
  steps: Box | null;
  /** The conversation and the other tools. */
  side: Box;
};

const TURN = 84;
/** The same in one line, on a phone that lies on its side: in windows lower than this all the rest goes to the steps. */
const TURN_LOW = 36;
const LOW = 560;
const TALL_PHONE = 640;
/** Width of the pane from which on there is room for the time of a step, and how far that moves its text to the right; in the stylesheet as well. */
export const CLOCKED = 520;
const CLOCKS = 204;
/** So much room beside whoever rests is needed for the course of a turn. */
export const COURSE = { w: 230, h: 188 };
/** Height of the stage above a conversation on a phone, and in windows not higher than `at`: there her window has just two rows, and as long as the steps are folded a single one. */
const STRIP = { usual: 118, low: 96, flat: 66, at: 480 };
/** Height of the line under her, with a row for her words below it, and with two of them. A low window needs that room for the conversation. */
export const LINE = { usual: 36, told: 60, full: 79 };
/** An opened agent. `share` is the part of the width beside the list that her pane takes from the conversation. */
export function planRoom({ w, h }: { w: number; h: number }, { alias, crew, share, portrait, unfolded }: { alias: string; crew: Crew; share: number; portrait: boolean; unfolded: boolean }): RoomPlan {
  const [x, wide] = portrait ? [0, w] : [LIST.w, paneWidth(w, share)];
  const edge = portrait ? 12 : 18;
  const alone = !crew.own && !crew.others;
  const below = (top: number, end: number, high = TURN) => ({
    turn: { x: x + edge, y: top, w: wide - 2 * edge, h: high },
    steps: { x, y: top + high, w: wide, h: max(0, end - top - high) },
  });
  if (portrait) {
    const opened = unfolded && !alone;
    const low = opened && h < LOW;
    const high = opened && !low ? round(clamp(h * 0.24 + crew.others * 36, 150, max(150, h * 0.42))) : h > STRIP.at ? STRIP.usual : opened ? STRIP.low : STRIP.flat;
    const line = { x, y: BAR + high, w: wide, h: crew.own && crew.said && !opened && h >= LOW ? h >= TALL_PHONE ? LINE.full : LINE.told : LINE.usual };
    const foot = line.y + line.h;
    const side = { x: 0, y: foot, w, h: h - foot };
    const pane = { x, y: BAR, w: wide, h: (unfolded ? h : foot) - BAR };
    const bay = strip(alias, { x: edge, y: BAR, w: wide - 2 * edge, h: high }, opened && !low ? crew : { ...crew, others: 0 });
    if (alone) {
      // The turn stands beside her, as on a wide page. When the steps are opened they only cover the conversation.
      const left = bay.girl.x + 40 * bay.girl.unit;
      return { pane, bay, line, turn: { x: left, y: BAR + 6, w: x + wide - edge - left, h: high - 12 }, steps: unfolded ? side : null, side };
    }
    if (!opened) return { pane, bay, line, turn: null, steps: null, side };
    if (low) return { pane, bay, line, ...below(foot, h, TURN_LOW), side };
    const say = crew.own && crew.said ? { x: x + edge, y: foot + 4, w: wide - 2 * edge, h: 38 } : null;
    return { pane, bay: { ...bay, say }, line, ...below(foot + (say ? 42 : 0), h), side };
  }
  const pane = { x, y: BAR, w: wide, h: h - BAR };
  const side = { x: x + wide, y: BAR, w: w - x - wide, h: h - BAR };
  const size = wide >= 560 ? "middle" : "small";
  // Those beside her get height of their own; out of the window's it would leave two rows of it.
  const beside = min(4, crew.others);
  const box = { x: x + edge, y: BAR, w: wide - 2 * edge, h: round(clamp((h - BAR) * (0.46 + 0.035 * beside), 230, 390 + 30 * beside)) };
  if (!alone) return { pane, bay: bayOf(alias, box, crew, size), line: null, ...below(box.y + box.h, h), side };
  // Nothing is said over her while she rests: the turn that is read stands beside her.
  const quiet = (high: number) => {
    const unit = min(2.7, (high - 12) / (TALL + 5), box.w * 0.3 / 62), foot = BAR + high;
    const girl = { x: box.x + 34 * unit + 4, y: foot, unit };
    // With the text of the steps below, if that does not begin under her.
    const left = max(girl.x + 40 * unit, wide >= CLOCKED ? box.x + CLOCKS : 0);
    return {
      pane, bay: { ...bayOf(alias, { ...box, h: high }, crew, size), head: { x: box.x, y: BAR, w: 0, h: 0 }, girl }, line: null, side,
      turn: { x: left, y: BAR + 10, w: box.x + box.w - left, h: high - 22 }, steps: { x, y: foot, w: wide, h: h - foot },
    };
  };
  // Where the window allows it she stays as large as at work, and the course of the turn is written down there.
  const full = quiet(round(min(264, (h - BAR) * 0.34)));
  return full.turn.w >= COURSE.w && full.turn.h >= COURSE.h ? full : quiet(196);
}

/** Above a conversation on a phone: no words over her, they stand below. The others take the whole width, like on the wall. */
function strip(alias: string, box: Box, { own, others }: Crew): Bay {
  const { x, y, w, h } = box;
  // A single row still needs a window 62 pixels high; in a lower one its letters are left out.
  const [over, under] = h < STRIP.low ? [1, 3] : h < STRIP.usual ? [4, 8] : [9, 11];
  const { high, ...crowd } = rowsIn({ x, y: y + over, w, h: max(SHORT, h - 128) }, others, 30, 36);
  const top = y + over + (high ? high + 8 : 0);
  const unit = min((y + h - top - 1) / HIGH, w * 0.38 / 70);
  const left = x + 70 * unit;
  return {
    alias, size: "small", box, row: 0, head: { x, y, w: 0, h: 0 }, lines: 2, girl: { x: x + 33 * unit, y: y + h, unit }, dial: null, say: null, steps: null,
    window: own ? { x: left, y: top, w: x + w - left, h: y + h - under - top } : null, ...crowd,
  };
}
