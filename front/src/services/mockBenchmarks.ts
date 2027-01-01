/** An in-memory stand-in for the evaluations of a host: a run that answers a question every second, and older ones. */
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
  type BenchmarkResume,
  type BenchmarkSuite,
  type BenchmarkSandbox, type BenchmarkWork, type CliOptions,
  type BenchmarkLadder, type BenchmarkTarget, type LadderArea, type LadderModel, type LadderStanding,
} from "./benchmarks";
import { samplePage } from "./mockBenchmarkPages";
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

const PICTURES = ["shapes", "dials", "tangle", "views", "folding", "circuit", "maze", "gears", "differ", "strands", "part", "rebuild", "turn", "twins", "mosaic"];
/** The tasks, with what they are worth and the minutes for each. */
const TASKS: Record<string, [worth: number, minutes: number]> = {
  window: [1_500, 90], wal: [1_500, 90], dunlin: [3_000, 150], landing: [2_500, 45], pelican: [2_500, 45],
};
/** The programs, with what all of one length are worth and what the models score. */
const PROGRAMS: Record<string, [worth: number, scores: Record<string, number>]> = {
  "tarn-64k": [2_000, { "claude-opus-5-6": 95, "gpt-6.3-astra": 92 }],
  "tarn-200k": [3_500, { "claude-opus-5-6": 90, "gpt-6.3-astra": 80 }],
  "tarn-400k": [4_500, { "claude-opus-5-6": 84, "gpt-6.3-astra": 47 }],
};
/** The very hard questions, which nobody solves completely. */
const HARD: Record<string, Record<string, number>> = {
  kiln: { "claude-opus-5-6": 63, "gpt-6.3-astra": 71 }, scales: { "claude-opus-5-6": 48, "gpt-6.3-astra": 39 },
  mosaic: { "claude-opus-5-6": 50, "gpt-6.3-astra": 40 }, crossword: { "claude-opus-5-6": 57, "gpt-6.3-astra": 45 },
  news: { "claude-opus-5-6": 80, "gpt-6.3-astra": 25 },
};
/** What the answer page lists of them. */
const PARTS: Record<string, string[]> = {
  kiln: ["order", "cost"], scales: Array.from({ length: 30 }, (_, index) => `case_${String(index + 1).padStart(2, "0")}`),
  mosaic: ["circles", "crossings", "sheets", "strands", "gauges", "differences", "lengths", "squares", "rings", "inside"],
  crossword: ["connected", "needed", "apart", "initials", "balance", "long", "runs"],
  news: Array.from({ length: 20 }, (_, index) => String(index + 1)),
};
const OPEN = ["facts", "news"];
const programOf = (questionId: string) => PROGRAMS[questionId.slice(0, questionId.lastIndexOf("-"))];
/** What a question is worth, unless it only has its share of the rest. */
const worthOf = (questionId: string) => TASKS[questionId.split("-")[0]]?.[0] ?? (programOf(questionId) ? programOf(questionId)[0] / 3 : undefined);
const suiteOf = (id: string, points: number, questionIds: string[]): BenchmarkSuite => ({
  id, points,
  families: [...new Set(questionIds.map((question) => question.split("-")[0]))].map((family) => ({
    id: family, image: PICTURES.includes(family), unavailable: null, questionIds: questionIds.filter((question) => question.startsWith(`${family}-`)),
    ...(TASKS[family] ? { toolPolicy: TASKS[family][1] > 45 ? "project_tools" as const : "file_tools" as const, seconds: TASKS[family][1] * 60 } : {}),
  })),
});
/** The questions of each board, by the older suite they came from. */
const BOARDS: Record<string, string[][]> = {
  reasoning: [[
    "registers-0", "gridpaths-0", "machine-0", "machine-3", "conflict-0", "conflict-3", "journal-0", "wiring-0", "evidence-0", "rotor-1",
    "ricochet-1", "towers-1", "draft-0", "twenty-0", "ricochet-2", "guests-0", "flowshop-0", "unlock-0",
  ]],
  coding: [[
    "exprvalue-0", "repair-0", "threads-0", "threads-3", "mutants-0", "mutants-1", "alias-0", "alias-2", "matches-1", "steps-1", "cipher-0",
    "swaps-0", "network-0", "network-1",
  ], ["window-0", "wal-0", "dunlin-0"]],
  seeing: [[
    "shapes-0", "dials-0", "tangle-0", "views-0", "folding-0", "circuit-0", "circuit-3", "maze-1", "gears-1", "differ-1", "maze-2", "differ-2",
    "strands-0", "strands-1",
  ], Object.entries({ part: 3, rebuild: 2, turn: 3, twins: 2, assembly: 3, snake: 2, shadow: 2, links: 2, slices: 1 })
    .flatMap(([family, count]) => Array.from({ length: count }, (_, index) => `${family}-${index}`))],
  instructions: [[
    "lines-0", "lines-1", "revisions-0", "revisions-2", "revisions-3", "policy-0", "policy-3", "policy-4", "records-0", "records-3", "typeset-1",
    "vigil-0", "scribe-0", "scribe-1",
  ]],
  knowledge: [["zh", "en"].flatMap((language) => Array.from({ length: 10 }, (_, index) => `facts-${language}-${index}`))],
  attention: [Object.keys(PROGRAMS).flatMap((length) => [0, 1, 2].map((index) => `${length}-${index}`))],
  design: [["landing-0", "pelican-0"]],
  summit: [["kiln-1", "scales-1", "mosaic-0", "crossword-0", "news-0"]],
};
const POINTS = (board: string) => ({ design: 5_000 }[board] ?? 10_000);
/** The area of each very hard question. */
const CHALLENGES: Record<string, string> = { "kiln-1": "reasoning", "scales-1": "coding", "mosaic-0": "seeing", "crossword-0": "instructions", "news-0": "knowledge" };
const boardIds = Object.keys(BOARDS);
const AREAS = boardIds.filter((board) => board !== "summit");
const FULL = ["reasoning", "coding", "seeing", "instructions"].flatMap((board) => BOARDS[board][0]);
const SUITES: BenchmarkSuite[] = [
  suiteOf("quick@1.1", 0, [
    "journal-0", "conflict-3", "ricochet-2", "mutants-1", "threads-3", "network-0", "dials-0", "maze-1", "differ-2", "policy-3", "revisions-3",
    "scribe-0",
  ]),
  ...boardIds.map((board) => suiteOf(`${board}@1.${Number(board === "summit")}`, POINTS(board), BOARDS[board].flat())),
  suiteOf("all@1.3", 0, Object.values(BOARDS).flat(2)),
];
/** No longer offered, but on the ladder. */
const FORMER: BenchmarkSuite[] = [
  suiteOf("full@1.1", 0, FULL),
  suiteOf("space-facts@1.0", 0, [...BOARDS.seeing[1], ...BOARDS.knowledge[0]]),
  suiteOf("projects@1.0", 0, [...BOARDS.coding[1], ...BOARDS.design[0]]),
];
const isRanked = (suiteId: string) => [...SUITES.slice(1), ...FORMER].some(({ id }) => id === suiteId);
const WORKS = ["landing", "pelican"];
/** How often the models on the ladder are right. */
const SKILLS: Record<string, number> = {
  "claude-opus-5-6 high": 0.95, "claude-opus-5-6 low": 0.84, "gpt-6.3-astra high": 0.86, "deepseek-v4-pro high": 0.9, "claude-sonnet-5-6 high": 0.62,
};
/** Two older runs were made with this one, which is no longer offered. */
const OLDER: BenchmarkSuite = { id: "legacy-24@1.0", points: 0, families: families(FAMILIES, 3) };

