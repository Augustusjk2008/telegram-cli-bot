import { afterEach, expect, test, vi } from "vitest";
import { readSteps } from "../chat/workSteps";
import { Observer } from "../house/activity";
import { castBay, castRoom, crewOf, type Guest } from "../house/casting";
import { Actor } from "../house/girls/actor";
import { lookOf, type GirlId } from "../house/girls/cast";
import type { Look } from "../house/girls/girl";
import { planRoom, planWall } from "../house/plan";
import { Glide, Gliding } from "../house/sheet/glide";
import { Governor } from "../house/sheet/governor";
import { Batch, FLOATS, ink, KIND } from "../house/sheet/batch";
import { Brush } from "../house/sheet/brush";
import type { Drawing, Tile } from "../house/sheet/card";
import { Chart } from "../house/sheet/chart";
import { openStage } from "../house/sheet/link";
import { GLIDE, type Attention, type Body, type Ended, type Orders, type Stem } from "../house/sheet/orders";
import { LONGEST, Runs, type Piece, type Run } from "../house/sheet/runs";
import { Stage } from "../house/sheet/stage";
import type { Act, Doing } from "../house/stage/act";
import type { Spot } from "../house/stage/caret";
import type { Palette } from "../house/stage/palette";
import { roomIn, Station } from "../house/stage/station";
import { excerptOf, type Excerpt } from "../house/stage/text";
import type { BotSummary } from "../services/types";
import type { Resident } from "../house/words";
import { toolCall } from "./traceEvents";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const NOW = Date.parse("2026-01-01T12:00:00Z");
const iso = (time: number) => new Date(time).toISOString();

const act = (doing: Doing, more: Partial<Act> = {}): Act => ({
  doing, step: `${doing} 1`, began: 0, took: 0, running: true, failed: false, subject: "src", path: "", lines: null, ...more,
});
const excerpt = (more: Partial<Excerpt> = {}): Excerpt => ({ path: "", lines: [], more: false, ...more });

function random(seed: number) {
  let state = seed >>> 0;
  return () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

const INKS = ["fg", "panel", "muted", "border", "cursor", "accent", "accentText", "red", "green", "yellow", "blue", "magenta", "cyan", "add", "addBg", "del", "delBg", "warn", "alarm", "alarmText"];
const PALETTE = { light: true, bg: "#ffffff", ...Object.fromEntries(INKS.map((name) => [name, "#203060"])), red: "#a01020", accent: "#2050c0", cursor: "#c06020" } as Palette;
/** Words are only measured: every letter is eight pixels wide. Tells how many letters that were. */
function pen() {
  const seen = { letters: 0 };
  vi.stubGlobal("OffscreenCanvas", class {
    constructor(public width: number, public height: number) {}
    getContext() { return { measureText: (text: string) => { seen.letters += text.length; return { width: text.length * 8 }; }, clearRect() {}, fillText() {} }; }
  });
  return seen;
}
/** Gives her a window of so many pixels, and tells what stands in it, what of that is `inked` in a colour, how `high` it is, how many seconds are marked and how much room is left below them, and how many lines have been written for all that. */
function windowOf(station: Station, w = 600, h = 300) {
  pen();
  const write_ = vi.fn();
  const runs = new Runs({ runs() {}, write: write_ });
  const words = new Map<unknown, readonly Piece[]>();
  const write = runs.line.bind(runs);
  runs.line = (pieces, voice) => { const run = write(pieces, voice); words.set(run, pieces.map((piece) => ({ color: voice.color, ...piece }))); return run; };
  station.windowed = true;
  station.screen.place({ x: 0, y: 0, w, h }, { w, h }, { x: 0, y: 0, k: 1 }, 1, runs, PALETTE);
  const draw = () => {
    const picture = { lines: [] as (readonly Piece[])[], words: [] as { text: string; x: number; y: number; w: number; h: number }[], high: 0, marks: 0, low: 0 };
    const batch = new Batch();
    batch.run = ((run: Run, x: number, y: number) => {
      const pieces = words.get(run) ?? [];
      picture.lines.push(pieces);
      picture.words.push({ text: pieces.map(({ text }) => text).join(""), x, y, w: run.w - 2, h: run.h });
      return batch;
    }) as unknown as Batch["run"];
    // Where rows are left out a line breaks off: of its kink one stroke goes down.
    batch.line = ((_x0: number, y0: number, _x1: number, y1: number) => { if (y1 > y0) picture.lines.push([{ text: "⋯" }]); return batch; }) as unknown as Batch["line"];
    batch.edge = ((_x: number, _y: number, _w: number, high: number) => { picture.high = high; return batch; }) as unknown as Batch["edge"];
    batch.fill = ((...[, y, , tall, color]: Parameters<Batch["fill"]>) => { if (color === ink(PALETTE.accent, 0.95)) { picture.marks += 1; picture.low = Math.max(picture.low, y + tall); } }) as Batch["fill"];
    const brush = new Brush(batch, runs, PALETTE, () => null);
    brush.at(0, 0, 1, 1);
    station.screen.draw(brush, "work", station.time);
    return picture;
  };
  return Object.assign(() => draw().lines.map((pieces) => pieces.map(({ text }) => text).join("")), {
    inked: (ink: string) => draw().lines.flat().filter(({ color }) => color === ink).map(({ text }) => text),
    words: () => draw().words,
    high: () => draw().high,
    marks: () => draw().marks,
    below: () => { const { high, low } = draw(); return high - low; },
    written: () => write_.mock.calls.length,
  });
}
/** Somebody on her seat who is just turning a page: her work has to wait for that. */
/** The small whole figure of a girl, who has no desk before her. */
const smallOf = (id: GirlId): Look => ({ ...lookOf(id), half: undefined });
function turning(id: GirlId = "claude", look = lookOf(id)) {
  const station = new Station(look, 0);
  station.relax("rest");
  for (let i = 0; station.actor.pose !== "sitread" || station.actor.free; i += 1) {
    if (i > 12_000) throw new Error(`${id} turns no page`);
    station.update(1 / 20);
  }
  return station;
}
/** Where her cursor goes, and where it is, in the units of her window. */
const spotOf = (station: Station) => (station as unknown as { caretAt: () => Spot }).caretAt();
const cursorOf = (station: Station) => (station as unknown as { caret: { x: number; y: number; h: number; blinks: boolean } }).caret;
/** How high the window is in which everything has its place. */
const heightOf = (station: Station) => (station.screen as unknown as { tall: number }).tall;
const rows = (count: number, kind: "add" | "output" = "add") => Array.from({ length: count }, (_, i) => ({ kind, text: `row ${i}` }));

test("a command that writes a file names it in the title, and the cursor stands behind its last row", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  station.now = NOW;
  station.work(act("edit", { path: "/srv/a.sh", subject: "a.sh", lines: null }), excerpt({ path: "/srv/a.sh", lines: [{ kind: "command", text: "cat > /srv/a.sh <<'EOF'" }, { kind: "command", text: "echo one" }] }), null);
  station.settle(3);
  expect(seen()).toEqual(expect.arrayContaining(["/srv/a.sh", "$ cat > /srv/a.sh <<'EOF'", "  echo one"]));
  const last = seen.words().find(({ text }) => text === "  echo one")!;
  expect(spotOf(station).y).toBeGreaterThan(last.y - 4);
  expect(spotOf(station).x).toBeGreaterThan(last.x + last.w);
});

test("where rows are left out one line breaks off, above the question if there is one", () => {
  for (const [doing, count, more] of [["plea", 40, true], ["plea", 3, true], ["plea", 40, false], ["web", 40, true], ["web", 4, true], ["web", 40, false], ["edit", 40, true]] as const) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    station.work(act(doing, { running: doing === "plea" }), excerpt({ lines: rows(count, doing === "web" ? "output" : "add"), more }), null);
    for (let i = 0; i < 40; i += 1) station.settle(1);
    expect(seen().filter((text) => text === "⋯" || text === "允许吗？"), `${doing}, ${count} rows${more ? " and more" : ""}`).toEqual(doing === "plea" ? ["⋯", "允许吗？"] : ["⋯"]);
  }
});

test("however low its window is, of what has to be allowed the change itself is to be seen, it says that it goes on, and the cursor stands beside the question", () => {
  const gap = { kind: "gap", text: "" } as const, around = { kind: "text", text: "around" } as const;
  const file = (text: string) => ({ kind: "file", text } as const);
  for (const [what, lines, wants] of [
    ["a change", [gap, around, ...rows(2), gap, ...rows(2)], [
      "row 0 …", "row 0 ⋯", "around row 0 ⋯", "around row 0 row 1 ⋯", "around row 0 row 1 ⋯ row 0 row 1", "⋯ around row 0 row 1 ⋯ row 0 row 1",
    ]],
    ["a change of two files", [file("a.ts"), gap, around, ...rows(2), file("b.ts"), gap, ...rows(2)], [
      "row 0 …", "row 0 ⋯", "row 0 row 1 ⋯", "row 0 row 1 b.ts ⋯", "a.ts ⋯ around row 0 ⋯", "a.ts ⋯ around row 0 row 1 ⋯", "a.ts ⋯ around row 0 row 1 b.ts ⋯", "a.ts ⋯ around row 0 row 1 b.ts ⋯ row 0 row 1",
    ]],
    ["a script", ["set -e", "npm ci", "npm test"].map((text) => ({ kind: "command", text } as const)), ["$ set -e …", "$ set -e ⋯", "$ set -e   npm ci   npm test"]],
  ] as [string, Excerpt["lines"], string[]][]) {
    const found = new Set<string>();
    for (let h = 70; h <= 280; h += 5) {
      const station = new Station(lookOf("claude"), 1);
      const seen = windowOf(station, 600, h);
      station.work(act("plea", { subject: "" }), excerpt({ lines }), null);
      for (let i = 0; i < 40; i += 1) station.settle(1);
      const told = seen().filter((text) => !["等待批准", "允许吗？", "+"].includes(text)).join(" ");
      found.add(told);
      const question = seen.words().find(({ text }) => text === "允许吗？");
      if (question) expect(spotOf(station).x - question.x - question.w, `${told}, ${h} high`).toBeLessThan(10);
    }
    expect([...found], what).toEqual(wants);
  }
});

test("a change that waits for a yes has its file and its size in the title, and a command only stands below it", () => {
  const station = new Station(lookOf("codex"), 1);
  const seen = windowOf(station);
  station.now = NOW;
  station.work(act("plea", { step: "plea 1", subject: "/srv/a.ts", path: "/srv/a.ts", lines: { added: 2, removed: 1 }, began: NOW - 5_000 }), excerpt({ path: "/srv/a.ts", lines: rows(2) }), null);
  station.settle(4);
  expect(seen()).toEqual(expect.arrayContaining(["等待批准", "/srv/a.ts", "+2", "−1", "0:05", "允许吗？"]));
  station.work(act("plea", { step: "plea 2", subject: "npm test", began: NOW }), excerpt({ lines: [{ kind: "command", text: "npm test" }] }), null);
  station.settle(4);
  expect(seen().filter((text) => /npm test|a\.ts|^[+−]/.test(text))).toEqual(["$ npm test"]);
});

test("the clock in a window counts the time that has really gone by, and none that nobody knows", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  station.now = NOW;
  station.work(act("run", { began: NOW - 5_000 }), excerpt({ lines: [{ kind: "command", text: "npm test" }] }), null);
  station.settle(1);
  expect(seen()).toContain("0:05");
  // Nobody has looked for a while, and nothing has moved.
  station.now = NOW + 60_000;
  expect(seen()).toContain("1:05");
  // The work ends before the command does: its clock stops, and nobody knows how it would have gone.
  station.finish(() => "ok", 0);
  station.settle(1.2);
  station.now += 3_000;
  expect(seen()).toContain("$ npm test");
  expect(seen().filter((text) => /\d:\d\d|✓|✗/.test(text))).toEqual([]);
  // A new message has no time of its own.
  station.greet("please fix it");
  station.settle(1);
  expect(seen().filter((text) => /\d:\d\d/.test(text))).toEqual([]);
});

