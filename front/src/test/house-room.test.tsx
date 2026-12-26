import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRef, useMemo, useRef } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ChatTranscript } from "../chat/chatHost";
import { stepsOf, type Report, type RoomLife } from "../house/activity";
import { crewOf, type Guest } from "../house/casting";
import { HouseApp } from "../house/HouseApp";
import { BAR, planList, planRoom, scrollTo } from "../house/plan";
import { Rail } from "../house/Rail";
import { StepList } from "../house/StepList";
import { useReading } from "../house/turns";
import { useRoomWork, WorkPane } from "../house/WorkPane";
import type { Resident } from "../house/words";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { ActivitySnapshot, BotSummary, ChatMessage, ChatTraceEvent } from "../services/types";
import { Feed } from "../utils/feed";
import { toolCall } from "./traceEvents";

/** Tells everybody who watches the size of an element that it has another one. */
let resized: Set<() => void>;
let portrait: boolean;

beforeEach(() => {
  resized = new Set();
  portrait = false;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") || (portrait && query.includes("max-width")), media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class {
    constructor(private readonly tell: () => void) {}
    observe() { resized.add(this.tell); }
    unobserve() {}
    disconnect() { resized.delete(this.tell); }
  });
  vi.stubGlobal("CSS", { escape: (value: string) => value });
  window.history.replaceState(null, "", "/house");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

/** An element with a height and a text that is longer, which scrolls like in a browser. */
function scrolling(element: HTMLElement, { high, whole }: { high: number; whole: number }) {
  const box = { high, whole, top: 0 };
  const last = () => Math.max(0, box.whole - box.high);
  Object.defineProperties(element, {
    clientHeight: { get: () => box.high },
    clientWidth: { get: () => 390 },
    scrollHeight: { get: () => box.whole },
    scrollTop: { get: () => Math.min(box.top, last()), set: (top: number) => { box.top = Math.max(0, Math.min(top, last())); } },
  });
  return {
    resize(next: number) {
      box.high = next;
      box.top = Math.min(box.top, last());
      act(() => resized.forEach((tell) => tell()));
      fireEvent.scroll(element);
    },
    scroll(top: number) {
      element.scrollTop = top;
      fireEvent.scroll(element);
    },
    grow(next: number) { box.whole = next; },
  };
}

test("whoever is at the end of the conversation stays there when its window becomes lower, and only a reader changes the turn", async () => {
  vi.useFakeTimers();
  const messages = ["a", "b"].flatMap((id) => [{ id: `q${id}`, role: "user", text: id }, { id, role: "assistant", text: id }]);
  const feed = new Feed({ messages } as unknown as ChatTranscript | null);
  let turn = () => "";
  function Page() {
    const room = useRef<HTMLDivElement>(null);
    const { reading, onScroll } = useReading(feed, room);
    turn = reading.read;
    return (
      <div ref={room} onScrollCapture={onScroll}>
        <div data-testid="chat-scroll-container">{messages.map(({ id }) => <p key={id} data-message-id={id} />)}</div>
      </div>
    );
  }
  render(<Page />);
  const chat = screen.getByTestId("chat-scroll-container");
  const { resize, scroll, grow } = scrolling(chat, { high: 400, whole: 2000 });
  // Every message is 500 high.
  [...chat.children].forEach((row, i) => { row.getBoundingClientRect = () => ({ bottom: (i + 1) * 500 - chat.scrollTop }) as DOMRect; });
  chat.getBoundingClientRect = () => ({ top: 0, height: chat.clientHeight }) as DOMRect;
  const rest = () => act(async () => { await vi.advanceTimersByTimeAsync(200); });

  resize(400);
  scroll(1600);
  await rest();
  for (const high of [250, 120, 400]) {
    resize(high);
    await rest();
    expect([chat.scrollTop, turn()]).toEqual([2000 - high, ""]);
  }
  scroll(700);
  await rest();
  expect(turn()).toBe("a");
  for (const high of [250, 700]) {
    resize(high);
    await rest();
    expect([chat.scrollTop, turn()]).toEqual([700, "a"]);
  }
  // Something was opened above: what is being read stays in sight.
  scroll(1300);
  grow(2600);
  resize(300);
  expect(chat.scrollTop).toBe(1300);
  scroll(2300);
  await rest();
  expect(turn()).toBe("");
});