/** Orbit knows no price of theirs. */
const UNPRICED = new Set<BenchmarkCli>(["deepseek", "antigravity"]);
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

/** What a result says about each part of the boards that it was asked about. */
/** Tasks, programs, facts and the very hard questions count by their score, everything else once it is solved. */
const share = (result: BenchmarkResult) => (worthOf(result.questionId) || result.family === "facts" || HARD[result.family] ? (result.score ?? 0) / 100 : Number(result.status === "passed"));
const isOpen = (result: BenchmarkResult) => result.score === null && result.status !== "submitted";

function measure(target: Pick<BenchmarkTarget, "id">, { instances }: Pick<BenchmarkReport, "instances">) {
  const own = new Map(instances.filter((result) => result.targetId === target.id).map((result) => [result.questionId, result]));
  return boardIds.flatMap((board) => BOARDS[board].flatMap((questionIds, part) => {
    const results = questionIds.map((id) => own.get(id));
    if (!results.some(Boolean)) return [];
    const all = BOARDS[board].flat();
    const usual = (POINTS(board) - all.reduce((sum, id) => sum + (worthOf(id) ?? 0), 0)) / Math.max(1, all.filter((id) => !worthOf(id)).length);
    const text = results.filter((result) => result && ["reasoning", "coding", "instructions"].includes(board) && !TASKS[result.family]) as BenchmarkResult[];
    const points = (counting: typeof results) => counting.reduce((sum, result) => sum + (result ? share(result) * (worthOf(result.questionId) ?? usual) : 0), 0);
    const total = (name: "durationMs" | "outputTokens", counting: typeof results) => (counting.every((result) => result?.[name])
      ? counting.reduce((sum, result) => sum + result![name]!, 0) : null);
    return [{
      board, part, points: points(results),
      // The very hard questions go to other areas one by one.
      marks: (board === "summit" ? questionIds.map((id) => [id]) : [questionIds]).map((ids) => {
        const counting = ids.map((id) => own.get(id));
        const full = ids.reduce((sum, id) => sum + (worthOf(id) ?? usual), 0);
        const open = counting.reduce((sum, result, index) => sum + (!result || isOpen(result) ? worthOf(ids[index]) ?? usual : 0), 0);
        return {
          area: CHALLENGES[ids[0]] ?? board, hard: board === "summit", points: points(counting), full, open,
          outputTokens: total("outputTokens", counting), durationMs: total("durationMs", counting),
        };
      }),
      lengths: board !== "attention" ? [] : Object.entries(PROGRAMS).map(([length, [full]]) => ({
        tokens: parseInt(length.slice(5)), full, points: points(results.filter((result) => result?.questionId.startsWith(length))),
      })),
      unanswered: results.filter((result) => !result || isOpen(result)).length,
      waiting: results.some((result) => result?.status === "submitted"),
      tokens: text.flatMap((result) => result.outputTokens ?? []),
    }];
  }));
}

