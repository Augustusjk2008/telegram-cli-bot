import { act, renderHook } from "@testing-library/react";
import { useMemo } from "react";
import { afterEach, expect, test, vi } from "vitest";
import { answeredAt, keepSame, Observer, type LiveChat, type Report } from "../house/activity";
import { tailOf } from "../house/StepList";
import { assignPlaces } from "../house/people";
import { here, setHostClock, useElapsed, useExpired, useSecond } from "../house/time";
import { useGuests, useResidents } from "../house/residents";
import { withoutFolder } from "../house/stage/text";
import { Patience, useActivity } from "../house/useActivity";
import { useHouseSession, type HouseSession } from "../house/useHouseSession";
import { clockOf, deedLine, foremost, helperLine, lineText, roomLine } from "../house/words";
import { readSteps } from "../chat/workSteps";
import { WebApiClientError, type ActivitySnapshot, type BotSummary, type ChatActivity, type ChatSyncEvent, type ChatTraceEvent, type TeamTaskActivity } from "../services/types";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { WebBotClient } from "../services/webBotClient";
import { toolCall } from "./traceEvents";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  setHostClock(0);
});

const NOW = Date.parse("2026-01-01T12:00:00Z");
const iso = (time: number) => new Date(time).toISOString();
const BOT = { alias: "web", cliType: "claude", activityStatus: "busy", lastAnswerTerminalAt: iso(NOW - 3_600_000) } as BotSummary;

const chat = (trace: ChatTraceEvent[], more: Partial<ChatActivity> = {}): ChatActivity => ({
  id: "main", title: "", turnId: "turn", answerId: "answer", startedAt: iso(NOW - 60_000), trace, waitingApproval: false, ...more,
});
const task = (taskId: string, status: string, trace: ChatTraceEvent[] = []): TeamTaskActivity => ({
  taskId, name: taskId, chatId: "main", status, modelTier: "low", cliType: "codex", startedAt: iso(NOW), trace,
});
const report = (chats: ChatActivity[], tasks: TeamTaskActivity[] = []): Report => ({ data: { now: iso(NOW), items: [{ alias: "web", chats, tasks }] }, at: NOW });
const say = (text: string, id: string = `say-${text}`): ChatTraceEvent => ({ id, kind: "commentary", rawType: "assistant", summary: text });
const look = (observer: Observer, given: Report, now = NOW, live?: LiveChat, bot = BOT) => observer.room(bot, given, { now, unread: false, live });
const lineOf = (life: ReturnType<typeof look>) => lineText(roomLine({ bot: BOT, busy: true, unread: false, life }));
const timed = <T extends ChatTraceEvent>(event: T, createdAt: string): T => ({ ...event, createdAt });

test("a step that was over before anybody looked is not acted out again", () => {
  const [call, answer] = toolCall("Bash", { command: "npm test" }, { text: "ok" });
  const done = report([chat([timed(call, iso(NOW - 60_000)), timed(answer, iso(NOW - 55_000))])]);
  const fresh = look(new Observer(), done).chats[0];
  expect(fresh).toMatchObject({ doing: "think", running: false, step: `after ${readSteps([call])[0].id}` });
  // What is still in the window is shown, but not acted out.
  expect(fresh.before).toMatchObject({ doing: "run", subject: "npm test" });
  expect(fresh.text.lines.length).toBeGreaterThan(0);

  // Whoever saw it running sees its outcome for a moment before it is forgotten.
  const observer = new Observer();
  expect(look(observer, report([chat([call])])).chats[0]).toMatchObject({ doing: "run", running: true });
  const failed = report([chat([call, answer])]);
  expect(look(observer, failed, NOW + 2_000).chats[0]).toMatchObject({ doing: "run", running: false, failed: false });
  expect(look(observer, failed, NOW + 4_000).chats[0].doing).toBe("run");
  expect(look(observer, failed, NOW + 4_700).chats[0].doing).toBe("think");
});

