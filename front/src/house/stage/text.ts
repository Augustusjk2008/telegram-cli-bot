import { readToolFile, type WorkStep } from "../../chat/workSteps";
import { joinPath, readCommandFiles } from "../../utils/shellCommand";
import { editNotice, toolCallView, toolOutcome, type CommandView, type EditView, type FileChange } from "../../utils/toolCallView";
import { NOTHING } from "./act";

export { NOTHING };

/** What a line is; the stage knows how each kind looks. */
export type LineKind = "text" | "add" | "del" | "command" | "output" | "error" | "hit" | "gap" | "prose" | "file";
export type Line = {
  kind: LineKind;
  text: string;
  /** Its number in the file, if that is known. */
  no?: number;
};
/** The part of a file, a change, a command or a result that is known. Plain data: it is sent to a worker. */
export type Excerpt = {
  /** The file as the agent wrote it, or "" if there is none. */
  path: string;
  lines: readonly Line[];
  /** The text goes on after the last line, but nobody has told us how. */
  more: boolean;
};

/** Within a line: a gap, the folder that a command goes to, and what is given to a name as long as nothing has to run for it. */
const GAP = /[^\S\n]+/.source;
const FOLDER = `cd${GAP}${/(?:"[^"]*"|'[^']*'|[^\s;&|\\"']|\\[^])+/.source}`;
const VALUE = /(?:"(?:[^"`$\\]|\\[^]|\$(?!\())*"|'[^']*'|[^\s;&|"'`$()<>\\]|\\[^]|\$\{(?:[^\s{}"'`\\(]|\$\{[^\s{}"'`\\(]*\})*\}|\$(?![({]))*/.source;
const NAMED = `[A-Za-z_]\\w*=${VALUE}`;
const OVER = /[^\S\n]*(?:&&|;|\n)(?:\s|\\\n)*/.source;
const FOLDERS = new RegExp(`^(?:${FOLDER}${OVER})+(?=\\S)`);
const FIRST = new RegExp(`^(?:(?:${FOLDER}|(?:export${GAP})?${NAMED}(?:${GAP}${NAMED})*|set${GAP}[-+]\\w+(?:${GAP}\\w+)?|umask${GAP}\\d+|(?:source|\\.)${GAP}[^\\s;&|]+)${OVER})+(?=\\S)`);
/** The same word by word, with the names and their values. */
const GIVEN = new RegExp(`${FOLDER}|([A-Za-z_]\\w*)=(${VALUE})|[^\\s;&]+`, "g");
/** After another file or a made-up command, every name may stand for something else. */
const ELSEWHERE = /(?:^|[;&|({\n]|\b(?:then|do|else))[^\S\n]*(?:source|eval|\.)\s/;

/** Agents begin nearly every command by going to a folder. What they do there is what matters. */
export const withoutFolder = (command: string) => command.replace(FOLDERS, "");
/** Many go on by giving names to paths and setting up the shell. Only a window has room for that. */
const withoutFirst = (command: string) => command.trim().replace(FIRST, "");

/**
 * What a name stands for, if it is a file, a program or a few plain words; of a long path the end tells most.
 * Empty if only the shell can say it, if it would read like a part of the command, or if it is a mere number.
 */
function meaningOf(value: string) {
  const text = value.replace(/^(["'])([^]*)\1$/, "$2").replace(/^\$(?:\w+|\{\w+\})(?=\/)/, "…");
  if (text.length > 200 || /["'`$\\;&|<>(){}#]/.test(text)) return "";
  const last = text.length > 24 && /^(?!-|\d*[sy]\/)[^\s:,=]*\/([^\s:,=/]+)\/?$/.exec(text)?.[1];
  return /\p{L}/u.test(last || text) ? last ? `…/${last}` : text : "";
}

/** A command in one line: the thing itself, and in it what was given to its names before. `$S/a.py` says enough as it is. */
export function lineOf(command: string) {
  const whole = command.trim();
  const own = withoutFirst(whole);
  const given = new Map<string, string>();
  if (!ELSEWHERE.test(whole)) for (const [, name, value] of whole.slice(0, whole.length - own.length).matchAll(GIVEN)) {
    // A secret need not stand in a list.
    if (name) given.set(name, /token|secret|passw|api_?key/i.test(name) ? "" : meaningOf(value));
  }
  // A name that is given something else on the way means more than one thing.
  if (given.size) for (const [word] of own.matchAll(/\$\{?\w+|\w+/g)) given.delete(word);
  const meant = (text: string) => text.replace(/\\[^]|\$\$|\$(?:\{(\w+)\}|(\w+))(?![\w/])/g, (all, inside?: string, plain?: string) => given.get(inside ?? plain ?? "") || all);
  // In single quotes the shell leaves names alone, and below the first line it is mostly another language.
  const line = given.size ? own.replace(/^.*/, (first) => first.replace(/'[^']*'?|"(?:[^"\\]|\\[^])*"?|(?:[^'"\\]|\\[^])+/g, (part) => part.startsWith("'") || part.includes("$(") && part.includes("'") ? part : meant(part))) : own;
  return line.replace(/\s+/g, " ").trim();
}

/** The programs that look for something. A command that begins with one of them may name a file, but it does not read it out. */
export const SEARCHES = /^(?:[\w./\\-]*[\\/])?(?:[ef]?grep|rg|ag|findstr)(?:\s|$)/i;

const MOST = 24;
/** Of a command so many lines at most; the rest belongs to what it wrote. */
const COMMAND = 8;
const WIDEST = 200;
const PATCH = "*** Begin Patch";
const END_PATCH = "*** End Patch";
const OLD_KEYS = ["old_string", "oldString", "old_text", "old_str", "TargetContent"];
const NEW_KEYS = ["new_string", "newString", "new_text", "new_str", "ReplacementContent"];
const ARGUMENT_KEYS: Record<string, string> = {
  antigravity_tool: "parameters",
  deepseek_tool_call: "input",
  function_call: "arguments",
  mcp_tool_call: "arguments",
  opencode_tool_call: "input",
};

/** Commands that number the lines themselves. */
const NUMBERS = /(?:^|[\s;&|(])(?:cat\s+(?:-\S+\s+)*-[a-zA-Z]*[nb]|cat\s.*--number|nl(?=\s|$)|g?awk\s.*print[^}]*\bNR\b)/;

// A read result prefix: Claude's arrow, cat -n/nl tabs, colon-numbered lines, OpenCode's bars.
const READ_PREFIXES = [
  /^\s*(\d+)→(.*)$/,
  /^\s*(\d+)\t(.*)$/,
  /^\s*(\d+):[ \t]?(.*)$/,
  /^\s*(\d+)\| ?(.*)$/,
];

const CONTROLS = /[\x00-\x08\x0b-\x1f\x7f-\x9f]/;

function line(kind: LineKind, text: string, no?: number): Line {
  return no === undefined ? { kind, text } : { kind, text, no };
}

function trimEnd(text: string) {
  let end = text.length;
  while (end > 0) {
    const code = text.charCodeAt(end - 1);
    if (code === 32 || code === 9) end -= 1;
    else break;
  }
  return end === text.length ? text : text.slice(0, end);
}

function stripControls(text: string) {
  if (!CONTROLS.test(text)) return text;
  let out = "";
  let index = 0;
  while (index < text.length) {
    const code = text.charCodeAt(index);
    if (code === 0x1b) {
      index += 1;
      const next = text.charCodeAt(index);
      if (next === 0x5b) {
        index += 1;
        while (index < text.length) {
          const current = text.charCodeAt(index);
          index += 1;
          if (current >= 0x40 && current <= 0x7e) break;
        }
      } else if (next === 0x5d) {
        index += 1;
        while (index < text.length) {
          const current = text.charCodeAt(index);
          if (current === 0x07) { index += 1; break; }
          if (current === 0x1b && text.charCodeAt(index + 1) === 0x5c) { index += 2; break; }
          index += 1;
        }
      } else {
        while (index < text.length && text.charCodeAt(index) >= 0x20 && text.charCodeAt(index) <= 0x2f) index += 1;
        if (index < text.length && text.charCodeAt(index) >= 0x30 && text.charCodeAt(index) <= 0x7e) index += 1;
      }
      continue;
    }
    if (code < 0x20) {
      if (code === 9) out += "\t";
      index += 1;
      continue;
    }
    if (code === 0x7f || (code >= 0x80 && code <= 0x9f)) {
      index += 1;
      continue;
    }
    out += text[index];
    index += 1;
  }
  return out;
}

/** Lines without ANSI, control codes or carriage-return redraws; tabs stay for the read prefix. */
function textLines(text: unknown): string[] {
  if (typeof text !== "string" || !text) return [];
  const normalized = text.replace(/\r+\n/g, "\n");
  const raw = normalized.split("\n");
  return raw.map((part) => {
    if (!part.includes("\r")) return stripControls(part);
    const pieces = part.split("\r");
    let shown = "";
    for (let index = pieces.length - 1; index >= 0; index -= 1) {
      if (pieces[index]) {
        shown = pieces[index];
        break;
      }
    }
    return stripControls(shown);
  });
}

function expandTabs(text: string) {
  return text.includes("\t") ? text.split("\t").join("  ") : text;
}

function plainLines(text: unknown, kind: LineKind): Line[] {
  return textLines(text).map((item) => line(kind, expandTabs(item)));
}

/** Twelve and more of the same sign only draw a line across a terminal. */
const RULES = /([=\-_*#~─═━])\1{11,}/g;
const WRONG = /(?:^|[^/\w.-])\w*(?:error|exception)s?\b|\b(?:fail(?:ed|ure|ures|ing)?|fatal|panic(?:ked)?|traceback|denied|not found|cannot|unable)\b|^E\s{2,}|^\s*[✗✖×]|失败|错误|找不到|拒绝/i;
/** What a program has written. If it failed, the rows that say so stand out; where none does, its last word. */
function outputLines(text: unknown, failed: boolean): Line[] {
  const rows = plainLines(text, "output")
    .map((row) => ({ ...row, text: row.text.replace(RULES, "$1$1$1") }))
    .filter(({ text: row }, i, all) => !/^\s*([=\-_*#~─═━])\1\1\s*$/.test(row) || all.length === 1);
  while (rows.length > 0 && !rows[rows.length - 1].text.trim()) rows.pop();
  if (!failed) return rows;
  const told = rows.some((row) => WRONG.test(row.text));
  return rows.map((row, i) => (told ? WRONG.test(row.text) : i === rows.length - 1) ? { ...row, kind: "error" } : row);
}

/**
 * How the rows are numbered, if they are. The numbers of lines go up by one from row to row, and only where
 * something without a number stands between them something has been left out; the times of a log do not.
 */
function readStyle(raw: readonly string[]) {
  const first = raw.find((item) => item.trim()) ?? "";
  const pattern = READ_PREFIXES.find((prefix) => prefix.test(first));
  if (!pattern) return null;
  let last = NaN;
  let between = false;
  for (const item of raw) {
    const no = Number.parseInt(pattern.exec(item)?.[1] ?? "", 10);
    if (Number.isNaN(no)) { between = true; continue; }
    if (between ? no <= last : no !== last + 1 && !Number.isNaN(last)) return null;
    last = no;
    between = false;
  }
  return pattern;
}

function fileLines(text: unknown, numbered: boolean): Line[] {
  const raw = textLines(text);
  const pattern = numbered ? readStyle(raw) : null;
  if (!pattern) return raw.map((item) => line("text", expandTabs(item)));
  return raw.map((item) => {
    const match = pattern.exec(item);
    if (!match) return line("text", expandTabs(item));
    return line("text", expandTabs(match[2]), Number.parseInt(match[1], 10));
  });
}

/** Removes the indentation shared by every real row; a gap marker is not code. */
function dedent(rows: Line[]) {
  let common = Infinity;
  for (const row of rows) {
    if (row.kind === "gap" || !row.text.trim()) continue;
    let spaces = 0;
    while (spaces < row.text.length && row.text.charCodeAt(spaces) === 32) spaces += 1;
    if (spaces < common) common = spaces;
  }
  if (!Number.isFinite(common) || common <= 0) return;
  for (const row of rows) {
    let cut = 0;
    while (cut < common && row.text.charCodeAt(cut) === 32) cut += 1;
    if (cut > 0) row.text = row.text.slice(cut);
  }
}

function widest(text: string) {
  if (text.length <= WIDEST) return text;
  let cut = WIDEST - 1;
  const code = text.charCodeAt(cut - 1);
  if (code >= 0xd800 && code <= 0xdbff) cut -= 1;
  return `${text.slice(0, cut)}…`;
}

function limitOf(most: number | undefined) {
  if (most === undefined) return MOST;
  if (!Number.isFinite(most)) return most === Infinity ? Infinity : MOST;
  return Math.max(0, Math.floor(most));
}

/** Tools that cut their rows by bytes, as `cut -c` does, often leave half a sign at the end. All it says is that the row goes on. */
const HALVED = /^([^\uFFFD]+)\uFFFD{1,3}$/;

function finish(path: string, rows: Line[], more: boolean, most: number | undefined): Excerpt {
  for (const row of rows) {
    row.text = trimEnd(row.text);
    if (row.kind !== "add" && row.kind !== "del") row.text = row.text.replace(HALVED, "$1…");
  }
  dedent(rows);
  while (rows.length > 0 && rows[rows.length - 1].kind !== "gap" && !rows[rows.length - 1].text.trim()) rows.pop();
  for (const row of rows) row.text = widest(row.text);
  const limit = limitOf(most);
  const cut = rows.length > limit;
  const kept = rows.slice(0, limit);
  if (cut || more) return { path, lines: kept, more: true };
  if (!path && kept.length === 0) return NOTHING;
  return { path, lines: kept, more: false };
}

function argumentsOf(call: WorkStep["call"]): unknown {
  const payload = call.payload;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return payload;
  const key = ARGUMENT_KEYS[call.rawType ?? ""];
  const record = payload as Record<string, unknown>;
  return key && key in record ? record[key] : record;
}

function incompletePatch(text: string) {
  return text.includes(PATCH) && !text.includes(END_PATCH);
}

function missingEditSide(call: WorkStep["call"]) {
  const args = argumentsOf(call);
  if (typeof args === "string") return incompletePatch(args);
  if (!args || typeof args !== "object" || Array.isArray(args)) return false;
  const record = args as Record<string, unknown>;
  const oldValue = OLD_KEYS.some((key) => typeof record[key] === "string");
  const newValue = NEW_KEYS.some((key) => typeof record[key] === "string");
  if (oldValue !== newValue) return true;
  for (const key of ["input", "patch", "patchText"]) {
    if (typeof record[key] === "string" && incompletePatch(record[key] as string)) return true;
  }
  return false;
}

function resultCut(call: WorkStep["call"] | undefined) {
  if (!call) return false;
  return call.payloadChars !== undefined || (call.payload == null && call.summaryChars !== undefined);
}

function callCut(call: WorkStep["call"]) {
  return call.payloadChars !== undefined;
}

/** What of it was only wanted: nobody has made it. */
const LOOKED_FOR: Partial<Record<LineKind, LineKind>> = { del: "text", text: "text", gap: "gap" };

function renderFile(file: FileChange): Line[] {
  const rows: Line[] = [];
  const forced: LineKind | null = file.action === "write" || file.action === "add" ? "add"
    : file.action === "delete" ? "del" : null;
  for (const run of file.runs) {
    if (run.kind === "note") {
      // That a file has no line break at its end is said between two rows, and nothing is left out there.
      for (const raw of run.text.split("\n")) if (!raw.startsWith("\\")) rows.push(line("gap", expandTabs(raw)));
      continue;
    }
    const kind: LineKind = forced ?? (run.kind === "add" ? "add" : run.kind === "delete" ? "del" : "text");
    const prefix = run.kind === "add" ? "+" : run.kind === "delete" ? "-" : " ";
    for (const raw of run.text.split("\n")) {
      const text = raw.startsWith(prefix) ? raw.slice(1) : raw;
      rows.push(line(kind, expandTabs(text)));
    }
  }
  return rows;
}

function editExcerpt(step: WorkStep, view: EditView, most: number | undefined): Excerpt {
  if (!view.files.length) return NOTHING;
  const files = view.files.map((file) => ({ path: file.movedTo || file.path, rows: renderFile(file) }));
  const changed = files.filter(({ rows }) => rows.length > 0);
  const { path } = changed[0] ?? files[0];
  let more = callCut(step.call) || missingEditSide(step.call);
  const notice = step.result ? editNotice(toolOutcome(step.result)) : null;
  if (notice?.failed) {
    // Nothing of it is in the file: first why, and below that what was looked for.
    const wanted = changed.flatMap(({ rows }) => rows).flatMap((row): Line[] => { const kind = LOOKED_FOR[row.kind]; return kind ? [{ ...row, kind }] : []; });
    dedent(wanted);
    return finish(path, [...textLines(notice.text.trim() ? notice.text : "").map((raw) => line("error", expandTabs(raw))), ...wanted], more || resultCut(step.result), most);
  }
  const rows: Line[] = [];
  for (const file of changed) {
    // Every file on its own margin, and with its name if there are several.
    dedent(file.rows);
    if (files.length > 1) rows.push(line("file", file.path));
    rows.push(...file.rows);
  }
  return finish(path, rows, more, most);
}

function isSearch(step: WorkStep, view: ReturnType<typeof toolCallView>): boolean {
  if (view?.kind === "command") {
    const line = lineOf(view.commands.join("\n"));
    return SEARCHES.test(line) || /^git\s+grep(?:\s|$)/i.test(line);
  }
  const name = (step.call.toolName || step.call.title || "").trim().toLowerCase()
    .replace(/^mcp_{1,2}[\w-]+?__/, "");
  return /^(?:grep|rg|ag|findstr|search|grep_search|codebase_search|toolsearch)(?:_|$)/.test(name);
}

function readExcerpt(step: WorkStep, view: ReturnType<typeof toolCallView>, most: number | undefined): Excerpt {
  let path = "";
  if (view?.kind === "command") {
    const { files } = readCommandFiles(view.commands.join("\n"));
    const file = files.find((entry) => entry.kind === "read");
    if (file) path = joinPath(file.folder, file.path);
  } else {
    path = readToolFile(step.call)?.path ?? "";
  }
  const search = isSearch(step, view);
  if (view?.kind === "command" && !search && !path) return commandExcerpt(step, view, most);
  const outcome = step.result ? toolOutcome(step.result) : null;
  let rows: Line[];
  if (step.failed) rows = outputLines(outcome?.text, true);
  else if (search) rows = plainLines(outcome?.text, "hit");
  // A program writes a file as it is, and a tool with the numbers of its lines.
  else rows = fileLines(outcome?.text, view?.kind !== "command" || NUMBERS.test(view.commands.join("\n")));
  const more = Boolean(step.result && (resultCut(step.result) || outcome?.stillRunning));
  return finish(path, rows, more, most);
}

/** The beginning of a command tells what it is, and the end of what it wrote how it went. What is missing in between is a gap. */
function commandExcerpt(step: WorkStep, view: CommandView, most: number | undefined): Excerpt {
  const commands = (view.commands.length > 0 ? textLines(withoutFolder(view.commands.join("\n"))) : []).map((raw) => line("command", trimEnd(expandTabs(raw))));
  while (commands.length > 0 && !commands[commands.length - 1].text) commands.pop();
  let more = false;
  let written: Line[] = [];
  if (step.result) {
    const outcome = toolOutcome(step.result);
    written = outputLines(outcome.text, step.failed || outcome.failed);
    more = resultCut(step.result) || Boolean(outcome.stillRunning);
  }
  const limit = limitOf(most);
  const head = commands.slice(0, Math.min(limit, Math.max(COMMAND, limit - written.length)));
  const room = Math.max(0, limit - head.length);
  const tail = written.length > room ? written.slice(written.length - room) : written;
  const gap = callCut(step.call) || head.length < commands.length || tail.length < written.length;
  return finish("", [...head, ...(gap ? [line("gap", "")] : []), ...tail], more, Infinity);
}

/** What a helper has been asked for says more than the name of the tool. */
function messageOf(step: WorkStep) {
  const args = step.kind === "team" ? argumentsOf(step.call) : null;
  const message = args && typeof args === "object" && "message" in args ? args.message : "";
  return typeof message === "string" ? message.trim() : "";
}

function otherExcerpt(step: WorkStep, most: number | undefined): Excerpt {
  const callMore = step.call.summaryChars !== undefined || callCut(step.call);
  if (step.kind === "say") return finish("", plainLines((step.headline || step.call.summary || "").trim(), "prose"), callMore, most);
  const outcome = step.result ? toolOutcome(step.result) : null;
  const failed = Boolean(outcome && (step.failed || outcome.failed));
  // The tools of a team answer in JSON, which is meant for the agent.
  const worth = (text: string) => Boolean(text) && !(step.kind === "team" && /^[[{]/.test(text));
  const message = messageOf(step);
  if (message && !failed) return finish("", plainLines(message, "prose"), callMore, most);
  const answer = outcome?.text.trim() ?? "";
  // What was looked for on the web is told by the step itself.
  if (step.kind === "web" && !answer) return NOTHING;
  const answerMore = Boolean(step.result && (resultCut(step.result) || outcome?.stillRunning));
  if (failed || worth(answer)) return finish("", answer ? outputLines(outcome!.text, failed) : [], answerMore || (!answer && callCut(step.call)), most);
  const text = (step.call.summary || "").trim();
  if (worth(text)) return finish("", plainLines(text, "prose"), callMore, most);
  return finish("", [], step.kind !== "team" && (answerMore || callCut(step.call)), most);
}

/** At most `most` lines (default 24). The same step must give an equal result again. */
export function excerptOf(step: WorkStep, most?: number): Excerpt {
  if (!step || !step.call) return NOTHING;
  try {
    const view = toolCallView(step.call);
    if (view?.kind === "edit") return editExcerpt(step, view, most);
    if (step.kind === "read") return readExcerpt(step, view, most);
    if (view?.kind === "command") return commandExcerpt(step, view, most);
    return otherExcerpt(step, most);
  } catch {
    return NOTHING;
  }
}
