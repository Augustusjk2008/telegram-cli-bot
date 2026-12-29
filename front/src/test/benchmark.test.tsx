import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { changeTarget, draftOf, newDraft, type Draft } from "../components/benchmark/draft";
import { bestOf, climb, moveEdge, pointsOf, runsBefore, shortfall, shownPoints, weightsOf } from "../components/benchmark/ladder";
import { buildSheet, columnResults, halvesOf, isSplit, totalsOf } from "../components/benchmark/results";
import { BenchmarkScreen } from "../screens/BenchmarkScreen";
import {
  createBenchmarkClient, type BenchmarkLadder, type BenchmarkReport, type BenchmarkResult, type BenchmarkResultStatus, type BenchmarkRunSummary,
  type LadderBase, type LadderExtra,
} from "../services/benchmarks";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { WebApiClientError, type CliParamsPayload } from "../services/types";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

/** `results` lists for each target how its questions ended, one status for each repetition. */
function report(id: string, results: Record<string, BenchmarkResultStatus[]>[], change: Partial<BenchmarkResult> = {}): BenchmarkReport {
  return {
    id, title: "", suiteId: "legacy-24@1.0", status: "completed", stopReason: null, createdAt: 1, startedAt: 1,
    finishedAt: 2, revision: 1, pinned: false, settings: { executionProfile: "standardized", repetitions: 1, concurrency: 1 },
    targets: results.map((_, index) => ({
      id: `${id}-${index}`, cliType: "codex", cliVersion: "1", provider: "official", model: `model-${index}`, effort: null,
      status: "completed", stopReason: null,
    })),
    instances: results.flatMap((questions, index) => Object.entries(questions).flatMap(([questionId, statuses]) => statuses.map((status, item) => ({
      id: `${id}-${index}-${questionId}-${item}`, targetId: `${id}-${index}`, questionId, family: questionId.split("-")[0],
      repetition: item + 1, status, comparisonKey: `same-${questionId}`, maxScore: 100,
      score: { passed: 100, partial: 50, incorrect: 0 }[status as string] ?? null,
      startedAt: 1, durationMs: 1000, outputTokens: 10, costAmount: "0.1", costCurrency: "USD", errorCode: null, ...change,
    })))),
  };
}

test("a comparison uses only questions with the same grading that every target was asked", () => {
  const first = report("a", [{ "registers-0": ["passed"], "registers-1": ["incorrect"], "dials-0": ["unsupported"], "lines-0": ["passed"] }]);
  const second = report("b", [{ "registers-0": ["incorrect"], "registers-1": ["incorrect"], "dials-0": ["passed"], "lines-0": ["passed"] }]);
  second.instances.find((result) => result.questionId === "lines-0")!.comparisonKey = "graded differently";
  const sheet = buildSheet([{ run: first, targetId: "a-0" }, { run: second, targetId: "b-0" }], true);

  expect(sheet.blocks.map((block) => [block.key, block.rows.map((row) => row.number)])).toEqual([["registers", [1, 2]]]);
  expect(sheet.blocks[0].rows.map((row) => isSplit(sheet.columns, row.key))).toEqual([true, false]);
  expect(totalsOf(columnResults(sheet, sheet.columns[0]))).toMatchObject({ passed: 1, graded: 2, costs: [{ currency: "USD", amount: 0.2 }] });
});

test("space and knowledge are also counted apart, and a fact can stay open", async () => {
  const run = report("a", [{ "turn-0": ["passed"], "links-0": ["incorrect"], "facts-zh-0": ["partial"], "facts-en-0": ["passed"] }]);
  const halves = () => {
    const sheet = buildSheet([{ run, targetId: "a-0" }]);
    return halvesOf(sheet, sheet.columns[0]).map(({ name, totals }) => [name, totals.passed, totals.graded, totals.credit]);
  };
  expect(halves()).toEqual([]);
  run.suiteId = "space-facts@1.0";
  expect(halves()).toEqual([["空间", 1, 2, 0.5], ["知识", 1, 2, 0.75]]);

  const client = new MockWebBotClient();
  const { instances, ...summary } = run;
  vi.spyOn(client.benchmarks, "runs").mockResolvedValue({ more: false, runs: [{ ...summary, targets: [{ ...run.targets[0], counts: { passed: 2 } }] }] });
  vi.spyOn(client.benchmarks, "run").mockResolvedValue(run);
  vi.spyOn(client.benchmarks, "answer").mockResolvedValue({
    ...instances[2], inputTokens: 1, reasoningTokens: null, identityMismatch: false, question: null, answer: "ANSWER: {}",
    checks: { "1": true, "2": false, "3": null }, reason: null, attempt: null,
  });
  const { user } = await openPage(client);
  await user.click(await screen.findByRole("button", { name: /^空间与知识 40 题.*1970/ }));
  await user.click(await screen.findByRole("button", { name: "A · 中文知识 1 · 部分得分" }));
  const checks = await screen.findByRole("list", { name: "判分项" });
  expect(within(checks).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["第 1 项正确", "第 2 项错误", "第 3 项未作答"]);
});

