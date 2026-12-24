/*
 * Most agent steps are shell commands, so "ran a command" says little. This reads a command line far
 * enough to tell looking around from changing files and from running something, and to name the
 * files and lines it shows or writes.
 */

export type CommandReading = {
  kind: "read" | "edit" | "run";
  /** The file it works on, or the program when no file is named. */
  target: string;
  /** What this program was given, or the script it runs. Missing where nothing says what the command is about. */
  args?: string[];
};

/** Lines counted from 1. A negative `from` counts from the end, and `to` may be `Infinity`. */
export type LineRange = { from: number; to: number };

export type CommandFile = {
  kind: "read" | "edit";
  path: string;
  /** The folder the command had changed to; empty for the one it started in. */
  folder: string;
  /** The lines that were printed. Missing for a search and wherever only the output can tell. */
  lines?: LineRange;
  /** Texts in the command that may now stand in the file: a here-document, or a script's strings. */
  texts?: string[];
};

/** Say nothing about the work: they move around, set variables, check something or wait. */
const SETUP = new Set([
  "cd", "pushd", "popd", "set", "export", "unset", "source", ".", "echo", "printf", "true", "false", ":", "sleep",
  "wait", "then", "fi", "do", "done", "else", "elif", "if", "for", "while", "until", "case", "esac", "{", "}", "local",
  "read", "exit", "return", "break", "continue", "test", "[", "[[", "trap", "ulimit", "umask", "shopt", "eval", "exec",
  "date", "clear",
]);
/** Run another program that follows them. */
const PREFIXES = new Set(["!", "sudo", "env", "time", "nohup", "nice", "command", "builtin", "xargs", "stdbuf", "setsid", "npx", "uv", "uvx"]);
/** Options of theirs that are followed by a value, which is not that program yet. */
const PREFIX_VALUES: Record<string, RegExp> = {
  env: /^(?:-[uC]|--unset|--chdir)$/,
  sudo: /^-[ughpCDRT]$/,
  nice: /^-n$/,
  xargs: /^-[nIPLdsaE]$/,
};
const READERS = new Set([
  "cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "ag", "find", "fd", "ls", "tree", "wc", "stat",
  "file", "diff", "cmp", "du", "df", "awk", "gawk", "jq", "nl", "sort", "uniq", "cut", "tr", "which", "whereis", "type",
  "pwd", "ps", "pgrep", "lsof", "ss", "id", "whoami", "uname", "hostname", "realpath", "readlink", "basename", "dirname",
  "md5sum", "sha256sum", "xxd", "hexdump", "strings", "column", "bat", "eza", "free", "uptime", "fc-list", "pdftotext",
  "get-content", "get-childitem", "select-string", "dir", "findstr",
]);
const EDITORS = new Set([
  "tee", "mv", "cp", "rm", "touch", "mkdir", "rmdir", "ln", "chmod", "chown", "patch", "truncate", "install", "rsync",
  "unzip", "tar", "dos2unix", "apply_patch", "set-content", "add-content", "remove-item", "copy-item", "move-item", "new-item",
]);
const GIT_READS = new Set([
  "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "branch", "remote", "rev-parse", "describe",
  "shortlog", "reflog", "cat-file", "config", "check-ignore", "merge-base", "rev-list", "name-rev", "for-each-ref", "tag",
]);

const RANK = { read: 0, run: 1, edit: 2 } as const;

type Command = {
  words: string[];
  /** The file its output goes to. */
  writes: string;
  /** It reads what the command before it printed. */
  piped: boolean;
  /** Its here-document. */
  body?: string;
};

/**
 * Splits a script into its commands. Quoted text and here-documents stay in one piece, and variables
 * the script has set to a plain text are filled in.
 */
