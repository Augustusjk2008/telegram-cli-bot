/** The places of the tested models on each board of the ladder. Pure functions. */
import type { BenchmarkLadder, BenchmarkRun, BenchmarkRunSummary, BenchmarkTarget, LadderModel } from "../../services/benchmarks";
import { buildSheet, countTotals, isActive, isSolved, reachOf } from "./results";

/** The board that counts the medals of all others. */
export const OVERALL = "overall";
/** Has no board of its own, but medals that count half. */
export const EFFICIENCY = "efficiency";
/** What gold, silver and bronze count on the overall board. Every other place counts nothing. */
export const MEDALS = [3, 2, 1];
/** Efficiency goes by the text questions, which are on these boards. */
const TEXT_BOARDS = ["reasoning", "coding", "instructions"];

export type Place = { id: string; rank: number | null; counts: number };

/** One model on one board. */
export type Rung = {
  key: string;
  model: LadderModel;
  /** Null while questions of the board are missing. */
  rank: number | null;
  /** On the overall board the medals, in percent of those that the first place has. */
  points: number;
  /** How long the questions of the board took. Null without a place, and where it is not known. */
  durationMs: number | null;
  /** What the points are made of: the boards in their order, or the lengths of the texts on a board that has several. */
  pieces: { id: string; points: number }[];
  /** The places on the other boards and in efficiency, and what these count. Only on the overall board. */
  places: Place[];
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
  ? 100 : ladder.boards.find(({ id }) => id === board)!.points);

/** Only a full score reads as one. */
export const shownPoints = (points: number, full: number) => (points < full - 0.05 ? Math.min(full - 1, Math.round(points)) : full);

/** What a model has on a board. Null while questions are missing. */
function standingOn({ boards, efficiency, tokensPerQuestion }: LadderModel, id: string) {
  if (id !== EFFICIENCY) return boards[id].missing.length ? null : boards[id].points;
  return tokensPerQuestion === null || TEXT_BOARDS.some((board) => boards[board]?.missing.length) ? null : efficiency;
}

/** Equal scores share a medal, and the next place moves back. Nothing earns no medal. */
function placesOf(ladder: BenchmarkLadder, model: LadderModel) {
  return [...ladder.boards.map(({ id }) => id), EFFICIENCY].map((id): Place => {
    const points = standingOn(model, id);
    if (points === null) return { id, rank: null, counts: 0 };
    const rank = 1 + ladder.models.filter((other) => (standingOn(other, id) ?? 0) > points).length;
    return { id, rank, counts: points > 0 ? (MEDALS[rank - 1] ?? 0) * (id === EFFICIENCY ? 0.5 : 1) : 0 };
  });
}

/** The models by score, and equal ones by time, the fastest first. Those that were not asked everything come last and have no place yet. */
export function climb(ladder: BenchmarkLadder, board: string): Rung[] {
  const shown = ladder.boards.filter(({ id }) => board === OVERALL || id === board);
  const tallies = new Map(board === OVERALL ? ladder.models.map((model) => {
    const places = placesOf(ladder, model);
    return [model, { places, counts: places.reduce((sum, { counts }) => sum + counts, 0) }];
  }) : []);
  const whole = ladder.models.filter(({ boards }) => shown.every(({ id }) => !boards[id].missing.length));
  const first = Math.max(0, ...(whole.length ? whole : ladder.models).map((model) => tallies.get(model)?.counts ?? 0));
  const rungs = ladder.models.flatMap((model): Rung[] => {
    if (board !== OVERALL && !model.results.some(({ boards }) => boards.includes(board))) return [];
    const lengths = (board !== OVERALL && model.boards[board].lengths) || [];
    const { places, counts } = tallies.get(model) ?? { places: [], counts: 0 };
    // A model without a place can have more medals than the first one.
    const percent = (medals: number) => (medals * 100) / (Math.max(first, counts) || 1);
    const pieces = board === OVERALL ? places.map((place) => ({ id: place.id, points: percent(place.counts) }))
      : lengths.length ? lengths.map(({ tokens, points }) => ({ id: `${tokens}K`, points: points ?? 0 }))
      : [{ id: board, points: model.boards[board].points }];
    const gaps = shown.filter(({ id }) => model.boards[id].missing.length).map(({ id }) => id);
    const times = shown.map(({ id }) => model.boards[id].durationMs ?? null);
    const durationMs = gaps.length || times.includes(null) ? null : times.reduce<number>((sum, time) => sum + time!, 0);
    return [{
      key: identity(model), model, durationMs, rank: gaps.length ? null : 1, places, points: board === OVERALL ? percent(counts) : model.boards[board].points,
      reach: reachOf(lengths.map(({ tokens, points, full }) => ({ tokens, share: points === null ? null : points / full }))),
      pieces: pieces.filter(({ points }) => points > 0), gaps, missing: gaps.flatMap((id) => model.boards[id].missing),
    }];
  });
  for (const rung of rungs) {
    if (rung.rank) rung.rank += rungs.filter((other) => other.rank && other.points > rung.points).length;
  }
  return rungs.sort((left, right) => Number(!left.rank) - Number(!right.rank) || right.points - left.points
    || (left.durationMs ?? Number.MAX_VALUE) - (right.durationMs ?? Number.MAX_VALUE));
}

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