test("a command that is over before she comes to it never counts, and the end of the work stops every clock at once", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  const lines = [{ kind: "command", text: "git status" }] as const;
  const clocks = () => seen().filter((text) => /\d:\d\d/.test(text));
  station.now = NOW;
  station.greet("please fix it");
  station.settle(1);
  // She still reads the letter, and the command takes a third of a second.
  station.work(act("run", { began: NOW }), excerpt({ lines }), null);
  station.settle(0.3);
  station.work(act("run", { began: NOW, running: false, took: 0.3 }), excerpt({ lines }), null);
  for (let t = 0; t < 6; t += 1 / 20) {
    station.now += 50;
    station.update(1 / 20);
    expect(clocks()).toEqual([]);
  }
  expect(seen()).toContain("✓ 0.3 秒");

  station.now = NOW + 10_400;
  station.work(act("run", { step: "run 2", began: NOW + 9_700 }), excerpt({ lines }), null);
  station.settle(3);
  // It goes on with every full second of the clock, like the words of the page beside it.
  station.now = NOW + 13_900;
  expect(clocks()).toEqual(["0:03"]);
  station.now = NOW + 14_000;
  expect(clocks()).toEqual(["0:04"]);
  station.work(act("run", { step: "run 3", began: station.now - 9_000 }), excerpt({ lines }), null);
  // The next step has begun, so the one before is over, also if she has not come to the new one yet.
  expect(clocks()).toEqual([]);
  station.settle(6);
  expect(clocks()).toEqual(["0:09"]);
  station.finish(() => "", 0);
  expect(clocks()).toEqual([]);
});

test("whenever she comes to a command that is running, it counts and shows its result in the end", () => {
  const lines = [{ kind: "command", text: "npm test" }] as const;
  for (let age = 0; age < 5; age += 0.3) for (const ms of [0, 250, 750]) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    const began = NOW + ms;
    const after = (seconds: number) => { for (let t = 0; t < seconds; t += 1 / 20) { station.now += 50; station.update(1 / 20); } };
    station.now = began + age * 1000;
    station.work(act("run", { began }), excerpt({ lines }), null);
    after(4);
    expect(seen().filter((text) => /\d:\d\d/.test(text)), `${age} ${ms}`).toHaveLength(1);
    station.work(act("run", { began, running: false, took: age + 4 }), excerpt({ lines: [...lines, { kind: "output", text: "all passed" }] }), null);
    after(1);
    expect(seen(), `${age} ${ms}`).toContain("all passed");
  }
});

test("nobody smiles about a command that has failed, nor about one of which nobody knows how it went", () => {
  const run = act("run", { began: NOW });
  const failed = { ...run, running: false, failed: true, took: 1 };
  const earlier = [{ ...failed, text: [] }];
  const ways: ((station: Station) => void)[] = [
    (station) => station.work(act("read", { step: "read 2" }), excerpt(), null, earlier),
    (station) => station.work(act("read", { step: "read 2" }), excerpt(), null),
    (station) => station.finish(() => "", 0),
  ];
  const smiles: string[] = [];
  let startled = 0;
  for (const [way, go] of ways.entries()) for (const known of [true, false]) for (let delay = 0.05; delay < 1.5; delay += 0.1) {
    const station = new Station(lookOf("claude"), 1);
    station.now = NOW;
    station.work(run, excerpt(), null);
    station.settle(0.1);
    if (known) station.work(failed, excerpt(), null);
    station.settle(delay);
    go(station);
    for (let t = 0; t < 2; t += 1 / 20) {
      station.update(1 / 20);
      if (station.actor.face.eyes === "happy") { smiles.push(`${way} ${known} ${delay.toFixed(2)}`); break; }
      if (station.actor.pose === "startled") startled += 1;
    }
  }
  expect(smiles).toEqual([]);
  expect(startled).toBeGreaterThan(0);
});

test("of a step whose end nobody has told the window claims nothing, and she does not smile about it", () => {
  const bot = { alias: "web", cliType: "claude", workingDir: "/work", status: "running", activityStatus: "busy" } as BotSummary;
  const tell = (payload: Record<string, unknown> | null) => {
    const [call, answered] = toolCall("Bash", { command: "npm test" }, { text: "" });
    const answer = payload && { ...answered, payload };
    const next = toolCall("Read", { file_path: "/work/a.ts" });
    const [claims, faces] = [new Set<string>(), new Set<string>()];
    // The next one begins before she has pressed the key for the first, or while she waits.
    for (let delay = 0.1; delay < 1.6; delay += 0.3) {
      const observer = new Observer();
      const station = new Station(lookOf("claude"), 1);
      const seen = windowOf(station);
      station.now = NOW;
      const hear = (trace: ReturnType<typeof toolCall>) => {
        const life = observer.room(bot, { data: { now: iso(NOW), items: [{ alias: "web", chats: [{ id: "main", title: "", turnId: "turn", answerId: "answer", startedAt: iso(NOW), trace, waitingApproval: false }], tasks: [] }] }, at: NOW }, { now: NOW, unread: false });
        const guest: Guest = { resident: { bot, name: "Web", place: 0, busy: true, unread: false, life }, over: null };
        const { does } = castRoom(guest, planRoom({ w: 1400, h: 800 }, { alias: "web", crew: crewOf(guest), share: 0.39, portrait: false, unfolded: false }), "").bodies![0];
        if (does.kind === "work") station.work(does.act, does.text, does.before, does.earlier);
      };
      const watch = (seconds: number) => {
        for (let t = 0; t < seconds; t += 1 / 20) {
          station.update(1 / 20);
          for (const text of seen()) if (/完成|[✓✗]/.test(text)) claims.add(text);
          faces.add(station.actor.face.eyes);
        }
      };
      hear([call]);
      watch(delay);
      hear([...answer ? [call, answer] : [call], ...next]);
      watch(2);
    }
    return [claims.size > 0, faces.has("happy")];
  };
  expect(tell({ output: "ok", exit_code: 0 })).toEqual([true, true]);
  expect(tell(null)).toEqual([false, false]);
  expect(tell({ output: "Wall time: 10 seconds\nProcess running with session ID 7\nOutput:\nok" })).toEqual([false, false]);
});

test("her window closes before its place is gone, whatever she was doing when the work ended, and never stays open unseen", () => {
  const until = 4.4;
  for (const ended of ["ok", "bad", ""] as Ended[]) for (let since = 0; since < 4; since += 0.3) {
    const station = new Station(lookOf("claude"), 1);
    windowOf(station);
    station.walk = [-22, 16];
    station.greet("please fix it");
    station.settle(0.1 + since);
    station.work(act("edit", { path: "a.ts" }), excerpt({ path: "a.ts", lines: rows(6) }), null);
    station.settle(0.1 + since);
    station.finish(() => ended);
    station.relax("answer");
    station.settle(1);
    expect(station.screen.open).toBeGreaterThan(0.9);
    station.settle(until - 1);
    expect(station.screen.open, `${ended} ${since}`).toBeLessThan(0.02);
  }
  const station = new Station(lookOf("claude"), 1);
  windowOf(station);
  station.work(act("run"), excerpt(), null);
  station.settle(2);
  expect(station.screen.open).toBe(1);
  station.windowed = false;
  station.update(1 / 60);
  expect(station.screen.open).toBe(0);
});

test("there is a mark for every second that has gone by, and none for the one that has just begun", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  station.now = NOW;
  station.work(act("run", { began: NOW }), excerpt({ lines: [{ kind: "command", text: "npm test" }] }), null);
  station.settle(3);
  for (const [ms, marks] of [[20, 0], [999, 0], [1_000, 1], [5_020, 5], [59_500, 59], [61_000, 61]]) {
    station.now = NOW + ms;
    station.settle(0.6);
    expect(seen.marks(), `${ms} ms`).toBe(marks);
  }
  // While the window grows for a new minute, the one before is still there.
  station.now = NOW + 120_500;
  station.update(1 / 60);
  expect(seen.marks()).toBe(120);
});

test("below the marks of the seconds there is hardly any room left, however many minutes and steps there are", () => {
  for (const [doing, more] of [["run", excerpt({ lines: [{ kind: "command", text: "npm test" }] })], ["read", excerpt()]] as const) for (const olds of [0, 1, 4]) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    const earlier = Array.from({ length: olds }, (_, i) => ({ ...act("run", { step: `run ${i}`, running: false }), text: [] }));
    station.now = NOW;
    station.work(act(doing, { began: NOW }), more, null, earlier);
    for (const minutes of [0, 1, 2]) {
      station.now = NOW + minutes * 60_000 + 5_000;
      station.settle(3);
      expect(seen.marks()).toBe(minutes * 60 + 5);
      expect(seen.below(), `${doing} ${olds} ${minutes}`).toBeGreaterThan(8);
      expect(seen.below(), `${doing} ${olds} ${minutes}`).toBeLessThan(20);
    }
  }
});

test("a window says how much has been added and how much removed, and nothing about none", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  const edit = (lines: { added: number; removed: number }, step = "edit 1") => act("edit", { step, path: "a.ts", running: false, lines });
  const earlier = [{ added: 0, removed: 3 }, { added: 2, removed: 0 }, { added: 4, removed: 5 }, { added: 0, removed: 0 }].map((lines, i) => ({ ...edit(lines, `edit ${i} before`), text: [] }));
  const counts = (added: number, removed: number) => {
    station.work(edit({ added, removed }), excerpt({ path: "a.ts", lines: rows(1) }), null, earlier);
    station.settle(3);
    return seen().filter((text) => /[+−]\d/.test(text));
  };
  expect(counts(6, 0)).toEqual(["−3", "+2", "+4 −5", "+6"]);
  expect(counts(0, 6).slice(3)).toEqual(["−6"]);
  expect(counts(0, 0).slice(3)).toEqual([]);
});

test("only what is seen is written, however much there is of it", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  const earlier = Array.from({ length: 6 }, (_, i) => ({ ...act("run", { step: `run ${i}`, running: false }), text: [0, 1, 2].map((j) => ({ kind: "output" as const, text: `before ${i} ${j}` })) }));
  station.work(act("run", { step: "long", running: false }), excerpt({ lines: [{ kind: "command", text: "cat a.log" }, ...rows(400, "output")] }), null, earlier);
  station.settle(12);
  const long = seen();
  expect(long).toContain("row 399");
  // Some went by on the way, with the cursor behind them.
  const written = seen.written();
  expect(written).toBeLessThan(100);
  station.work(act("run", { step: "short", running: false }), excerpt({ lines: [{ kind: "command", text: "ls" }] }), null, earlier);
  station.settle(3);
  const short = seen();
  // Above a short one stand the last rows of those before.
  expect(short).toContain("before 5 2");
  expect(short).not.toContain("before 0 0");
  expect(seen.written() - written).toBeLessThan(short.length + 3);
});

test("a very long text is not measured from end to end to find its first lines", () => {
  const seen = pen();
  const runs = new Runs({ runs() {}, write() {} });
  const voice = { font: "x", size: 10, color: "#000000" };
  const text = "one word after another ".repeat(50_000);
  const lines = runs.wrap(text, voice, 400, 5);
  expect(lines).toHaveLength(5);
  expect(lines[4]).toMatch(/…$/);
  expect(text.startsWith(lines[0])).toBe(true);
  for (const line of lines) expect(line.length).toBeGreaterThan(30);
  expect(seen.letters).toBeLessThan(10_000);
});

