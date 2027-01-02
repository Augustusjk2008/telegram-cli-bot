import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { expect, test, vi } from "vitest";
import { ClusterModelTiersPanel } from "../components/ClusterModelTiersPanel";
import { BotListScreen } from "../screens/BotListScreen";
import { DesktopBotManagerScreen } from "../screens/DesktopBotManagerScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";

test("bot list requires strong confirmation before deleting workspace", async () => {
  const user = userEvent.setup();
  const client = new MockWebBotClient();
  const removeBot = vi.spyOn(client, "removeBot");

  render(<BotListScreen client={client} onSelect={vi.fn()} />);

  await user.click(await screen.findByRole("button", { name: "删除 team2" }));
  const dialog = await screen.findByRole("dialog", { name: "删除智能体 team2" });
  const historyCheckbox = within(dialog).getByLabelText("同时删除历史记录（包含所有子 agents）");
  await user.click(within(dialog).getByLabelText("同时删除工作区和所有记录"));
  expect(historyCheckbox).toBeChecked();
  expect(historyCheckbox).toBeDisabled();
  expect(within(dialog).getByRole("button", { name: "彻底删除" })).toBeDisabled();
  await user.type(within(dialog).getByLabelText("输入永久删除确认词"), "永久删除");
  await user.click(within(dialog).getByRole("button", { name: "彻底删除" }));

  expect(removeBot).toHaveBeenCalledWith("team2", { deleteHistory: true, deleteWorkspace: true });
});

test("bot list archives and restores a non-main bot", async () => {
  const user = userEvent.setup();
  const client = new MockWebBotClient();
  const archiveBot = vi.spyOn(client, "archiveBot");
  const unarchiveBot = vi.spyOn(client, "unarchiveBot");

  render(<BotListScreen client={client} onSelect={vi.fn()} />);
  await user.click(await screen.findByRole("button", { name: "归档 team2" }));
  await waitFor(() => expect(archiveBot).toHaveBeenCalledWith("team2"));
  await user.click(screen.getByRole("button", { name: "取消归档 team2" }));
  await waitFor(() => expect(unarchiveBot).toHaveBeenCalledWith("team2"));
});

test("bot list shows a display name in any language and falls back to the alias when cleared", async () => {
  const user = userEvent.setup();
  const client = new MockWebBotClient();
  const updateBotDisplayName = vi.spyOn(client, "updateBotDisplayName");

  render(<BotListScreen client={client} onSelect={vi.fn()} />);
  expect(await screen.findByRole("heading", { name: "team2" })).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "设置 team2 名称" }));
  await user.type(screen.getByLabelText("team2 名称"), "前端助手");
  await user.click(screen.getByRole("button", { name: "保存名称 team2" }));

  await waitFor(() => expect(updateBotDisplayName).toHaveBeenCalledWith("team2", "前端助手"));
  expect(await screen.findByRole("heading", { name: "前端助手" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "删除 team2" })).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "设置 team2 名称" }));
  await user.clear(screen.getByLabelText("team2 名称"));
  await user.click(screen.getByRole("button", { name: "保存名称 team2" }));

  expect(await screen.findByRole("heading", { name: "team2" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "前端助手" })).not.toBeInTheDocument();
});

test("cluster model tiers select a CLI and expose its parameter namespace", async () => {
  const user = userEvent.setup();
  const onTierConfigChange = vi.fn();
  const props = {
    value: { low: "", medium: "", high: "", professional: "" },
    reasoningEfforts: { low: "", medium: "", high: "", professional: "" },
    modelOptions: [],
    reasoningOptions: [],
    tierConfigs: {
      low: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
      medium: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
      high: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
      professional: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
    },
    inheritedCliType: "codex",
    cliParamsByType: {
      codex: { cliType: "codex", params: {}, defaults: {}, schema: { model: { type: "string", enum: ["codex-model"] } } },
      claude: {
        cliType: "claude", params: { model: "plain" }, defaults: {}, schema: { model: { type: "string", enum: ["claude-model"] } },
        selectedProvider: "official",
        providerOptions: [{ id: "official", label: "Claude 账号", reasoningEfforts: ["low"] }, { id: "gate", label: "Gate" }],
        modelOptionsByProvider: {
          official: [{ id: "claude-model" }, { id: "plain", reasoningEfforts: [] }], gate: [{ id: "glm", reasoningEfforts: ["max"] }],
        },
      },
    },
    onTierConfigChange,
    onChange: vi.fn(),
    onReasoningChange: vi.fn(),
  } as ComponentProps<typeof ClusterModelTiersPanel>;

  const { rerender } = render(<ClusterModelTiersPanel {...props} />);
  await user.selectOptions(screen.getByLabelText("低档执行 CLI"), "claude");

  expect(onTierConfigChange).toHaveBeenCalledWith("low", expect.objectContaining({
    cliType: "claude",
    model: "",
    reasoningEffort: "",
  }));
  expect(screen.getByLabelText("低档模型")).toHaveValue("");

  // Models and thinking depths are those of the service, and another service clears both.
  expect(screen.queryByLabelText("低档供应商")).not.toBeInTheDocument();
  const low = { cliType: "claude", cliPath: "", provider: "gate", model: "glm", reasoningEffort: "max" };
  rerender(<ClusterModelTiersPanel {...props} tierConfigs={{ ...props.tierConfigs!, low }} />);
  const names = (label: string) => within(screen.getByLabelText(label)).getAllByRole("option").slice(1).map((option) => option.textContent);
  expect(names("低档模型")).toEqual(["glm"]);
  expect(names("低档思考深度")).toEqual(["max"]);
  const inherits = { ...low, provider: "", model: "", reasoningEffort: "" };
  rerender(<ClusterModelTiersPanel {...props} tierConfigs={{ ...props.tierConfigs!, low: inherits }} />);
  // The Bot's model, which such a tier uses, has none.
  expect(names("低档思考深度")).toEqual([]);
  rerender(<ClusterModelTiersPanel {...props} tierConfigs={{ ...props.tierConfigs!, low }} />);
  await user.selectOptions(screen.getByLabelText("低档供应商"), "Claude 账号");
  expect(onTierConfigChange).toHaveBeenLastCalledWith("low", { ...low, provider: "official", model: "", reasoningEffort: "" });
});