test("times, lines and numbers appear only if they are known", () => {
  const trace: ChatTraceEvent[] = [];
  for (let i = 0; i < 18; i += 1) {
    const [call, answer] = toolCall("Read", { file_path: `/a/f${i}.ts` }, { text: "x" });
    const at = NOW - (18 - i) * 10_000;
    trace.push(timed(call, iso(at)), timed(answer, iso(at + 2_000)));
    if (i === 8) trace.push(say("中间一句"));
  }
  const [call] = toolCall("Read", { file_path: "/a/missing.ts" });
  const [edit, answer] = toolCall("Edit", { file_path: "/a/x.ts", old_string: "a", new_string: "b" }, { text: "ok" });
  const longEdit = { ...edit, payloadChars: 9_000 };
  const observer = new Observer();
  const life = look(observer, report([
    chat([...trace], { contextUsage: { contextLeftPercent: 70, usedDisplay: "7k", windowDisplay: "10k", model: "m" } }),
    chat([call, longEdit, answer], { id: "ses_1" }),
  ]));
  const [main, other] = life.chats;

  // The last sixteen steps without sentences, oldest first, with the host's times.
  expect(main.steps).toHaveLength(16);
  expect(main.steps.every((step) => step.kind !== "say")).toBe(true);
  expect(main.steps[0]).toMatchObject({ subject: "f2.ts", kind: "read", at: NOW - 160_000, took: 2 });
  expect(main.steps[15]).toMatchObject({ subject: "f17.ts", kind: "read", at: NOW - 10_000, took: 2 });
  // A step without host times knows neither when it began nor how long it took.
  expect(other.steps[0]).toMatchObject({ subject: "missing.ts", at: 0, took: 0 });
  // A shortened edit is no basis for a line count.
  expect(look(new Observer(), report([chat([longEdit, answer])])).chats[0].before).toMatchObject({ subject: "x.ts", lines: null });

  // Context is known, or it is unknown; never invented.
  expect(main.usage).toEqual({ percent: 30, used: "7k", window: "10k", model: "m" });
  expect(other.usage).toBeUndefined();
  // A report without it does not make it unknown, but the next turn may belong to a new conversation.
  expect(look(observer, report([chat([], { contextUsage: undefined })])).chats[0].usage).toEqual({ percent: 30, used: "7k", window: "10k", model: "m" });
  expect(look(observer, report([chat([], { answerId: "answer-2" })])).chats[0].usage).toBeUndefined();

  // Changed lines stand under an edit only when there are some.
  const change = { doing: "edit" as const, failed: false, subject: "x.ts" };
  expect(deedLine({ ...change, lines: null })).not.toHaveProperty("lines");
  expect(deedLine({ ...change, lines: { added: 0, removed: 0 } })).not.toHaveProperty("lines");
  expect(deedLine({ ...change, lines: { added: 2, removed: 1 } })).toMatchObject({ verb: "修改", lines: { added: 2, removed: 1 } });
  // One that has failed has changed nothing, and its verb says so.
  const failed = deedLine({ ...change, failed: true, lines: { added: 2, removed: 1 } });
  expect(failed.verb).toBe("修改失败");
  expect(failed).not.toHaveProperty("lines");
});

test("waiting for approval shows only the call that waits, before everything else", () => {
  const previous = toolCall("Read", { file_path: "/a/a.ts" }, { text: "secret line" });
  const [call] = toolCall("Bash", { command: "rm -rf build && make clean" });
  const waiting = look(new Observer(), report([chat([...previous, call], { waitingApproval: true })])).chats[0];
  expect(waiting).toMatchObject({
    doing: "plea", step: "plea", before: null, running: true, subject: "rm -rf build && make clean", headline: "rm -rf build && make clean", path: "",
  });
  expect(waiting.text).toEqual({ path: "", lines: [{ kind: "command", text: "rm -rf build && make clean" }], more: false });
  // Beside the word that somebody is waited for stands since when, as in her window, and not how long the turn has been going on.
  expect(clockOf(waiting)).toBe(waiting.began);
  expect(clockOf({ ...waiting, since: 1 })).toBe(waiting.began);
  expect(clockOf({ ...waiting, doing: "run", since: 1 })).toBe(1);

  // A chat that waits without a call reports no command at all, not the step before it.
  const blank = look(new Observer(), report([chat(previous, { waitingApproval: true })])).chats[0];
  expect(blank).toMatchObject({ doing: "plea", step: "plea", before: null, subject: "", headline: "", path: "", lines: null, text: { path: "", lines: [], more: false } });
  expect(clockOf({ ...blank, since: 1 })).toBe(0);

  // And it stands before the work of another chat.
  const life = look(new Observer(), report([chat(toolCall("Bash", { command: "npm test" })), chat([], { id: "ses_1", waitingApproval: true })]));
  expect(lineOf(life)).toBe("等你确认");
  const asked = look(new Observer(), report([chat([...previous, call], { waitingApproval: true })]));
  expect(lineOf(asked)).toBe("等你确认 rm -rf build && make clean");
});

test("chats and helpers keep their own steps and sentences, and a sentence ends with its turn", () => {
  const observer = new Observer();
  const [callA] = toolCall("Bash", { command: "npm test" });
  const [callB] = toolCall("Read", { file_path: "/a/b.ts" });
  const traceA = [{ ...say("甲说。"), id: "a-say" }, callA];
  const traceB = [{ ...say("乙说。"), id: "b-say" }, callB];
  const given = report([chat(traceA), chat(traceB, { id: "ses_1" })], [task("one", "running", toolCall("Grep", { pattern: "needle" }))]);
  const life = look(observer, given);
  const [first, second] = life.chats;
  expect([first.said, first.subject, first.steps.map(({ subject }) => subject)]).toEqual(["甲说。", "npm test", ["npm test"]]);
  expect([second.said, second.subject, second.steps.map(({ subject }) => subject)]).toEqual(["乙说。", "b.ts", ["b.ts"]]);
  expect(life.helpers[0]).toMatchObject({ key: "one", subject: '"needle"' });

  // The report only holds the latest events; the sentence is remembered for the turn.
  const shrunk = report([chat([callA]), chat([], { id: "ses_1" })], []);
  expect(look(observer, shrunk, NOW + 2_000).chats.map(({ said }) => said)).toEqual(["甲说。", "乙说。"]);

  // The next turn starts without it, and without the steps of the last one.
  const next = report([chat([], { id: "ses_1", answerId: "answer-2", turnId: "turn-2" })]);
  const fresh = look(observer, next, NOW + 4_000);
  expect(fresh.chats).toHaveLength(1);
  expect(fresh.chats[0]).toMatchObject({ said: "", steps: [] });
});

