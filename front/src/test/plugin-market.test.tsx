import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { PluginsScreen } from "../screens/PluginsScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { PluginMarketOperation } from "../services/types";

afterEach(() => {
  vi.useRealTimers();
});

async function openMarket(client: MockWebBotClient) {
  render(<PluginsScreen client={client} />);
  fireEvent.click(screen.getByRole("tab", { name: "插件市场" }));
  return screen.findByRole("list", { name: "插件市场列表" });
}

function marketRow(list: HTMLElement, name: string) {
  return within(list).getByRole("listitem", { name });
}

function operation(overrides: Partial<PluginMarketOperation>): PluginMarketOperation {
  return {
    operationId: "pmo_test",
    kind: "install",
    status: "running",
    stage: "queued",
    startedAt: 1797580800,
    finishedAt: null,
    progress: null,
    items: [{
      pluginId: "csv-preview",
      name: "CSV Preview",
      version: "0.3.0",
      status: "pending",
      installOutcome: null,
      previousVersion: null,
      error: null,
    }],
    log: [],
    error: null,
    ...overrides,
  };
}

test("the market tab lists installed, updatable, current and incompatible plugins", async () => {
  const client = new MockWebBotClient();
  const list = await openMarket(client);

  expect(screen.getByRole("tab", { name: "插件市场" })).toHaveAccessibleDescription("1 个插件可更新");
  const waveform = marketRow(list, "Vivado Waveform");
  expect(within(waveform).getByText("v0.1.0 → v0.2.0")).toBeInTheDocument();
  expect(within(waveform).getByRole("button", { name: "更新到 v0.2.0" })).toBeEnabled();
  expect(within(marketRow(list, "CSV Preview")).getByRole("button", { name: "安装" })).toBeEnabled();
  // Rows with nothing to install show their state as text, so the details toggle is their only button.
  const current = within(marketRow(list, "Timing Report"));
  expect(current.getByText("已安装")).toBeInTheDocument();
  expect(current.getAllByRole("button")).toHaveLength(1);
  const incompatible = within(marketRow(list, "CUDA Profiler"));
  expect(incompatible.getByTitle("需要 Windows x86-64 主机，当前主机为 linux-x86_64")).toHaveTextContent("不兼容");
  expect(incompatible.getAllByRole("button")).toHaveLength(1);
});

test("installing a plugin polls the host operation to success and reloads the installed list", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const client = new MockWebBotClient();
  const start = vi.spyOn(client, "startPluginMarketOperation");
  const poll = vi.spyOn(client, "getPluginMarketOperation");
  const listPlugins = vi.spyOn(client, "listPlugins");
  const list = await openMarket(client);

  fireEvent.click(within(marketRow(list, "CSV Preview")).getByRole("button", { name: "安装" }));
  expect(start).toHaveBeenCalledWith([{ pluginId: "csv-preview", version: "0.3.0" }]);
  expect(await screen.findByRole("region", { name: "正在安装插件" })).toBeInTheDocument();

  for (let step = 0; step < 5; step += 1) {
    await act(async () => vi.advanceTimersByTimeAsync(1_000));
  }
  expect(await screen.findByText("已安装 CSV Preview v0.3.0")).toBeInTheDocument();
  expect(poll).toHaveBeenCalledTimes(5);
  await waitFor(() => expect(listPlugins).toHaveBeenLastCalledWith(true));
});

test("update all sends only updatable plugins that are not local copies, in one operation", async () => {
  const client = new MockWebBotClient();
  const catalog = await client.getPluginMarket();
  catalog.plugins = catalog.plugins.map((plugin) => {
    if (plugin.id === "timing-report") {
      return { ...plugin, latestVersion: "0.3.0", updateAvailable: true, installed: { version: "0.2.0", source: "local", enabled: true, dependenciesStale: false } };
    }
    if (plugin.id === "csv-preview") {
      return { ...plugin, updateAvailable: true, installed: { version: "0.2.0", source: "bundled", enabled: true, dependenciesStale: false } };
    }
    return plugin;
  });
  vi.spyOn(client, "getPluginMarket").mockResolvedValue(catalog);
  const start = vi.spyOn(client, "startPluginMarketOperation").mockResolvedValue(operation({ status: "succeeded", stage: "done" }));
  await openMarket(client);

  fireEvent.click(screen.getByRole("button", { name: "全部更新 (2)" }));
  expect(start).toHaveBeenCalledTimes(1);
  expect(start).toHaveBeenCalledWith([
    { pluginId: "vivado-waveform", version: "0.2.0" },
    { pluginId: "csv-preview", version: "0.3.0" },
  ]);
});

test("a failed operation shows the host error and the dependency log", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const client = new MockWebBotClient();
  vi.spyOn(client, "startPluginMarketOperation").mockResolvedValue(operation({}));
  vi.spyOn(client, "getPluginMarketOperation").mockResolvedValue(operation({
    status: "failed",
    stage: "dependencies",
    finishedAt: 1797580810,
    items: [{
      pluginId: "csv-preview",
      name: "CSV Preview",
      version: "0.3.0",
      status: "failed",
      installOutcome: null,
      previousVersion: null,
      error: { code: "plugin_market_dependencies_failed", message: "依赖安装失败：pip 退出码 1" },
    }],
    log: ["Collecting pandas", "ERROR: No matching distribution found for pandas"],
    error: { code: "plugin_market_dependencies_failed", message: "依赖安装失败：pip 退出码 1" },
  }));
  const list = await openMarket(client);

  fireEvent.click(within(marketRow(list, "CSV Preview")).getByRole("button", { name: "安装" }));
  await act(async () => vi.advanceTimersByTimeAsync(1_000));

  const result = await screen.findByRole("region", { name: "插件安装失败" });
  expect(within(result).getByRole("alert")).toHaveTextContent("依赖安装失败：pip 退出码 1");
  expect(within(result).getByText("失败")).toBeInTheDocument();
  expect(result.querySelector("pre")).toHaveTextContent("ERROR: No matching distribution found for pandas");
});

test("the upload button sends the chosen offline package", async () => {
  const client = new MockWebBotClient();
  const upload = vi.spyOn(client, "uploadPluginMarketPackage");
  await openMarket(client);

  const input = screen.getByTestId("plugin-market-upload-input") as HTMLInputElement;
  const click = vi.spyOn(input, "click");
  fireEvent.click(screen.getByRole("button", { name: "上传插件包" }));
  expect(click).toHaveBeenCalled();

  const file = new File(["ocp"], "csv-preview-0.3.0.ocp", { type: "application/zip" });
  fireEvent.change(input, { target: { files: [file] } });
  expect(upload).toHaveBeenCalledWith(file);
  expect(await screen.findByRole("region", { name: "正在安装上传的插件包" })).toBeInTheDocument();
});
