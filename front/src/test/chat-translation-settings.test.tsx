import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { ChatTranslationSettingsPanel } from "../components/ChatTranslationSettingsPanel";
import { MockWebBotClient } from "../services/mockWebBotClient";

test("translation settings save their own CLI type, path and parameters", async () => {
  const client = new MockWebBotClient();
  const update = vi.spyOn(client, "updateChatTranslationConfig");
  const user = userEvent.setup();
  render(<ChatTranslationSettingsPanel client={client} />);

  await user.click(await screen.findByRole("button", { name: "本地 CLI" }));
  await user.selectOptions(screen.getByLabelText("CLI 类型"), "claude");
  // Switching the type offers that CLI's command and parameters before anything is saved.
  expect(screen.getByLabelText("CLI 路径")).toHaveValue("claude");
  await user.selectOptions(screen.getByLabelText("努力程度"), "low");
  await user.selectOptions(screen.getByLabelText("模型选择"), "none");
  await user.click(screen.getByRole("button", { name: "保存聊天翻译配置" }));

  await screen.findByText("已保存，下一条消息开始生效。");
  // Only the edited parameters are sent, and "none" travels as "no model" rather than a model name.
  expect(update).toHaveBeenCalledWith(expect.objectContaining({
    method: "cli",
    cli_type: "claude",
    cli_path: "claude",
    cli_params: { effort: "low", model: null },
  }));
  expect(await client.getChatTranslationConfig()).toMatchObject({ method: "cli", cli_type: "claude", cli_path: "claude" });
  expect(screen.getByRole("button", { name: "保存聊天翻译配置" })).toBeDisabled();
});

test("translation settings leave the CLI untouched when only the LLM API is edited", async () => {
  const client = new MockWebBotClient();
  const update = vi.spyOn(client, "updateChatTranslationConfig");
  const user = userEvent.setup();
  render(<ChatTranslationSettingsPanel client={client} />);

  await user.type(await screen.findByLabelText("翻译模型"), "translator-model");
  await user.click(screen.getByRole("button", { name: "保存聊天翻译配置" }));

  await screen.findByText("已保存，下一条消息开始生效。");
  expect(update.mock.calls[0][0]).toMatchObject({ method: "llm", model: "translator-model" });
  expect(update.mock.calls[0][0]).not.toHaveProperty("cli_type");
});

test("translation settings choose each direction's target language instead of editing prompts", async () => {
  const client = new MockWebBotClient();
  const update = vi.spyOn(client, "updateChatTranslationConfig");
  const user = userEvent.setup();
  render(<ChatTranslationSettingsPanel client={client} />);

  expect(await screen.findByLabelText("提问译为")).toHaveValue("en");
  expect(screen.queryByRole("textbox", { name: /提示词/ })).toBeNull();
  await user.selectOptions(screen.getByLabelText("回答译为"), "日本語");
  await user.click(screen.getByRole("button", { name: "保存聊天翻译配置" }));

  await screen.findByText("已保存，下一条消息开始生效。");
  expect(update.mock.calls[0][0]).toMatchObject({ user_target_language: "en", assistant_target_language: "ja" });
  expect(await client.getChatTranslationConfig()).toMatchObject({ assistant_target_language: "ja" });
});

test("translation settings choose whether a failed question waits for the user", async () => {
  const client = new MockWebBotClient();
  const update = vi.spyOn(client, "updateChatTranslationConfig");
  const user = userEvent.setup();
  render(<ChatTranslationSettingsPanel client={client} />);

  expect(await screen.findByLabelText("提问翻译失败时")).toHaveValue("send_original");
  await user.selectOptions(screen.getByLabelText("提问翻译失败时"), "等待我选择");
  await user.click(screen.getByRole("button", { name: "保存聊天翻译配置" }));

  await screen.findByText("已保存，下一条消息开始生效。");
  expect(update.mock.calls[0][0]).toMatchObject({ user_failure_action: "wait" });
});
