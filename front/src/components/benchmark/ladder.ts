/** The score of each tested model and its place on the ladder. Pure functions. */
import type {
  BenchmarkLadder, BenchmarkRun, BenchmarkRunSummary, BenchmarkTarget, LadderAbility, LadderResult, LadderWeights,
} from "../../services/benchmarks";
import { buildSheet, countTotals, isActive, isSolved } from "./results";

/** One tested model. Another thinking depth is another model. */
export type Rung = {
  key: string;
  rank: number;
  /** The best result first. It alone decides. */
  results: { result: LadderResult; score: number }[];
};

export const ABILITY_NAMES: Record<LadderAbility, string> = {
  reasoning: "推理", coding: "编程", seeing: "视觉", instructions: "指令", efficiency: "效率",
};

const identity = (target: Pick<BenchmarkTarget, "cliType" | "provider" | "model" | "effort">) =>
  JSON.stringify([target.cliType, target.provider, target.model, target.effort]);

export const weightsOf = (ladder: BenchmarkLadder) =>
  Object.fromEntries(ladder.abilities.map(({ id, weight }) => [id, weight])) as LadderWeights;

/** In percent of everything there is: every solved question adds its share of the weight of its ability. */
export function scoreOf(ladder: BenchmarkLadder, weights: LadderWeights, solved: LadderResult["solved"]) {
  return ladder.abilities.reduce((sum, { id, questions }) => sum + (solved[id] / questions) * weights[id], 0);
}

const FULL_SCORE = 10_000;

/** Only a full score reads 10000. */
export const shownScore = (score: number) => (score < 100 - 1e-9 ? Math.min(FULL_SCORE - 1, Math.round((score * FULL_SCORE) / 100)) : FULL_SCORE);

/** A lead of no more than one question shares the rank. */
export function climb(ladder: BenchmarkLadder, weights: LadderWeights): Rung[] {
  const models = new Map<string, Rung["results"]>();
  for (const result of ladder.results) {
    const key = identity(result);
    models.set(key, [...(models.get(key) || []), { result, score: scoreOf(ladder, weights, result.solved) }]);
  }
  const rungs = [...models].map(([key, results]) => ({ key, rank: 1, results: results.sort((left, right) => right.score - left.score) }));
  const lead = Math.max(...ladder.abilities.map(({ id, questions }) => weights[id] / questions)) + 1e-6;
  for (const rung of rungs) rung.rank += rungs.filter((other) => other.results[0].score > rung.results[0].score + lead).length;
  return rungs.sort((left, right) => right.results[0].score - left.results[0].score);
}

/** What the best entries solved of each ability, where the models differ. */
export function bestOf(rungs: Rung[]): Partial<LadderWeights> {
  const solved = rungs.map(({ results: [{ result }] }) => result.solved);
  const ids = Object.keys(solved[0] || {}) as LadderAbility[];
  return Object.fromEntries(ids.flatMap((id) => {
    const best = Math.max(...solved.map((item) => item[id]));
    return solved.some((item) => item[id] < best) ? [[id, best]] : [];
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

/** The best entered result of the same model, unless it is of this very run. */
export function standardOf(ladder: BenchmarkLadder, target: BenchmarkTarget) {
  const best = climb(ladder, weightsOf(ladder)).find((rung) => rung.key === identity(target))?.results[0].result;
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