test("the conversation on screen is ahead of the report, on the browser's clock", () => {
  const reported = report([chat(toolCall("Bash", { command: "npm test" })), chat([], { id: "ses_1", title: "导出" })]);
  const steps = readSteps(toolCall("Read", { file_path: "/a/live.ts" }));
  const live = (turn: LiveChat["turn"], answered = ""): LiveChat => ({ chatId: "main", turn, answered });
  const turn = (startedAt = iso(NOW)): LiveChat["turn"] => ({ id: "answer", startedAt, asked: "修一下", steps });

  const ahead = look(new Observer(), reported, NOW, live(turn()));
  expect(ahead.chats.map(({ id, title, subject }) => [id, title, subject])).toEqual([["main", "", "live.ts"], ["ses_1", "导出", ""]]);
  expect(ahead.chats[0].asked).toBe("修一下");
  // The answer is already here in full, and the report still speaks of it.
  expect(look(new Observer(), reported, NOW, live(null, "answer")).chats.map(({ id }) => id)).toEqual(["ses_1"]);
  expect(look(new Observer(), reported, NOW, live(null, "an earlier one")).chats.map(({ id }) => id)).toEqual(["main", "ses_1"]);

  // Opening a chat in the middle of a turn neither repeats a sentence nor starts a step again.
  const observer = new Observer();
  const [call] = toolCall("Bash", { command: "npm test" });
  const running = timed(call, iso(NOW - 20_000));
  const reportedTurn = report([chat([{ ...say("先看看。"), id: "trace_1" }, running])]);
  const [before] = look(observer, reportedTurn).chats;
  const open = readSteps([{ ...say("先看看。"), id: undefined } as ChatTraceEvent, running]);
  const [after] = look(observer, reportedTurn, NOW + 5_000, live({ id: "answer", startedAt: iso(NOW - 60_000), asked: "", steps: open })).chats;
  expect(before).toMatchObject({ said: "先看看。", began: NOW - 20_000 });
  expect(after).toMatchObject({ said: "先看看。", began: NOW - 20_000, step: before.step, turn: before.turn });

  // The host clock is one hour ahead of the browser: both chats are told on the browser's clock.
  const skew = 3_600_000;
  const hostNow = NOW + skew;
  const skewed: Report = {
    data: { now: iso(hostNow), items: [{ alias: "web", chats: [chat([], { startedAt: iso(hostNow - 60_000) })], tasks: [] }] },
    at: NOW,
  };
  expect(look(new Observer(), skewed, NOW).chats[0].since).toBe(NOW - 60_000);
  expect(look(new Observer(), skewed, NOW, live(turn(iso(hostNow - 60_000)))).chats[0].since).toBe(NOW - 60_000);
});

test("a running command is as old as the host says, whatever the clock of the browser", () => {
  const [call] = toolCall("Bash", { command: "npm test" });
  const given = report([chat([timed(call, iso(NOW - 200_000))])]);
  const ahead = 3_600_000;
  const [seen] = look(new Observer(), { ...given, at: NOW + ahead }, NOW + ahead + 1_000).chats;
  expect(seen).toMatchObject({ doing: "run", subject: "npm test", began: NOW + ahead - 200_000, since: NOW + ahead - 60_000 });

  // A command that has begun before the next report is as old as its host time, not as the report.
  const observer = new Observer();
  look(observer, report([chat([])]), NOW);
  const running = timed(toolCall("Bash", { command: "npm test" })[0], iso(NOW - 120_000));
  expect(look(observer, report([chat([running])]), NOW + 1_000).chats[0].began).toBe(NOW - 120_000);

  // Nothing has begun in the future, and a step that begins to run again has a time as well.
  const future = timed(toolCall("Bash", { command: "npm test" })[0], iso(NOW + 100_000));
  expect(look(new Observer(), report([chat([future])])).chats[0].began).toBe(NOW);
  const flaky = new Observer();
  const [first, answer] = toolCall("Bash", { command: "npm test" }, { text: "ok" });
  look(flaky, report([chat([first, answer])]), NOW);
  expect(look(flaky, report([chat([first])]), NOW + 1_000).chats[0].began).toBe(NOW + 1_000);
});

test("words tell who works when the host tells little, and what helpers do", () => {
  const vague = look(new Observer(), { data: null, at: 0 });
  expect(vague).toMatchObject({ vague: true, chats: [{ id: "main", doing: "think" }] });
  expect(lineOf(vague)).toBe("工作中");

  const life = look(new Observer(), report([], [
    task("one", "running", toolCall("Read", { file_path: "/a/one.ts" })), task("two", "queued"), task("three", "completed"), task("four", "timed_out"),
  ]));
  expect(life.helpers.map((helper) => [helper.name, helper.tier, lineText(helperLine(helper))])).toEqual([
    ["one", "低档", "查看 one.ts"], ["two", "低档", "排队"], ["three", "低档", "完成"], ["four", "低档", "失败"],
  ]);
  expect(lineOf(life)).toBe("帮手在忙");
});