function splitCommands(script: string): Command[] {
  const commands: Command[] = [];
  const variables = new Map<string, string>();
  const fill = (text: string) => text.replace(/\$(?:\{(\w+)\}|(\w+))/g, (all, braced, bare) => variables.get(braced ?? bare) ?? all);
  let piped = false;
  let body: string | undefined;
  let words: string[] = [];
  let word: string | null = null;
  let writes = "";
  let redirect = false;
  let index = 0;
  const endWord = () => {
    if (word !== null) {
      if (redirect) {
        if (!/^(?:\/dev\/|&)/.test(word)) writes ||= word;
        redirect = false;
      } else {
        words.push(word);
      }
    }
    word = null;
  };
  const endCommand = () => {
    endWord();
    if (words.length > 0 || writes) {
      commands.push({ words, writes, piped, ...(body === undefined ? {} : { body }) });
      piped = false;
    }
    for (const one of words[0] === "export" ? words.slice(1) : words) {
      const set = /^(\w+)=([\s\S]*)$/.exec(one);
      if (!set) break;
      if (/[$`]/.test(set[2])) variables.delete(set[1]);
      else variables.set(set[1], set[2]);
    }
    words = [];
    writes = "";
    redirect = false;
    body = undefined;
  };
  while (index < script.length) {
    const char = script[index];
    if (char === "'" || char === "\"") {
      let end = index + 1;
      while (end < script.length && script[end] !== char) end += char === "\"" && script[end] === "\\" ? 2 : 1;
      const quoted = script.slice(index + 1, end);
      word = (word ?? "") + (char === "\"" ? fill(quoted) : quoted);
      index = end + 1;
    } else if (char === "$") {
      const [name] = /^\$(?:\{\w+\}|\w*)/.exec(script.slice(index, index + 80)) ?? [char];
      word = (word ?? "") + fill(name);
      index += name.length;
    } else if (char === "\\" && /[\w.:-]$/.test(word ?? "") && /\w/.test(script[index + 1] ?? "")) {
      // `src\main.ts` in PowerShell; nobody escapes a letter inside a word.
      word += char;
      index += 1;
    } else if (char === "\\") {
      if (script[index + 1] !== "\n") word = (word ?? "") + (script[index + 1] ?? "");
      index += 2;
    } else if (char === "#" && word === null) {
      const end = script.indexOf("\n", index);
      index = end < 0 ? script.length : end;
    } else if (char === "<" && script[index + 1] === "<" && script[index + 2] !== "<") {
      endWord();
      const marker = /^<<-?\s*(?:'([^']+)'|"([^"]+)"|\\?([\w.-]+))/.exec(script.slice(index, index + 80));
      if (!marker) {
        index += 2;
        continue;
      }
      const label = marker[1] ?? marker[2] ?? marker[3];
      const lineEnd = script.indexOf("\n", index);
      const rest = lineEnd < 0 ? "" : script.slice(index + marker[0].length, lineEnd);
      const target = />{1,2}\s*([^\s|;&]+)/.exec(rest);
      if (target) writes ||= fill(target[1].replace(/["']/g, ""));
      const start = lineEnd < 0 ? script.length : lineEnd + 1;
      const close = new RegExp(`^\\s*${label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*$`, "m").exec(script.slice(start));
      body = script.slice(start, close ? start + close.index : script.length);
      index = close ? start + close.index + close[0].length : script.length;
      endCommand();
    } else if (char === ">" ) {
      // `2>&1` and `>/dev/null` write no file; the digit in front belongs to the redirection.
      if (word !== null && /^\d$/.test(word)) word = null;
      endWord();
      index += script[index + 1] === ">" ? 2 : 1;
      redirect = true;
    } else if (/[\n;|&]/.test(char)) {
      if (char === "&" && redirect) {
        word = "&";
        index += 1;
        while (/[\d-]/.test(script[index] ?? "")) index += 1;
        endWord();
        continue;
      }
      endCommand();
      // A pipe may end its line; the next command still reads from it.
      if (char === "|" && script[index + 1] !== "|" && script[index - 1] !== "|") piped = true;
      index += 1;
    } else if (/[\s()]/.test(char)) {
      endWord();
      index += 1;
    } else {
      word = (word ?? "") + char;
      index += 1;
    }
  }
  endCommand();
  return commands;
}

function looksLikePath(word: string) {
  return !word.startsWith("-") && !/^[a-z]+:\/\//i.test(word) && !/[*?{}$`<>=]/.test(word) && !/\s/.test(word)
    && (/^(?:~|\.{0,2}|[a-zA-Z]:)[\\/]/.test(word) || /^[\w@.-]+(?:[\\/][\w@.+-]+)+$/.test(word)
      || /^[\w@-][\w@.-]*\.[a-zA-Z][\w]{0,7}$/.test(word));
}

function programName(word: string) {
  return word.slice(Math.max(word.lastIndexOf("/"), word.lastIndexOf("\\")) + 1).toLowerCase().replace(/\.exe$/, "");
}

/** The program and its arguments, without the variables and programs that only start it. */
function withoutPrefixes(words: string[]) {
  let rest = words;
  for (;;) {
    while (rest.length > 0 && /^\w+=/.test(rest[0])) rest = rest.slice(1);
    const name = rest.length > 0 ? programName(rest[0]) : "";
    if (name === "timeout") {
      rest = rest.slice(1);
      while (rest.length > 0 && (/^-/.test(rest[0]) || /^[\d.]+[smhd]?$/.test(rest[0]))) rest = rest.slice(1);
    } else if (PREFIXES.has(name) && rest.length > 1) {
      rest = rest.slice(1);
      while (rest.length > 0 && rest[0].startsWith("-")) rest = rest.slice(PREFIX_VALUES[name]?.test(rest[0]) ? 2 : 1);
    } else {
      return rest;
    }
  }
}

function readOne(rest: string[], writes: string): CommandReading | null {
  if (rest.length === 0) return writes ? { kind: "edit", target: writes } : null;
  const program = programName(rest[0]);
  const args = rest.slice(1);
  if (SETUP.has(program)) {
    return writes && (program === "echo" || program === "printf") ? { kind: "edit", target: writes } : null;
  }
  const paths = args.filter(looksLikePath);
  if (program === "git") {
    const command = args.find((word) => !word.startsWith("-") && !word.includes("/")) ?? "";
    return { kind: GIT_READS.has(command) ? "read" : "run", target: "git" };
  }
  if (program === "sed" || program === "perl") {
    const inPlace = args.some((word) => /^-[a-zA-Z]*i/.test(word) || word === "--in-place");
    if (program === "sed" || inPlace) {
      return { kind: inPlace ? "edit" : "read", target: paths[paths.length - 1] ?? program };
    }
  }
  if (program === "cat" && writes) return { kind: "edit", target: writes };
  if (READERS.has(program)) return { kind: "read", target: paths[paths.length - 1] ?? program };
  if (EDITORS.has(program)) return { kind: "edit", target: paths[paths.length - 1] ?? (writes || program) };
  if (/^(?:python[\d.]*|node|deno|bun|ruby|bash|sh|zsh|pwsh|powershell)$/.test(program)) {
    return { kind: "run", target: paths[0] ?? program };
  }
  return { kind: "run", target: program };
}

const cache = new Map<string, CommandReading>();

export function readCommandLine(script: string): CommandReading {
  let reading = cache.get(script);
  if (!reading) {
    const found = splitCommands(script).flatMap(({ words, writes }) => {
      const rest = withoutPrefixes(words);
      const one = readOne(rest, writes);
      if (!one) return [];
      const file = rest.indexOf(one.target);
      return [{ ...one, args: file > 0 && one.kind !== "run" ? [] : rest.slice(Math.max(0, file) + 1) }];
    });
    // The strongest action names the step; among equals the first one does.
    reading = found.reduce<CommandReading | null>(
      (best, one) => (!best || RANK[one.kind] > RANK[best.kind] ? one : best),
      null,
    ) ?? { kind: "run", target: "shell" };
    if (cache.size > 4000) cache.clear();
    cache.set(script, reading);
  }
  return reading;
}

// ---------------------------------------------------------------------------------- files and lines

const WHOLE: LineRange = { from: 1, to: Infinity };
const SEARCHES = new Set(["grep", "egrep", "fgrep", "rg", "ag"]);
/** Print whole lines of a file in order, so the lines someone sees are known. */
const PRINTERS = new Set(["cat", "bat", "nl", "less", "more", "head", "tail", "sed", "awk", "gawk", "get-content", "gc", "type"]);
/** Shorten or recolour lines but keep them and their order. */
const PASSING = new Set(["cat", "bat", "nl", "less", "more", "cut", "tr", "expand", "tee", "out-string"]);
const INTERPRETER = /^(?:python[\d.]*|pypy3?|node|deno|bun)$/;

function numberAfter(args: string[], option: RegExp) {
  const at = args.findIndex((word) => option.test(word));
  const value = at < 0 ? NaN : Number.parseInt(args[at + 1] ?? "", 10);
  return Number.isNaN(value) ? undefined : value;
}

/** The lines a program passes on from what it reads; `null` when they cannot be told. */
function passedLines(program: string, args: string[]): LineRange[] | null {
  if (program === "head" || program === "tail") {
    const text = args.join(" ");
    if (/(?:^|\s)(?:-c|--bytes)/.test(text)) return program === "head" ? [WHOLE] : null;
    const found = /(?:^|\s)(?:(?:-n|--lines)[= ]*([+-]?\d+)|([+-]\d+))(?=\s|$)/.exec(text);
    const value = found ? found[1] ?? found[2] : "10";
    const count = Math.abs(Number.parseInt(value, 10));
    if (program === "head") return found?.[1]?.startsWith("-") ? [WHOLE] : [{ from: 1, to: count }];
    return count > 0 ? [{ from: value.startsWith("+") ? count : -count, to: Infinity }] : null;
  }
  if (program === "sed") {
    if (!args.some((word) => /^-[a-zA-Z]*n/.test(word) || word === "--quiet" || word === "--silent")) return [WHOLE];
    const ranges = args.filter((word) => !word.startsWith("-")).join(";").split(/[;\n{}]/).flatMap((part) => {
      const found = /^\s*(\d+)\s*(?:,\s*(\+?)(\d+|\$)\s*)?p\s*$/.exec(part);
      if (!found) return [];
      const from = Number(found[1]);
      const end = found[3] === undefined ? from : found[3] === "$" ? Infinity : Number(found[3]) + (found[2] ? from : 0);
      return [{ from: Math.max(1, from), to: Math.max(from, end) }];
    });
    return ranges.length > 0 ? ranges : null;
  }
  if (program === "awk" || program === "gawk") {
    const text = args.join(" ");
    const between = /\bF?NR\s*==\s*(\d+)\s*,\s*F?NR\s*==\s*(\d+)/.exec(text);
    if (between) return [{ from: Number(between[1]), to: Number(between[2]) }];
    const exact = /\bF?NR\s*==\s*(\d+)/.exec(text);
    if (exact) return [{ from: Number(exact[1]), to: Number(exact[1]) }];
    const low = /\bF?NR\s*>(=?)\s*(\d+)/.exec(text);
    const high = /\bF?NR\s*<(=?)\s*(\d+)/.exec(text);
    if (!low && !high) return null;
    return [{
      from: low ? Number(low[2]) + (low[1] ? 0 : 1) : 1,
      to: high ? Number(high[2]) - (high[1] ? 0 : 1) : Infinity,
    }];
  }
  if (program === "get-content" || program === "gc" || program === "type" || program === "select-object" || program === "select") {
    const last = numberAfter(args, /^-(?:tail|last)$/i);
    if (last) return [{ from: -last, to: Infinity }];
    const skipped = numberAfter(args, /^-skip$/i) ?? 0;
    const first = numberAfter(args, /^-(?:totalcount|head|first)$/i);
    return [{ from: skipped + 1, to: first ? skipped + first : Infinity }];
  }
  return PASSING.has(program) ? [WHOLE] : null;
}

/** The lines left of `lines` when only the `part` of them is shown. */
function within(lines: LineRange, part: LineRange): LineRange {
  if (lines.from < 0) return lines;
  if (part.from < 0) {
    return lines.to === Infinity ? part : { from: Math.max(lines.from, lines.to + part.from + 1), to: lines.to };
  }
  return { from: Math.min(lines.to, lines.from + part.from - 1), to: Math.min(lines.to, lines.from + part.to - 1) };
}

/** The files among a program's arguments. Searches, `sed` and `awk` take their pattern or script first. */
function fileArguments(program: string, args: string[]) {
  const words = args.filter((word) => !word.startsWith("-"));
  const scripted = SEARCHES.has(program) || program === "sed" || program === "awk" || program === "gawk";
  const given = args.some((word) => /^-[a-zA-Z]*[ef]$/.test(word) || word.startsWith("--regexp"));
  return (scripted && !given ? words.slice(1) : words)
    .filter((word) => looksLikePath(word) || /^[A-Z][A-Za-z]{3,}$/.test(word))
    .filter((word) => !/(?:^|[\\/])\.{0,2}$/.test(word));
}

type StringLiteral = { start: number; end: number; value: string };

const ESCAPES: Record<string, string> = { n: "\n", t: "\t", r: "\r" };

/** String literals of a Python or JavaScript source, outside comments. */
function stringLiterals(source: string): StringLiteral[] {
  const found: StringLiteral[] = [];
  const pattern = /#[^\n]*|\/\/[^\n]*|([rRbBfFuU]{0,2})("""|'''|["'`])/g;
  for (let match = pattern.exec(source); match; match = pattern.exec(source)) {
    const quote = match[2];
    if (!quote) continue;
    const start = match.index + match[0].length;
    let end = start;
    while (end < source.length && !source.startsWith(quote, end)) {
      if (source[end] === "\n" && quote.length === 1 && quote !== "`") break;
      end += source[end] === "\\" ? 2 : 1;
    }
    const raw = source.slice(start, end);
    const value = /r/i.test(match[1]) ? raw
      : raw.replace(/\\(\r?\n|[\s\S])/g, (_, char: string) => char.includes("\n") ? "" : ESCAPES[char] ?? (/[\\"'`$]/.test(char) ? char : `\\${char}`));
    found.push({ start: match.index, end: Math.min(source.length, end + quote.length), value });
    pattern.lastIndex = Math.max(end + quote.length, match.index + 1);
  }
  return found;
}

/**
 * The files a Python or Node script writes, as far as their names stand in its text: directly, in a
 * variable, or joined to a folder that does. `texts` are its strings, one of which is the new text.
 */
function writtenFiles(source: string): { paths: string[]; texts: string[] } {
  const literals = stringLiterals(source);
  // Long texts are replaced by nothing, and every other literal by its number.
  let text = "";
  let at = 0;
  literals.forEach((literal, index) => {
    text += source.slice(at, literal.start) + (literal.value.length > 400 || literal.value.includes("\n") ? "``" : `\`${index}\``);
    at = literal.end;
  });
  text += source.slice(at);

  const values = new Map<string, string>();
  const valueOf = (expression: string): string | null => {
    let value: string | null = null;
    const parts = expression.replace(/\b(?:pathlib\.)?(?:Pure|Posix)?Path\(|\b(?:os\.)?path\.(?:join|resolve)\(|\bjoin\(|[()]/g, " ").split(/\s+\/\s+|,/);
    for (const part of parts) {
      const word = part.trim();
      const literal = /^`(\d+)`$/.exec(word);
      const piece = literal ? literals[Number(literal[1])].value : values.get(word) ?? null;
      if (piece === null) return null;
      value = value === null || isAnchored(piece) ? piece : joinPath(value, piece);
    }
    return value;
  };
  for (const [, name, expression] of text.matchAll(/(?:^|[;\n])[ \t]*(?:const |let |var )?(\w+)[ \t]*=[ \t]*([^=\n;][^\n;]*)/g)) {
    const value = valueOf(expression);
    if (value !== null) values.set(name, value);
  }
  const written = new Set<string>();
  let unnamed = false;
  const targets = [
    /([\w.]+|\([^()\n]*(?:\([^()\n]*\))?[^()\n]*\)|\bPath\([^()\n]*\))\.write_(?:text|bytes)\(/g,
    /(?<![\w.])open\(\s*([^,\n]+?),\s*(?:mode\s*=\s*)?(?:encoding\s*=\s*`\d+`,\s*)?`(\d+)`/g,
    /\bwriteFile(?:Sync)?\(\s*([^,\n]+(?:\([^()\n]*\))?),/g,
  ];
  for (const pattern of targets) {
    for (const match of text.matchAll(pattern)) {
      if (match[2] !== undefined && !/^[wax]|\+/.test(literals[Number(match[2])].value)) continue;
      const value = valueOf(match[1]);
      if (value && looksLikePath(value)) written.add(value);
      else unnamed = true;
    }
  }
  if (written.size === 0 && unnamed) {
    // The name goes through a function or a loop: `edit("src/a.ts", …)`, `for path in ["src/a.ts"]`.
    for (const [, index] of text.matchAll(/[(\[]\s*`(\d+)`\s*[,)\]]/g)) {
      const { value } = literals[Number(index)];
      if (looksLikePath(value) && /\.[a-zA-Z]\w{0,7}$/.test(value)) written.add(value);
    }
  }
  return { paths: [...written], texts: literals.map(({ value }) => value) };
}

function isAnchored(path: string) {
  return /^(?:[\\/~]|[a-zA-Z]:)/.test(path);
}

export function joinPath(folder: string, path: string) {
  if (!folder || isAnchored(path)) return path;
  return path ? `${folder.replace(/[\\/]+$/, "")}/${path}` : folder;
}

/** The files whose lines a command shows or writes, in order, and the folder it ends in. */
export function readCommandFiles(script: string): { files: CommandFile[]; folder: string } {
  const files: CommandFile[] = [];
  let folder = "";
  /** What the running pipe has shown so far. */
  let shown: CommandFile[] = [];
  const finish = () => {
    files.push(...shown);
    shown = [];
  };
  for (const command of splitCommands(script)) {
    const words = withoutPrefixes(command.words);
    const program = programName(words[0] ?? "");
    const args = words.slice(1);
    if (command.piped && shown.length > 0) {
      const parts = passedLines(program, args);
      if (parts && !(program === "tee" && args.length > 0)) {
        shown = shown.flatMap((file) => file.lines
          ? parts.map((part) => ({ ...file, lines: within(file.lines!, part) }))
          : [file]);
        continue;
      }
      shown = shown.map(({ lines: _lines, ...file }) => file);
      continue;
    }
    finish();
    if (program === "cd" || program === "pushd" || program === "set-location") {
      const target = args.find((word) => !word.startsWith("-"));
      if (target && !/[$`*?]/.test(target)) folder = joinPath(folder, target);
      continue;
    }
    const edit = (path: string, texts?: string[]) => {
      if (looksLikePath(path) || /^[\w.-]+$/.test(path)) files.push({ kind: "edit", path, folder, ...(texts ? { texts } : {}) });
    };
    const body = command.body === undefined ? undefined : [command.body];
    if (command.writes && (!program || program === "cat" || program === "echo" || program === "printf")) {
      edit(command.writes, body);
    } else if (program === "tee") {
      // Without a here-document it only keeps the output of another program.
      if (body) for (const path of fileArguments(program, args)) edit(path, body);
    } else if ((program === "sed" || program === "perl") && args.some((word) => /^-[a-zA-Z]*i/.test(word) || word.startsWith("--in-place"))) {
      for (const path of fileArguments("sed", args)) edit(path);
    } else if (INTERPRETER.test(program)) {
      const at = args.findIndex((word) => /^-(?:c|e|p|pe)$/.test(word) || word === "--eval");
      const source = at >= 0 ? args[at + 1] : args.length === 0 || args[args.length - 1] === "-" || command.body ? command.body : undefined;
      if (source) {
        const { paths, texts } = writtenFiles(source);
        for (const path of paths) edit(path, texts);
      }
    } else if (SEARCHES.has(program)) {
      const paths = fileArguments(program, args);
      // A search through several files is a look around, and a count or a check shows no lines.
      if (paths.length === 1 && /\.\w+$/.test(paths[0]) && !args.some((word) => /^-[a-zA-Z]*[clqL]/.test(word))) {
        shown = [{ kind: "read", path: paths[0], folder }];
      }
    } else if (PRINTERS.has(program)) {
      const parts = passedLines(program, args);
      shown = fileArguments(program, args).flatMap((path): CommandFile[] => {
        const file: CommandFile = { kind: "read", path, folder };
        return parts ? parts.map((lines) => ({ ...file, lines })) : [file];
      });
    }
  }
  finish();
  return { files, folder };
}