test("cluster model tiers do not leak parent fallback models when a provider has an empty model list", () => {
  const props = {
    value: { low: "", medium: "", high: "", professional: "" },
    reasoningEfforts: { low: "", medium: "", high: "", professional: "" },
    modelOptions: ["glm-5.4", "kimi-k3"],
    reasoningOptions: ["high", "low"],
    tierConfigs: {
      low: { cliType: "codex", cliPath: "", provider: "official", model: "", reasoningEffort: "" },
      medium: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
      high: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
      professional: { cliType: "", cliPath: "", provider: "", model: "", reasoningEffort: "" },
    },
    inheritedCliType: "codex",
    cliParamsByType: {
      codex: {
        cliType: "codex",
        params: { provider: "gate", model: "glm-5.4" },
        defaults: {},
        schema: { model: { type: "string", enum: ["glm-5.4", "kimi-k3"] } },
        selectedProvider: "gate",
        providerOptions: [
          { id: "official", label: "ChatGPT 账号", reasoningEfforts: ["high", "low"] },
          { id: "gate", label: "Gate", reasoningEfforts: ["high", "low"] },
        ],
        modelOptionsByProvider: {
          official: [],
          gate: [{ id: "glm-5.4" }, { id: "kimi-k3" }],
        },
      },
    },
    onTierConfigChange: vi.fn(),
    onChange: vi.fn(),
    onReasoningChange: vi.fn(),
  } as ComponentProps<typeof ClusterModelTiersPanel>;

  render(<ClusterModelTiersPanel {...props} />);
  const lowModels = within(screen.getByLabelText("低档模型")).getAllByRole("option").slice(1).map((option) => option.textContent);
  expect(lowModels).toEqual([]);
});

test("bot manager cluster edits wait for the save button and survive the enable toggle", async () => {
  const user = userEvent.setup();
  const client = new MockWebBotClient();
  const updateCluster = vi.spyOn(client, "updateClusterConfig");
  render(<DesktopBotManagerScreen client={client} currentAlias="main" onSelect={vi.fn()} />);

  await user.click(await screen.findByRole("button", { name: "配置" }));
  const size = await screen.findByLabelText("集群规模");
  const saveButton = screen.getByRole("button", { name: "保存集群配置" });
  expect(saveButton).toBeDisabled();
  await user.selectOptions(size, "7");
  await user.selectOptions(screen.getByLabelText("子 Agent 写入策略"), "main_only");
  expect(updateCluster).not.toHaveBeenCalled();

  await user.click(screen.getByRole("checkbox", { name: "启用集群模式" }));
  await waitFor(() => expect(updateCluster).toHaveBeenCalledTimes(1));
  expect(updateCluster.mock.calls[0][1]).toMatchObject({ enabled: true, maxParallelAgents: 3, writePolicy: "all_agents" });
  await waitFor(() => expect(screen.getByRole("checkbox", { name: "启用集群模式" })).toBeChecked());
  expect(screen.getByLabelText("集群规模")).toHaveValue("7");

  await user.click(saveButton);
  await waitFor(() => expect(updateCluster).toHaveBeenCalledTimes(2));
  expect(updateCluster.mock.calls[1][1]).toMatchObject({ enabled: true, maxParallelAgents: 7, writePolicy: "main_only" });
  await waitFor(() => expect(saveButton).toBeDisabled());
  expect(screen.queryByRole("button", { name: "还原集群配置" })).not.toBeInTheDocument();
});
