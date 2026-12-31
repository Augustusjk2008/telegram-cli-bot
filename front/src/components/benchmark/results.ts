/** From single results to the answer sheet and its totals. Pure functions. */
import type {
  BenchmarkCounts,
  BenchmarkRunSummary,
  BenchmarkReport,
  BenchmarkResult,
  BenchmarkResultStatus,
  BenchmarkRunStatus,
  BenchmarkSuite,
  BenchmarkTarget,
} from "../../services/benchmarks";
import { boardName, questionPlace, type SheetBlock } from "./bank";

/** How a bubble looks. Several repetitions of a question share one bubble. */
export type MarkKind = "passed" | "partial" | "missed" | "waiting" | "running" | "queued" | "error" | "stopped" | "skipped";

export type Mark = {
  kind: MarkKind;
  /** The mean share of the points, from 0 to 1. */
  credit: number;
  results: BenchmarkResult[];
};

export type Column = {
  /** The ID of the target. */
  key: string;
  target: BenchmarkTarget;
  run: BenchmarkReport;
  /** By row of the sheet. */
  marks: Map<string, Mark>;
};

export type Sheet = { blocks: SheetBlock[]; columns: Column[] };

const KIND_OF: Record<BenchmarkResultStatus, MarkKind> = {
  queued: "queued", running: "running", passed: "passed", partial: "partial",
  incorrect: "missed", format_error: "missed", rule_violation: "missed", submitted: "waiting",
  model_timeout: "error", provider_error: "error", cli_error: "error", sandbox_error: "error", grader_error: "error",
  unsupported: "skipped", cancelled: "stopped", interrupted: "stopped",
};

const GRADED = new Set<MarkKind>(["passed", "partial", "missed"]);

export const RESULT_NAMES: Record<BenchmarkResultStatus, string> = {
  queued: "排队中", running: "作答中", passed: "通过", partial: "部分得分", incorrect: "未通过",
  format_error: "格式错误", rule_violation: "违反规则", submitted: "待评分", model_timeout: "超时", provider_error: "服务出错",
  cli_error: "CLI 出错", sandbox_error: "隔离环境出错", grader_error: "评分出错", unsupported: "未发送",
  cancelled: "已停止", interrupted: "已中断",
};

export const RUN_NAMES: Record<BenchmarkRunStatus, string> = {
  queued: "排队中", running: "评测中", paused: "已暂停", cancelling: "停止中", completed: "已完成",
  incomplete: "未全部完成", interrupted: "已中断", cancelled: "已停止",
};

/** The model answered, or took too long. Whatever else ended a question leaves it untested, as on the ladder of the host. */
export const isAnswered = (status: string) => status === "model_timeout" || ["passed", "partial", "missed", "waiting"].includes(KIND_OF[status as BenchmarkResultStatus]);
export const isGraded = (result: BenchmarkResult) => GRADED.has(KIND_OF[result.status]);
/** It ended without a result that says anything about the model. */
export const hasFailed = (result: BenchmarkResult) => ["error", "stopped"].includes(KIND_OF[result.status]);
export const isActive = (status: BenchmarkRunStatus) => status === "queued" || status === "running" || status === "cancelling";

function credit(result: BenchmarkResult) {
  return result.maxScore ? (result.score ?? 0) / result.maxScore : 0;
}

export function markOf(results: BenchmarkResult[]): Mark {
  const kinds = results.map((result) => KIND_OF[result.status]);
  const graded = results.filter(isGraded);
  const mean = graded.length ? graded.reduce((sum, result) => sum + credit(result), 0) / graded.length : 0;
  let kind = kinds[0];
  if (kinds.includes("running")) kind = "running";
  else if (graded.length) {
    kind = graded.every((result) => result.status === "passed") ? "passed" : mean > 0 ? "partial" : "missed";
  } else if (kinds.includes("queued")) kind = "queued";
  return { kind, credit: mean, results };
}

/**
 * One column for each target. A comparison leaves only the questions that were put to all of them, and
 * only the same question with the same grading counts as one.
 */
