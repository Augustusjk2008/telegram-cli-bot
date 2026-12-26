import { expect, test } from "vitest";
import type { ChatLife, HelperLife, RoomLife } from "../house/activity";
import {
  castList, castRoom, castWall, chatKey, crewOf, guestOf, helperDoes, helperKey, levelsOf, plateTone, shownBy, type Guest, type Work,
} from "../house/casting";
import { planList, planRoom, planWall } from "../house/plan";
import { NOTHING } from "../house/stage/text";
import type { BotSummary } from "../services/types";
import { roomLine, stateOf, summary, type Resident } from "../house/words";

const NOW = Date.parse("2026-01-01T12:00:00Z");
const iso = (time: number) => new Date(time).toISOString();

const deed = (more: Partial<ChatLife> = {}) => ({
  doing: "think" as const, step: "", began: 0, took: 0, running: false, failed: false, subject: "", path: "", lines: null,
  headline: "", before: null, text: NOTHING, ...more,
});
const chatLife = (id: string, more: Partial<ChatLife> = {}): ChatLife => ({
  ...deed(), id, title: "", girl: "claude", cli: "claude", said: "", steps: [], earlier: [], asked: "", since: 0, turn: "", ...more,
});
const helperLife = (key: string, status: HelperLife["status"], more: Partial<HelperLife> = {}): HelperLife => ({
  ...deed(), key, name: key, tier: "低档", cli: "claude", status, girl: "claude", place: 1, since: 0, ...more,
});
const lifeOf = (more: Partial<RoomLife> = {}): RoomLife => ({
  girl: "claude", chats: [], helpers: [], vague: false, rest: "rest", ended: "", ...more,
});
const botOf = (alias: string): BotSummary => ({
  alias, cliType: "claude", workingDir: "/work", status: "running", lastActiveText: "",
  lastAnswerCompletedAt: iso(NOW - 600_000),
} as BotSummary);
const residentOf = (alias: string, { place = 0, busy = false, unread = false, ...more }: Partial<RoomLife> & { place?: number; busy?: boolean; unread?: boolean } = {}): Resident => ({
  bot: botOf(alias), name: alias, place, busy, unread, life: lifeOf(more),
});
const wishes = (phone = false) => ({ now: NOW, pointed: "", noticed: "", fits: () => true, phone });

test("every agent and helper has a key of its own, and whoever begins to work keeps it", () => {
  const web = residentOf("web", { place: 1 });
  const api = residentOf("api", { place: 2 });
  const quietPlan = planWall({ w: 1400, h: 800 }, 2, []);
  const quiet = castWall([web, api], new Map(), quietPlan, wishes());
  const quietKeys = quiet.bodies!.map(({ key }) => key);
  expect(quietKeys).toHaveLength(2);
  expect(new Set(quietKeys).size).toBe(2);
  expect(quietKeys).toEqual(expect.arrayContaining(["web", "api"]));
  expect(quiet.stems!.map(({ key }) => key)).toEqual(["web", "api"]);

  const chat = chatLife("main", { doing: "run", step: "r1", subject: "npm test", headline: "npm test", running: true });
  const helper = helperLife("task-1", "working", { name: "helper" });
  const working = residentOf("web", { place: 1, busy: true, chats: [chat], helpers: [helper] });
  const guest: Guest = { resident: working, over: null };
  const plan = planWall({ w: 1400, h: 800 }, 2, [{ alias: "web", ...crewOf(guest) }]);
  const wall = castWall([working, api], new Map([["web", guest]]), plan, wishes());
  const keys = wall.bodies!.map(({ key }) => key);
  expect(new Set(keys).size).toBe(keys.length);
  const before = quiet.bodies!.find((body) => body.key === "web")!;
  const after = wall.bodies!.find((body) => body.key === "web")!;
  expect(after.key).toBe(before.key);
  const bay = plan.bays.find(({ alias }) => alias === "web")!;
  expect(after).toMatchObject({ x: bay.girl.x, y: bay.girl.y, does: { kind: "work" } });
  expect(keys).toContain(helperKey("web", helper));

  // The list beside an opened agent and her bay live in the same sheet, with keys that do not meet.
  const roomPlan = planRoom({ w: 1400, h: 800 }, { alias: "web", crew: crewOf(guest), share: 0.39, portrait: false, unfolded: false });
  const together = [
    ...castList([working, api], planList(800, [{ count: 2, news: false }]), "web", NOW).bodies!,
    ...castRoom(guest, roomPlan, "").bodies!,
  ].map(({ key }) => key);
  expect(new Set(together).size).toBe(together.length);
  expect(together).toContain("web/list");
  expect(together).toContain("web");
});