test("an account that may not see steps is told that somebody works, and never that they think", () => {
  const given = report([chat([]), chat([], { id: "ses_1", title: "导出", waitingApproval: true })], [task("one", "running"), task("two", "failed")]);
  for (const [bot, blind] of [[BOT, true], [{ ...BOT, canOperate: false }, false]] as const) {
    const life = new Observer().room(bot, given, { now: NOW, unread: false, blind });
    expect(life.vague).toBe(true);
    expect([...life.chats.map((item) => deedLine(item, life.vague)), ...life.helpers.map((item) => helperLine(item, life.vague))].map(lineText)).toEqual(["工作中", "等你确认", "工作中", "失败"]);
    expect(lineText(roomLine({ bot, busy: true, unread: false, life: { ...life, chats: life.chats.slice(0, 1) } }))).toBe("工作中");
  }
});

test("whoever waits for an answer comes before everybody but the first, where nobody is left out", () => {
  const working = toolCall("Bash", { command: "npm test" });
  const life = look(new Observer(), report([
    chat(working), chat(working, { id: "ses_1" }), chat(toolCall("Bash", { command: "rm -rf build" }), { id: "ses_2", waitingApproval: true }), chat(working, { id: "ses_3" }),
  ]));
  expect(life.chats.map(({ id }) => id)).toEqual(["main", "ses_2", "ses_1", "ses_3"]);
  expect(foremost(life)?.id).toBe("ses_2");
  expect(lineOf(life)).toBe("等你确认 rm -rf build");
});

test("how long a command took that goes on in the background is told nowhere", () => {
  const run = (id: string, text: string, from: number) => [
    { id: `${id}a`, kind: "tool_call", rawType: "function_call", toolName: "exec_command", callId: id, summary: id, payload: { arguments: { cmd: id } }, createdAt: iso(NOW + from) },
    { id: `${id}b`, kind: "tool_result", rawType: "function_call_output", toolName: "exec_command", callId: id, summary: text, payload: { output: text }, createdAt: iso(NOW + from + 2_000) },
  ] as ChatTraceEvent[];
  const over = "Chunk ID: a\nWall time: 2.0 seconds\nProcess exited with code 0\nOutput:\nok";
  const { chats: [{ steps, earlier }] } = look(new Observer(), report([chat([...run("watch", "Chunk ID: a\nWall time: 2.0 seconds\nProcess running with session ID 7\nOutput:\nok", 0), ...["a", "b", "c", "d"].flatMap((id, i) => run(id, over, 3_000 * (i + 1)))])]));
  expect(steps.map(({ running, took }) => [running, took])).toEqual([[false, 0], [false, 2], [false, 2], [false, 2], [false, 2]]);
  expect(earlier.map(({ took }) => took)).toEqual([0, 2, 2, 2]);
});

test("a call that never got an answer runs no longer once three steps after it are over", () => {
  const read = (name: string, answered = true) => toolCall("Read", { file_path: `/a/${name}` }, answered ? { text: "x" } : undefined).map((event) => timed(event, iso(NOW - 60_000)));
  const lost = read("lost.ts", false);
  const see = (...trace: ChatTraceEvent[]) => look(new Observer(), report([chat(trace)])).chats[0];
  const runs = (life: ReturnType<typeof see>) => life.steps.filter(({ running }) => running).map(({ subject }) => subject);
  const soon = see(...lost, ...read("a.ts"), ...read("b.ts"));
  expect([soon.doing, runs(soon)]).toEqual(["read", ["lost.ts"]]);
  // The list of the last steps says the same as the words over her.
  const later = see(...lost, ...read("a.ts"), ...read("b.ts"), ...read("c.ts"));
  expect([later.doing, runs(later)]).toEqual(["think", []]);
  // Calls that are asked for at the same time do not end each other.
  const together = ["a.ts", "b.ts", "c.ts", "d.ts", "e.ts"];
  expect(runs(see(...together.flatMap((name) => read(name, false))))).toEqual(together);
});

test("of a long path only what does not fit is left out, and never its last part", () => {
  const path = "/srv/shop/src/cart/total.ts";
  expect(tailOf(path, 27)).toBe(path);
  expect(tailOf(path, 26)).toBe("…/shop/src/cart/total.ts");
  expect(tailOf(path, 15)).toBe("…/cart/total.ts");
  for (const letters of [14, 8, 0, -9]) expect(tailOf(path, letters)).toBe("…/total.ts");
  expect(tailOf("/srv/shop/src/", 6)).toBe("…/src/");
  for (const other of ["total.test.ts", "/total.test.ts", "src/", "cat src/cart/total.ts"]) expect(tailOf(other, 4)).toBe(other);
});

