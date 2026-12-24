import { afterEach, expect, test, vi } from "vitest";
import { lookOf, TEMPERS } from "../house/girls/cast";
import type { Act, Doing } from "../house/stage/act";
import { RoomScene, type HelperState, type HelperStatus, type RoomState, type WorkerState } from "../house/stage/scene";
import { Station, type Ended } from "../house/stage/station";
import { ASLEEP, LIVELY, Theatre } from "../house/stage/theatre";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const FRAME = 1 / 30;
const WIDTH = 240;

const act = (doing: Doing, more: Partial<Act> = {}): Act => ({
  doing, step: `${doing} 1`, age: 0, running: true, failed: false, subject: "src", path: "", lines: null, ...more,
});
const worker = (doing: Doing, more: Partial<WorkerState> = {}): WorkerState => ({ ...act(doing), key: "main", title: "", girl: "claude", fresh: false, asked: "", ...more });
const helper = (key: string, status: HelperStatus): HelperState => ({ ...act("read"), key, name: key, tier: "低档", girl: "codex", place: 1, status });
const room = (more: Partial<RoomState> = {}): RoomState => ({ girl: "claude", workers: [], helpers: [], rest: "sleep", ended: "", attention: "", ...more });
const open = (state: RoomState, width = WIDTH) => {
  const scene = new RoomScene(width, 6, 0);
  scene.show(state);
  return scene;
};

/** Lets time pass; tells what share of its pictures was a new one. */
function play(scene: RoomScene, seconds: number, each?: () => void) {
  let drawn = 0;
  for (let time = 0; time < seconds; time += FRAME) {
    if (scene.update(FRAME, 0.5)) drawn += 1;
    each?.();
  }
  return drawn * FRAME / seconds;
}
const headX = (scene: RoomScene, key = "main") => scene.headOf(key)![0];

test.each(["think", "read", "edit", "run", "web", "team", "say", "plea"] satisfies Doing[])("a pane that is opened shows work that is already going on (%s)", (doing) => {
  const scene = open(room({ workers: [worker(doing, { age: 5 })] }));
  const from = headX(scene);
  expect(scene.lit).toBe(true);
  if (doing === "think") return;
  play(scene, 1);
  expect(Math.abs(headX(scene) - from)).toBeLessThan(8);
});

test("whoever changes her work walks there, however fast the steps follow each other", () => {
  const station = new Station(lookOf("claude"), WIDTH, 6, 1);
  station.work(act("think"));
  station.settle(3);
  const { girl } = station.actor;
  let farthest = 0;
  const steps: Doing[] = ["read", "edit", "read", "run", "say", "web", "team", "plea", "run", "read"];
  steps.forEach((doing, index) => {
    if (index === 5) station.greet("再来");
    station.work(act(doing, { step: String(index) }));
    for (let time = 0; time < (index % 3 ? 0.3 : 5); time += FRAME) {
      const { x } = girl;
      station.update(FRAME);
      farthest = Math.max(farthest, Math.abs(girl.x - x));
      expect(girl.x).toBeGreaterThan(0);
      expect(girl.x).toBeLessThan(WIDTH);
    }
  });
  expect(farthest).toBeGreaterThan(0);
  // Nobody is ever somewhere else at once: this is her quickest walk.
  expect(farthest).toBeLessThan(TEMPERS.claude.walk * 1.5 * FRAME);
});

test("whoever has been away for long comes back in from the side when there is work", () => {
  const scene = open(room({ rest: "away" }));
  expect(scene.headOf("main")).toBeNull();
  scene.show(room({ rest: "away", workers: [worker("edit")] }));
  play(scene, 0.3);
  expect(headX(scene)).toBeLessThan(30);
  play(scene, 6);
  const { x } = { x: headX(scene) };
  expect(x).toBeGreaterThan(40);
  expect(x).toBeLessThan(WIDTH);
});

test("a pane at rest is hardly ever drawn again", () => {
  const scene = open(room({ workers: [worker("edit")] }));
  scene.show(room());
  play(scene, 20);
  expect(scene.lit).toBe(false);
  expect(scene.asleep).toBe(true);
  expect(play(scene, 60)).toBeLessThan(0.5);
});

/** Everything somebody does within so many seconds. */
function poses(station: Station, seconds: number) {
  const seen = new Set<string>();
  for (let time = 0; time < seconds; time += FRAME) {
    station.update(FRAME);
    seen.add(station.actor.pose);
  }
  return seen;
}