test("a window that has only begun to grow draws nothing beside itself", () => {
  const station = new Station(lookOf("claude"), 1);
  windowOf(station);
  const before = { ...act("run", { step: "run 0", running: false, failed: true, took: 755, subject: "npm test" }), text: [{ kind: "output" as const, text: "a row" }] };
  station.work(act("run", { running: false }), excerpt({ lines: [{ kind: "command", text: "ls" }] }), null, [before]);
  station.settle(3);
  const runs = new Runs({ runs() {}, write() {} });
  let texts = 0;
  for (let w = 20; w < 600; w += 5) {
    station.screen.place({ x: 100, y: 0, w, h: 300 }, { w: 600, h: 300 }, { x: 0, y: 0, k: 1 }, 1, runs, PALETTE);
    const batch = new Batch();
    station.screen.draw(new Brush(batch, runs, PALETTE, () => null).at(0, 0, 1), "work", station.time);
    for (let i = 0; i < batch.count; i += 1) {
      const [x, , half] = batch.floats.subarray(i * FLOATS);
      if (batch.floats[i * FLOATS + 9] !== KIND.run || !half) continue;
      texts += 1;
      expect(half).toBeGreaterThan(0);
      if (x - half < 100) expect(w).toBeLessThan(160);
    }
  }
  expect(texts).toBeGreaterThan(200);
});

test("a window is complete again after somebody else has been looked at", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  const edit = act("edit", { path: "a.ts", lines: { added: 6, removed: 0 } });
  const text = excerpt({ path: "a.ts", lines: rows(6) });
  station.work(edit, text, null);
  station.settle(1);
  expect(seen()).not.toContain("row 5");
  station.portray(true);
  station.settle(4);
  expect(station.screen.goal).toBe(0);
  expect(station.pace).toBe("calm");
  // She thinks by now, and the same step is still what was there last.
  station.work(act("think", { step: "after edit 1", running: false }), text, { ...edit, running: false });
  station.settle(1);
  expect(station.screen.open).toBe(1);
  expect(seen()).toContain("row 5");
});

test("of a command that is over the result comes after the key, and its last lines are seen", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station);
  station.now = NOW;
  station.work(act("run", { running: false, began: NOW }), excerpt({ lines: [{ kind: "command", text: "npm test" }, ...rows(20, "output")] }), null);
  while (!station.screen.sent) {
    station.update(1 / 30);
    expect(seen().some((text) => text.startsWith("row"))).toBe(false);
  }
  station.settle(2);
  const last = seen();
  expect(last).toEqual(expect.arrayContaining(["$ npm test", "⋯", "row 19"]));
  expect(last).not.toContain("row 0");

  // What it has written while it was running does not come in once more at its end.
  const [long, inside] = [new Station(lookOf("claude"), 1), rows(4, "output")];
  const still = windowOf(long);
  const tell = (more: Partial<Act>, lines: Excerpt["lines"]) => long.work(act("run", { began: NOW, ...more }), excerpt({ lines: [{ kind: "command", text: "npm test" }, ...lines] }), null);
  long.now = NOW;
  tell({}, inside);
  long.settle(3);
  tell({ running: false, took: 3 }, [...inside, { kind: "output", text: "done" }]);
  for (let t = 0; t < 1; t += 1 / 60) {
    expect(still()).toEqual(expect.arrayContaining(["row 0", "row 3"]));
    long.update(1 / 60);
  }
  expect(still()).toContain("done");
});

test("of a command that failed only the rows that tell of it are red", () => {
  const red = (text: string, exitCode: number) => {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    const [step] = readSteps(toolCall("Bash", { command: "npm test" }, { text, exitCode }));
    station.work(act("run", { running: false, failed: step.failed }), excerptOf(step), null);
    station.settle(3);
    expect(seen()).toContain(text.split("\n")[0]);
    return seen.inked(PALETTE.red);
  };
  const told = "✓ adds two numbers\nFAIL src/total.test.ts\n3 passed, 1 failed\nDuration 2.1 s";
  expect(red(told, 1)).toEqual(["FAIL src/total.test.ts", "3 passed, 1 failed"]);
  // Where no row says so, the last word of the program has to do.
  expect(red("compiling\nkilled", 137)).toEqual(["killed"]);
  expect(red(told, 0)).toEqual([]);
});

test("a hit has the number of its line in front, and one without is shown as it stands", () => {
  const shown = (text: string) => {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    station.work(act("read", { running: false }), excerpt({ lines: [{ kind: "hit", text }] }), null);
    station.settle(1);
    // The place where it was found stands out.
    return [seen()[0], ...seen.inked(PALETTE.accent)];
  };
  for (const text of ["12:30:45 ERROR no answer", "2026-01-01 12:30:45 ERROR", "2026-01-01T12:30:45 ERROR", "port: 8080", "level=3:quiet"]) expect(shown(text)).toEqual([text]);
  expect(shown("src/a.ts:12:const a = 1;")).toEqual([expect.stringMatching(/^src\/a\.ts\b.*12.*const a = 1;$/), "src/a.ts"]);
});

test("what is wider than a window ends in dots, and no sign is cut in half", () => {
  // An emoji takes two places in a text. In one of the two rows a cut by places would hit the middle of one.
  for (const wide of ["😀".repeat(200), `a${"😀".repeat(200)}`]) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    station.work(act("edit", { path: `src/${wide}.ts` }), excerpt({ lines: [{ kind: "add", text: wide }] }), null);
    station.settle(4);
    const edit = seen();
    station.work(act("run", { running: false }), excerpt({ lines: [{ kind: "command", text: wide }, { kind: "output", text: wide }] }), null);
    station.settle(4);
    const run = seen();
    // The first two are the name in the title and the row that has been written.
    expect([edit, run].map((texts) => texts.filter((text) => text.endsWith("😀…")).length)).toEqual([2, 2]);
    for (const text of [...edit, ...run]) {
      expect(text).not.toMatch(/\p{Surrogate}/u);
      expect(text.length * 8).toBeLessThanOrEqual(600 - 2 * 10);
    }
  }
});

test("the page for writing is as high as what is written on it, also the largest sign", () => {
  pen();
  const pages: { h: number; high: number }[] = [];
  const runs = new Runs({ runs() {}, write: (page, _x, _y, _w, h) => pages.push({ h, high: (page as unknown as { height: number }).height }) });
  for (const size of [12, 84, 112, 20]) runs.of("!", { font: "x", size, color: "#000000" });
  expect(pages).toHaveLength(4);
  for (const { h, high } of pages) expect(high).toBeGreaterThanOrEqual(h);
  expect(pages[2].h).toBeGreaterThan(112);
});

test("a path is cut at one of its folders, and its name only if it does not fit alone, from behind", () => {
  pen();
  const runs = new Runs({ runs() {}, write() {} });
  const voice = { font: "x", size: 10, color: "#000000" };
  const cut = (text: string, letters: number) => runs.clip(text, voice, letters * 8, true);
  expect([17, 16, 13, 12, 10, 9, 8, 7].map((letters) => cut("src/cart/total.ts", letters))).toEqual([
    "src/cart/total.ts", "…/cart/total.ts", "…/total.ts", "…/total.ts", "…/total.ts", "total.ts", "total.ts", "total.…",
  ]);
  expect([cut("src/cart/", 8), cut("src/cart/", 6), cut("total.ts", 7), cut("C:\\work\\total.ts", 9)]).toEqual(["…/cart/", "cart/", "total.…", "total.ts"]);
});

test("a window that is a little too low for three rows shows them all the same, and none of them is empty", () => {
  const change = [{ kind: "text", text: "total {" }, { kind: "del", text: "old" }, { kind: "add", text: "one" }, { kind: "add", text: "two" }, { kind: "add", text: "three" }] as const;
  for (const [w, h] of [[300, 92], [340, 98], [700, 98], [700, 104]]) for (const [behind, last] of [[["}"], ["two", "three", "}"]], [["", "more"], ["one", "two", "three"]]]) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station, w, h);
    station.work(act("edit", { path: "a.ts" }), excerpt({ path: "a.ts", lines: [...change, ...behind.map((text) => ({ kind: "text" as const, text }))] }), null);
    station.settle(8);
    expect(seen().filter((text) => text.trim() && !/^(?:修改|a\.ts|[+−])$/.test(text)), `${w} × ${h}`).toEqual(last);
  }
});

test("the cursor stands on no letter: below what a command has written, or behind its last row if the window is full", () => {
  for (const [h, count, free] of [[300, 0, true], [300, 2, true], [300, 5, true], [300, 60, false], [98, 1, true], [98, 2, false], [98, 9, false]] as const) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station, 600, h);
    station.work(act("run", { running: false }), excerpt({ lines: [{ kind: "command", text: "npm test" }, ...rows(count, "output")] }), null);
    while (!station.screen.sent) station.update(1 / 20);
    let last: ReturnType<typeof seen.words> | null = null;
    for (let t = 0; t < 6; t += 1 / 20) {
      station.update(1 / 20);
      const { x, y, h: tall, spins } = spotOf(station);
      // Then she thinks about what has come of it.
      if (spins) break;
      last = seen.words().filter((word) => word.y < y + tall - 2 && word.y + word.h > y + 2);
      for (const word of last) expect(x, `${h} ${count} ${word.text}`).toBeGreaterThanOrEqual(word.x + word.w);
      expect(y + tall, `${h} ${count}`).toBeLessThan(seen.high());
    }
    // Where there is room for it, it has a row of its own.
    expect(last?.length, `${h} ${count}`).toBe(free ? 0 : 1);
  }
});

test("as long as she has a window the cursor is in it, whatever she waits for", () => {
  const command = excerpt({ lines: [{ kind: "command", text: "npm test" }] });
  const deeds: [Act, Excerpt][] = [
    [act("run", { began: NOW - 300_000 }), command],
    [act("run", { running: false, failed: true }), command],
    [act("read"), excerpt()],
    [act("web"), excerpt()],
    [act("edit", { running: false }), excerpt({ lines: rows(3) })],
    [act("team"), excerpt({ lines: [{ kind: "prose", text: "Run the tests." }] })],
    [act("say"), excerpt({ lines: [{ kind: "prose", text: "I run the tests." }] })],
    [act("plea"), command],
  ];
  for (const [deed, text] of deeds) for (const id of ["claude", "codex"] as const) {
    const station = new Station(lookOf(id), 1);
    const seen = windowOf(station);
    station.now = NOW;
    station.work(deed, text, null);
    station.settle(2);
    for (let t = 0; t < 8; t += 1) {
      station.settle(1);
      const { x, y, h } = cursorOf(station);
      // While she thinks about what has come of it, the cursor turns over her head.
      if (spotOf(station).spins) continue;
      expect([x > 0 && x < 600, y > 0 && y + h < seen.high()], `${id} ${deed.doing} ${t}`).toEqual([true, true]);
    }
  }
});

test("what is looked for stands in the window until something has been found, with the cursor behind it and its seconds below", () => {
  for (const [doing, subject] of [["read", '"createSession" src'], ["web", "postgres partial index"]] as const) {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station);
    station.now = NOW;
    station.work(act(doing, { subject, began: NOW }), excerpt(), null);
    station.settle(3);
    station.now = NOW + 4_000;
    expect(seen()).toEqual([subject, expect.stringMatching(/查看|联网/), "0:04"]);
    expect(seen.marks()).toBe(4);
    expect(cursorOf(station).x).toBeGreaterThan(10 + subject.length * 8);
    // Nothing was found: that is all there is to say.
    station.work(act(doing, { subject, began: NOW, running: false, took: 4 }), excerpt(), null);
    station.settle(0.5);
    expect(seen()).toContain(subject);
    expect([seen.marks(), seen().filter((text) => /\d:\d\d/.test(text))]).toEqual([0, []]);
    // What has been found takes its place, and what it was goes up into the title.
    station.work(act(doing, { subject, began: NOW, running: false, took: 4 }), excerpt({ lines: rows(2, "output") }), null);
    station.settle(0.5);
    expect(seen()).toEqual(["row 0", "row 1", expect.stringMatching(/查看|联网/), subject]);
  }
});

