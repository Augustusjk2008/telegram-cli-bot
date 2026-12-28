/** The score of each tested model and its place on the ladder. Pure functions. */
import type { BenchmarkLadder, BenchmarkTarget, LadderAbility, LadderResult, LadderWeights } from "../../services/benchmarks";
import { buildSheet, isSolved } from "./results";

/** One tested model. Another thinking depth is another model. */
export type Rung = {
  key: string;
  rank: number;
  /** The best result first. It alone decides. */
  results: { result: LadderResult; score: number }[];
};

export const ABILITY_NAMES: Record<LadderAbility, string> = {
  reasoning: "推理", coding: "编程", seeing: "视觉", instructions: "指令",
};

/** What the page lets a weight sink to, so that its edges stay apart. */
const LEAST_WEIGHT = 5;

const identity = (target: Pick<BenchmarkTarget, "cliType" | "provider" | "model" | "effort">) =>
  JSON.stringify([target.cliType, target.provider, target.model, target.effort]);

export const weightsOf = (ladder: BenchmarkLadder) =>
  Object.fromEntries(ladder.abilities.map(({ id, weight }) => [id, weight])) as LadderWeights;

/** From 0 to 100: every solved question adds its share of the weight of its ability. */
export function scoreOf(ladder: BenchmarkLadder, weights: LadderWeights, solved: LadderResult["solved"]) {
  return ladder.abilities.reduce((sum, { id, questions }) => sum + (solved[id] / questions) * weights[id], 0);
}

/** Only a full score reads 100. */
export const shownScore = (score: number) => (score < 100 ? Math.min(99, Math.round(score)) : 100);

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

/** Moves the edge behind an ability. What the one gains, the next one loses. */
export function moveEdge(abilities: LadderAbility[], weights: LadderWeights, edge: number, to: number): LadderWeights {
  const [left, right] = [abilities[edge], abilities[edge + 1]];
  const start = abilities.slice(0, edge).reduce((sum, id) => sum + weights[id], 0);
  const both = weights[left] + weights[right];
  const weight = Math.min(Math.max(Math.round(to - start), Math.min(LEAST_WEIGHT, both)), Math.max(both - LEAST_WEIGHT, 0));
  return { ...weights, [left]: weight, [right]: both - weight };
}

/** The best entered result of the same model, unless it is of this very run. */
export function standardOf(ladder: BenchmarkLadder, target: BenchmarkTarget) {
  const best = climb(ladder, weightsOf(ladder)).find((rung) => rung.key === identity(target))?.results[0].result;
  return best && best.id !== target.id ? best : undefined;
}

type Side = Parameters<typeof buildSheet>[0][number];

/**
 * What a run solved of the questions it shares with the ladder, if chance hardly explains the loss: a sign test at 5 %
 * over the questions that only one of the two solved. Five lost ones and none won are the least that count.
 */
export function shortfall(run: Side, ladder: Side) {
  const { blocks, columns } = buildSheet([run, ladder], true);
  const rows = blocks.flatMap((block) => block.rows).map(({ key }) => columns.map((column) => column.marks.get(key)))
    // An error says nothing about the model.
    .filter((marks) => marks.every((mark) => mark!.kind !== "error"))
    .map((marks) => marks.map(isSolved));
  const lost = rows.filter(([now, before]) => before && !now).length;
  const won = rows.filter(([now, before]) => now && !before).length;
  let chance = 0;
  for (let count = lost, ways = choose(lost + won, lost); count <= lost + won; count += 1) {
    chance += ways / 2 ** (lost + won);
    ways = (ways * (lost + won - count)) / (count + 1);
  }
  return chance <= 0.05 ? { shared: rows.length, now: rows.filter(([now]) => now).length, before: rows.filter(([, before]) => before).length } : null;
}

function choose(total: number, count: number) {
  let ways = 1;
  for (let item = 1; item <= count; item += 1) ways = (ways * (total - count + item)) / item;
  return ways;
}
