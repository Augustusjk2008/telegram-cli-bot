import { contrastRatio } from "../../theme/resolveAppearance";
import type { ResolvedAppearance } from "../../theme/types";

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
  warn: string;
  /** Round the white edge of a sticker, on paper that is as light as the edge. */
  cut?: string;
};

/** The least contrast of anything that is read. */
const READABLE = 4.5;

const parts = (hex: string) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));

/** Between two opaque colours. */
export function mix(from: string, to: string, share: number) {
  const [a, b] = [parts(from), parts(to)];
  return `#${a.map((value, i) => Math.round(value + (b[i] - value) * share).toString(16).padStart(2, "0")).join("")}`;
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
  return {
    light,
    bg,
    fg,
    panel,
    muted: ink("text.muted"),
    border: colors["border.strong"],
    cursor: colors["terminal.cursor"],
    accent,
    // Where the accent has moved, its own text may no longer fit, but the background always does.
    accentText: contrastRatio(onAccent, accent) < READABLE ? bg : onAccent,
    red: ink("terminal.red"),
    green: ink("terminal.green"),
    yellow: ink("terminal.yellow"),
    blue: ink("terminal.blue"),
    magenta: ink("terminal.magenta"),
    cyan: ink("terminal.cyan"),
    add: ink("diff.added.text"),
    addBg: colors["diff.added.background"],
    del: ink("diff.deleted.text"),
    delBg: colors["diff.deleted.background"],
    warn: ink("status.warning.text"),
    cut: light ? colors["terminal.brightBlack"].slice(0, 7) : undefined,
  };
}

/** The same colours for the stylesheet, so that a picture and what stands around it never differ. */
export function paneVariables(palette: Palette): Record<string, string> {
  const { bg, fg, muted, cursor, accent, accentText, red, green, yellow, blue, magenta, cyan, add, del, warn } = palette;
  const colors = { bg, fg, muted, cursor, accent, "accent-text": accentText, red, green, yellow, blue, magenta, cyan, add, del, warn };
  return Object.fromEntries(Object.entries(colors).map(([name, value]) => [`--pane-${name}`, value]));
}
