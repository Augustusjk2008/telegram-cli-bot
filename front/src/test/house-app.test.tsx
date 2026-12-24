import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ChatDraftContext, type ChatTranscript } from "../chat/chatHost";
import { HouseApp, keepRooms } from "../house/HouseApp";
import { ChatScreen } from "../screens/ChatScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { ActivitySnapshot, BotSummary, ChatMessage, SessionState } from "../services/types";
import { toolCall } from "./traceEvents";

const MESSAGES: ChatMessage[] = [
  { id: "q", role: "user", text: "修好它", createdAt: "2026-01-01T00:00:00Z", state: "done" },
  { id: "a", role: "assistant", text: "好了", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:01:00Z", state: "done", meta: { traceCount: 2 } },
];

class HouseClient extends MockWebBotClient {
  capabilities: SessionState["capabilities"] | null = null;
  busy: string[] = [];
  getActivity = async (): Promise<ActivitySnapshot | null> => null;

  override async restoreSession() {
    const session = await this.login({ username: "ada", password: "" });
    return this.capabilities ? { ...session, capabilities: this.capabilities } : session;
  }

  override async listBots(): Promise<BotSummary[]> {
    const [bot] = await super.listBots();
    return [{ alias: "main", displayName: "总管" }, { alias: "web", displayName: "前端" }].map((own) => ({
      ...bot, ...own, isMain: own.alias === "main", lastAnswerTerminalAt: "2026-01-01T00:00:00Z",
      ...(this.busy.includes(own.alias) ? { status: "busy", activityStatus: "busy", busyAgentCount: 1, busyChatSessions: [{ id: "main", title: "" }] } : {}),
    }) as BotSummary);
  }

  override async listMessages() {
    return { items: MESSAGES };
  }

  override getMessageTrace = vi.fn(async () => ({ trace: toolCall("Bash", { command: "npm test" }, { text: "ok" }) })) as unknown as MockWebBotClient["getMessageTrace"];
}

const live = (alias: string, steps: ActivitySnapshot["items"][number]["chats"][number]["trace"]): ActivitySnapshot => ({
  now: new Date().toISOString(),
  items: [{ alias, tasks: [], chats: [{ id: "main", title: "", turnId: "t", answerId: "other", startedAt: new Date().toISOString(), trace: steps, waitingApproval: false }] }],
});

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion"), media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("CSS", { escape: (value: string) => value });
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(700);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1200);
  window.history.replaceState(null, "", "/house");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

test("a name typed at the wall opens the agent, whose pane lists the steps of the last turn", async () => {
  const client = new HouseClient();
  render(<HouseApp createClient={() => client} />);
  const rooms = await screen.findAllByRole("button", { name: /^(总管|前端)，/ });
  expect(rooms.map((room) => room.dataset.alias)).toEqual(["main", "web"]);
  expect(screen.getByText("2 个智能体")).toBeInTheDocument();

  const field = screen.getByRole("searchbox", { name: "查找智能体" });
  expect(field).toHaveFocus();
  await userEvent.type(field, "总{Enter}");
  await waitFor(() => expect(window.location.hash).toBe("#main"));
  await waitFor(() => expect(screen.getByPlaceholderText("输入消息")).toHaveFocus());

  const room = await screen.findByRole("region", { name: "总管 的工作" });
  const step = await within(room).findByRole("button", { name: "运行 npm test" });
  fireEvent.click(step);
  expect(step).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(step, { key: "Escape" });
  expect(step).toHaveAttribute("aria-expanded", "false");

  act(() => window.history.back());
  await waitFor(() => expect(screen.getByRole("searchbox", { name: "查找智能体" })).toBeVisible());
});