test("a window is as high as what stands in it: three rows at least, and never more than its place", () => {
  const high = (count: number, place = 300) => {
    const station = new Station(lookOf("claude"), 1);
    const seen = windowOf(station, 600, place);
    station.work(act("edit", { path: "a.ts" }), excerpt({ path: "a.ts", lines: rows(count) }), null);
    station.settle(6);
    return seen.high();
  };
  const row = high(4) - high(3);
  expect(row).toBeGreaterThan(10);
  expect([high(0), high(9)]).toEqual([high(3), high(3) + 6 * row]);
  expect(high(40)).toBeGreaterThan(300 - row);
  for (const place of [60, 150, 300]) expect(high(40, place)).toBeLessThanOrEqual(place);
});

test("in a window wider than any line can be, a row that is cut still ends in dots", () => {
  const station = new Station(lookOf("claude"), 1);
  const seen = windowOf(station, 4_000);
  const long = "x".repeat(400);
  station.work(act("run", { running: false }), excerpt({ lines: [{ kind: "command", text: "cat" }, { kind: "output", text: long }] }), null, [{ ...act("run", { step: "run 0", running: false }), text: [{ kind: "output", text: long }] }]);
  station.settle(3);
  const cut = seen().filter((text) => text.startsWith("xxx"));
  expect(cut).toHaveLength(2);
  for (const text of cut) {
    expect(text).toMatch(/…$/);
    expect(text.length * 8).toBeLessThanOrEqual(LONGEST);
  }
});

/** A card on which everything is only counted; `most` is how many units all girls together may be tall. */
class Shelf implements Drawing {
  slow = false; lost = false; fine = 1; held = 0; swept = 0; limit = Infinity; size = [0, 0];
  constructor(private readonly most = Infinity) {}
  load() {} holds() { return true; } has() { return true; }
  press(last: Tile | null, _girl: unknown, k: number): Tile | null {
    this.give(last);
    if (this.held + k > this.most) return null;
    this.held += k;
    return { u0: 0, v0: 0, u1: 0, v1: 0, w: 1, h: 1, x: 0, y: 0, wide: k, high: 1, left: 0, top: 0 };
  }
  thing() { return null; }
  give(tile: Tile | null) { if (tile) this.held -= tile.wide; }
  sweep() { this.held = 0; this.swept += 1; } runs() {} resize(w: number, h: number) { this.size = [w, h]; } begin() {}
  write(..._where: unknown[]) {} draw(_batch: Batch) {}
}
const body = (place: number, more: Partial<Body> = {}): Body => ({ key: `agent-${place}`, girl: "claude", place, x: 50 * place, y: 200, unit: 1, finish: 1, does: { kind: "idle", rest: "rest", ended: "" }, ...more });
const orders = (bodies: Body[], more: Partial<Orders> = {}): Orders => ({ w: 800, h: 600, view: 600, dpr: 1, palette: PALETTE, still: false, lift: 0, bands: [], dates: [], stems: [], leads: [], gauges: [], grounds: [], bodies, dragged: false, asOf: 0, ...more });
/** A stage with that card, and what is on it. */
function stageOn(shelf: Shelf) {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance", "Date"], now: NOW });
  pen();
  const [ready, failed] = [vi.fn(), vi.fn()];
  const stage = new Stage(document.createElement("canvas"), { ready, failed }, false, () => shelf);
  const inside = stage as unknown as { players: Map<string, { station: Station; tile: Tile | null; unit: number; due: number }>; bodies: Gliding<Body>; plain: unknown };
  return { stage, inside, ready, failed };
}

test("whoever needs more room than there is gets it at once, and nobody else goes without", () => {
  const shelf = new Shelf(3.5);
  const { stage, inside, failed } = stageOn(shelf);
  stage.take(orders([]));
  // It is open now, and from here on everything moves.
  inside.plain = null;
  const missing = () => [...inside.players.values()].filter(({ tile }) => !tile).length;
  stage.take(orders([body(1), body(2), body(3)]));
  vi.advanceTimersByTime(1_000);
  expect([missing(), shelf.swept]).toEqual([0, 0]);
  stage.take(orders([body(1), body(2), body(3, { unit: 2 })]));
  for (let i = 0; i < 200; i += 1) {
    vi.advanceTimersByTime(17);
    expect(missing()).toBe(0);
  }
  expect(shelf.swept).toBeLessThan(4);
  expect(inside.players.get("agent-1")!.unit).toBeLessThan(1);
  // As soon as there is room again they have their full size.
  stage.take(orders([body(1), body(2), body(3)]));
  vi.advanceTimersByTime(1_000);
  expect([...inside.players.values()].map(({ unit }) => unit)).toEqual([1, 1, 1]);
  expect(failed).not.toHaveBeenCalled();
  stage.close();
});

test("where not all words find room some are left out, and nobody ever gets those of somebody else", () => {
  type Place = { x: number; y: number; w: number; h: number };
  /** Remembers what stands where, and what stood there when it was asked for. */
  class Texture extends Shelf {
    limit = 400;
    // Only the words have so little room, not the whole page.
    override runs() { this.limit = Infinity; }
    places: Place[] = [];
    wanted = new Map<Batch, (Place | undefined)[]>();
    words = 0; foreign = 0;
    override write(...[, x, y, w, h]: Parameters<Drawing["write"]>) {
      this.places = this.places.filter((old) => old.x >= x + w || old.x + old.w <= x || old.y >= y + h || old.y + old.h <= y);
      this.places.push({ x, y, w, h });
    }
    at(u: number, v: number) { const [x, y] = [u * 2048, v * 400]; return this.places.find((place) => x >= place.x && x < place.x + place.w && y >= place.y && y < place.y + place.h); }
    override begin() { this.words = 0; }
    override draw(batch: Batch) {
      for (const place of this.wanted.get(batch) ?? []) { this.words += 1; if (!place || !this.places.includes(place)) this.foreign += 1; }
    }
  }
  const shelf = new Texture();
  const { stage, failed } = stageOn(shelf);
  const [clear, run] = [Batch.prototype.clear, Batch.prototype.run];
  vi.spyOn(Batch.prototype, "clear").mockImplementation(function (this: Batch) { shelf.wanted.set(this, []); return clear.call(this); });
  vi.spyOn(Batch.prototype, "run").mockImplementation(function (this: Batch, ...given) { if (given[0].w > 0) shelf.wanted.get(this)?.push(shelf.at(given[0].u0, given[0].v0)); run.apply(this, given); });
  // With their titles two windows of twelve long rows have 28 texts, and that is half as much again as there is room for.
  const busy = (place: number, turn: number) => body(place, {
    window: { x: 0, y: 0, w: 1_400, h: 300 },
    does: { kind: "work", act: act("run", { step: `run ${turn}`, running: false }), before: null, text: excerpt({ lines: rows(12, "output").map(({ kind, text }) => ({ kind, text: `${text} ${place} ${turn} `.repeat(20) })) }), earlier: [], asked: "", turn: "one", fresh: false },
  });
  for (let turn = 0; turn < 4; turn += 1) {
    stage.take(orders([busy(1, turn), busy(2, turn)], { w: 1_600 }));
    vi.advanceTimersByTime(500);
    expect(shelf.words).toBeGreaterThan(10);
    expect(shelf.words).toBeLessThan(28);
    expect(shelf.foreign).toBe(0);
  }
  expect(failed).not.toHaveBeenCalled();
  stage.close();
});

test("where the card cannot make so large a picture, everything on it is made for the smaller one", () => {
  const shelf = new Shelf();
  const { stage, inside } = stageOn(shelf);
  const unit = () => inside.players.get("agent-1")!.unit;
  shelf.limit = 1_000;
  stage.take(orders([body(1)], { dpr: 2 }));
  vi.advanceTimersByTime(100);
  expect([shelf.size, unit()]).toEqual([[1_000, 750], 1.25]);
  // It says so itself only when it is asked for one.
  shelf.resize = (w, h) => { shelf.limit = Math.min(shelf.limit, 500); shelf.size = [w, h]; };
  stage.take(orders([body(1)], { dpr: 2, h: 1_000 }));
  vi.advanceTimersByTime(100);
  expect(Math.max(...shelf.size)).toBe(500);
  expect(shelf.size[0] / 800).toBeCloseTo(unit(), 2);
  stage.close();
});

test("the stage has begun when everybody is there whose painting has come, and not before", async () => {
  const shelf = new Shelf();
  Object.assign(shelf, { holds: () => false, has: ({ id }: { id: string }) => id === "claude" });
  const { stage, inside, ready } = stageOn(shelf);
  let fail = () => {};
  const answer = new Promise((_, reject) => { fail = () => reject(new Error("nobody there")); });
  vi.stubGlobal("fetch", () => answer);
  stage.take(orders([body(1), body(2, { girl: "codex" })]));
  await vi.advanceTimersByTimeAsync(1_000);
  expect(ready).not.toHaveBeenCalled();
  fail();
  await vi.advanceTimersByTimeAsync(1_000);
  expect(ready).toHaveBeenCalledTimes(1);
  expect([...inside.players.values()].map(({ tile }) => Boolean(tile))).toEqual([true, false]);
  stage.close();
});

test("nobody waits for a painting that neither comes nor fails", async () => {
  const shelf = new Shelf();
  Object.assign(shelf, { holds: () => false, has: ({ id }: { id: string }) => id === "claude" });
  const { stage, ready, failed } = stageOn(shelf);
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  stage.take(orders([body(1), body(2, { girl: "codex" })]));
  await vi.advanceTimersByTimeAsync(3_000);
  expect(ready).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(3_000);
  expect(ready).toHaveBeenCalledTimes(1);
  expect(failed).not.toHaveBeenCalled();
  stage.close();
});

/** A stage on which everybody has settled by now and moves from here on. */
function openWith(bodies: Body[], more: Partial<Orders> = {}) {
  const shelf = new Shelf();
  const all = { shelf, ...stageOn(shelf) };
  all.stage.take(orders([], more));
  all.inside.plain = null;
  all.stage.take(orders(bodies, more));
  vi.advanceTimersByTime(12_000);
  return { ...all, station: (key = "agent-1") => all.inside.players.get(key)!.station };
}
const work = (deed: Act, more: Partial<Extract<Body["does"], { kind: "work" }>> = {}): Body["does"] => ({ kind: "work", act: deed, before: null, text: excerpt(), earlier: [], asked: "", turn: "one", fresh: false, ...more });
const PLACE = { x: 100, y: 0, w: 600, h: 300 };

