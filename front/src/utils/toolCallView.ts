import type { ChatTraceEvent } from "../services/types";

/*
 * Reads a tool call as "a command that ran" or "files that changed", so the chat can show a small
 * terminal or a coloured diff. Every CLI has its own tool names and argument shapes; a call that is
 * not recognised here returns `null` and keeps its plain-text view.
 */

export type DiffLineKind = "add" | "delete" | "context" | "note";

/** Consecutive lines of one kind, each already carrying its `+`, `-` or space prefix. */
export type DiffRun = { kind: DiffLineKind; text: string };

export type FileChange = {
  path: string;
  /** `write`: the whole file was written; whether it existed before is not known. */
  action: "update" | "add" | "delete" | "write";
  movedTo?: string;
  runs: DiffRun[];
  added: number;
  removed: number;
};

export type CommandView = {
  kind: "command";
  commands: string[];
  /** The text is a program the CLI ran, not a shell command. */
  script: boolean;
  description: string;
  cwd: string;
};

export type EditView = { kind: "edit"; files: FileChange[] };

export type ToolCallView = CommandView | EditView;

export type ToolOutcome = {
  text: string;
  /** Left out when the CLI does not report one. */
  exitCode?: number;
  failed: boolean;
  /** The command goes on in the background; `text` is its output so far. */
  stillRunning: boolean;
  seconds?: number;
};

type DiffLine = { kind: DiffLineKind; text: string };

const COMMAND_TOOLS = new Set([
  "bash", "cmd", "command_execution", "exec", "exec_command", "local_shell", "monitor", "powershell",
  "pwsh", "run_command", "run_shell_command", "sh", "shell", "write_stdin", "zsh",
]);
const WRITE_TOOL = /^(?:write|create)(?:_|$)|^str_replace_editor$/;

/** Where each event type keeps the tool's arguments; others hold them directly in the payload. */
const ARGUMENTS_KEY: Record<string, string> = {
  antigravity_tool: "parameters",
  deepseek_tool_call: "input",
  function_call: "arguments",
  mcp_tool_call: "arguments",
  opencode_tool_call: "input",
};

const COMMAND_KEYS = ["command", "cmd", "CommandLine"];
const CWD_KEYS = ["workdir", "cwd", "Cwd"];
const PATH_KEYS = ["file_path", "filePath", "path", "TargetFile"];
const OLD_TEXT_KEYS = ["old_string", "oldString", "old_text", "old_str", "TargetContent"];
const NEW_TEXT_KEYS = ["new_string", "newString", "new_text", "new_str", "ReplacementContent"];
const CONTENT_KEYS = ["content", "file_text", "CodeContent"];
const PATCH_KEYS = ["input", "patch", "patchText"];

const PATCH_START = "*** Begin Patch";
/** Above this many compared line pairs a replacement is shown as removed plus added. */
const MAX_COMPARED_LINE_PAIRS = 250_000;
/** Unchanged lines kept beside a change; a longer unchanged stretch is folded. */
const CONTEXT_LINES = 3;

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function firstText(record: Record<string, unknown>, keys: readonly string[]) {
  for (const key of keys) {
    if (typeof record[key] === "string") {
      return record[key] as string;
    }
  }
  return undefined;
}

function splitLines(text: string) {
  return text ? text.replace(/\r\n/g, "\n").split("\n") : [];
}

/** The lines of a whole file: the newline that ends the last line does not start another one. */
function fileLines(text: string) {
  const lines = splitLines(text);
  if (lines[lines.length - 1] === "") {
    lines.pop();
  }
  return lines;
}

// ---------------------------------------------------------------------------------- file changes

const LINE_PREFIX: Record<DiffLineKind, string> = { add: "+", delete: "-", context: " ", note: "" };

function fileChange(
  path: string,
  action: FileChange["action"],
  lines: DiffLine[],
  movedTo?: string,
): FileChange {
  const runs: DiffRun[] = [];
  let added = 0;
  let removed = 0;
  let start = 0;
  while (start < lines.length) {
    const kind = lines[start].kind;
    let end = start;
    while (end < lines.length && lines[end].kind === kind) {
      end += 1;
    }
    runs.push({ kind, text: lines.slice(start, end).map((line) => LINE_PREFIX[kind] + line.text).join("\n") });
    if (kind === "add") added += end - start;
    if (kind === "delete") removed += end - start;
    start = end;
  }
  return { path, action, runs, added, removed, ...(movedTo ? { movedTo } : {}) };
}

