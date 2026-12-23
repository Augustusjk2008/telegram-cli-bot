import { expect, test } from "vitest";
import { keepSame, Observer, type LiveChat, type Report } from "../house/activity";
import { helperLine, lineText, roomLine } from "../house/words";
import { readSteps } from "../chat/workSteps";
import type { BotSummary, ChatActivity, ChatTraceEvent, TeamTaskActivity } from "../services/types";
import { toolCall } from "./traceEvents";

const NOW = Date.parse("2026-01-01T12:00:00Z");
const iso = (time: number) => new Date(time).toISOString();
const BOT = { alias: "web", activityStatus: "busy", lastAnswerTerminalAt: iso(NOW - 3_600_000) } as BotSummary;

const chat = (trace: ChatTraceEvent[], more: Partial<ChatActivity> = {}): ChatActivity => ({
  id: "main", title: "", turnId: "turn", answerId: "answer", startedAt: iso(NOW - 60_000), trace, waitingApproval: false, ...more,
});
const task = (taskId: string, status: string, trace: ChatTraceEvent[] = []): TeamTaskActivity => ({
  taskId, name: taskId, chatId: "main", status, modelTier: "low", cliType: "codex", startedAt: iso(NOW), trace,
});
const report = (chats: ChatActivity[], tasks: TeamTaskActivity[] = []): Report => ({ data: { now: iso(NOW), items: [{ alias: "web", chats, tasks }] }, at: NOW });
const say = (text: string): ChatTraceEvent => ({ id: text, kind: "commentary", rawType: "assistant", summary: text });
const look = (observer: Observer, given: Report, now = NOW, live?: LiveChat) => observer.room(BOT, given, { now, unread: false, live });
const lineOf = (life: ReturnType<typeof look>) => lineText(roomLine({ bot: BOT, busy: true, unread: false, life }));

test("a short step is acted out for a moment, and what was over before anybody looked is not repeated", () => {
  const observer = new Observer();
  const before = toolCall("Read", { file_path: "/a/old.ts" }, { text: "x" });
  expect(lineOf(look(observer, report([chat(before)])))).toBe("正在想");

  const after = report([chat([...before, ...toolCall("Edit", { file_path: "/a/new.ts", old_string: "a", new_string: "b" }, { text: "ok" })])]);
  expect(lineOf(look(observer, after, NOW + 2_000))).toBe("修改 new.ts");
  expect(lineOf(look(observer, after, NOW + 6_000))).toBe("修改 new.ts");
  expect(lineOf(look(observer, after, NOW + 7_000))).toBe("正在想");
});

test("a running command is as old as the host says, whatever the clock of the browser", () => {
  const [call] = toolCall("Bash", { command: "npm test" });
  const given = report([chat([{ ...call, createdAt: iso(NOW - 200_000) }])]);
  const ahead = 3_600_000;
  const [seen] = look(new Observer(), { ...given, at: NOW + ahead }, NOW + ahead + 1_000).chats;
  expect(seen).toMatchObject({ doing: "run", subject: "npm test", age: 201, since: NOW + ahead - 60_000 });
});

test("a call that never got an answer is given up once the agent has gone on", () => {
  const observer = new Observer();
  const lost = toolCall("Bash", { command: "npm test" });
  const read = (name: string) => toolCall("Read", { file_path: `/a/${name}.ts` }, { text: "x" });
  expect(lineOf(look(observer, report([chat([...lost, ...read("one"), ...read("two")])])))).toBe("运行 npm test");
  expect(lineOf(look(observer, report([chat([...lost, ...read("one"), ...read("two"), ...read("three")])])))).toBe("查看 three.ts");
});

test("a question to the user comes before everything else", () => {
  const life = look(new Observer(), report([chat(toolCall("Bash", { command: "npm test" })), chat([], { id: "ses_1", waitingApproval: true })]));
  expect(life.state.workers.map(({ key, doing }) => [key, doing])).toEqual([["main", "run"], ["ses_1", "plea"]]);
  expect(lineOf(life)).toBe("等你确认");
});

test("the conversation on screen is ahead of the report, but not of a turn it has not heard of", () => {
  const reported = report([chat(toolCall("Bash", { command: "npm test" })), chat([], { id: "ses_1", title: "导出" })]);
  const steps = readSteps(toolCall("Read", { file_path: "/a/live.ts" }));
  const live = (turn: LiveChat["turn"], answered = ""): LiveChat => ({ chatId: "main", turn, answered });

  const ahead = look(new Observer(), reported, NOW, live({ id: "answer", startedAt: iso(NOW), steps }));
  expect(ahead.chats.map(({ id, title, subject }) => [id, title, subject])).toEqual([["main", "", "live.ts"], ["ses_1", "导出", ""]]);
  // The answer is already here in full, and the report still speaks of it.
  expect(look(new Observer(), reported, NOW, live(null, "answer")).chats.map(({ id }) => id)).toEqual(["ses_1"]);
  expect(look(new Observer(), reported, NOW, live(null, "an earlier one")).chats.map(({ id }) => id)).toEqual(["main", "ses_1"]);
});

test("a host that does not report steps only tells who works", () => {
  const life = look(new Observer(), { data: null, at: 0 });
  expect(life).toMatchObject({ vague: true, chats: [{ id: "main", doing: "think" }] });
  expect(lineOf(life)).toBe("工作中");
});

test("helpers are named with their tier and what they do, or how their task ended", () => {
  const life = look(new Observer(), report([], [
    task("one", "running", toolCall("Read", { file_path: "/a/one.ts" })), task("two", "queued"), task("three", "completed"), task("four", "timed_out"),
  ]));
  expect(life.helpers.map((helper) => [helper.name, helper.tier, lineText(helperLine(helper))])).toEqual([
    ["one", "低档", "查看 one.ts"], ["two", "低档", "排队中"], ["three", "低档", "已完成"], ["four", "低档", "失败"],
  ]);
  expect(lineOf(life)).toBe("帮手在忙");
});

test("a sentence is heard once, for as long as it takes to read", () => {
  const observer = new Observer();
  const first = [say("先看看。")];
  expect(look(observer, report([chat(first)])).chats[0].remark).toBe("先看看。");
  expect(look(observer, report([chat(first)]), NOW + 9_000).chats[0].remark).toBe("");
  // Somebody who opens the page later only hears it if nothing has happened since.
  expect(look(new Observer(), report([chat([...first, ...toolCall("Bash", { command: "ls" })])])).chats[0].remark).toBe("");
});

test("a room is only touched when something happens in it", () => {
  const observer = new Observer();
  const given = report([chat(toolCall("Bash", { command: "npm test" }))]);
  const first = look(observer, given);
  expect(keepSame(first, look(observer, given, NOW + 2_000))).toBe(first);
  expect(keepSame(first, look(observer, report([]), NOW + 4_000))).not.toBe(first);
});