test("the stage goes with the words of the page from the moment they have really set off", () => {
  const { stage, inside } = openWith([body(1, { x: 100 }), body(2, { x: 100 })]);
  const at = (key: string) => inside.bodies.items.get(key)!.at.now[0];
  /** Where something is that has gone from 100 to 500 for so many milliseconds. */
  const after = (ms: number) => { const glide = new Glide([100]); glide.aim([500], 0, false); glide.move(ms); return glide.now[0]; };
  const origin = performance.timeOrigin;
  const send = (one: number, two: number) => stage.take(orders([body(1, { x: one }), body(2, { x: two })]));
  /** The order is worked off `waits` milliseconds after it was asked for, the words set off after `begins`, and the stage hears of it after `heard`. */
  const go = (waits: number, begins: number, heard: number) => {
    send(100, 100);
    vi.advanceTimersByTime(1_000);
    // Somebody is on her way already.
    send(100, 500);
    vi.advanceTimersByTime(120);
    const since = performance.now();
    vi.advanceTimersByTime(waits);
    send(500, 500);
    vi.advanceTimersByTime(heard - waits);
    stage.began(origin + since, origin + since + begins);
    vi.advanceTimersByTime(200 - heard % 200);
    const frame = (stage as unknown as { last: number }).last;
    expect(at("agent-2")).toBeCloseTo(after(frame - since + 120), 6);
    return { is: at("agent-1"), after: (ms: number) => after(frame - since - ms) };
  };
  // The browser needs longer than the order; the order needs longer than the browser; a page that is busy dates its glide back.
  for (const [waits, begins, heard] of [[2, 24, 48], [60, 5, 61], [5, -40, 50]]) {
    const { is, after: from } = go(waits, begins, heard);
    expect(is, `${waits} ${begins}`).toBeCloseTo(from(begins), 6);
  }
  // Never further back than it can be caught up with, and a glide that has nothing to do with the order does not count.
  const late = go(190, 10, 195);
  expect(late.is).toBeCloseTo(late.after(45), 6);
  for (const begins of [-400, 400]) {
    const own = go(3, begins, 100);
    expect(own.is, `${begins}`).toBeCloseTo(own.after(3), 6);
  }
  // What is dragged stays under the hand.
  stage.take(orders([body(1, { x: 200 }), body(2, { x: 200 })], { dragged: true }));
  stage.began(origin + performance.now() - 1, origin + performance.now());
  vi.advanceTimersByTime(20);
  expect(at("agent-1")).toBe(200);
  stage.close();
});

test("whoever flies between the wall and the list changes her pose while nobody can see it, in one picture, and not all in the same one", () => {
  const wall = (rest: "rest" | "sleep") => Array.from({ length: 12 }, (_, i) => body(i + 1, { x: 60 * (i + 1), does: { kind: "idle", rest, ended: "" } }));
  const list = wall("rest").map((one, i) => ({ ...one, x: 20, y: 40 * i, unit: 0.4, does: { kind: "portrait", awake: true } as const }));
  for (const rest of ["rest", "sleep"] as const) {
    const { stage, inside, shelf, station } = openWith(wall(rest));
    const press = vi.spyOn(shelf, "press");
    /** In which picture each of them has another pose than before, and how often somebody was drawn anew until they were there. */
    const fly = (bodies: Body[]) => {
      const poses = () => [...inside.players.values()].map(({ station: { actor } }) => actor.pose);
      const start = poses();
      const turned = start.map(() => 0);
      press.mockClear();
      stage.take(orders(bodies));
      for (let picture = 1; picture <= 30; picture += 1) {
        vi.advanceTimersByTime(1000 / 60);
        poses().forEach((pose, i) => { if (pose !== start[i] && !turned[i]) turned[i] = picture; });
      }
      return { turned, presses: press.mock.calls.length };
    };
    const go = fly(list);
    // The first four pictures she is as she was, when half of the way is done all have changed.
    expect(Math.min(...go.turned)).toBeGreaterThan(4);
    expect(Math.max(...go.turned)).toBeLessThan(12);
    for (const picture of go.turned) expect(go.turned.filter((other) => other === picture).length).toBeLessThanOrEqual(4);
    expect(go.presses).toBeLessThan(12 * 8);
    const back = fly(wall(rest));
    expect(Math.min(...back.turned)).toBeGreaterThan(0);
    expect(Math.max(...back.turned)).toBeLessThan(6);
    vi.advanceTimersByTime(2_000);
    expect(station().asleep).toBe(rest === "sleep");
    stage.close();
  }
});

test("what somebody is told now begins now, however long ago she was drawn last", () => {
  for (const wait of [0, 250, 500, 750]) {
    const { stage, station } = openWith([body(1, { window: PLACE, does: { kind: "idle", rest: "sleep", ended: "" } })]);
    vi.advanceTimersByTime(wait);
    const { time } = station();
    stage.take(orders([body(1, { window: PLACE, does: work(act("run")) })]));
    vi.advanceTimersByTime(34);
    expect(station().time - time).toBeGreaterThan(0);
    expect(station().time - time, `${wait}`).toBeLessThan(0.05);
    stage.close();
  }
});

test("a question to the user stands there at once, also when it comes in the middle of a greeting", () => {
  for (const delay of [0, 300, 1_200]) {
    const { stage, station } = openWith([body(1, { window: PLACE })]);
    const asked = { asked: "please clean up", fresh: true };
    stage.take(orders([body(1, { window: PLACE, does: work(act("think"), asked) })]));
    vi.advanceTimersByTime(delay);
    stage.take(orders([body(1, { window: PLACE, does: work(act("plea"), { ...asked, text: excerpt({ lines: [{ kind: "command", text: "rm -rf build" }] }) }) })]));
    vi.advanceTimersByTime(600);
    expect(station().actor.pose, `${delay} ms`).toBe("plea");
    expect((station() as unknown as { flies: unknown[] }).flies).toEqual([]);
    expect(windowOf(station())()).toEqual(expect.arrayContaining(["$ rm -rf build", "允许吗？"]));
    stage.close();
  }
});

test("a turn that has failed holds up no answer, keeps still until it is read, and then nobody sees it any more", () => {
  const { stage, inside, station } = openWith([body(1, { window: PLACE, does: work(act("run", { running: false })) })]);
  const idle = (rest: "answer" | "rest", ended: Ended, attention: Attention = "") => { stage.take(orders([body(1, { attention, does: { kind: "idle", rest, ended } })])); };
  const sheet = () => station().actor.girl.held?.({ near: [8, -30], far: [16, -30] }).map(({ name }) => name) ?? [];
  const due = () => inside.players.get("agent-1")!.due;
  const poses = new Set<string>();
  idle("answer", "bad");
  for (let t = 0; t < 20; t += 1) {
    vi.advanceTimersByTime(500);
    poses.add(station().actor.pose);
    expect(sheet()).not.toContain("answer");
  }
  expect([...poses]).toEqual(expect.arrayContaining(["sigh", "show"]));
  expect(poses).not.toContain("cheer");
  expect(station().grieves).toBe(true);
  expect(due()).toBe(Infinity);
  // Under the pointer she looks up, and that is all.
  idle("answer", "bad", "seen");
  expect(due()).toBe(0);
  vi.advanceTimersByTime(8_000);
  expect([station().grieves, due()]).toEqual([true, Infinity]);
  // It is read, and what is known of the turn is no news any more.
  idle("rest", "bad");
  vi.advanceTimersByTime(6_000);
  expect(station().grieves).toBe(false);
  expect(station().actor.pose).not.toBe("show");
  // The next one goes well.
  idle("answer", "ok");
  vi.advanceTimersByTime(6_000);
  expect([station().grieves, sheet()]).toEqual([false, ["answer"]]);
  stage.close();
});

test("a window that gets its place in the middle of a step shows what is done, and one that loses it holds up nobody", () => {
  const output = excerpt({ lines: rows(3, "output") });
  const deeds: [Act, Excerpt, string][] = [
    [act("edit", { running: false }), excerpt({ lines: rows(40) }), "row 39"],
    [act("run"), excerpt({ lines: [{ kind: "command", text: "npm test" }] }), "$ npm test"],
    [act("run", { running: false }), excerpt({ lines: [{ kind: "command", text: "npm test" }, ...output.lines] }), "row 2"],
    [act("read", { running: false }), output, "row 2"],
    [act("read", { subject: "needle" }), excerpt(), "needle"],
    [act("web", { running: false }), output, "row 2"],
    [act("team"), excerpt({ lines: [{ kind: "prose", text: "Run the tests." }] }), "Run the tests."],
    [act("plea"), excerpt({ lines: [{ kind: "command", text: "rm -rf build" }] }), "允许吗？"],
    [act("think"), excerpt(), "please fix it"],
  ];
  for (const still of [false, true]) for (const [deed, text, want] of deeds) for (const after of [100, 1_000, 5_000]) {
    const name = `${still} ${deed.doing} ${want} ${after}`;
    const { stage, station, failed } = openWith([body(1)], { still });
    const does = work(deed, { text, asked: "please fix it" });
    stage.take(orders([body(1, { does })], { still }));
    vi.advanceTimersByTime(after);
    stage.take(orders([body(1, { window: PLACE, does })], { still }));
    vi.advanceTimersByTime(600);
    expect(station().screen.open, name).toBeGreaterThan(0.98);
    expect(windowOf(station())(), name).toContain(want);
    expect(failed).not.toHaveBeenCalled();
    stage.close();
  }
  const { stage, station } = openWith([body(1, { window: PLACE })]);
  const does = work(act("edit", { running: false }), { text: excerpt({ lines: rows(40) }) });
  stage.take(orders([body(1, { window: PLACE, does })]));
  vi.advanceTimersByTime(1_000);
  expect(station().screen.writing).toBe(true);
  stage.take(orders([body(1, { does })]));
  vi.advanceTimersByTime(2_000);
  expect([station().screen.writing, station().pace]).toEqual([false, "calm"]);
  stage.close();
});

test("what turns over her head stays within the ring of her dial, and below the line where there is none", () => {
  const chat = { doing: "think", girl: "claude", steps: [], asked: "please fix it", said: "" };
  const seen = { round: 0, flat: 0 };
  for (const [w, h, places] of [[1707, 830, 1], [1280, 720, 2], [2560, 1440, 4], [390, 844, 1]]) for (const [girl, place] of [...Array.from({ length: 8 }, (_, i) => ["claude", i]), ["codex", 0], ["opencode", 0], ["deepseek", 0], ["antigravity", 0]] as [GirlId, number][]) {
    const aliases = Array.from({ length: places }, (_, i) => `agent-${i}`);
    const guest = { resident: { bot: { alias: "agent-0" }, place, life: { chats: [{ ...chat, girl }], helpers: [], rest: "rest", ended: "" } }, over: null } as unknown as Guest;
    const plan = planWall({ w, h }, 22, aliases.map((alias) => ({ alias, ...crewOf(guest) })));
    const bay = plan.bays[0];
    const [{ x, y, unit, roof, walk = [0, 0] }] = castBay(guest, bay);
    const station = new Station(lookOf(girl), place + 1);
    station.walk = [walk[0] / unit, walk[1] / unit];
    station.roof = [(roof![0] - y) / unit, roof![1] / unit];
    station.work(act("think", { running: false }), excerpt(), null);
    station.settle(3);
    let [before, hops, dir, turns] = [NaN, 0, station.actor.dir, 0];
    for (let t = 0; t < 60; t += 0.1) {
      station.update(0.1);
      const spot = (station as unknown as { caretAt: () => { x: number; y: number; w: number; h: number } }).caretAt();
      const [dx, dy, r] = [(spot.x + spot.w / 2) * unit, y + (spot.y + spot.h / 2) * unit, 3 * unit];
      if (bay.dial) { seen.round += 1; expect(Math.hypot(x + dx - bay.dial.x, dy - bay.dial.y) + r, `${girl} ${place} ${w}`).toBeLessThan(bay.dial.r); }
      else { seen.flat += 1; expect(dy - r, `${girl} ${place} ${w}`).toBeGreaterThan(bay.head.y + bay.head.h); }
      // Pushed in from the edge it would lie on her hair, so it has to be on her other side by then.
      const [hx, hy] = station.actor.girl.room(station.actor.girl.headPoint(0, 0));
      expect(Math.hypot(spot.x + spot.w / 2 - hx, spot.y + spot.h / 2 - hy), `${girl} ${place} ${w}`).toBeGreaterThan(20);
      if (Math.abs(spot.x - before) > 14) hops += 1;
      if (station.actor.dir !== dir) turns += 1;
      [before, dir] = [spot.x, station.actor.dir];
    }
    // It goes to the other side of her once on every way through the dial, and not whenever she nods.
    if (bay.dial) expect(hops, `${girl} ${place}`).toBeLessThan(turns * 1.4 + 2);
  }
  expect(Math.min(seen.round, seen.flat)).toBeGreaterThan(0);
});

