import { DEFAULT_CHAT_TYPOGRAPHY } from "../theme/chatTypography";
import { builtinLibrary, contrastRatio, normalizeColor, resolveAppearance, THEME_TOKENS } from "../theme/resolveAppearance";
import type { ResolvedAppearance, UiTheme } from "../theme/types";
import type { HouseScheme } from "./art/schemes";
import { atLightness, chroma, hue, hueDistance, mix, oklab, toHex } from "./color";

/*
 * The chat, Git, file, terminal and settings screens inside a room read the app's theme tokens. The
 * room re-dyes a finished preset for them: greys move onto the room's own ink and paper, the
 * preset's accent becomes the dye of the agent's robe, and everything that carries meaning keeps its
 * colour.
 */

/** Colours beside the picture of a room. */
export type RoomColors = {
  /** Behind the picture and the list of steps: the sky the house stands in. */
  wall: string;
  /** The surface texts are read on. */
  paper: string;
  /** Raised one step above the paper: cards, menus. */
  raised: string;
  ink: string;
  faint: string;
  /** The robe's dye as an accent that is legible on the paper, and the text on top of it. */
  accent: string;
  accentText: string;
  /** A letter: every message to the agent is one. */
  letter: string;
  letterInk: string;
};

export function roomColors(dye: string, scheme: HouseScheme): RoomColors {
  if (scheme === "day") {
    return {
      wall: "#e8dcc0",
      paper: "#f5edda",
      raised: "#fbf6ea",
      ink: "#2a1c18",
      faint: "#665549",
      accent: oklab(dye).l > 0.44 ? atLightness(dye, 0.44) : dye,
      accentText: "#fdf6e4",
      letter: "#fffaf0",
      letterInk: "#2a1c18",
    };
  }
  return {
    wall: "#0d1430",
    paper: "#121a38",
    raised: "#1a2348",
    ink: "#efe5cb",
    faint: "#aca58d",
    accent: atLightness(dye, 0.77, 0.085),
    accentText: "#0d1430",
    letter: "#eadfc2",
    letterInk: "#2a1c18",
  };
}

/** Presets that are flat, mostly grey and have a single accent, by scheme. */
const BASE_THEME: Record<HouseScheme, string> = {
  day: "theme_7b6e1d3a4c5f708192a3b4c5d6e7f809",
  night: "theme_8c7d2e4b5a6f8192a3b4c5d6e7f8091a",
};

/** Colours that say something of their own: status, diffs, syntax, terminal, identities. */
const MEANINGFUL = /^(?:status|feedback|usage|diff|terminal|identity|entropy|lan|pluginTree|notification|access|login|overlay|shadow|media|admin\.log|button\.(?:danger|warning)|control\.danger|editor\.(?:syntax|diagnostic|breakpoint|search|completion)|fileTree\.(?:git|folder|codeIcon)|fileList)/;

function withAlphaOf(hex: string, source: string) {
  return `${hex}${source.slice(7)}`;
}

/** Fixed places of the room; the rest follows from the preset's lightness. */
function anchors(room: RoomColors): Record<string, string> {
  return {
    canvas: room.wall,
    "canvas.top": room.wall,
    "canvas.bottom": room.wall,
    "surface.base": room.paper,
    "surface.strong": room.raised,
    "surface.muted": mix(room.paper, room.ink, 0.045),
    "surface.subtle": mix(room.paper, room.ink, 0.03),
    "text.primary": room.ink,
    "text.muted": room.faint,
    accent: room.accent,
    "accent.strong": mix(room.accent, room.ink, 0.2),
    "accent.foreground": room.accentText,
    "workbench.panel": room.paper,
    "workbench.panelElevated": room.raised,
    "workbench.titlebar": room.paper,
    "workbench.sidebar": room.paper,
    "workbench.statusbar": room.paper,
    "workbench.shell": room.wall,
    "editor.background": room.raised,
    "editor.gutterBackground": room.raised,
    "code.background": mix(room.paper, room.ink, 0.06),
    // The terminal's own colours come from a preset of the same lightness.
    "terminal.background": room.raised,
    "terminal.cursorAccent": room.raised,
    "chat.userText": room.letterInk,
    "chat.userBackground": room.letter,
    "chat.userBorder": mix(room.letter, room.letterInk, 0.35),
    "chat.userMarkdownSoft": mix(room.letter, room.letterInk, 0.1),
    "chat.userMarkdownOutline": mix(room.letter, room.letterInk, 0.45),
    "chat.userMarkdownBorder": mix(room.letter, room.letterInk, 0.3),
  };
}

