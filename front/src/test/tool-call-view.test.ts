import { describe, expect, it } from "vitest";
import type { ChatTraceEvent } from "../services/types";
import { ansiSegments } from "../utils/ansiText";
import { editNotice, toolCallView, toolOutcome, type FileChange } from "../utils/toolCallView";

function call(toolName: string, rawType: string, payload: unknown): ChatTraceEvent {
  return { kind: "tool_call", summary: toolName, toolName, rawType, payload };
}

function result(payload: unknown, summary = ""): ChatTraceEvent {
  return { kind: "tool_result", summary, payload };
}

function commandsOf(event: ChatTraceEvent) {
  const view = toolCallView(event);
  return view?.kind === "command" ? view.commands : null;
}

function filesOf(event: ChatTraceEvent): FileChange[] {
  const view = toolCallView(event);
  return view?.kind === "edit" ? view.files : [];
}

function diffText(change: FileChange | undefined) {
  return change?.runs.map((run) => run.text).join("\n");
}

const PATCH = [
  "*** Begin Patch",
  "*** Update File: src/a.ts",
  "@@",
  " keep",
  "-old",
  "+new",
  "*** Add File: src/b.ts",
  "+first",
  "*** End Patch",
].join("\n");

describe("toolCallView", () => {
  it("finds the command in the events of every CLI", () => {
    const expected = ["git status"];
    expect(commandsOf(call("Bash", "tool_use", { command: "git status", description: "Show status" }))).toEqual(expected);
    expect(commandsOf(call("command_execution", "command_execution", { command: "/bin/bash -lc 'git status'" }))).toEqual(expected);
    expect(commandsOf(call("exec_command", "function_call", { arguments: { cmd: "git status", workdir: "/w" } }))).toEqual(expected);
    expect(commandsOf(call("bash", "deepseek_tool_call", { tool: "bash", input: { command: "git status" } }))).toEqual(expected);
    expect(commandsOf(call("shell", "opencode_tool_call", { tool: "shell", input: { command: "git status" } }))).toEqual(expected);
    expect(commandsOf(call("run_command", "antigravity_tool", { parameters: { CommandLine: "git status" } }))).toEqual(expected);
    expect(commandsOf(call("mcp__tcb-remote__exec", "tool_use", { commands: ["cd app", "git status"] }))).toEqual(["cd app", "git status"]);
  });

  it("unwraps the shell Codex starts, whatever its quoting and platform", () => {
    const unwrap = (command: string) => commandsOf(call("command_execution", "command_execution", { command }))?.[0];
    expect(unwrap(`/bin/bash -lc "echo \\"a \\$B\\" && ls"`)).toBe(`echo "a $B" && ls`);
    expect(unwrap(`/bin/zsh -lc 'echo '"'"'hi'"'"''`)).toBe("echo 'hi'");
    expect(unwrap(`'C:\\Program Files\\PowerShell\\7\\pwsh.exe' -NoProfile -Command 'Get-Location'`)).toBe("Get-Location");
    // A command of its own that merely starts a shell keeps its text.
    expect(unwrap("bash -x build.sh")).toBe("bash -x build.sh");
    expect(unwrap(`bash -lc "unterminated`)).toBe(`bash -lc "unterminated`);
  });

  it("reads the commands of a Codex script only when they are written out", () => {
    const script = (source: string) => toolCallView(call("exec", "custom_tool_call", source));
    expect(script('// @exec: {"yield_time_ms": 1}\nconst r = await tools.exec_command({cmd: "git \\"x\\"\\nls", workdir: "/w"}); text(r.output)'))
      .toMatchObject({ commands: ['git "x"\nls'], script: false });
    expect(script("await eval(load('run'))(`git status`)")).toMatchObject({ commands: ["git status"], script: false });
    const computed = "for (const f of files) await tools.exec_command({cmd: `cat ${f}`});";
    expect(script(computed)).toMatchObject({ commands: [computed], script: true });
    const mixed = 'await tools.exec_command({cmd: "ls"}); await tools.view_image({path: "a.png"});';
    expect(script(mixed)).toMatchObject({ commands: [mixed], script: true });
  });

  it("reads patches as one change per file, also inside a Codex script", () => {
    const events = [
      call("apply_patch", "custom_tool_call", PATCH),
      call("apply_patch", "deepseek_tool_call", { input: { input: PATCH } }),
      call("patch", "opencode_tool_call", { input: { patchText: PATCH } }),
      call("exec", "custom_tool_call", `const patch = ${JSON.stringify(PATCH)};\ntext(await tools.apply_patch(patch));`),
    ];
    for (const event of events) {
      const files = filesOf(event);
      expect(files.map(({ path, action, added, removed }) => [path, action, added, removed])).toEqual([
        ["src/a.ts", "update", 1, 1],
        ["src/b.ts", "add", 1, 0],
      ]);
      expect(diffText(files[0])).toBe(" keep\n-old\n+new");
    }
  });

  it("compares the old and new text of replace-style edits", () => {
    const before = "a\nb\nc\n";
    const after = "a\nB\nc\n";
    const edits = [
      call("Edit", "tool_use", { file_path: "x.py", old_string: before, new_string: after }),
      call("edit", "opencode_tool_call", { input: { path: "x.py", oldString: before, newString: after } }),
      call("mcp__tcb-remote__edit", "mcp_tool_call", { arguments: { path: "x.py", old_text: before, new_text: after } }),
      call("replace_file_content", "antigravity_tool", { parameters: { TargetFile: "x.py", TargetContent: before, ReplacementContent: after } }),
    ];
    for (const event of edits) {
      expect(filesOf(event)).toMatchObject([{ path: "x.py", action: "update", added: 1, removed: 1 }]);
      expect(diffText(filesOf(event)[0])).toBe(" a\n-b\n+B\n c");
    }
  });

  it("folds long unchanged stretches and keeps the lines next to a change", () => {
    const lines = Array.from({ length: 30 }, (_, index) => `line ${index + 1}`);
    const changed = lines.map((line) => line === "line 15" ? "changed" : line);
    const [file] = filesOf(call("Edit", "tool_use", { file_path: "x", old_string: lines.join("\n"), new_string: changed.join("\n") }));
    expect(diffText(file)?.split("\n")).toEqual([
      "⋯ 11 行未改动", " line 12", " line 13", " line 14", "-line 15", "+changed", " line 16", " line 17", " line 18", "⋯ 12 行未改动",
    ]);
  });

  it("reads Codex change lists: diffs of updates, whole text of new and deleted files", () => {
    const changes = [
      { path: "/w/a.ts", kind: { type: "update", move_path: null }, diff: "@@ -1,2 +1,2 @@\n keep\n--- old\n+++ new\n" },
      { path: "/w/b.ts", kind: { type: "add" }, diff: "one\ntwo\n" },
      { path: "/w/c.ts", kind: "delete", diff: "gone\n" },
    ];
    for (const payload of [{ arguments: changes }, { changes }]) {
      const files = filesOf(call("apply_patch", "arguments" in payload ? "function_call" : "file_change", payload));
      expect(files.map(diffText)).toEqual(["@@ -1,2 +1,2 @@\n keep\n--- old\n+++ new", "+one\n+two", "-gone"]);
      expect(files.map(({ added, removed }) => [added, removed])).toEqual([[1, 1], [2, 0], [0, 1]]);
    }
  });

  it("shows a written file as added text and leaves other tools alone", () => {
    expect(filesOf(call("Write", "tool_use", { file_path: "n.md", content: "# Hi\n" }))).toMatchObject([{ action: "write", added: 1, removed: 0 }]);
    for (const event of [
      call("Read", "tool_use", { file_path: "a.py" }),
      call("str_replace_editor", "deepseek_tool_call", { input: { command: "view", path: "a.py" } }),
      call("mcp__browser__act", "tool_use", { command: "click" }),
      call("Bash", "tool_use", undefined),
    ]) {
      expect(toolCallView(event)).toBeNull();
    }
  });
});