test("whoever comes to the board while it opens, or goes while it closes, travels with its paper", () => {
  const band = (top: number) => ({ left: 0, right: 800, top, first: top + 40, last: 560, foot: 600 });
  const helper = body(2, { y: 300, unit: 0.4 });
  const { stage, inside } = openWith([body(1)], { bands: [band(50)] });
  const chart = (stage as unknown as { chart: { bands: { items: Map<string, { at: { now: number[] } }> } } }).chart;
  /** How far she stands below the line 现在. */
  const below = () => inside.bodies.items.get("agent-2")!.at.now[1] - chart.bands.items.get("0")!.at.now[2];
  const pass = (seen: number) => {
    const line = new Set<number>();
    for (let picture = 0; picture < 12; picture += 1) {
      vi.advanceTimersByTime(1000 / 60);
      expect(below()).toBeCloseTo(seen, 4);
      line.add(chart.bands.items.get("0")!.at.now[2]);
    }
    expect(line.size).toBeGreaterThan(8);
  };
  stage.take(orders([body(1), helper], { bands: [band(350)] }));
  pass(-50);
  vi.advanceTimersByTime(1_000);
  stage.take(orders([body(1)], { bands: [band(50)] }));
  pass(-50);
  stage.close();
});

test("paint that fades by a hair moves nobody", () => {
  const { stage, inside } = openWith([body(1, { finish: 0.5 })]);
  stage.take(orders([body(1, { finish: 0.495 })]));
  vi.advanceTimersByTime(40);
  expect(inside.bodies.arrived).toBe(true);
  stage.take(orders([body(1, { finish: 0.4 })]));
  vi.advanceTimersByTime(40);
  expect(inside.bodies.arrived).toBe(false);
  stage.close();
});

test("a picture that stays shows at once what is done, whatever would have moved first", () => {
  const known = { path: "", lines: [{ kind: "output", text: "known" }], more: false } as const;
  const scenes: [Act, Partial<Extract<Body["does"], { kind: "work" }>>, string][] = [
    [act("think"), { asked: "please fix it" }, "please fix it"],
    [act("think"), { before: act("edit", { step: "edit 0", running: false }), text: excerpt({ lines: rows(9) }) }, "row 8"],
    [act("say", { running: false }), { before: act("run", { step: "run 0", running: false }), text: known }, "known"],
    [act("read", { path: "src/a.ts" }), {}, "  a.ts"],
    [act("read", { subject: "needle" }), {}, "needle"],
    [act("read", { running: false }), { text: known }, "known"],
    [act("run"), { text: excerpt({ lines: [{ kind: "command", text: "npm test" }] }) }, "$ npm test"],
    [act("run", { running: false, failed: true }), { text: known }, "known"],
    [act("edit"), { text: excerpt({ lines: rows(9) }) }, "row 8"],
    [act("web", { subject: "needle" }), {}, "needle"],
    [act("web", { running: false }), { text: known }, "known"],
    [act("team"), { text: excerpt({ lines: [{ kind: "prose", text: "Run the tests." }] }) }, "Run the tests."],
    [act("plea"), { text: excerpt({ lines: [{ kind: "command", text: "rm -rf build" }] }) }, "允许吗？"],
  ];
  const window = { x: 100, y: 0, w: 600, h: 300 };
  const work = (deed: Act, more: object): Body["does"] => ({ kind: "work", act: deed, before: null, text: excerpt(), earlier: [], asked: "", turn: "one", fresh: true, ...more });
  const greet = vi.spyOn(Station.prototype, "greet");
  // With reduced motion, without a graphics card, and where the wish for less motion comes in the middle of her greeting.
  for (const way of ["still", "plain", "halts"]) for (const [deed, more, seen] of scenes) {
    const { stage, inside, failed } = stageOn(new Shelf());
    const still = way === "still";
    stage.take(orders([], { still }));
    // It is open now. On a plain canvas nothing ever moves, whatever the page says.
    if (way !== "plain") inside.plain = null;
    stage.take(orders([body(1, { window })], { still }));
    vi.advanceTimersByTime(100);
    stage.take(orders([body(1, { window, does: work(deed, more) })], { still }));
    vi.advanceTimersByTime(way === "halts" ? 500 : 100);
    const { station } = inside.players.get("agent-1")!;
    // She takes no time to read a letter that nobody sees flying in.
    expect(greet, way).toHaveBeenCalledTimes(way === "halts" ? 1 : 0);
    greet.mockClear();
    if (way === "halts") {
      // A question to the user does not wait for that.
      expect(station.actor.pose).toBe(deed.doing === "plea" ? "plea" : "listen");
      stage.take(orders([body(1, { window, does: work(deed, more) })], { still: true }));
      vi.advanceTimersByTime(100);
    }
    const name = `${way} ${deed.doing} ${seen}`;
    expect(station.screen.open, name).toBe(1);
    expect(station.pace, name).not.toBe("quick");
    expect(windowOf(station)(), name).toContain(seen);
    // The end of the turn is the picture after it: the window is gone, and she holds up the answer.
    stage.take(orders([body(1, { window, does: { kind: "idle", rest: "answer", ended: "ok" } })], { still: true }));
    vi.advanceTimersByTime(100);
    expect([station.screen.open, station.ending, station.actor.pose], name).toEqual([0, false, "show"]);
    expect(failed).not.toHaveBeenCalled();
    stage.close();
  }
});

test("a window that gets more room in a picture that stays shows more at once, with the cursor in its place", () => {
  const lines = [{ kind: "del", text: "old" }, { kind: "add", text: "one" }, { kind: "add", text: "two" }, { kind: "text", text: "}" }] as const;
  const deeds: [Act, Excerpt, string][] = [
    [act("edit", { path: "a.ts", lines: { added: 2, removed: 1 } }), excerpt({ path: "a.ts", lines: [...lines] }), "one"],
    [act("plea"), excerpt({ lines: [{ kind: "command", text: "rm -rf build" }] }), "允许吗？"],
  ];
  for (const [deed, text, want] of deeds) {
    const small = { ...PLACE, h: 70 };
    const { stage, station } = openWith([body(1, { does: work(deed, { text }), window: small })], { still: true });
    expect(heightOf(station()), deed.doing).toBeLessThanOrEqual(70);
    const before = cursorOf(station()).y;
    stage.take(orders([body(1, { does: work(deed, { text }), window: PLACE })], { still: true }));
    vi.advanceTimersByTime(100);
    expect(heightOf(station()), deed.doing).toBeGreaterThan(90);
    expect(cursorOf(station()).y, deed.doing).toBeGreaterThan(before);
    // The size is asked for before the picture is looked at with another pen.
    expect(windowOf(station(), 600, 300)(), deed.doing).toContain(want);
    expect(cursorOf(station()).blinks, deed.doing).toBe(false);
    stage.close();
  }
});

test("a clock goes on in a picture that stays, and what takes no time asks for no other picture", () => {
  const { stage, inside } = stageOn(new Shelf());
  const does = (deed: Act): Body["does"] => ({ kind: "work", act: deed, before: null, text: excerpt(), earlier: [], asked: "", turn: "one", fresh: false });
  const window = { x: 100, y: 0, w: 600, h: 300 };
  stage.take(orders([body(1, { window, does: does(act("read", { path: "src/a.ts", began: NOW })) }), body(2, { window, does: does(act("edit", { path: "src/a.ts", began: NOW })) })]));
  vi.advanceTimersByTime(8_500);
  const [reads, edits] = ["agent-1", "agent-2"].map((key) => inside.players.get(key)!);
  expect(Math.floor(reads.station.screen.lasts)).toBe(8);
  expect(windowOf(reads.station)()).toContain("0:08");
  expect(edits.due).toBe(Infinity);
  stage.close();
});

test("in a picture that stays every clock goes with the full seconds of the page, and its window grows with the minutes", () => {
  const { stage, station } = openWith([], { still: true });
  // Whenever a step has begun, its clock is looked at once in every second.
  const begun = [0, 1, 100, 500, 900].map((ms) => Date.now() - Date.now() % 1000 + ms);
  stage.take(orders(begun.map((began, i) => body(i + 1, { window: PLACE, does: work(act("run", { began })) })), { still: true }));
  const looks = begun.map((_, i) => vi.spyOn(station(`agent-${i + 1}`), "fit"));
  vi.advanceTimersByTime(1000 - Date.now() % 1000 + 40);
  looks.forEach((look) => look.mockClear());
  const high = heightOf(station());
  for (let second = 0; second < 130; second += 1) {
    const now = Date.now() - Date.now() % 1000;
    begun.forEach((began, i) => expect(station(`agent-${i + 1}`).screen.lasts, `${began % 1000} ${second}`).toBe(Math.max(0, (now - began) / 1000)));
    vi.advanceTimersByTime(1000);
  }
  for (const look of looks) expect(look).toHaveBeenCalledTimes(130);
  begun.forEach((_, i) => {
    const own = station(`agent-${i + 1}`);
    expect(heightOf(own)).toBeGreaterThan(high);
    // All of the third minute has its room.
    expect(heightOf(own)).toBe((own.screen as unknown as { needs: (time: number) => number }).needs(own.time));
  });
  stage.close();
});

test("a light line is drawn only round somebody who is as dark as the ground", () => {
  const girls: GirlId[] = ["claude", "codex", "opencode", "deepseek", "antigravity"];
  const lined = (palette: Palette) => {
    const shelf = new Shelf();
    const press = vi.spyOn(shelf, "press") as unknown as { mock: { calls: Parameters<Drawing["press"]>[] } };
    const { stage } = stageOn(shelf);
    stage.take(orders(girls.map((girl, place) => body(place, { girl, unit: place === 2 ? 0.4 : 1 })), { palette }));
    vi.advanceTimersByTime(100);
    stage.close();
    return new Set(press.mock.calls.filter(([, , , , , look]) => look.rim).map(([, girl]) => girl.look.id));
  };
  expect([...lined({ ...PALETTE, light: false, bg: "#0e1218", fg: "#eceff4" })]).toEqual(["opencode"]);
  expect([...lined({ ...PALETTE, fg: "#101010" })]).toEqual([]);
});

test("whoever cannot draw says so, and so does a worker that never answers", async () => {
  const { stage, failed } = stageOn(new Shelf());
  stage.take(orders([null as never]));
  expect(failed).toHaveBeenCalledTimes(1);
  stage.close();

  // A card that is taken away while the page opens is no mistake, unless it stays away while somebody looks at the page.
  for (const back of [true, false]) {
    const { stage, inside, ready, failed } = stageOn(new Shelf());
    const { plain } = inside;
    inside.plain = null;
    const canvas = document.createElement("canvas");
    canvas.getContext = (() => new Proxy({}, { get: (_, name) => () => name === "isContextLost" ? true : null })) as never;
    Object.assign(stage, { canvas });
    stage.take(orders([body(1)]));
    vi.advanceTimersByTime(10_000);
    expect([ready.mock.calls.length, failed.mock.calls.length]).toEqual([0, 0]);
    if (back) {
      inside.plain = plain;
      (stage as unknown as { onRestored: () => void }).onRestored();
    }
    vi.advanceTimersByTime(10_000);
    expect([ready.mock.calls.length, failed.mock.calls.length]).toEqual(back ? [1, 0] : [0, 1]);
    stage.close();
  }

  const end = vi.fn();
  vi.stubGlobal("Worker", class { postMessage() {} terminate() { end(); } });
  const silent = vi.fn();
  const canvas = Object.assign(document.createElement("canvas"), { transferControlToOffscreen: () => ({}) });
  const link = openStage(canvas as HTMLCanvasElement, { ready() {}, failed: silent }, "worker", false);
  vi.advanceTimersByTime(5_000);
  expect(silent).not.toHaveBeenCalled();
  vi.advanceTimersByTime(30_000);
  expect(silent).toHaveBeenCalledTimes(1);
  link.close();
  expect(end).toHaveBeenCalledTimes(1);
});