test("the keys go through the list beside an opened agent, which is one stop on the way", () => {
  const idle: RoomLife = { girl: "claude", chats: [], helpers: [], vague: false, rest: "rest", ended: "" };
  const residents = Array.from({ length: 40 }, (_, place): Resident => ({ place, bot: { alias: `a${place}`, cliType: "claude" } as BotSummary, name: `${place}`, busy: false, unread: false, life: idle }));
  const onOpen = vi.fn();
  render(<><Rail residents={residents} current="a3" high={700} back={null} onOpen={onOpen} /><input /></>);
  const list = document.querySelector<HTMLElement>(".house-rail-list")!;
  const stops = () => [...list.querySelectorAll<HTMLElement>("[tabindex='0']")].map(({ dataset }) => dataset.alias);
  const press = (key: string) => {
    fireEvent.keyDown(document.activeElement!, { key });
    expect(stops()).toEqual([(document.activeElement as HTMLElement).dataset.alias]);
    return stops()[0];
  };
  expect(stops()).toEqual(["a3"]);
  act(() => list.querySelector<HTMLElement>("[tabindex='0']")!.focus());
  expect(["ArrowDown", "ArrowDown", "ArrowUp"].map(press)).toEqual(["a4", "a5", "a4"]);
  expect(["Home", "ArrowUp"].map(press)).toEqual(["a0", "a0"]);
  expect(list.scrollTop).toBe(0);
  expect(["End", "ArrowDown"].map(press)).toEqual(["a39", "a39"]);
  expect(list.scrollTop).toBe(scrollTo(planList(700, [{ count: 40, news: false }]), 39, 0));
  expect(list.scrollTop).toBeGreaterThan(0);
  // Whoever comes back finds the opened agent.
  act(() => document.querySelector("input")!.focus());
  expect(stops()).toEqual(["a3"]);
});

/** A list of agents: who is at work and with what, and who has an answer that nobody has read. */
const crowd = (count: number, { busy = {}, unread = {} }: { busy?: Record<number, string>; unread?: Record<number, string> }) =>
  Array.from({ length: count }, (_, place): Resident => ({
    place, name: `${place}`, busy: place in busy, unread: place in unread,
    bot: { alias: `a${place}`, cliType: "claude", lastAnswerPreview: unread[place], lastAnswerCompletedAt: NOW, lastAnswerTerminalAt: NOW } as BotSummary,
    life: {
      girl: "claude", helpers: [], vague: false, rest: "rest", ended: "",
      chats: place in busy ? [{ id: "main", doing: "read", failed: false, subject: busy[place] }] : [],
    } as unknown as RoomLife,
  }));

test("the list puts unread agents first, then those at work, and tells what an answer says or what is being done", () => {
  const said = "<PLAN_DRAFT>## **完成**\n\n- 改了 `a.ts`";
  render(<Rail residents={crowd(4, { busy: { 2: "work.ts", 3: "late.ts" }, unread: { 1: said, 3: "旧答复" } })} current="a2" high={700} back={null} onOpen={() => {}} />);
  const rows = [...document.querySelectorAll<HTMLButtonElement>(".house-neighbour")];
  expect(rows.map(({ dataset }) => dataset.alias)).toEqual(["a1", "a3", "a2", "a0"]);
  expect(rows.map((row) => row.hasAttribute("data-unread"))).toEqual([true, true, false, false]);
  expect([...document.querySelectorAll<HTMLElement>(".house-rail-section")].map(({ textContent }) => textContent)).toEqual(["未读2", "工作中1", "其他1"]);
  expect(rows[0]).toHaveTextContent("完成 改了 a.ts");
  expect(rows.slice(0, 3).map(({ title }) => title)).toEqual(["新回复，完成 改了 a.ts", "查看 late.ts", "查看 work.ts"]);
  // Whoever is at work again is told by that and not by the answer before it.
  expect(rows[1]).not.toHaveTextContent("旧答复");
  expect(rows[1]).toHaveAccessibleName("3，查看 late.ts，未读");
});