test("a run of an older suite is asked again with the questions that are left of it", () => {
  const run = report("a", [{ "machine-0": ["passed"], "machine-1": ["incorrect"], "machine-9": ["passed"] }]);
  run.suiteId = "challenge@1.0";
  const family = { id: "machine", image: false, unavailable: null, questionIds: ["machine-0", "machine-1", "machine-2"] };
  const suites = [
    { id: "quick@1.0", points: 0, families: [{ ...family, questionIds: ["machine-0"] }] }, { id: "full@1.0", points: 10_000, families: [family] },
  ];

  expect(draftOf(run, suites, {} as Draft)).toMatchObject({ suiteId: "full@1.0", questionIds: ["machine-0", "machine-1"] });
});

test("a new evaluation starts with the models of the last run, or else with every installed CLI", () => {
  const cli = (model: string, availability = "available") => ({ params: { model }, availability }) as unknown as CliParamsPayload;
  const options = { codex: cli("gpt"), claude: cli("opus"), deepseek: cli("", "missing") };
  const suite = { id: "quick@1.0", points: 0, families: [] };
  const last = { ...report("a", [{}, {}]), targets: [
    { cliType: "claude", provider: "official", model: "sonnet", effort: "low" }, { cliType: "deepseek", provider: "x", model: "flash", effort: null },
  ] } as unknown as BenchmarkRunSummary;

  expect(newDraft(suite, options, last).targets).toMatchObject([{ cliType: "claude", model: "sonnet", effort: "low" }]);
  // Antigravity is missing because the host is an older one.
  expect(newDraft(suite, options).targets.map((target) => target.model)).toEqual(["gpt", "opus"]);
});

test("another Antigravity model drops a depth that it does not have", () => {
  const target = { key: 1, cliType: "antigravity" as const, provider: "official", model: "neon", effort: "xhigh" };
  const models = { official: [{ id: "neon", label: "neon", reasoningEfforts: ["high", "xhigh"] }, { id: "pro", label: "pro", reasoningEfforts: ["high"] }] };
  const options = { antigravity: { params: {}, schema: {}, modelOptionsByProvider: models } as unknown as CliParamsPayload };

  expect(changeTarget(target, { model: "pro" }, options)).toMatchObject({ model: "pro", effort: "" });
  expect(changeTarget({ ...target, effort: "high" }, { model: "pro" }, options).effort).toBe("high");
});

test("errors have no grade, and most repetitions decide whether a question was solved", () => {
  const run = report("a", [
    { "registers-0": ["passed", "passed", "incorrect"], "registers-1": ["passed", "cli_error", "model_timeout"] },
    { "registers-0": ["passed"], "registers-1": ["incorrect"] },
  ]);
  const { blocks, columns } = buildSheet(run.targets.map((target) => ({ run, targetId: target.id })));

  expect(blocks[0].rows.map((row) => isSplit(columns, row.key))).toEqual([false, true]);
  expect(columns[0].marks.get(blocks[0].rows[0].key)).toMatchObject({ kind: "partial", credit: 2 / 3 });
  expect(totalsOf(run.instances.filter((result) => result.targetId === "a-0"))).toMatchObject({
    passed: 3, graded: 4, failures: [["cli_error", 1], ["model_timeout", 1]],
  });
});

test("the client speaks the host's names and keeps the keys of data", async () => {
  const request = vi.fn(async (path: string, _method?: string, _body?: object): Promise<unknown> => {
    if (path.endsWith("revision=3")) return { unchanged: true, revision: 3 };
    if (path.includes("/runs?")) return { more: false, runs: [{ id: "r", suite_id: "s", targets: [{ cli_type: "codex", counts: { format_error: 2 } }] }] };
    return { calls: 1, ready: true, revision: "x" };
  });
  const client = createBenchmarkClient(request, (raw) => raw as CliParamsPayload);

  await client.check({
    suiteId: "s", questionIds: ["q"], targets: [{ cliType: "claude", provider: "", model: "m", effort: "" }],
    settings: { executionProfile: "existing", repetitions: 2, concurrency: 1 },
  });
  expect(request).toHaveBeenLastCalledWith("/api/benchmarks/preflight", "POST", {
    suite_id: "s", question_ids: ["q"], targets: [{ cli_type: "claude", provider: null, model: "m", effort: null }],
    settings: { execution_profile: "existing", repetitions: 2, concurrency: 1 },
  });
  expect(await client.run("r", 3)).toBeNull();
  expect((await client.runs()).runs[0]).toMatchObject({ suiteId: "s", targets: [{ cliType: "codex", counts: { format_error: 2 } }] });
});

