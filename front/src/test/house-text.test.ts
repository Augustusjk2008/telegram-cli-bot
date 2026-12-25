import { describe, expect, test } from "vitest";
import { readSteps, type WorkStep } from "../chat/workSteps";
import { excerptOf, NOTHING, type Excerpt, type LineKind } from "../house/stage/text";
import type { ChatTraceEvent } from "../services/types";

type Event = ChatTraceEvent;
type LineTuple = readonly [LineKind, string] | readonly [LineKind, string, number];
type Want = { path: string; more?: boolean; lines: readonly LineTuple[] };
type Case = { name: string; ops: readonly string[]; events: Event[]; wants: readonly Want[] };

function claude(id: string, tool: string, input: Record<string, unknown>, content: string, isError = false): Event[] {
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "tool_use", toolName: tool, title: tool, callId: id,
      summary: "", payload: input,
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "tool_result", callId: id, summary: content,
      payload: { content, is_error: isError },
    },
  ];
}

function command(id: string, commandLine: string, output: string, exitCode: number, status = exitCode === 0 ? "completed" : "failed"): Event[] {
  const payload = {
    command: commandLine, aggregated_output: output, exit_code: exitCode, status,
  };
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "command_execution", title: "command_execution",
      toolName: "command_execution", callId: id, summary: commandLine,
      payload: { command: commandLine, aggregated_output: "", exit_code: "", status: "in_progress" },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "command_execution", callId: id,
      summary: output, payload,
    },
  ];
}

function codexChange(id: string, changes: unknown[], output = "Success.", status = "completed"): Event[] {
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "file_change", title: "apply_patch",
      toolName: "apply_patch", callId: id, summary: "src/a.ts", payload: { changes },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "file_change", callId: id, summary: output,
      payload: { output, status },
    },
  ];
}

function serverPatch(id: string, changes: unknown[]): Event[] {
  const item = { id: `${id}-patch`, type: "fileChange", changes, status: "completed" };
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "function_call", title: "apply_patch",
      toolName: "apply_patch", callId: id, summary: JSON.stringify(changes),
      payload: { arguments: changes, raw_arguments: JSON.stringify(changes) },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "function_call_output", callId: id,
      summary: JSON.stringify(item), payload: { output: JSON.stringify(item) },
    },
  ];
}

function opencode(id: string, tool: string, input: Record<string, unknown>, answer: {
  output?: string; error?: string | null; status?: string;
}): Event[] {
  const status = answer.status ?? "completed";
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "opencode_tool_call", title: tool, toolName: tool,
      callId: id, summary: "",
      payload: { step: 1, part_id: `${id}-part`, tool, title: tool, call_id: id, input, status },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "opencode_tool_result", callId: id,
      summary: answer.output ?? answer.error ?? "",
      payload: {
        step: 1, part_id: `${id}-part`, tool, title: tool, status,
        output: answer.output ?? null, error: answer.error ?? null,
      },
    },
  ];
}

function deepseek(id: string, tool: string, input: Record<string, unknown>, result: string, status = "completed"): Event[] {
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "deepseek_tool_call", title: tool, toolName: tool,
      callId: id, summary: "",
      payload: { turn: 1, step: 1, type: "tool_call", callId: id, tool, input },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "deepseek_tool_result", callId: id,
      summary: result,
      payload: { turn: 1, step: 1, type: "tool_result", callId: id, status, result },
    },
  ];
}

function antigravity(id: string, tool: string, parameters: Record<string, unknown>, answer: {
  output?: string; error?: string | null;
}): Event[] {
  return [
    {
      id: `${id}-call`, kind: "tool_call", rawType: "antigravity_tool", title: tool, toolName: tool,
      callId: `${id}:1:${tool}`, summary: "",
      payload: { parameters },
    },
    {
      id: `${id}-result`, kind: "tool_result", rawType: "antigravity_tool_result", callId: `${id}:1:${tool}`,
      summary: answer.error ?? answer.output ?? "",
      payload: { output: answer.output ?? null, error: answer.error ?? null },
    },
  ];
}

