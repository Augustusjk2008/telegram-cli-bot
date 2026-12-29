/** An in-memory stand-in for the evaluations of a host: a run that answers a question every second, and two older ones. */
import {
  BENCHMARK_CLIS,
  type BenchmarkAnswer,
  type BenchmarkCheck,
  type BenchmarkChoice,
  type BenchmarkCli,
  type BenchmarkClient,
  type BenchmarkFamily,
  type BenchmarkPlan,
  type BenchmarkReport,
  type BenchmarkResult,
  type BenchmarkResultStatus,
  type BenchmarkRunSummary,
  type BenchmarkSuite,
  type CliOptions,
  type BenchmarkLadder, type BenchmarkTarget, type LadderAbility, type LadderWeights,
} from "./benchmarks";
import { WebApiClientError, type CliParamsPayload } from "./types";

const CALL_MS = 900;
/** What ended without an answer. */
const UNANSWERED: BenchmarkResultStatus[] = ["cancelled", "interrupted", "model_timeout", "provider_error", "cli_error", "sandbox_error"];
const NO_PYTHON = "评分需要运行模型编写的程序，隔离执行环境尚未提供";
const NO_BLENDER = "题目需要 Blender 建模环境，尚未提供";
const NO_IMAGES = "所选模型不能读取图片，或未能确认";
const FAMILIES: [string, boolean, string | null][] = [
  ["registers", false, null], ["gridpaths", false, null], ["lines", false, null], ["exprlang", false, NO_PYTHON],
  ["shapes", true, null], ["tangle", true, null], ["dials", true, null], ["solid_drawing", true, NO_BLENDER],
];
const MORE_FAMILIES: [string, boolean, string | null][] = [
  ["schedule", false, null], ["relevance", false, null], ["ledger", false, NO_PYTHON], ["solid_text", false, NO_BLENDER],
];

function families(kinds: typeof FAMILIES, count: number): BenchmarkFamily[] {
  return kinds.map(([id, image, unavailable]) => ({
    id, image, unavailable, questionIds: Array.from({ length: count }, (_, index) => `${id}-${index}`),
  }));
}

const PICTURES = ["shapes", "dials", "tangle", "views", "folding", "circuit", "maze", "gears", "differ", "strands", "part", "rebuild", "turn", "twins"];
const suiteOf = (id: string, questionIds: string[]): BenchmarkSuite => ({
  id,
  families: [...new Set(questionIds.map((question) => question.split("-")[0]))].map((family) => ({
    id: family, image: PICTURES.includes(family), unavailable: null, questionIds: questionIds.filter((question) => question.startsWith(`${family}-`)),
  })),
});
const SUITES: BenchmarkSuite[] = [
  suiteOf("quick@1.1", [
    "journal-0", "conflict-3", "ricochet-2", "mutants-1", "threads-3", "network-0", "dials-0", "maze-1", "differ-2", "policy-3", "revisions-3",
    "scribe-0",
  ]),
  suiteOf("full@1.1", [
    "registers-0", "gridpaths-0", "machine-0", "machine-3", "conflict-0", "conflict-3", "journal-0", "wiring-0", "evidence-0", "rotor-1",
    "ricochet-1", "towers-1", "draft-0", "twenty-0", "ricochet-2", "guests-0", "flowshop-0", "unlock-0", "exprvalue-0", "repair-0", "threads-0",
    "threads-3", "mutants-0", "mutants-1", "alias-0", "alias-2", "matches-1", "steps-1", "cipher-0", "swaps-0", "network-0", "network-1", "shapes-0",
    "dials-0", "tangle-0", "views-0", "folding-0", "circuit-0", "circuit-3", "maze-1", "gears-1", "differ-1", "maze-2", "differ-2", "strands-0",
    "strands-1", "lines-0", "lines-1", "revisions-0", "revisions-2", "revisions-3", "policy-0", "policy-3", "policy-4", "records-0", "records-3",
    "typeset-1", "vigil-0", "scribe-0", "scribe-1",
  ]),
  suiteOf("space-facts@1.0", Object.entries({
    part: 3, rebuild: 2, turn: 3, twins: 2, assembly: 3, snake: 2, shadow: 2, links: 2, slices: 1, "facts-zh": 10, "facts-en": 10,
  }).flatMap(([family, count]) => Array.from({ length: count }, (_, index) => `${family}-${index}`))),
];
SUITES[1].ladder = true;
/** Whatever is not listed is reasoning. */
const ABILITIES: Record<Exclude<LadderAbility, "reasoning" | "efficiency">, string[]> = {
  coding: ["exprvalue", "repair", "threads", "mutants", "alias", "matches", "steps", "cipher", "swaps", "network"],
  seeing: PICTURES,
  instructions: ["lines", "revisions", "policy", "records", "typeset", "vigil", "scribe"],
};
const abilityOf = (family: string) => (Object.keys(ABILITIES) as (keyof typeof ABILITIES)[]).find((id) => ABILITIES[id].includes(family)) || "reasoning";
/** How often the models on the ladder are right. */
const SKILLS: Record<string, number> = {
  "claude-opus-5-6 high": 0.95, "claude-opus-5-6 low": 0.84, "gpt-6.3-astra high": 0.86, "deepseek-v4-pro high": 0.9, "claude-sonnet-5-6 high": 0.62,
};
/** Two older runs were made with this one, which is no longer offered. */
const OLDER: BenchmarkSuite = { id: "legacy-24@1.0", families: families(FAMILIES, 3) };