/** The preset is legible on its own paper; on the room's some colours have to move a little away from it. */
function legible(color: string, backgrounds: readonly string[], least: number, canvas: string) {
  const start = oklab(color);
  let next = color;
  for (const background of backgrounds) {
    const step = start.l < oklab(background).l ? -0.01 : 0.01;
    for (let { l } = oklab(next); contrastRatio(next, background, canvas) < least && l > 0 && l < 1;) {
      l = Math.min(1, Math.max(0, l + step));
      next = withAlphaOf(toHex({ ...start, l }), color);
    }
  }
  return next;
}

const cache = new Map<string, ResolvedAppearance>();

export function houseAppearance(dye: string, scheme: HouseScheme): ResolvedAppearance {
  const key = `${scheme}:${dye}`;
  const cached = cache.get(key);
  if (cached) return cached;

  const base = builtinLibrary().themes.find((theme) => theme.id === BASE_THEME[scheme])!;
  const colors = resolveAppearance(base).colors;
  const room = roomColors(dye, scheme);
  const ink = oklab(colors["text.primary"]).l;
  const paper = oklab(colors["surface.base"]).l;
  const accent = oklab(colors.accent);
  const accentHue = hue(accent);
  const fixed = anchors(room);

  const redye = (value: string) => {
    const color = oklab(value);
    // 0 is the ink and 1 the paper of the preset; the preset's contrast carries over as is.
    const place = Math.min(1, Math.max(0, (color.l - ink) / (paper - ink)));
    if (chroma(color) < 0.035) return mix(room.ink, room.paper, place);
    if (hueDistance(hue(color), accentHue) > 32) return value.slice(0, 7);
    const tint = (color.l - accent.l) / (paper - accent.l);
    return tint >= 0
      ? mix(room.accent, room.paper, Math.min(1, tint))
      : mix(room.accent, room.ink, Math.min(1, -tint));
  };

  const overrides: Record<string, string> = {};
  for (const token of THEME_TOKENS) {
    const value = colors[token.key];
    const next = fixed[token.key] ?? (MEANINGFUL.test(token.key) ? value.slice(0, 7) : redye(value));
    overrides[token.key] = normalizeColor(withAlphaOf(next, fixed[token.key] ? "#000000FF" : value), token.allowAlpha)!;
  }
  for (const { key: token, contrastAgainst, minContrast, allowAlpha } of THEME_TOKENS) {
    if (!contrastAgainst || !minContrast) continue;
    const backgrounds = [contrastAgainst].flat().map((name) => overrides[name]);
    overrides[token] = normalizeColor(legible(overrides[token], backgrounds, minContrast, overrides.canvas), allowAlpha)!;
  }

  const theme: UiTheme = {
    ...base,
    id: `house-${scheme}`,
    name: "灯影",
    appearance: {
      ...base.appearance,
      typography: DEFAULT_CHAT_TYPOGRAPHY,
      colors: { scheme: scheme === "day" ? "light" : "dark", overrides },
      material: { shape: "sharp", glass: "none", glow: "none", depth: "flat" },
      illustrations: {
        ...base.appearance.illustrations,
        opacity: 0,
        surfaces: { workbench: false, adminCenter: false, agentManager: false },
      } as UiTheme["appearance"]["illustrations"],
    },
  };
  const appearance = resolveAppearance(theme);
  cache.set(key, appearance);
  return appearance;
}

/** Colours the house's own stylesheet uses, as custom properties. */
export function roomProperties(dye: string, scheme: HouseScheme): Record<string, string> {
  const room = roomColors(dye, scheme);
  return {
    "--house-wall": room.wall,
    "--house-paper": room.paper,
    "--house-raised": room.raised,
    "--house-ink": room.ink,
    "--house-faint": room.faint,
    "--house-accent": room.accent,
    "--house-accent-text": room.accentText,
    "--house-letter": room.letter,
    "--house-letter-ink": room.letterInk,
    // Leather and paper are cut straight, and so is everything next to them.
    ...Object.fromEntries(["control", "chip", "card", "panel", "overlay", "bubble", "sm", "md", "lg", "xl"].map((name) => [`--radius-${name}`, "0px"])),
  };
}