export function buildSheet(chosen: { run: BenchmarkReport; targetId: string }[], sharedOnly = false): Sheet {
  const columns = chosen.flatMap(({ run, targetId }): Column[] => {
    const target = run.targets.find((item) => item.id === targetId);
    if (!target) return [];
    const byRow = new Map<string, BenchmarkResult[]>();
    for (const result of run.instances) {
      if (result.targetId !== targetId) continue;
      const row = `${result.questionId}|${result.comparisonKey}`;
      byRow.set(row, [...(byRow.get(row) || []), result]);
    }
    return [{ key: target.id, target, run, marks: new Map([...byRow].map(([row, results]) => [row, markOf(results)])) }];
  });
  const blocks = new Map<string, SheetBlock>();
  for (const row of new Set(columns.flatMap((column) => [...column.marks.keys()]))) {
    if (sharedOnly && !columns.every((column) => wasSent(column.marks.get(row)))) continue;
    const mark = columns.map((column) => column.marks.get(row)).find(Boolean)!;
    const { questionId, family } = mark.results[0];
    const place = questionPlace(questionId, family);
    if (!blocks.has(place.block)) blocks.set(place.block, { key: place.block, label: place.label, rows: [] });
    blocks.get(place.block)!.rows.push({ key: row, number: place.number });
  }
  return { blocks: [...blocks.values()], columns };
}

function wasSent(mark: Mark | undefined) {
  return Boolean(mark) && mark!.kind !== "skipped" && mark!.kind !== "stopped";
}

/** How often a question was solved, from 0 to 1. Null without a grade. */
export function passRate(mark: Mark | undefined) {
  const graded = mark?.results.filter(isGraded) || [];
  return graded.length ? graded.filter((result) => result.status === "passed").length / graded.length : null;
}

/** Repetitions differ by chance, so most of them decide. */
export const isSolved = (mark: Mark | undefined) => (passRate(mark) ?? 0) > 0.5;

/** Some targets solved this question and others did not. */
export function isSplit(columns: Column[], row: string) {
  const graded = columns.map((column) => column.marks.get(row)).filter((mark) => passRate(mark) !== null);
  return graded.some(isSolved) && !graded.every(isSolved);
}

export type Totals = {
  passed: number;
  graded: number;
  /** The mean share of the points, null before the first grade. */
  credit: number | null;
  durationMs: number | null;
  outputTokens: number | null;
  costs: { currency: string; amount: number }[];
  /** Works that have no score yet. */
  waiting: number;
  /** Attempts without a grade, by reason. */
  failures: [BenchmarkResultStatus, number][];
  open: number;
  skipped: number;
};

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

export function totalsOf(results: BenchmarkResult[]): Totals {
  const graded = results.filter(isGraded);
  const durations = graded.flatMap((result) => result.durationMs ?? []).sort((left, right) => left - right);
  const middle = Math.floor(durations.length / 2);
  const tokens = results.flatMap((result) => result.outputTokens ?? []);
  const costs = new Map<string, number>();
  const failures = new Map<BenchmarkResultStatus, number>();
  let waiting = 0;
  let open = 0;
  let skipped = 0;
  for (const result of results) {
    const kind = KIND_OF[result.status];
    if (result.costAmount !== null && result.costCurrency) {
      costs.set(result.costCurrency, (costs.get(result.costCurrency) || 0) + Number(result.costAmount));
    }
    if (kind === "error" || kind === "stopped") failures.set(result.status, (failures.get(result.status) || 0) + 1);
    else if (kind === "waiting") waiting += 1;
    else if (kind === "queued" || kind === "running") open += 1;
    else if (kind === "skipped") skipped += 1;
  }
  return {
    passed: graded.filter((result) => result.status === "passed").length,
    graded: graded.length,
    credit: graded.length ? sum(graded.map(credit)) / graded.length : null,
    durationMs: !durations.length ? null
      : durations.length % 2 ? durations[middle] : (durations[middle - 1] + durations[middle]) / 2,
    outputTokens: tokens.length ? sum(tokens) : null,
    costs: [...costs].map(([currency, amount]) => ({ currency, amount })),
    waiting,
    failures: [...failures],
    open,
    skipped,
  };
}