test("a page that scrolls by itself moves nobody in the window, and one that becomes higher is no reason to jump", () => {
  const { stage, inside } = stageOn(new Shelf());
  stage.take(orders([]));
  inside.plain = null;
  const window = { x: 100, y: 90, w: 300, h: 80 };
  const places = () => [...inside.bodies.items.values()].map(({ at }) => [at.now[1], at.now[5]]);
  stage.take(orders([body(1, { y: 500, window: { ...window, y: 390 } }), body(2)], { h: 900 }));
  vi.advanceTimersByTime(1_000);
  const before = places();
  // Scrolled by 300: the page of the opened agent begins there, and agent 2 is not on it.
  stage.take(orders([body(1, { window })], { lift: 300 }));
  expect(places()).toEqual(before);
  vi.advanceTimersByTime(100);
  expect(places()).toEqual(before);
  stage.take(orders([body(1, { y: 700 })], { h: 1_200, lift: 300 }));
  vi.advanceTimersByTime(200);
  const [[y]] = places();
  expect(y).toBeGreaterThan(500);
  expect(y).toBeLessThan(1_000);
  stage.close();
});

test("where nothing moves, orders neither use up the pictures nor change what somebody does", () => {
  const shelf = new Shelf();
  const { stage, inside, failed } = stageOn(shelf);
  const poses = () => [...inside.players.values()].map(({ station }) => station.actor.pose);
  stage.take(orders([body(1), body(2), body(3)]));
  vi.advanceTimersByTime(100);
  const before = poses();
  for (let i = 0; i < 30; i += 1) {
    stage.take(orders([body(1), body(2, { attention: i % 2 ? "seen" : "" }), body(3)]));
    vi.advanceTimersByTime(100);
  }
  expect(failed).not.toHaveBeenCalled();
  expect(shelf.held).toBe(3);
  expect([poses()[0], poses()[2]]).toEqual([before[0], before[2]]);

  // A new message clears the window of what was done for the one before.
  const window = { x: 100, y: 0, w: 400, h: 180 };
  const work = (turn: string, asked: string, before_: Act | null) => body(1, { window, does: { kind: "work", act: act("think", { step: `after ${turn}`, running: false }), before: before_, text: excerpt({ lines: rows(2) }), earlier: [], asked, turn, fresh: false } });
  const screen = () => inside.players.get("agent-1")!.station.screen;
  stage.take(orders([work("one", "", act("edit", { running: false }))]));
  expect(screen().act?.step).toBe("edit 1");
  stage.take(orders([work("two", "and now this", null)]));
  expect(screen().act?.step).toBe("asked");
  expect(screen().goal).toBe(1);

  // The host has been silent for ten seconds, and how long the command has been running since then nobody knows.
  const now = Math.floor(Date.now() / 1000) * 1000;
  const running = body(1, { window, does: { kind: "work", act: act("run", { began: now - 60_000 }), before: null, text: excerpt(), earlier: [], asked: "", turn: "two", fresh: false } });
  stage.take(orders([running], { asOf: now - 10_000 }));
  expect(screen().lasts).toBe(50);
  stage.close();
});

test("neighbours keep apart in lanes of any width, as large as there is room for, and still with a choice of what to do", () => {
  const known: [GirlId, number][] = [["claude", 0], ["codex", 0], ["opencode", 0], ["deepseek", 0], ["antigravity", 0]];
  // The empty corners of what is painted reach further than the paint, by up to three units. Hair and tails stay off the line, and from the wider lanes on the corners do too.
  for (const [lane, most] of [[49, 3], [53, 1], [58, 1], [64, 0], [72, 0]]) for (const [id, place] of known) {
    const look = lookOf(id);
    const { size } = roomIn(look, lane);
    const who = `${id} ${place} in ${lane}`;
    // Whoever sits at a desk is larger, and keeps more of her size also when she is the smallest.
    expect(size, who).toBeGreaterThanOrEqual(look.half ? 0.68 : 0.77);
    expect(size, who).toBeLessThanOrEqual(1);
    const poses = { rest: new Set<string>(), sleep: new Set<string>(), answer: new Set<string>() };
    const watch = (station: Station, rest: "rest" | "sleep" | "answer", seconds: number, failed = false) => {
      station.lane = lane;
      station.relax(rest, "", failed);
      station.settle(5);
      for (let t = 0; t < seconds; t += 2) {
        station.settle(2);
        const { free, age, pose, girl } = station.actor;
        if (!free || age < 3 || pose === "stretch") continue;
        poses[rest].add(pose);
        expect(Math.abs(station.aside), `${who} ${pose}`).toBeLessThanOrEqual(5);
        // As far as the corners of what is painted reach, with what she holds.
        // Of a girl at a desk that would be hair that nobody sees; that her measure holds all of her paint is shown by proof.mjs.
        const reach = girl.desk ? girl.across() : girl.parts().flatMap(({ mesh: { out } }) => [...out].filter((_, i) => i % 2 === 0));
        const across = reach.map((x) => (girl.x + girl.m * x - station.aside) * size);
        expect(Math.max(-Math.min(...across), Math.max(...across)) - lane / 2, `${who} ${pose}`).toBeLessThanOrEqual(most);
      }
    };
    watch(new Station(look, 1), "rest", 200);
    for (let seed = 0; seed < 6; seed += 1) watch(new Station(look, seed), "sleep", 2);
    for (const failed of [false, true]) watch(new Station(look, 1), "answer", 2, failed);
    expect(poses.rest.size, who).toBeGreaterThanOrEqual(3);
    expect(poses.sleep.size, who).toBeGreaterThanOrEqual(2);
  }
  // From 70 units on nobody is measured for her size any more, because then it is the usual one for all; a girl at a desk needs 81.
  for (const [id, place] of known) expect(roomIn(lookOf(id), lookOf(id).half ? 80.99 : 69.9).size, `${id} ${place}`).toBe(1);
  // Whoever is slim does not become smaller for the sake of the others.
  expect(roomIn(lookOf("claude"), 64).size).toBeGreaterThan(roomIn(lookOf("codex"), 64).size + 0.02);
  // On the page she has that size, and where nobody stands beside her the usual one.
  const { stage, inside } = openWith([body(1, { girl: "deepseek", lane: 49 }), body(2, { girl: "deepseek" })]);
  const [narrow, alone] = ["agent-1", "agent-2"].map((key) => inside.players.get(key)!);
  expect(narrow.unit).toBeCloseTo(roomIn(narrow.station.look, 49).size);
  expect(narrow.unit).toBeLessThan(0.95);
  expect(alone.unit).toBe(1);
  stage.close();
});

test("a girl told the same thing twice does not start again", () => {
  const station = new Station(lookOf("claude"), 1);
  station.windowed = true;
  const order = act("edit", { step: "edit 1", lines: { added: 1, removed: 1 } });
  const text = excerpt({ path: "a.ts", lines: [{ kind: "add", text: "x" }, { kind: "del", text: "y" }] });
  const play = vi.spyOn(Actor.prototype, "play");
  station.work(order, text, null);
  for (let t = 0; t < 1; t += 1 / 30) station.update(1 / 30);
  expect(play).toHaveBeenCalledTimes(1);
  const pose = station.actor.pose;
  // More became known about the same step, and the order is told again.
  station.work({ ...order, running: false }, text, null);
  station.work(order, text, null);
  for (let t = 0; t < 1; t += 1 / 30) station.update(1 / 30);
  expect(play).toHaveBeenCalledTimes(1);
  expect(station.actor.pose).toBe(pose);
});

test("a finished turn cheers only if it went well", () => {
  for (const [ended, pose] of [["ok", "cheer"], ["bad", "sigh"], ["", ""]] as [Ended, string][]) {
    const station = new Station(lookOf("claude"), 0);
    station.work(act("edit", { step: "edit 1", running: false }), excerpt({ path: "a.ts", lines: [{ kind: "add", text: "x" }] }), null);
    station.settle(3);
    let news: Ended = "";
    station.finish(() => news, 1.2);
    station.relax("sleep");
    for (let t = 0; t < 0.5; t += 1 / 30) station.update(1 / 30);
    news = ended;
    const seen = new Set<string>();
    for (let t = 0; t < 14; t += 1 / 30) {
      station.update(1 / 30);
      seen.add(station.actor.pose);
    }
    expect([...seen].filter((item) => item === "cheer" || item === "sigh")).toEqual(pose ? [pose] : []);
    expect(station.asleep).toBe(true);
  }
});

test("nobody at rest ever looks like work", () => {
  const bot = {
    alias: "web", cliType: "claude", workingDir: "/work", status: "running", lastActiveText: "",
    lastAnswerCompletedAt: iso(NOW - 60_000),
  } as BotSummary;
  const life = new Observer().room(bot, { data: { now: iso(NOW), items: [] }, at: NOW }, { now: NOW, unread: false });
  const resident: Resident = { bot, name: "Web", place: 0, busy: false, unread: false, life };
  const guest: Guest = { resident, over: null };
  const plan = planRoom({ w: 1400, h: 800 }, { alias: "web", crew: crewOf(guest), share: 0.39, portrait: false, unfolded: false });
  const part = castRoom(guest, plan, "");
  expect(part.bodies).toHaveLength(1);
  const body = part.bodies![0];
  expect(body.window).toBeUndefined();
  expect(body.does).toMatchObject({ kind: "idle", rest: life.rest });

  // The stage applies that order; she must not stand there as if others worked for her.
  const station = new Station(lookOf("claude"), 0);
  station.windowed = Boolean(body.window);
  if (body.does.kind === "oversee") station.oversee();
  else if (body.does.kind === "idle") station.relax(body.does.rest);
  station.settle(4);
  expect(station.still).toBe(true);
  expect(station.screen.goal).toBe(0);
});

