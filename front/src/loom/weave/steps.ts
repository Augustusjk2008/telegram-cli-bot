import type { ChatTraceEvent } from "../../services/types";
import { editNotice, splitPath, toolCallHeadline, toolCallView, toolOutcome } from "../../utils/toolCallView";
import { readCommandLine } from "./commandKind";
import type { StepKind } from "./draft";

/** Lines an edit added and removed. */
export type LineCount = { added: number; removed: number };

const NO_LINES: LineCount = { added: 0, removed: 0 };

/** One pass of the shuttle: a tool call with its answer, or a sentence the agent said in between. */
export type WorkStep = {
  id: string;
  kind: StepKind;
  /** What the step worked on. Steps with the same target share a warp group. */
  target: string;
  label: string;
  headline: string;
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
const PATH_KEYS = ["file_path", "filePath", "path", "TargetFile", "AbsolutePath", "notebook_path", "pattern", "query", "url", "skill"];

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

/** Share of the warp group a step fills: more text moved, wider figure. */
function widthFor(lines: number) {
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
      weight: widthFor(lines ? lines.added + lines.removed : (call.payloadChars ?? 0) / 60),
      failed,
      // An edit that failed changed nothing.
      lines: failed ? NO_LINES : lines,
    };
  }
  if (view?.kind === "command") {
    const reading = view.script ? { kind: "run" as const, target: "script" } : readCommandLine(view.commands.join("\n"));
    return {
      ...base,
      kind: reading.kind,
      target: reading.target,
      label: splitPath(reading.target).name,
      headline: toolCallHeadline(view),
      weight: widthFor(outputLines(result)),
    };
  }
  const name = (call.toolName || call.title || "tool").trim();
  const lower = name.toLowerCase();
  const args = toolArguments(call);
  const subject = firstText(args, PATH_KEYS);
  const kind: StepKind = TEAM_TOOLS.test(lower) ? "team"
    : WEB_TOOLS.test(lower) ? "web"
      : READ_TOOLS.test(lower.replace(/^mcp_{1,2}[\w-]+?__/, "")) ? "read" : "run";
  const isPath = kind === "read" && Boolean(firstText(args, PATH_KEYS.slice(0, 6)));
  return {
    ...base,
    kind,
    target: isPath ? subject : kind === "team" ? "team" : kind === "web" ? "web" : name,
    label: isPath ? splitPath(subject).name : kind === "web" ? subject || name : toolLabel(name),
    headline: subject || toolLabel(name),
    weight: widthFor(outputLines(result)),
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

/** Folds a turn's trace into the steps the cloth shows, in the order they were taken. */
export function readSteps(trace: readonly ChatTraceEvent[]): WorkStep[] {
  const results = new Map<string, ChatTraceEvent>();
  for (const event of trace) {
    if (event.kind === "tool_result" && event.callId) results.set(event.callId, event);
  }
  return trace.flatMap((event, index): WorkStep[] => {
    if (event.kind === "tool_call") {
      return [readStep(event, event.callId ? results.get(event.callId) : undefined, index)];
    }
    return event.kind === "commentary" && event.summary.trim() ? [readRemark(event, index)] : [];
  });
}

/** The part of a step that its figure shows. */
export type FigureStep = Pick<WorkStep, "kind" | "target" | "weight" | "failed">;

export type StepColumns = {
  /** Targets in the order they were first touched. */
  targets: string[];
  columnOf: (step: FigureStep) => number;
};

/**
 * Every target keeps its warp group. The groups go round, so a new target never moves the figures
 * already woven, and touching one file after another draws a diagonal.
 */
export function assignColumns(steps: readonly FigureStep[], groups: number): StepColumns {
  const order = new Map<string, number>();
  for (const step of steps) {
    if (step.kind !== "say" && !order.has(step.target)) order.set(step.target, order.size);
  }
  return { targets: [...order.keys()], columnOf: (step) => (order.get(step.target) ?? 0) % groups };
}
