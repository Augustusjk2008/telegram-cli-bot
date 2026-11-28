import type { StreamParser } from "@codemirror/language";
import { tcl as commands } from "@codemirror/legacy-modes/mode/tcl";

// The legacy command mode handles double quotes only inside parenthesized arguments.
// Tcl also uses quoted words directly in commands such as puts and set. A
// braced argument can itself hold a script, but its quotes cannot outlive it.
type TclState = { commands: unknown; braces: number; quoteDepth: number | null };

export const tcl: StreamParser<TclState> = {
  name: "tcl",
  languageData: commands.languageData,
  startState: (indentUnit) => ({ commands: commands.startState!(indentUnit), braces: 0, quoteDepth: null }),
  copyState: (state) => ({ ...state, commands: Object.assign({}, state.commands) }),
  token(stream, state) {
    if (stream.match(/^\\.?/)) return "escape";
    const wordStart = stream.sol() || /[\s;\[]/.test(stream.string[stream.pos - 1]);
    if ((state.braces > 0 || (wordStart && state.quoteDepth === null)) && stream.eat("{")) {
      state.braces++;
      return null;
    }
    if (state.braces && stream.eat("}")) {
      state.braces--;
      if (state.quoteDepth !== null && state.quoteDepth > state.braces) state.quoteDepth = null;
      return null;
    }
    if (stream.eat('"')) {
      if (state.quoteDepth !== null) state.quoteDepth = null;
      else if (wordStart) state.quoteDepth = state.braces;
      return "string";
    }
    if (state.quoteDepth !== null) {
      if (stream.match(/^\$(?:\{[^}]+\}|[\w:]+)/)) return "variableName";
      stream.next();
      stream.eatWhile(state.braces ? /[^"\\${}]/ : /[^"\\$]/);
      return "string";
    }
    const style = commands.token(stream, state.commands);
    // The legacy mode can consume adjacent braces as part of a single token.
    if (state.braces) {
      for (const mark of stream.current().match(/\\.|[{}]/g) ?? []) {
        if (mark === "{") state.braces++;
        else if (mark === "}") state.braces = Math.max(0, state.braces - 1);
      }
    }
    return style;
  },
};
