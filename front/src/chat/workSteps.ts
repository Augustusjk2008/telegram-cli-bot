import type { ChatTraceEvent } from "../services/types";
import { editNotice, splitPath, toolCallHeadline, toolCallView, toolOutcome } from "../utils/toolCallView";
import { readCommandLine, type CommandReading, type LineRange } from "../utils/shellCommand";

/** Lines an edit added and removed. */
export type LineCount = { added: number; removed: number };

const NO_LINES: LineCount = { added: 0, removed: 0 };

export type StepKind = "read" | "run" | "edit" | "web" | "team" | "say";

/** In the words the rest of the app uses. */
export const STEP_NAMES: Record<StepKind, string> = {
  read: "查看",
  run: "运行",
  edit: "修改",
  web: "联网",
  team: "协作",
  say: "说明",
};

/** A tool call with its answer, or a sentence the agent said in between. */
export type WorkStep = {
  id: string;
  kind: StepKind;
  /** What the step worked on. */
  target: string;
  label: string;
  headline: string;
  /** Of a command the part that `label` names, with what it was given. */
  command?: string;
  /** How much text it moved, 0-1. */
  weight: number;
  failed: boolean;
  running: boolean;
  /** `null` for a long edit: the host sent its call shortened, and that is no basis for a number. */
  lines: LineCount | null;
  call: ChatTraceEvent;
  result?: ChatTraceEvent;
};

const READ_TOOLS = /^(?:read|view|open|glob|grep|ls|list|search|find|notebookread|read_file|list_directory|view_file|grep_search|codebase_search|toolsearch|skill)(?:_|$)/;
const WEB_TOOLS = /(?:^|_)(?:web|websearch|webfetch|web_search|web_fetch|fetch|browser)(?:_|$)|^web/;
const TEAM_TOOLS = /tcb[-_]cluster|^(?:task|agent|spawn_agent)$/;
const FILE_KEYS = ["file_path", "filePath", "path", "TargetFile", "AbsolutePath", "notebook_path"];
const SUBJECT_KEYS = [...FILE_KEYS, "pattern", "query", "url", "skill"];

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function firstText(source: Record<string, unknown>, keys: readonly string[]) {
  for (const key of keys) {
    if (typeof source[key] === "string" && source[key]) return source[key] as string;
  }
  return "";
}

function toolArguments(call: ChatTraceEvent) {
  const payload = record(call.payload);
  for (const key of ["arguments", "input", "parameters"]) {
    if (payload[key] && typeof payload[key] === "object") return record(payload[key]);
  }
  return payload;
}

/** More text moved, more weight. */
function weightOf(lines: number) {
  return Math.min(1, 0.34 + Math.log2(1 + lines) / 9);
}

function outputLines(result: ChatTraceEvent | undefined) {
  if (!result) return 0;
  const size = result.payloadChars ?? result.summaryChars ?? (result.summary || "").length;
  return Math.max((result.summary.match(/\n/g) || []).length, size / 60);
}

/** Lines an edit changed, or `null` if this call does not tell. */
export function countLines(call: ChatTraceEvent): LineCount | null {
  const view = toolCallView(call);
  if (view?.kind !== "edit" || call.payloadChars !== undefined) return null;
  return view.files.reduce((sum, file) => ({ added: sum.added + file.added, removed: sum.removed + file.removed }), NO_LINES);
}

/** The file a reading tool opens and the lines it asks for; no lines for a search, whose answer names them. */
export function readToolFile(call: ChatTraceEvent): { path: string; lines?: LineRange } | null {
  const name = (call.toolName || call.title || "").trim().toLowerCase().replace(/^mcp_{1,2}[\w-]+?__/, "");
  const search = /^(?:grep|search)(?:_|$)/.test(name);
  if (!search && !/^(?:read|view|open|notebookread)(?:_|$)/.test(name)) return null;
  const args = toolArguments(call);
  const path = firstText(args, FILE_KEYS);
  if (!path) return null;
  if (search) return /\.\w+$/.test(path) ? { path } : null;
  const count = (keys: readonly string[]) => keys.map((key) => args[key]).find((value): value is number => typeof value === "number");
  const [first, last] = Array.isArray(args.view_range) ? args.view_range as unknown[] : [];
  const from = Math.max(1, count(["offset", "start_line", "StartLine"]) ?? (typeof first === "number" ? first : 1));
  const limit = count(["limit"]);
  const to = limit ? from + limit - 1 : count(["end_line", "EndLine"]) ?? (typeof last === "number" && last > 0 ? last : Infinity);
  return { path, lines: { from, to: Math.max(from, to) } };
}