/** The results of a target on the questions of the sheet. */
export function columnResults(sheet: Sheet, column: Column) {
  return sheet.blocks.flatMap((block) => block.rows.flatMap((row) => column.marks.get(row.key)?.results || []));
}

/** In thousands of tokens. The same programs come in several lengths, with a block for each. 0 for all other questions. */
const lengthOf = (block: SheetBlock) => Number(/^tarn-(\d+)k$/.exec(block.key)?.[1] ?? 0);

/** What asks for so much at once that whether it was solved says little. */
export const countsByScore = (block: SheetBlock) => ["window", "wal", "dunlin", "landing", "pelican"].includes(block.key) || lengthOf(block) > 0;

/** What a model scored of all points at one length, from 0 to 1. Null without a grade. */
export type LengthShare = { tokens: number; share: number | null };

/** From the shortest text to the longest. */
export const lengthsOf = (sheet: Sheet, column: Column) => sheet.blocks.filter(lengthOf).map((block): LengthShare => ({
  tokens: lengthOf(block), share: totalsOf(block.rows.flatMap(({ key }) => column.marks.get(key)?.results || [])).credit,
})).sort((left, right) => left.tokens - right.tokens);

/** What has to be left of the score with the shortest text. */
export const KEPT = 0.85;

/** The longest text with which a model still scores nearly as much as with the shortest. Null while that is open. */
export function reachOf([shortest, ...longer]: LengthShare[]) {
  if (!shortest?.share) return null;
  let reach = shortest.tokens;
  for (const { tokens, share } of longer) {
    if (share === null) return null;
    if (share < KEPT * shortest.share) break;
    reach = tokens;
  }
  return reach;
}

/** What a whole board is worth. Null for the other suites, and where the sheet leaves questions out. */
export function worthOf(sheet: Sheet, suites: BenchmarkSuite[]) {
  const suite = suites.find(({ id }) => sheet.columns.every(({ run }) => run.suiteId === id));
  const whole = sheet.columns.every(({ target, marks }) => target.points !== undefined && marks.size === rowCount(sheet));
  return suite && whole ? suite.points : null;
}

/** The boards of the ladder that the questions belong to. One number for all would hide what a model is good at. */
export function boardsOf(sheet: Sheet, column: Column, suites: BenchmarkSuite[]) {
  if (!sheet.columns.every(({ run }) => run.ranked)) return [];
  const boards = suites.filter(({ points }) => points).flatMap(({ id, families }) => {
    const own = new Set(families.flatMap(({ questionIds }) => questionIds));
    const blocks = sheet.blocks.map((block) => ({ ...block, rows: block.rows.filter(({ key }) => own.has(key.split("|")[0])) }))
      .filter((block) => block.rows.length);
    return blocks.length ? [{ name: boardName(id), totals: totalsOf(columnResults({ ...sheet, blocks }, column)) }] : [];
  });
  return boards.length > 1 ? boards.filter(({ totals }) => totals.graded) : [];
}

/** The questions of a target in the order of the sheet, for the barcode in the list of runs. */
export function markKinds(target: BenchmarkRunSummary["targets"][number]) {
  return (target.results || []).flatMap(([status, count]) => Array.from({ length: count }, () => KIND_OF[status]));
}

export const rowCount = (sheet: Sheet) => sum(sheet.blocks.map((block) => block.rows.length));

/** The same numbers for the list of runs, which only knows how many questions ended how. */
export function countTotals(counts: BenchmarkCounts) {
  const totals = { passed: counts.passed || 0, graded: 0, waiting: counts.submitted || 0, failed: 0, open: 0 };
  for (const [status, count] of Object.entries(counts) as [BenchmarkResultStatus, number][]) {
    const kind = KIND_OF[status];
    if (GRADED.has(kind)) totals.graded += count;
    else if (kind === "error") totals.failed += count;
    else if (kind === "queued" || kind === "running") totals.open += count;
  }
  return totals;
}