test("on the wall everybody knows how wide her lane is, on a phone as well, and nowhere else is there one", () => {
  const some = Array.from({ length: 22 }, (_, place) => residentOf(`a${place}`, { place }));
  for (const [w, h] of [[1707, 760], [390, 780], [320, 560]]) {
    const plan = planWall({ w, h }, some.length, []);
    const { bodies = [] } = castWall(some, new Map(), plan, wishes(w < 600));
    expect(bodies.map(({ x, unit, lane }) => [x, lane! * unit])).toEqual(plan.lanes.map(({ x, w: wide }) => [Math.round(x), expect.closeTo(wide, 6)]));
  }
  const guest: Guest = { resident: residentOf("a0", { busy: true, chats: [chatLife("main", { running: true })] }), over: null };
  const plan = planWall({ w: 1400, h: 800 }, 1, [{ alias: "a0", ...crewOf(guest) }]);
  expect(castWall([guest.resident], new Map([["a0", guest]]), plan, wishes()).bodies!.every(({ lane }) => lane === undefined)).toBe(true);
});

test("helpers stand in the rows of their agent, with the agent they came from", () => {
  const main = chatLife("main", { doing: "run", step: "r1", subject: "npm test", headline: "npm test", running: true });
  const other = chatLife("ses_1", { doing: "read", step: "r2", subject: "a.ts", headline: "a.ts", running: true });
  const working = helperLife("task-1", "working", {
    name: "helper", girl: "codex", cli: "codex", doing: "read", step: "h1", subject: "b.ts", headline: "b.ts", running: true,
  });
  const finished = helperLife("task-2", "done", { name: "finished" });
  const resident = residentOf("web", { busy: true, chats: [main, other], helpers: [working, finished] });
  const guest: Guest = { resident, over: null };
  const crew = crewOf(guest);
  expect(crew).toEqual({ own: true, said: false, others: 3 });
  const plan = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crew }]);
  const bay = plan.bays[0];
  expect(bay.short).toBe(false);
  const bodies = castWall([resident], new Map([["web", guest]]), plan, wishes()).bodies!;
  expect(bodies).toHaveLength(1 + bay.rows.length);
  const rows = bodies.slice(1);
  expect(rows.map(({ key }) => key)).toEqual([chatKey("web", "ses_1"), helperKey("web", working), helperKey("web", finished)]);
  expect(rows[0].from).toBeUndefined();
  expect(rows[1]).toMatchObject({ from: "web", girl: "codex", does: { kind: "work" }, called: false });
  expect(rows[2]).toMatchObject({ from: "web", does: { kind: "done", ended: "ok" } });

  expect(helperDoes(helperLife("queued", "queued"))).toEqual({ kind: "idle", rest: "rest", ended: "" });
  expect(helperDoes(helperLife("failed", "failed"))).toEqual({ kind: "done", ended: "bad" });
  expect(helperDoes(helperLife("cancelled", "cancelled"))).toEqual({ kind: "done", ended: "" });
});

