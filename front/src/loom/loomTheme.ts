import { DEFAULT_CHAT_TYPOGRAPHY } from "../theme/chatTypography";
import { builtinLibrary, contrastRatio, normalizeColor, resolveAppearance, THEME_TOKENS } from "../theme/resolveAppearance";
import type { ResolvedAppearance, UiTheme } from "../theme/types";
import { chroma, hue, hueDistance, mix, oklab, toHex } from "./color";
import { roomColors, type LoomScheme, type RoomColors } from "./dyes";

/*
 * The chat, Git, file, terminal and settings screens inside a room read the app's theme tokens. The
 * room re-dyes a finished preset for them: greys move onto the room's own ink and paper, the
 * preset's accent becomes the agent's dye, and everything that carries meaning keeps its colour.
 */

/** Presets that are flat, mostly grey and have a single accent, by scheme. */
const BASE_THEME: Record<LoomScheme, string> = {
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
    // Terminal output is printed on the paper behind the cloth; its colours come from a preset of the same lightness.
    "terminal.background": room.raised,
    "terminal.cursorAccent": room.raised,
    "chat.userText": room.cardInk,
    "chat.userBackground": room.card,
    "chat.userBorder": mix(room.card, room.cardInk, 0.35),
    "chat.userMarkdownSoft": mix(room.card, room.cardInk, 0.1),
    "chat.userMarkdownOutline": mix(room.card, room.cardInk, 0.45),
    "chat.userMarkdownBorder": mix(room.card, room.cardInk, 0.3),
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

export function loomAppearance(dye: string, scheme: LoomScheme): ResolvedAppearance {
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
    id: `loom-${scheme}`,
    name: "经纬",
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

/** Colours the loom's own stylesheet uses, as custom properties. */
export function roomProperties(dye: string, scheme: LoomScheme): Record<string, string> {
  const room = roomColors(dye, scheme);
  return {
    "--loom-wall": room.wall,
    "--loom-paper": room.paper,
    "--loom-raised": room.raised,
    "--loom-ink": room.ink,
    "--loom-faint": room.faint,
    "--loom-accent": room.accent,
    "--loom-accent-text": room.accentText,
    "--loom-card": room.card,
    "--loom-card-ink": room.cardInk,
    // Cloth is cut straight, and so is everything next to it.
    ...Object.fromEntries(["control", "chip", "card", "panel", "overlay", "bubble", "sm", "md", "lg", "xl"].map((name) => [`--radius-${name}`, "0px"])),
  };
}