const trace = (...groups: Event[][]): Event[] => groups.flat();

const CASES: readonly Case[] = [
  {
    name: "Claude",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      claude("c-edit", "Edit", {
        file_path: "src/a.ts", old_string: "one\ntwo\nthree\n", new_string: "one\nTWO\nthree\n",
      }, "The file /src/a.ts has been updated successfully."),
      claude("c-run", "Bash", { command: "cd /repo && npm test", description: "Run tests" }, "ok"),
      claude("c-fail", "Bash", { command: "npm test" }, "Exit code 1\nboom", true),
      claude("c-read", "Read", { file_path: "src/a.ts", offset: 1, limit: 2 }, "     1→const a = 1;\n     2→const b = 2;"),
      claude("c-search", "Grep", { pattern: "needle", path: "src/a.ts" }, "src/a.ts:2:const needle = 1;"),
    ),
    wants: [
      {
        path: "src/a.ts",
        lines: [["text", "one"], ["del", "two"], ["add", "TWO"], ["text", "three"]],
      },
      {
        path: "",
        lines: [["command", "npm test"], ["output", "ok"]],
      },
      {
        path: "",
        lines: [["command", "npm test"], ["error", "boom"]],
      },
      {
        path: "src/a.ts",
        lines: [["text", "const a = 1;", 1], ["text", "const b = 2;", 2]],
      },
      {
        path: "src/a.ts",
        lines: [["hit", "src/a.ts:2:const needle = 1;"]],
      },
    ],
  },
  {
    name: "Codex",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      codexChange("x-edit", [{
        path: "src/a.ts", kind: "update",
        diff: "@@ -1,2 +1,2 @@\n one\n-two\n+TWO\n@@ -8 +8 @@\n-old\n+new\n",
      }]),
      command("x-run", "/bin/bash -lc 'npm test'", "ok\n", 0),
      command("x-fail", "/bin/bash -lc 'npm test'", "boom\n", 2, "failed"),
      command("x-read", "cat -n src/a.ts", "     1\tconst a = 1;\n     2\tconst b = 2;\n", 0),
      command("x-search", "rg -n --with-filename needle src/a.ts", "src/a.ts:2:const needle = 1;\n", 0),
    ),
    wants: [
      {
        path: "src/a.ts",
        lines: [
          ["gap", "@@ -1,2 +1,2 @@"], ["text", "one"], ["del", "two"], ["add", "TWO"],
          ["gap", "@@ -8 +8 @@"], ["del", "old"], ["add", "new"],
        ],
      },
      { path: "", lines: [["command", "npm test"], ["output", "ok"]] },
      { path: "", lines: [["command", "npm test"], ["error", "boom"]] },
      { path: "src/a.ts", lines: [["text", "const a = 1;", 1], ["text", "const b = 2;", 2]] },
      { path: "src/a.ts", lines: [["hit", "src/a.ts:2:const needle = 1;"]] },
    ],
  },
  {
    name: "Codex Server",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      serverPatch("s-edit", [{ path: "src/a.ts", kind: "update", diff: "@@ -1 +1 @@\n-old\n\\ No newline at end of file\n+new\n\\ No newline at end of file\n" }]),
      command("s-run", "/bin/bash -lc 'npm test'", "ok\n", 0),
      command("s-fail", "/bin/bash -lc 'npm test'", "boom\n", 1, "failed"),
      command("s-read", "sed -n 1,2p src/a.ts", "const a = 1;\nconst b = 2;\n", 0),
      command("s-search", "grep -rn needle src/a.ts", "src/a.ts:2:const needle = 1;\n", 0),
    ),
    wants: [
      {
        path: "src/a.ts",
        lines: [["gap", "@@ -1 +1 @@"], ["del", "old"], ["add", "new"]],
      },
      { path: "", lines: [["command", "npm test"], ["output", "ok"]] },
      { path: "", lines: [["command", "npm test"], ["error", "boom"]] },
      { path: "src/a.ts", lines: [["text", "const a = 1;"], ["text", "const b = 2;"]] },
      { path: "src/a.ts", lines: [["hit", "src/a.ts:2:const needle = 1;"]] },
    ],
  },
  {
    name: "OpenCode",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      opencode("o-edit", "edit", {
        path: "src/a.ts", oldString: "one\ntwo\n", newString: "one\nTWO\n",
      }, { output: "done" }),
      opencode("o-run", "shell", { command: "cd /repo && npm test" }, { output: "ok" }),
      opencode("o-fail", "shell", { command: "npm test" }, { output: "", error: "boom", status: "failed" }),
      opencode("o-read", "read", { path: "src/a.ts", offset: 1, limit: 2 }, {
        output: "00001| const a = 1;\n00002| const b = 2;",
      }),
      opencode("o-search", "grep", { pattern: "needle", path: "src/a.ts" }, {
        output: "src/a.ts:2:const needle = 1;",
      }),
    ),
    wants: [
      { path: "src/a.ts", lines: [["text", "one"], ["del", "two"], ["add", "TWO"]] },
      { path: "", lines: [["command", "npm test"], ["output", "ok"]] },
      { path: "", lines: [["command", "npm test"], ["error", "boom"]] },
      { path: "src/a.ts", lines: [["text", "const a = 1;", 1], ["text", "const b = 2;", 2]] },
      { path: "src/a.ts", lines: [["hit", "src/a.ts:2:const needle = 1;"]] },
    ],
  },
  {
    name: "DeepSeek Harness",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      deepseek("d-edit", "edit", {
        path: "src/a.ts", old_text: "one\ntwo\n", new_text: "one\nTWO\n",
      }, "done"),
      deepseek("d-run", "bash", { command: "npm test" }, "ok"),
      deepseek("d-fail", "bash", { command: "npm test" }, "boom\n[exit code: 1]", "failed"),
      deepseek("d-read", "read", { path: "src/a.ts" }, "1: const a = 1;\n2: const b = 2;"),
      deepseek("d-search", "grep", { pattern: "needle", path: "src/a.ts" }, "src/a.ts:2:const needle = 1;"),
    ),
    wants: [
      { path: "src/a.ts", lines: [["text", "one"], ["del", "two"], ["add", "TWO"]] },
      { path: "", lines: [["command", "npm test"], ["output", "ok"]] },
      { path: "", lines: [["command", "npm test"], ["error", "boom"]] },
      { path: "src/a.ts", lines: [["text", "const a = 1;", 1], ["text", "const b = 2;", 2]] },
      { path: "src/a.ts", lines: [["hit", "src/a.ts:2:const needle = 1;"]] },
    ],
  },
  {
    name: "Antigravity",
    ops: ["edit", "run", "failed run", "read", "search"],
    events: trace(
      antigravity("g-edit", "replace_file_content", {
        TargetFile: "src/a.ts", TargetContent: "one\ntwo\n", ReplacementContent: "one\nTWO\n",
      }, { output: "done" }),
      antigravity("g-run", "run_command", { CommandLine: "cd /repo && npm test" }, { output: "ok" }),
      antigravity("g-fail", "run_command", { CommandLine: "npm test" }, { output: "", error: "boom" }),
      antigravity("g-read", "view_file", { AbsolutePath: "src/a.ts", StartLine: 1, EndLine: 2 }, {
        output: "1: const a = 1;\n2: const b = 2;",
      }),
      antigravity("g-search", "grep_search", { AbsolutePath: "src/a.ts", Query: "needle" }, {
        output: "src/a.ts:2:const needle = 1;",
      }),
    ),
    wants: [
      { path: "src/a.ts", lines: [["text", "one"], ["del", "two"], ["add", "TWO"]] },
      { path: "", lines: [["command", "npm test"], ["output", "ok"]] },
      { path: "", lines: [["command", "npm test"], ["error", "boom"]] },
      { path: "src/a.ts", lines: [["text", "const a = 1;", 1], ["text", "const b = 2;", 2]] },
      { path: "src/a.ts", lines: [["hit", "src/a.ts:2:const needle = 1;"]] },
    ],
  },
];