describe("toolOutcome", () => {
  it("separates the output from what each CLI adds for the model", () => {
    const exec = "Chunk ID: 1a2b\nWall time: 0.5 seconds\nProcess exited with code 2\nOriginal token count: 9\nOutput:\nboom\n";
    expect(toolOutcome(result({ output: exec }))).toMatchObject({ text: "boom", exitCode: 2, failed: true, seconds: 0.5 });
    expect(toolOutcome(result({ content: "Exit code 1\nboom", is_error: true }))).toMatchObject({ text: "boom", exitCode: 1, failed: true });
    expect(toolOutcome(result({ result: "boom\n[exit code: 3]", status: "ok" }))).toMatchObject({ text: "boom", exitCode: 3, failed: true });
    expect(toolOutcome(result({ aggregated_output: "fine\n", exit_code: 0, status: "completed" }))).toMatchObject({ text: "fine", exitCode: 0, failed: false });
    expect(toolOutcome(result({ output: null, error: "denied" }))).toMatchObject({ text: "denied", failed: true });
    expect(toolOutcome(result([
      { type: "input_text", text: "Script completed\nWall time 1.2 seconds\nOutput:\n" },
      { type: "input_text", text: JSON.stringify({ chunk_id: "c", exit_code: 0, output: "fine\n", wall_time_seconds: 1 }) },
    ]))).toMatchObject({ text: "fine", exitCode: 0, failed: false, seconds: 1.2 });
    const remote = JSON.stringify({ stdout: "out\n", stderr: "err\n", returncode: 4, output_truncated: false });
    expect(toolOutcome(result({ content: [{ type: "text", text: remote }] }))).toMatchObject({ text: "out\nerr", exitCode: 4 });
  });

  it("knows a command that goes on in the background from one that ended", () => {
    const running = "Wall time: 10 seconds\nProcess running with session ID 7\nOutput:\npartial";
    expect(toolOutcome(result({ output: running }))).toMatchObject({ text: "partial", stillRunning: true, failed: false });
    expect(toolOutcome(result({ content: "" }, "工具调用已返回"))).toEqual({ text: "", failed: false, stillRunning: false });
  });

  it("adds an edit's answer to its diff only when it is more than the usual confirmation", () => {
    const notice = (payload: unknown) => editNotice(toolOutcome(result(payload)));
    expect(notice({ content: "The file /w/a.py has been updated successfully." })).toBeNull();
    expect(notice({ output: "Success. Updated the following files:\nM a.py\n" })).toBeNull();
    expect(notice({ output: "apply_patch verification failed: no match" })).toEqual({ text: "apply_patch verification failed: no match", failed: true });
    expect(notice({ content: "<tool_use_error>String to replace not found.</tool_use_error>", is_error: true }))
      .toEqual({ text: "String to replace not found.", failed: true });
    expect(notice({ output: "12 tests passed" })).toEqual({ text: "12 tests passed", failed: false });
  });
});

describe("ansiSegments", () => {
  it("keeps the theme's colours and drops every other control sequence", () => {
    expect(ansiSegments("\x1b[1;32mok\x1b[0m done \x1b[38;5;196mred\x1b[39m\x1b[2K\x1b]0;title\x07!")).toEqual([
      { text: "ok", color: "var(--terminal-green)", bold: true },
      { text: " done red!" },
    ]);
  });

  it("shows a redrawn progress line in its last state", () => {
    expect(ansiSegments("10%\r50%\r100%\r\nready\r\n")).toEqual([{ text: "100%\nready\n" }]);
  });
});
