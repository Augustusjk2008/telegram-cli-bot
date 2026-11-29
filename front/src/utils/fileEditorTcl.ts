import { StringStream, type StreamParser } from "@codemirror/language";
import { tcl as commands } from "@codemirror/legacy-modes/mode/tcl";
import { decodeTclListSegment } from "./fileEditorTclList";

type Script = {
  kind: "script" | "expression" | "switchList";
  command: string;
  subcommand: string;
  lastWord: string;
  words: number;
  switchSubject: number | null;
  wordStart: boolean;
  bracket: boolean;
};
type TokenSpan = { end: number; style: string | null };
type QuotedListScript = { kind: "listScript"; state: TclState; pending: TokenSpan[]; skipIndent: boolean };
type Frame = Script | QuotedListScript | { kind: "quoted" } | { kind: "index" } | { kind: "literal" };
type BoundedWord = { parentFrames: number; close: "}" | '"'; depth: number; end: number };
type TclState = {
  frames: Frame[];
  bounds: BoundedWord[];
  continuation: "comment" | "command" | null;
};

function script(kind: Script["kind"] = "script", bracket = false): Script {
  return { kind, command: "", subcommand: "", lastWord: "", words: 0, switchSubject: null, wordStart: true, bracket };
}

function startTcl(): TclState {
  return { frames: [script()], bounds: [], continuation: null };
}

function copyTcl(state: TclState): TclState {
  return {
    frames: state.frames.map(frame => frame.kind === "listScript"
      ? { ...frame, state: copyTcl(frame.state), pending: frame.pending.slice() } : { ...frame }),
    bounds: state.bounds.map(word => ({ ...word })),
    continuation: state.continuation,
  };
}

function blankTclLine(state: TclState) {
  state.continuation = null;
  const frame = state.frames.at(-1);
  if (frame?.kind === "listScript") {
    frame.skipIndent = false;
    blankTclLine(frame.state);
  }
}

function startWord(frame: Script, text = "") {
  if (!frame.wordStart) return;
  if (frame.words === 0) frame.command = text.replace(/^::/, "");
  if (frame.words === 1) frame.subcommand = text;
  if (frame.command === "switch" && frame.words > 0 && frame.switchSubject === null
      && (frame.lastWord === "--" || (!text.startsWith("-") && !["-matchvar", "-indexvar"].includes(frame.lastWord)))) {
    frame.switchSubject = frame.words;
  }
  frame.lastWord = text;
  frame.words++;
  frame.wordStart = false;
}

// Tcl passes braced words as literal data. These builtins evaluate particular arguments.
function argumentFrame(frame: Script): Frame {
  const index = frame.words;
  if (frame.kind === "switchList") return index % 2 ? script() : { kind: "literal" };
  switch (frame.command) {
    case "expr": return script("expression");
    case "if": return script(index === 1 || frame.lastWord === "elseif" ? "expression" : "script");
    case "while": return script(index === 1 ? "expression" : "script");
    case "for": return script(index === 2 ? "expression" : "script");
    case "proc":
      if (index === 3) return script();
      break;
    case "foreach": case "lmap":
      if (index >= 3 && index % 2 === 1) return script();
      break;
    case "catch": case "time":
      if (index === 1) return script();
      break;
    case "try":
      if (index % 4 === 1 || frame.lastWord === "finally") return script();
      break;
    case "namespace":
      if ((frame.subcommand === "eval" || frame.subcommand === "inscope") && index >= 3) return script();
      if (frame.subcommand === "code" && index === 2) return script();
      break;
    case "dict":
      if ((frame.subcommand === "for" || frame.subcommand === "map") && index === 4) return script();
      break;
    case "after":
      if (index >= 2 && frame.subcommand !== "info") return script();
      break;
    case "fileevent": case "bind":
      if (index === 3) return script();
      break;
    case "switch":
      if (frame.switchSubject !== null) {
        const patternsAndBodies = index - frame.switchSubject - 1;
        if (patternsAndBodies === 0) return script("switchList");
        if (patternsAndBodies % 2 === 1) return script();
      }
      break;
    case "eval": case "uplevel":
      return script();
  }
  return { kind: "literal" };
}