test("an older host has one suite on its ladder and says so in other words", async () => {
  const client = createBenchmarkClient(async (path) => (path.endsWith("/catalog")
    ? { suites: [{ id: "quick@1.1", ladder: false, families: [] }, { id: "full@1.1", ladder: true, families: [] }] }
    : { suite_id: "full@1.1", abilities: [], results: [{ id: "t", solved: {} }] }), (raw) => raw as CliParamsPayload);

  expect((await client.suites()).map(({ id, points }) => [id, points])).toEqual([["quick@1.1", 0], ["full@1.1", 10_000]]);
  expect(await client.ladder()).toMatchObject({ suites: [{ id: "full@1.1", points: 10_000 }], results: [{ id: "t", suiteId: "full@1.1" }] });
});

async function openPage(client = new MockWebBotClient()) {
  await client.login({ username: "127.0.0.1", password: "x" });
  render(<BenchmarkScreen client={client} onClose={() => undefined} />);
  await screen.findByRole("list", { name: "评测对象" });
  return { client, user: userEvent.setup() };
}

test("only a plan that was checked as it stands can be started", async () => {
  const { client, user } = await openPage();
  const start = vi.spyOn(client.benchmarks, "start");

  await user.click(screen.getByRole("button", { name: "检查" }));
  expect(await screen.findByRole("button", { name: "开始评测" })).toBeEnabled();
  expect(screen.getByText("部分题目")).toBeInTheDocument();
  await user.click(screen.getByRole("checkbox", { name: /权限裁决/ }));
  expect(screen.queryByRole("button", { name: "开始评测" })).not.toBeInTheDocument();

  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(screen.getByRole("button", { name: "检查" }));
  const { revision } = await check.mock.results[0].value;
  expect(check.mock.calls[0][0].questionIds).not.toContain("policy-3");
  await user.dblClick(await screen.findByRole("button", { name: "开始评测" }));
  expect(await screen.findByRole("article", { name: "评测结果" })).toHaveTextContent("评测中");
  expect(start.mock.calls).toEqual([[revision]]);
});

test("a start that the host refuses needs a new check", async () => {
  const { client, user } = await openPage();
  await user.click(screen.getByRole("button", { name: "检查" }));
  vi.spyOn(client.benchmarks, "start").mockRejectedValue(new WebApiClientError("检查结果已失效，请重新检查", { status: 409 }));
  await user.click(await screen.findByRole("button", { name: "开始评测" }));

  expect(await screen.findByText("检查结果已失效，请重新检查")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "检查" })).toBeEnabled();
});

test("a run fills in while it is under way, can be stopped and asked again", async () => {
  const client = new MockWebBotClient();
  const running = report("live", [{ "registers-0": ["passed"], "machine-0": ["running"], "gridpaths-0": ["queued"] }]);
  Object.assign(running, { status: "running", finishedAt: null });
  const done = report("live", [{ "registers-0": ["passed"], "machine-0": ["incorrect"], "gridpaths-0": ["cancelled"] }]);
  Object.assign(done, { status: "cancelled", revision: 2 });
  const { instances: _, ...summary } = running;
  vi.spyOn(client.benchmarks, "runs").mockResolvedValue({
    more: false, runs: [{ ...summary, targets: [{ ...running.targets[0], counts: { passed: 1, running: 1, queued: 1 } }] }],
  });
  vi.spyOn(client.benchmarks, "run").mockImplementation(async (_id, known) => (known === 1 ? null : running));
  const cancel = vi.spyOn(client.benchmarks, "cancel").mockResolvedValue(done);
  await client.login({ username: "127.0.0.1", password: "x" });
  render(<BenchmarkScreen client={client} onClose={() => undefined} />);
  const user = userEvent.setup();

  // The run under way is what the page opens with.
  expect(await screen.findByRole("progressbar", { name: "进度" })).toHaveAttribute("aria-valuenow", "1");
  await user.click(screen.getByRole("button", { name: "停止" }));
  await user.click(within(screen.getByRole("dialog", { name: "停止评测" })).getByRole("button", { name: "停止" }));
  expect(cancel).toHaveBeenCalledWith("live");
  expect(await screen.findByRole("button", { name: "A · 未知指令 1 · 未通过" })).toBeInTheDocument();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "再测一次" }));
  expect(within(await screen.findByRole("list", { name: "评测对象" })).getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByRole("combobox", { name: "A 模型" })).toHaveValue("__custom__");
  expect(screen.getByRole("textbox", { name: "A 自定义模型" })).toHaveValue("model-0");
  expect(screen.getByText("至多", { exact: false })).toHaveTextContent("至多 3 次调用");
});

