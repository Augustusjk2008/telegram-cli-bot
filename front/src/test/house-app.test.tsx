import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Profiler } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ChatDraftContext, type ChatTranscript } from "../chat/chatHost";
import { Observer, stepsOf, type RoomLife } from "../house/activity";
import { Trail } from "../house/Bay";
import { HouseApp, keepRooms, lossOf, scrollOn } from "../house/HouseApp";
import { planList, scrollTo } from "../house/plan";
import type { Body, Part, Setting } from "../house/sheet/orders";
import { Sheet } from "../house/SheetView";
import { StepList } from "../house/StepList";
import { setHostClock, setSilence } from "../house/time";
import { Wall } from "../house/Wall";
import type { Resident } from "../house/words";
import { ChatScreen } from "../screens/ChatScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { ActivitySnapshot, BotSummary, ChatMessage, ChatTraceEvent, SessionState } from "../services/types";
import { toolCall } from "./traceEvents";

const MESSAGES: ChatMessage[] = [
  { id: "q", role: "user", text: "修好它", createdAt: "2026-01-01T00:00:00Z", state: "done" },
  { id: "a", role: "assistant", text: "好了", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:01:00Z", state: "done", meta: { traceCount: 2 } },
];

class HouseClient extends MockWebBotClient {
  capabilities: SessionState["capabilities"] | null = null;
  busy: string[] = [];
  agents = [{ alias: "main", displayName: "总管" }, { alias: "web", displayName: "前端" }];
  getActivity = async (): Promise<ActivitySnapshot | null> => null;

  override async restoreSession() {
    const session = await this.login({ username: "ada", password: "" });
    return this.capabilities ? { ...session, capabilities: this.capabilities } : session;
  }

  override async listBots(): Promise<BotSummary[]> {
    const [bot] = await super.listBots();
    return this.agents.map((own) => ({
      ...bot, ...own, isMain: own.alias === "main", lastAnswerTerminalAt: "2026-01-01T00:00:00Z",
      ...(this.busy.includes(own.alias) ? { status: "busy", activityStatus: "busy", busyAgentCount: 1, busyChatSessions: [{ id: "main", title: "" }] } : {}),
    }) as BotSummary);
  }

  override async listMessages() {
    return { items: MESSAGES };
  }

  override getMessageTrace = vi.fn(async () => ({ trace: toolCall("Bash", { command: "npm test" }, { text: "ok" }) })) as unknown as MockWebBotClient["getMessageTrace"];
}

const SIZE = { w: 1200, h: 700 };
/** What the page wants to be drawn. */
function watchSheet() {
  const parts = new Map<string, Part>();
  const { put } = Sheet.prototype;
  vi.spyOn(Sheet.prototype, "put").mockImplementation(function (this: Sheet, name, part) {
    if (part) parts.set(name, part);
    else parts.delete(name);
    put.call(this, name, part);
  });
  return { parts, bodies: () => [...parts.values()].flatMap(({ bodies }): readonly Body[] => bodies ?? []) };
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
  // Before the browser is taken away from it.
  cleanup();
  vi.useRealTimers();
  setHostClock(0);
  setSilence(0);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

test("a name typed at the wall opens the agent, whose pane lists the steps of the last turn", async () => {
  const client = new HouseClient();
  render(<HouseApp createClient={() => client} />);
  const lanes = await screen.findAllByRole("button", { name: /^(总管|前端)，/ });
  expect(lanes.every((lane) => lane.matches("button.house-lane[data-alias]"))).toBe(true);
  expect(lanes.map((lane) => lane.dataset.alias)).toEqual(["main", "web"]);
  for (const lane of lanes) expect(lane).toHaveAttribute("aria-label", expect.stringMatching(/^(总管|前端)，\S/));
  expect(document.querySelector(".house-sum")).toHaveTextContent(/2\s*个智能体/);
  const front = document.querySelector<HTMLElement>(".house-front")!;
  expect(front).not.toHaveAttribute("data-away");
  expect(front.hasAttribute("inert")).toBe(false);

  const field = screen.getByRole("searchbox", { name: "查找智能体" });
  expect(field).toHaveFocus();
  await userEvent.type(field, "总{Enter}");
  await waitFor(() => expect(window.location.hash).toBe("#main"));
  await waitFor(() => expect(screen.getByPlaceholderText("输入消息")).toHaveFocus());
  expect(front).toHaveAttribute("data-away");
  expect(front.hasAttribute("inert")).toBe(true);

  const room = await screen.findByRole("region", { name: "总管 的工作" });
  const step = await within(room).findByRole("button", { name: "运行 npm test" });
  fireEvent.click(step);
  expect(step).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(step, { key: "Escape" });
  expect(step).toHaveAttribute("aria-expanded", "false");

  act(() => window.history.back());
  await waitFor(() => expect(screen.getByRole("searchbox", { name: "查找智能体" })).toBeVisible());
  await waitFor(() => expect(front).not.toHaveAttribute("data-away"));
  expect(front.hasAttribute("inert")).toBe(false);
});

test("panes show what the host reports, and in an opened one the conversation adds to it", async () => {
  const client = new HouseClient();
  client.busy = ["web"];
  client.getActivity = async () => live("web", toolCall("Read", { file_path: "/srv/app.ts" }));
  render(<HouseApp createClient={() => client} />);
  const lane = await screen.findByRole("button", { name: "前端，查看 app.ts" });
  expect(lane).toHaveAccessibleDescription("Codex。查看 app.ts");
  fireEvent.click(lane);
  const room = await screen.findByRole("region", { name: "前端 的工作" });
  expect(room).toHaveTextContent("查看");
  // The conversation adds the steps of its turn.
  expect(await within(room).findByRole("button", { name: "运行 npm test" })).toBeInTheDocument();
  // Everybody stays in the list beside the opened agent.
  expect(screen.getByRole("button", { name: "总管，1月1日" })).toBeInTheDocument();
});

test("an agent that disappears right after its work leaves nothing behind that goes on", async () => {
  // At a fixed second: at the turn of a minute the wall writes its times again, as it should.
  vi.useFakeTimers({ now: new Date(2026, 0, 1, 12, 0, 10) });
  const own = { place: 0, unread: false, bot: { alias: "web", cliType: "claude" } as BotSummary, name: "前端" };
  const idle: RoomLife = { girl: "claude", chats: [], helpers: [], vague: false, rest: "rest", ended: "" };
  const chat = new Observer().room({ ...own.bot, busyAgentCount: 1 }, { data: live("web", []), at: Date.now() }, { now: Date.now(), unread: false }).chats;
  const written = vi.fn();
  const wall = (residents: Resident[]) => <Profiler id="wall" onRender={written}><Wall residents={residents} size={SIZE} opened="" loading={false} error="" mayCreate mark={null} links={null} onPlan={() => {}} onOpen={() => {}} /></Profiler>;
  const { rerender } = render(wall([{ ...own, busy: true, life: { ...idle, chats: chat } }]));
  rerender(wall([{ ...own, busy: false, life: idle }]));
  expect(document.querySelector(".house-bay")).not.toBeNull();
  rerender(wall([]));
  await act(async () => { await vi.advanceTimersByTimeAsync(6_000); });
  written.mockClear();
  await act(async () => { await vi.advanceTimersByTimeAsync(2_000); });
  expect(written).not.toHaveBeenCalled();
});

test("on a host without reports it still shows who works", async () => {
  const client = new HouseClient();
  client.busy = ["web"];
  render(<HouseApp createClient={() => client} />);
  expect(await screen.findByRole("button", { name: "前端，工作中" })).toBeInTheDocument();
  const sum = document.querySelector(".house-sum");
  expect(sum).toHaveTextContent(/2\s*个智能体/);
  expect(sum).toHaveTextContent(/1\s*工作中/);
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

test("in a long list the opened agent is in sight, and the portraits go where the names are scrolled to", async () => {
  const client = new HouseClient();
  client.agents = Array.from({ length: 40 }, (_, i) => ({ alias: i ? `a${i}` : "main", displayName: `智能体 ${i}` }));
  const sheet = watchSheet();
  window.history.replaceState(null, "", "/house#a35");
  render(<HouseApp createClient={() => client} />);
  const line = await screen.findByRole("button", { name: /^智能体 35，/ });
  const list = line.closest<HTMLElement>("[data-scrolls]")!;
  const lines = [...list.querySelectorAll("button")];
  const unread = lines.filter((button) => button.hasAttribute("data-unread")).length;
  const plan = planList(SIZE.h, [{ count: unread, news: true }, { count: lines.length - unread, news: false }]);
  const at = lines.indexOf(line as HTMLButtonElement);
  expect(list.scrollTop).toBe(scrollTo(plan, at));
  expect(screen.getByRole("button", { name: "全部" }).closest("[data-scrolls]")).toBeNull();
  const portrait = () => sheet.bodies().find(({ key }) => key === "a35/list")!.within!.y - 1;
  expect(portrait()).toBeCloseTo(plan.lines[at].y - list.scrollTop, 6);
  expect(sheet.parts.get("list")).toMatchObject({ dragged: false });
  list.scrollTop = 40;
  fireEvent.scroll(list);
  // At once, and before the next picture; when the list has come to rest everything else may glide again.
  expect(portrait()).toBeCloseTo(plan.lines[at].y - 40, 6);
  expect(sheet.parts.get("list")).toMatchObject({ dragged: true });
  await waitFor(() => expect(sheet.parts.get("list")).toMatchObject({ dragged: false }));
});

test("whoever is opened stands in her pane, also if somebody further down was open before", async () => {
  const client = new HouseClient();
  const { bodies } = watchSheet();
  window.history.replaceState(null, "", "/house#web");
  render(<HouseApp createClient={() => client} />);
  for (const [name, alias] of [["总管", "main"], ["前端", "web"], ["总管", "main"]]) {
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${name}，`) }));
    await screen.findByRole("region", { name: `${name} 的工作` });
    expect(bodies().filter(({ within }) => !within).map(({ key }) => key)).toEqual([alias]);
  }
});

test("a link to an agent that is gone leads to the wall and leaves no trace in the history", async () => {
  const client = new HouseClient();
  window.history.replaceState(null, "", "/house#gone");
  const { length } = window.history;
  render(<HouseApp createClient={() => client} />);
  expect(await screen.findByRole("button", { name: /^前端，/ })).toBeInTheDocument();
  await waitFor(() => expect(window.location.hash).toBe(""));
  expect(window.history).toHaveLength(length);
});

test("back on the wall the keys go on from the agent that was open, and a letter still looks for somebody", async () => {
  render(<HouseApp createClient={() => new HouseClient()} />);
  const search = await screen.findByRole("searchbox", { name: "查找智能体" });
  await waitFor(() => expect(search).toHaveFocus());
  const lane = (name: string) => within(document.querySelector<HTMLElement>(".house-lanes")!).getByRole("button", { name: new RegExp(`^${name}`) });
  fireEvent.click(await waitFor(() => lane("前端")));
  await waitFor(() => expect(window.location.hash).toBe("#web"));
  fireEvent.click(await screen.findByRole("button", { name: "全部" }));
  await waitFor(() => expect(lane("前端")).toHaveFocus());
  expect(lane("前端")).toHaveAttribute("tabindex", "0");
  fireEvent.keyDown(lane("前端"), { key: "ArrowLeft" });
  expect(lane("总管")).toHaveFocus();
  fireEvent.keyDown(lane("总管"), { key: "w" });
  expect(search).toHaveFocus();
});

test("while a name is looked for the keys go from hit to hit, and Escape brings back the others", async () => {
  const client = new HouseClient();
  const bots = await client.listBots();
  client.listBots = async () => ["总管", "前端", "支付", "后端", "文档"].map((displayName, i) => ({ ...bots[0], alias: `a${i}`, displayName }));
  render(<HouseApp createClient={() => client} />);
  await waitFor(() => expect(document.querySelectorAll(".house-lane")).toHaveLength(5));
  const search = screen.getByRole("searchbox", { name: "查找智能体" });
  const press = (...keys: string[]) => keys.map((key) => {
    fireEvent.keyDown(document.activeElement!, { key });
    return (document.activeElement as HTMLElement).dataset.alias;
  });
  await userEvent.type(search, "端");
  expect(press("ArrowDown", "ArrowRight", "ArrowRight", "ArrowLeft", "End", "Home")).toEqual(["a1", "a3", "a3", "a1", "a3", "a1"]);
  expect(document.querySelectorAll(".house-lane[data-faded]")).toHaveLength(3);
  expect(press("Escape")).toEqual(["a1"]);
  expect(search).toHaveValue("");
  expect(document.querySelectorAll(".house-lane[data-faded]")).toHaveLength(0);
  expect(press("ArrowRight", "End", "Home")).toEqual(["a2", "a4", "a0"]);
});

test("what is seen below the board stays where it is, whoever begins or ends, also behind an opened agent", () => {
  let seed = 11;
  const next = (most: number) => { seed = (seed * 48271) % 2147483647; return seed % most; };
  const [w, view, chart] = [390, 844, 1400];
  let at = 0;
  let last = scrollOn({ open: false, w: 0, view: 0, high: 0, board: 0, left: 0, top: 0, lift: 0, held: false, jumps: false }, { open: false, w, view, high: chart, board: 0 }, 0);
  // Where the sheet and the lanes begin in the window.
  const sheet = (state: typeof last, scroll: number) => -state.lift - (state.open ? 0 : scroll);
  const lanes = (state: typeof last, scroll: number) => sheet(state, scroll) + state.top + state.board;
  let [stayed, came, jumped] = [0, 0, 0];
  for (let i = 0; i < 4_000; i += 1) {
    if (!last.open) at = next(3) ? at : next(last.high - view + 1);
    const board = next(2) ? last.board : Math.max(0, Math.min(1_400, last.board + 236 * (next(3) - 1)));
    const open = next(6) ? last.open : !last.open;
    const now = scrollOn(last, { open, w, view, high: chart + board, board }, at);
    const seen = last.open ? last.left : at;
    expect(now.lift).toBeGreaterThanOrEqual(0);
    if (!open) expect(now.top).toBe(now.lift);
    // The picture is a moment late, so it must not move in the window.
    if (now.jumps) jumped += 1;
    else expect(sheet(now, now.left)).toBe(sheet(last, at));
    if (seen > last.board) {
      expect(now.left - now.board).toBe(seen - last.board);
      if (!open && !last.open) { expect(lanes(now, now.left)).toBe(lanes(last, at)); stayed += 1; }
      if (!open && !last.open) expect(now.held).toBe(board !== last.board);
    } else {
      expect(now).toMatchObject({ left: seen, held: false });
      came += 1;
    }
    [last, at] = [now, now.left];
  }
  expect(Math.min(stayed, came)).toBeGreaterThan(300);
  expect(jumped).toBeLessThan(400);
});

test("whoever turns a phone and turns it back sees the same lanes", () => {
  const [upright, across] = [{ open: false, w: 390, view: 844, board: 280 }, { open: false, w: 844, view: 390, board: 250 }];
  const start = scrollOn({ open: false, w: 0, view: 0, high: 0, board: 0, left: 0, top: 0, lift: 0, held: false, jumps: false }, { ...upright, high: 2_455 }, 0);
  // How high the wall is in another window comes after the size.
  const turn = (last: typeof start, to: typeof upright, high: number, at: number) => scrollOn(scrollOn(last, { ...to, high: last.high, board: last.board }, at), { ...to, high }, at);
  for (const at of [0, 400, 1_200, 1_611]) {
    const turned = turn(start, across, 1_539, at);
    expect(turned.left / 1_149).toBeCloseTo(at / 1_611, 2);
    expect(Math.abs(turn(turned, upright, 2_455, turned.left).left - at)).toBeLessThan(2);
  }
});

test("while the page is open it moves itself, and the browser does not on the way back", async () => {
  window.history.scrollRestoration = "auto";
  const { unmount } = render(<HouseApp createClient={() => new HouseClient()} />);
  expect(window.history.scrollRestoration).toBe("manual");
  await screen.findByRole("button", { name: /^前端，/ });
  unmount();
  expect(window.history.scrollRestoration).toBe("auto");
});

test("the page is never drawn with the height that a window of another width needed", async () => {
  let width = 420;
  let resized = () => {};
  vi.stubGlobal("ResizeObserver", class { constructor(tell: () => void) { resized = tell; } observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
  const client = new HouseClient();
  client.agents = Array.from({ length: 30 }, (_, i) => ({ alias: i ? `a${i}` : "main", displayName: `智能体 ${i}` }));
  const settings: Setting[] = [];
  const { orders } = Sheet.prototype as unknown as { orders: (setting: Setting) => object };
  vi.spyOn(Sheet.prototype as unknown as { orders: typeof orders }, "orders").mockImplementation(function (this: Sheet, setting) { settings.push(setting); return orders.call(this, setting); });
  render(<HouseApp createClient={() => client} />);
  await screen.findByRole("button", { name: /^智能体 29，/ });
  expect(settings.at(-1)!.h).toBeGreaterThan(SIZE.h);
  settings.length = 0;
  width = SIZE.w;
  await act(async () => resized());
  expect(settings.length).toBeGreaterThan(0);
  expect(settings.filter(({ w, h }) => w !== SIZE.w || h !== SIZE.h)).toEqual([]);
});

test("the steps of a turn go by the clock of the host, and stand still while it is silent", async () => {
  const start = Date.parse("2026-01-01T12:00:00Z");
  const ahead = 3_600_000;
  const at = (seconds: number) => new Date(start + seconds * 1000).toISOString();
  vi.useFakeTimers({ now: start + 20_000 + ahead });
  setHostClock(ahead);
  const [call, answer] = toolCall("Read", { file_path: "/a/a.ts" }, { text: "x" });
  const [run] = toolCall("Bash", { command: "npm test" });
  const steps = stepsOf([{ ...call, createdAt: at(0) }, { ...answer, createdAt: at(4) }, { ...run, createdAt: at(10) }]);
  render(<StepList turnId="t" steps={steps} linesOf={() => null} running shown={-1} load={async () => null} onOpen={() => {}} width={600} />);
  const bar = () => { const { style } = [...document.querySelectorAll<HTMLElement>(".house-step-bar")].at(-1)!; return [style.getPropertyValue("--from"), style.getPropertyValue("--wide")]; };
  expect(bar()).toEqual(["0.5000", "0.5000"]);
  expect(screen.getAllByRole("button").map((step) => step.getAttribute("aria-label"))).toEqual(["查看 /a/a.ts，用时 4.0 秒", "运行 npm test，进行中"]);
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
  expect(bar()).toEqual(["0.2500", "0.7500"]);
  act(() => setSilence(start + 40_000 + ahead));
  await act(async () => { await vi.advanceTimersByTimeAsync(40_000); });
  expect(bar()).toEqual(["0.2500", "0.7500"]);
});

test("how long a command took that goes on in the background is not told, and its bar goes as far as it is known", () => {
  const at = (seconds: number) => new Date(Date.parse("2026-01-01T12:00:00Z") + seconds * 1000).toISOString();
  const run = (id: string, text: string, from: number, to: number) => [
    { id: `${id}a`, kind: "tool_call", rawType: "function_call", toolName: "exec_command", callId: id, summary: id, payload: { arguments: { cmd: id } }, createdAt: at(from) },
    { id: `${id}b`, kind: "tool_result", rawType: "function_call_output", toolName: "exec_command", callId: id, summary: text, payload: { output: text }, createdAt: at(to) },
  ] as ChatTraceEvent[];
  const steps = stepsOf([...run("npm run watch", "Chunk ID: a\nWall time: 2.0 seconds\nProcess running with session ID 7\nOutput:\nwatching", 0, 10), ...run("npm test", "Chunk ID: a\nWall time: 2.0 seconds\nProcess exited with code 0\nOutput:\nok", 10, 20)]);
  render(<StepList turnId="t" steps={steps} linesOf={() => null} running={false} shown={-1} load={async () => null} onOpen={() => {}} width={600} />);
  expect(screen.getAllByRole("button").map((step) => step.getAttribute("aria-label"))).toEqual(["运行 npm run watch", "运行 npm test，用时 10 秒"]);
  expect([...document.querySelectorAll<HTMLElement>(".house-step-bar")].map(({ style }) => style.getPropertyValue("--wide"))).toEqual(["0.5000", "0.5000"]);
});

test("a step that has failed still says how long it took, if that is known", () => {
  const step = { kind: "run", subject: "npm test", failed: true, running: false, at: 1000, took: 9.5 } as const;
  render(<Trail steps={[step, { ...step, failed: false }, { ...step, took: 0 }]} high={200} over={false} />);
  expect([...document.querySelectorAll(".house-trail small")].map(({ textContent }) => textContent)).toEqual(["✗ 9.5 秒", "9.5 秒", "✗"]);
});

test("the list of the last steps cuts off no time, however long one of them took", () => {
  const step = { kind: "run", subject: "npm run e2e", at: 1000, took: 0.3, failed: false, running: false } as const;
  /** The widest of its types is DejaVu Sans Mono at 11 pixels, with a space that is narrower by 0.28 of that. */
  const needed = (text: string) => Array.from(text).reduce((sum, sign) => sum + (sign > "\u2e7f" ? 11 : sign === " " ? 3.54 : 6.62), 0);
  for (const took of [0.3, 114, 774, 3599, 86_340]) for (const failed of [false, true]) for (const before of [[], [step]]) {
    const { unmount } = render(<Trail steps={[...before, { ...step, at: 2_000, took, failed }]} high={200} over={false} />);
    const times = [...document.querySelectorAll(".house-trail small")].map(({ textContent }) => textContent ?? "");
    const room = Number.parseFloat(document.querySelector<HTMLElement>(".house-trail")!.style.getPropertyValue("--ends"));
    expect(room, times.join(", ")).toBeGreaterThanOrEqual(Math.max(...times.map(needed)));
    expect(room, times.join(", ")).toBeLessThan(Math.max(...times.map(needed)) + 6);
    unmount();
  }
});

test("an opened agent with something that would be lost is never dropped, and leaving names what that is", () => {
  expect(keepRooms(["a", "b", "c"], "d", [])).toEqual(["b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "d", ["a"])).toEqual(["a", "b", "c", "d"]);
  expect(keepRooms(["a", "b", "c"], "a", ["b"])).toEqual(["b", "c", "a"]);
  expect([lossOf({ message: [], file: [] }), lossOf({ message: ["a"], file: [] }), lossOf({ message: [], file: ["a"] }), lossOf({ message: ["a"], file: ["b"] })])
    .toEqual(["", "还没发出的消息", "文件里还没保存的修改", "还没发出的消息和文件里还没保存的修改"]);
});

test("whoever has written a message is asked before they leave, also if it stands in another chat, and not once it is gone", async () => {
  const client = new HouseClient();
  const { id: other } = await client.createChatSession("main", "评审");
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  window.history.replaceState(null, "", "/house#main");
  render(<HouseApp createClient={() => client} />);
  const field = async () => {
    await waitFor(() => expect(screen.getByPlaceholderText("输入消息")).toBeEnabled());
    return screen.getByPlaceholderText("输入消息");
  };
  const leave = () => act(async () => document.querySelector<HTMLElement>(".house-link[data-account]")!.click());
  const chat = (value: string) => act(async () => { fireEvent.change(screen.getByRole("combobox", { name: "当前 Agent" }), { target: { value } }); });

  await userEvent.type(await field(), "再来");
  await waitFor(() => expect(screen.getByRole("combobox", { name: "当前 Agent" })).toHaveTextContent("评审"));
  await chat(other);
  expect(await field()).toHaveValue("");
  await leave();
  act(() => setSilence(Date.now(), true));
  await userEvent.click(screen.getByRole("button", { name: "登录已失效" }));
  expect(ask.mock.calls).toEqual([["还没发出的消息会丢失，仍要继续吗？"], ["还没发出的消息会丢失，仍要继续吗？"]]);
  act(() => setSilence(0, false));
  await chat("main");
  expect(await field()).toHaveValue("再来");

  await userEvent.clear(await field());
  await leave();
  expect(ask).toHaveBeenCalledTimes(2);
  expect(await screen.findByLabelText("用户名")).toBeInTheDocument();
});

test.each(["the browser has nothing to do", "it is busy", "somebody points at an agent"])("the first answer is read in its form at once, because one has been written out of sight as soon as %s", async (when) => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const idle: (() => void)[] = [];
  if (when !== "it is busy") vi.stubGlobal("requestIdleCallback", (call: () => void) => idle.push(call));
  vi.stubGlobal("cancelIdleCallback", () => {});
  render(<HouseApp createClient={() => new HouseClient()} />);
  const lane = await screen.findByRole("button", { name: /^前端，/ });
  const written = () => document.querySelector("[hidden] .chat-markdown-content");
  await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
  expect(written()).toBeNull();
  if (when === "somebody points at an agent") fireEvent.pointerOver(lane);
  else if (idle.length) act(() => idle.forEach((call) => call()));
  else await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  await vi.waitFor(() => expect(written()).not.toBeNull(), { timeout: 5_000 });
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
