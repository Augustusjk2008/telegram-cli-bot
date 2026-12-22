import { expect, test } from "vitest";
import { packPattern, unpackPattern } from "../loom/patterns";
import { readCommandLine } from "../loom/weave/commandKind";
import { weaveTurn } from "../loom/weave/compose";
import { assignColumns, readSteps } from "../loom/weave/steps";
import type { ChatTraceEvent } from "../services/types";

let serial = 0;

function call(toolName: string, input: Record<string, unknown>, answer?: { text: string; exitCode?: number }): ChatTraceEvent[] {
  serial += 1;
  const callId = `call-${serial}`;
  const event: ChatTraceEvent = { id: `${callId}-a`, kind: "tool_call", rawType: "tool_use", toolName, callId, summary: "", payload: input };
  return answer ? [event, {
    id: `${callId}-b`, kind: "tool_result", rawType: "tool_result", callId, summary: answer.text,
    payload: { type: "tool_result", content: answer.text, is_error: Boolean(answer.exitCode), exit_code: answer.exitCode ?? 0 },
  }] : [event];
}

const CUT = { warps: 150, left: 5, right: 15, columns: 7, rows: 8, selvedge: 11 };

test.each([
  ["cd app && grep -rn useStore src/main.ts | head", "read", "src/main.ts"],
  ["sed -n 1,80p src/a.ts", "read", "src/a.ts"],
  ["sed -i 's/a/b/' src/a.ts", "edit", "src/a.ts"],
  ["cat > notes/todo.md <<'EOF'\nnpm test; cat x.md\nEOF", "edit", "notes/todo.md"],
  ["git diff --stat", "read", "git"],
  ["git commit -m 'rm old.ts'", "run", "git"],
  ["npx vitest run src/a.test.ts 2>&1 | tail -20", "run", "vitest"],
  ["CI=1 timeout 60 python3 scripts/build.py > /dev/null", "run", "scripts/build.py"],
  ["ls -la dist; rm dist/old.js", "edit", "dist/old.js"],
  ["echo done", "run", "shell"],
])("tells what a command does: %s", (script, kind, target) => {
  expect(readCommandLine(script)).toEqual({ kind, target });
});

test("folds a trace into steps that keep their identity while the turn grows", () => {
  const trace: ChatTraceEvent[] = [
    { id: "say", kind: "commentary", summary: "先看看。" },
    ...call("Read", { file_path: "src/a.ts" }, { text: "1\n2\n3" }),
    ...call("Edit", { file_path: "src/a.ts", old_string: "a\nb", new_string: "a\nc\nd" }, { text: "updated" }),
    ...call("Bash", { command: "npm test" }, { text: "1 failed", exitCode: 1 }),
  ];
  const steps = readSteps(trace);
  expect(steps.map(({ kind, target, failed }) => [kind, target, failed])).toEqual([
    ["say", "", false], ["read", "src/a.ts", false], ["edit", "src/a.ts", false], ["run", "npm", true],
  ]);
  expect(steps[2].lines).toEqual({ added: 2, removed: 1 });

  const longer = readSteps([...trace, ...call("Bash", { command: "npm run build" })]);
  expect(longer.slice(0, 4).every((step, index) => step === steps[index])).toBe(true);
  expect(longer[4].running).toBe(true);
});

test("an edit is only counted from its full text, and a failed one changed nothing", () => {
  const [whole] = call("Write", { file_path: "a.md", content: "1\n2\n3\n" });
  const [preview] = call("Write", { file_path: "a.md", content: "1\n2" });
  const failed = call("Write", { file_path: "a.md", content: "1\n2" }, { text: "<tool_use_error>File has not been read yet.</tool_use_error>", exitCode: 1 });
  const steps = readSteps([whole, { ...preview, payloadChars: 9_000 }, ...failed]);
  expect(steps.map(({ kind, lines, failed: torn }) => [kind, lines, torn])).toEqual([
    ["edit", { added: 3, removed: 0 }, false], ["edit", null, false], ["edit", { added: 0, removed: 0 }, true],
  ]);
  // Its size is known all the same, so the figure is as wide as the work was.
  expect(steps[1].weight).toBeGreaterThan(steps[0].weight);
});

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
  const trace = Array.from({ length: 700 }, () => call("WebSearch", { query: "css" }, { text: "ok" })).flat();
  const { draft, bands } = weaveTurn(readSteps([...trace, ...call("Bash", { command: "npm test" }, { text: "no", exitCode: 1 })]), CUT);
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
