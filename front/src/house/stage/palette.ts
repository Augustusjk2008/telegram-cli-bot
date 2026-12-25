import { contrastRatio } from "../../theme/resolveAppearance";
import type { ResolvedAppearance } from "../../theme/types";
import type { Tone } from "../sheet/orders";

/** The colours of a pane: those of the terminal, the diffs and the status texts of the account's theme. */
export type Palette = {
  light: boolean;
  bg: string;
  fg: string;
  /** Windows and boxes inside a pane. */
  panel: string;
  muted: string;
  border: string;
  cursor: string;
  accent: string;
  accentText: string;
  red: string;
  green: string;
  yellow: string;
  blue: string;
  magenta: string;
  cyan: string;
  add: string;
  addBg: string;
  del: string;
  delBg: string;
  /** Lines and words of whoever cannot go on before somebody has answered, and the signal for it with what stands on it. */
  warn: string;
  alarm: string;
  alarmText: string;
};

/** The least contrast of anything that is read, and of the numbers on a bar, which are read from further away. */
const READABLE = 4.5;
const CLEAR = 7;
/** The same for a mark without letters. */
const SEEN = 3;
/** The yellow of a warning sign. */
const SIGNAL = "#f2d648";

const parts = (hex: string) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));

/** Between two opaque colours. */
export function mix(from: string, to: string, share: number) {
  const [a, b] = [parts(from), parts(to)];
  return `#${a.map((value, i) => Math.round(value + (b[i] - value) * share).toString(16).padStart(2, "0")).join("")}`;
}

