import { afterEach, expect, test, vi } from "vitest";
import { Actor } from "../house/girls/actor";
import { lookOf, TEMPERS } from "../house/girls/cast";
import type { GirlId } from "../house/girls/girl";
import { Chart } from "../house/sheet/chart";
import { Glide, Gliding } from "../house/sheet/glide";
import type { Link } from "../house/sheet/link";
import { GLIDE, type Orders, type Setting } from "../house/sheet/orders";
import { Sheet } from "../house/SheetView";

afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(document, "getAnimations");
});

test("somebody whose paint fades a little on the way does not fall behind the others", () => {
  const [girl, label] = [new Glide([200, 0.5]), new Glide([200, 1])];
  for (const it of [girl, label]) it.aim([500, it.goal[1]], 0, false);
  girl.move(60);
  girl.aim([500, 0.49], 60, false);
  for (const time of [100, 200, 300, GLIDE]) {
    girl.move(time);
    label.move(time);
    expect(girl.now[0]).toBe(label.now[0]);
  }
  expect(girl.now[0]).toBe(500);
  expect(girl.arrived).toBe(false);
  girl.move(60 + GLIDE);
  expect(girl.now).toEqual([500, 0.49]);
  expect(girl.arrived).toBe(true);
});

test("a number that is sent elsewhere on the way sets off from where it is, and nothing jumps", () => {
  const glide = new Glide([0]);
  glide.aim([100], 0, false);
  glide.move(200);
  const there = glide.now[0];
  glide.aim([0], 200, false);
  glide.move(201);
  expect(Math.abs(glide.now[0] - there)).toBeLessThan(1);
  glide.move(200 + GLIDE);
  expect(glide.now).toEqual([0]);
  // Where nothing is to move any more it is there at once, also from the middle of its way.
  glide.aim([50], 1000, false);
  glide.move(1100);
  glide.aim([50], 1100, true);
  expect(glide.now).toEqual([50]);
  expect(glide.arrived).toBe(true);
});

test("whatever comes or goes while the paper moves travels with it", () => {
  type Line = { key: string; x: number; y: number };
  const lines = new Gliding<Line>(({ x, y }) => [x, y], [1]);
  const edge = new Glide([48]);
  const step = (list: Line[], to: number, time: number) => {
    const { goal: [last], now: [now] } = edge;
    lines.set(list, time, false, 0, { now: (y) => y + now - to, then: (y) => y + to - last });
    edge.aim([to], time, false);
  };
  const apart = () => lines.items.get("a")!.at.now[1] - edge.now[0];
  const pass = (from: number) => {
    for (const time of [0, 90, 200, 330, 450]) {
      edge.move(from + time);
      lines.move(from + time);
      expect(apart()).toBeCloseTo(7, 6);
    }
  };
  step([{ key: "a", x: 5, y: 387 }], 380, 0);
  expect(lines.items.get("a")!.at.now).toEqual([5, 55, 0]);
  pass(0);
  // Another one opens on the board while the first still travels.
  step([{ key: "a", x: 5, y: 407 }], 400, 460);
  pass(460);
  step([], 48, 1200);
  pass(1200);
  lines.move(1200 + GLIDE);
  expect(lines.items.size).toBe(0);
});

test("a context that grows by a hair does not keep the page in motion, and one that jumps glides", () => {
  const chart = new Chart();
  const tell = (share: number, x: number, time: number, still = false) => chart.set({ bands: [], stems: [], leads: [], grounds: [], dates: [], lift: 0, gauges: [{ key: "a", x, y: 80, r: 60, share, tone: "work" }] } as unknown as Orders, time, still);
  tell(0.5, 100, 0, true);
  tell(0.52, 100, 0);
  expect(chart.arrived).toBe(true);
  // Compaction takes most of it away.
  tell(0.1, 100, 0);
  expect(chart.arrived).toBe(false);
  chart.move(GLIDE);
  // What it stands on may be on its way at the same time.
  tell(0.11, 300, 1000);
  expect(chart.arrived).toBe(false);
  chart.move(1000 + GLIDE);
  expect(chart.arrived).toBe(true);
});

test("a limb on its way to another pose gets every picture and hands that type do not", () => {
  for (const id of Object.keys(TEMPERS) as GirlId[]) {
    const actor = new Actor(lookOf(id, 1), TEMPERS[id], 1);
    const quick = (seconds: number) => { let count = 0; for (let i = 0; i < seconds * 60; i += 1) { actor.update(1 / 60); count += Number(actor.lively); } return count / 60; };
    actor.strike("stand");
    actor.settle();
    expect(quick(3), id).toBe(0);
    actor.strike("cheer");
    expect(quick(0.3), id).toBeGreaterThan(0.1);
    expect(actor.settling, id).toBe(true);
    quick(0.5);
    expect([quick(2), actor.settling], id).toEqual([0, false]);
    actor.strike("type");
    quick(1);
    // OpenCode moves in steps of an eighth of a second, and each of them is quick.
    if (!TEMPERS[id].beat) expect(quick(4), id).toBeLessThan(0.2);
  }
});

test("the page tells the stage when its words have set off, and asks the browser for that only when its frame is done", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance"] });
  const glide = (startTime: number, ready: Promise<unknown> = Promise.resolve(), transitionProperty = "transform") => ({ startTime, ready, transitionProperty });
  const known: ReturnType<typeof glide>[] = [];
  const getAnimations = vi.fn(() => [...known]);
  Object.assign(document, { getAnimations });
  const link = { take: vi.fn(), began: vi.fn() };
  const sheet = new Sheet();
  sheet.join(link as unknown as Link);
  await vi.advanceTimersByTimeAsync(100);
  getAnimations.mockClear();
  /** What the stage hears after an order. */
  const told = async (h: number) => {
    const asked = performance.timeOrigin + performance.now();
    link.began.mockClear();
    sheet.set({ h } as Setting);
    await Promise.resolve();
    expect(link.take).toHaveBeenLastCalledWith(expect.objectContaining({ h }));
    // Whoever asks before the first frame makes the browser begin at once.
    expect(getAnimations).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(100);
    expect(getAnimations).toHaveBeenCalledTimes(1);
    getAnimations.mockClear();
    return link.began.mock.calls.map(([since, at]) => [since - asked, at - performance.timeOrigin]);
  };
  expect(await told(1)).toEqual([]);
  known.push(glide(120), glide(130, Promise.resolve(), "opacity"));
  expect(await told(2)).toEqual([[0, 120]]);
  // The next order has moved no words: that glide was for the one before.
  expect(await told(3)).toEqual([]);
  known.push(glide(330));
  expect(await told(4)).toEqual([[0, 330]]);
  // One that has been replaced never begins.
  known.push(glide(0, new Promise((_, reject) => setTimeout(() => reject(new Error("aborted")), 50))));
  expect(await told(5)).toEqual([]);
});