const readsImages = (choice: BenchmarkChoice) => choice.cliType !== "deepseek";
const familyOf = (questionId: string) => [...SUITES, OLDER].flatMap((suite) => suite.families).find((family) => family.questionIds.includes(questionId))!;

/** The same number for the same text, from 0 to 1. */
function chance(text: string) {
  let hash = 7;
  for (const letter of text) hash = Math.imul(hash ^ letter.charCodeAt(0), 0x01000193);
  hash = Math.imul(hash ^ (hash >>> 15), 0x85ebca6b);
  hash = Math.imul(hash ^ (hash >>> 13), 0xc2b2ae35);
  return ((hash ^ (hash >>> 16)) >>> 0) / 2 ** 32;
}

type Run = { report: BenchmarkReport; startedAt: number };

export class MockBenchmarks implements BenchmarkClient {
  private checked = new Map<string, { plan: BenchmarkPlan; runId?: string }>();
  private held: Run[] = [];
  private serial = 0;
  private weights: LadderWeights = { reasoning: 38, coding: 24, seeing: 19, instructions: 14, efficiency: 5 };

  constructor(private readonly readOptions: (cliType: BenchmarkCli) => CliParamsPayload) {
    const questionIds = OLDER.families.filter((family) => !family.unavailable).flatMap((family) => family.questionIds);
    const settings = { executionProfile: "standardized" as const, repetitions: 1, concurrency: 1 };
    const claude = { cliType: "claude" as const, provider: "official", effort: "high" };
    const [codex, deepseek]: BenchmarkChoice[] = [
      { cliType: "codex", provider: "official", model: "gpt-6.3-astra", effort: "high" },
      { cliType: "deepseek", provider: "deepseek", model: "deepseek-v4-pro", effort: "high" },
    ];
    for (const [days, targets] of [
      [9, [{ ...claude, model: "claude-opus-5-6" }, codex, deepseek]],
      [5, [{ ...claude, model: "claude-opus-5-6" }, { ...claude, model: "claude-opus-5-6", effort: "low" }]],
      [4, [{ ...claude, model: "claude-sonnet-5-6" }]],
    ] as [number, BenchmarkChoice[]][]) {
      this.add({ suiteId: SUITES[1].id, questionIds: SUITES[1].families.flatMap((family) => family.questionIds), settings, targets }, Date.now() - days * 86_400_000);
      this.advance(this.held[0]);
      for (const target of this.held[0].report.targets) target.onLadder = true;
    }
    this.add({
      suiteId: OLDER.id, questionIds, settings: { ...settings, repetitions: 3 },
      targets: [{ ...claude, model: "claude-sonnet-5-6" }],
    }, Date.now() - 26 * 3_600_000);
    this.add({
      suiteId: OLDER.id, questionIds, settings,
      targets: [
        { cliType: "codex", provider: "official", model: "gpt-6.3-astra", effort: "medium" },
        { ...claude, model: "claude-opus-5-6" },
        { cliType: "deepseek", provider: "deepseek", model: "deepseek-v4-pro", effort: "high" },
      ],
    }, Date.now() - 3 * 3_600_000);
  }