test("a run that was stopped goes on with one click, from the list or from its page", async () => {
  const { client, user } = await openPage();
  const [entered] = (await client.benchmarks.runs()).runs.filter((run) => run.suiteId === "full@1.1");
  const stopped = (await client.benchmarks.run(entered.id))!;
  const [first, second] = stopped.instances;
  Object.assign(first, { status: "provider_error", score: null });
  Object.assign(second, { status: "cancelled", score: null });
  Object.assign(stopped, { id: "stopped", status: "cancelled", resumable: 2, targets: stopped.targets.map((target) => ({ ...target, stopReason: "cli_usage_limit" })) });
  const going = { ...structuredClone(stopped), status: "running" as const, finishedAt: null, resumable: 0, revision: 99 };
  Object.assign(going.instances[0], { status: "queued" });
  let current: BenchmarkReport = stopped;
  vi.spyOn(client.benchmarks, "runs").mockImplementation(async () => ({ more: false, runs: [{ ...current, targets: current.targets.map((target) => ({ ...target, counts: {} })) }] }));
  vi.spyOn(client.benchmarks, "run").mockImplementation(async () => current);
  const resume = vi.spyOn(client.benchmarks, "resume").mockRejectedValueOnce(new WebApiClientError("Codex 尚未登录官方账号", { status: 409, code: "account_signed_out" }))
    .mockImplementation(async () => (current = going));
  cleanup();
  render(<BenchmarkScreen client={client} onClose={() => undefined} />);
  await user.click(await screen.findByRole("button", { name: /^完整 60 题/ }));
  // A reason that all targets share needs no names.
  expect(await screen.findByText("额度已用完")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "继续 2 题" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Codex 尚未登录官方账号");
  await user.click(screen.getByRole("button", { name: /^继续 完整 60 题/ }));
  expect(await screen.findByRole("progressbar", { name: "进度" })).toBeInTheDocument();
  expect(resume.mock.calls).toEqual([["stopped"], ["stopped"]]);
  expect(screen.queryByRole("button", { name: /^继续/ })).not.toBeInTheDocument();
});

test("a run can be deleted from the list, and what shows it goes with it", async () => {
  const { user } = await openPage();
  const history = within(screen.getByRole("navigation", { name: "评测记录" }));
  const older = (await history.findAllByRole("button", { name: /^删除 旧版 24 题/ }))[1];
  await user.click(history.getAllByRole("checkbox", { name: /claude-sonnet-5-6/ })[0]);
  await user.click(history.getAllByRole("button", { name: /^旧版 24 题/ })[1]);
  await screen.findByRole("article", { name: "评测结果" });

  await user.click(older);
  await user.click(within(screen.getByRole("dialog", { name: "删除评测" })).getByRole("button", { name: "删除" }));
  await waitFor(() => expect(history.getAllByRole("button", { name: /^旧版 24 题/ })).toHaveLength(1));
  expect(screen.queryByRole("article", { name: "评测结果" })).not.toBeInTheDocument();
  expect(history.queryByRole("button", { name: /^对比/ })).not.toBeInTheDocument();
});

test("ticked targets of different runs are laid side by side, down to one question", async () => {
  const { user } = await openPage();
  const history = within(screen.getByRole("navigation", { name: "评测记录" }));
  await user.click((await history.findAllByRole("checkbox", { name: /claude-opus-5-6/ }))[0]);
  await user.click(history.getAllByRole("checkbox", { name: /claude-sonnet-5-6/ })[0]);
  await user.click(history.getByRole("button", { name: "对比 2 项" }));

  const comparison = within(await screen.findByRole("article", { name: "对比" }));
  expect(await comparison.findByText("18 道共同题目")).toBeInTheDocument();
  await user.click(comparison.getByRole("button", { name: /^B · 寄存器推演 1/ }));
  const question = within(screen.getByRole("region", { name: "寄存器推演 1" }));
  expect(await question.findByRole("heading", { name: "参考答案" })).toBeInTheDocument();
  expect(question.getByRole("group", { name: "重复" })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("region", { name: "寄存器推演 1" })).not.toBeInTheDocument();
});

test("targets of one run can be reduced to the questions that all of them were asked", async () => {
  const { user } = await openPage();
  await user.click(within(screen.getByRole("navigation", { name: "评测记录" })).getAllByRole("button", { name: /旧版 24 题/ })[0]);
  const result = within(await screen.findByRole("article", { name: "评测结果" }));
  // The third target cannot read pictures.
  expect(result.getByRole("region", { name: "图形计数" })).toBeInTheDocument();
  await user.click(result.getByRole("button", { name: "共同题目 9" }));
  expect(result.queryByRole("region", { name: "图形计数" })).not.toBeInTheDocument();
  expect(result.getByRole("row", { name: /gpt-6.3-astra/ })).toHaveTextContent(/\/[789]/);
});

test("an older host is reported instead of an empty page", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client.benchmarks, "suites").mockRejectedValue(new Error("后端还是旧版本，重启后端后即可使用"));
  render(<BenchmarkScreen client={client} onClose={() => undefined} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("后端还是旧版本");
  await waitFor(() => expect(screen.getByRole("button", { name: "重试" })).toBeEnabled());
  await act(async () => undefined);
});

