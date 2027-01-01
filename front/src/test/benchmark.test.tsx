import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { changeTarget, draftOf, leaveOut, newDraft, testedQuestions, type Draft } from "../components/benchmark/draft";
import { Elapsed } from "../components/benchmark/Elapsed";
import { climb, OVERALL, rivalOf, runsBefore, shortfall, shownShare, sortBy, sourcesOf, standardsOf, TOKENS } from "../components/benchmark/ladder";
import { boardsOf, buildSheet, columnResults, isSplit, reachOf, totalsOf } from "../components/benchmark/results";
import { BenchmarkScreen } from "../screens/BenchmarkScreen";
import {
  createBenchmarkClient, type BenchmarkLadder, type BenchmarkReport, type BenchmarkResult, type BenchmarkResultStatus, type BenchmarkRunSummary, type BenchmarkTarget,
} from "../services/benchmarks";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { RealWebBotClient } from "../services/realWebBotClient";
import { WebApiClientError, type CliParamsPayload } from "../services/types";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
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

test("a run over several boards counts each apart, and a fact can stay open", async () => {
  const client = new MockWebBotClient();
  const suites = await client.benchmarks.suites();
  const run = report("a", [{ "turn-0": ["passed"], "links-0": ["incorrect"], "facts-zh-0": ["partial"], "facts-en-0": ["passed"] }]);
  const boards = () => {
    const sheet = buildSheet([{ run, targetId: "a-0" }]);
    return boardsOf(sheet, sheet.columns[0], suites).map(({ name, totals }) => [name, totals.passed, totals.graded, totals.credit]);
  };
  expect(boards()).toEqual([]);
  Object.assign(run, { suiteId: "space-facts@1.0", ranked: true });
  expect(boards()).toEqual([["视觉空间", 1, 2, 0.5], ["知识", 1, 2, 0.75]]);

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

test("what went wrong stands in place of the missing answer", async () => {
  const client = new MockWebBotClient();
  const run = report("a", [{ "turn-0": ["cli_error"], "turn-1": ["provider_error"], "turn-2": ["passed"] }]);
  run.suiteId = "space-facts@1.0";
  run.targets[0].stopReason = "cli_usage_limit";
  const { instances, ...summary } = run;
  instances[0].errorCode = "cli_failed";
  vi.spyOn(client.benchmarks, "runs").mockResolvedValue({ more: false, runs: [{ ...summary, targets: [{ ...run.targets[0], counts: { passed: 1 } }] }] });
  vi.spyOn(client.benchmarks, "run").mockResolvedValue(run);
  vi.spyOn(client.benchmarks, "answer").mockImplementation(async (id) => {
    const result = instances.find((item) => item.id === id)!;
    return { ...result, inputTokens: 1, reasoningTokens: null, identityMismatch: false, question: null, answer: null, checks: null, reason: result.errorCode,
      errorMessage: result.errorCode && "stream disconnected", attempt: null };
  });
  const { user } = await openPage(client);
  await user.click(await screen.findByRole("button", { name: /^空间与知识 40 题.*1970/ }));
  const answers = async (name: RegExp) => {
    await user.click(screen.getByRole("button", { name }));
    const heading = await screen.findByRole("heading", { name: "回答" });
    return [heading.nextElementSibling!.textContent, heading.nextElementSibling!.getAttribute("data-tone")];
  };
  await screen.findByRole("button", { name: /^A · .* 1 · CLI 出错/ });
  expect(await answers(/^A · .* 1 · CLI 出错/)).toEqual(["CLI 异常退出\nstream disconnected", "danger"]);
  expect(screen.getAllByText(/CLI 异常退出/)).toHaveLength(1);
  // Never asked, because an earlier question had used up the quota.
  expect(await answers(/^A · .* 2 · 服务出错/)).toEqual(["额度已用完", "danger"]);
  // The answer has expired.
  expect(await answers(/^A · .* 3 · 通过/)).toEqual(["没有保存的回答", null]);
});

test("without the right to run evaluations everything can be seen and nothing changed", async () => {
  const client = new MockWebBotClient();
  await client.login({ username: "127.0.0.1", password: "x" });
  const options = vi.spyOn(client.benchmarks, "options");
  render(<BenchmarkScreen client={client} canRun={false} onClose={() => undefined} />);
  const user = userEvent.setup();
  const forbidden = /^(新评测|导入|再测一次|继续 .*|停止|固定|取消固定|删除.*|加入天梯|加入成绩|移出天梯|补测.*|评测.*|开始评测|评分 .*|清除 .*)$/;
  const nothing = () => {
    expect(screen.queryAllByRole("button", { name: forbidden })).toEqual([]);
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
  };

  await user.click(await screen.findByRole("button", { name: "天梯" }));
  const places = await screen.findByRole("list", { name: "排名" });
  await user.click(within(places).getAllByRole("button")[0]);
  await user.click(screen.getAllByRole("button", { name: "答题卡" })[0]);
  await screen.findByRole("article", { name: "评测结果" });
  nothing();
  await user.click(screen.getByRole("button", { name: "天梯" }));
  await user.click(within(await screen.findByRole("list", { name: "排名" })).getAllByRole("button")[0]);
  await screen.findByRole("list", { name: "入榜成绩" });
  nothing();
  await user.click(screen.getByRole("button", { name: "关闭" }));
  await user.click(screen.getByRole("button", { name: "作品" }));
  expect((await screen.findAllByRole("button", { name: /^打开 / })).length).toBeGreaterThan(0);
  nothing();
  expect(options).not.toHaveBeenCalled();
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

test("ticked records take their answered questions off the sheet, and give back only what they took", () => {
  const run = report("a", [{ "machine-0": ["passed"], "machine-1": ["cli_error", "incorrect"], "machine-2": ["provider_error"], "machine-3": ["model_timeout"], "machine-4": ["unsupported"] },
    { "machine-2": ["submitted"] }]);
  expect(testedQuestions(run, "a-0")).toEqual(["machine-0", "machine-1", "machine-3"]);
  expect(testedQuestions(run, "a-1")).toEqual(["machine-2"]);

  const ids = ["machine-0", "machine-1", "machine-2", "machine-3"];
  const suite = { id: "all@1.1", points: 0, families: [{ id: "machine", image: false, unavailable: null, questionIds: ids }] };
  // The last question was taken off by hand.
  const start = { suiteId: suite.id, questionIds: ids.slice(0, 3), tested: {}, dropped: [] } as unknown as Draft;
  const one = leaveOut(start, suite, { one: ["machine-0", "machine-1", "machine-3"] });
  expect(one.questionIds).toEqual(["machine-2"]);
  // Put back by hand, and another record changes nothing about it.
  const both = leaveOut({ ...one, questionIds: ["machine-0", "machine-2"] }, suite, { ...one.tested, two: ["machine-0", "machine-1", "machine-2"] });
  expect(both.questionIds).toEqual(["machine-0"]);
  const two = leaveOut(both, suite, { two: both.tested.two });
  expect(two.questionIds).toEqual(["machine-0"]);
  expect(leaveOut(two, suite, {}).questionIds).toEqual(["machine-0", "machine-1", "machine-2"]);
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

test("another OpenCode service brings a model of its own, and a depth only stays where it is listed", () => {
  const target = { key: 1, cliType: "opencode" as const, provider: "gate", model: "flash", effort: "high" };
  const models = {
    gate: [{ id: "flash", label: "flash", reasoningEfforts: ["high"] }, { id: "plain", label: "plain", reasoningEfforts: [] }],
    other: [{ id: "deep", label: "deep", reasoningEfforts: ["high", "max"] }],
  };
  const options = { opencode: { params: {}, schema: {}, modelOptionsByProvider: models } as unknown as CliParamsPayload };

  expect(changeTarget(target, { provider: "other" }, options)).toMatchObject({ model: "deep", effort: "high" });
  expect(changeTarget(target, { model: "plain" }, options)).toMatchObject({ model: "plain", effort: "" });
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
  const client = createBenchmarkClient(request, (raw) => raw as CliParamsPayload, vi.fn());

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

test("a run starts at 0 although the clock of the host is 20 seconds slow", async () => {
  vi.useFakeTimers({ now: Date.parse("2026-12-30T10:00:20.900Z") });
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ ok: true, data: { runs: [], more: false } }), {
    headers: { date: "Wed, 30 Dec 2026 10:00:00 GMT" },
  }));
  await new RealWebBotClient().benchmarks.runs();

  const { container } = render(<Elapsed from={Date.parse("2026-12-30T10:00:00.300Z")} to={null} />);
  expect(container.textContent).toBe("0 秒");
  act(() => { vi.advanceTimersByTime(5_000); });
  expect(container.textContent).toMatch(/^[45] 秒$/);
});

test("an older host has no boards and says so", async () => {
  const client = createBenchmarkClient(async () => ({ suite_id: "full@1.1", abilities: [], results: [] }), (raw) => raw as CliParamsPayload, vi.fn());
  await expect(client.ladder()).rejects.toThrow("重启 Orbit");
});

async function openPage(client = new MockWebBotClient()) {
  await client.login({ username: "127.0.0.1", password: "x" });
  render(<BenchmarkScreen client={client} canRun onClose={() => undefined} />);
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

test("a new evaluation leaves out what an older record of another suite has answered", async () => {
  const { client, user } = await openPage();
  const calls = () => Number(/(\d+) 次调用/.exec(document.querySelector(".bench-calls")!.textContent!)![1]);
  await user.click(screen.getByRole("button", { name: "全部 119 题" }));
  const all = calls();
  await user.click(screen.getByRole("button", { name: "去掉已测题目" }));
  const records = within(screen.getByRole("region", { name: "已测记录" }));
  const record = records.getAllByRole("checkbox", { name: /claude-opus-5-6.*完整 60 题/ })[0];
  await user.click(record);
  await waitFor(() => expect(record).toBeChecked());
  expect(record.closest("label")).toHaveTextContent("本套已测 60 题");
  expect(calls()).toBe((all / 119) * 59);
  expect(screen.getByRole("button", { name: "寄存器推演 1" })).toHaveAttribute("aria-pressed", "false");

  // Another suite is chosen with the same records.
  await user.click(screen.getByRole("button", { name: "编程 17 题" }));
  expect(calls()).toBe((all / 119) * 3);
  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(screen.getByRole("button", { name: "检查" }));
  expect(check.mock.calls[0][0].questionIds).toEqual(["window-0", "wal-0", "dunlin-0"]);
  await waitFor(() => expect(record).toBeEnabled());
  await user.click(record);
  expect(calls()).toBe((all / 119) * 17);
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
  render(<BenchmarkScreen client={client} canRun onClose={() => undefined} />);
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

test("a run that was stopped goes on in its sessions or in new ones, from the list or from its page", async () => {
  const { client, user } = await openPage();
  const [entered] = (await client.benchmarks.runs()).runs.filter((run) => run.suiteId === "full@1.1");
  const stopped = (await client.benchmarks.run(entered.id))!;
  const [first, second] = stopped.instances;
  Object.assign(first, { status: "provider_error", score: null, errorCode: "cli_busy", continuable: true });
  Object.assign(second, { status: "cancelled", score: null, continuable: false });
  Object.assign(stopped, { id: "stopped", status: "cancelled", resumable: 2, continuable: 1, targets: stopped.targets.map((target) => ({ ...target, stopReason: "cli_usage_limit" })) });
  const going = { ...structuredClone(stopped), status: "running" as const, finishedAt: null, resumable: 0, revision: 99 };
  Object.assign(going.instances[0], { status: "queued" });
  let current: BenchmarkReport = stopped;
  vi.spyOn(client.benchmarks, "runs").mockImplementation(async () => ({ more: false, runs: [{ ...current, targets: current.targets.map((target) => ({ ...target, counts: {} })) }] }));
  vi.spyOn(client.benchmarks, "run").mockImplementation(async () => current);
  const resume = vi.spyOn(client.benchmarks, "resume").mockRejectedValueOnce(new WebApiClientError("Codex 尚未登录官方账号", { status: 409, code: "account_signed_out" }))
    .mockImplementation(async () => (current = going));
  cleanup();
  render(<BenchmarkScreen client={client} canRun onClose={() => undefined} />);
  await user.click(await screen.findByRole("button", { name: /^完整 60 题/ }));
  // A reason that all targets share needs no names.
  expect(await screen.findByText("额度已用完")).toBeInTheDocument();

  const choose = async (opener: RegExp, choice: string) => {
    await user.click(screen.getByRole("button", { name: opener }));
    await user.click(within(screen.getByRole("dialog", { name: "继续评测" })).getByRole("button", { name: choice }));
  };
  await choose(/^继续 2 题$/, "取消");
  expect(resume).not.toHaveBeenCalled();
  await choose(/^继续 2 题$/, "在原会话中继续");
  expect(await screen.findByRole("alert")).toHaveTextContent("Codex 尚未登录官方账号");
  await user.click(screen.getByRole("button", { name: /^继续 完整 60 题/ }));
  await user.selectOptions(within(await screen.findByRole("dialog", { name: "继续评测" })).getByRole("combobox", { name: "同时作答" }), "3");
  // The first question can wait. The other one has no session.
  const dialog = within(await screen.findByRole("dialog", { name: "继续评测" }));
  await user.click(dialog.getByRole("checkbox", { name: /服务繁忙$/ }));
  expect(dialog.getByRole("heading", { name: "继续 1 题" })).toBeInTheDocument();
  expect(dialog.queryByRole("button", { name: "在原会话中继续" })).not.toBeInTheDocument();
  await user.click(dialog.getByRole("checkbox", { name: /已停止$/ }));
  expect(dialog.getByRole("button", { name: "新会话重新开始" })).toBeDisabled();
  await user.click(dialog.getByRole("checkbox", { name: /已停止$/ }));
  await user.click(dialog.getByRole("button", { name: "新会话重新开始" }));
  expect(await screen.findByRole("progressbar", { name: "进度" })).toBeInTheDocument();
  expect(resume.mock.calls).toEqual([["stopped", { session: "same" }], ["stopped", { session: "new", concurrency: 3, instanceIds: [second.id] }]]);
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
  render(<BenchmarkScreen client={client} canRun onClose={() => undefined} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("后端还是旧版本");
  await waitFor(() => expect(screen.getByRole("button", { name: "重试" })).toBeEnabled());
  await act(async () => undefined);
});

/** The points in the two areas, null for one that was never asked. */
function ladderOf(...models: [model: string, coding: number | null, design: number | null, tokens?: number | null][]): BenchmarkLadder {
  const full: Record<string, number> = { coding: 12_000, design: 5_000 };
  return {
    suiteId: "all@1.3",
    boards: [{ id: "coding", suiteId: "coding@1.0", points: 10_000 }, { id: "design", suiteId: "design@1.0", points: 5_000 }, { id: "summit", suiteId: "summit@1.1", points: 2_000 }],
    areas: Object.entries(full).map(([id, points]) => ({ id, points })),
    models: models.map(([model, coding, design, tokens = null], index) => {
      const points = Object.entries({ coding, design });
      return {
        cliType: "claude", provider: "official", model, effort: "high", points: (coding ?? 0) + (design ?? 0), tokensPerQuestion: tokens,
        boards: Object.fromEntries(points.map(([id, value]) => [id, { points: value ?? 0, waiting: false, lengths: [], missing: value === null ? [`${id}-0`] : [] }])),
        areas: Object.fromEntries(points.map(([id, value]) => [id, { points: value ?? 0, open: value === null ? full[id] : 0, outputTokens: tokens, durationMs: 1, challenge: null }])),
        results: [{ id: `t${index}`, runId: `r${index}`, suiteId: "all@1.3", createdAt: index, cliType: "claude", provider: "official", cliVersion: "1", effort: "high", boards: ["coding"], questions: 2 }],
      };
    }),
  };
}

test("only models that were asked everything have a rank, and an area places everybody who answered something of it", () => {
  const ladder = ladderOf(["opus", 9_000, 3_000, 5_000], ["sonnet", 12_000, null, 900], ["gpt", 8_000, 3_500]);
  const rungs = climb(ladder);
  const names = (by: string) => sortBy(rungs, by).map(({ model }) => model.model);
  // A model that lacks a board waits below, whatever its points, and is never above the first one.
  expect(rungs.map(({ rank, model, missing }) => [rank, model.model, missing])).toEqual([[1, "opus", []], [2, "gpt", []], [null, "sonnet", ["design-0"]]]);
  expect(rungs.map(({ share }) => shownShare(share))).toEqual([100, 96, 100]);
  expect([names(OVERALL), names("coding"), names("design"), names(TOKENS)]).toEqual([
    ["opus", "gpt", "sonnet"], ["sonnet", "opus", "gpt"], ["gpt", "opus", "sonnet"], ["sonnet", "opus", "gpt"]]);
  expect(rungs.map(({ places }) => places)).toEqual([{ coding: 2, design: 2 }, { coding: 3, design: 1 }, { coding: 1 }]);
  // The first place is compared with the second one, and everybody else with the first.
  expect(rungs.map((rung) => rivalOf(rungs, rung)?.model.model)).toEqual(["gpt", "opus", "opus"]);
  expect(rivalOf(climb(ladderOf(["alone", 1, 1])), climb(ladderOf(["alone", 1, 1]))[0])).toBeNull();
  // Only a full score reads as one.
  expect([100, 99.8, 99.4, 0].map(shownShare)).toEqual([100, 99, 99, 0]);
});

test("no two models share a place: of equal scores, the one with fewer output tokens stands first", () => {
  const ladder = ladderOf(["slow", 9_000, 4_000, 200], ["unknown", 9_000, 4_000], ["frugal", 9_000, 4_000, 100], ["fast", 9_000, 4_000, 200], ["best", 9_500, 4_000, 900]);
  for (const area of Object.values(ladder.models[0].areas)) area.durationMs = 90;
  const rungs = climb(ladder);
  expect(rungs.map(({ rank, model }) => `${rank} ${model.model}`)).toEqual(["1 best", "2 frugal", "3 fast", "4 slow", "5 unknown"]);
  expect(sortBy(rungs, "design").map(({ places, model }) => `${places.design} ${model.model}`)).toEqual(["1 frugal", "2 fast", "3 slow", "4 best", "5 unknown"]);
  // Equal in everything, they still have places of their own, whatever their order in the answer of the host.
  const twins = ladderOf(["x", 9_000, 4_000], ["y", 9_000, 4_000]);
  const names = () => climb(twins).map(({ rank, places, model }) => `${rank} ${places.coding} ${model.model}`);
  expect(names()).toEqual(["1 1 x", "2 2 y"]);
  twins.models.reverse();
  expect(names()).toEqual(["1 1 x", "2 2 y"]);
});

test("the score of a model comes from several CLIs and thinking depths, and a run is compared with its own depth only", () => {
  const ladder = ladderOf(["opus", 9_000, 4_000], ["gpt", 8_000, 4_000]);
  const [{ results }] = ladder.models;
  results.push({ ...results[0], id: "max", cliType: "opencode", effort: "max", questions: 3 }, { ...results[0], id: "again", questions: 2 },
    { ...results[0], id: "beaten", effort: "low", boards: [], questions: 0 });
  expect(sourcesOf(ladder.models[0])).toEqual(["Claude Code high", "OpenCode max"]);
  const against = (id: string, effort: string) => standardsOf(ladder, { id, model: "opus", effort } as BenchmarkTarget).map((result) => result.id);
  expect([against("new", "high"), against("new", "max"), against("new", "low"), against("again", "high")]).toEqual([["t0", "again"], ["max"], [], []]);
});

test("the longest text at which a model still scores nearly as much", () => {
  const reach = (...shares: (number | null)[]) => reachOf(shares.map((share, index) => ({ tokens: [64, 200, 400][index], share })));
  expect([reach(0.8, 0.68, 0.7), reach(0.8, 0.67, 0.8), reach(0.8, 0.9, 0.1)]).toEqual([400, 64, 200]);
  // Nothing is known about a text that was not asked, unless a shorter one was too long already.
  expect([reach(0.8, 0.8, null), reach(0.8, 0.1, null), reach(0, 0, 0), reach(null, 0.5, 0.5), reach()]).toEqual([null, 64, null, null, null]);
});

test("the scores at each length stand beside a result, and a false report beside an answer", async () => {
  const { user } = await openPage();
  await user.click(await within(screen.getByRole("navigation", { name: "评测记录" })).findByRole("button", { name: /^注意力 9 题/ }));
  const result = within(await screen.findByRole("article", { name: "评测结果" }));
  const row = result.getByRole("row", { name: /gpt-6.3-astra/ });
  const [, ...scores] = /64K (\d+) · 200K (\d+) · 400K (\d+)/.exec(row.textContent!)!.map(Number);
  expect(row).toHaveTextContent("有效长度 200K");
  expect(result.getByRole("region", { name: "长程序 400K" })).toHaveTextContent(String(scores[2]));
  await user.click(result.getByRole("button", { name: /^B · 长程序 400K 1 ·/ }));
  const answer = within(screen.getByRole("region", { name: "长程序 400K 1" }));
  expect((await answer.findByText("误报")).nextSibling).toHaveTextContent(/^[1-9]$/);
  expect(answer.getByRole("list", { name: "判分项" })).toHaveTextContent("bead.vine.sort错误");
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

/** jsdom has no modal dialogs. */
const sheet = HTMLDialogElement.prototype;
sheet.showModal ??= function showModal(this: HTMLDialogElement) { this.open = true; this.querySelector("button")?.focus(); };
sheet.close ??= function close(this: HTMLDialogElement) { this.open = false; };

test("the table sorts by an area, and the sheet of a model compares it and asks what it misses", async () => {
  const { client, user } = await openPage();
  const rows = () => within(screen.getByRole("list", { name: "排名" })).getAllByRole("button");
  await user.click(screen.getByRole("button", { name: "天梯" }));
  await screen.findByRole("list", { name: "排名" });
  expect(rows().map((row) => row.getAttribute("aria-label")!.split(" ")[0])).toEqual(["第", "第", "未测完", "未测完"]);
  const [first, second] = rows().map((row) => row.getAttribute("aria-label")!.split(" ")[3]);

  // The arrow keys step through the models in the order of the table.
  await user.click(rows()[0]);
  const dialog = () => screen.getByRole("dialog", { name: /^(claude|gpt|deepseek)-/ });
  expect(within(dialog()).getByRole("img")).toHaveAccessibleName(`${first} 与 ${second} 的能力对比`);
  await user.keyboard("{ArrowRight}");
  expect(within(dialog()).getByRole("img")).toHaveAccessibleName(`${second} 与 ${first} 的能力对比`);
  expect(within(dialog()).getByRole("row", { name: /^推理/ })).toHaveTextContent(/挑战题 [\d.]+/);
  expect(within(dialog()).getByRole("row", { name: /^注意力/ })).toHaveTextContent(/64K [\d.]+ · 200K [\d.]+ · 400K [\d.]+/);
  await user.click(within(dialog()).getByRole("button", { name: "关闭" }));
  expect(screen.queryByRole("dialog", { name: /^(claude|gpt|deepseek)-/ })).not.toBeInTheDocument();
  expect(rows()[1]).toHaveFocus();

  await user.click(screen.getAllByRole("button", { name: "视觉空间" })[0]);
  expect(rows()).toHaveLength(4);
  const values = rows().map((row) => Number(row.querySelectorAll(".ladder-cell")[2].querySelector("b")?.textContent ?? 0));
  expect(values).toEqual([...values].sort((left, right) => right - left));

  // Without its only result, the model leaves the ladder and its sheet closes.
  await user.click(rows().find((row) => row.textContent!.includes("deepseek"))!);
  for (const button of within(dialog()).getAllByRole("button", { name: "移出天梯" }).slice(1)) await user.click(button);
  await user.click(within(dialog()).getByRole("button", { name: "移出天梯" }));
  await waitFor(() => expect(rows()).toHaveLength(3));
  expect(screen.queryByRole("dialog", { name: /^(claude|gpt|deepseek)-/ })).not.toBeInTheDocument();

  // Its run is still there, and the questions without a result have to be accepted.
  await user.click(within(screen.getByRole("navigation")).getAllByRole("button", { name: /^完整 60 题/ }).at(-1)!);
  await user.click(await screen.findByRole("button", { name: "加入天梯" }));
  expect(await screen.findByRole("dialog", { name: "加入天梯" })).toHaveTextContent(/deepseek-v4-pro.*：有 14 题没有该模型的有效结果/);
  await user.click(screen.getByRole("button", { name: "加入" }));
  await waitFor(() => expect(screen.getAllByRole("button", { name: "移出天梯" })).toHaveLength(3));

  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(screen.getByRole("button", { name: "天梯" }));
  await screen.findByRole("list", { name: "排名" });
  await user.click(rows().find((row) => row.textContent!.includes("sonnet"))!);
  await user.click(within(dialog()).getByRole("button", { name: "补测 59 题" }));
  await user.click(await screen.findByRole("button", { name: "检查" }));
  const [plan] = check.mock.calls[0];
  expect(plan).toMatchObject({ suiteId: "all@1.3", targets: [{ cliType: "claude", model: "claude-sonnet-5-6", effort: "high" }] });
  expect(plan.questionIds).toHaveLength(59);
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
  render(<BenchmarkScreen client={client} canRun onClose={() => undefined} />);
  const user = userEvent.setup();
  await user.click((await within(screen.getByRole("navigation")).findAllByRole("button", { name: /^完整 60 题/ }))[0]);

  const note = (await screen.findByText(/明显低于天梯/)).closest("p")!;
  expect(note).toHaveTextContent(/^gpt-6.3-astra high 明显低于天梯：60 道共同题目/);
  expect(screen.getAllByText(/明显低于天梯/)).toHaveLength(1);
  await user.click(within(note).getByRole("button", { name: "对比" }));
  expect(await screen.findByText("60 道共同题目")).toBeInTheDocument();
});

test("some results of a finished run are chosen for an empty ladder", async () => {
  const { client, user } = await openPage();
  const entered = async () => (await client.benchmarks.ladder()).models.flatMap(({ results }) => results.map(({ id }) => id));
  for (const id of await entered()) await client.benchmarks.leaveLadder(id);
  await user.click(screen.getByRole("button", { name: "天梯" }));

  const picker = within(await screen.findByRole("region", { name: "选择成绩" }));
  const add = picker.getByRole("button", { name: "加入天梯" });
  expect(add).toBeDisabled();
  const boxes = picker.getAllByRole("checkbox");
  await user.click(boxes[0]);
  await user.click(boxes[2]);
  const enter = vi.spyOn(client.benchmarks, "enterLadder");
  await user.click(picker.getByRole("button", { name: "加入天梯 2 项" }));

  expect(within(await screen.findByRole("list", { name: "排名" })).getAllByRole("button")).toHaveLength(2);
  expect((await entered()).sort()).toEqual(enter.mock.calls.map(([id]) => id).sort());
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
  await user.click(screen.getByRole("button", { name: "编程 17 题" }));
  await user.click(screen.getByRole("button", { name: "检查" }));
  const box = { state: "no_image" as "no_image" | "ready", downloading: true, error: null };
  vi.spyOn(client.benchmarks, "sandbox").mockImplementation(async () => ({ ...box }));
  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(await screen.findByRole("button", { name: "下载 45 MB" }));
  expect(await screen.findByRole("button", { name: "正在下载" })).toBeDisabled();
  Object.assign(box, { state: "ready", downloading: false });
  await waitFor(() => expect(check).toHaveBeenCalledTimes(1), { timeout: 4000 });
});

test("records are taken along as a file and come back once", async () => {
  const saved: string[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:records", revokeObjectURL: () => undefined }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(this: HTMLAnchorElement) { saved.push(this.download); });
  const { client, user } = await openPage();
  const exported = vi.spyOn(client.benchmarks, "exportRuns");
  const [run] = (await client.benchmarks.runs()).runs;
  const list = within(screen.getByRole("navigation", { name: "评测记录" }));
  const rows = () => list.getAllByRole("listitem").length;
  const before = rows();

  await user.click(list.getByRole("button", { name: "导出全部" }));
  // Two targets of one run are one record.
  const boxes = within(list.getAllByRole("listitem")[0]).getAllByRole("checkbox");
  await user.click(boxes[0]);
  await user.click(boxes[1]);
  await user.click(await list.findByRole("button", { name: "导出 1 条" }));
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(saved[0]).toMatch(/^模型评测-\d{8}-\d{4}\.zip$/);
  expect(exported.mock.calls).toEqual([[[]], [[run.id]]]);

  const file = new File([await exported.mock.results[1].value], "records.zip", { type: "application/zip" });
  const bring = async (chosen: File) => user.upload(list.getByLabelText("评测记录文件"), chosen);
  await bring(file);
  expect(await list.findByRole("status")).toHaveTextContent("1 条已存在");
  await client.benchmarks.remove(run.id);
  await bring(file);
  await waitFor(() => expect(list.getByRole("status")).toHaveTextContent("已导入 1 条"));
  expect(rows()).toBe(before);
  await bring(new File(["other"], "other.zip", { type: "application/zip" }));
  expect(await list.findByRole("alert")).toHaveTextContent("不是有效的评测记录文件");
  expect(list.queryByRole("status")).not.toBeInTheDocument();
});

test("a file goes to the host as it is, and an older host says that it cannot", async () => {
  const answers = [
    new Response("PK", { headers: { "Content-Type": "application/zip" } }),
    new Response(JSON.stringify({ ok: true, data: { imported: ["a"], existing: [] } }), { headers: { "Content-Type": "application/json" } }),
    new Response(JSON.stringify({ ok: false, error: { code: "benchmark_run_busy", message: "评测还没有结束，不能导出" } }), { status: 409 }),
    new Response("<!doctype html><html><head><title>Orbit Safe Claw</title></head><body><div id=\"root\"></div></body></html>", { headers: { "Content-Type": "text/html" } }),
    new Response("405: Method Not Allowed", { status: 405, headers: { "Content-Type": "text/plain" } }),
  ];
  const fetched = vi.fn(async (_url: string, _init?: RequestInit) => answers.shift()!);
  vi.stubGlobal("fetch", fetched);
  const { benchmarks } = new RealWebBotClient();
  expect(await (await benchmarks.exportRuns(["a", "b"])).text()).toBe("PK");
  expect(fetched.mock.calls[0][0]).toMatch(/\/api\/benchmarks\/export\?run=a&run=b$/);
  const file = new Blob(["PK"]);
  expect(await benchmarks.importRuns(file)).toEqual({ imported: ["a"], existing: [] });
  expect(fetched.mock.calls[1][1]).toMatchObject({ method: "POST", body: file });
  await expect(benchmarks.exportRuns([])).rejects.toThrow("还没有结束");
  await expect(benchmarks.exportRuns([])).rejects.toThrow("重启后端");
  await expect(benchmarks.importRuns(file)).rejects.toThrow("版本");
});