test("a step is named by its file or its command, and a folder it starts in is left out", () => {
  for (const command of ["cd /a/b && npm test", "cd \"/a b\" ; npm test", "cd /a\ncd b && npm test"]) expect(withoutFolder(command)).toBe("npm test");
  for (const command of ["cd /a/b", "cd /a && ", "make && cd /a && make"]) expect(withoutFolder(command)).toBe(command);
  const seen = (tool: string, input: Record<string, unknown>) => {
    const [{ doing, subject, path }] = look(new Observer(), report([chat(toolCall(tool, input))])).chats;
    return [doing, subject, path];
  };
  expect(seen("Bash", { command: "cd /a && mkdir -p out && npm test" })).toEqual(["run", "mkdir -p out && npm test", ""]);
  expect(seen("Bash", { command: "cd /a && git status --short" })).toEqual(["read", "git status --short", ""]);
  // Work with others has words of its own, or those of the CLI.
  expect(seen("mcp__tcb-cluster__new_agent_session", { agent_id: "tester" })).toEqual(["team", "给帮手开新会话", ""]);
  expect(seen("Agent", { description: "Check the cart tests", prompt: "Run them." })).toEqual(["team", "Check the cart tests", ""]);
  // The folder may stand in a line of its own.
  expect(seen("Bash", { command: "cd /a\nmkdir -p out\nnpm test" })).toEqual(["run", "mkdir -p out npm test", ""]);
  expect(seen("Bash", { command: "\ncd /a\ngrep -rn useActivity src" })).toEqual(["read", "grep -rn useActivity src", ""]);
  expect(seen("Bash", { command: "cd /a" })[1]).toBe("cd /a");
  // So may the names that are given to paths, and the settings of the shell. What belongs to the command itself stays.
  for (const first of ["S=/tmp/a; ", "S=/tmp/a\nT=\"$S/b c\" U='x;y' && ", "set -euo pipefail; umask 077\n", "export A=$B/c:$PATH; source .venv/bin/activate && ", "cd /a && S=${T}/x; cd $S\n"]) {
    expect(seen("Bash", { command: `${first}npm test -- $S/x` })).toEqual(["run", "npm test -- $S/x", ""]);
  }
  for (const command of ["CI=1 npm test", "S=$(mktemp -d) && npm test", "S=`pwd`; npm test", "S=/tmp/a", "export A=1", "set -e"]) expect(seen("Bash", { command })[1]).toBe(command);
  expect(seen("Bash", { command: "set -e\nmake\nmake test" })[1]).toBe("make make test");
  expect(seen("Bash", { command: "cd \"/a;b\"/c && \\\nmake" })[1]).toBe("make");
  // Who uses such a name says what it stands for, if that is a file, a program or a few plain words.
  for (const [command, told] of [
    ["F=src/a.txt; gzip -k $F", "gzip -k src/a.txt"],
    ["cd /a && F=\"$T/a/very/long/path/to/a.txt\" G='a b'\nmake \"${F}\" \"it's $G\" '$F' \\$F $$F $FF $F/x", "make \"…/a.txt\" \"it's a b\" '$F' \\$F $$F $FF $F/x"],
    ["I=-I/usr/include/very/long/path; make $I", "make -I/usr/include/very/long/path"],
    ["M=\"fix: read/write race of two hosts\"; git commit -m \"$M\"", "git commit -m \"fix: read/write race of two hosts\""],
  ]) expect(seen("Bash", { command })[1]).toBe(told);
  // Everything else stays as it was typed: what only the shell can say, what would read like a part of the command, and what changes on the way.
  for (const [first, own] of [
    ["M=\"fix: \\\"cart; tax\\\" order\"", "git commit -m \"$M\""],
    ["D=/tmp/a\\;b E='a|b'", "make $D $E"],
    ["D=\"${F%/*}\" E=${OUT:-${HOME}/$X/out} G=$1", "make $D $E $G"],
    ["SECONDS=0", "make; echo \"$SECONDS s\""],
    ["D=/a/very/long/path/of/files/*", "rm -r $D"],
    ["i=a", "while [ $i != aaa ]; do i=a$i; done"],
    ["F=a.txt; source .env", "make $F"],
    ["F=a.txt", "[ -f .env ] && . ./.env; make $F"],
    ["F=a.txt", "make \"$(awk '{print $F}' x)\""],
    ["API_TOKEN=abc123", "make $API_TOKEN"],
    ["cd \"/a b=c\"", "make $b"],
  ]) expect(seen("Bash", { command: `${first}; ${own}` })[1]).toBe(own);
  expect(seen("Bash", { command: "cd /a && cat src/a.ts" })).toEqual(["read", "a.ts", "src/a.ts"]);
  // A search is told by what it looks for and where, and is no reading of the folder or the file it looks in.
  expect(seen("Grep", { pattern: "useActivity" })).toEqual(["read", '"useActivity"', ""]);
  expect(seen("Grep", { pattern: "useActivity", path: "/a/src" })).toEqual(["read", '"useActivity" src', ""]);
  expect(seen("Grep", { pattern: "useActivity", path: "/a/src/a.ts" })).toEqual(["read", '"useActivity" a.ts', ""]);
  // The same through a shell. There a file that is read may be searched on the way out.
  expect(seen("Bash", { command: "grep -rn useActivity src" })).toEqual(["read", "grep -rn useActivity src", ""]);
  expect(seen("Bash", { command: "cd /a && grep -n useActivity src/a.ts" })).toEqual(["read", "grep -n useActivity src/a.ts", ""]);
  expect(seen("Bash", { command: "S=/srv/shop; rg -n useActivity $S" })).toEqual(["read", "rg -n useActivity /srv/shop", ""]);
  expect(seen("Bash", { command: "rg 'use A' src/a.ts src/b.ts | head -3" })).toEqual(["read", "rg 'use A' src/a.ts src/b.ts | head -3", ""]);
  expect(seen("Bash", { command: "cat src/a.ts | grep useActivity" })).toEqual(["read", "a.ts", "src/a.ts"]);
  // Other CLIs have other words for it, and put them one level deeper.
  expect(seen("codebase_search", { input: { query: "useActivity", path: "/a/src" } })).toEqual(["read", '"useActivity" src', ""]);
  expect(seen("Read", { file_path: "/a/src/a.ts" })).toEqual(["read", "a.ts", "/a/src/a.ts"]);
  // A patch of several files is no change of the first one.
  const patch = "*** Begin Patch\n*** Update File: src/a.ts\n@@\n-a\n+b\n*** Update File: src/b.ts\n@@\n+c\n*** End Patch";
  expect(seen("apply_patch", { input: patch })).toEqual(["edit", "a.ts 等 2 个文件", ""]);
});

