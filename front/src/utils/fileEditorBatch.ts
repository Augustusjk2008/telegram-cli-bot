import type { StreamParser } from "@codemirror/language";

const controlWords = new Set(["call", "do", "else", "exit", "for", "goto", "if", "in"]);
const keywords = new Set([
  "assoc", "break", "cd", "chcp", "chdir", "cls", "color", "copy", "date", "defined", "del", "dir",
  "echo", "endlocal", "equ", "erase", "errorlevel", "exist", "ftype", "geq", "gtr", "leq", "lss",
  "md", "mkdir", "mklink", "move", "neq", "not", "off", "on", "path", "pause", "popd", "prompt",
  "pushd", "rd", "ren", "rename", "rmdir", "set", "setlocal", "shift", "start", "time", "title",
  "type", "ver", "verify", "vol",
]);

// Positional parameters (%1, %~dp0, %*) and FOR variables (%%i, %%~fi).
const parameter = /^(?:%(?:~[fdpnxsatz]*)?\d|%\*|%%(?:~[fdpnxsatz]*)?[a-z])/i;
const environmentVariable = /^(?:%[^%"\s][^%"]*%|![^!"\s][^!"]*!)/;

export const batch: StreamParser<{ quoted: boolean; commandStart: boolean }> = {
  name: "bat",
  startState: () => ({ quoted: false, commandStart: true }),
  token(stream, state) {
    if (stream.sol()) {
      state.quoted = false;
      state.commandStart = true;
    }
    if (!state.quoted && stream.eatSpace()) return null;
    if (state.commandStart) {
      if (stream.eat("@")) return "meta";
      state.commandStart = false;
      if (stream.match(/^(?:::|rem(?=\s|$)).*/i)) return "comment";
    }

    if (stream.match(parameter) || stream.match(environmentVariable)) return "variableName";
    if (stream.eat('"')) {
      state.quoted = !state.quoted;
      return "string";
    }
    if (state.quoted) {
      stream.next();
      stream.eatWhile(/[^"%!]/);
      return "string";
    }

    if (stream.match(/^\^.?/)) return "escape";
    if (stream.match(/^(?:&&?|\|\|?|\()/)) {
      state.commandStart = true;
      return "operator";
    }
    if (stream.match(/^[<>=)]+/)) return "operator";
    if (stream.match(/^:[\w.-]+/)) return "labelName";
    if (stream.match(/^\d+\b/)) return "number";
    if (stream.eatWhile(/[\w-]/)) {
      const word = stream.current().toLowerCase();
      if (controlWords.has(word)) return "controlKeyword";
      if (keywords.has(word)) return "keyword";
    } else {
      stream.next();
    }
    return null;
  },
  languageData: { commentTokens: { line: "REM" } },
};