  private add(plan: BenchmarkPlan, startedAt: number) {
    const id = `run_${++this.serial}`;
    const targets = plan.targets.map((choice, index) => ({
      ...choice, id: `${id}_${index}`, cliVersion: choice.cliType === "codex" ? "0.180.0" : choice.cliType === "claude" ? "2.1.358" : "0.3.0",
      provider: choice.provider || "official", status: "queued", stopReason: null,
    }));
    const instances = plan.questionIds.flatMap((questionId) => Array.from({ length: plan.settings.repetitions }, (_, index) => index + 1)
      .flatMap((repetition) => targets.map((target): BenchmarkResult => ({
        id: `${target.id}_${questionId}_${repetition}`, targetId: target.id, questionId, repetition, family: familyOf(questionId).id,
        status: familyOf(questionId).image && !readsImages(target) ? "unsupported" : "queued",
        comparisonKey: `key-${questionId}`, maxScore: 100, score: null, startedAt: null, durationMs: null, outputTokens: null,
        costAmount: null, costCurrency: null, errorCode: null,
      }))));
    this.held.unshift({
      startedAt,
      report: {
        id, title: "", suiteId: plan.suiteId, settings: plan.settings, status: "queued", stopReason: null,
        createdAt: startedAt, startedAt, finishedAt: null, revision: 1, pinned: false, targets, instances,
      },
    });
    return id;
  }

  /** Catches up with the clock. */
  private advance({ report, startedAt }: Run) {
    if (report.finishedAt) return;
    const sent = report.instances.filter((result) => result.status !== "unsupported");
    const answered = Math.floor(((Date.now() - startedAt) / CALL_MS) * report.settings.concurrency);
    let changed = false;
    sent.forEach((result, index) => {
      if (result.status !== "queued" && result.status !== "running") return;
      const next = index < answered ? "done" : index < answered + report.settings.concurrency ? "running" : "queued";
      if (next === "done") this.grade(report, result);
      changed ||= next !== result.status;
      if (next === "running" && result.status !== next) result.startedAt = Date.now();
      if (next !== "done") result.status = next;
    });
    const done = answered >= sent.length;
    report.status = done ? "completed" : "running";
    if (done) report.finishedAt = startedAt + Math.ceil(sent.length / report.settings.concurrency) * CALL_MS;
    if (changed || done) report.revision += 1;
  }

  private grade(report: BenchmarkReport, result: BenchmarkResult) {
    const target = report.targets.find((item) => item.id === result.targetId)!;
    const text = `${target.model}|${result.questionId}|${result.repetition}`;
    const luck = chance(text);
    const skill = SKILLS[`${target.model} ${target.effort}`];
    const status: BenchmarkResultStatus = report.suiteId === SUITES[1].id && skill
      ? (chance(`${report.id}|${target.effort}|${text}`) < skill ? "passed" : "incorrect")
      : luck < 0.68 ? "passed" : luck < 0.8 ? "partial" : luck < 0.96 ? "incorrect" : "cli_error";
    Object.assign(result, {
      status,
      score: status === "passed" ? 100 : status === "partial" ? 25 + 25 * Math.floor(chance(`${text}s`) * 3) : status === "incorrect" ? 0 : null,
      durationMs: 6_000 + Math.round(chance(`${text}t`) * 50_000),
      outputTokens: 400 + Math.round(chance(`${text}o`) * 4_000),
      costAmount: target.cliType === "deepseek" ? null : (0.02 + chance(`${text}c`) * 0.12).toFixed(6),
      costCurrency: target.cliType === "deepseek" ? null : "USD",
      errorCode: status === "cli_error" ? "model_token_limit" : null,
    });
  }

  /** Counted when it is read, like on the host. */
  private seen(report: BenchmarkReport): BenchmarkReport {
    const offered = report.finishedAt && SUITES.some((suite) => suite.id === report.suiteId);
    return { ...structuredClone(report), resumable: offered ? report.instances.filter((result) => UNANSWERED.includes(result.status)).length : 0 };
  }

  private find(runId: string) {
    const run = this.held.find((item) => item.report.id === runId);
    if (!run) throw new WebApiClientError("评测记录不存在", { status: 404, code: "benchmark_not_found" });
    this.advance(run);
    return run;
  }

