import type { GirlId } from "./girls/girl";

/*
 * Who is who. The girl belongs to the CLI, her clothes and her place on the wall to the agent, and
 * both stay the same in this browser, because people learn agents by where they are and how they look.
 */

const GIRLS: Record<string, GirlId> = { claude: "claude", codex: "codex", codex_server: "codex", opencode: "opencode", deepseek: "deepseek", antigravity: "antigravity" };

export function girlOf(cliType: string | undefined): GirlId {
  return GIRLS[cliType ?? ""] ?? "claude";
}

/** The same number for the same name: a helper keeps her clothes from task to task. */
export function numberOf(name: string) {
  return [...name].reduce((sum, char) => (sum * 31 + char.charCodeAt(0)) >>> 0, 7) % 80 + 1;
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

/** The names of one that has gone and of one that has come in its stead, if nothing else has changed: then it is still the same agent. */
function renamed(before: readonly string[], aliases: readonly string[]) {
  const [gone, come] = [before.filter((alias) => !aliases.includes(alias)), aliases.filter((alias) => !before.includes(alias))];
  return gone.length === 1 && come.length === 1 ? [gone[0], come[0]] as const : null;
}

/**
 * Gives every agent a place and keeps it. New ones take the first free place, in the order of the
 * host. The place of an agent that is not in the list stays reserved: another account of this browser
 * may see it. `before` is the last list of this visit.
 */
export function assignPlaces(aliases: readonly string[], before: readonly string[] = []): Map<string, number> {
  const stored = readPlaces();
  const known = JSON.stringify(stored);
  const [old, name] = renamed(before, aliases) ?? ["", ""];
  if (Object.hasOwn(stored, old) && !Object.hasOwn(stored, name)) {
    stored[name] = stored[old];
    delete stored[old];
  }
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
  const text = JSON.stringify({ ...stored, ...Object.fromEntries(places) });
  if (text !== known) {
    try {
      localStorage.setItem(STORAGE_KEY, text);
    } catch {
      // Without storage the same agents still get the same places.
    }
  }
  return places;
}