test("whoever reads further down in the list is not called back, and an opened agent whose answer has been read stays in sight", () => {
  const show = (current: string, who: Parameters<typeof crowd>[1]) => <Rail residents={crowd(40, who)} current={current} high={640} back={null} onOpen={() => {}} />;
  const { rerender } = render(show("a2", { unread: { 20: "答复" } }));
  const list = document.querySelector<HTMLElement>(".house-rail-list")!;
  list.scrollTop = 500;
  fireEvent.scroll(list);
  for (const who of [{ unread: { 20: "答复" }, busy: { 30: "a.ts" } }, { unread: { 20: "答复", 30: "答复" } }, { unread: { 20: "答复" } }]) {
    rerender(show("a2", who));
    expect(list.scrollTop).toBe(500);
  }
  cleanup();

  render(show("a35", { unread: { 35: "答复" } })).rerender(show("a35", {}));
  const { lines, view } = planList(640, [{ count: 40, news: false }]);
  const { scrollTop } = document.querySelector<HTMLElement>(".house-rail-list")!;
  expect(scrollTop).toBeGreaterThan(0);
  expect(lines[35].y + lines[35].h - scrollTop).toBeLessThanOrEqual(BAR + view);
});

test("on a phone the line of an opened agent names other chats, helpers, one that has failed, and below what she has said", async () => {
  portrait = true;
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(780);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(360);
  const now = new Date().toISOString();
  const trace = [{ id: "s", kind: "commentary", rawType: "assistant", summary: "先看看**入口**。" }, ...toolCall("Read", { file_path: "/srv/app.ts" })];
  const chat = { id: "main", title: "", turnId: "t", answerId: "other", startedAt: now, trace, waitingApproval: false };
  const task = { taskId: "1", name: "tester", chatId: "main", status: "running", modelTier: "low", cliType: "claude", startedAt: now, trace: [] };
  const client = new MockWebBotClient();
  const listBots = client.listBots.bind(client);
  client.listBots = async () => [{ ...(await listBots())[0], alias: "main", displayName: "总管", status: "busy", activityStatus: "busy", busyAgentCount: 1, busyChatSessions: [{ id: "main", title: "" }] } as BotSummary];
  client.getActivity = async () => ({ now, items: [{ alias: "main", chats: [chat, { ...chat, id: "ses_1", title: "登录", turnId: "u" }], tasks: [task, { ...task, taskId: "2", name: "writer", status: "failed" }] }] }) as unknown as ActivitySnapshot;
  window.history.replaceState(null, "", "/house#main");
  render(<HouseApp createClient={() => client} />);
  await waitFor(() => expect(document.querySelector(".house-phone-line")).toHaveTextContent("2 个会话"));
  expect([...document.querySelectorAll(".house-phone-line .house-notes")].map(({ textContent }) => textContent)).toEqual(["2 个会话", "1 个帮手✗1，1 个失败"]);
  expect([".house-line", "q"].map((part) => document.querySelector(`.house-phone-line ${part}`)?.textContent)).toEqual(["/srv/app.ts", "先看看入口。"]);
});

test("the steps follow the work until somebody reads further up, and again from the end on", () => {
  const steps = (count: number) => stepsOf(Array.from({ length: count }, (_, i) => toolCall("Read", { file_path: `/a/${i}.ts` }, { text: "x" })).flat());
  const list = (count: number) => <StepList turnId="t" steps={steps(count)} linesOf={() => null} running shown={-1} load={async () => null} onOpen={() => {}} width={600} />;
  const { rerender } = render(list(10));
  const element = screen.getByRole("list", { name: "这一轮的步骤" });
  const { resize, scroll, grow } = scrolling(element, { high: 100, whole: 300 });
  const more = (count: number) => { grow(count * 30); rerender(list(count)); };
  more(11);
  expect(element.scrollTop).toBe(230);
  resize(60);
  expect(element.scrollTop).toBe(270);
  scroll(100);
  more(12);
  resize(100);
  expect(element.scrollTop).toBe(100);
  // Folded away it has no height, and Firefox forgets how far it was scrolled.
  resize(0);
  element.scrollTop = 0;
  more(13);
  resize(100);
  expect(element.scrollTop).toBe(100);
  scroll(290);
  more(14);
  expect(element.scrollTop).toBe(320);
});