  async suites() {
    return structuredClone(SUITES);
  }

  async options() {
    return Object.fromEntries(BENCHMARK_CLIS.map((cliType) => [cliType, this.readOptions(cliType)])) as CliOptions;
  }

  async check(plan: BenchmarkPlan): Promise<BenchmarkCheck> {
    if (new Set(plan.targets.map((target) => JSON.stringify(target))).size < plan.targets.length) {
      throw new WebApiClientError("请选择 1 到 8 个不同的评测对象", { status: 400, code: "benchmark_invalid_selection" });
    }
    const targets = plan.targets.map((choice): BenchmarkCheck["targets"][number] => {
      const images = readsImages(choice) ? [] : plan.questionIds.filter((id) => familyOf(id).image);
      const calls = (plan.questionIds.length - images.length) * plan.settings.repetitions;
      return {
        calls,
        status: !calls ? "blocked" : images.length ? "limited" : "ready",
        resolved: { cliVersion: "1.0.0", provider: choice.provider || "official", model: choice.model || null, effort: choice.effort || null },
        problems: calls ? [] : [{ code: "benchmark_unsupported", message: "所选工具无法完成所选的任何题目" }],
        warnings: choice.model ? [] : [{ code: "model_unknown", message: "未指定模型，将使用 CLI 自己的默认模型" }],
        unsupported: images.length ? [{ message: NO_IMAGES, questionIds: images }] : [],
      };
    });
    const ready = targets.every((target) => !target.problems.length);
    const revision = ready ? `checked_${++this.serial}` : null;
    if (revision) this.checked.set(revision, { plan: structuredClone(plan) });
    return { calls: targets.reduce((sum, target) => sum + target.calls, 0), ready, problems: [], targets, revision };
  }

  async start(revision: string) {
    const checked = this.checked.get(revision);
    if (!checked) {
      throw new WebApiClientError("检查结果已失效，请重新检查", { status: 409, code: "benchmark_preflight_expired" });
    }
    checked.runId ??= this.add(checked.plan, Date.now());
    return checked.runId;
  }

  async runs(offset = 0) {
    this.held.forEach((run) => this.advance(run));
    const runs = this.held.slice(offset, offset + 50).map(({ report }): BenchmarkRunSummary => {
      const { instances, ...run } = this.seen(report);
      return {
        ...run,
        targets: run.targets.map((target) => {
          const counts: BenchmarkRunSummary["targets"][number]["counts"] = {};
          const own = instances.filter((result) => result.targetId === target.id);
          for (const result of own) counts[result.status] = (counts[result.status] || 0) + 1;
          return { ...target, counts, results: own.map((result) => [result.status, 1]) };
        }),
      };
    });
    return { runs, more: this.held.length > offset + 50 };
  }

  async run(runId: string, knownRevision?: number) {
    const { report } = this.find(runId);
    return report.revision === knownRevision ? null : this.seen(report);
  }

  async cancel(runId: string) {
    const { report } = this.find(runId);
    if (!report.finishedAt) {
      for (const result of report.instances) if (result.status === "queued" || result.status === "running") result.status = "cancelled";
      Object.assign(report, { status: "cancelled", finishedAt: Date.now(), revision: report.revision + 1 });
    }
    return this.seen(report);
  }

  async resume(runId: string) {
    const run = this.find(runId);
    const { report } = run;
    if (!this.seen(report).resumable) throw new WebApiClientError("没有可以继续的题目", { status: 409, code: "benchmark_nothing_to_resume" });
    let answered = 0;
    for (const result of report.instances) {
      if (UNANSWERED.includes(result.status)) Object.assign(result, { status: "queued", startedAt: null, durationMs: null, outputTokens: null, costAmount: null, costCurrency: null, errorCode: null });
      else if (result.status !== "unsupported") answered += 1;
    }
    run.startedAt = Date.now() - (answered / report.settings.concurrency) * CALL_MS;
    Object.assign(report, { status: "running", stopReason: null, startedAt: run.startedAt, finishedAt: null, revision: report.revision + 1 });
    return this.seen(report);
  }

  async setPinned(runId: string, pinned: boolean) {
    this.find(runId).report.pinned = pinned;
  }