type Run = { report: BenchmarkReport; startedAt: number };

export class MockBenchmarks implements BenchmarkClient {
  private checked = new Map<string, { plan: BenchmarkPlan; runId?: string }>();
  private held: Run[] = [];
  private serial = 0;
  private ratings = new Map<string, number>();
  private box: BenchmarkSandbox = { state: "no_image", downloading: false, error: null };

  constructor(private readonly readOptions: (cliType: BenchmarkCli) => CliParamsPayload) {
    const questionIds = OLDER.families.filter((family) => !family.unavailable).flatMap((family) => family.questionIds);
    const settings = { executionProfile: "standardized" as const, repetitions: 1, concurrency: 1 };
    const claude = { cliType: "claude" as const, provider: "official", effort: "high" };
    const [codex, deepseek]: BenchmarkChoice[] = [
      { cliType: "codex", provider: "official", model: "gpt-6.3-astra", effort: "high" },
      { cliType: "deepseek", provider: "deepseek", model: "deepseek-v4-pro", effort: "high" },
    ];
    const opus = { ...claude, model: "claude-opus-5-6" };
    for (const [days, suite, targets] of [
      [9, 0, [opus, codex, deepseek]],
      [5, 0, [opus, { ...opus, effort: "low" }]],
      [4, 0, [{ ...claude, model: "claude-sonnet-5-6" }]],
      [3.5, 1, [opus, codex]],
      [3, 2, [opus, codex, deepseek]],
      [2.5, 3, [opus, codex, deepseek]],
      [2.2, 4, [opus, codex]],
      [2, 2, [opus, codex, deepseek]],
    ] as [number, number, BenchmarkChoice[]][]) {
      const { id, families: kinds } = [...FORMER, ...SUITES.filter((item) => ["attention@1.0", "summit@1.1"].includes(item.id))][suite];
      this.add({ suiteId: id, questionIds: kinds.flatMap((family) => family.questionIds), settings, targets }, Date.now() - days * 86_400_000);
      const { report } = this.held[0];
      this.advance(this.held[0]);
      if (days === 2) continue;
      for (const target of report.targets) target.onLadder = true;
      for (const { id: work, status } of report.instances) if (status === "submitted") this.ratings.set(work, 40 + Math.round(chance(work) * 55));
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
    report.status = !done ? "running" : sent.some(({ status }) => status === "cancelled") ? "incomplete" : "completed";
    if (done) report.finishedAt = startedAt + Math.ceil(sent.length / report.settings.concurrency) * CALL_MS;
    if (changed || done) report.revision += 1;
  }

  private grade(report: BenchmarkReport, result: BenchmarkResult) {
    const target = report.targets.find((item) => item.id === result.targetId)!;
    const text = `${target.model}|${result.questionId}|${result.repetition}`;
    const luck = chance(text);
    const work = WORKS.includes(result.family);
    const hard = HARD[result.family];
    const usual = programOf(result.questionId)?.[1] ?? hard;
    const skill = SKILLS[`${target.model} ${target.effort}`];
    const status: BenchmarkResultStatus = report.suiteId === FORMER[0].id && skill
      ? (chance(`${report.id}|${target.effort}|${text}`) < skill ? "passed" : "incorrect")
      : work ? "submitted" : worthOf(result.questionId) || hard ? "partial"
        : luck < 0.68 ? "passed" : luck < 0.8 ? "partial" : luck < 0.96 ? "incorrect" : "cli_error";
    Object.assign(result, {
      status,
      score: usual ? (usual[target.model!] ?? Math.max(5, 2 * usual["gpt-6.3-astra"] - usual["claude-opus-5-6"])) + Math.round(chance(text) * 8) - 4
        : status === "passed" ? 100 : status === "partial" ? 25 + 25 * Math.floor(chance(`${text}s`) * 3) : status === "incorrect" ? 0 : null,
      durationMs: (TASKS[result.family] ? 20 : usual ? 6 : 1) * (6_000 + Math.round(chance(`${text}t`) * 50_000)),
      outputTokens: 400 + Math.round(chance(`${text}o`) * 4_000),
      costAmount: UNPRICED.has(target.cliType) ? null : (0.02 + chance(`${text}c`) * 0.12).toFixed(6),
      costCurrency: UNPRICED.has(target.cliType) ? null : "USD",
      errorCode: status === "cli_error" ? "cli_failed" : null,
    });
  }

  /** Counted when it is read, like on the host. */
  private seen(report: BenchmarkReport): BenchmarkReport {
    const offered = report.finishedAt && (isRanked(report.suiteId) || report.suiteId === SUITES[0].id);
    const seen = structuredClone(report);
    for (const result of seen.instances) {
      const score = this.ratings.get(result.id);
      if (score !== undefined) Object.assign(result, { score, status: score === 100 ? "passed" : score ? "partial" : "incorrect" });
    }
    const suite = SUITES.find(({ id, points }) => id === report.suiteId && points);
    if (suite && new Set(seen.instances.map(({ questionId }) => questionId)).size === suite.families.flatMap(({ questionIds }) => questionIds).length) {
      for (const target of seen.targets) target.points = measure(target, seen).reduce((sum, { points }) => sum + points, 0);
    }
    const open = offered ? seen.instances.filter((result) => UNANSWERED.includes(result.status)) : [];
    // A question that was never asked has no session.
    for (const result of open) result.continuable = Boolean(result.startedAt);
    return { ...seen, ranked: isRanked(report.suiteId), resumable: open.length, continuable: open.filter(({ continuable }) => continuable).length };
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
    const problems = this.box.state !== "ready" && plan.questionIds.some((id) => familyOf(id).toolPolicy === "project_tools" || id === "scales-1")
      ? [{ code: "docker_no_image", message: "尚未下载所选题目的运行环境" }] : [];
    const ready = !problems.length && targets.every((target) => !target.problems.length);
    const revision = ready ? `checked_${++this.serial}` : null;
    if (revision) this.checked.set(revision, { plan: structuredClone(plan) });
    return { calls: targets.reduce((sum, target) => sum + target.calls, 0), ready, problems, targets, revision };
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

  async resume(runId: string, { concurrency, instanceIds }: BenchmarkResume) {
    const run = this.find(runId);
    const { report } = run;
    if (!this.seen(report).resumable) throw new WebApiClientError("没有可以继续的题目", { status: 409, code: "benchmark_nothing_to_resume" });
    if (concurrency) report.settings = { ...report.settings, concurrency };
    let answered = 0;
    for (const result of report.instances) {
      if (UNANSWERED.includes(result.status) && (!instanceIds || instanceIds.includes(result.id))) Object.assign(result, { status: "queued", startedAt: null, durationMs: null, outputTokens: null, costAmount: null, costCurrency: null, errorCode: null });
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

  async exportRuns(runIds: string[]) {
    const chosen = runIds.length ? runIds.map((id) => this.find(id)) : this.held.filter(({ report }) => report.finishedAt);
    if (chosen.some(({ report }) => !report.finishedAt)) throw new WebApiClientError("评测还没有结束，不能导出", { status: 409, code: "benchmark_run_busy" });
    return new Blob([JSON.stringify(chosen)], { type: "application/zip" });
  }

  async importRuns(file: Blob) {
    let runs: Run[];
    try {
      runs = JSON.parse(await file.text()) as Run[];
    } catch {
      throw new WebApiClientError("不是有效的评测记录文件", { status: 400, code: "benchmark_import_invalid" });
    }
    const known = new Set(this.held.map(({ report }) => report.id));
    const added = runs.filter(({ report }) => !known.has(report.id));
    for (const { report } of added) for (const target of report.targets) target.onLadder = false;
    this.held = [...this.held, ...added].sort((left, right) => right.report.createdAt - left.report.createdAt);
    const ids = (list: Run[]) => list.map(({ report }) => report.id);
    return { imported: ids(added), existing: ids(runs.filter((run) => !added.includes(run))) };
  }

  async ladder(): Promise<BenchmarkLadder> {
    const models = new Map<string | null, { target: BenchmarkTarget; report: BenchmarkReport }[]>();
    for (const { report } of this.held) {
      const seen = this.seen(report);
      for (const target of seen.targets) {
        if (!target.onLadder) continue;
        models.set(target.model, [...(models.get(target.model) || []), { target, report: seen }]);
      }
    }
    return structuredClone({
      suiteId: "all@1.3",
      boards: boardIds.map((id) => ({ id, suiteId: `${id}@1.${Number(id === "summit")}`, points: POINTS(id) })),
      areas: AREAS.map((id) => ({ id, points: POINTS(id) + (Object.values(CHALLENGES).includes(id) ? 2_000 : 0) })),
      models: [...models.values()].map((entries): LadderModel => {
        // Of all results, the best answer to each question counts.
        const answers = new Map<string, BenchmarkResult>();
        const merit = (result: BenchmarkResult) => [share(result), Number(!isOpen(result)), -(result.outputTokens ?? Number.MAX_VALUE)];
        for (const { target, report } of entries) {
          for (const result of report.instances) {
            const known = answers.get(result.questionId);
            if (result.targetId !== target.id) continue;
            const gain = known ? merit(result).map((value, index) => value - merit(known)[index]).find(Boolean) ?? 0 : 1;
            if (gain > 0) answers.set(result.questionId, result);
          }
        }
        const best = measure({ id: "best" }, { instances: [...answers.values()].map((result) => ({ ...result, targetId: "best" })) });
        const counted = (targetId: string, board: string) => BOARDS[board].flat().filter((id) => answers.get(id)?.targetId === targetId && !isOpen(answers.get(id)!)).length;
        const boards = Object.fromEntries(boardIds.map((id): [string, LadderStanding] => {
          const counting = best.filter(({ board }) => board === id);
          return [id, {
            points: counting.reduce((sum, { points }) => sum + points, 0), waiting: counting.some(({ waiting }) => waiting),
            lengths: counting.flatMap(({ lengths }) => lengths),
            missing: BOARDS[id].flatMap((questionIds, part) => (counting.some((item) => item.part === part) ? [] : questionIds)),
          }];
        }));
        const tokens = best.flatMap((item) => item.tokens);
        const mean = tokens.length ? Math.round(tokens.reduce((sum, count) => sum + count, 0) / tokens.length) : null;
        const marks = best.flatMap((item) => item.marks);
        const areas = Object.fromEntries(AREAS.map((id): [string, LadderArea] => {
          const counting = marks.filter(({ area }) => area === id);
          const full = POINTS(id) + (Object.values(CHALLENGES).includes(id) ? 2_000 : 0);
          const asked = counting.reduce((sum, mark) => sum + mark.full, 0);
          const total = (name: "durationMs" | "outputTokens") => (!counting.length || counting.some((mark) => mark[name] === null) ? null
            : counting.reduce((sum, mark) => sum + mark[name]!, 0));
          const hard = counting.find((mark) => mark.hard);
          return [id, {
            points: counting.reduce((sum, { points }) => sum + points, 0), open: Math.max(0, Math.round(full - asked)) + counting.reduce((sum, { open }) => sum + open, 0),
            outputTokens: total("outputTokens"), durationMs: total("durationMs"),
            challenge: full === POINTS(id) ? null : { points: hard && !hard.open ? hard.points : null, full: 2_000 },
          }];
        }));
        const { cliType, provider, model, effort } = entries[0].target;
        return {
          cliType, provider, model, effort, boards, areas, tokensPerQuestion: mean,
          points: Object.values(boards).reduce((sum, { points }) => sum + points, 0),
          results: entries.map(({ target, report }) => ({
            id: target.id, runId: report.id, suiteId: report.suiteId, createdAt: report.createdAt, cliType: target.cliType, cliVersion: target.cliVersion, provider: target.provider, effort: target.effort,
            boards: boardIds.filter((id) => counted(target.id, id)), questions: boardIds.reduce((sum, id) => sum + counted(target.id, id), 0),
          })),
        };
      }),
    });
  }

  private onLadder(targetId: string) {
    const { report } = this.held.find((run) => run.report.targets.some((target) => target.id === targetId))!;
    return { report, target: report.targets.find((target) => target.id === targetId)! };
  }

  async enterLadder(targetId: string, acceptUnanswered: boolean) {
    const { report, target } = this.onLadder(targetId);
    const unanswered = measure(target, report).reduce((sum, part) => sum + part.unanswered, 0);
    if (unanswered && !acceptUnanswered) {
      throw new WebApiClientError(`有 ${unanswered} 题没有该模型的有效结果，在天梯上暂按 0 分计。`, { status: 409, code: "benchmark_ladder_unanswered" });
    }
    target.onLadder = true;
  }

  async leaveLadder(targetId: string) {
    this.onLadder(targetId).target.onLadder = false;
  }

  async works() {
    return this.held.map(({ report }) => this.seen(report)).flatMap((report) => report.instances.flatMap((result): BenchmarkWork[] => {
      if (!WORKS.includes(result.family) || result.durationMs === null) return [];
      const { cliType, cliVersion, provider, model, effort } = report.targets.find((target) => target.id === result.targetId)!;
      const { id, targetId, questionId, family, repetition, score } = result;
      return [{ id, runId: report.id, targetId, questionId, family, repetition, createdAt: report.createdAt, score, cliType, cliVersion, provider, model, effort }];
    }));
  }

  workUrl(workId: string) {
    const [family] = workId.split("_").slice(-2)[0].split("-");
    return samplePage(family, Math.floor(chance(workId) * 97));
  }

  async rate(workId: string, score: number | null) {
    if (score === null) this.ratings.delete(workId);
    else this.ratings.set(workId, score);
  }

  async sandbox() {
    return { ...this.box };
  }

  async downloadSandbox() {
    if (this.box.state !== "ready") {
      this.box = { state: "no_image", downloading: true, error: null };
      window.setTimeout(() => { this.box = { state: "ready", downloading: false, error: null }; }, 3_000);
    }
    return this.sandbox();
  }

  async answer(resultId: string): Promise<BenchmarkAnswer> {
    const report = this.held.map((run) => this.seen(run.report)).find((item) => item.instances.some((result) => result.id === resultId))!;
    const result = report.instances.find((item) => item.id === resultId)!;
    const target = report.targets.find((item) => item.id === result.targetId)!;
    const right = Math.round((result.score ?? 0) / 25);
    if (TASKS[result.family]) return this.projectAnswer(report, result);
    if (programOf(result.questionId)) return this.programAnswer(report, result);
    const parts = PARTS[result.family] ?? ["1", "2", "3", "4"];
    const reached = Math.round(((result.score ?? 0) / 100) * parts.length);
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
        : Object.fromEntries(parts.map((name, index) => [name, index < reached || (OPEN.includes(result.family) && index === parts.length - 1 ? null : false)])),
      ...(result.family === "kiln" && result.score !== null ? { cost: 1391 + 12 * (100 - result.score), bestCost: 1391 } : {}),
      ...(result.family === "crossword" && result.score !== null ? { crossings: Math.round(9 + 18 * result.score / 100), mostCrossings: 27, mistakes: 2 } : {}),
      reason: null,
      errorMessage: result.errorCode ? "stream disconnected before completion: error sending request (connection reset by peer)" : null,
      attempt: result.durationMs === null ? null : { startedAt: report.createdAt, reportedModel: target.model, toolCount: 0, outputTruncated: false },
    };
  }

  private programAnswer(report: BenchmarkReport, result: BenchmarkResult): BenchmarkAnswer {
    const thousands = parseInt(result.questionId.slice(5));
    const missed = Math.round((100 - (result.score ?? 0)) / 6);
    const hidden = ["bead.vine.sort", "bell.weir.pack", "hive.salt.sift", "stem.pier.lash", "tide.mast.wind", "vane.dome.scan", "domeyard + fernarch", "fernarch + forkoast"];
    return {
      ...structuredClone(result),
      inputTokens: thousands * 1_000, reasoningTokens: null, identityMismatch: false,
      question: {
        prompt: `TARN\n\nA program is a list of modules.\n\n⋯⋯ 省略 ${(thousands * 2_600 - 12_000).toLocaleString("en-US")} 个字符 ⋯⋯\n\nEnd with one line: ANSWER: {…}`,
        expected: 'ANSWER: {"1":"ok","2":"unit","3":"closed","4":"ok"}', images: [],
      },
      answer: 'ANSWER: {"1":"ok","2":"unit","3":"ok","4":"ok"}',
      checks: Object.fromEntries([
        ...Array.from({ length: 12 }, (_, index) => [String(index + 1), index < missed / 2 ? false : index === 11 && missed > 4 ? null : true]),
        ...hidden.map((name, index) => [name, index >= missed / 2]),
      ]),
      reason: null, misreported: Math.floor(missed / 4),
      attempt: { startedAt: report.createdAt, reportedModel: report.targets.find((target) => target.id === result.targetId)!.model, toolCount: 0, outputTruncated: false },
    };
  }

  private projectAnswer(report: BenchmarkReport, result: BenchmarkResult): BenchmarkAnswer {
    const work = WORKS.includes(result.family);
    const broken = { window: 17, wal: 27, dunlin: 70 }[result.family] ?? 0;
    const damaged = work || result.score === 100 ? [] : ["会话从开始到触发"];
    const repaired = Math.round(((result.score ?? 0) / 100) * broken) + damaged.length;
    const names = ["合并后仍能撤回发出过的结果", "负值的合并", "空闲来源不再拖住水位线", "先触发，再回收"];
    return {
      ...structuredClone(result),
      inputTokens: 912_400,
      reasoningTokens: null,
      identityMismatch: false,
      question: {
        prompt: work ? "请用一个网页画一只正在骑自行车的鹈鹕。" : "Repair the Python project in the project folder.", expected: null, images: [],
        toolPolicy: work ? "file_tools" : "project_tools",
      },
      answer: work ? "页面写好了。" : "The project is repaired.",
      checks: work ? null : Object.fromEntries([
        ...Array.from({ length: broken }, (_, index) => [`${names[index % names.length]}（${index + 1}）`, index < repaired]),
        ["会话从开始到触发", !damaged.length], ["不同的键互不影响", true],
      ]),
      reason: null,
      ...(work ? { hasWork: true } : {
        repaired, broken, damaged,
        changes: "diff --git a/engine/merge.py b/engine/merge.py\n--- a/engine/merge.py\n+++ b/engine/merge.py\n@@ -18,5 +18,6 @@ def merge(left, right):\n     merged = Session(left.key)\n-    merged.created = left.created\n+    merged.created = max(left.created, right.created)\n+    merged.sent = left.sent + right.sent\n     merged.start = min(left.start, right.start)\n     return merged\n",
      }),
      attempt: {
        startedAt: report.createdAt, reportedModel: report.targets.find((target) => target.id === result.targetId)!.model, toolCount: 64, outputTruncated: false,
      },
    };
  }
}