test("a step that is opened from its mark has the keys", () => {
  const opener = createRef<(index: number) => void>();
  const steps = stepsOf([1, 2].flatMap((i) => toolCall("Bash", { command: `make ${i}` }, { text: "x" })));
  render(<StepList turnId="t" steps={steps} linesOf={() => null} running={false} shown={-1} load={async () => null} onOpen={() => {}} opener={opener} width={600} />);
  act(() => opener.current!(0));
  const step = screen.getByRole("button", { name: /make 1/ });
  expect(step).toHaveAttribute("aria-expanded", "true");
  expect(step).toHaveFocus();
});

// ------------------------------------------------------------------ the turn in the pane

const NOW = "2026-12-26T01:00:00.000Z";
const BOT = { alias: "main", cliType: "claude", status: "busy", activityStatus: "busy" } as BotSummary;
const answered = (id: string, more: Partial<ChatMessage> = {}) => [
  { id: `q${id}`, role: "user", text: `问题 ${id}`, createdAt: NOW },
  { id, role: "assistant", text: `回答 ${id}`, state: "done", createdAt: NOW, ...more },
] as ChatMessage[];
const working = (id: string, trace: ChatTraceEvent[]) => answered(id, { text: "", state: "streaming", meta: { trace, traceCount: trace.length } });

/** The pane of an opened agent beside a conversation with these messages. */
function openPane(messages: readonly ChatMessage[], { agentId = "main", items = [] as unknown[], getMessageTrace = async () => ({ trace: [] as ChatTraceEvent[] }) } = {}) {
  const transcript = (now: readonly ChatMessage[]) => ({
    client: { getMessageTrace }, sessionId: "", agentId, loading: false, messages: now, streaming: now.at(-1)?.state === "streaming",
  }) as unknown as ChatTranscript;
  const feed = new Feed<ChatTranscript | null>(transcript(messages));
  const reports = new Feed({ data: { now: NOW, items }, at: Date.parse(NOW) } as unknown as Report);
  const [reading, draft] = [new Feed(""), new Feed("")];
  function Pane() {
    const work = useRoomWork({ bot: BOT, reports, feed, reading, draft, allowTrace: true, active: true, portrait: false, folded: false });
    const guest = useMemo<Guest>(() => ({ resident: { place: 0, bot: BOT, name: "总管", busy: true, unread: false, life: work.life }, over: null }), [work.life]);
    const plan = planRoom({ w: 1707, h: 830 }, { alias: "main", crew: crewOf(guest), share: 0.4, portrait: false, unfolded: false });
    return <WorkPane name="总管" plan={plan} work={work} guest={guest} unfolded={false} onToggle={() => {}} />;
  }
  render(<Pane />);
  return {
    say: (now: readonly ChatMessage[]) => act(async () => feed.publish(transcript(now))),
    read: (id: string) => act(async () => reading.publish(id)),
  };
}
const question = () => document.querySelector(".house-question")?.textContent;
const pages = () => document.querySelector(".house-turn-pages span")?.textContent;
const rows = () => [...document.querySelectorAll<HTMLElement>(".house-step")];
const press = (name: string) => act(async () => screen.getByRole("button", { name }).click());