/** The hue of a colour in full strength, and only as light as it has to be. */
function lit(hex: string, fits: (color: string) => boolean) {
  const [r, g, b] = parts(hex).map((part) => part / 255);
  const [most, least] = [Math.max(r, g, b), Math.min(r, g, b)];
  const wide = most - least;
  const hue = !wide ? 0 : most === r ? (g - b) / wide + 6 : most === g ? (b - r) / wide + 2 : (r - g) / wide + 4;
  const at = (light: number) => {
    const strong = (wide ? 0.9 : 0) * Math.min(light, 1 - light);
    const part = (n: number) => { const k = (n + hue * 2) % 12; return Math.round(255 * (light - strong * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, "0"); };
    return `#${part(0)}${part(8)}${part(4)}`;
  };
  let light = (most + least) / 2;
  while (light < 1 && !fits(at(light))) light += 0.02;
  return at(Math.min(1, light));
}

/** A colour as the eye sees it: how light, how red or green, how yellow or blue (CIE Lab). */
function lab(hex: string) {
  const [r, g, b] = parts(hex).map((part) => part / 255).map((part) => part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4);
  const [x, y, z] = [(0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b, (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089].map((part) => part > 0.008856 ? Math.cbrt(part) : 7.787 * part + 16 / 116);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
function unlab(l: number, a: number, b: number) {
  const middle = (l + 16) / 116;
  const [x, y, z] = [middle + a / 500, middle, middle - b / 200].map((part) => part > 0.2069 ? part ** 3 : (part - 16 / 116) / 7.787);
  const [u, w] = [x * 0.9505, z * 1.089];
  return `#${[3.2406 * u - 1.5372 * y - 0.4986 * w, -0.9689 * u + 1.8758 * y + 0.0415 * w, 0.0557 * u - 0.204 * y + 1.057 * w].map((part) => {
    const value = part <= 0.0031308 ? part * 12.92 : 1.055 * part ** (1 / 2.4) - 0.055;
    return Math.round(255 * Math.min(1, Math.max(0, value))).toString(16).padStart(2, "0");
  }).join("")}`;
}
/** How different two colours look. Two thin strokes closer together than `APART` nobody tells apart at a glance. */
export const distance = (one: string, other: string) => { const [a, b] = [lab(one), lab(other)]; return Math.hypot(...a.map((part, i) => part - b[i])); };
export const APART = 26;
/** Work and failure stand side by side as two filled tags, so they need more. */
export const OPPOSED = 34;
const alike = (one: string, other: string) => distance(one, other) < APART;

/** The colour, turned on the wheel by as little as it takes to be `least` away from all the others. `reads` says whether it is still seen on the paper. A mark is only turned towards the yellow, and may become a little lighter, or an orange looks brown. */
function apart(color: string, others: readonly string[], light: boolean, reads: (color: string) => boolean, least = APART, mark = false) {
  const far = (it: string) => Math.min(...others.map((other) => distance(it, other)));
  if (far(color) >= least) return color;
  const [l, a, b] = lab(color);
  const [strong, hue] = [Math.hypot(a, b), Math.atan2(b, a)];
  let best = color;
  for (let turn = 3; turn <= 75; turn += 3) {
    for (const way of mark ? [1] : [1, -1]) {
      const at = hue + way * turn * Math.PI / 180;
      let bright = mark && light ? l + 8 : l;
      while (bright > 0 && bright < 100 && !reads(unlab(bright, strong * Math.cos(at), strong * Math.sin(at)))) bright += light ? -1 : 1;
      const turned = unlab(bright, strong * Math.cos(at), strong * Math.sin(at));
      if (far(turned) > far(best)) best = turned;
    }
    if (far(best) >= least) return best;
  }
  return best;
}

export function paletteOf({ scheme, colors }: Pick<ResolvedAppearance, "scheme" | "colors">): Palette {
  const light = scheme === "light";
  const bg = colors["terminal.background"].slice(0, 7);
  const fg = colors["terminal.foreground"].slice(0, 7);
  const panel = mix(bg, fg, light ? 0.035 : 0.055);
  // A theme matches its colours to its pages; on the terminal some are too faint to be read and move towards its text.
  const ink = (key: string) => {
    const color = colors[key].slice(0, 7);
    let share = 0;
    while (share < 1 && Math.min(contrastRatio(mix(color, fg, share), panel), contrastRatio(mix(color, fg, share), bg)) < READABLE) share += 0.05;
    return mix(color, fg, Math.min(1, share));
  };
  const accent = ink("accent");
  const onAccent = colors["accent.foreground"].slice(0, 7);
  const reads = (least: number) => (color: string) => Math.min(contrastRatio(color, panel), contrastRatio(color, bg)) >= least;
  // The states have to differ at a glance, but some themes give two of them nearly the same colour. The one of work is that of the theme.
  const red = apart(ink("terminal.red"), [accent], light, reads(READABLE), OPPOSED);
  const green = apart(ink("terminal.green"), [accent], light, reads(READABLE));
  // Where a theme has one amber for work and for a warning, waiting goes towards the red, or to a bright yellow, and where that is too close to one of them it takes the blue of the theme.
  const warn = ink("status.warning.text");
  const blue = ink("terminal.blue");
  const free = (color: string) => Math.min(...[accent, red, green].map((other) => distance(color, other)));
  const [warm] = [mix(warn, red, 0.55), SIGNAL].filter(reads(READABLE)).sort((a, b) => free(b) - free(a));
  const waits = !alike(warn, accent) ? warn : warm && free(warm) >= OPPOSED ? warm : free(blue) > free(warn) ? blue : warn;
  const alarm = light ? lit(waits, (color) => contrastRatio(fg, color) >= CLEAR) : waits;
  // Where the cursor is red in a theme, thinking and typing would look like a failure.
  const cursor = colors["terminal.cursor"].slice(0, 7);
  return {
    light,
    bg,
    fg,
    panel,
    muted: ink("text.muted"),
    border: colors["border.strong"],
    cursor: alike(cursor, accent) ? cursor : apart(cursor, [red], light, reads(SEEN), APART, true),
    accent,
    // Where the accent has moved, its own text may no longer fit, but the background always does.
    accentText: contrastRatio(onAccent, accent) < READABLE ? bg : onAccent,
    red,
    green,
    yellow: ink("terminal.yellow"),
    blue,
    magenta: ink("terminal.magenta"),
    cyan: ink("terminal.cyan"),
    add: ink("diff.added.text"),
    addBg: colors["diff.added.background"],
    del: ink("diff.deleted.text"),
    delBg: colors["diff.deleted.background"],
    warn: waits,
    alarm,
    alarmText: light ? fg : bg,
  };
}

/** Whoever has lost her paint is drawn in the blue of the theme on paper, deepened with its ink, and on a dark ground in silver; `bare` if nothing is left but the pattern. */
export const penOf = ({ light, fg, blue, muted }: Palette, bare: boolean) => light ? mix(blue, fg, bare ? 0.45 : 0.6) : mix(muted, fg, bare ? 0.6 : 0.8);

/** A window lies on the paper like a card: whiter than it on a light page, a little lighter on a dark one. */
export const cardOf = ({ light, bg, fg }: Pick<Palette, "light" | "bg" | "fg">) => light ? mix(bg, "#ffffff", 0.55) : mix(bg, fg, 0.045);

/** The grounds that lines of a window can have, and how far their colours go back towards them. */
const GROUNDS = {
  add: ({ addBg }: Palette, card: string) => [over(addBg, card), 0],
  /** Struck out. */
  del: ({ delBg }: Palette, card: string) => [over(delBg, card), 0.2],
  /** One of them after the other is lit while she reads. */
  read: ({ accent }: Palette, card: string) => [mix(card, accent, LIT), 0],
  /** What was there before. */
  past: (_: Palette, card: string) => [card, 0.32],
} satisfies Record<string, (palette: Palette, card: string) => [string, number]>;
export const LIT = 0.13;
/** A colour that lets something through, on an opaque one. */
const over = (color: string, ground: string) => mix(ground, color.slice(0, 7), color.length > 7 ? parseInt(color.slice(7, 9), 16) / 255 : 1);

const suited = new WeakMap<Palette, Partial<Record<keyof typeof GROUNDS, Palette>>>();
/** The same colours for a line with another ground: they may go back towards it, but nothing that is meant to be read becomes too faint. */
export function suit(palette: Palette, line: keyof typeof GROUNDS): Palette {
  const known = suited.get(palette) ?? {};
  suited.set(palette, known);
  if (known[line]) return known[line];
  const [ground, back] = GROUNDS[line](palette, cardOf(palette));
  const fit = (color: string) => {
    const reads = (ink: string) => contrastRatio(ink, ground) >= READABLE;
    let share = 0;
    while (share < 1 && !reads(mix(color, palette.fg, share))) share += 0.05;
    const strong = mix(color, palette.fg, Math.min(1, share));
    let away = back;
    while (away > 0 && !reads(mix(strong, ground, away))) away -= 0.04;
    return mix(strong, ground, Math.max(0, away));
  };
  const { fg, muted, accent, red, green, yellow, blue, magenta, cyan, add, del, warn } = palette;
  return known[line] = {
    ...palette, fg: fit(fg), muted: fit(muted), accent: fit(accent), red: fit(red), green: fit(green), yellow: fit(yellow),
    blue: fit(blue), magenta: fit(magenta), cyan: fit(cyan), add: fit(add), del: fit(del), warn: fit(warn),
  };
}

/** How far the bar over a window goes back while it is only about what was there last. */
const FADED = 0.2;
const bars = new WeakMap<Palette, Map<boolean, ReturnType<typeof makeBar>>>();
/** The bars over a window and over the page: ink on light paper, a shade beside the ground on a dark one. */
export function barOf(palette: Palette, faded = false) {
  const made = bars.get(palette) ?? new Map<boolean, ReturnType<typeof makeBar>>();
  bars.set(palette, made);
  const bar = made.get(faded) ?? makeBar(palette, faded ? FADED : 0);
  made.set(faded, bar);
  return bar;
}

function makeBar({ light, bg, fg, accent, green, red }: Palette, back: number) {
  const text = light ? mix(bg, "#ffffff", 0.4) : fg;
  const ground = mix(light ? mix(fg, "#000000", 0.08) : mix(bg, fg, 0.14), bg, back);
  const head = light ? ground : mix(bg, "#000000", 0.42);
  // What is dark enough for paper would be dull on ink.
  const lifted = (color: string, least = CLEAR) => {
    const fits = (it: string) => Math.min(contrastRatio(it, ground), contrastRatio(it, head)) >= least;
    return fits(color) ? color : lit(color, fits);
  };
  return { ground, head, text, muted: mix(text, ground, 0.34), work: lifted(accent), good: lifted(green), bad: lifted(red, 5.5) };
}

/** What a tone looks like on the paper. */
export function toneColor({ accent, warn, green, red, fg, muted }: Palette, tone: Tone) {
  return { work: accent, plea: warn, answer: green, failed: red, rest: fg, sleep: muted, away: muted }[tone];
}

/** The same colours for the stylesheet, so that a picture and what stands around it never differ. */
export function paneVariables(palette: Palette): Record<string, string> {
  const { bg, fg, muted, cursor, accent, accentText, red, green, yellow, blue, magenta, cyan, add, del, warn, alarm, alarmText } = palette;
  const { head, text, muted: label, work, good, bad } = barOf(palette);
  const colors = { bg, fg, muted, cursor, accent, "accent-text": accentText, red, green, yellow, blue, magenta, cyan, add, del, warn, alarm, "alarm-text": alarmText, card: cardOf(palette) };
  return {
    ...Object.fromEntries(Object.entries(colors).map(([name, value]) => [`--pane-${name}`, value])),
    ...Object.fromEntries(Object.entries({ head, text, muted: label, work, good, bad }).map(([name, value]) => [`--bar-${name}`, value])),
  };
}