/** `solved` lists the abilities in the order of the weights. */
function ladderOf(...results: [model: string, effort: string, ...solved: number[]][]): BenchmarkLadder {
  const ids = ["reasoning", "coding", "seeing", "instructions", "efficiency"] as const;
  return {
    suiteId: "full@1.1",
    suites: [{ id: "full@1.1", points: 10_000 }],
    abilities: ids.map((id, index) => ({ id, questions: [20, 10, 10, 10, 10][index], weight: [40, 25, 20, 10, 5][index] })),
    results: results.map(([model, effort, ...solved], index) => ({
      id: `t${index}`, runId: `r${index}`, suiteId: "full@1.1", cliType: "claude", cliVersion: "1", provider: "official", model, effort, status: "completed",
      stopReason: null, createdAt: index, unanswered: 0, solved: Object.fromEntries(ids.map((id, item) => [id, solved[item] ?? 0])) as LadderBase["solved"],
    })),
  };
}

test("a model stands on the ladder with its best whole result, and each thinking depth is a model", () => {
  const ladder = ladderOf(["opus", "high", 10, 10, 5, 10, 10], ["opus", "high", 20, 5, 10, 10, 10], ["opus", "low", 20, 10, 10, 9, 10], ["gpt", "high", 20, 10, 10, 10, 5]);
  const weights = weightsOf(ladder);
  const rungs = climb(ladder, weights);

  // One question is worth up to 250 points here, so 9,900 and 9,750 share a rank.
  expect(rungs.map(({ rank, points, suites: [[{ result }]] }) => [rank, result.model, result.effort, points])).toEqual([
    [1, "opus", "low", 9_900], [1, "gpt", "high", 9_750], [3, "opus", "high", 8_750],
  ]);
  // The best answers of two results are not put together.
  expect(rungs[2].suites[0].map(({ result }) => result.id)).toEqual(["t1", "t0"]);
  // Named as the best only where the models differ.
  expect(bestOf(ladder, rungs)).toEqual({ coding: 10, instructions: 10, efficiency: 10 });
  const coding = { reasoning: 5, coding: 80, seeing: 5, instructions: 10, efficiency: 0 };
  expect(climb(ladder, coding).at(-1)!.suites[0].map(({ result }) => result.id)).toEqual(["t0", "t1"]);
  const [whole] = ladderOf(["opus", "high", 20, 10, 10, 10, 10]).results;
  expect([pointsOf(ladder, weights, whole), 9_999.9, 8_750.4].map((points) => shownPoints(points, 10_000))).toEqual([10_000, 9_999, 8_750]);
});