test("a room is only touched when something happens in it", () => {
  const observer = new Observer();
  const given = report([chat(toolCall("Bash", { command: "npm test" }))]);
  const first = look(observer, given);
  expect(keepSame(first, look(observer, given, NOW + 2_000))).toBe(first);
  expect(keepSame(first, look(observer, report([]), NOW + 4_000))).not.toBe(first);
});

test("a turn ends well, badly, or without a word if it was stopped", () => {
  const before = iso(NOW - 3_600_000);
  const after = iso(NOW + 5_000);
  const ends = { ok: [after, after], bad: [before, after], "": [before, before] };
  for (const [ended, [lastAnswerCompletedAt, lastAnswerTerminalAt]] of Object.entries(ends)) {
    const observer = new Observer();
    const busy = { ...BOT, lastAnswerCompletedAt: before, lastAnswerTerminalAt: before } as BotSummary;
    expect(look(observer, report([chat([])]), NOW, undefined, busy).ended).toBe("");
    expect(look(observer, report([]), NOW + 6_000, undefined, { ...busy, lastAnswerCompletedAt, lastAnswerTerminalAt }).ended).toBe(ended);
  }
});

test.each([0, 3_600_000, -3_600_000])("how a chat has ended says nothing about another one that is stopped after it, on a host whose clock is %i ms ahead", (ahead) => {
  const host = (seconds: number) => iso(NOW + ahead + seconds * 1000);
  const before = host(-3_600);
  const bot = { ...BOT, lastAnswerCompletedAt: before, lastAnswerTerminalAt: before } as BotSummary;
  const later = (seconds: number, chats: ChatActivity[]): Report => ({ data: { now: host(seconds), items: [{ alias: "web", chats, tasks: [] }] }, at: NOW + seconds * 1000 });
  const see = (observer: Observer, seconds: number, chats: ChatActivity[], own = bot) => look(observer, later(seconds, chats), NOW + seconds * 1000, undefined, own).ended;
  const [one, two] = [chat([]), chat([], { id: "ses_1", answerId: "answer-2" })];
  const failed = { ...bot, lastAnswerTerminalAt: host(5) } as BotSummary;

  const observer = new Observer();
  see(observer, 0, [one, two]);
  // The list of agents may bring the time of the answer before or after the next report.
  expect(see(observer, 6, [two])).toBe("");
  expect(see(observer, 8, [two], failed)).toBe("");
  expect(see(observer, 10, [], failed)).toBe("");

  const other = new Observer();
  see(other, 0, [one, two]);
  see(other, 6, [two], failed);
  const well = (seconds: number) => ({ ...bot, lastAnswerCompletedAt: host(seconds), lastAnswerTerminalAt: host(seconds) } as BotSummary);
  expect(see(other, 10, [], well(9))).toBe("ok");

  // Both within one report: nobody knows whose answer it is. The next turn is told again.
  const both = new Observer();
  see(both, 0, [one, two]);
  expect(see(both, 2, [], well(1))).toBe("");
  see(both, 10, [one], well(1));
  expect(see(both, 20, [], well(15))).toBe("ok");

  // The list may know the end before the first report that names the turn has arrived, also if that is the first one of all.
  for (const opened of [false, true]) {
    const early = new Observer();
    if (!opened) see(early, 0, []);
    see(early, 1, [one], well(2));
    expect(see(early, 4, [], well(2)), `${opened}`).toBe("ok");
  }
  expect(see(new Observer(), 1, [], well(2))).toBe("");
  // Without a report nobody knows what time it is at the host, so the answer it brings may be an old one.
  const blind = new Observer();
  const turn = { id: "answer", startedAt: "", asked: "", steps: [] };
  const alone = (live: LiveChat) => look(blind, { data: null, at: NOW }, NOW, live, { ...well(-5), activityStatus: undefined }).ended;
  alone({ chatId: "main", turn, answered: "" });
  expect(alone({ chatId: "main", turn: null, answered: "answer" })).toBe("");

  // The list brings the end of a turn when the next one has begun, and that one is stopped.
  const late = new Observer();
  see(late, 0, [one]);
  see(late, 2, []);
  see(late, 4, [chat([], { answerId: "answer-3" })]);
  expect(see(late, 6, [], well(1))).toBe("");
});

