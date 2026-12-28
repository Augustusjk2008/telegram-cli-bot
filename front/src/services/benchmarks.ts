/** Orbit Benchmark: the question bank, checked plans and an account's own runs. */

/** The CLIs an evaluation can run on. */
export const BENCHMARK_CLIS = ["codex", "claude", "deepseek"] as const;
export type BenchmarkCli = (typeof BENCHMARK_CLIS)[number];

export const MAX_BENCHMARK_TARGETS = 8;

export type BenchmarkFamily = {
  id: string;
  image: boolean;
  /** Why no target can be asked yet. */
  unavailable: string | null;
  questionIds: string[];
};

export type BenchmarkSuite = { id: string; families: BenchmarkFamily[] };

/** Empty names follow the Bot. */
export type BenchmarkChoice = { cliType: BenchmarkCli; provider: string; model: string; effort: string };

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
  | "queued" | "running" | "passed" | "partial" | "incorrect" | "format_error" | "rule_violation" | "model_timeout"
  | "provider_error" | "cli_error" | "sandbox_error" | "grader_error" | "unsupported" | "cancelled" | "interrupted";

export type BenchmarkCounts = Partial<Record<BenchmarkResultStatus, number>>;

export type BenchmarkTarget = {
  id: string;
  cliType: BenchmarkCli;
  cliVersion: string | null;
  provider: string;
  model: string | null;
  effort: string | null;
  status: string;
  stopReason: string | null;
};

export type BenchmarkRun = {
  id: string;
  /** Empty for a run started from the page. */
  title: string;
  botAlias: string;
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
  question: { prompt: string; expected: string | null; images: string[] } | null;
  /** Null without an answer, and once it has expired. */
  answer: string | null;
  checks: Record<string, boolean> | null;
  reason: string | null;
  attempt: { startedAt: number; reportedModel: string | null; toolCount: number | null; outputTruncated: boolean | null } | null;
};

export interface BenchmarkClient {
  suites(): Promise<BenchmarkSuite[]>;
  /** Asks the installed CLIs about a plan without sending a prompt. */
  check(botAlias: string, plan: BenchmarkPlan): Promise<BenchmarkCheck>;
  /** Asking again with the same revision answers with the run that was started. */
  start(botAlias: string, revision: string): Promise<string>;
  runs(offset?: number): Promise<{ runs: BenchmarkRunSummary[]; more: boolean }>;
  /** Null while the run still has the revision that is known already. */
  run(runId: string, knownRevision?: number): Promise<BenchmarkReport | null>;
  cancel(runId: string): Promise<BenchmarkReport>;
  setPinned(runId: string, pinned: boolean): Promise<void>;
  remove(runId: string): Promise<void>;
  answer(resultId: string): Promise<BenchmarkAnswer>;
}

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
export function createBenchmarkClient(request: (path: string, method?: string, body?: object) => Promise<unknown>): BenchmarkClient {
  const ask = async <T>(path: string, method?: string, body?: object) => camelKeys(await request(path, method, body)) as T;
  const run = (id: string) => `/api/benchmarks/runs/${encodeURIComponent(id)}`;
  const bot = (alias: string) => `/api/bots/${encodeURIComponent(alias)}/benchmarks`;
  return {
    suites: async () => (await ask<{ suites: BenchmarkSuite[] }>("/api/benchmarks/catalog")).suites,
    check: (alias, plan) => ask(`${bot(alias)}/preflight`, "POST", serializePlan(plan)),
    start: async (alias, revision) => (await ask<{ id: string }>(`${bot(alias)}/runs`, "POST", { revision })).id,
    runs: (offset = 0) => ask(`/api/benchmarks/runs?offset=${offset}`),
    run: async (id, revision) => {
      const answer = await ask<BenchmarkReport | { unchanged: true }>(revision === undefined ? run(id) : `${run(id)}?revision=${revision}`);
      return "unchanged" in answer ? null : answer;
    },
    cancel: (id) => ask(`${run(id)}/cancel`, "POST"),
    setPinned: async (id, pinned) => { await ask(run(id), "PATCH", { pinned }); },
    remove: async (id) => { await ask(run(id), "DELETE"); },
    answer: (id) => ask(`/api/benchmarks/instances/${encodeURIComponent(id)}`),
  };
}