test("each suite adds the points of its best result, which the weights leave alone", () => {
  const ladder = ladderOf(["opus", "high", 20, 10, 10, 10, 10], ["gpt", "high", 20, 10, 10, 10, 10]);
  const [{ solved: _, ...entry }] = ladder.results as LadderBase[];
  const extra = (id: string, model: string, suiteId: string, points: number): LadderExtra => ({ ...entry, id, model, suiteId, points, parts: [] });
  ladder.suites.push({ id: "space-facts@1.0", points: 5_000 }, { id: "projects@1.0", points: 5_000 });
  ladder.results.push(
    extra("s0", "gpt", "space-facts@1.0", 1_500), extra("s1", "gpt", "space-facts@1.0", 2_500), extra("p0", "gpt", "projects@1.0", 400),
    extra("p1", "flash", "projects@1.0", 3_000), extra("old", "flash", "space-facts@0.9", 5_000),
  );
  const board = (weights = weightsOf(ladder)) => climb(ladder, weights).map(({ rank, points, suites }) => [rank, points, suites.map((entries) => entries[0]?.result.id)]);

  expect(board()).toEqual([[1, 12_900, ["t1", "s1", "p0"]], [2, 10_000, ["t0", undefined, undefined]], [3, 3_000, [undefined, undefined, "p1"]]]);
  expect(board({ reasoning: 0, coding: 100, seeing: 0, instructions: 0, efficiency: 0 })).toEqual(board());
  expect(bestOf(ladder, climb(ladder, weightsOf(ladder)))).toMatchObject({ "space-facts@1.0": 2_500, "projects@1.0": 3_000 });
});

test("an edge between two weights moves only these two", () => {
  const ladder = ladderOf();
  const ids = ladder.abilities.map(({ id }) => id);
  const move = (edge: number, to: number) => Object.values(moveEdge(ids, weightsOf(ladder), edge, to));

  expect(move(1, 70.4)).toEqual([40, 30, 15, 10, 5]);
  expect([move(0, -20), move(3, 300)]).toEqual([[0, 65, 20, 10, 5], [40, 25, 20, 15, 0]]);
});

test("a result is behind the ladder only when chance hardly explains it", () => {
  const run = (id: string, statuses: BenchmarkResultStatus[]) =>
    ({ run: report(id, [Object.fromEntries(statuses.map((status, index) => [`machine-${index}`, [status]]))]), targetId: `${id}-0` });
  const list = (passed: number, missed: number, errors = 0) => [
    ...Array<BenchmarkResultStatus>(missed).fill("incorrect"), ...Array<BenchmarkResultStatus>(errors).fill("cli_error"), ...Array<BenchmarkResultStatus>(passed).fill("passed"),
  ];
  const standard = run("before", list(12, 0));

  expect(shortfall([run("now", list(7, 5))], standard)).toEqual({ shared: 12, now: 7, before: 12 });
  expect(shortfall([run("now", list(8, 4))], standard)).toBeNull();
  expect(shortfall([run("now", list(7, 1, 4))], standard)).toBeNull();
  expect(shortfall([run("now", list(7, 5))], run("before", [...list(9, 0), ...list(0, 3)]))).toBeNull();

  // Three runs that each lost too little: three questions missed every time have a chance of 1 in 64.
  const again = [run("now", list(9, 3)), run("second", list(9, 3)), run("third", list(9, 3))];
  expect(shortfall(again, standard)).toEqual({ shared: 12, now: 9, before: 12 });
  expect(shortfall([run("now", list(9, 3)), run("second", list(10, 2)), run("third", list(10, 2, 0).reverse())], standard)).toBeNull();
  // The model is back, so the two runs before say nothing about it any more.
  expect(shortfall([run("now", list(12, 0)), run("second", list(5, 7)), run("third", list(5, 7))], standard)).toBeNull();
});

test("a run is judged together with the last ones of the same model and questions", () => {
  const summary = (id: string, createdAt: number, change: Partial<BenchmarkRunSummary> = {}, counts: BenchmarkRunSummary["targets"][number]["counts"] = { passed: 1 }) => {
    const { instances: _, ...run } = report(id, [{}]);
    return { ...run, createdAt, ...change, targets: [{ ...run.targets[0], cliVersion: id, counts }] };
  };
  const run = { ...report("now", [{}]), createdAt: 9 };
  const runs = [
    summary("newer", 10), summary("live", 8, { status: "running" }), summary("c", 7), summary("failed", 6, {}, { provider_error: 9 }),
    summary("other", 5, { suiteId: "full@1.1" }), summary("a", 3), summary("b", 4),
  ];
  expect(runsBefore(runs, run, run.targets[0], 2).map(({ runId }) => runId)).toEqual(["c", "b"]);
});

