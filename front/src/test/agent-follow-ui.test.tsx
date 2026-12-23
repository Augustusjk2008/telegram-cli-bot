import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ChatTranscript } from "../chat/chatHost";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { ChatTraceEvent, FileReadResult } from "../services/types";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { DesktopWorkbench } from "../workbench/DesktopWorkbench";

const read = (id: string, path: string, line: number): ChatTraceEvent[] => [
  { kind: "tool_call", callId: id, toolName: "Read", rawType: "tool_use", summary: "", payload: { file_path: path, offset: line, limit: 1 } },
  { kind: "tool_result", callId: id, summary: "ok", payload: { content: "ok" } },
];
const edit = (id: string, path: string, before: string, after: string): ChatTraceEvent[] => [
  { kind: "tool_call", callId: id, toolName: "Edit", rawType: "tool_use", summary: "", payload: { file_path: path, old_string: before, new_string: after } },
  { kind: "tool_result", callId: id, summary: "ok", payload: { content: "ok" } },
];

class WorkspaceClient extends MockWebBotClient {
  texts: Record<string, string> = { "a.ts": "one\ntwo\nthree\n", "b.ts": "four\nfive\n" };

  override async readFile(_alias: string, path: string): Promise<FileReadResult> {
    const content = this.texts[path];
    if (content === undefined) throw new Error("404");
    return { content, mode: "cat", fileSizeBytes: content.length, isFullContent: true };
  }

  override readFileFull(alias: string, path: string) {
    return this.readFile(alias, path);
  }
}

let publish: (transcript: ChatTranscript) => void;
let client: WorkspaceClient;

beforeEach(() => {
  localStorage.clear();
  client = new WorkspaceClient();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 0);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

function openWorkbench() {
  render(
    <PersistentTerminalProvider client={client}>
      <DesktopWorkbench botAlias="main" botName="总管" client={client} chatStatus={{ state: "running", processing: true }}
        chatPaneContent={({ onTranscriptChange }) => {
          publish = onTranscriptChange;
          return <textarea aria-label="消息" />;
        }} />
    </PersistentTerminalProvider>,
  );
}

function agentDoes(...trace: ChatTraceEvent[]) {
  act(() => publish({
    client, sessionId: "", agentId: "main", agentName: "总管", streaming: true, loading: false,
    messages: [{ id: "answer", role: "assistant", text: "", createdAt: "", state: "streaming", meta: { trace, traceCount: trace.length } }],
  }));
}

const editor = () => screen.getByTestId("desktop-pane-editor");
const tabNames = () => within(editor()).queryAllByRole("tab").map((tab) => tab.textContent);
const toggle = () => within(editor()).getByRole("button", { name: "跟随 总管" });
const lineWith = (text: string) => [...editor().querySelectorAll(".cm-line")].find((line) => line.textContent === text);

test("an empty editor goes along with the agent until someone clicks into the file", async () => {
  openWorkbench();
  const message = screen.getByRole("textbox", { name: "消息" });
  message.focus();

  const work = read("1", "a.ts", 3);
  agentDoes(...work);
  await waitFor(() => expect(lineWith("three")).toHaveClass("cm-follow-read"));
  expect(within(editor()).getByTestId("editor-follow-activity")).toHaveTextContent("查看第 3 行");
  expect(tabNames()).toEqual(["a.ts"]);

  client.texts["a.ts"] = "one\nnew\nthree\n";
  work.push(...edit("2", "a.ts", "two", "new"));
  agentDoes(...work);
  await waitFor(() => expect(lineWith("new")).toHaveClass("cm-follow-added"));
  expect(within(editor()).getByTestId("editor-follow-activity")).toHaveTextContent("修改 +1 −1");
  expect(message).toHaveFocus();

  // Its scrollbar only looks around; the text takes over and leaves the file open.
  fireEvent.pointerDown(editor().querySelector(".cm-scroller")!);
  expect(toggle()).toHaveAttribute("aria-pressed", "true");
  fireEvent.pointerDown(lineWith("new")!);
  expect(toggle()).toHaveAttribute("aria-pressed", "false");
  expect(within(editor()).queryByTestId("editor-follow-activity")).not.toBeInTheDocument();
  expect(lineWith("new")).not.toHaveClass("cm-follow-added");

  work.push(...read("3", "b.ts", 1));
  agentDoes(...work);
  fireEvent.click(toggle());
  await waitFor(() => expect(tabNames()).toEqual(["a.ts", "b.ts"]));
  fireEvent.click(within(editor()).getByRole("button", { name: "关闭 b.ts" }));
  expect(tabNames()).toEqual(["a.ts"]);
  expect(toggle()).toHaveAttribute("aria-pressed", "false");
});

test("closing the file of the agent keeps the editor empty until it is switched on again", async () => {
  openWorkbench();
  const work = read("1", "a.ts", 1);
  agentDoes(...work);
  await waitFor(() => expect(tabNames()).toEqual(["a.ts"]));

  fireEvent.click(within(editor()).getByRole("button", { name: "关闭 a.ts" }));
  agentDoes(...work, ...read("2", "b.ts", 1));
  const choice = within(editor()).getByRole("checkbox", { name: "跟随智能体" });
  expect(choice).not.toBeChecked();
  expect(tabNames()).toEqual([]);

  fireEvent.click(choice);
  await waitFor(() => expect(tabNames()).toEqual(["b.ts"]));
});
