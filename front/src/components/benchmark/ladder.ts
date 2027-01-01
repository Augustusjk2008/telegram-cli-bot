/** The places of the tested models on the ladder. Pure functions. */
import type { BenchmarkLadder, BenchmarkRun, BenchmarkRunSummary, BenchmarkTarget, LadderModel } from "../../services/benchmarks";
import { cliName } from "./bank";
import { buildSheet, countTotals, isActive, isSolved, reachOf } from "./results";

/** What the models can be sorted by, beside the areas. */
export const OVERALL = "overall";
export const TOKENS = "tokens";

/** One model on the ladder. */
export type Rung = {
  key: string;
  model: LadderModel;
  /** On the overall board. Null while questions of a board were never asked. */
  rank: number | null;
  /** The points in percent of the first place. */
  share: number;
  /** The places in the areas where the model has answered something. */
  places: Record<string, number>;
  /** The longest text that the model copes with, in thousands of tokens. Null where there is nothing to say. */
  reach: number | null;
  /** The questions that were never asked. */
  missing: string[];
};

/** What is compared with each other. On the ladder, all thinking depths of a model share one place. */
export const identity = ({ model, effort }: Pick<BenchmarkTarget, "model" | "effort">) => JSON.stringify([model, effort]);

/** Only a full score reads as one. */
export const shownShare = (share: number) => (share < 99.95 ? Math.min(99, Math.round(share)) : 100);

/** What orders equal scores: fewer output tokens, and only if these are equal or unknown as well, the time and the name. */
type Spent = { points: number; outputTokens: number | null; durationMs: number | null };
const before = (left: Spent, right: Spent) => right.points - left.points
  || (left.outputTokens ?? Number.MAX_VALUE) - (right.outputTokens ?? Number.MAX_VALUE)
  || (left.durationMs ?? Number.MAX_VALUE) - (right.durationMs ?? Number.MAX_VALUE);

/** The models by score, each with a place of its own. Those that were not asked everything come last and have no rank yet. */
export function climb({ areas, models }: BenchmarkLadder): Rung[] {
  // Until its restart, a host from before this page has a row for each thinking depth.
  const keyOf = ({ model, effort }: LadderModel) => (models.filter((other) => other.model === model).length > 1 ? `${model} ${effort}` : `${model}`);
  const known = models.map((model) => {
    const total = (name: "outputTokens" | "durationMs") => areas.reduce<number | null>((sum, { id }) => {
      const value = model.areas[id][name];
      return sum === null || value === null ? null : sum + value;
    }, 0);
    return {
      key: keyOf(model), model, missing: Object.values(model.boards).flatMap(({ missing }) => missing),
      spent: { points: model.points, outputTokens: total("outputTokens"), durationMs: total("durationMs") },
    };
  }).sort((left, right) => Number(left.missing.length > 0) - Number(right.missing.length > 0) || before(left.spent, right.spent) || (left.key < right.key ? -1 : 1));
  const places = areas.map(({ id, points }) => ({
    id,
    keys: known.filter(({ model }) => model.areas[id].open < points)
      .sort((left, right) => before(left.model.areas[id], right.model.areas[id]) || (left.key < right.key ? -1 : 1)).map(({ key }) => key),
  }));
  return known.map(({ key, model, missing }, index) => ({
    key, model, missing, rank: missing.length ? null : index + 1,
    // A model without a rank can have more points than the first one.
    share: (model.points * 100) / (Math.max(known[0].model.points, model.points) || 1),
    places: Object.fromEntries(places.flatMap(({ id, keys }) => (keys.includes(key) ? [[id, keys.indexOf(key) + 1]] : []))),
    reach: reachOf((model.boards.attention?.lengths || []).map(({ tokens, points, full }) => ({ tokens, share: points === null ? null : points / full }))),
  }));
}

/** The place that a row shows while the models are sorted like this. */
export const placeBy = (rung: Rung, by: string) => (by === OVERALL ? rung.rank : rung.places[by] ?? null);

