import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { buildSheet, columnResults, isSplit, totalsOf } from "../components/benchmark/results";
import { BenchmarkScreen } from "../screens/BenchmarkScreen";
import {
  createBenchmarkClient, type BenchmarkReport, type BenchmarkResult, type BenchmarkResultStatus,
} from "../services/benchmarks";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { WebApiClientError } from "../services/types";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

/** `results` lists for each target how its questions ended, one status for each repetition. */
function report(id: string, results: Record<string, BenchmarkResultStatus[]>[], change: Partial<BenchmarkResult> = {}): BenchmarkReport {
  return {
    id, title: "", botAlias: "main", suiteId: "legacy-24@1.0", status: "completed", stopReason: null, createdAt: 1, startedAt: 1,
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
  const client = createBenchmarkClient(request);

  await client.check("my bot", {
    suiteId: "s", questionIds: ["q"], targets: [{ cliType: "claude", provider: "", model: "m", effort: "" }],
    settings: { executionProfile: "existing", repetitions: 2, concurrency: 1 },
  });
  expect(request).toHaveBeenLastCalledWith("/api/bots/my%20bot/benchmarks/preflight", "POST", {
    suite_id: "s", question_ids: ["q"], targets: [{ cli_type: "claude", provider: null, model: "m", effort: null }],
    settings: { execution_profile: "existing", repetitions: 2, concurrency: 1 },
  });
  expect(await client.run("r", 3)).toBeNull();
  expect((await client.runs()).runs[0]).toMatchObject({ suiteId: "s", targets: [{ cliType: "codex", counts: { format_error: 2 } }] });
});

async function openPage(client = new MockWebBotClient()) {
  await client.login({ username: "127.0.0.1", password: "x" });
  const bots = await client.listBots();
  render(<BenchmarkScreen client={client} bots={bots} botAlias="main" onClose={() => undefined} />);
  await screen.findByRole("list", { name: "评测对象" });
  return { client, user: userEvent.setup() };
}

test("only a plan that was checked as it stands can be started", async () => {
  const { client, user } = await openPage();
  const start = vi.spyOn(client.benchmarks, "start");

  await user.click(screen.getByRole("button", { name: "检查" }));
  expect(await screen.findByRole("button", { name: "开始评测" })).toBeEnabled();
  expect(screen.getByText("部分题目")).toBeInTheDocument();
  await user.click(screen.getByRole("checkbox", { name: /限定写作/ }));
  expect(screen.queryByRole("button", { name: "开始评测" })).not.toBeInTheDocument();

  const check = vi.spyOn(client.benchmarks, "check");
  await user.click(screen.getByRole("button", { name: "检查" }));
  const { revision } = await check.mock.results[0].value;
  expect(check.mock.calls[0][1].questionIds).not.toContain("lines-0");
  await user.dblClick(await screen.findByRole("button", { name: "开始评测" }));
  expect(await screen.findByRole("article", { name: "评测结果" })).toHaveTextContent("评测中");
  expect(start.mock.calls).toEqual([["main", revision]]);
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
  const running = report("live", [{ "registers-0": ["passed"], "registers-1": ["running"], "gridpaths-0": ["queued"] }]);
  Object.assign(running, { status: "running", finishedAt: null });
  const done = report("live", [{ "registers-0": ["passed"], "registers-1": ["incorrect"], "gridpaths-0": ["cancelled"] }]);
  Object.assign(done, { status: "cancelled", revision: 2 });
  const { instances: _, ...summary } = running;
  vi.spyOn(client.benchmarks, "runs").mockResolvedValue({
    more: false, runs: [{ ...summary, targets: [{ ...running.targets[0], counts: { passed: 1, running: 1, queued: 1 } }] }],
  });
  vi.spyOn(client.benchmarks, "run").mockImplementation(async (_id, known) => (known === 1 ? null : running));
  const cancel = vi.spyOn(client.benchmarks, "cancel").mockResolvedValue(done);
  await client.login({ username: "127.0.0.1", password: "x" });
  render(<BenchmarkScreen client={client} bots={await client.listBots()} botAlias="main" onClose={() => undefined} />);
  const user = userEvent.setup();

  // The run under way is what the page opens with.
  expect(await screen.findByRole("progressbar", { name: "进度" })).toHaveAttribute("aria-valuenow", "1");
  await user.click(screen.getByRole("button", { name: "停止" }));
  await user.click(within(screen.getByRole("dialog", { name: "停止评测" })).getByRole("button", { name: "停止" }));
  expect(cancel).toHaveBeenCalledWith("live");
  expect(await screen.findByRole("button", { name: "A · 寄存器推演 2 · 未通过" })).toBeInTheDocument();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "再测一次" }));
  expect(within(await screen.findByRole("list", { name: "评测对象" })).getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByRole("combobox", { name: "A 模型" })).toHaveValue("__custom__");
  expect(screen.getByRole("textbox", { name: "A 自定义模型" })).toHaveValue("model-0");
  expect(screen.getByText("至多", { exact: false })).toHaveTextContent("至多 3 次调用");
});

test("ticked targets of different runs are laid side by side, down to one question", async () => {
  const { user } = await openPage();
  const history = within(screen.getByRole("navigation", { name: "评测记录" }));
  await user.click(await history.findByRole("checkbox", { name: /claude-opus-5-6/ }));
  await user.click(history.getByRole("checkbox", { name: /claude-sonnet-5-6/ }));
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
  render(<BenchmarkScreen client={client} bots={[]} botAlias="main" onClose={() => undefined} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("后端还是旧版本");
  await waitFor(() => expect(screen.getByRole("button", { name: "重试" })).toBeEnabled());
  await act(async () => undefined);
});