test("the ladder follows its weights, and a result enters and leaves by hand", async () => {
  const { client, user } = await openPage();
  const rows = () => within(screen.getByRole("list", { name: "排名" })).getAllByRole("button", { name: /^\d/ }).map((row) => row.textContent!);
  const order = () => rows().map((name) => name.match(/deepseek|low/)?.[0]).filter(Boolean);
  await user.click(screen.getByRole("button", { name: "天梯" }));
  await screen.findByRole("list", { name: "排名" });
  expect(order()).toEqual(["deepseek", "low"]);

  // DeepSeek was not asked about pictures. The more they count, the lower it stands.
  const save = vi.spyOn(client.benchmarks, "setLadderWeights");
  screen.getByRole("slider", { name: "编程和视觉的权重" }).focus();
  await user.keyboard(`{ArrowLeft>24}`);
  expect(save).not.toHaveBeenCalled();
  await user.keyboard("{/ArrowLeft}");
  expect(save.mock.calls).toEqual([[{ reasoning: 38, coding: 0, seeing: 43, instructions: 14, efficiency: 5 }]]);
  expect(order()).toEqual(["low", "deepseek"]);

  // Without its result of the full suite, the model keeps the points of the projects.
  await user.click(screen.getByRole("button", { name: /deepseek-v4-pro/, expanded: false }));
  const entries = within(screen.getByRole("list", { name: "入榜成绩" })).getAllByRole("listitem");
  expect(entries.map((entry) => entry.querySelector("b")!.textContent)).toEqual(["完整 60 题", "项目与网页 5 题"]);
  await user.click(within(entries[0]).getByRole("button", { name: "移出天梯" }));
  await waitFor(() => expect(rows().at(-1)).toMatch(/deepseek-v4-pro.*未测/));

  // Its run is still there, and the questions without a result have to be accepted.
  await user.click(within(screen.getByRole("navigation")).getAllByRole("button", { name: /^完整 60 题/ }).at(-1)!);
  await user.click(await screen.findByRole("button", { name: "加入天梯" }));
  expect(await screen.findByRole("dialog", { name: "加入天梯" })).toHaveTextContent(/deepseek-v4-pro.*：有 14 题没有该模型的有效结果/);
  await user.click(screen.getByRole("button", { name: "加入" }));
  await waitFor(() => expect(screen.getAllByRole("button", { name: "移出天梯" })).toHaveLength(3));
  expect((await client.benchmarks.ladder()).results).toHaveLength(11);
});

test("a run that falls behind the ladder says so", async () => {
  const client = new MockWebBotClient();
  await client.login({ username: "127.0.0.1", password: "x" });
  const [entered] = (await client.benchmarks.runs()).runs.filter((run) => run.suiteId === "full@1.1" && run.targets.some(({ model }) => model === "gpt-6.3-astra"));
  const before = (await client.benchmarks.run(entered.id))!;
  const now = structuredClone(before);
  Object.assign(now, { id: "now", targets: now.targets.map((target) => ({ ...target, id: `${target.id}-now`, onLadder: false })) });
  now.instances.forEach((result, index) => Object.assign(result, { targetId: `${result.targetId}-now` }, result.targetId.endsWith("_1") && index < 60 ? { status: "incorrect", score: 0 } : {}));
  const runs = (await client.benchmarks.runs()).runs;
  vi.spyOn(client.benchmarks, "runs").mockResolvedValue({ more: false, runs: [{ ...runs[0], ...now, targets: now.targets.map((target) => ({ ...target, counts: {} })) }, ...runs] });
  const read = client.benchmarks.run.bind(client.benchmarks);
  vi.spyOn(client.benchmarks, "run").mockImplementation(async (id, known) => (id === "now" ? now : read(id, known)));
  render(<BenchmarkScreen client={client} onClose={() => undefined} />);
  const user = userEvent.setup();
  await user.click((await within(screen.getByRole("navigation")).findAllByRole("button", { name: /^完整 60 题/ }))[0]);

  const note = (await screen.findByText(/明显低于天梯/)).closest("p")!;
  expect(note).toHaveTextContent(/^gpt-6.3-astra high 明显低于天梯：60 道共同题目/);
  expect(screen.getAllByText(/明显低于天梯/)).toHaveLength(1);
  await user.click(within(note).getByRole("button", { name: "对比" }));
  expect(await screen.findByText("60 道共同题目")).toBeInTheDocument();
});

