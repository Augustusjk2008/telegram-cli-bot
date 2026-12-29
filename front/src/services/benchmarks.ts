/** Orbit Benchmark: the question bank, checked plans and an account's own runs. */
import { buildApiUrl } from "../utils/publicBase";
import type { CliParamsPayload } from "./types";

/** The CLIs an evaluation can run on. */
export const BENCHMARK_CLIS = ["codex", "claude", "deepseek", "antigravity"] as const;
export type BenchmarkCli = (typeof BENCHMARK_CLIS)[number];

export const MAX_BENCHMARK_TARGETS = 8;

export type BenchmarkFamily = {
  id: string;
  image: boolean;
  /** Why no target can be asked yet. */
  unavailable: string | null;
  questionIds: string[];
  /** With `project_tools` the model works in a container, with `file_tools` on files alone. Missing from an older host. */
  toolPolicy?: "no_tools" | "project_tools" | "file_tools";
  /** The time for one question. Missing from an older host. */
  seconds?: number;
};

export type BenchmarkSuite = {
  id: string;
  /** What it is worth on the ladder. Results of a suite without points cannot enter. */
  points: number;
  families: BenchmarkFamily[];
};

/** Empty names follow the CLI's own configuration. */
export type BenchmarkChoice = { cliType: BenchmarkCli; provider: string; model: string; effort: string };

/** What the CLIs on the computer of the host offer. Null when one could not tell. */
/** Without the CLIs that an older host does not know. */
export type CliOptions = Partial<Record<BenchmarkCli, CliParamsPayload | null>>;

export type BenchmarkProfile = "standardized" | "existing";

export type BenchmarkSettings = { executionProfile: BenchmarkProfile; repetitions: number; concurrency: number };

export type BenchmarkPlan = {
  suiteId: string;
  questionIds: string[];
  targets: BenchmarkChoice[];
  settings: BenchmarkSettings;
};

export type BenchmarkIssue = { code: string; message: string };

export type BenchmarkTargetCheck = {
  status: "ready" | "limited" | "blocked";
  calls: number;
  resolved: { cliVersion: string | null; provider: string; model: string | null; effort: string | null } | null;
  problems: BenchmarkIssue[];
  warnings: BenchmarkIssue[];
  unsupported: { message: string; questionIds: string[] }[];
};

export type BenchmarkCheck = {
  calls: number;
  ready: boolean;
  problems: BenchmarkIssue[];
  /** In the order of the plan. */
  targets: BenchmarkTargetCheck[];
  /** Starts exactly this plan, once. Missing while something blocks it. */
  revision: string | null;
};

export type BenchmarkRunStatus =
  | "queued" | "running" | "paused" | "cancelling" | "completed" | "incomplete" | "interrupted" | "cancelled";

export type BenchmarkResultStatus =
  | "queued" | "running" | "passed" | "partial" | "incorrect" | "format_error" | "rule_violation" | "submitted" | "model_timeout"
  | "provider_error" | "cli_error" | "sandbox_error" | "grader_error" | "unsupported" | "cancelled" | "interrupted";

export type BenchmarkCounts = Partial<Record<BenchmarkResultStatus, number>>;

export type BenchmarkTarget = {
  id: string;
  cliType: BenchmarkCli;
  /** Every version that answered, if it was switched on the way. */
  cliVersion: string | null;
  provider: string;
  model: string | null;
  effort: string | null;
  status: string;
  stopReason: string | null;
  /** Its result has entered the ladder. */
  onLadder?: boolean;
  /** Of an advanced suite: what its result is worth on the ladder. Missing from an older host. */
  points?: number;
};

export type BenchmarkRun = {
  id: string;
  /** Empty for a run started from the page. */
  title: string;
  suiteId: string;
  settings: BenchmarkSettings;
  status: BenchmarkRunStatus;
  stopReason: string | null;
  /** Times are in milliseconds. */
  createdAt: number;
  startedAt: number | null;
  finishedAt: number | null;
  revision: number;
  pinned: boolean;
  /** How many questions have no answer yet and can still be asked. Missing from an older host. */
  resumable?: number;
};

export type BenchmarkRunSummary = BenchmarkRun & {
  targets: (BenchmarkTarget & {
    counts: BenchmarkCounts;
    /** In the order of the sheet, equal neighbours together. Missing from an older host. */
    results?: [BenchmarkResultStatus, number][];
  })[];
};

export type BenchmarkResult = {
  id: string;
  targetId: string;
  questionId: string;
  family: string;
  repetition: number;
  status: BenchmarkResultStatus;
  /** The same question with the same grading, in any run. */
  comparisonKey: string;
  maxScore: number;
  /** Null without a grade. */
  score: number | null;
  /** The share of the points that overtime has left. Null in time, missing from an older host. */
  kept?: number | null;
  /** Null before the question was sent. */
  startedAt: number | null;
  durationMs: number | null;
  outputTokens: number | null;
  /** A decimal number, as the host adds costs up exactly. */
  costAmount: string | null;
  costCurrency: string | null;
  errorCode: string | null;
};