test("while another chat waits for an answer the plate says so, and the tape is where that chat is told", () => {
  const works = chatLife("main", { doing: "run", step: "r1", subject: "npm test", headline: "npm test", running: true });
  const waits = chatLife("ses_1", { doing: "plea", step: "plea", subject: "rm -rf build", headline: "rm -rf build", running: true });
  const seen = (...chats: ChatLife[]) => {
    const resident = residentOf("web", { busy: true, chats });
    const guest: Guest = { resident, over: null };
    const plan = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crewOf(guest) }]);
    const wall = castWall([resident], new Map([["web", guest]]), plan, wishes());
    const roomPlan = planRoom({ w: 1707, h: 830 }, { alias: "web", crew: crewOf(guest), share: 0.39, portrait: false, unfolded: false });
    const closed = [wall, castRoom(guest, roomPlan, "")].map(({ grounds }) => grounds!.filter(({ tone }) => tone === "plea"));
    return { bay: plan.bays[0], roomBay: roomPlan.bay, plate: plateTone(guest), line: roomLine(resident), stem: wall.stems![0].tone, closed };
  };
  const beside = seen(works, waits);
  expect(beside).toMatchObject({ plate: "work", stem: "plea", line: { tone: "plea", subject: "rm -rf build" } });
  for (const [i, bay] of [beside.bay, beside.roomBay].entries()) {
    expect(beside.closed[i]).toHaveLength(1);
    expect(beside.closed[i][0].box).toMatchObject({ y: bay.rows[0].y, h: bay.rows[0].h });
  }
  const own = seen(waits, works);
  expect(own).toMatchObject({ plate: "plea", stem: "plea", line: { tone: "plea" } });
  for (const [i, bay] of [own.bay, own.roomBay].entries()) expect(own.closed[i]).toMatchObject([{ box: { y: bay.box.y, h: bay.box.h } }]);
  expect(seen(works).closed).toEqual([[], []]);
});

test("portraits are scrolled with the names beside them", () => {
  const residents = Array.from({ length: 40 }, (_, i) => residentOf(`a${i}`, { place: i }));
  const plan = planList(830, [{ count: 40, news: false }]);
  for (const top of [0, 137]) {
    const { bodies, grounds } = castList(residents, plan, "a35", NOW, top);
    expect(bodies!.map(({ within }) => within!.y)).toEqual(plan.lines.map(({ y }) => y - top + 1));
    expect(grounds).toMatchObject([{ box: { y: plan.lines[35].y - top } }]);
  }
});

test("hidden counts the rows that find no room", () => {
  const crowded = planWall({ w: 640, h: 480 }, 1, [{ alias: "web", own: true, said: true, others: 20 }]).bays[0];
  expect(crowded.hidden).toBeGreaterThan(0);
  expect(crowded.rows.length).toBeLessThan(20);
  expect(crowded.hidden).toBe(20 - crowded.rows.length);
  expect(crowded.more).not.toBeNull();

  const roomy = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", own: true, said: false, others: 3 }]).bays[0];
  expect(roomy.hidden).toBe(0);
  expect(roomy.rows).toHaveLength(3);
  expect(roomy.more).toBeNull();

  for (const [w, h] of [[320, 480], [640, 480], [860, 600], [1200, 830], [1707, 830], [3840, 2160]] as const) {
    for (const others of [0, 1, 2, 5, 10, 20]) {
      const bay = planWall({ w, h }, 1, [{ alias: "web", own: true, said: true, others }]).bays[0];
      expect(bay.rows.length + bay.hidden, `${w} × ${h}, ${others} others`).toBe(others);
      expect(Boolean(bay.more)).toBe(bay.hidden > 0);
    }
  }
});

test("a dial without a known context stays empty, not full", () => {
  const working = chatLife("main", { doing: "run", step: "r1", subject: "npm test", headline: "npm test", running: true });
  const gaugeOf = (chat: ChatLife) => {
    const resident = residentOf("web", { busy: true, chats: [chat] });
    const guest: Guest = { resident, over: null };
    const plan = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crewOf(guest) }]);
    const bay = plan.bays[0];
    expect(bay.dial).not.toBeNull();
    const part = castWall([resident], new Map([["web", guest]]), plan, wishes());
    return part.gauges!.find(({ key }) => key === "web")!;
  };
  const unknown = gaugeOf(working);
  expect(unknown.share).toBe(-1);
  expect(unknown.r).toBeGreaterThan(0);
  const known = gaugeOf({ ...working, usage: { percent: 42, used: "42k", window: "100k", model: "m" } });
  expect(known.share).toBeCloseTo(0.42, 9);
});

