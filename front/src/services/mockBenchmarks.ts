/** An in-memory stand-in for the evaluations of a host: a run that answers a question every second, and two older ones. */
import type {
  BenchmarkAnswer,
  BenchmarkCheck,
  BenchmarkChoice,
  BenchmarkClient,
  BenchmarkFamily,
  BenchmarkPlan,
  BenchmarkReport,
  BenchmarkResult,
  BenchmarkResultStatus,
  BenchmarkRunSummary,
  BenchmarkSuite,
} from "./benchmarks";
import { WebApiClientError } from "./types";

const CALL_MS = 900;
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

const NEW_FAMILIES = ["machine", "conflict", "journal", "folding", "circuit", "wiring", "revisions", "repair", "evidence"];

/** The quick suite repeats some questions of the older ones. */
const QUICK: [string, boolean, number[]][] = [
  ["registers", false, [1]], ["gridpaths", false, [1]], ["lines", false, [1, 4]], ["shapes", true, [2]], ["dials", true, [0, 1]],
  ["tangle", true, [0, 2]], ["exprvalue", false, [0, 1]], ["views", true, [0]],
];

const SUITES: BenchmarkSuite[] = [
  { id: "core@1.0", families: QUICK.map(([id, image, seeds]) => ({ id, image, unavailable: null, questionIds: seeds.map((seed) => `${id}-${seed}`) })) },
  { id: "challenge@1.0", families: families(NEW_FAMILIES.map((id) => [id, id === "folding" || id === "circuit", null]), 3) },
  { id: "legacy-24@1.0", families: families(FAMILIES, 3) },
  { id: "legacy-96@1.0", families: families([...FAMILIES, ...MORE_FAMILIES], 8) },
  {
    id: "legacy-long@1.0",
    families: [{
      id: "longlog", image: false, unavailable: null,
      questionIds: ["1500", "24000"].flatMap((lines) => Array.from({ length: 8 }, (_, index) => `longlog-${lines}-${index}`)),
    }],
  },
];

const readsImages = (choice: BenchmarkChoice) => choice.cliType !== "deepseek";
const familyOf = (questionId: string) => SUITES.flatMap((suite) => suite.families).find((family) => family.questionIds.includes(questionId))!;

/** The same number for the same text, from 0 to 1. */
function chance(text: string) {
  let hash = 7;
  for (const letter of text) hash = Math.imul(hash ^ letter.charCodeAt(0), 0x01000193);
  hash = Math.imul(hash ^ (hash >>> 15), 0x85ebca6b);
  hash = Math.imul(hash ^ (hash >>> 13), 0xc2b2ae35);
  return ((hash ^ (hash >>> 16)) >>> 0) / 2 ** 32;
}

type Run = { report: BenchmarkReport; botAlias: string; startedAt: number };

export class MockBenchmarks implements BenchmarkClient {
  private checked = new Map<string, { botAlias: string; plan: BenchmarkPlan; runId?: string }>();
  private held: Run[] = [];
  private serial = 0;

  constructor() {
    const suite = SUITES.find((item) => item.id === "legacy-24@1.0")!;
    const questionIds = suite.families.filter((family) => !family.unavailable).flatMap((family) => family.questionIds);
    const settings = { executionProfile: "standardized" as const, repetitions: 1, concurrency: 1 };
    const claude = { cliType: "claude" as const, provider: "official", effort: "high" };
    this.add("main", {
      suiteId: suite.id, questionIds, settings: { ...settings, repetitions: 3 },
      targets: [{ ...claude, model: "claude-sonnet-5-6" }],
    }, Date.now() - 26 * 3_600_000);
    this.add("main", {
      suiteId: suite.id, questionIds, settings,
      targets: [
        { cliType: "codex", provider: "official", model: "gpt-6.3-astra", effort: "medium" },
        { ...claude, model: "claude-opus-5-6" },
        { cliType: "deepseek", provider: "deepseek", model: "deepseek-v4-pro", effort: "high" },
      ],
    }, Date.now() - 3 * 3_600_000);
  }

  private add(botAlias: string, plan: BenchmarkPlan, startedAt: number) {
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
      botAlias, startedAt,
      report: {
        id, title: "", botAlias, suiteId: plan.suiteId, settings: plan.settings, status: "queued", stopReason: null,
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
    const status: BenchmarkResultStatus = luck < 0.68 ? "passed" : luck < 0.8 ? "partial" : luck < 0.96 ? "incorrect" : "cli_error";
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

  private find(runId: string) {
    const run = this.held.find((item) => item.report.id === runId);
    if (!run) throw new WebApiClientError("评测记录不存在", { status: 404, code: "benchmark_not_found" });
    this.advance(run);
    return run;
  }

  async suites() {
    return structuredClone(SUITES);
  }

  async check(botAlias: string, plan: BenchmarkPlan): Promise<BenchmarkCheck> {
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
    if (revision) this.checked.set(revision, { botAlias, plan: structuredClone(plan) });
    return { calls: targets.reduce((sum, target) => sum + target.calls, 0), ready, problems: [], targets, revision };
  }

  async start(botAlias: string, revision: string) {
    const checked = this.checked.get(revision);
    if (checked?.botAlias !== botAlias) {
      throw new WebApiClientError("检查结果已失效，请重新检查", { status: 409, code: "benchmark_preflight_expired" });
    }
    checked.runId ??= this.add(botAlias, checked.plan, Date.now());
    return checked.runId;
  }

  async runs(offset = 0) {
    this.held.forEach((run) => this.advance(run));
    const runs = this.held.slice(offset, offset + 50).map(({ report }): BenchmarkRunSummary => {
      const { instances, ...run } = structuredClone(report);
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
    return report.revision === knownRevision ? null : structuredClone(report);
  }

  async cancel(runId: string) {
    const { report } = this.find(runId);
    if (!report.finishedAt) {
      for (const result of report.instances) if (result.status === "queued" || result.status === "running") result.status = "cancelled";
      Object.assign(report, { status: "cancelled", finishedAt: Date.now(), revision: report.revision + 1 });
    }
    return structuredClone(report);
  }

  async setPinned(runId: string, pinned: boolean) {
    this.find(runId).report.pinned = pinned;
  }

  async remove(runId: string) {
    const run = this.find(runId);
    this.held = this.held.filter((item) => item !== run);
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
      checks: result.score === null ? null : Object.fromEntries([1, 2, 3, 4].map((item) => [String(item), item <= right])),
      reason: null,
      attempt: result.durationMs === null ? null : { startedAt: report.createdAt, reportedModel: target.model, toolCount: 0, outputTruncated: false },
    };
  }
}