export type BenchmarkReport = BenchmarkRun & { targets: BenchmarkTarget[]; instances: BenchmarkResult[] };

export type BenchmarkAnswer = BenchmarkResult & {
  inputTokens: number | null;
  reasoningTokens: number | null;
  /** Another model or service than the chosen one answered. */
  identityMismatch: boolean | null;
  /** Null when this program no longer has the question. */
  question: { prompt: string; expected: string | null; images: string[]; toolPolicy?: BenchmarkFamily["toolPolicy"] } | null;
  /** Null without an answer, and once it has expired. */
  answer: string | null;
  /** Null in place of an answer that the model left open. */
  checks: Record<string, boolean | null> | null;
  reason: string | null;
  /** Of a project: how many of its faulty checks are right now, and which of the others are wrong now. */
  repaired?: number | null;
  broken?: number | null;
  damaged?: string[] | null;
  /** What the model changed in a project, as a diff. */
  changes?: string | null;
  /** There is a page of the model to look at. */
  hasWork?: boolean;
  attempt: { startedAt: number; reportedModel: string | null; toolCount: number | null; outputTruncated: boolean | null } | null;
};

/** Efficiency counts the solved text questions at the price of their tokens. An older host does not know it. */
export type LadderAbility = "reasoning" | "coding" | "seeing" | "instructions" | "efficiency";

/** Adding up to 100. */
export type LadderWeights = Record<LadderAbility, number>;

type LadderEntry = Omit<BenchmarkTarget, "onLadder" | "points"> & {
  runId: string;
  suiteId: string;
  createdAt: number;
  /** Questions without a result of this model. They count as unsolved. */
  unanswered: number;
};

/** A result of the full suite. What it is worth depends on the weights. */
export type LadderBase = LadderEntry & {
  /** How many questions of each ability. A repeated question can count in part. */
  solved: Record<LadderAbility, number>;
  /** Output tokens of a text question, on average. Null when none were reported, and missing from an older host. */
  tokensPerQuestion?: number | null;
  msPerQuestion?: number | null;
};

/** A result of an advanced suite, with points of its own. */
export type LadderExtra = LadderEntry & {
  points: number;
  /** `waiting` while a work of the model has no score yet. */
  parts: { id: string; points: number; of: number; waiting: boolean }[];
};

/** One result that the account has entered. */
export type LadderResult = LadderBase | LadderExtra;

export type BenchmarkLadder = {
  /** The suite with the weights. */
  suiteId: string;
  /** In the order of the board, the one with the weights first. */
  suites: { id: string; points: number }[];
  abilities: { id: LadderAbility; questions: number; weight: number }[];
  results: LadderResult[];
};

/** A page that a model has made, which only the account can judge. */
export type BenchmarkWork = Pick<BenchmarkTarget, "cliType" | "cliVersion" | "provider" | "model" | "effort"> & {
  /** Of the question in its run, so its answer can be read with it. */
  id: string;
  runId: string;
  targetId: string;
  questionId: string;
  family: string;
  repetition: number;
  createdAt: number;
  /** From 0 to 100, null until the account has given one. */
  score: number | null;
};

/** What projects run in. `error` is that of the last download. */
export type BenchmarkSandbox = {
  state: "ready" | "no_image" | "stopped" | "no_linux" | "missing";
  downloading: boolean;
  error: string | null;
};

export interface BenchmarkClient {
  suites(): Promise<BenchmarkSuite[]>;
  options(): Promise<CliOptions>;
  /** Asks the installed CLIs about a plan without sending a prompt. */
  check(plan: BenchmarkPlan): Promise<BenchmarkCheck>;
  /** Asking again with the same revision answers with the run that was started. */
  start(revision: string): Promise<string>;
  runs(offset?: number): Promise<{ runs: BenchmarkRunSummary[]; more: boolean }>;
  /** Null while the run still has the revision that is known already. */
  run(runId: string, knownRevision?: number): Promise<BenchmarkReport | null>;
  cancel(runId: string): Promise<BenchmarkReport>;
  /** Asks again what has no answer, after a check of the CLIs. Every answer stays. */
  resume(runId: string): Promise<BenchmarkReport>;
  setPinned(runId: string, pinned: boolean): Promise<void>;
  remove(runId: string): Promise<void>;
  answer(resultId: string): Promise<BenchmarkAnswer>;
  ladder(): Promise<BenchmarkLadder>;
  /** Refused with `benchmark_ladder_unanswered` while questions without a result are not accepted as unsolved. */
  enterLadder(targetId: string, acceptUnanswered: boolean): Promise<void>;
  leaveLadder(targetId: string): Promise<void>;
  setLadderWeights(weights: LadderWeights): Promise<void>;
  /** Newest first. */
  works(): Promise<BenchmarkWork[]>;
  /** The page itself, for a frame. It cannot reach this one. */
  workUrl(workId: string): string;
  /** Null takes the score back. */
  rate(workId: string, score: number | null): Promise<void>;
  sandbox(): Promise<BenchmarkSandbox>;
  /** Goes on without the page. */
  downloadSandbox(): Promise<BenchmarkSandbox>;
}

