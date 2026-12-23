import type { MachineKind, PastimeKind, ShelfKind, WindowKind } from "./art/furniture";
import type { Face, Hat, Look, Motif } from "./art/puppet";
import type { Household } from "./stage/plan";

/*
 * Who lives in which room. Every agent has a place number; its place in the house, its face, its robe
 * and its furniture follow from that number, so an agent looks the same on every screen and never
 * like the ones next door.
 */

type Robe = Pick<Look, "dye" | "trim" | "sash">;

const ROBES: readonly Robe[] = [
  { dye: "#2c6e8f", trim: "#e9b14a", sash: "#c22a1e" },
  { dye: "#c8382a", trim: "#2f7d5a", sash: "#e9b14a" },
  { dye: "#3f7a4c", trim: "#e9b14a", sash: "#26121a" },
  { dye: "#6a3f6b", trim: "#e9b14a", sash: "#2f7d5a" },
  { dye: "#c9861f", trim: "#2c5f8f", sash: "#c22a1e" },
  { dye: "#1f6a66", trim: "#c22a1e", sash: "#e9b14a" },
  { dye: "#a8324a", trim: "#34508c", sash: "#e9b14a" },
  { dye: "#34508c", trim: "#e9b14a", sash: "#c22a1e" },
  { dye: "#8a4f26", trim: "#2f7d5a", sash: "#e9b14a" },
  { dye: "#6f7430", trim: "#c22a1e", sash: "#26121a" },
  { dye: "#4a5568", trim: "#d9792c", sash: "#e9b14a" },
  { dye: "#d9632c", trim: "#1f6a66", sash: "#26121a" },
];

const PERSONS: readonly [Face, Hat][] = [
  ["youth", "scholar"], ["lady", "bun"], ["elder", "official"], ["youth", "knot"], ["lady", "phoenix"], ["elder", "lotus"],
  ["youth", "straw"], ["child", "buns"], ["youth", "official"], ["elder", "scholar"], ["youth", "crown"],
];

const MOTIFS: readonly Motif[] = ["round", "blossom", "cloud", "scale"];
const SHELVES: readonly ShelfKind[] = ["books", "curios", "scrolls", "drawers"];
const WINDOWS: readonly WindowKind[] = ["moon", "ice", "begonia", "fan"];
const MACHINES: readonly MachineKind[] = ["mill", "spindle", "water", "type"];
const PASTIMES: readonly PastimeKind[] = ["zither", "tea", "go", "bonsai", "bird", "fish"];

const turn = <T,>(list: readonly T[], index: number) => list[index % list.length];

export function householdAt(place: number): Household {
  const [face, hat] = turn(PERSONS, place);
  // The same face comes back in another robe, and the same shelf beside another window.
  const round = Math.floor(place / 4);
  return {
    look: { face, hat, ...turn(ROBES, place), motif: turn(MOTIFS, place + round) },
    shelf: turn(SHELVES, place),
    window: turn(WINDOWS, place + round),
    machine: turn(MACHINES, place + round * 2 + Math.floor(place / 8)),
    pastime: turn(PASTIMES, place + round),
    picture: place % 6,
    cat: place % 3 === 0,
    seed: place * 13 + 5,
    mirrored: place % 2 === 1,
  };
}

/** A child agent wears the hat of its tier; the rest tells it from the others of the team. */
const TIER_HATS: Record<string, Hat> = { low: "kerchief", medium: "scholar", high: "official", professional: "crown" };
const HELPER_FACES: readonly Face[] = ["youth", "lady", "elder"];

export function helperLook(id: string, tier: string): Look {
  const number = [...id].reduce((sum, char) => (sum * 31 + char.charCodeAt(0)) >>> 0, 7);
  const hat = TIER_HATS[tier] ?? "kerchief";
  // Only a kerchief goes with a lady's hair.
  const face = hat === "kerchief" ? turn(HELPER_FACES, number) : number % 3 ? "youth" : "elder";
  return { face, hat, ...turn(ROBES, number >>> 3), motif: turn(MOTIFS, number >>> 2) };
}

const STORAGE_KEY = "house:places:v1";

function readPlaces(): Record<string, number> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    return value && typeof value === "object" ? value as Record<string, number> : {};
  } catch {
    return {};
  }
}

/**
 * Gives every agent a place and keeps it, because people learn agents by where they live and what
 * they wear. New ones take the first free place, in the order of the host. The place of an agent that
 * is not in the list stays reserved: another account of this browser may see it.
 */
export function assignPlaces(aliases: readonly string[]): Map<string, number> {
  const stored = readPlaces();
  const taken = new Set(Object.values(stored));
  const places = new Map<string, number>();
  let next = 0;
  for (const alias of aliases) {
    let place = Object.hasOwn(stored, alias) ? stored[alias] : -1;
    if (!Number.isInteger(place) || place < 0) {
      while (taken.has(next)) next += 1;
      place = next;
      taken.add(place);
    }
    places.set(alias, place);
  }
  if (aliases.some((alias) => stored[alias] !== places.get(alias))) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...stored, ...Object.fromEntries(places) }));
    } catch {
      // Without storage the same agents still get the same places.
    }
  }
  return places;
}