test("how work has ended is only told when it is known, or after a second in which nothing changes", () => {
  const chat = chatLife("main", { doing: "run", step: "r1", subject: "npm test" });
  const helper = helperLife("task-1", "working");
  let work: Work | undefined;
  const look = (resident: Resident, after: number) => {
    const found = guestOf(resident, work, NOW + after);
    work = found?.work;
    return found?.guest;
  };
  const working = residentOf("web", { busy: true, chats: [chat], helpers: [helper] });
  expect(look(working, 0)!.over).toBeNull();
  // The report already speaks of nothing but a helper that is through, the list of agents comes later: she is shown as she was, with her helpers.
  const nothing = residentOf("web", { busy: true, helpers: [helperLife("task-1", "done")] });
  for (const [idle, after] of [[nothing, 100], [residentOf("web"), 700]] as const) {
    const guest = look(idle, after)!;
    expect(guest).toEqual({ resident: working, over: null });
    expect(shownBy([idle], new Map([["web", guest]]))).toEqual([working]);
  }
  const over = residentOf("web", { ended: "ok" });
  expect(look(over, 800)).toMatchObject({ resident: over, over: { chats: [chat], helpers: [] } });
  expect(look(over, 5_300)!.over).toMatchObject({ chats: [chat] });
  expect(look(over, 5_500)).toBeUndefined();

  // Nobody says how it went: the host may have forgotten the work.
  look(working, 10_000);
  expect(look(nothing, 10_100)!.over).toBeNull();
  expect(look(nothing, 11_050)!.over).toBeNull();
  expect(look(nothing, 11_150)!.over).toMatchObject({ chats: [chat], helpers: [] });
  expect(look(nothing, 15_700)!.over).toMatchObject({ chats: [chat] });
  expect(look(residentOf("web"), 15_800)).toBeUndefined();

  // Work that goes on within that second has never been away.
  look(working, 20_000);
  look(nothing, 20_100);
  expect(look(working, 20_900)).toEqual({ resident: working, over: null });
  expect(look(nothing, 21_500)!.over).toBeNull();

  // Busy with something this account must not see: at work, without a word about it.
  work = undefined;
  expect(look(nothing, 0)!.over).toBeNull();
  expect(look(nothing, 60_000)!.over).toBeNull();
  expect(look(residentOf("web"), 61_000)).toBeUndefined();

  // The same, but before the first report the page has taken it for the default chat.
  look(residentOf("web", { busy: true, vague: true, chats: [chatLife("main")] }), 70_000);
  for (const after of [70_100, 71_500, 80_000]) expect(look(nothing, after)!.over).toBeNull();
  expect(look(residentOf("web"), 81_000)).toBeUndefined();
});

test("a step that failed reddens the plate and not the lane, and after the end plate, dial and lane say how it went", () => {
  const chat = chatLife("main", { doing: "run", step: "r1", subject: "npm test", failed: true });
  const tones = (guest: Guest) => {
    const plan = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crewOf(guest) }]);
    const { stems, gauges } = castWall([guest.resident], new Map([["web", guest]]), plan, wishes());
    return { plate: plateTone(guest), dial: gauges![0].tone, lane: stems![0].tone };
  };
  expect(tones({ resident: residentOf("web", { busy: true, chats: [chat] }), over: null })).toEqual({ plate: "failed", dial: "work", lane: "work" });
  for (const [ended, tone] of [["ok", "answer"], ["bad", "failed"], ["", "rest"]] as const) {
    expect(tones({ resident: residentOf("web", { ended }), over: lifeOf({ chats: [chat] }) })).toEqual({ plate: tone, dial: tone, lane: tone });
  }
});

