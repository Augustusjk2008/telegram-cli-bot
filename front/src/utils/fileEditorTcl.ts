import type { StreamParser } from "@codemirror/language";
import { tcl as commands } from "@codemirror/legacy-modes/mode/tcl";

// The legacy command mode handles double quotes only inside parenthesized arguments.
// Tcl also uses quoted words directly in commands such as puts and set.
export const tcl: StreamParser<{ commands: unknown; quoted: boolean }> = {
  name: "tcl",
  languageData: commands.languageData,
  startState: (indentUnit) => ({ commands: commands.startState!(indentUnit), quoted: false }),
  copyState: (state) => ({ commands: Object.assign({}, state.commands), quoted: state.quoted }),
  token(stream, state) {
    if (stream.match(/^\\.?/)) return "escape";
    if (stream.eat('"')) {
      state.quoted = !state.quoted;
      return "string";
    }
    if (state.quoted) {
      if (stream.match(/^\$(?:\{[^}]+\}|[\w:]+)/)) return "variableName";
      stream.next();
      stream.eatWhile(/[^"\\$]/);
      return "string";
    }
    return commands.token(stream, state.commands);
  },
};
