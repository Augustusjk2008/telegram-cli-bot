/** The score of each tested model and its place on the ladder. Pure functions. */
import {
  FULL_POINTS, type BenchmarkLadder, type BenchmarkRun, type BenchmarkRunSummary, type BenchmarkTarget, type LadderAbility,
  type LadderBase, type LadderResult, type LadderWeights,
} from "../../services/benchmarks";
import { buildSheet, countTotals, isActive, isSolved } from "./results";

export type Entry = { result: LadderResult; points: number };

/** One tested model. Another thinking depth is another model. */
export type Rung = {
  key: string;
  rank: number;
  /** The best results of all suites together. */
  points: number;
  /** For each suite of the board its results, the best one first. It alone counts. */
  suites: Entry[][];
};

export const ABILITY_NAMES: Record<LadderAbility, string> = {
  reasoning: "推理", coding: "编程", seeing: "视觉", instructions: "指令", efficiency: "效率",
};

/** Another thinking depth is another model. */
export const identity = (target: Pick<BenchmarkTarget, "cliType" | "provider" | "model" | "effort">) =>
  JSON.stringify([target.cliType, target.provider, target.model, target.effort]);

export const weightsOf = (ladder: BenchmarkLadder) =>
  Object.fromEntries(ladder.abilities.map(({ id, weight }) => [id, weight])) as LadderWeights;

/** With the weights in percent, every solved question adds its share of the weight of its ability. */
export function pointsOf(ladder: BenchmarkLadder, weights: LadderWeights, result: LadderResult) {
  if (!("solved" in result)) return result.points;
  const percent = ladder.abilities.reduce((sum, { id, questions }) => sum + (result.solved[id] / questions) * weights[id], 0);
  return (percent * FULL_POINTS) / 100;
}

/** The points of all suites. */
export const topOf = (ladder: BenchmarkLadder) => ladder.suites.reduce((sum, { points }) => sum + points, 0);

/** Only a full score reads as one. */
export const shownPoints = (points: number, full: number) => (points < full - 1e-7 ? Math.min(full - 1, Math.round(points)) : full);

/** A lead of no more than one question shares the rank. */
export function climb(ladder: BenchmarkLadder, weights: LadderWeights): Rung[] {
  const models = new Map<string, Rung>();
  for (const result of ladder.results) {
    const suite = ladder.suites.findIndex(({ id }) => id === result.suiteId);
    if (suite < 0) continue;
    const key = identity(result);
    if (!models.has(key)) models.set(key, { key, rank: 1, points: 0, suites: ladder.suites.map(() => []) });
    models.get(key)!.suites[suite].push({ result, points: pointsOf(ladder, weights, result) });
  }
  const rungs = [...models.values()];
  for (const rung of rungs) {
    for (const entries of rung.suites) entries.sort((left, right) => right.points - left.points);
    rung.points = rung.suites.reduce((sum, [best]) => sum + (best?.points ?? 0), 0);
  }
  const lead = (Math.max(...ladder.abilities.map(({ id, questions }) => weights[id] / questions)) * FULL_POINTS) / 100 + 1e-4;
  for (const rung of rungs) rung.rank += rungs.filter((other) => other.points > rung.points + lead).length;
  return rungs.sort((left, right) => right.points - left.points);
}

/** The result of the full suite that counts, if there is one. */
export const baseOf = (rung: Rung) => rung.suites[0][0]?.result as LadderBase | undefined;

/** What the best entries have in each lane, an ability or a suite, where the models differ. */
export function bestOf(ladder: BenchmarkLadder, rungs: Rung[]): Record<string, number> {
  const lanes = [
    ...ladder.abilities.map(({ id }) => [id, (rung: Rung) => baseOf(rung)?.solved[id]] as const),
    ...ladder.suites.slice(1).map(({ id }, index) => [id, (rung: Rung) => rung.suites[index + 1][0]?.points] as const),
  ];
  return Object.fromEntries(lanes.flatMap(([id, read]) => {
    const values = rungs.map((rung) => read(rung) ?? 0);
    const best = Math.max(0, ...values);
    return values.some((value) => value < best) ? [[id, best]] : [];
  }));
}

/** Moves the edge behind an ability. What the one gains, the next one loses. */
export function moveEdge(abilities: LadderAbility[], weights: LadderWeights, edge: number, to: number): LadderWeights {
  const [left, right] = [abilities[edge], abilities[edge + 1]];
  const start = abilities.slice(0, edge).reduce((sum, id) => sum + weights[id], 0);
  const both = weights[left] + weights[right];
  const weight = Math.min(Math.max(Math.round(to - start), 0), both);
  return { ...weights, [left]: weight, [right]: both - weight };
}

/** The best entered result of the same model, unless it is of this very run. A suite that is not on the ladder is part of the full one. */
export function standardOf(ladder: BenchmarkLadder, target: BenchmarkTarget, suiteId: string) {
  const own = ladder.suites.findIndex(({ id }) => id === suiteId);
  const best = climb(ladder, weightsOf(ladder)).find((rung) => rung.key === identity(target))?.suites[Math.max(0, own)][0]?.result;
  return best && best.id !== target.id ? best : undefined;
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