test("at the end of a turn its steps stay as they are, also if the host does not send them again", async () => {
  const trace = ["a", "b", "c"].flatMap((name) => toolCall("Read", { file_path: `/srv/${name}.ts` }, { text: "x" }));
  let refuse = (_: Error) => {};
  const { say } = openPane(working("1", trace), { getMessageTrace: () => new Promise((_, reject) => { refuse = reject; }) });
  await act(async () => { rows()[1].focus(); rows()[1].click(); });
  const [, second] = rows();
  const stays = () => {
    expect(rows()).toHaveLength(3);
    expect(document.activeElement).toBe(second);
    expect(second).toHaveAttribute("aria-expanded", "true");
    expect(document.querySelector(".house-turn-status")).toBeNull();
  };
  await say(answered("1", { meta: { traceCount: trace.length, toolCallCount: 3 } }));
  stays();
  await act(async () => { await new Promise((done) => { window.setTimeout(done, 5); }); refuse(new Error("Failed to fetch")); });
  stays();
});

test("the steps go to a new turn unless somebody is reading an earlier one, and catch up once a step is closed", async () => {
  const read = (name: string) => toolCall("Read", { file_path: `/srv/${name}.ts` }, { text: "x" });
  const first = [...answered("1", { meta: { trace: read("a"), traceCount: 2 } }), ...answered("2", { meta: { trace: read("b"), traceCount: 2 } })];
  const { say, read: scrolledTo } = openPane(first);
  await press("上一轮");
  expect(question()).toBe("问题 1");
  // The conversation still stands at its end.
  await say([...first, ...working("3", read("c"))]);
  expect(question()).toBe("问题 3");

  await scrolledTo("1");
  expect(question()).toBe("问题 1");
  const second = [...first, ...answered("3", { meta: { trace: read("c"), traceCount: 2 } })];
  await say([...second, ...working("4", read("d"))]);
  expect(question()).toBe("问题 1");

  await act(async () => rows()[0].click());
  await scrolledTo("2");
  expect(question()).toBe("问题 1");
  await act(async () => rows()[0].click());
  expect(question()).toBe("问题 2");
  // That is no reason to leave a turn that was picked here.
  await press("上一轮");
  for (let i = 0; i < 2; i += 1) await act(async () => rows()[0].click());
  expect(question()).toBe("问题 1");
});

test("turns are counted only in a conversation whose beginning is known", async () => {
  const many = (count: number, from = 0) => Array.from({ length: count }, (_, i) => answered(`${from + i}`)).flat();
  const { say } = openPane(many(24));
  expect(pages()).toBe("第 24 轮，共 24 轮");
  await say(many(26));
  expect(pages()).toBe("第 26 轮，共 26 轮");
  // Read again, only its last 50 messages come.
  await say(many(25, 10));
  expect(pages()).toBe("最近一轮");
  await press("上一轮");
  expect(pages()).toBe("倒数第 2 轮");
});

test.each([
  ["stopped by somebody", { state: "error", meta: { completionState: "cancelled" } }, "已停止"],
  ["failed", { state: "error", meta: { completionState: "error" } }, "没有完成"],
  ["stopped or failed, nobody knows", { state: "error" }, "没有完成"],
  ["answered", {}, "这一轮没有用到工具，直接回答了"],
] as [string, Partial<ChatMessage>, string][])("a turn without steps says how it ended: %s", (_, more, told) => {
  openPane(answered("1", more));
  expect(document.querySelector(".house-turn-work")?.textContent).toBe(told);
  expect(Boolean(document.querySelector(".house-turn-bad"))).toBe(told === "没有完成");
});

test("only a step of the chat on the stage is marked, although those of a helper may go by the same numbers", () => {
  const trace = toolCall("Read", { file_path: "/srv/a.ts" });
  const items = [{ alias: "main", chats: [{ id: "main", title: "", turnId: "t", answerId: "1", startedAt: NOW, trace, waitingApproval: false }], tasks: [] }];
  openPane(working("1", trace), { items });
  expect(document.querySelectorAll("[data-shown]")).toHaveLength(1);
  cleanup();
  openPane(working("h", trace), { items, agentId: "cluster-slot-1" });
  expect(rows()).toHaveLength(1);
  expect(document.querySelectorAll("[data-shown]")).toHaveLength(0);
});