function linesOf(kind: DiffLineKind, texts: string[]): DiffLine[] {
  return texts.map((text) => ({ kind, text }));
}

function compareLines(before: string[], after: string[]): DiffLine[] {
  if (before.length * after.length > MAX_COMPARED_LINE_PAIRS) {
    return [...linesOf("delete", before), ...linesOf("add", after)];
  }
  // Longest common subsequence: common[i][j] covers before[i..] and after[j..].
  const width = after.length + 1;
  const common = new Uint32Array((before.length + 1) * width);
  for (let i = before.length - 1; i >= 0; i -= 1) {
    for (let j = after.length - 1; j >= 0; j -= 1) {
      common[i * width + j] = before[i] === after[j]
        ? common[(i + 1) * width + j + 1] + 1
        : Math.max(common[(i + 1) * width + j], common[i * width + j + 1]);
    }
  }
  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < before.length && j < after.length) {
    if (before[i] === after[j]) {
      lines.push({ kind: "context", text: before[i] });
      i += 1;
      j += 1;
    } else if (common[(i + 1) * width + j] >= common[i * width + j + 1]) {
      lines.push({ kind: "delete", text: before[i] });
      i += 1;
    } else {
      lines.push({ kind: "add", text: after[j] });
      j += 1;
    }
  }
  return [...lines, ...linesOf("delete", before.slice(i)), ...linesOf("add", after.slice(j))];
}

function foldUnchanged(lines: DiffLine[]): DiffLine[] {
  const folded: DiffLine[] = [];
  let start = 0;
  while (start < lines.length) {
    let end = start;
    while (end < lines.length && lines[end].kind === "context") {
      end += 1;
    }
    if (end === start) {
      folded.push(lines[start]);
      start += 1;
      continue;
    }
    const head = start === 0 ? 0 : CONTEXT_LINES;
    const tail = end === lines.length ? 0 : CONTEXT_LINES;
    const hidden = end - start - head - tail;
    if (hidden > 1) {
      folded.push(...lines.slice(start, start + head));
      folded.push({ kind: "note", text: `⋯ ${hidden} 行未改动` });
      folded.push(...lines.slice(end - tail, end));
    } else {
      folded.push(...lines.slice(start, end));
    }
    start = end;
  }
  return folded;
}

function replacementLines(before: string, after: string): DiffLine[] {
  const old = splitLines(before);
  const next = splitLines(after);
  let head = 0;
  while (head < old.length && head < next.length && old[head] === next[head]) {
    head += 1;
  }
  let tail = 0;
  while (
    tail < old.length - head
    && tail < next.length - head
    && old[old.length - 1 - tail] === next[next.length - 1 - tail]
  ) {
    tail += 1;
  }
  const lines = [
    ...linesOf("context", old.slice(0, head)),
    ...compareLines(old.slice(head, old.length - tail), next.slice(head, next.length - tail)),
    ...linesOf("context", old.slice(old.length - tail)),
  ];
  // Both texts end with a newline: that is the end of the last line, not an empty line after it.
  const last = lines[lines.length - 1];
  if (last?.kind === "context" && last.text === "") {
    lines.pop();
  }
  return foldUnchanged(lines);
}

function noteLine(line: string): DiffLine {
  return { kind: "note", text: line.trim() === "@@" ? "⋯" : line };
}

/** Lines inside a hunk of a unified diff or of the `*** Begin Patch` format. */
function hunkLine(line: string): DiffLine {
  if (line.startsWith("+")) return { kind: "add", text: line.slice(1) };
  if (line.startsWith("-")) return { kind: "delete", text: line.slice(1) };
  if (line.startsWith("@@") || line.startsWith("\\ No newline")) return noteLine(line);
  return { kind: "context", text: line.startsWith(" ") ? line.slice(1) : line };
}