function toolLabel(name: string) {
  return name.replace(/^mcp__/, "").replace(/__/g, " · ").replace(/_/g, " ");
}

const known = new WeakMap<ChatTraceEvent, WorkStep>();

/** A step keeps its identity as long as its events do; a running turn is read many times a second. */
function readStep(call: ChatTraceEvent, result: ChatTraceEvent | undefined, index: number): WorkStep {
  const last = known.get(call);
  if (last && last.result === result) return last;
  const step = describeStep(call, result, index);
  known.set(call, step);
  return step;
}

function describeStep(call: ChatTraceEvent, result: ChatTraceEvent | undefined, index: number): WorkStep {
  const view = toolCallView(call);
  const outcome = result ? toolOutcome(result) : null;
  const base = {
    id: call.callId || call.id || `step-${call.ordinal ?? index}`,
    running: !result || Boolean(outcome?.stillRunning),
    failed: Boolean(outcome?.failed),
    lines: NO_LINES,
    call,
    ...(result ? { result } : {}),
  };
  if (view?.kind === "edit") {
    const lines = countLines(call);
    const failed = outcome ? Boolean(editNotice(outcome)?.failed) : false;
    const path = view.files[0]?.path || "";
    return {
      ...base,
      kind: "edit",
      target: path,
      label: splitPath(path).name + (view.files.length > 1 ? ` 等 ${view.files.length} 个文件` : ""),
      headline: toolCallHeadline(view),
      weight: weightOf(lines ? lines.added + lines.removed : (call.payloadChars ?? 0) / 60),
      failed,
      // An edit that failed changed nothing.
      lines: failed ? NO_LINES : lines,
    };
  }
  if (view?.kind === "command") {
    const { kind, target, args }: CommandReading = view.script ? { kind: "run", target: "script" } : readCommandLine(view.commands.join("\n"));
    const label = splitPath(target).name;
    return {
      ...base,
      kind,
      target,
      label,
      headline: toolCallHeadline(view),
      ...(args ? { command: [label, ...args].join(" ").replace(/\s+/g, " ") } : {}),
      weight: weightOf(outputLines(result)),
    };
  }
  const name = (call.toolName || call.title || "tool").trim();
  const lower = name.toLowerCase();
  const args = toolArguments(call);
  const subject = firstText(args, SUBJECT_KEYS);
  const kind: StepKind = TEAM_TOOLS.test(lower) ? "team"
    : WEB_TOOLS.test(lower) ? "web"
      : READ_TOOLS.test(lower.replace(/^mcp_{1,2}[\w-]+?__/, "")) ? "read" : "run";
  const isPath = kind === "read" && Boolean(firstText(args, FILE_KEYS));
  return {
    ...base,
    kind,
    target: isPath ? subject : kind === "team" ? "team" : kind === "web" ? "web" : name,
    label: isPath ? splitPath(subject).name : kind === "web" ? subject || name : toolLabel(name),
    headline: subject || toolLabel(name),
    weight: weightOf(outputLines(result)),
  };
}

function readRemark(event: ChatTraceEvent, index: number): WorkStep {
  const last = known.get(event);
  if (last) return last;
  const text = event.summary.trim();
  const step: WorkStep = {
    id: event.id || `say-${event.ordinal ?? index}`,
    kind: "say",
    target: "",
    label: text.replace(/\s+/g, " "),
    headline: text,
    weight: 1,
    failed: false,
    running: false,
    lines: NO_LINES,
    call: event,
  };
  known.set(event, step);
  return step;
}

/** Folds a turn's trace into its steps, in the order they were taken. */
export function readSteps(trace: readonly ChatTraceEvent[]): WorkStep[] {
  const results = new Map<ChatTraceEvent, ChatTraceEvent>();
  // A CLI that is started again within the turn counts its calls from the beginning.
  const latest = new Map<string, ChatTraceEvent>();
  for (const event of trace) {
    if (!event.callId) continue;
    if (event.kind === "tool_call") latest.set(event.callId, event);
    const call = event.kind === "tool_result" ? latest.get(event.callId) : undefined;
    if (call) results.set(call, event);
  }
  return trace.flatMap((event, index): WorkStep[] => {
    if (event.kind === "tool_call") return [readStep(event, results.get(event), index)];
    return event.kind === "commentary" && event.summary.trim() ? [readRemark(event, index)] : [];
  });
}