test("an answer that nobody has read is shown and counted, although the agent is at work again", () => {
  const resident = residentOf("web", { busy: true, unread: true, chats: [chatLife("main")] });
  const guest: Guest = { resident, over: null };
  const plan = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crewOf(guest) }]);
  expect(castWall([resident], new Map([["web", guest]]), plan, wishes()).stems).toMatchObject([{ tone: "work", news: true, about: "上次回复" }]);
  expect(summary([resident, residentOf("api"), residentOf("docs", { unread: true })])).toEqual([
    { state: "work", count: 1 }, { state: "answer", count: 2 }, { state: "rest", count: 1 },
  ]);
});

test("a turn that has failed is no new answer, neither at rest nor at work again, until somebody has read it", () => {
  const failed = (more: Parameters<typeof residentOf>[1]) => {
    const resident = residentOf("web", { unread: true, rest: "answer", ...more });
    return { ...resident, bot: { ...resident.bot, lastAnswerTerminalAt: iso(NOW - 60_000) } };
  };
  const plan = planWall({ w: 1707, h: 830 }, 1, []);
  const rests = failed({});
  expect(castWall([rests], new Map(), plan, wishes())).toMatchObject({ stems: [{ tone: "failed" }], bodies: [{ does: { kind: "idle", ended: "bad" } }] });
  expect(roomLine(rests)).toMatchObject({ tone: "failed" });

  const works = failed({ busy: true, chats: [chatLife("main")] });
  const guest: Guest = { resident: works, over: null };
  const board = planWall({ w: 1707, h: 830 }, 1, [{ alias: "web", ...crewOf(guest) }]);
  expect(castWall([works], new Map([["web", guest]]), board, wishes()).stems).toMatchObject([{ tone: "work", news: false, about: "上一轮" }]);
  expect(summary([rests, works])).toEqual([{ state: "work", count: 1 }, { state: "failed", count: 2 }]);

  const read = { ...rests, unread: false, life: lifeOf() };
  expect(stateOf(read)).toBe("rest");
  expect(castWall([read], new Map(), plan, wishes()).bodies).toMatchObject([{ does: { ended: "" } }]);
});

test("whoever has never been asked stands on her plate, without a time", () => {
  const resident = residentOf("web");
  resident.bot = { ...resident.bot, lastAnswerCompletedAt: undefined };
  const plan = planWall({ w: 1707, h: 830 }, 1, []);
  expect(castWall([resident], new Map(), plan, wishes()).stems).toMatchObject([{ y: plan.bands[0].foot, label: "" }]);
});

test("two lines to the bays never run into each other, and cross only where they must", () => {
  // Side by side, one inside the other, and two that meet from both sides.
  expect(levelsOf([[0, 100], [200, 300]])).toEqual([0, 0]);
  expect(levelsOf([[0, 300], [100, 200]])).toEqual([1, 0]);
  expect(levelsOf([[744, 109], [597, 1133]])).toHaveLength(2);
  let seed = 7;
  const next = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  for (let round = 0; round < 400; round += 1) {
    const ways = Array.from({ length: 1 + Math.floor(next() * 8) }, () => [Math.round(next() * 1700), Math.round(next() * 1700)] as const);
    const levels = levelsOf(ways);
    expect(Math.max(...levels)).toBeLessThan(ways.length);
    ways.forEach((a, i) => ways.forEach((b, j) => {
      const shared = Math.min(Math.max(...a), Math.max(...b)) - Math.max(Math.min(...a), Math.min(...b));
      if (i < j && shared > 0) expect(levels[i], JSON.stringify([a, b])).not.toBe(levels[j]);
    }));
  }
});