/** What the suite with the weights is worth. */
export const FULL_POINTS = 10_000;

/** The answers of the host in the names of this page. `counts` and `checks` are keyed by data and stay as they are. */
function camelKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(camelKeys);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key.replace(/_(\w)/g, (_, letter: string) => letter.toUpperCase()),
    key === "counts" || key === "checks" ? item : camelKeys(item),
  ]));
}

function serializePlan(plan: BenchmarkPlan) {
  return {
    suite_id: plan.suiteId,
    question_ids: plan.questionIds,
    targets: plan.targets.map((target) => ({
      cli_type: target.cliType, provider: target.provider || null, model: target.model || null, effort: target.effort || null,
    })),
    settings: {
      execution_profile: plan.settings.executionProfile,
      repetitions: plan.settings.repetitions,
      concurrency: plan.settings.concurrency,
    },
  };
}

/** `request` sends a body as JSON and answers with the data of the host. */
export function createBenchmarkClient(
  request: (path: string, method?: string, body?: object) => Promise<unknown>,
  readOptions: (raw: object) => CliParamsPayload,
): BenchmarkClient {
  const ask = async <T>(path: string, method?: string, body?: object) => camelKeys(await request(path, method, body)) as T;
  const run = (id: string) => `/api/benchmarks/runs/${encodeURIComponent(id)}`;
  const rung = (targetId: string) => `/api/benchmarks/ladder/targets/${encodeURIComponent(targetId)}`;
  const instance = (id: string) => `/api/benchmarks/instances/${encodeURIComponent(id)}`;
  return {
    suites: async () => {
      // An older host only marks the one suite of its ladder.
      const { suites } = await ask<{ suites: (BenchmarkSuite & { ladder?: boolean })[] }>("/api/benchmarks/catalog");
      return suites.map(({ ladder, ...suite }) => ({ ...suite, points: suite.points ?? (ladder ? FULL_POINTS : 0) }));
    },
    options: async () => {
      const known = await request("/api/benchmarks/clis") as Partial<Record<BenchmarkCli, object | null>>;
      return Object.fromEntries(BENCHMARK_CLIS.map((cliType) => [cliType, known[cliType] && readOptions(known[cliType])]));
    },
    check: (plan) => ask("/api/benchmarks/preflight", "POST", serializePlan(plan)),
    start: async (revision) => (await ask<{ id: string }>("/api/benchmarks/runs", "POST", { revision })).id,
    runs: (offset = 0) => ask(`/api/benchmarks/runs?offset=${offset}`),
    run: async (id, revision) => {
      const answer = await ask<BenchmarkReport | { unchanged: true }>(revision === undefined ? run(id) : `${run(id)}?revision=${revision}`);
      return "unchanged" in answer ? null : answer;
    },
    cancel: (id) => ask(`${run(id)}/cancel`, "POST"),
    resume: (id) => ask(`${run(id)}/resume`, "POST"),
    setPinned: async (id, pinned) => { await ask(run(id), "PATCH", { pinned }); },
    remove: async (id) => { await ask(run(id), "DELETE"); },
    answer: (id) => ask(instance(id)),
    ladder: async () => {
      const ladder = await ask<BenchmarkLadder>("/api/benchmarks/ladder");
      return {
        ...ladder, suites: ladder.suites ?? [{ id: ladder.suiteId, points: FULL_POINTS }],
        results: ladder.results.map((result) => ({ ...result, suiteId: result.suiteId ?? ladder.suiteId })),
      };
    },
    enterLadder: async (id, acceptUnanswered) => { await ask(rung(id), "PUT", { accept_unanswered: acceptUnanswered }); },
    leaveLadder: async (id) => { await ask(rung(id), "DELETE"); },
    setLadderWeights: async (weights) => { await ask("/api/benchmarks/ladder/weights", "PUT", weights); },
    works: async () => (await ask<{ works: BenchmarkWork[] }>("/api/benchmarks/works")).works,
    workUrl: (id) => buildApiUrl(`${instance(id)}/work`),
    rate: async (id, score) => { await ask(`${instance(id)}/rating`, "PUT", { score }); },
    sandbox: () => ask("/api/benchmarks/sandbox"),
    downloadSandbox: () => ask("/api/benchmarks/sandbox/image", "POST"),
  };
}
