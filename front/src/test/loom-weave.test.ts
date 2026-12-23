import { expect, test } from "vitest";
import { readSteps } from "../chat/workSteps";
import { packPattern, unpackPattern } from "../loom/patterns";
import { weaveTurn } from "../loom/weave/compose";
import { assignColumns } from "../loom/weave/columns";
import { toolCall } from "./traceEvents";

const CUT = { warps: 150, left: 5, right: 15, columns: 7, rows: 8, selvedge: 11 };

test("a new target never moves the figures that are already woven", () => {
  const steps = ["a", "b", "a", "c", "d", "b"].map((target) => ({ kind: "read" as const, target, weight: 0.5, failed: false }));
  const columns = (count: number) => {
    const { columnOf } = assignColumns(steps.slice(0, count), 7);
    return steps.slice(0, count).map(columnOf);
  };
  expect(columns(6)).toEqual([0, 1, 0, 2, 3, 1]);
  expect(columns(3)).toEqual(columns(6).slice(0, 3));
});

test("bands follow each other without a gap, and every weave holds over a very long turn", () => {
  const trace = Array.from({ length: 700 }, () => toolCall("WebSearch", { query: "css" }, { text: "ok" })).flat();
  const { draft, bands } = weaveTurn(readSteps([...trace, ...toolCall("Bash", { command: "npm test" }, { text: "no", exitCode: 1 })]), CUT);
  expect(bands).toHaveLength(701);
  expect(bands.every((band, index) => index === 0 || band.top === bands[index - 1].top + bands[index - 1].rows)).toBe(true);

  const cellsOf = ({ top, rows }: { top: number; rows: number }) => [...draft.cells.subarray(top * draft.warps, (top + rows) * draft.warps)];
  const web = cellsOf(bands[699]).filter((cell) => ((cell >> 2) & 7) === 4);
  expect(new Set(web.map((cell) => cell & 1))).toEqual(new Set([0, 1]));
  // The failed step is torn: some of its wefts are missing.
  expect(cellsOf(bands[700]).some((cell) => cell & 2)).toBe(true);
  expect(cellsOf(bands[699]).some((cell) => cell & 2)).toBe(false);
});

test("a stored pattern keeps the figure but no file names", () => {
  const steps = [
    { kind: "read" as const, target: "/home/someone/secret.ts", weight: 0.42, failed: false },
    { kind: "edit" as const, target: "/home/someone/secret.ts", weight: 1, failed: false },
    { kind: "run" as const, target: "npm", weight: 0.3, failed: true },
  ];
  const packed = packPattern(steps);
  expect(packed).not.toMatch(/secret|npm/);
  expect(unpackPattern(packed)).toEqual([
    { kind: "read", target: "0", weight: 0.4, failed: false },
    { kind: "edit", target: "0", weight: 1, failed: false },
    { kind: "run", target: "1", weight: 0.3, failed: true },
  ]);
  expect(unpackPattern("nonsense q9.9 r0.z")).toEqual([]);
});