  async remove(runId: string) {
    const run = this.find(runId);
    if (run.report.targets.some((target) => target.onLadder)) {
      throw new WebApiClientError("请先解除固定，或移出天梯", { status: 409, code: "benchmark_run_protected" });
    }
    this.held = this.held.filter((item) => item !== run);
  }

  private standing(target: BenchmarkTarget, { instances }: BenchmarkReport) {
    const solved = { reasoning: 0, coding: 0, seeing: 0, instructions: 0, efficiency: 0 };
    let unanswered = 0;
    const own = instances.filter((result) => result.targetId === target.id && result.durationMs !== null);
    const text = own.filter((result) => !PICTURES.includes(result.family));
    const mean = (values: number[]) => Math.round(values.reduce((sum, value) => sum + value, 0) / values.length);
    for (const result of instances) {
      if (result.targetId !== target.id) continue;
      if (result.score === null) unanswered += 1;
      if (result.status === "passed") solved[abilityOf(result.family)] += 1;
    }
    const tokensPerQuestion = mean(text.map((result) => result.outputTokens || 0));
    // The same scale as on the host.
    solved.efficiency = text.filter((result) => result.status === "passed").length * Math.min(1, Math.max(0, 1 - Math.log2(tokensPerQuestion / 4000) / 4));
    return { solved, unanswered, tokensPerQuestion, msPerQuestion: mean(own.map((result) => result.durationMs!)) };
  }

  async ladder(): Promise<BenchmarkLadder> {
    return structuredClone({
      suiteId: SUITES[1].id,
      abilities: (Object.keys(this.weights) as LadderAbility[]).map((id) => ({
        id, weight: this.weights[id],
        questions: SUITES[1].families.filter((family) => (id === "efficiency" ? !family.image : abilityOf(family.id) === id)).reduce((sum, family) => sum + family.questionIds.length, 0),
      })),
      results: this.held.flatMap(({ report }) => report.targets.filter((target) => target.onLadder)
        .map((target) => ({ ...target, runId: report.id, createdAt: report.createdAt, ...this.standing(target, report) }))),
    });
  }

  private onLadder(targetId: string) {
    const { report } = this.held.find((run) => run.report.targets.some((target) => target.id === targetId))!;
    return { report, target: report.targets.find((target) => target.id === targetId)! };
  }

  async enterLadder(targetId: string, acceptUnanswered: boolean) {
    const { report, target } = this.onLadder(targetId);
    const { unanswered } = this.standing(target, report);
    if (unanswered && !acceptUnanswered) {
      throw new WebApiClientError(`有 ${unanswered} 题没有该模型的有效结果，在天梯上按 0 分计。`, { status: 409, code: "benchmark_ladder_unanswered" });
    }
    target.onLadder = true;
  }

  async leaveLadder(targetId: string) {
    this.onLadder(targetId).target.onLadder = false;
  }

  async setLadderWeights(weights: LadderWeights) {
    this.weights = weights;
  }

  async answer(resultId: string): Promise<BenchmarkAnswer> {
    const report = this.held.map((run) => run.report).find((item) => item.instances.some((result) => result.id === resultId))!;
    const result = report.instances.find((item) => item.id === resultId)!;
    const target = report.targets.find((item) => item.id === result.targetId)!;
    const right = Math.round((result.score ?? 0) / 25);
    return {
      ...structuredClone(result),
      inputTokens: result.durationMs === null ? null : 1_240,
      reasoningTokens: null,
      identityMismatch: false,
      question: {
        prompt: "Registers start at A=69, B=81, C=70, D=87. Repeat this block exactly 24 times, statements in order.\n1. A = (A*8 + B) mod 97\n2. if A is even: swap B and C\n\nEnd with one line: ANSWER: A,B,C,D",
        expected: "ANSWER: 51,10,86,33",
        images: [],
      },
      answer: result.score === null ? null : `ANSWER: ${["51", "10", "86", "33"].map((value, index) => (index < right ? value : "7")).join(",")}`,
      checks: result.score === null ? null
        : Object.fromEntries([1, 2, 3, 4].map((item) => [String(item), item <= right || (result.family === "facts" && item === 4 ? null : false)])),
      reason: null,
      attempt: result.durationMs === null ? null : { startedAt: report.createdAt, reportedModel: target.model, toolCount: 0, outputTruncated: false },
    };
  }
}