test("a way lies on the line of this moment only where nobody else stands on that part of it", () => {
  const places = (busy: number[], size = { w: 1707, h: 830 }) => {
    const residents = Array.from({ length: 22 }, (_, i) => residentOf(`a${i}`, busy.includes(i) ? { place: i, busy: true, chats: [chatLife("main")] } : { place: i }));
    const guests = new Map(busy.map((i): [string, Guest] => [`a${i}`, { resident: residents[i], over: null }]));
    const plan = planWall(size, 22, busy.map((i) => ({ alias: `a${i}`, ...crewOf(guests.get(`a${i}`)!) })));
    const { stems = [] } = castWall(residents, guests, plan, wishes());
    return busy.map((i) => { const { up, band } = stems.find(({ key }) => key === `a${i}`)!; return Math.round(up! - plan.bands[band].top); });
  };
  expect(places([1])).toEqual([-1]);
  expect(places([1, 6, 8, 13])).toEqual([-1, -1, -1, -1]);
  // The way of the first one passes under the feet of the second.
  expect(places([12, 20])).toEqual([12, -1]);
  // In a second band nobody stands on the line.
  expect(places([14], { w: 768, h: 1024 })).toEqual([-1]);
});

test("from a lower band a line goes up between two lanes, and like every line it ends at her feet", () => {
  let seed = 11;
  const next = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  for (let round = 0; round < 120; round += 1) {
    const count = 22 + Math.floor(next() * 60);
    const working = new Set(Array.from({ length: 1 + Math.floor(next() * 7) }, () => Math.floor(next() * count)));
    const residents = Array.from({ length: count }, (_, i) => residentOf(`a${i}`, working.has(i) ? { place: i, busy: true, chats: [chatLife("main")] } : { place: i }));
    const guests = new Map(residents.filter(({ busy }) => busy).map((resident): [string, Guest] => [resident.bot.alias, { resident, over: null }]));
    const plan = planWall(round % 2 ? { w: 1024, h: 768 } : { w: 1707, h: 830 }, count, [...guests].map(([alias, guest]) => ({ alias, ...crewOf(guest) })));
    const { stems = [], leads = [] } = castWall(residents, guests, plan, wishes());
    const [{ top: edge }] = plan.bands;
    const across: { key: string; y: number; from: number; to: number }[] = [];
    const rises: number[] = [];
    for (const { alias, girl, box } of plan.bays) {
      const stem = stems.find(({ key }) => key === alias)!;
      const parts = leads.filter(({ key }) => key === alias || key === `${alias}/rise`);
      // In one piece from her lane to her.
      expect([stem.x, stem.up]).toEqual(parts[0].from);
      expect(stem.up).toBeGreaterThan(plan.bands[stem.band].top - 2);
      if (parts[1]) expect(parts[1].from).toEqual(parts[0].to);
      // There it reaches under both of her shoes, on the line that she stands on.
      expect(parts.at(-1)!).toMatchObject({ to: [Math.round(girl.x), girl.y - 4 / 3], under: 14 * girl.unit });
      expect(parts.slice(0, -1).map(({ under }) => under)).toEqual(parts.slice(1).map(() => undefined));
      if (stem.band) {
        const [x] = parts[0].turn;
        rises.push(x);
        // Nobody stands on a border, and no name.
        for (const lane of plan.lanes) expect(Math.abs(lane.x - x), `${alias} of ${count}`).toBeGreaterThan(lane.w / 2 - 1);
      }
      if (girl.y < edge - 1) expect(parts.at(-1)!.turn[0]).toBeLessThan(box.x - 3);
      for (const { key, from, turn, to } of parts) for (const [y, a, b] of [[from[1], from[0], turn[0]], [turn[1], turn[0], to[0]]]) if (a !== b) across.push({ key: alias, y, from: Math.min(a, b), to: Math.max(a, b) });
    }
    expect(new Set(rises).size).toBe(rises.length);
    // On the line of this moment no way runs under the shoes of somebody else.
    const standing = plan.bays.filter(({ girl }) => girl.y > edge - 1);
    for (const { key, y, from, to } of across) if (y < edge && y > edge - 2) for (const { alias, girl: { x, unit } } of standing) if (alias !== key) expect(to < x - 14 * unit || from > x + 14 * unit, `${key} under ${alias} of ${count}`).toBe(true);
    across.forEach((a, i) => across.slice(i + 1).forEach((b) => { if (a.key !== b.key && a.y === b.y) expect(Math.min(a.to, b.to), `${a.key} and ${b.key}`).toBeLessThan(Math.max(a.from, b.from)); }));
  }
  const some = [residentOf("a", { busy: true, chats: [chatLife("main")] })];
  const guests = new Map([["a", { resident: some[0], over: null }]]);
  expect(castWall(some, guests, planWall({ w: 390, h: 844 }, 1, [{ alias: "a", ...crewOf(guests.get("a")!) }]), wishes(true)).leads).toEqual([]);
});

