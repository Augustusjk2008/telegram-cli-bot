import { useEffect, useMemo, useState } from "react";
import { readSteps } from "../chat/workSteps";
import type { BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { countSteps, type StepCounts } from "./Swatch";
import { condense } from "./weave/compose";
import type { FigureStep } from "./weave/columns";

/*
 * A banner shows the last turn of its agent. Reading that turn costs a request or two, so the woven
 * pattern is kept in the browser until the agent answers again. Only the pattern is stored: the kind
 * of each step, which steps share a target and how wide they are. File names never leave the page.
 */

export type BannerPattern = {
  /** Time of the answer the pattern belongs to. */
  at: string;
  steps: FigureStep[];
  /** Counted over the whole turn; the pattern only keeps the latest steps. */
  counts: StepCounts;
};

const STORAGE_PREFIX = "loom:pattern:v2:";
const KEPT_STEPS = 120;
/** A turn with more events is drawn without its pattern: its trace alone would be megabytes. */
const MOST_EVENTS = 2400;
const PARALLEL_READS = 2;

const KIND_CODES: Record<FigureStep["kind"], string> = { read: "r", run: "x", edit: "e", web: "w", team: "t", say: "s" };
const CODE_KINDS = Object.fromEntries(Object.entries(KIND_CODES).map(([kind, code]) => [code, kind])) as Record<string, FigureStep["kind"]>;

/** One step is a letter, the number of its target, its width in tenths and `!` when it failed. */
export function packPattern(steps: readonly FigureStep[]): string {
  const targets = new Map<string, number>();
  return steps.map((step) => {
    if (!targets.has(step.target)) targets.set(step.target, targets.size);
    return `${KIND_CODES[step.kind]}${targets.get(step.target)!.toString(36)}.${Math.round(step.weight * 10).toString(36)}${step.failed ? "!" : ""}`;
  }).join(" ");
}

export function unpackPattern(text: string): FigureStep[] {
  return text.split(" ").flatMap((part) => {
    const match = /^([a-z])([0-9a-z]+)\.([0-9a])(!?)$/.exec(part);
    const kind = match ? CODE_KINDS[match[1]] : undefined;
    return match && kind
      ? [{ kind, target: match[2], weight: parseInt(match[3], 36) / 10, failed: match[4] === "!" }]
      : [];
  });
}

function storageKey(accountKey: string, alias: string) {
  return `${STORAGE_PREFIX}${JSON.stringify([accountKey, alias])}`;
}

function readStored(accountKey: string, alias: string): BannerPattern | null {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey(accountKey, alias)) || "null") as { at?: unknown; counts?: unknown; steps?: unknown } | null;
    if (!value || typeof value.at !== "string" || typeof value.steps !== "string") return null;
    const counts = Object.entries(value.counts && typeof value.counts === "object" ? value.counts : {})
      .filter(([kind, count]) => kind in KIND_CODES && Number.isInteger(count));
    return { at: value.at, counts: Object.fromEntries(counts), steps: unpackPattern(value.steps) };
  } catch {
    return null;
  }
}

function store(accountKey: string, alias: string, pattern: BannerPattern) {
  try {
    localStorage.setItem(storageKey(accountKey, alias), JSON.stringify({ at: pattern.at, counts: pattern.counts, steps: packPattern(pattern.steps) }));
  } catch {
    // The pattern is read again next time.
  }
}

/** Forgets every pattern of this browser, for example when the account signs out. */
export function clearPatterns() {
  try {
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(STORAGE_PREFIX)) localStorage.removeItem(key);
    }
  } catch {
    // Nothing was stored then.
  }
}

async function loadPattern(client: WebBotClient, bot: BotSummary): Promise<BannerPattern> {
  const at = answerTime(bot);
  const { items } = await client.listMessages(bot.alias, { limit: 2 });
  const answer = items.filter((item) => item.role === "assistant").at(-1);
  const count = answer?.meta?.traceCount ?? answer?.meta?.trace?.length ?? 0;
  if (!answer || count === 0 || count > MOST_EVENTS) return { at, steps: [], counts: {} };
  const trace = answer.meta?.trace?.length === count
    ? answer.meta.trace
    : (await client.getMessageTrace(bot.alias, answer.id)).trace;
  const steps = readSteps(trace ?? []);
  return {
    at,
    // Repeats are folded on the banner anyway; folding them here keeps the stored text short.
    steps: condense(steps, KEPT_STEPS).flatMap(({ step, count: times }) => Array.from({ length: Math.min(3, times) }, () => step)),
    counts: countSteps(steps),
  };
}

export function answerTime(bot: BotSummary) {
  return bot.lastAnswerTerminalAt || bot.lastAnswerCompletedAt || "";
}

/** The latest pattern of every agent, read two at a time and in the given order. */
export function usePatterns(client: WebBotClient, accountKey: string, bots: readonly BotSummary[], enabled: boolean) {
  const [loaded, setLoaded] = useState<Record<string, BannerPattern>>({});
  const wanted = useMemo(
    () => JSON.stringify(bots.filter((bot) => answerTime(bot)).map((bot) => [bot.alias, answerTime(bot)])),
    [bots],
  );

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    const queue: BotSummary[] = [];
    const found: Record<string, BannerPattern> = {};
    for (const bot of bots) {
      if (!answerTime(bot)) continue;
      const stored = readStored(accountKey, bot.alias);
      if (stored) found[bot.alias] = stored;
      if (stored?.at !== answerTime(bot)) queue.push(bot);
    }
    setLoaded((current) => ({ ...found, ...Object.fromEntries(Object.entries(current).filter(([alias, pattern]) => !found[alias] || pattern.at > found[alias].at)) }));
    const work = async () => {
      for (let bot = queue.shift(); bot && active; bot = queue.shift()) {
        try {
          const { alias } = bot;
          const pattern = await loadPattern(client, bot);
          store(accountKey, alias, pattern);
          if (active) setLoaded((current) => ({ ...current, [alias]: pattern }));
        } catch {
          // The banner stays plain; the next answer or visit tries again.
        }
      }
    };
    for (let index = 0; index < PARALLEL_READS; index += 1) void work();
    return () => { active = false; };
    // `wanted` stands for the parts of `bots` that matter here.
  }, [accountKey, client, enabled, wanted]);

  return loaded;
}