/** The `*** Begin Patch` format of Codex, DeepSeek and OpenCode. */
function parsePatch(patch: string): FileChange[] {
  const files: FileChange[] = [];
  let current: { path: string; action: FileChange["action"]; movedTo?: string; lines: DiffLine[] } | null = null;
  const finish = () => {
    if (current) {
      // A bare "@@" before the first line of a file separates nothing.
      if (current.lines[0]?.text === "⋯") current.lines.shift();
      files.push(fileChange(current.path, current.action, current.lines, current.movedTo));
    }
    current = null;
  };
  for (const line of splitLines(patch.slice(patch.indexOf(PATCH_START)))) {
    const header = /^\*\*\* (Update|Add|Delete) File: (.+)$/.exec(line);
    if (header) {
      finish();
      current = {
        path: header[2].trim(),
        action: header[1] === "Add" ? "add" : header[1] === "Delete" ? "delete" : "update",
        lines: [],
      };
    } else if (line.startsWith("*** End Patch")) {
      break;
    } else if (current && line.startsWith("*** Move to: ")) {
      current.movedTo = line.slice("*** Move to: ".length).trim();
    } else if (current && !line.startsWith("*** ")) {
      current.lines.push(hunkLine(line));
    }
  }
  finish();
  return files;
}

function unifiedDiffLines(diff: string): { lines: DiffLine[]; movedTo?: string } {
  const lines: DiffLine[] = [];
  let movedTo: string | undefined;
  let inHunk = false;
  for (const line of fileLines(diff)) {
    if (line.startsWith("@@")) {
      inHunk = true;
    } else if (!inHunk) {
      continue;
    }
    // Codex appends the new name of a moved file to its diff.
    const move = /^Moved to: (.+)$/.exec(line);
    if (move) {
      movedTo = move[1].trim();
      if (lines[lines.length - 1]?.text === "") lines.pop();
      continue;
    }
    lines.push(hunkLine(line));
  }
  return { lines, movedTo };
}

/** The per-file change list of Codex: `[{ path, kind, diff }]`. */
function readChangeList(changes: unknown[]): FileChange[] {
  return changes.map(asRecord).flatMap((change) => {
    const path = firstText(change, PATH_KEYS);
    if (!path) return [];
    const kind = asRecord(change.kind);
    const type = typeof change.kind === "string" ? change.kind : kind.type;
    const diff = typeof change.diff === "string" ? change.diff : "";
    if (type === "add" || type === "delete") {
      return [fileChange(path, type, linesOf(type, fileLines(diff)))];
    }
    const { lines, movedTo } = unifiedDiffLines(diff);
    const target = firstText(change, ["move_path"]) ?? firstText(kind, ["move_path"]) ?? movedTo;
    return [fileChange(path, "update", lines, target)];
  });
}

function readFileChanges(name: string, args: unknown): FileChange[] {
  if (typeof args === "string") {
    return args.includes(PATCH_START) ? parsePatch(args) : [];
  }
  if (Array.isArray(args)) {
    return readChangeList(args);
  }
  const record = asRecord(args);
  if (Array.isArray(record.changes)) {
    return readChangeList(record.changes);
  }
  const patch = firstText(record, PATCH_KEYS);
  if (patch?.includes(PATCH_START)) {
    return parsePatch(patch);
  }
  const path = firstText(record, PATH_KEYS);
  if (!path) {
    return [];
  }
  const edits = [record.edits, record.ReplacementChunks].find(Array.isArray) ?? [record];
  const replacements = edits.map(asRecord).flatMap((edit) => {
    const before = firstText(edit, OLD_TEXT_KEYS);
    const after = firstText(edit, NEW_TEXT_KEYS);
    return before === undefined && after === undefined ? [] : [replacementLines(before ?? "", after ?? "")];
  });
  if (replacements.length > 0) {
    const lines = replacements.flatMap((part, index) => index > 0 ? [noteLine("@@"), ...part] : part);
    return [fileChange(path, "update", lines)];
  }
  const content = WRITE_TOOL.test(name) ? firstText(record, CONTENT_KEYS) : undefined;
  return content === undefined ? [] : [fileChange(path, "write", linesOf("add", fileLines(content)))];
}