// Tcl groups braced words and quoted list elements before evaluating an embedded script.
// Limit the inner tokenizer to that word even when it is reading a comment or a string.
function findWordEnd(word: BoundedWord, line: string, from: number) {
  const marks = word.close === "}" ? /\\.|[{}]/g : /\\.|"/g;
  marks.lastIndex = from;
  word.end = -1;
  for (let match; (match = marks.exec(line));) {
    if (match[0] === "{") word.depth++;
    if (match[0] === word.close && --word.depth === 0) {
      word.end = match.index;
      break;
    }
  }
}

function lineComment(stream: StringStream, state: TclState) {
  stream.skipToEnd();
  let backslashes = 0;
  for (let pos = stream.pos - 1; stream.string[pos] === "\\"; pos--) backslashes++;
  state.continuation = backslashes % 2 ? "comment" : null;
  return "comment";
}

function readVariable(stream: StringStream, state: TclState) {
  if (!stream.match(/^\$(?:\{[^}]*\}|[\w:]+\(?|\()/)) return false;
  if (stream.current().endsWith("(")) state.frames.push({ kind: "index" });
  return true;
}

function substitutionToken(stream: StringStream, state: TclState, kind: "quoted" | "index") {
  const style = kind === "quoted" ? "string" : "variableName";
  if (stream.eat(kind === "quoted" ? '"' : ")")) {
    state.frames.pop();
    return style;
  }
  if (stream.eat("[")) {
    state.frames.push(script("script", true));
    return null;
  }
  if (readVariable(stream, state)) return "variableName";
  if (stream.match(/^\\.?/)) return "escape";
  if (!stream.eatWhile(kind === "quoted" ? /[^"[$\\]/ : /[^)[$\\]/)) stream.next();
  return style;
}

function quotedListScriptToken(stream: StringStream, frame: QuotedListScript) {
  if (!frame.pending.length) {
    if (frame.skipIndent) {
      frame.skipIndent = false;
      if (stream.eatWhile(/[ \t]/)) {
        if (stream.eol()) blankTclLine(frame.state);
        return null;
      }
    }
    const { text, offsets, joinsNextLine } = decodeTclListSegment(stream.string, stream.pos);
    let decoded = 0;
    let rawEnd = stream.pos;
    let lastStyle: string | null = null;
    const lines = text.split("\n");
    for (const [index, line] of lines.entries()) {
      const input = new StringStream(line, 4, stream.indentUnit);
      if (!line) blankTclLine(frame.state);
      while (!input.eol()) {
        input.start = input.pos;
        lastStyle = tcl.token(input, frame.state);
        const end = offsets[decoded + input.pos];
        if (end > rawEnd) frame.pending.push({ end, style: lastStyle });
        rawEnd = end;
      }
      decoded += line.length;
      if (index < lines.length - 1) {
        rawEnd = offsets[++decoded];
        frame.pending.push({ end: rawEnd, style: "escape" });
      }
    }
    if (joinsNextLine) frame.state.continuation = lastStyle === "comment" ? "comment" : "command";
    frame.skipIndent = joinsNextLine;
    frame.pending.reverse();
  }
  const span = frame.pending.pop()!;
  stream.pos = span.end;
  return span.style;
}

function scriptToken(stream: StringStream, state: TclState, frame: Script): string | null {
  if (stream.eatSpace()) {
    frame.wordStart = true;
    return null;
  }
  if (frame.kind !== "switchList" && stream.eat(";")) {
    Object.assign(frame, script(frame.kind, frame.bracket));
    return null;
  }
  if (frame.bracket && stream.eat("]")) {
    state.frames.pop();
    return null;
  }
  if (frame.kind === "script" && !frame.words && stream.peek() === "#") return lineComment(stream, state);
  if (stream.match(/^\\.?/)) {
    if (stream.current() === "\\") {
      state.continuation = "command";
      frame.wordStart = true;
    } else startWord(frame);
    return "escape";
  }
  const delimiter = stream.peek();
  if (frame.wordStart && (delimiter === "{" || (frame.kind === "switchList" && delimiter === '"'))) {
    stream.next();
    let inner = argumentFrame(frame);
    if (delimiter === '"' && inner.kind === "script") {
      inner = { kind: "listScript", state: startTcl(), pending: [], skipIndent: false };
    }
    const word: BoundedWord = {
      parentFrames: state.frames.length,
      close: delimiter === "{" ? "}" : '"',
      depth: 1,
      end: -1,
    };
    findWordEnd(word, stream.string, stream.pos);
    startWord(frame);
    state.bounds.push(word);
    state.frames.push(inner);
    return inner.kind === "literal" ? "string" : null;
  }
  if (frame.wordStart && stream.eat('"')) {
    startWord(frame);
    state.frames.push({ kind: "quoted" });
    return "string";
  }
  if (frame.kind === "switchList") {
    stream.eatWhile(/[^\s\\]/);
    startWord(frame);
    return "string";
  }
  if (stream.eat("[")) {
    startWord(frame);
    state.frames.push(script("script", true));
    return null;
  }
  if (readVariable(stream, state)) {
    startWord(frame);
    return "variableName";
  }
  if (stream.match(/^#[^\s;[\]{}"\\$]*/)) {
    startWord(frame);
    return "string";
  }
  if (stream.match(/^[+-]?(?:0[xob][\da-f]+|\d+(?:\.\d+)?(?:e[+-]?\d+)?)\b/i)) {
    startWord(frame);
    return "number";
  }
  const commandStart = !frame.words;
  if (!stream.eatWhile(/[^\s;[\]{}"$\\#]/)) stream.next();
  const text = stream.current();
  startWord(frame, text);
  if (frame.command === "if" && /^(?:then|elseif|else)$/.test(text)) return "keyword";
  if (commandStart) {
    const name = new StringStream(frame.command, 4, 2);
    if (frame.command && commands.token(name, commands.startState!(2)) === "keyword" && name.eol()) return "keyword";
  }
  return null;
}

export const tcl: StreamParser<TclState> = {
  name: "tcl",
  languageData: commands.languageData,
  startState: startTcl,
  copyState: copyTcl,
  blankLine: blankTclLine,
  token(stream, state) {
    const frame = state.frames[state.frames.length - 1];
    const continued = stream.sol() ? state.continuation : null;
    if (stream.sol()) {
      for (const word of state.bounds) findWordEnd(word, stream.string, 0);
      if (!continued && frame.kind === "script") Object.assign(frame, script("script", frame.bracket));
      if (frame.kind === "switchList") frame.wordStart = true;
      state.continuation = null;
    }
    // An incomplete inner word can outlast its enclosing argument while the user edits.
    let boundary: BoundedWord | undefined;
    for (const word of state.bounds) {
      if (word.end >= 0 && (!boundary || word.end < boundary.end)) boundary = word;
    }
    if (boundary?.end === stream.pos) {
      const literal = state.frames[boundary.parentFrames].kind === "literal";
      stream.next();
      state.frames.length = boundary.parentFrames;
      state.bounds.length = state.bounds.indexOf(boundary);
      return literal ? "string" : null;
    }
    const line = stream.string;
    if (boundary) stream.string = line.slice(0, boundary.end);
    try {
      if (continued === "comment") return lineComment(stream, state);
      if (frame.kind === "listScript") return quotedListScriptToken(stream, frame);
      if (frame.kind === "quoted" || frame.kind === "index") return substitutionToken(stream, state, frame.kind);
      if (frame.kind === "literal") {
        stream.skipToEnd();
        return "string";
      }
      return scriptToken(stream, state, frame);
    } finally {
      stream.string = line;
    }
  },
};