test("the weights that a drag ends with are the ones that are saved", async () => {
  const { client, user } = await openPage();
  await user.click(screen.getByRole("button", { name: "天梯" }));
  const edge = await screen.findByRole("slider", { name: "推理和编程的权重" });
  edge.hasPointerCapture = () => true;
  // Five columns of 46 have to be there, so one percent is two pixels wide.
  vi.spyOn(screen.getByRole("group", { name: "权重" }), "getBoundingClientRect").mockReturnValue({ width: 430 } as DOMRect);
  edge.setPointerCapture = () => undefined;
  fireEvent(edge, new MouseEvent("pointerdown", { bubbles: true, clientX: 500 }));
  const save = vi.spyOn(client.benchmarks, "setLadderWeights");

  // The browser can report the last step and the end before the page is drawn again.
  act(() => {
    fireEvent(edge, new MouseEvent("pointermove", { bubbles: true, clientX: 480 }));
    fireEvent(edge, new MouseEvent("pointermove", { bubbles: true, clientX: 470 }));
    fireEvent(edge, new MouseEvent("lostpointercapture", { bubbles: true }));
  });
  expect(save.mock.calls).toEqual([[{ reasoning: 23, coding: 39, seeing: 19, instructions: 14, efficiency: 5 }]]);
  expect(edge).toHaveAttribute("aria-valuenow", "23");
});

test("some results of a finished run are chosen for an empty ladder", async () => {
  const { client, user } = await openPage();
  for (const { id } of (await client.benchmarks.ladder()).results) await client.benchmarks.leaveLadder(id);
  await user.click(screen.getByRole("button", { name: "天梯" }));

  const picker = within(await screen.findByRole("region", { name: "选择成绩" }));
  const add = picker.getByRole("button", { name: "加入天梯" });
  expect(add).toBeDisabled();
  const boxes = picker.getAllByRole("checkbox");
  await user.click(boxes[0]);
  await user.click(boxes[2]);
  const enter = vi.spyOn(client.benchmarks, "enterLadder");
  await user.click(picker.getByRole("button", { name: "加入天梯 2 项" }));

  expect(within(await screen.findByRole("list", { name: "排名" })).getAllByRole("listitem")).toHaveLength(2);
  expect((await client.benchmarks.ladder()).results.map(({ id }) => id).sort()).toEqual(enter.mock.calls.map(([id]) => id).sort());
  // The others stay available.
  await user.click(screen.getByRole("button", { name: "加入成绩" }));
  expect(await screen.findAllByRole("checkbox", { name: boxes[1].getAttribute("aria-label")! })).toHaveLength(1);
});

test("the works of a batch show their models once the last one has a score", async () => {
  const { client, user } = await openPage();
  const rate = vi.spyOn(client.benchmarks, "rate");
  await user.click(await screen.findByRole("button", { name: /^作品 ?6 件待评分$/ }));
  const wall = within(await screen.findByRole("article", { name: "作品" }));
  const batch = within((await wall.findAllByRole("region"))[0]);
  const scales = () => batch.getAllByRole("slider");
  expect(batch.getAllByRole("img", { name: "模型未公布" })).toHaveLength(3);
  expect(batch.queryByText(/claude|gpt|deepseek/i)).not.toBeInTheDocument();

  scales()[0].focus();
  await user.keyboard("{End}");
  scales()[1].focus();
  // Nothing is saved before the key is let go.
  await user.keyboard("{PageUp>3}");
  expect(rate).toHaveBeenCalledTimes(1);
  await user.keyboard("{/PageUp}");
  expect(scales().map((scale) => scale.getAttribute("aria-valuetext"))).toEqual(["100 分", "70 分", "待评分"]);
  expect(batch.getAllByRole("img", { name: "模型未公布" })).toHaveLength(3);

  scales()[2].focus();
  await user.keyboard("{Home}");
  expect(batch.queryByRole("img", { name: "模型未公布" })).not.toBeInTheDocument();
  expect(batch.getAllByText(/^(claude|gpt|deepseek)-/)).toHaveLength(3);
  expect(rate.mock.calls.map(([, score]) => score)).toEqual([100, 70, 0]);
  // A page with no points at all has been judged as well.
  expect(await screen.findByRole("button", { name: /^作品 ?3 件待评分$/ })).toBeInTheDocument();
});

test("a missing image is downloaded from the page, and the plan is then checked again", async () => {
  const { client, user } = await openPage();
  await user.click(screen.getByRole("button", { name: "项目与网页 5 题" }));
  await user.click(screen.getByRole("button", { name: "检查" }));
  const box = { state: "no_image" as "no_image" | "ready", downloading: true, error: null };
  vi.spyOn(client.benchmarks, "sandbox").mockImplementation(async () => ({ ...box }));
  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(await screen.findByRole("button", { name: "下载 45 MB" }));
  expect(await screen.findByRole("button", { name: "正在下载" })).toBeDisabled();
  Object.assign(box, { state: "ready", downloading: false });
  await waitFor(() => expect(check).toHaveBeenCalledTimes(1), { timeout: 4000 });
});