// -------------------------------------------------------------------------------------- commands

type StringLiteral = { start: number; value: string };

const SIMPLE_ESCAPES: Record<string, string> = { b: "\b", f: "\f", n: "\n", r: "\r", t: "\t", v: "\v", 0: "\0" };

function decodeEscapes(raw: string) {
  return raw.replace(
    /\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(\r?\n)|([\s\S]))/g,
    (_match, code?: string, unicode?: string, hex?: string, newline?: string, char?: string) => {
      const point = code ?? unicode ?? hex;
      if (point) {
        const value = Number.parseInt(point, 16);
        return value <= 0x10ffff ? String.fromCodePoint(value) : "";
      }
      if (newline) return "";
      return SIMPLE_ESCAPES[char ?? ""] ?? char ?? "";
    },
  );
}

/** String literals of a JavaScript source that need no evaluation, outside comments. */
function stringLiterals(source: string): StringLiteral[] {
  const literals: StringLiteral[] = [];
  let index = 0;
  while (index < source.length) {
    const char = source[index];
    if (char === "/" && (source[index + 1] === "/" || source[index + 1] === "*")) {
      const close = source[index + 1] === "/" ? "\n" : "*/";
      const end = source.indexOf(close, index + 2);
      if (end < 0) break;
      index = end + close.length;
      continue;
    }
    if (char !== "\"" && char !== "'" && char !== "`") {
      index += 1;
      continue;
    }
    let end = index + 1;
    let computed = false;
    while (end < source.length && source[end] !== char) {
      if (source[end] === "\\") end += 1;
      else if (char === "`" && source[end] === "$" && source[end + 1] === "{") computed = true;
      end += 1;
    }
    if (!computed) {
      literals.push({ start: index, value: decodeEscapes(source.slice(index + 1, end)) });
    }
    index = end + 1;
  }
  return literals;
}

function countMatches(source: string, pattern: RegExp) {
  return (source.match(pattern) || []).length;
}

/**
 * Commands of a Codex script such as `tools.exec_command({ cmd: "git status" })`, or of a call to a
 * helper it saved earlier: `eval(load("run"))("git status")`. `null` when one of them is computed.
 */
