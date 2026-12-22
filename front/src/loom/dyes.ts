import { atLightness, hexToRgb, oklab } from "./color";
import { WEFT_YARNS, type StepKind, type WeftYarn } from "./weave/draft";
import type { Rgb } from "./weave/renderer";

export type LoomScheme = "day" | "night";

export type Dye = { name: string; hex: string };

/** The vat of every agent. Warps are dyed, and the room takes the same colour as its accent. */
export const DYES: readonly Dye[] = [
  { name: "靛青", hex: "#1d3d63" },
  { name: "绛紫", hex: "#5a2438" },
  { name: "松绿", hex: "#23483f" },
  { name: "玄墨", hex: "#2a2b34" },
  { name: "赭石", hex: "#6b3b24" },
  { name: "石青", hex: "#1d5f78" },
  { name: "黛紫", hex: "#463a72" },
  { name: "橄榄", hex: "#5f6130" },
  { name: "藏蓝", hex: "#25305c" },
  { name: "藕荷", hex: "#6f4350" },
  { name: "苔绿", hex: "#3c5236" },
  { name: "秋香", hex: "#7a5a2a" },
];

const UNDYED = "#e9e4d6";

export const YARNS: Record<Exclude<WeftYarn, "ground">, string> = {
  read: "#c3d9e0",
  run: "#e6a92c",
  edit: "#e2492b",
  web: "#7fbc9b",
  team: "#cf9fc6",
  say: "#efe9da",
  selvedge: UNDYED,
};

/** What each weave stands for, in the words the rest of the app uses. */
export const STEP_NAMES: Record<StepKind, string> = {
  read: "查看",
  run: "运行",
  edit: "修改",
  web: "联网",
  team: "协作",
  say: "说明",
};

/** Colours of one piece of cloth and the light it hangs in, ready for the renderer. */
export type ClothColors = { dye: Rgb; undyed: Rgb; yarns: readonly Rgb[]; lamp: Rgb };

/** At night the cloth is seen by lamplight: a little darker, and warmer. */
const LAMPS: Record<LoomScheme, Rgb> = { day: [1, 1, 1], night: [0.86, 0.77, 0.66] };

const clothCache = new Map<string, ClothColors>();

export function clothColors(dye: string, scheme: LoomScheme): ClothColors {
  const key = `${scheme}:${dye}`;
  let colors = clothCache.get(key);
  if (!colors) {
    colors = {
      dye: hexToRgb(dye),
      undyed: hexToRgb(UNDYED),
      // The ground weft is the warp's own dye, one bath darker.
      yarns: WEFT_YARNS.map((yarn) => yarn === "ground"
        ? hexToRgb(dye).map((channel) => Math.round(channel * 0.74)) as unknown as Rgb
        : hexToRgb(YARNS[yarn])),
      lamp: LAMPS[scheme],
    };
    clothCache.set(key, colors);
  }
  return colors;
}

/** Colours of the room around the cloth. */
export type RoomColors = {
  /** The wall the cloth hangs on. */
  wall: string;
  /** The surface texts are read on. */
  paper: string;
  /** Raised one step above the paper: cards, menus. */
  raised: string;
  ink: string;
  faint: string;
  /** The dye as an accent that is legible on the paper, and the text on top of it. */
  accent: string;
  accentText: string;
  /** Pasteboard of the punched cards. */
  card: string;
  cardInk: string;
};

export function roomColors(dye: string, scheme: LoomScheme): RoomColors {
  if (scheme === "day") {
    const accent = oklab(dye).l > 0.44 ? atLightness(dye, 0.44) : dye;
    return {
      wall: "#d5dee1",
      paper: "#eff3f3",
      raised: "#fafcfb",
      ink: "#191b22",
      faint: "#515c66",
      accent,
      accentText: "#f6f4ec",
      card: "#e8dfc4",
      cardInk: "#26221a",
    };
  }
  return {
    wall: "#14161b",
    paper: "#1b1e24",
    raised: "#23272e",
    ink: "#dde3e4",
    faint: "#98a3a9",
    accent: atLightness(dye, 0.76, 0.075),
    accentText: "#14161b",
    card: "#453e30",
    cardInk: "#ece6d4",
  };
}

const DYE_STORAGE_KEY = "loom:dyes:v1";

function readStoredDyes(): Record<string, number> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(DYE_STORAGE_KEY) || "{}");
    return value && typeof value === "object" ? value as Record<string, number> : {};
  } catch {
    return {};
  }
}

/**
 * Gives every agent a dye and keeps it, because people learn agents by colour. New ones take the
 * least used dye; starting from the alias makes two fresh browsers agree.
 */
export function assignDyes(aliases: readonly string[]): Map<string, Dye> {
  const stored = readStoredDyes();
  const uses = DYES.map(() => 0);
  const assigned = new Map<string, number>();
  for (const alias of aliases) {
    const index = stored[alias];
    if (Number.isInteger(index) && index >= 0 && index < DYES.length) {
      assigned.set(alias, index);
      uses[index] += 1;
    }
  }
  const fresh = aliases.filter((alias) => !assigned.has(alias)).sort();
  for (const alias of fresh) {
    const start = [...alias].reduce((sum, char) => (sum * 31 + char.charCodeAt(0)) >>> 0, 7) % DYES.length;
    const fewest = Math.min(...uses);
    let index = start;
    while (uses[index] > fewest) index = (index + 1) % DYES.length;
    assigned.set(alias, index);
    uses[index] += 1;
  }
  if (fresh.length > 0) {
    try {
      localStorage.setItem(DYE_STORAGE_KEY, JSON.stringify({ ...stored, ...Object.fromEntries(assigned) }));
    } catch {
      // Without storage the same aliases still get the same dyes.
    }
  }
  return new Map([...assigned].map(([alias, index]) => [alias, DYES[index]]));
}