test("what stands in the window is not repeated above it, and finished helpers come last", () => {
  const rows = "export function total() {\n  return 1;\n}";
  const trace = [
    ...toolCall("Read", { file_path: "/a/total.ts" }, { text: rows }),
    ...toolCall("Edit", { file_path: "/a/total.ts", old_string: "export function total() {\n  return 1;", new_string: "export function total() {\n  return 2;" }, { text: "ok" }),
  ];
  const [life] = look(new Observer(), report([chat(trace)])).chats;
  const own = life.text.lines.map(({ text }) => text.trim());
  expect(own).toContain("export function total() {");
  expect(life.earlier).toHaveLength(1);
  expect(life.earlier[0]).toMatchObject({ doing: "read", subject: "total.ts" });
  for (const { text } of life.earlier[0].text) expect(own).not.toContain(text.trim());

  const { helpers } = look(new Observer(), report([], [task("a", "completed"), task("b", "running"), task("c", "failed"), task("d", "queued")]));
  expect(helpers.map(({ name }) => name)).toEqual(["b", "d", "a", "c"]);
});

/** A page that asks a host: `answers` is what it does with every question about the work. */
function askHost(bots = [BOT]) {
  vi.useFakeTimers({ now: NOW });
  const hanging: ((data: ActivitySnapshot) => void)[] = [];
  const world = { answers: "all" as "all" | "none" | "hangs" | "refuses", takes: 0, ahead: 3_600_000, hanging, host: new Patience(), pass: (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); }) };
  const getActivity = vi.fn(async (): Promise<ActivitySnapshot> => {
    if (world.answers === "none") throw new Error("Failed to fetch");
    if (world.answers === "hangs") return new Promise((answer) => hanging.push(answer));
    if (world.answers === "refuses") throw new WebApiClientError("请先登录", { status: 401 });
    // Its clock is an hour ahead.
    const now = iso(Date.now() + world.ahead);
    if (world.takes) await new Promise((done) => setTimeout(done, world.takes));
    return { now, items: [] };
  });
  const client = { getActivity } as unknown as WebBotClient;
  const { result } = renderHook(() => ({ ...useActivity(client, bots, world.host), running: useElapsed(NOW) }));
  return { ...world, world, getActivity, result };
}
const show = (visibilityState: "visible" | "hidden") => act(async () => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(visibilityState);
  document.dispatchEvent(new Event("visibilitychange"));
});

test.each(["none", "hangs"] as const)("a host that has been asked in vain for 20 seconds is silent since its last answer, and the clocks stand still where they are until it answers again (%s)", async (answers) => {
  const { world, pass, result, hanging } = askHost();
  await pass(4_100);
  expect(answeredAt(BOT)).toBe(NOW - 2 * 3_600_000);
  world.answers = answers;
  await pass(20_000);
  expect(result.current).toMatchObject({ silent: 0, running: "0:24" });
  await pass(5_000);
  expect(result.current).toMatchObject({ silent: NOW + 4_000, running: "0:26" });
  // However long that takes, only a few questions wait at the same time, and an answer that comes late is one.
  await pass(300_000);
  expect(result.current).toMatchObject({ silent: NOW + 4_000, running: "0:26" });
  expect(hanging).toHaveLength(answers === "hangs" ? 3 : 0);
  world.answers = "all";
  for (const answer of hanging) answer({ now: iso(Date.now()), items: [] });
  await pass(5_000);
  expect(result.current).toMatchObject({ silent: 0, running: "5:34" });
});

test("a host that is asked again after a pause has 20 seconds of its own", async () => {
  const { world, pass, result } = askHost();
  await pass(4_100);
  world.answers = "none";
  await pass(10_000);
  await show("hidden");
  await pass(600_000);
  await show("visible");
  await pass(19_000);
  expect(result.current.silent).toBe(0);
  await pass(2_000);
  expect(result.current.silent).toBe(NOW + 4_000);
});

test("where only the list of agents is answered, the host is not silent, but nobody knows any more what is being done", async () => {
  const { world, pass, result, host } = askHost();
  await pass(4_100);
  expect(result.current.report.data).not.toBeNull();
  world.answers = "none";
  const list = () => act(() => host.ask(async () => []));
  const onlyList = async () => {
    for (let i = 0; i < 4; i += 1) {
      await pass(12_000);
      await list();
    }
  };
  await onlyList();
  expect(result.current).toMatchObject({ silent: 0, running: "0:52", report: { data: null } });

  // If the list has only come a little later than the last report, the page keeps what it knows.
  world.answers = "all";
  await pass(6_000);
  world.answers = "none";
  await pass(14_000);
  await list();
  await pass(60_000);
  expect(result.current.silent).toBeGreaterThan(0);
  expect(result.current.report.data).not.toBeNull();
  await list();
  expect(result.current).toMatchObject({ silent: 0, report: { data: expect.anything() } });
  await onlyList();
  expect(result.current).toMatchObject({ silent: 0, report: { data: null } });
});

test("a slow answer does not put the clocks back, but a host whose clock is set anew is followed", async () => {
  const { world, pass } = askHost();
  await pass(2_100);
  const offset = () => here(iso(0));
  expect(offset()).toBe(-3_600_000);
  for (const takes of [1_500, 0, 3_000]) {
    world.takes = takes;
    await pass(6_000);
    expect(offset()).toBe(-3_600_000);
  }
  world.takes = 0;
  world.ahead = -7_200_000;
  await pass(6_000);
  expect(offset()).toBe(7_200_000);
});

