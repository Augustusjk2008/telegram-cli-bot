import { afterEach, expect, test, vi } from "vitest";
import "./canvasStub";
import { Carvings, type Press, type Reach } from "../house/art/press";
import { householdAt } from "../house/people";
import { HURRY } from "../house/stage/actor";
import { LEAST_WIDTH } from "../house/stage/plan";
import { RoomScene, type Doing, type HelperStatus, type RoomState, type WorkerState } from "../house/stage/scene";
import { ASLEEP, LIVELY, Theatre } from "../house/stage/theatre";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const HOME = householdAt(2);
const FRAME = 1 / 30;

const worker = (doing: Doing, more: Partial<WorkerState> = {}): WorkerState => ({ key: "main", doing, step: `${doing} 1`, age: 0, fresh: false, ...more });
const room = (more: Partial<RoomState> = {}): RoomState => ({ workers: [], helpers: [], rest: "sleep", pile: 0.2, attention: false, ...more });
const helper = (key: string, status: HelperStatus) => ({ key, look: HOME.look, status, doing: "read" as const, step: "1" });

function play(scene: RoomScene, seconds: number, each?: () => void) {
  let drawn = 0;
  for (let time = 0; time < seconds; time += FRAME) {
    if (scene.update(FRAME)) drawn += 1;
    each?.();
  }
  return drawn * FRAME / seconds;
}

test("the curtain rises on work that is already going on, with everybody in their place", () => {
  const { shelfSpot, deskSpot, machineSpot } = new RoomScene("web", HOME, 300).plan;
  const places: [Doing, number][] = [["read", shelfSpot], ["edit", deskSpot], ["run", machineSpot]];
  for (const [doing, spot] of places) {
    const scene = new RoomScene("web", HOME, 300);
    scene.show(room({ workers: [worker(doing)] }));
    expect(Math.abs(scene.headOf("main")!.x - spot), doing).toBeLessThan(12);
    expect(scene.lit).toBe(true);
  }
});

test("whoever changes their work walks there, however fast the steps follow each other", () => {
  const scene = new RoomScene("web", HOME, 300);
  scene.show(room({ workers: [worker("think")] }));
  let last = scene.headOf("main")!.x;
  let farthest = 0;
  const step = () => {
    const { x } = scene.headOf("main")!;
    farthest = Math.max(farthest, Math.abs(x - last));
    last = x;
  };
  const steps: Doing[] = ["read", "edit", "read", "run", "say", "web", "team", "plea", "run", "edit"];
  steps.forEach((doing, index) => {
    scene.show(room({ workers: [worker(doing, { step: String(index), fresh: index === 5 })] }));
    play(scene, index % 3 ? 0.3 : 5, step);
  });
  // The head leans a little ahead of the feet, but nobody is ever somewhere else at once.
  expect(farthest).toBeLessThan(HURRY * FRAME + 5);
  play(scene, 8);
  expect(Math.abs(scene.headOf("main")!.x - scene.plan.deskSpot)).toBeLessThan(12);
});

test("whoever has been away for long comes back through the door when there is work", () => {
  const scene = new RoomScene("web", HOME, 300);
  scene.show(room({ rest: "away" }));
  expect(scene.headOf("main")).toBeUndefined();
  scene.show(room({ rest: "away", workers: [worker("edit")] }));
  play(scene, 0.5);
  expect(scene.headOf("main")!.x).toBeLessThan(scene.plan.shelfSpot);
  play(scene, 8);
  expect(Math.abs(scene.headOf("main")!.x - scene.plan.deskSpot)).toBeLessThan(12);
});

test.each([
  ["think", "think"], ["read", "read"], ["edit", "edit"], ["run", "run"], ["web", "web"], ["plea", "plea"], ["think", "read"], ["run", "team"],
] satisfies [Doing, Doing][])("two chats of one agent are two people, and nobody stands inside the other (%s, %s)", (one, two) => {
  const scene = new RoomScene("web", HOME, LEAST_WIDTH);
  const show = (step: number) => scene.show(room({ workers: [worker(one, { step: `${step}` }), worker(two, { key: "two", step: `${step}` })] }));
  const apart = () => Math.abs(scene.headOf("main")!.x - scene.headOf("two")!.x);
  let last = [0, 0];
  let together = 0;
  show(0);
  for (let step = 1; step <= 4; step += 1) {
    play(scene, 20, () => {
      const places = ["main", "two"].map((key) => scene.headOf(key)!.x);
      // They may pass each other on their way.
      const standing = places.every((x, index) => Math.abs(x - last[index]) < 0.4);
      if (standing && apart() < 16) together += FRAME;
      last = places;
    });
    show(step);
  }
  expect(together).toBeLessThan(5);
});

test("a finished room goes dark and is hardly ever drawn again", () => {
  const scene = new RoomScene("web", HOME, 300);
  scene.show(room({ workers: [worker("edit")] }));
  scene.show(room());
  play(scene, 20);
  expect(scene.lit).toBe(false);
  expect(play(scene, 120)).toBeLessThan(0.2);
});

test("helpers come for their task and leave when it has ended, also when the report drops them", () => {
  const scene = new RoomScene("web", HOME, 300);
  const show = (...helpers: ReturnType<typeof helper>[]) => scene.show(room({ helpers }));
  show();
  play(scene, 1);
  show(helper("one", "working"), helper("two", "queued"));
  play(scene, 10);
  expect(scene.lit).toBe(true);
  show(helper("one", "done"));
  play(scene, 20);
  expect(scene.lit).toBe(false);
});

test("a wall is painted again when the room becomes wider, and otherwise only once", () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ scale() {}, translate() {} } as unknown as null);
  const carvings = new Carvings(1);
  const press = { c: { drawImage: vi.fn() }, lit: true, edge: "#000000" } as unknown as Press;
  const carve = vi.fn();
  const paint = (width: number) => carvings.still(press, "web wall", [0, -176, width, 7] satisfies Reach, carve);
  paint(300);
  paint(300);
  expect(carve).toHaveBeenCalledTimes(1);
  paint(320);
  expect(carve).toHaveBeenCalledTimes(2);
  expect(vi.mocked(press.c.drawImage).mock.lastCall?.[0]).toMatchObject({ width: 320, height: 183 });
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
