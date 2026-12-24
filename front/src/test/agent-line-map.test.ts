import { expect, test } from "vitest";
import {
  assignLanes, describeProviderProblems, installProgress, linePath, mapAgents, type LineEnds,
} from "../components/agents/lineMap";
import { mapAgentProviderChange, mapAgentProviderOverview } from "../services/agentProviders";

const line = (source: string, from: number, to: number): LineEnds => ({ source, from, to });

test("every service that changes height gets a lane of its own, in an order without needless crossings", () => {
  // Straight lines need no lane.
  expect(assignLanes([line("a", 10, 10), line("b", 50, 50)])).toEqual([]);
  // Both run downwards: the lower one has to turn first, or it would cross the other twice.
  expect(assignLanes([line("a", 10, 110), line("b", 50, 150)])).toEqual(["b", "a"]);
  // Both run upwards: the other way round.
  expect(assignLanes([line("a", 110, 10), line("b", 150, 50)])).toEqual(["a", "b"]);
  // "a" ends at the height where "b" starts. In the wrong order the two lines would lie on each other.
  expect(assignLanes([line("a", 10, 50), line("b", 50, 150)])).toEqual(["b", "a"]);
});

test("a line leaves and arrives horizontally, whatever its height", () => {
  expect(linePath(line("a", 20, 20), 50, 0, 100, 10)).toBe("M0 20H100");
  expect(linePath(line("a", 20, 80), 50, 0, 100, 10)).toBe("M0 20H40Q50 20 50 30V70Q50 80 60 80H100");
  expect(linePath(line("a", 80, 20), 50, 0, 100, 10)).toBe("M0 80H40Q50 80 50 70V30Q50 20 60 20H100");
  // Too small a step for two corners.
  expect(linePath(line("a", 20, 30), 50, 0, 100, 10)).toBe("M0 20H40C50 20 50 30 60 30H100");
});

test("states are worded for the reader and the agents' own configuration keeps its place", () => {
  const now = new Date(2026, 11, 24, 12, 0);
  const at = now.toISOString();
  const change = mapAgentProviderChange({
    revision: 4, provider: "gate", problems: { codex: "未能写入" }, presets: [],
    providers: [{ id: "gate", name: "Gate", models: [] }],
    agents: [
      {
        id: "claude", name: "Claude Code", cli_types: ["claude"], installed: true,
        default: { provider: "", label: "mine.example", model: "opus", bots: 2 },
        account: {
          name: "Claude 账号", status: { state: "signed_in", plan: "max" }, bots: 1,
          health: { state: "usage_limit", at, resets_at: new Date(2026, 11, 25, 9, 30).toISOString() },
        },
        links: [{ provider: "gate", route: "gate", model: "glm-5.4", bots: 0, health: { state: "error", at, message: "HTTP 502" } }],
      },
      {
        id: "codex", name: "Codex", cli_types: ["codex", "codex_server"], installed: true,
        default: { provider: "gate", label: "", model: "typed-model" }, replaced: { label: "mine", model: "" },
        account: { name: "ChatGPT 账号", status: { state: "signed_out" }, bots: 0, health: null },
        links: [{ provider: "gate", route: "gate", model: "glm-5.4", bots: 3, health: { state: "ok", at } }],
      },
      { id: "antigravity", name: "Antigravity", cli_types: ["antigravity"], installed: false, account: null, links: [] },
    ],
  });
  const rows = mapAgents(change, now).map((agent) => agent.stops.map((stop) => [
    stop.chosen ? "●" : "○", stop.label, stop.model, stop.state.text, stop.state.detail || "", stop.bots,
  ].join("|")));
  expect(rows).toEqual([
    ["●|mine.example|opus|原有配置||2", "○|Claude 账号||额度用尽 · 明天 09:30 恢复||1", "○|Gate|glm-5.4|测试失败|HTTP 502|0"],
    ["○|mine||原有配置||0", "○|ChatGPT 账号||未登录||0", "●|Gate|typed-model|可用||3"],
  ]);
  expect(describeProviderProblems(change)).toBe("Codex：未能写入");
});

test("an install tells how far it is, as exactly as the host can", () => {
  const told = (install: object) => {
    const [agent] = mapAgentProviderOverview({
      agents: [{ id: "codex", name: "Codex", installed: false, account: null, links: [], sources: [], install: { source: "official", ...install } }],
    }).agents;
    const { text, share } = installProgress(agent.install!);
    return [text, share];
  };
  expect([
    { state: "waiting", done: 0, total: null },
    { state: "running", done: 0, total: 4_194_304 },
    { state: "running", done: 0, total: null, found: 312 },
    { state: "running", done: 1_048_576, total: 4_194_304 },
    { state: "running", done: 1_048_576, total: null },
    { state: "running", done: 4_194_304, total: 4_194_304 },
    { state: "failed", done: 1_048_576, total: 4_194_304, message: "磁盘空间不足" },
  ].map(told)).toEqual([
    ["等待中", 0], ["正在连接", null], ["已找到 312 个依赖", null], ["1 MB / 4 MB", 0.25], ["已下载 1 MB", null], ["正在安装", 1], ["安装失败", 0],
  ]);
});