function shape(excerpt: Excerpt) {
  return {
    path: excerpt.path,
    more: excerpt.more,
    lines: excerpt.lines.map((row): LineTuple => row.no === undefined ? [row.kind, row.text] : [row.kind, row.text, row.no]),
  };
}

function want(value: Want) {
  return { path: value.path, more: Boolean(value.more), lines: value.lines.map((row) => [...row]) };
}

describe("excerptOf across every CLI", () => {
  for (const item of CASES) {
    test(item.name, () => {
      const steps = readSteps(item.events);
      expect(steps).toHaveLength(item.ops.length);
      item.wants.forEach((expected, index) => {
        const got = excerptOf(steps[index]);
        expect(shape(got)).toEqual(want(expected));
        expect(excerptOf(steps[index])).toEqual(got);
      });
    });
  }
});

describe("excerptOf details", () => {
  test("write rows are additions, also one file before another", () => {
    const write = readSteps(claude("w", "Write", { file_path: "src/new.ts", content: "one\ntwo\n" }, "created"))[0];
    expect(shape(excerptOf(write))).toEqual(want({
      path: "src/new.ts", lines: [["add", "one"], ["add", "two"]],
    }));

    const patch = [
      "*** Begin Patch",
      "*** Add File: notes.txt",
      "*** Update File: src/a.ts",
      "@@",
      "-old",
      "+new",
      "*** End Patch",
    ].join("\n");
    const multi = readSteps([{
      id: "multi", kind: "tool_call", rawType: "custom_tool_call", title: "apply_patch", toolName: "apply_patch",
      callId: "multi", summary: "notes.txt, src/a.ts", payload: patch,
    }])[0];
    expect(shape(excerptOf(multi))).toEqual(want({
      path: "src/a.ts", lines: [["file", "src/a.ts"], ["del", "old"], ["add", "new"]],
    }));
  });

  test("what is looked for on the web is no result", () => {
    const events = claude("w", "WebSearch", { query: "partial index" }, "Found one page.");
    const [call, result] = events;
    expect(shape(excerptOf(readSteps([{ ...call, summary: "partial index" }])[0]))).toEqual(want({ path: "", lines: [] }));
    expect(shape(excerptOf(readSteps([{ ...call, summary: "partial index" }, result])[0]))).toEqual(want({ path: "", lines: [["output", "Found one page."]] }));
  });

  test("a cut edit keeps what is known and says more", () => {
    const oldOnly = { file_path: "src/a.ts", old_string: "alpha\nbeta" };
    for (const payloadChars of [undefined, 900]) {
      const step = readSteps([{
        id: `cut-${payloadChars}`, kind: "tool_call", rawType: "tool_use", title: "Edit", toolName: "Edit",
        callId: "cut", summary: "", payload: oldOnly, ...(payloadChars === undefined ? {} : { payloadChars }),
      }])[0];
      expect(shape(excerptOf(step))).toEqual(want({
        path: "src/a.ts", more: true, lines: [["del", "alpha"], ["del", "beta"]],
      }));
    }

    const cutWrite = readSteps([{
      id: "cut-write", kind: "tool_call", rawType: "tool_use", title: "Write", toolName: "Write",
      callId: "w", summary: "", payload: { file_path: "src/new.ts", content: "one\ntwo" }, payloadChars: 500,
    }])[0];
    expect(shape(excerptOf(cutWrite))).toEqual(want({
      path: "src/new.ts", more: true, lines: [["add", "one"], ["add", "two"]],
    }));
  });

  test("most limits rows and marks more; before a result a command is alone", () => {
    const many = readSteps(claude("m", "Write", {
      file_path: "x.txt", content: Array.from({ length: 30 }, (_, index) => `line ${index}`).join("\n"),
    }, "ok"))[0];
    expect(shape(excerptOf(many, 3))).toEqual(want({
      path: "x.txt", more: true, lines: [["add", "line 0"], ["add", "line 1"], ["add", "line 2"]],
    }));
    expect(excerptOf(many).lines).toHaveLength(24);
    expect(excerptOf(many).more).toBe(true);
    expect(shape(excerptOf(many, 0))).toEqual(want({ path: "x.txt", more: true, lines: [] }));

    const running = readSteps([{
      id: "run", kind: "tool_call", rawType: "command_execution", title: "command_execution",
      toolName: "command_execution", callId: "run", summary: "npm test",
      payload: { command: "/bin/bash -lc 'npm test'", aggregated_output: "", exit_code: "", status: "in_progress" },
    }])[0];
    expect(shape(excerptOf(running))).toEqual(want({
      path: "", lines: [["command", "npm test"]],
    }));

    const partial = readSteps([
      {
        id: "bg", kind: "tool_call", rawType: "command_execution", title: "command_execution",
        toolName: "command_execution", callId: "bg", summary: "npm test",
        payload: { command: "npm test", aggregated_output: "", exit_code: "", status: "in_progress" },
      },
      {
        id: "bgr", kind: "tool_result", rawType: "command_execution", callId: "bg",
        summary: "partial",
        payload: { output: "Wall time: 10 seconds\nProcess running with session ID 7\nOutput:\npartial\n" },
      },
    ])[0];
    expect(shape(excerptOf(partial))).toEqual(want({
      path: "", more: true, lines: [["command", "npm test"], ["output", "partial"]],
    }));
  });

  test("a long command keeps its beginning and the end of what it wrote, and nothing is left out in silence", () => {
    const rows = (word: string, count: number) => Array.from({ length: count }, (_, index) => `${word} ${index}`);
    const kinds = ({ lines }: Excerpt) => lines.map(({ kind }) => kind);
    const long = excerptOf(readSteps(claude("l", "Bash", { command: "npm test" }, rows("line", 61).join("\n")))[0]);
    expect(long.lines[0]).toEqual({ kind: "command", text: "npm test" });
    expect(long.lines[1].kind).toBe("gap");
    expect(long.lines.at(-1)).toEqual({ kind: "output", text: "line 60" });
    const script = excerptOf(readSteps(claude("h", "Bash", { command: rows("print", 30).join("\n") }, rows("line", 30).join("\n")))[0]);
    expect(script.lines[0].text).toBe("print 0");
    expect(kinds(script).indexOf("gap")).toBe(kinds(script).lastIndexOf("command") + 1);
    expect(script.lines.at(-1)!.text).toBe("line 29");
    // The host has cut the command itself.
    const [call] = claude("c", "Bash", { command: "python - <<'E'\nprint" }, "");
    expect(kinds(excerptOf(readSteps([{ ...call, payloadChars: 900 }])[0]))).toEqual(["command", "command", "gap"]);
  });

  test("numbers are those of lines only if they count them", () => {
    const numbered = (commandLine: string, output: string) => shape(excerptOf(readSteps(command("n", commandLine, output, 0))[0])).lines.filter(([kind]) => kind === "text");
    const plain = (commandLine: string, output: string) => expect(numbered(commandLine, output), commandLine).toEqual(output.split("\n").map((text) => ["text", text]));
    plain("cat server.log", "12:30:11 GET /a\n12:30:12 GET /b\n13:00:00 GET /c");
    plain("cat ports.yml", "8080: web\n8081: api\n8082: admin");
    plain("tail -2 server.log", "7: first\n8: second");
    // A program that numbers lines may be shown a text whose own numbers mean something else.
    plain("cat -b times.log | tail -2", "12:30:11 GET /a\n12:30:12 GET /b");
    expect(numbered("cat -n a.ts | head -4", "     1\tone\n     2\t\n     3\tthree")).toEqual([["text", "one", 1], ["text", "", 2], ["text", "three", 3]]);
    // Between two parts of a file there may be a row without a number.
    expect(shape(excerptOf(readSteps(claude("p", "Read", { file_path: "a.ts" }, "     8→one\n     9→two\n...\n    40→three"))[0])).lines).toEqual([["text", "one", 8], ["text", "two", 9], ["text", "..."], ["text", "three", 40]]);
  });

  test("a file that could not be read says why, and that is no code", () => {
    const [read] = readSteps(claude("f", "Read", { file_path: "a.ts" }, "File does not exist.", true));
    expect(shape(excerptOf(read)).lines).toEqual([["error", "File does not exist."]]);
    const [search] = readSteps(claude("s", "Grep", { pattern: "(" }, "regex parse error: unclosed group", true));
    expect(shape(excerptOf(search)).lines).toEqual([["error", "regex parse error: unclosed group"]]);
  });

  test("a refused change is not told as if it had been made, and every file of a patch has its name", () => {
    const refused = readSteps(claude("r", "Edit", { file_path: "a.ts", old_string: "  old\n  rest", new_string: "  new\n  rest" }, "String to replace not found in file.", true))[0];
    expect(shape(excerptOf(refused))).toEqual(want({ path: "a.ts", lines: [["error", "String to replace not found in file."], ["text", "old"], ["text", "rest"]] }));
    const patch = "*** Begin Patch\n*** Update File: a.ts\n@@\n-a\n+b\n*** Update File: b.ts\n@@\n+c\n*** End Patch";
    const [several] = readSteps([{ id: "p", kind: "tool_call", rawType: "custom_tool_call", title: "apply_patch", toolName: "apply_patch", callId: "p", summary: "", payload: patch }]);
    expect(shape(excerptOf(several))).toEqual(want({ path: "a.ts", lines: [["file", "a.ts"], ["del", "a"], ["add", "b"], ["file", "b.ts"], ["add", "c"]] }));
  });

  test("cleans ANSI, controls, redraws, tabs, indent, trailing blanks and wide rows", () => {
    const text = `\x1b[32m10%\r50%\r100%\x1b[0m\x07\n\tindented  \n\n${"x".repeat(250)}`;
    const say = readSteps([{ id: "say", kind: "commentary", summary: text }])[0];
    const got = excerptOf(say);
    expect(got.path).toBe("");
    expect(got.more).toBe(false);
    expect(got.lines).toEqual([
      { kind: "prose", text: "100%" },
      { kind: "prose", text: "  indented" },
      { kind: "prose", text: "" },
      { kind: "prose", text: `${"x".repeat(199)}…` },
    ]);
    expect(got.lines[3].text).toHaveLength(200);

    const indented = readSteps(claude("indent", "Read", { file_path: "src/a.ts" }, "     1→    one\n     2→    two\n    "))[0];
    expect(shape(excerptOf(indented))).toEqual(want({
      path: "src/a.ts", lines: [["text", "one", 1], ["text", "two", 2]],
    }));
  });

  test("half a sign at the end of a row says that the row goes on", () => {
    const wrote = "合计是在税前\uFFFD\nplain\n图谱\uFFFD · branch\n1:\uFFFD\uFFFDת\uFFFD\n\uFFFD";
    const [step] = readSteps(claude("half", "Bash", { command: "cut -c1-20 a.md" }, wrote));
    expect(excerptOf(step).lines.map(({ text }) => text).slice(-5)).toEqual(["合计是在税前…", "plain", "图谱\uFFFD · branch", "1:\uFFFD\uFFFDת\uFFFD", "\uFFFD"]);
    // In a change it would be a sign of the file.
    const [edit] = readSteps(claude("half-edit", "Edit", { file_path: "/a.md", old_string: "a\uFFFD", new_string: "b\uFFFD" }, "ok"));
    expect(excerptOf(edit).lines.map(({ text }) => text)).toEqual(["a\uFFFD", "b\uFFFD"]);
  });

  test("a search through a shell stays one after what only prepares it", () => {
    const [step] = readSteps(claude("prepared", "Bash", { command: "S=src; cd /repo\nrg -n needle $S" }, "src/a.ts:2:const needle = 1;"));
    expect(shape(excerptOf(step))).toEqual(want({ path: "", lines: [["hit", "src/a.ts:2:const needle = 1;"]] }));
  });

  test("a team shows what a helper was asked for, never the JSON of its tools", () => {
    const told = (tool: string, input: Record<string, unknown>, content: string, isError = false) => shape(excerptOf(readSteps(claude("t", `mcp__tcb-cluster__${tool}`, input, content, isError))[0]));
    expect(told("ask_agent", { agent_id: "tester", message: "Run the tests.\nReport the failures." }, '{"ok": true, "data": {}}')).toEqual(want({ path: "", lines: [["prose", "Run the tests."], ["prose", "Report the failures."]] }));
    expect(told("wait_agent_messages", { run_id: "clr_1", wait_seconds: 60 }, '{"ok": true, "messages": []}')).toEqual(want({ path: "", lines: [] }));
    expect(told("ask_agent", { agent_id: "tester", message: "Run the tests." }, "no free slot", true)).toEqual(want({ path: "", lines: [["error", "no free slot"]] }));
  });

  test("broken inputs never throw and return plain data", () => {
    const steps = readSteps([
      { id: "b1", kind: "tool_call", rawType: "tool_use", toolName: "Read", callId: "b1", summary: "" },
      {
        id: "b2", kind: "tool_call", rawType: "tool_use", toolName: "Edit", callId: "b2", summary: "",
        payload: "{\"file_path\":", payloadChars: 4000,
      },
      {
        id: "b3", kind: "tool_call", rawType: "tool_use", toolName: "Edit", callId: "b3", summary: "",
        payload: { file_path: 42, old_string: [], new_string: {} },
      },
      ...claude("b4", "Read", { file_path: "src/a.ts" }, ""),
    ]);
    steps[3].result = {
      id: "b4-r", kind: "tool_result", rawType: "tool_result", callId: "b4",
      summary: "     1→x", payload: null, summaryChars: 900,
    };
    const results = steps.map((step) => excerptOf(step));
    expect(results[0]).toEqual(NOTHING);
    expect(shape(results[1])).toEqual(want({ path: "", more: true, lines: [] }));
    expect(shape(results[2])).toEqual(want({ path: "", lines: [] }));
    expect(shape(results[3])).toEqual(want({
      path: "src/a.ts", more: true, lines: [["text", "x", 1]],
    }));
    for (const result of results) {
      expect(JSON.parse(JSON.stringify(result))).toEqual(result);
      for (const row of result.lines) {
        expect(Object.keys(row).every((key) => key === "kind" || key === "text" || key === "no")).toBe(true);
        expect(typeof row.text).toBe("string");
      }
    }
    expect(excerptOf(null as unknown as WorkStep)).toEqual(NOTHING);
    expect(excerptOf({} as WorkStep)).toEqual(NOTHING);
  });

  test("an ordinary step stays under 0.2 ms", () => {
    const rounds = 2000;
    const steps: WorkStep[] = [];
    for (let index = 0; index < rounds; index += 1) {
      steps.push(readSteps(claude(`bench-${index}`, "Bash", {
        command: "cd /repo && npm test -- --runInBand", description: "Run tests",
      }, "ok\n"))[0]);
    }
    for (let index = 0; index < 50; index += 1) excerptOf(steps[index]);
    const start = performance.now();
    for (const step of steps) excerptOf(step);
    const average = (performance.now() - start) / rounds;
    expect(average).toBeLessThan(0.2);
  });
});
