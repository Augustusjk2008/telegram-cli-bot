import { expect, test } from "vitest";
import { readSteps } from "../chat/workSteps";
import type { ChatTraceEvent } from "../services/types";
import { toolCall } from "./traceEvents";

test("folds a trace into steps that keep their identity while the turn grows", () => {
  const trace: ChatTraceEvent[] = [
    { id: "say", kind: "commentary", summary: "先看看。" },
    ...toolCall("Read", { file_path: "src/a.ts" }, { text: "1\n2\n3" }),
    ...toolCall("Edit", { file_path: "src/a.ts", old_string: "a\nb", new_string: "a\nc\nd" }, { text: "updated" }),
    ...toolCall("Bash", { command: "npm test" }, { text: "1 failed", exitCode: 1 }),
  ];
  const steps = readSteps(trace);
  expect(steps.map(({ kind, target, failed }) => [kind, target, failed])).toEqual([
    ["say", "", false], ["read", "src/a.ts", false], ["edit", "src/a.ts", false], ["run", "npm", true],
  ]);
  expect(steps[2].lines).toEqual({ added: 2, removed: 1 });

  const longer = readSteps([...trace, ...toolCall("Bash", { command: "npm run build" })]);
  expect(longer.slice(0, 4).every((step, index) => step === steps[index])).toBe(true);
  expect(longer[4].running).toBe(true);
});

test("an answer belongs to the latest call of its id, which a CLI may use again within the turn", () => {
  const [first, answer] = toolCall("Bash", { command: "npm test" }, { text: "ok" });
  const steps = readSteps([first, answer, { ...first, id: "again", payload: { command: "npm run build" } }]);
  expect(steps.map(({ headline, running }) => [headline, running])).toEqual([["npm test", false], ["npm run build", true]]);
});

test("an edit is only counted from its full text, and a failed one changed nothing", () => {
  const [whole] = toolCall("Write", { file_path: "a.md", content: "1\n2\n3\n" });
  const [preview] = toolCall("Write", { file_path: "a.md", content: "1\n2" });
  const failed = toolCall("Write", { file_path: "a.md", content: "1\n2" }, { text: "<tool_use_error>File has not been read yet.</tool_use_error>", exitCode: 1 });
  const steps = readSteps([whole, { ...preview, payloadChars: 9_000 }, ...failed]);
  expect(steps.map(({ kind, lines, failed: torn }) => [kind, lines, torn])).toEqual([
    ["edit", { added: 3, removed: 0 }, false], ["edit", null, false], ["edit", { added: 0, removed: 0 }, true],
  ]);
  // Its size is known all the same, so the figure is as wide as the work was.
  expect(steps[1].weight).toBeGreaterThan(steps[0].weight);
});
