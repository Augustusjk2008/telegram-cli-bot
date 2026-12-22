import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ChatMarksContext, type ChatTranscript } from "../chat/chatHost";
import { keepRooms, LoomApp } from "../loom/LoomApp";
import { ChatScreen } from "../screens/ChatScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { BotSummary, ChatMessage, SessionState } from "../services/types";

const MESSAGES: ChatMessage[] = [
  { id: "q", role: "user", text: "修好它", createdAt: "2026-01-01T00:00:00Z", state: "done" },
  { id: "a", role: "assistant", text: "好了", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:01:00Z", state: "done", meta: { traceCount: 2 } },
];

class HouseClient extends MockWebBotClient {
  capabilities: SessionState["capabilities"] | null = null;

  override async restoreSession() {
    const session = await this.login({ username: "ada", password: "" });
    return this.capabilities ? { ...session, capabilities: this.capabilities } : session;
  }

  override async listBots(): Promise<BotSummary[]> {
    const [bot] = await super.listBots();
    return [
      { ...bot, alias: "main", displayName: "总管", lastAnswerTerminalAt: "2026-01-01T00:00:00Z" },
      { ...bot, alias: "web", displayName: "前端", isMain: false, lastAnswerTerminalAt: "2026-01-02T00:00:00Z" },
    ];
  }

  override async listMessages() {
    return { items: MESSAGES };
  }

  override getMessageTrace = vi.fn(async () => ({
    trace: [
      { id: "1", kind: "tool_call", rawType: "tool_use", toolName: "Bash", callId: "c", summary: "", payload: { command: "npm test" } },
      { id: "2", kind: "tool_result", rawType: "tool_result", callId: "c", summary: "ok", payload: { type: "tool_result", content: "ok", exit_code: 0 } },
    ],
  })) as unknown as MockWebBotClient["getMessageTrace"];
}

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion"), media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(700);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1200);
  window.history.replaceState(null, "", "/loom");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

test("a name typed on the wall opens the room, whose cloth shows the steps of the last turn", async () => {
  const client = new HouseClient();
  render(<LoomApp createClient={() => client} />);
  const banners = await screen.findAllByRole("button", { name: /^(总管|前端)，/ });
  expect(banners.map((banner) => banner.dataset.alias)).toEqual(["web", "main"]);

  const field = screen.getByRole("searchbox", { name: "查找智能体" });
  expect(field).toHaveFocus();
  await userEvent.type(field, "总{Enter}");
  await waitFor(() => expect(window.location.hash).toBe("#main"));

  const cloth = await screen.findByRole("region", { name: "总管 的布面" });
  const step = await within(cloth).findByRole("button", { name: "运行 npm test" });
  fireEvent.click(step);
  expect(await within(cloth).findByRole("button", { name: "合上布面" })).toBeInTheDocument();
  fireEvent.keyDown(step, { key: "Escape" });
  await waitFor(() => expect(within(cloth).queryByRole("button", { name: "合上布面" })).not.toBeInTheDocument());

  act(() => window.history.back());
  await waitFor(() => expect(screen.getByRole("searchbox", { name: "查找智能体" })).toBeVisible());
});

test("a long edit gets its number from the full text, never from the preview", async () => {
  const client = new HouseClient();
  const write = (id: string, path: string, content: string, payloadChars?: number) => ({
    id, kind: "tool_call", rawType: "tool_use", toolName: "Write", callId: id, summary: "", payload: { file_path: path, content }, ...(payloadChars ? { payloadChars } : {}),
  });
  client.getMessageTrace = vi.fn(async () => ({ trace: [write("s", "short.md", "1"), write("l", "long.md", "1\n2", 9_000)] })) as unknown as MockWebBotClient["getMessageTrace"];
  let deliver = () => {};
  client.getMessageTraceEvent = vi.fn(() => new Promise((resolve) => { deliver = () => resolve(write("l", "long.md", "1\n2\n3\n4")); })) as unknown as MockWebBotClient["getMessageTraceEvent"];
  window.history.replaceState(null, "", "/loom#web");
  render(<LoomApp createClient={() => client} />);

  const cloth = await screen.findByRole("region", { name: "前端 的布面" });
  expect(await within(cloth).findByRole("button", { name: "修改 long.md" })).toBeInTheDocument();
  expect(within(cloth).getByText("至少 +1 −0")).toBeInTheDocument();
  await act(async () => deliver());
  expect(within(cloth).getByRole("button", { name: "修改 long.md，增加 4 行，删除 0 行" })).toBeInTheDocument();
  expect(within(cloth).getByText("+5 −0")).toBeInTheDocument();
  expect(client.getMessageTraceEvent).toHaveBeenCalledTimes(1);
});

test("a room with an unsaved file is never dropped", () => {
  expect(keepRooms(["a", "b", "c"], "d", [])).toEqual(["b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "d", ["a"])).toEqual(["a", "b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "a", ["b"])).toEqual(["b", "c", "a"]);
});

test("a room only has the tools the account may use, and never reads a hidden trace", async () => {
  const client = new HouseClient();
  client.capabilities = ["view_bots", "view_chat_history", "chat_send"];
  window.history.replaceState(null, "", "/loom#web");
  render(<LoomApp createClient={() => client} />);
  const tools = await screen.findByRole("tablist", { name: "工具" });
  expect(within(tools).getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["对话", "文件", "设置"]);
  expect(await screen.findByText("你的账号看不到执行过程。")).toBeInTheDocument();
  expect(client.getMessageTrace).not.toHaveBeenCalled();
});

test("the chat hands its transcript to the page around it and takes its marks", async () => {
  const transcripts: ChatTranscript[] = [];
  render(
    <ChatMarksContext.Provider value={{ userMessage: (item) => <i data-testid="head">{item.id}</i>, draft: (text) => <i data-testid="tape">{text}</i> }}>
      <ChatScreen botAlias="main" client={new HouseClient()} isVisible onTranscriptChange={(next) => transcripts.push(next)} />
    </ChatMarksContext.Provider>,
  );
  expect(await screen.findByTestId("head")).toHaveTextContent("q");
  expect(transcripts.at(-1)).toMatchObject({ agentId: "main", streaming: false, loading: false });
  expect(transcripts.at(-1)!.messages.map((item) => item.id)).toEqual(["q", "a"]);

  await userEvent.type(screen.getByPlaceholderText("输入消息"), "再来");
  expect(screen.getByTestId("tape")).toHaveTextContent("再来");
});
