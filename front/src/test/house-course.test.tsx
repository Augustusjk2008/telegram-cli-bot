import { fireEvent, render } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stepsOf } from "../house/activity";
import { Course, courseOf, UNKNOWN, type Bounds } from "../house/Course";
import { countSteps } from "../house/StepList";
import type { ChatTraceEvent } from "../services/types";

afterEach(() => { vi.restoreAllMocks(); });

const ZERO = Date.parse("2026-12-26T01:00:00.000Z");
const at = (seconds: number) => new Date(ZERO + seconds * 1000).toISOString();
const bounds = (from: number, to: number): Bounds => ({ began: ZERO + from * 1000, ended: ZERO + to * 1000 });

/** One step: its tool, when it begins and ends in seconds, and whether it fails. */
type Made = [tool: "Read" | "Bash" | "say", from: number, to: number, bad?: boolean];
const made = (list: Made[]) => stepsOf(list.flatMap(([tool, from, to, bad], i): ChatTraceEvent[] => tool === "say" ? [
  { id: `${i}a`, kind: "commentary", rawType: "assistant", summary: `Now for ${i}.`, createdAt: at(from) },
] : [
  { id: `${i}a`, kind: "tool_call", rawType: "tool_use", toolName: tool, callId: `${i}`, summary: "", payload: tool === "Read" ? { file_path: `/a/${i}.ts` } : { command: `make ${i}` }, createdAt: at(from) },
  { id: `${i}b`, kind: "tool_result", rawType: "tool_result", callId: `${i}`, summary: "", payload: { content: "x", is_error: Boolean(bad) }, createdAt: at(to) },
]));

const course = (steps: ReturnType<typeof made>, of: Bounds, onPick = vi.fn()) => {
  const { container } = render(<Course turnId="t" steps={steps} counts={countSteps(steps)} bounds={of} w={400} onPick={onPick} />);
  const channel = (kind: string) => container.querySelector<HTMLElement>(`li[data-kind="${kind}"] > div`)!;
  // The names of the channels take so many widths of a letter.
  const wide = 400 - 12 * parseFloat(container.querySelector<HTMLElement>(".house-course")!.style.getPropertyValue("--lead"));
  const marks = (kind: string) => [...channel(kind).children].map((mark) => {
    const { left, width } = (mark as HTMLElement).style;
    return { x: parseFloat(left) / 100 * wide, w: parseFloat(width) / 100 * wide, bad: mark.hasAttribute("data-bad") };
  });
  return { channel, wide, marks, ends: [...container.querySelectorAll("time")].slice(0, 2).map(({ textContent }) => textContent), onPick };
};

test("a turn is drawn from its question to its answer, and only over its steps where another clock has told it", () => {
  const steps = made([["Read", 10, 12], ["Bash", 14, 20]]);
  const span = (of: Bounds) => { const { from, span: long, axis } = courseOf(steps, of); return [(from - ZERO) / 1000, long / 1000, axis]; };
  expect(span(bounds(0, 30))).toEqual([0, 30, true]);
  // The seconds of a turn are counted in full ones, so its last step may end a little later.
  expect(span(bounds(0, 19))).toEqual([0, 20, true]);
  for (const of of [bounds(11, 60), bounds(0, 15), UNKNOWN]) expect(span(of)).toEqual([10, 10, true]);
  // A single quick one stands where it happened as well, if the turn round it is known.
  const quick = courseOf(made([["Read", 10, 10.2]]), bounds(0, 30));
  expect([quick.axis, (quick.from - ZERO) / 1000, quick.span / 1000]).toEqual([true, 0, 30]);
  // Without a single step the turn itself is still known.
  expect(courseOf([], bounds(0, 30))).toMatchObject({ axis: true, span: 30_000 });
  expect(courseOf([], UNKNOWN).axis).toBe(false);
});

test("steps that were written down at one moment stand in their order, without a time", () => {
  // What she said meanwhile is none of them.
  const { marks, wide, ends } = course(made([["Read", 5, 5], ["Bash", 5, 5], ["say", 5, 5], ["Read", 5, 5], ["say", 5, 5], ["Read", 5, 5]]), bounds(0, 60));
  expect(ends).toEqual(["第 1 步", "第 4 步"]);
  const places = [...marks("read"), ...marks("run")].map(({ x }) => Math.round(x / (wide - 3) * 8));
  expect(places).toEqual([1, 5, 7, 3]);
});

test("a long turn has no more marks than there is room for, and one that failed keeps its own", () => {
  const { marks, wide } = course(made(Array.from({ length: 3000 }, (_, i): Made => ["Bash", i, i + 0.5, i === 1500])), bounds(0, 3000));
  const drawn = marks("run");
  expect(drawn.length).toBeLessThan(wide / 4 + 2);
  expect(drawn.filter(({ bad }) => bad)).toHaveLength(1);
  expect(Math.max(...drawn.map(({ x, w }) => x + w))).toBeLessThanOrEqual(wide + 0.01);
});

test("steps that were not written down in their order keep a mark of their own", () => {
  const { marks, wide } = course(made([["Bash", 50, 51], ["Bash", 10, 11]]), bounds(0, 60));
  expect(marks("run").map(({ x }) => Math.round(x / (wide - 3) * 60))).toEqual([10, 50]);
});

test("a press on the course opens the nearest step of that kind", () => {
  const { channel, wide, onPick } = course(made([["Read", 10, 11], ["Bash", 20, 40], ["Read", 50, 51]]), bounds(0, 60));
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ left: 0, width: wide } as DOMRect);
  for (const [kind, seconds] of [["read", 26], ["read", 34], ["run", 39], ["run", 1]] as const) fireEvent.click(channel(kind), { clientX: seconds / 60 * wide });
  expect(onPick.mock.calls).toEqual([[0], [2], [1], [1]]);
  // Nothing happened there, so there is nothing to open.
  fireEvent.click(channel("web"), { clientX: 20 });
  expect(onPick).toHaveBeenCalledTimes(4);
});
