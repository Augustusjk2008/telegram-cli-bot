/*
 * Most agent steps are shell commands, so "ran a command" says little. This reads a command line far
 * enough to tell looking around from changing files and from running something.
 */

export type CommandReading = {
  kind: "read" | "edit" | "run";
  /** The file it works on, or the program when no file is named. */
  target: string;
};

/** Say nothing about the work: they move around, set variables or wait. */
const SETUP = new Set([
  "cd", "pushd", "popd", "set", "export", "unset", "source", ".", "echo", "printf", "true", "false", ":", "sleep",
  "wait", "then", "fi", "do", "done", "else", "elif", "if", "for", "while", "until", "case", "esac", "{", "}", "local",
  "read", "exit", "return", "trap", "ulimit", "umask", "shopt", "eval", "exec", "date", "clear",
]);
/** Run another program that follows them. */
const PREFIXES = new Set(["sudo", "env", "time", "nohup", "nice", "command", "builtin", "xargs", "stdbuf", "setsid", "npx", "uv", "uvx"]);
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

/** Splits a script into its commands. Quoted text and here-documents stay in one piece. */
function splitCommands(script: string): { words: string[]; writes: string }[] {
  const commands: { words: string[]; writes: string }[] = [];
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
    if (words.length > 0 || writes) commands.push({ words, writes });
    words = [];
    writes = "";
    redirect = false;
  };
  while (index < script.length) {
    const char = script[index];
    if (char === "'" || char === "\"") {
      let end = index + 1;
      while (end < script.length && script[end] !== char) end += char === "\"" && script[end] === "\\" ? 2 : 1;
      word = (word ?? "") + script.slice(index + 1, end);
      index = end + 1;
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
      if (target) writes ||= target[1].replace(/["']/g, "");
      const body = lineEnd < 0 ? script.length : lineEnd + 1;
      const close = new RegExp(`^\\s*${label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*$`, "m").exec(script.slice(body));
      index = close ? body + close.index + close[0].length : script.length;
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
    && (/^(?:~|\.{0,2})\//.test(word) || /^[\w@.-]+(?:\/[\w@.+-]+)+$/.test(word) || /^[\w@-][\w@.-]*\.[a-zA-Z][\w]{0,7}$/.test(word));
}

function programName(word: string) {
  return word.slice(Math.max(word.lastIndexOf("/"), word.lastIndexOf("\\")) + 1).toLowerCase().replace(/\.exe$/, "");
}

function readOne(words: string[], writes: string): CommandReading | null {
  let rest = words;
  for (;;) {
    while (rest.length > 0 && /^\w+=/.test(rest[0])) rest = rest.slice(1);
    const name = rest.length > 0 ? programName(rest[0]) : "";
    if (name === "timeout") {
      rest = rest.slice(1);
      while (rest.length > 0 && (/^-/.test(rest[0]) || /^[\d.]+[smhd]?$/.test(rest[0]))) rest = rest.slice(1);
    } else if (PREFIXES.has(name) && rest.length > 1) {
      rest = rest.slice(1);
      while (rest.length > 0 && rest[0].startsWith("-")) rest = rest.slice(1);
    } else {
      break;
    }
  }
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
      const one = readOne(words, writes);
      return one ? [one] : [];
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