test("the tape reaches from edge to edge of an opened pane, and on the wall it leaves the floor above it free", () => {
  const residents = ["a", "b", "c", "d", "e"].map((alias, place) => residentOf(alias, { place, busy: true, chats: [chatLife("main", { doing: "plea" })] }));
  const guests = new Map(residents.map((resident): [string, Guest] => [resident.bot.alias, { resident, over: null }]));
  for (const portrait of [false, true]) {
    const plan = planRoom({ w: portrait ? 390 : 1366, h: 800 }, { alias: "a", crew: crewOf(guests.get("a")!), share: 0.4, portrait, unfolded: false });
    expect(castRoom(guests.get("a")!, plan, "").grounds?.find(({ key }) => key === "a")?.box).toMatchObject({ x: plan.pane.x, w: plan.pane.w });
  }
  const plan = planWall({ w: 1366, h: 768 }, 22, residents.map(({ bot: { alias } }) => ({ alias, ...crewOf(guests.get(alias)!) })));
  const { grounds = [], leads = [] } = castWall(residents, guests, plan, wishes());
  const upper = plan.bays.filter(({ row }) => row === 1);
  expect(upper).toHaveLength(3);
  for (const { alias, box: { y, h } } of upper) {
    // Her line is her floor, and it does not touch the word that stands at the left edge of the chart.
    const { turn } = leads.find(({ key }) => key === alias)!;
    expect(turn[1]).toBeCloseTo(y + h - 4 / 3, 9);
    expect(turn[0]).toBeGreaterThanOrEqual(34);
    // It is two pixels wide, and as many lie at least between it and every ground that is taped off.
    for (const { box, tone } of grounds) if (tone && box.y > y) {
      expect(box.y).toBeGreaterThanOrEqual(turn[1] + 4);
      expect(box.x - turn[0] >= 3 || turn[0] - box.x - box.w >= 3).toBe(true);
    }
  }
  // Her words, her hair and the shadow of her window stand on that ground.
  for (const { alias, box } of plan.bays) {
    const ground = grounds.find(({ key }) => key === alias)!.box;
    expect(box.x - ground.x).toBeGreaterThanOrEqual(8);
    expect(ground.x + ground.w).toBeCloseTo(box.x + box.w + box.x - ground.x, 9);
  }
  // Nor do the lines of many rows, and all of them can be told apart.
  for (const count of [9, 12, 15]) {
    const many = Array.from({ length: count }, (_, place) => residentOf(`a${place}`, { place, busy: true, chats: [chatLife("main")] }));
    const all = new Map(many.map((resident): [string, Guest] => [resident.bot.alias, { resident, over: null }]));
    const rows = planWall({ w: 1366, h: 768 }, 22, many.map(({ bot: { alias } }) => ({ alias, ...crewOf(all.get(alias)!) })));
    const left = Math.min(...rows.bays.map(({ box }) => box.x));
    const first = rows.bays.filter(({ row, box }) => row && box.x === left).map(({ alias }) => castWall(many, all, rows, wishes()).leads!.find(({ key }) => key === alias)!.turn[0]);
    expect(first.length).toBeGreaterThan(1);
    expect(Math.min(...first), `${count} at work`).toBeGreaterThanOrEqual(34);
    expect(new Set(first).size).toBe(first.length);
    // As far from the ground that may be taped off as with two rows.
    expect(left - 8 - Math.max(...first), `${count} at work`).toBe(6);
  }
});