test("the cursor is in her window as soon as that is open, and without one it is nowhere on her floor", () => {
  const command = excerpt({ lines: [{ kind: "command", text: "npm test" }, ...rows(3, "output")] });
  const deeds: [Act, Excerpt][] = [
    [act("think", { running: false }), excerpt()], [act("say", { subject: "I run the tests." }), excerpt({ lines: [{ kind: "prose", text: "I run the tests." }] })],
    [act("read", { running: false }), excerpt({ lines: rows(3) })], [act("edit", { running: false }), excerpt({ lines: rows(3) })],
    [act("run", { began: NOW }), command], [act("run", { running: false, failed: true }), command], [act("web", { running: false }), excerpt()], [act("team"), excerpt()], [act("plea"), command],
  ];
  for (const windowed of [false, true]) for (const [deed, text] of deeds) for (const how of ["ok", "bad", "away"] as const) {
    pen();
    const station = turning();
    if (windowed) windowOf(station);
    const solid: number[] = [];
    /** Looks at every picture of so many seconds. */
    const watch = (seconds: number) => {
      for (let t = 0; t < seconds; t += 1 / 20) {
        station.now = NOW + 1000 * station.time;
        station.update(1 / 20);
        const brush = new Brush(new Batch(), new Runs({ runs() {}, write() {} }), PALETTE, () => null);
        // Her spinner is made of lines.
        brush.fill = (_x, y, _w, h, color) => { if (color === PALETTE.cursor) solid.push(y + h); };
        station.over(brush);
        station.under(brush, "work", 1);
        const { goal, open, tall } = station.screen as unknown as { goal: number; open: number; tall: number };
        for (const low of solid.splice(0)) seen.push([windowed && goal > 0, low < tall * open + 8]);
      }
    };
    const seen: [boolean, boolean][] = [];
    // She gets up from her seat, reads the letter if there is one, works, looks after others, and shows how it went, or her place is elsewhere from now on.
    if (how !== "bad") station.greet("please fix it");
    station.work(act("think", { running: false, step: "" }), excerpt(), null);
    watch(3);
    station.work(deed, text, null);
    watch(6);
    if (how === "away") station.portray(true);
    else {
      station.oversee();
      watch(4);
      station.finish(() => how, 0);
    }
    watch(6);
    expect(seen.filter((one) => one.includes(false)), `${windowed} ${deed.doing} ${how}`).toEqual([]);
    // Neither a thought nor a word opens a window that no letter and no step has opened.
    expect(seen.length > 0, `${windowed} ${deed.doing} ${how}`).toBe(windowed && (how !== "bad" || !/think|say/.test(deed.doing)));
  }
});

test("what she sits on is seen until she gets up", () => {
  /** Whether she sits, and how much is to be seen of her seat. */
  const seat = (station: Station) => {
    let seen = 0;
    const brush = new Brush(new Batch(), new Runs({ runs() {}, write() {} }), PALETTE, () => null);
    brush.fill = (_x, _y, _w, _h, _color, alpha = 1) => { seen = alpha; };
    station.under(brush, "rest", 1);
    return [/^si/.test(station.actor.pose), seen];
  };
  const resting = (girl: GirlId, seed = 0, look = smallOf(girl)) => {
    const station = new Station(look, seed);
    station.relax("rest");
    station.settle(6);
    return station;
  };
  const seats = Array.from({ length: 6 }, (_, seed) => seat(resting("codex", seed)));
  for (const [sits, seen] of seats) expect(seen).toBe(sits ? 1 : 0);
  expect(seats.flat()).toContain(true);
  expect(seat(resting("antigravity"))).toEqual([false, 0]);
  // Behind her desk she needs none.
  for (const girl of ["claude", "codex", "opencode", "deepseek", "antigravity"] as const) for (let seed = 0; seed < 6; seed += 1) expect(seat(resting(girl, seed, lookOf(girl)))[1]).toBe(0);
  // Work does not take it away under her.
  const station = turning("opencode", smallOf("opencode"));
  expect(seat(station)).toEqual([true, 1]);
  station.oversee();
  let waited = 0;
  for (let t = 0; t < 2; t += 1 / 20) {
    station.update(1 / 20);
    const [sits, seen] = seat(station);
    if (sits) { waited += 1; expect(seen).toBe(1); }
  }
  expect(waited).toBeGreaterThan(2);
  expect(seat(station)).toEqual([false, 0]);
});

test("what stands at the mark of an answer says what it is about, and nothing covers it", () => {
  pen();
  const PLATE = 600;
  const notes = (more: Partial<Stem>, last: number, y = last) => {
    const runs = new Runs({ runs() {}, write() {} });
    const texts = new Map<unknown, string>();
    const line = runs.line.bind(runs);
    runs.line = (pieces, voice) => { const run = line(pieces, voice); texts.set(run, pieces.map(({ text }) => text).join("")); return run; };
    const chart = new Chart();
    chart.set(orders([], { bands: [{ left: 0, right: 800, top: 100, first: 200, last, foot: PLATE }], stems: [{ key: "a", band: 0, x: 400, w: 90, y, tone: "work", about: "上次回复", label: "3天前", name: "网关", ...more }] }), 0, true);
    chart.move(1);
    const batch = new Batch();
    const said: { text: string; from: number; to: number }[] = [];
    batch.run = ((run: Run, _x: number, top: number) => { said.push({ text: texts.get(run) ?? "", from: top, to: top + run.h }); return batch; }) as unknown as Batch["run"];
    chart.notes(batch, runs, PALETTE, 1);
    const all = said.sort((one, other) => one.from - other.from);
    for (const [i, one] of all.entries()) {
      // The empty edges of two lines may touch, and nothing reaches over the mark or into the plate.
      if (i) expect(one.from).toBeGreaterThanOrEqual(all[i - 1].to - 4);
      expect(one.to <= y || one.from >= y, one.text).toBe(true);
      expect(one.to).toBeLessThanOrEqual(PLATE);
    }
    return all.map(({ text, to }) => `${text} ${to <= y ? "above" : "below"}`);
  };
  const [low, high] = [PLATE - 25, PLATE - 42];
  // Her name only where the plan has left room for it, for the plates are far below then.
  expect(notes({ tone: "rest" }, low)).toEqual(["3天前 below"]);
  expect(notes({ tone: "rest" }, high)).toEqual(["网关 below", "3天前 below"]);
  // Whoever is at work does not stand there, and nobody has to wonder what the time is about.
  expect(notes({ up: 100 }, high, 300)).toEqual(["上次回复 below", "3天前 below"]);
  expect(notes({ up: 100 }, low)).toEqual(["上次回复 above", "3天前 above"]);
  expect(notes({ up: 100, news: true }, low)).toEqual(["新回复 above", "3天前 below"]);
});

test("as long as nobody knows how full the context is there is neither a scale nor a hand", () => {
  pen();
  const drawn = (share: number) => {
    const chart = new Chart();
    chart.set(orders([], { gauges: [{ key: "a", x: 200, y: 200, r: 100, share, tone: "work" }] }), 0, true);
    chart.move(1);
    const batch = new Batch();
    const line = vi.spyOn(batch, "line");
    chart.draw(batch, new Runs({ runs() {}, write() {} }), PALETTE, 1, 800);
    return line.mock.calls.filter(([, , , , color]) => color === ink(PALETTE.cursor)).length + (line.mock.calls.length > 0 ? 1 : 0);
  };
  expect([drawn(-1), drawn(0), drawn(0.4)]).toEqual([0, 2, 2]);
});

test("Gliding arrives exactly at its goal and is not started again by the same orders", () => {
  const gliding = new Gliding<{ key: string; x: number; y: number }>(({ x, y }) => [x, y]);
  const item = { key: "a", x: 10, y: 20 };
  gliding.set([item], 0, false);
  expect(gliding.move(GLIDE / 2)).toBe(true);
  const midway = gliding.items.get("a")!.at.now[2];
  expect(midway).toBeGreaterThan(0);
  expect(midway).toBeLessThan(1);
  gliding.set([{ ...item }], GLIDE / 2 + 50, false);
  expect(gliding.move(GLIDE)).toBe(true);
  expect(gliding.arrived).toBe(true);
  expect(gliding.items.get("a")!.at.now).toEqual([10, 20, 1]);
  expect(gliding.move(GLIDE + 1_000)).toBe(false);
  // Whoever leaves fades out and is forgotten.
  gliding.set([], GLIDE + 1_000, false);
  gliding.move(GLIDE + 1_000 + GLIDE);
  expect(gliding.items.size).toBe(0);
  expect(gliding.arrived).toBe(true);

  // The same for one value on its way.
  const glide = new Glide([0, 0]);
  glide.aim([7, 9], 100, false);
  glide.move(100 + GLIDE / 2);
  expect(glide.now[0]).toBeGreaterThan(0);
  expect(glide.now[0]).toBeLessThan(7);
  glide.aim([7, 9], 100 + GLIDE / 2 + 50, false);
  glide.move(100 + GLIDE);
  expect(glide.now).toEqual([7, 9]);
  expect(glide.arrived).toBe(true);
  glide.aim([1, 2], 0, true);
  expect(glide.now).toEqual([1, 2]);
  expect(glide.arrived).toBe(true);
});

test("Governor goes down when quick pictures come late, and tries a better level again less and less often", () => {
  let time = 0;
  vi.spyOn(performance, "now").mockImplementation(() => time);
  /** So many pictures on a computer that needs `ms` for each of them. */
  const draw = (governor: Governor, count: number, ms: number) => {
    for (let i = 0; i < count; i += 1) {
      const wanted = governor.quick * 0.7;
      time += Math.max(ms, governor.quick);
      governor.watch(Math.max(ms, governor.quick) - wanted, 2);
    }
  };
  const governor = new Governor();
  draw(governor, 24, 50);
  expect(governor.quick).toBeGreaterThan(1000 / 60 + 0.01);
  draw(governor, 48, 50);
  expect(governor.resolution).toBeLessThan(1);
  // A computer that stays slow, for eight hours of movement: every try costs it a second of late pictures.
  let tries = 0;
  let last = governor.level;
  const end = time + 8 * 60 * 60 * 1_000;
  while (time < end) {
    draw(governor, 1, 50);
    if (governor.level < last) tries += 1;
    last = governor.level;
  }
  expect(tries).toBeGreaterThan(0);
  expect(tries).toBeLessThan(24);

  // One picture that takes for ever, as the first ones do, says nothing about a computer.
  const quick = new Governor();
  for (let i = 0; i < 40; i += 1) {
    quick.watch(i % 4 ? 5 : 230, i % 4 ? 2 : 230);
    expect(quick.level).toBe(0);
  }
});

test("a stray dt, also zero or very long, never puts NaN or infinity into a trace", () => {
  const doings: Doing[] = ["think", "read", "edit", "run", "web", "team", "say", "plea"];
  const rests = ["rest", "sleep", "away", "answer"] as const;
  const fields = ["", "name", "password"] as const;
  const endings = ["", "ok", "bad"] as const;
  for (const [index, id] of (["claude", "codex", "opencode", "deepseek", "antigravity"] as const).entries()) {
    const next = random(17 + index * 101);
    const station = new Station(lookOf(id), index + 1);
    station.windowed = true;
    station.walk = [-12, 12];
    for (let step = 0; step < 60; step += 1) {
      const roll = next();
      if (roll < 0.5) {
        const doing = doings[Math.floor(next() * doings.length)];
        station.work(
          act(doing, { step: `${doing} ${step}`, began: NOW - next() * 40_000, running: next() < 0.6, failed: next() < 0.2, lines: next() < 0.5 ? { added: 2, removed: 1 } : null, took: next() * 30 }),
          excerpt({ path: step % 3 ? "a.ts" : "", lines: step % 2 ? [{ kind: "add", text: "x" }] : [], more: step % 5 === 0 }),
          next() < 0.3 ? act("read", { step: `before ${step}` }) : null,
        );
      } else if (roll < 0.62) station.relax(rests[Math.floor(next() * rests.length)], next() < 0.2 ? "seen" : "");
      else if (roll < 0.72) station.greet("please fix it");
      else if (roll < 0.8) station.finish(() => endings[Math.floor(next() * endings.length)], next() * 2);
      else if (roll < 0.86) station.oversee();
      else if (roll < 0.92) station.portray(next() < 0.5);
      else if (roll < 0.96) station.attend(fields[Math.floor(next() * fields.length)], next() < 0.3, [next() * 200 - 100, next() * 80 - 40]);
      const dt = step === 10 ? 0 : step === 45 ? 12 : 0.001 + next() * 1.5;
      station.update(dt);
      const numbers: number[] = [];
      station.trace(numbers);
      station.actor.girl.trace(numbers);
      const bad = numbers.filter((value) => !Number.isFinite(value));
      expect(bad, `${id} step ${step} dt ${dt}`).toEqual([]);
    }
  }
});