function scriptCommands(source: string, literals: StringLiteral[]): string[] | null {
  const calls = countMatches(source, /\btools\.exec_command\s*\(/g);
  const helperCalls = countMatches(source, /\beval\(\s*load\(/g);
  const found = literals.filter(({ start }) => {
    const before = source.slice(Math.max(0, start - 80), start);
    return calls > 0
      ? /(?:[{,\s]["']?cmd["']?\s*:|\b(?:const|let|var)\s+cmd\s*=)\s*$/.test(before)
      : /\beval\(\s*load\(\s*["'`][\w-]*["'`]\s*\)\s*\)\s*\(\s*$/.test(before);
  });
  const otherTools = countMatches(source, /\btools\.\w+\s*\(/g) - calls;
  const expected = calls || helperCalls;
  return expected > 0 && otherTools === 0 && found.length === expected ? found.map(({ value }) => value) : null;
}

function readScript(source: string): ToolCallView | null {
  const literals = stringLiterals(source);
  const files = literals.filter(({ value }) => value.includes(PATCH_START)).flatMap(({ value }) => parsePatch(value));
  if (files.length > 0) {
    return { kind: "edit", files };
  }
  const commands = scriptCommands(source, literals);
  return {
    kind: "command",
    commands: commands ?? [source.trim()],
    script: !commands,
    description: "",
    cwd: "",
  };
}

const SHELL_PROGRAM = /(?:^|[\\/])(?:(?:ba|z|da)?sh|pwsh|powershell|cmd)(?:\.exe)?$/i;
const SHELL_OPTION = /^(?:-l?c|-(?:Command|NoLogo|NonInteractive|NoProfile)|\/[cds])$/i;
const MAY_NAME_SHELL = /(?:sh|shell|cmd)(?:\.exe)?["']?\s+[-/]/i;

/** Splits a command line by POSIX quoting rules; `null` when a quote is left open. */
function shellWords(line: string): string[] | null {
  const words: string[] = [];
  let word: string | null = null;
  let index = 0;
  while (index < line.length) {
    const char = line[index];
    if (char === "'") {
      const end = line.indexOf("'", index + 1);
      if (end < 0) return null;
      word = (word ?? "") + line.slice(index + 1, end);
      index = end + 1;
    } else if (char === "\"") {
      let end = index + 1;
      while (end < line.length && line[end] !== "\"") {
        end += line[end] === "\\" ? 2 : 1;
      }
      if (end >= line.length) return null;
      word = (word ?? "") + line.slice(index + 1, end).replace(/\\(?:(["\\$`])|\n)/g, "$1");
      index = end + 1;
    } else if (char === "\\" && index + 1 < line.length) {
      word = (word ?? "") + line[index + 1];
      index += 2;
    } else if (/\s/.test(char)) {
      if (word !== null) words.push(word);
      word = null;
      index += 1;
    } else {
      word = (word ?? "") + char;
      index += 1;
    }
  }
  return word === null ? words : [...words, word];
}

/** The script of `["/bin/bash", "-lc", script]` and its PowerShell and cmd equivalents. */
function wrappedScript(words: string[]) {
  return words.length > 2 && SHELL_PROGRAM.test(words[0]) && words.slice(1, -1).every((word) => SHELL_OPTION.test(word))
    ? words[words.length - 1]
    : undefined;
}

/** Codex reports the shell it started: `/bin/bash -lc 'git status'` was asked for as `git status`. */
function unwrapShellCommand(command: string) {
  const words = MAY_NAME_SHELL.test(command.slice(0, 200)) ? shellWords(command) : null;
  return (words && wrappedScript(words)) ?? command;
}

function commandFromWords(words: string[]) {
  return wrappedScript(words)
    ?? words.map((word) => /^[\w@%+=:,./-]+$/.test(word) ? word : `'${word.replace(/'/g, "'\\''")}'`).join(" ");
}

/** Keys sent to a running program, with control characters written as `^C`. */
function visibleKeys(keys: string) {
  return keys.replace(/[\x00-\x08\x0b-\x1f]/g, (key) => `^${String.fromCharCode(key.charCodeAt(0) + 64)}`);
}

function isTextList(value: unknown): value is string[] {
  return Array.isArray(value) && value.length > 0 && value.every((item) => typeof item === "string");
}

function readCommand(name: string, args: unknown): CommandView | null {
  const record = asRecord(args);
  const view = (commands: string[], description = ""): CommandView => ({
    kind: "command",
    commands: commands.map((command) => command.trim()).filter(Boolean),
    script: false,
    description: (firstText(record, ["description"]) || description).trim(),
    cwd: (firstText(record, CWD_KEYS) || "").trim(),
  });
  if (typeof args === "string") {
    return args.trim() ? view([args]) : null;
  }
  if (name === "write_stdin") {
    const session = record.session_id === undefined ? "" : `会话 ${String(record.session_id)}`;
    return view([visibleKeys((firstText(record, ["chars"]) || "").trim())], session);
  }
  if (isTextList(record.commands)) {
    return view(record.commands);
  }
  const words = COMMAND_KEYS.map((key) => record[key]).find(isTextList);
  if (words) {
    return view([commandFromWords(words)]);
  }
  const command = firstText(record, COMMAND_KEYS);
  return command?.trim() ? view([unwrapShellCommand(command)]) : null;
}

// ----------------------------------------------------------------------------------------- calls

/** The tool's own name; the remote workspace's `exec`, `edit` and `write` arrive with a server prefix. */
function toolName(trace: ChatTraceEvent) {
  return (trace.toolName || trace.title || "").trim().toLowerCase()
    .replace(/^(?:mcp_{1,2})?tcb[-_]remote_{1,2}/, "");
}

function readToolCall(trace: ChatTraceEvent): ToolCallView | null {
  if (trace.kind !== "tool_call" || trace.payload === undefined || trace.payload === null) {
    return null;
  }
  const name = toolName(trace);
  const argumentsKey = ARGUMENTS_KEY[trace.rawType || ""];
  const args = argumentsKey ? asRecord(trace.payload)[argumentsKey] : trace.payload;
  if (name === "exec" && typeof args === "string") {
    return args.trim() ? readScript(args) : null;
  }
  if (COMMAND_TOOLS.has(name)) {
    return readCommand(name, args);
  }
  const files = readFileChanges(name, args);
  return files.length > 0 ? { kind: "edit", files } : null;
}

const callViews = new WeakMap<ChatTraceEvent, ToolCallView | null>();

/** `null` for a tool that is neither a command nor a file change. */
export function toolCallView(trace: ChatTraceEvent): ToolCallView | null {
  let view = callViews.get(trace);
  if (view === undefined) {
    view = readToolCall(trace);
    callViews.set(trace, view);
  }
  return view;
}

/** A path as its folder, with the separator that ends it, and the name in that folder. */
export function splitPath(path: string) {
  const start = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\")) + 1;
  return { folder: path.slice(0, start), name: path.slice(start) || path };
}

/** What a call does, in one line. */
export function toolCallHeadline(view: ToolCallView) {
  const text = view.kind === "command"
    ? view.commands.join("; ") || view.description
    : view.files.map((file) => splitPath(file.path).name).join(", ");
  return text.replace(/\s+/g, " ").trim();
}

// --------------------------------------------------------------------------------------- results

const UNIFIED_EXEC_HEADER = /^(?:Chunk ID: \S+\n)?Wall time: ([\d.]+) seconds\n(?:Process exited with code (-?\d+)\n|(Process running with session ID) \S+\n)?(?:Original token count: \d+\n)?Output:\n?/;
const SCRIPT_HEADER = /^Script (completed|failed|running)[^\n]*\nWall time ([\d.]+) seconds\nOutput:\n?/;
const TOOL_ERROR = /^<tool_use_error>([\s\S]*?)(?:<\/tool_use_error>)?$/;

function outputBlocks(value: unknown): string[] {
  if (value === undefined || value === null) return [];
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) {
    return value.map((item) => {
      if (typeof item === "string") return item;
      const block = asRecord(item);
      if (typeof block.text === "string") return block.text;
      const type = String(block.type || "");
      return type.includes("image") ? "[图片]" : type.includes("audio") ? "[音频]" : JSON.stringify(item);
    });
  }
  const record = asRecord(value);
  if (Array.isArray(record.content) || typeof record.content === "string") return outputBlocks(record.content);
  if (typeof record.message === "string") return [record.message];
  return [JSON.stringify(value, null, 2)];
}

function numberOf(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

type OutputPart = { text: string; exitCode?: number; stillRunning?: boolean; seconds?: number };

function readJsonRecord(value: unknown): OutputPart[] | null {
  if (Array.isArray(value)) {
    const parts = value.map(readJsonRecord);
    return parts.length > 0 && parts.every((part) => part !== null) ? parts.flat() as OutputPart[] : null;
  }
  const record = asRecord(value);
  if (record.status === "fulfilled") {
    return readJsonRecord(record.value);
  }
  if (typeof record.stdout === "string" && "returncode" in record) {
    const streams = [record.stdout, typeof record.stderr === "string" ? record.stderr : ""];
    return [
      { text: streams[0], exitCode: numberOf(record.returncode) },
      { text: streams[1] },
    ];
  }
  const metadata = asRecord(record.metadata);
  const exitCode = numberOf(record.exit_code) ?? numberOf(metadata.exit_code);
  const stillRunning = record.session_id !== undefined && exitCode === undefined;
  if (typeof record.output !== "string" || (exitCode === undefined && !stillRunning)) {
    return null;
  }
  return [{
    text: record.output,
    exitCode,
    stillRunning,
    seconds: numberOf(record.wall_time_seconds) ?? numberOf(metadata.duration_seconds),
  }];
}

/** Answers printed as JSON: `{"output": "…", "exit_code": 0}`, `{"stdout": "…", "returncode": 0}`, or a list of them. */
function readJsonOutput(text: string): OutputPart[] | null {
  const trimmed = text.trim();
  if (!/^(?:\{[\s\S]*\}|\[[\s\S]*\])$/.test(trimmed)) return null;
  try {
    return readJsonRecord(JSON.parse(trimmed));
  } catch {
    return null;
  }
}

function readOutputParts(text: string): OutputPart[] {
  const json = readJsonOutput(text);
  if (json) return json;
  const header = UNIFIED_EXEC_HEADER.exec(text);
  if (!header) return [{ text }];
  return [{
    text: text.slice(header[0].length),
    seconds: Number(header[1]),
    ...(header[2] === undefined ? {} : { exitCode: Number(header[2]) }),
    stillRunning: Boolean(header[3]),
  }];
}

function answerOf({ payload, summary }: ChatTraceEvent): unknown {
  if (typeof payload === "string" || Array.isArray(payload)) {
    return payload;
  }
  const record = asRecord(payload);
  const answer = ["aggregated_output", "output", "content", "result", "error"].map((key) => record[key])
    .find((value) => value !== undefined && value !== null && value !== "");
  // A payload without an answer means nothing was printed; the summary then only says so in words.
  return answer ?? (Object.keys(record).length > 0 ? "" : summary);
}

function readOutcome(trace: ChatTraceEvent): ToolOutcome {
  const record = asRecord(trace.payload);
  const isError = record.is_error === true
    || Boolean(record.error)
    || ["declined", "error", "failed"].includes(String(record.status || "").toLowerCase());
  const blocks = outputBlocks(answerOf(trace));
  const script = SCRIPT_HEADER.exec(blocks[0] || "");
  if (script) {
    blocks[0] = blocks[0].slice(script[0].length);
  }
  const parts = blocks.flatMap(readOutputParts);
  let text = parts.map((part) => part.text.replace(/\s+$/, "")).filter(Boolean).join("\n");
  let exitCode = numberOf(record.exit_code)
    ?? parts.map((part) => part.exitCode).find((code) => code !== undefined && code !== 0)
    ?? parts.map((part) => part.exitCode).find((code) => code !== undefined);
  const toolError = TOOL_ERROR.exec(text.trim());
  if (toolError) {
    text = toolError[1].trim();
  }
  if (exitCode === undefined) {
    // Claude puts the code of a failed command in front of its output, DeepSeek behind it.
    const written = (isError ? /^Exit code (-?\d+)\n?/.exec(text) : null) ?? /\n?\[exit code: (-?\d+)\]$/.exec(text);
    if (written) {
      exitCode = Number(written[1]);
      text = text.replace(written[0], "");
    }
  }
  const seconds = script ? Number(script[2]) : parts.map((part) => part.seconds).find((value) => value !== undefined);
  return {
    text,
    ...(exitCode === undefined ? {} : { exitCode }),
    failed: isError || Boolean(toolError) || script?.[1] === "failed" || (exitCode !== undefined && exitCode !== 0),
    stillRunning: exitCode === undefined && (script?.[1] === "running" || parts.some((part) => part.stillRunning)),
    ...(seconds === undefined ? {} : { seconds }),
  };
}

const outcomes = new WeakMap<ChatTraceEvent, ToolOutcome>();

/** Output and success of a finished tool call, without the headers its CLI adds for the model. */
export function toolOutcome(trace: ChatTraceEvent): ToolOutcome {
  let outcome = outcomes.get(trace);
  if (!outcome) {
    outcome = readOutcome(trace);
    outcomes.set(trace, outcome);
  }
  return outcome;
}

const ROUTINE_EDIT_RESULT = /^(?:\{\s*\}$|Success\b|<path>|File created successfully\b|The file .+ has been (?:created|updated)\b|\w+ file successfully\b)/;
const FAILED_EDIT_RESULT = /^(?:Error:|Failed to |apply_patch verification failed)/;

/**
 * What to add to the diff of a finished edit: nothing after the confirmation that every CLI writes
 * for a successful edit, otherwise its answer. Codex marks a rejected patch only in that text.
 */
export function editNotice(outcome: ToolOutcome): { text: string; failed: boolean } | null {
  const text = outcome.text.trim();
  const failed = outcome.failed || FAILED_EDIT_RESULT.test(text);
  return !failed && (!text || ROUTINE_EDIT_RESULT.test(text)) ? null : { text, failed };
}
