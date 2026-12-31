/** The places of the tested models on each board of the ladder. Pure functions. */
import type { BenchmarkLadder, BenchmarkRun, BenchmarkRunSummary, BenchmarkTarget, LadderModel } from "../../services/benchmarks";
import { buildSheet, countTotals, isActive, isSolved, reachOf } from "./results";

/** The board that adds up all others. */
export const OVERALL = "overall";
/** Has no board of its own and only counts on the overall one. */
export const EFFICIENCY = "efficiency";

/** One model on one board. */
export type Rung = {
  key: string;
  model: LadderModel;
  /** Null while questions of the board are missing. */
  rank: number | null;
  points: number;
  /** What a full bar stands for: the points of the board, and on the overall one those of the first place. */
  whole: number;
  /** How long the questions of the board took. Null without a place, and where it is not known. */
  durationMs: number | null;
  /** The same for the output tokens, thinking included. */
  outputTokens: number | null;
  /** What the points are made of: the boards in their order, or the lengths of the texts on a board that has several. */
  pieces: { id: string; points: number }[];
  /** The places on the other boards. Only on the overall one. */
  places: Record<string, number>;
  /** The longest text that the model copes with, in thousands of tokens. Null where there is nothing to say. */
  reach: number | null;
  /** The boards that miss questions, and these questions. */
  gaps: string[];
  missing: string[];
};

/** Another thinking depth is another model. */
export const identity = (target: Pick<BenchmarkTarget, "cliType" | "provider" | "model" | "effort">) =>
  JSON.stringify([target.cliType, target.provider, target.model, target.effort]);

/** What a board is worth. */
export const topOf = (ladder: BenchmarkLadder, board: string) => (board === OVERALL
  ? ladder.boards.reduce((sum, { points }) => sum + points, ladder.efficiency) : ladder.boards.find(({ id }) => id === board)!.points);

/** Only a full score reads as one. */
export const shownPoints = (points: number, full: number) => (points < full - 0.05 ? Math.min(full - 1, Math.round(points)) : full);

/** What orders equal scores: fewer output tokens, and only if these are equal or unknown as well, the time and the name. */
type Spent = Pick<Rung, "key" | "points" | "outputTokens" | "durationMs">;
const before = (left: Spent, right: Spent) => right.points - left.points
  || (left.outputTokens ?? Number.MAX_VALUE) - (right.outputTokens ?? Number.MAX_VALUE)
  || (left.durationMs ?? Number.MAX_VALUE) - (right.durationMs ?? Number.MAX_VALUE)
  || (left.key < right.key ? -1 : 1);

/** The models by score, each with a place of its own. Those that were not asked everything come last and have no place yet. */
export function climb(ladder: BenchmarkLadder, board: string): Rung[] {
  const shown = ladder.boards.filter(({ id }) => board === OVERALL || id === board);
  const rungs = ladder.models.flatMap((model): Rung[] => {
    if (board !== OVERALL && !model.results.some(({ boards }) => boards.includes(board))) return [];
    const lengths = (board !== OVERALL && model.boards[board].lengths) || [];
    const pieces = lengths.length ? lengths.map(({ tokens, points }) => ({ id: `${tokens}K`, points: points ?? 0 }))
      : shown.map(({ id }) => ({ id, points: model.boards[id].points }));
    if (board === OVERALL) pieces.push({ id: EFFICIENCY, points: model.efficiency });
    const gaps = shown.filter(({ id }) => model.boards[id].missing.length).map(({ id }) => id);
    const total = (name: "durationMs" | "outputTokens") => {
      const values = shown.map(({ id }) => model.boards[id][name] ?? null);
      return gaps.length || values.includes(null) ? null : values.reduce<number>((sum, value) => sum + value!, 0);
    };
    return [{
      key: identity(model), model, rank: null, points: board === OVERALL ? model.points : model.boards[board].points, whole: topOf(ladder, board),
      durationMs: total("durationMs"), outputTokens: total("outputTokens"), places: {},
      reach: reachOf(lengths.map(({ tokens, points, full }) => ({ tokens, share: points === null ? null : points / full }))),
      pieces: pieces.filter(({ points }) => points > 0), gaps, missing: gaps.flatMap((id) => model.boards[id].missing),
    }];
  }).sort((left, right) => Number(left.gaps.length > 0) - Number(right.gaps.length > 0) || before(left, right));
  rungs.forEach((rung, index) => { rung.rank = rung.gaps.length ? null : index + 1; });
  if (board !== OVERALL) return rungs;

  const places = shown.map(({ id }) => ({ id, rungs: climb(ladder, id) }));
  for (const rung of rungs) {
    // A model without a place can have more points than the first one.
    rung.whole = Math.max(rungs[0].points, rung.points) || 1;
    rung.places = Object.fromEntries(places.flatMap(({ id, rungs: others }) => {
      const place = others.find(({ key }) => key === rung.key)?.rank;
      return place ? [[id, place]] : [];
    }));
  }
  return rungs;
}

/** The boards where a model is among the first three, gold first. Nothing solved is no medal. */
export const medalsOf = ({ model, places }: Rung) => Object.entries(places)
  .filter(([id, place]) => place <= 3 && model.boards[id].points > 0).map(([id, place]) => ({ id, place })).sort((left, right) => left.place - right.place);

/** The results of the same model that count on the ladder, unless this very one is among them. */
export function standardsOf(ladder: BenchmarkLadder, target: BenchmarkTarget) {
  const counting = ladder.models.find((model) => identity(model) === identity(target))?.results.filter(({ boards }) => boards.length) || [];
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