/** The same models in another order. `rungs` are in the order of the overall board, which decides where nothing else does. */
export function sortBy(rungs: Rung[], by: string): Rung[] {
  if (by === OVERALL) return rungs;
  const value = (rung: Rung) => (by === TOKENS ? rung.model.tokensPerQuestion : placeBy(rung, by)) ?? Number.MAX_VALUE;
  return [...rungs].sort((left, right) => value(left) - value(right));
}

/** Whom a model is compared with: the first place, and that one with the second. */
export const rivalOf = (rungs: Rung[], { key }: Rung): Rung | null => rungs.find((rung) => rung.rank && rung.key !== key) ?? null;

/** What the score of a model comes from, the most answers first. */
export function sourcesOf({ results }: LadderModel) {
  const counts = new Map<string, number>();
  for (const { boards, cliType, effort, questions } of results) {
    const name = [cliName(cliType), effort].filter(Boolean).join(" ");
    if (boards.length) counts.set(name, (counts.get(name) || 0) + questions);
  }
  return [...counts].sort(([, left], [, right]) => right - left).map(([name]) => name);
}

/** The results of the same model and thinking depth that count on the ladder, unless this very one is among them. */
export function standardsOf(ladder: BenchmarkLadder, target: BenchmarkTarget) {
  const counting = ladder.models.filter(({ model }) => model === target.model)
    .flatMap(({ results }) => results.filter(({ boards, effort }) => boards.length && effort === target.effort));
  return counting.some(({ id }) => id === target.id) ? [] : counting;
}

/** The last runs of the same questions with the same model before this one, newest first. */
export function runsBefore(runs: BenchmarkRunSummary[], run: BenchmarkRun, target: BenchmarkTarget, count: number) {
  return runs.filter((other) => other.suiteId === run.suiteId && other.createdAt < run.createdAt && !isActive(other.status))
    .sort((left, right) => right.createdAt - left.createdAt)
    .flatMap((other) => {
      const same = other.targets.find((item) => identity(item) === identity(target) && countTotals(item.counts).graded);
      return same ? [{ runId: other.id, targetId: same.id }] : [];
    }).slice(0, count);
}

type Side = Parameters<typeof buildSheet>[0][number];

/**
 * What runs solved of the questions they share with the ladder, if chance hardly explains the loss. Were the model
 * as good as ever, the ladder would hold a random one of all its results of a question, so the chance that it solved
 * this many follows exactly. For a single run this is the sign test, and it takes five lost questions at least.
 */
export function shortfall([latest, ...others]: Side[], ladder: Side) {
  const questions = new Map<string, { before: boolean; now: boolean[] }>();
  let lead = 0;
  for (const run of [latest, ...others]) {
    const { blocks, columns } = buildSheet([run, ladder], true);
    for (const { key } of blocks.flatMap((block) => block.rows)) {
      const marks = columns.map((column) => column.marks.get(key)!);
      // An error says nothing about the model.
      if (marks.some((mark) => mark.kind === "error")) continue;
      const [now, before] = marks.map(isSolved);
      questions.set(key, { before, now: [...(questions.get(key)?.now || []), now] });
      if (run === latest) lead += Number(now) - Number(before);
    }
  }
  const solved = (results: boolean[]) => results.filter(Boolean).length;
  const before = solved([...questions.values()].map((question) => question.before));
  // How likely the ladder is to have solved 0, 1, 2 … of them.
  let chances = [1];
  for (const question of questions.values()) {
    const chance = solved([...question.now, question.before]) / (question.now.length + 1);
    chances = [...chances, 0].map((stay, count) => stay * (1 - chance) + (chances[count - 1] ?? 0) * chance);
  }
  const likely = chances.slice(before).reduce((sum, chance) => sum + chance, 0);
  // A model that is back on its level is not blamed for the runs before.
  if (lead >= 0 || likely > 0.05) return null;
  return {
    shared: questions.size, before,
    now: Number([...questions.values()].reduce((sum, { now }) => sum + solved(now) / now.length, 0).toFixed(1)),
  };
}