test("a host that asks for somebody to sign in is not silent: nothing goes on, nothing is lost, and it ends by itself", async () => {
  const { world, pass, result } = askHost();
  const { result: expired } = renderHook(() => useExpired());
  await pass(4_100);
  const { data } = result.current.report;
  world.answers = "refuses";
  await pass(100_000);
  expect(result.current).toMatchObject({ silent: 0, running: "0:06", report: { data } });
  expect(expired.current).toBe(true);
  world.answers = "all";
  await pass(6_000);
  expect(result.current).toMatchObject({ silent: 0, running: "1:50" });
  expect(expired.current).toBe(false);
});

test("while nobody works the list of agents tells whether the host still answers, and one report what time it is there", async () => {
  const { pass, result, host, getActivity } = askHost([{ ...BOT, activityStatus: undefined } as BotSummary]);
  await pass(100);
  expect(answeredAt(BOT)).toBe(NOW - 2 * 3_600_000);
  const list = (answers: boolean) => act(() => host.ask(async () => { if (!answers) throw new Error("Failed to fetch"); }).catch(() => undefined));
  await list(false);
  await pass(15_000);
  await list(false);
  await pass(4_000);
  expect(result.current.silent).toBe(0);
  await pass(2_000);
  expect(result.current.silent).toBe(NOW);
  // The same list as before is an answer, too.
  await list(true);
  expect(result.current.silent).toBe(0);
  expect(getActivity).toHaveBeenCalledTimes(1);
});

test("an agent that has got another name keeps its place, and one that is gone keeps it for others", () => {
  localStorage.clear();
  const places = (aliases: string[], before?: string[]) => Object.fromEntries(assignPlaces(aliases, before));
  expect(places(["main", "web", "api"])).toEqual({ main: 0, web: 1, api: 2 });
  expect(places(["main", "shop", "api"], ["main", "web", "api"])).toEqual({ main: 0, shop: 1, api: 2 });
  // Not within the same visit: these are other agents.
  expect(places(["main", "docs"])).toEqual({ main: 0, docs: 3 });
  expect(places(["main", "shop", "api", "docs"])).toEqual({ main: 0, shop: 1, api: 2, docs: 3 });
  localStorage.clear();
  // The page knows which name was there before.
  const client = { getActivity: () => new Promise(() => {}) } as unknown as WebBotClient;
  const house = { host: new Patience(), unread: [], session: { capabilities: [] }, catchUp: async () => {} };
  const { result, rerender } = renderHook(({ aliases }) => {
    const bots = useMemo(() => aliases.map((alias) => ({ ...BOT, alias })), [aliases]);
    return useResidents({ ...house, bots } as unknown as HouseSession, client).residents.map(({ bot, place }) => [bot.alias, place]);
  }, { initialProps: { aliases: ["main", "web", "api"] } });
  rerender({ aliases: ["main", "api", "shop"] });
  expect(result.current).toEqual([["main", 0], ["shop", 1], ["api", 2]]);
  localStorage.clear();
});

test("everything that counts seconds has the same one, whenever it is written", () => {
  vi.useFakeTimers({ now: NOW + 5_900 });
  expect(renderHook(() => useSecond(true)).result.current).toBe(NOW + 5_000);
});

test("how a turn has ended is asked for as soon as it has left the report, and once if the socket asks for it as well", async () => {
  vi.useFakeTimers({ now: NOW });
  const world = { busy: false, answered: iso(NOW - 3_600_000), hint: () => {}, tells: false };
  const client = new MockWebBotClient();
  const listBots = vi.fn(async () => [{
    ...BOT, activityStatus: world.busy ? "busy" : undefined, busyChatSessions: world.busy ? [{ id: "main", title: "" }] : [], lastAnswerCompletedAt: world.answered, lastAnswerTerminalAt: world.answered,
  } as BotSummary]);
  Object.assign(client, {
    listBots, restoreSession: () => client.login({ username: "ada", password: "" }),
    getActivity: async () => {
      if (world.tells) world.hint();
      world.tells = false;
      return { now: iso(Date.now()), items: world.busy ? [{ alias: "web", chats: [chat([])], tasks: [] }] : [] };
    },
    subscribeChatSync: (listener: (event: ChatSyncEvent) => void) => { world.hint = () => listener({ type: "change", botAlias: "web", agentId: "main", reason: "turn_finished" }); return () => {}; },
  });
  const create = () => client;
  const { result } = renderHook(() => { const house = useHouseSession(create); return useGuests(useResidents(house, client).residents).get("web"); });
  // In small steps: what has come in one of them is only written at its end.
  const pass = async (ms: number) => { for (let left = ms; left > 0; left -= 50) await act(async () => { await vi.advanceTimersByTimeAsync(50); }); };
  await pass(1_000);
  // Without a word of the socket, and with one in the moment of the report.
  for (const tells of [false, true]) {
    world.busy = true;
    world.hint();
    await pass(4_000);
    expect(result.current).toMatchObject({ over: null, resident: { life: { chats: [{ id: "main" }] } } });
    listBots.mockClear();
    Object.assign(world, { busy: false, answered: iso(Date.now()), tells });
    await pass(2_200);
    expect(result.current).toMatchObject({ over: { chats: [{ id: "main" }] }, resident: { life: { ended: "ok" } } });
    expect(listBots).toHaveBeenCalledTimes(1);
    await pass(5_000);
    expect(result.current).toBeUndefined();
  }
});