test("she shows how a turn went before she rests, and a turn that was stopped is no reason for either", () => {
  const ends: [Ended, string][] = [["ok", "cheer"], ["bad", "sigh"], ["", ""]];
  for (const [ended, pose] of ends) {
    const station = new Station(lookOf("claude"), 120, 6, 1);
    station.work(act("edit"));
    station.settle(3);
    // The news comes a moment after the end of the work, and what she does next is already known.
    let news: Ended = "";
    station.finish(() => news);
    station.relax("sleep");
    const before = poses(station, 1);
    news = ended;
    const seen = new Set([...before, ...poses(station, 12)]);
    expect(["cheer", "sigh"].filter((item) => seen.has(item))).toEqual(pose ? [pose] : []);
    expect(station.actor.face.eyes).toBe("closed");
  }
});

test("she cheers once, also when she gets the space of others back in the middle of it", () => {
  const scene = open(room({ workers: [worker("edit"), worker("run", { key: "two", title: "重构" })] }));
  play(scene, 3);
  const finish = vi.spyOn(Station.prototype, "finish");
  scene.show(room({ rest: "answer", ended: "ok" }));
  // The other chat ends first, the agent's own comes last.
  const lead = finish.mock.contexts.at(-1) as Station;
  let cheers = 0;
  let last = "";
  play(scene, 14, () => {
    const { pose } = lead.actor;
    if (pose === "cheer" && last !== pose) cheers += 1;
    last = pose;
  });
  expect(cheers).toBe(1);
  expect(last).toBe("show");
});

test("another chat of the agent has a pane of its own beside her", () => {
  const scene = open(room({ workers: [worker("edit"), worker("run", { key: "two", title: "重构" })] }));
  expect(headX(scene, "two") - headX(scene)).toBeGreaterThan(WIDTH / 4);
  scene.show(room({ workers: [worker("edit")] }));
  play(scene, 8);
  expect(scene.headOf("two")).toBeNull();
});

test("helpers come for their task and leave when it has ended, also when the report drops them", () => {
  const scene = open(room());
  const show = (...helpers: HelperState[]) => scene.show(room({ helpers }));
  show(helper("one", "working"), helper("two", "queued"));
  play(scene, 6);
  expect(scene.lit).toBe(true);
  expect(scene.cast).toEqual(["claude", "codex"]);
  show(helper("one", "done"));
  play(scene, 8);
  expect(scene.lit).toBe(false);
  expect(scene.cast).toEqual(["claude"]);
});

test("helpers without a place wait outside until one becomes free", () => {
  const names = ["a", "b", "c", "d", "e"];
  const scene = open(room({ helpers: names.map((name) => helper(name, "working")) }), 178);
  const there = () => names.filter((name) => scene.headOf(name));
  expect(there()).toEqual(["a", "b", "c", "d"]);
  scene.show(room({ helpers: names.map((name) => helper(name, name === "b" ? "done" : "working")) }));
  play(scene, 8);
  expect(there()).toEqual(["a", "c", "d", "e"]);
});

test("everything that moves shares its frames, and what rests or is out of sight asks for none", () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance"] });
  const page = Object.assign(new EventTarget(), { visibilityState: "visible" });
  const turnTo = (visibilityState: string) => { page.visibilityState = visibilityState; page.dispatchEvent(new Event("visibilitychange")); };
  const theatre = new Theatre(page as unknown as Document);
  const seen: number[][] = [[], []];
  const ends = seen.map((times) => {
    // The second one begins between two frames of the first.
    vi.advanceTimersByTime(20);
    return theatre.add(() => { times.push(performance.now()); return LIVELY; });
  });
  vi.advanceTimersByTime(1_000);
  expect(seen[0].length).toBeGreaterThan(26);
  expect(seen[0].length).toBeLessThan(33);
  expect(seen[1].slice(-20)).toEqual(seen[0].slice(-20));
  for (const end of ends) end();

  const frames = vi.spyOn(window, "requestAnimationFrame");
  const resting = vi.fn(() => ASLEEP);
  theatre.add(resting);
  vi.advanceTimersByTime(2_000);
  expect(resting.mock.calls.length).toBeLessThan(10);
  expect(frames).toHaveBeenCalledTimes(1);

  turnTo("hidden");
  resting.mockClear();
  theatre.wake(resting);
  vi.advanceTimersByTime(60_000);
  expect(resting).not.toHaveBeenCalled();
  turnTo("visible");
  vi.advanceTimersByTime(300);
  expect(resting).toHaveBeenCalled();
  theatre.close();
});