test("panes show what the host reports, and in an opened one the conversation adds to it", async () => {
  const client = new HouseClient();
  client.busy = ["web"];
  client.getActivity = async () => live("web", toolCall("Read", { file_path: "/srv/app.ts" }));
  render(<HouseApp createClient={() => client} />);
  fireEvent.click(await screen.findByRole("button", { name: "前端，查看 app.ts" }));
  expect(await screen.findByRole("region", { name: "前端 的工作" })).toHaveTextContent("查看/srv/app.ts");
  expect(screen.getByRole("button", { name: "总管，1月1日" })).toBeInTheDocument();
});

test("on a host without reports it still shows who works", async () => {
  const client = new HouseClient();
  client.busy = ["web"];
  render(<HouseApp createClient={() => client} />);
  expect(await screen.findByRole("button", { name: "前端，工作中" })).toBeInTheDocument();
  expect(document.querySelector(".house-sum")).toHaveTextContent("1 个正在工作");
});

test("a long edit gets its number from the full text, never from the preview", async () => {
  const client = new HouseClient();
  const write = (id: string, path: string, content: string, payloadChars?: number) => ({
    id, kind: "tool_call", rawType: "tool_use", toolName: "Write", callId: id, summary: "", payload: { file_path: path, content }, ...(payloadChars ? { payloadChars } : {}),
  });
  client.getMessageTrace = vi.fn(async () => ({ trace: [write("s", "short.md", "1"), write("l", "long.md", "1\n2", 9_000)] })) as unknown as MockWebBotClient["getMessageTrace"];
  let deliver = () => {};
  client.getMessageTraceEvent = vi.fn(() => new Promise((resolve) => { deliver = () => resolve(write("l", "long.md", "1\n2\n3\n4")); })) as unknown as MockWebBotClient["getMessageTraceEvent"];
  window.history.replaceState(null, "", "/house#web");
  render(<HouseApp createClient={() => client} />);

  const room = await screen.findByRole("region", { name: "前端 的工作" });
  expect(await within(room).findByRole("button", { name: "修改 long.md" })).toBeInTheDocument();
  const total = room.querySelector(".house-turn-work > span");
  expect(total).toHaveTextContent(/^至少 \+1$/);
  await waitFor(() => expect(client.getMessageTraceEvent).toHaveBeenCalled());
  await act(async () => deliver());
  expect(within(room).getByRole("button", { name: "修改 long.md，增加 4 行，删除 0 行" })).toBeInTheDocument();
  expect(total).toHaveTextContent(/^\+5$/);
  expect(client.getMessageTraceEvent).toHaveBeenCalledTimes(1);
});

test("an opened agent with an unsaved file is never dropped", () => {
  expect(keepRooms(["a", "b", "c"], "d", [])).toEqual(["b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "d", ["a"])).toEqual(["a", "b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "a", ["b"])).toEqual(["b", "c", "a"]);
});

test("an opened agent only has the tools the account may use, and never reads a hidden trace", async () => {
  const client = new HouseClient();
  client.capabilities = ["view_bots", "view_chat_history", "chat_send"];
  window.history.replaceState(null, "", "/house#web");
  render(<HouseApp createClient={() => client} />);
  const tools = await screen.findByRole("tablist", { name: "工具" });
  expect(within(tools).getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["对话", "文件", "设置"]);
  expect(await screen.findByText("你的账号看不到执行过程")).toBeInTheDocument();
  expect(client.getMessageTrace).not.toHaveBeenCalled();
});

test("the chat hands its transcript and its draft to the page around it", async () => {
  const transcripts: ChatTranscript[] = [];
  const draft = vi.fn();
  render(
    <ChatDraftContext.Provider value={draft}>
      <ChatScreen botAlias="main" client={new HouseClient()} isVisible onTranscriptChange={(next) => transcripts.push(next)} />
    </ChatDraftContext.Provider>,
  );
  await waitFor(() => expect(transcripts.at(-1)?.messages.map((item) => item.id)).toEqual(["q", "a"]));
  expect(transcripts.at(-1)).toMatchObject({ agentId: "main", streaming: false, loading: false });

  await userEvent.type(screen.getByPlaceholderText("输入消息"), "再来");
  expect(draft).toHaveBeenLastCalledWith("再来");
});
