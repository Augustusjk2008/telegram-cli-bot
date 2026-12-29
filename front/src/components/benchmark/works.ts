/** The web pages that models have made, in the order in which they are looked at. Pure functions. */
import type { BenchmarkWork } from "../../services/benchmarks";
import { identity } from "./ladder";

/** The works on one question of one run. */
export type Batch = { key: string; runId: string; createdAt: number; works: BenchmarkWork[] };

const batchKey = ({ runId, questionId }: BenchmarkWork) => `${runId} ${questionId}`;

/**
 * What waits for a score comes first, by its random ID, so that its place says nothing about the model. The rest
 * goes by score. A place stays the same while the page is open.
 */
export function arrange(works: BenchmarkWork[]) {
  return [...works].sort((one, other) => other.createdAt - one.createdAt || batchKey(one).localeCompare(batchKey(other))
    || (other.score ?? 101) - (one.score ?? 101) || one.id.localeCompare(other.id));
}

export function batchesOf(works: BenchmarkWork[], family: string): Batch[] {
  const batches = new Map<string, Batch>();
  for (const work of works) {
    if (work.family !== family) continue;
    const key = batchKey(work);
    if (!batches.has(key)) batches.set(key, { key, runId: work.runId, createdAt: work.createdAt, works: [] });
    batches.get(key)!.works.push(work);
  }
  return [...batches.values()];
}

export const isWaiting = (work: BenchmarkWork) => work.score === null;

/** Which model made what only counts once all works of a batch have their score. A single model has nothing to hide. */
export const isBlind = ({ works }: Batch) => works.some(isWaiting) && new Set(works.map(identity)).size > 1;

/** The best score of a batch, once all have one and they differ. */
export function bestScore({ works }: Batch) {
  const scores = works.flatMap(({ score }) => score ?? []);
  return scores.length === works.length && new Set(scores).size > 1 ? Math.max(...scores) : null;
}
