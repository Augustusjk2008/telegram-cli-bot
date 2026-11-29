import type { StreamParser } from "@codemirror/language";

type IniState = {
  part: "start" | "separator" | "value";
  optionIndent: number | null;
  continued: boolean;
};

function iniParser(dialect: "ini" | "systemd"): StreamParser<IniState> {
  return {
    name: "ini",
    languageData: { commentTokens: { line: "#" } },
    startState: () => ({ part: "start", optionIndent: null, continued: false }),
    blankLine(state) { state.continued = false; },
    token(stream, state) {
      if (stream.sol()) state.part = "start";
      if (stream.eatSpace()) {
        if (stream.eol()) state.continued = false;
        return null;
      }
      if (state.part === "start") {
        if (stream.match(/^[;#].*/)) return "comment";
        // ConfigParser compares the number of leading characters, including tabs.
        const indent = stream.pos;
        if (state.continued || (dialect === "ini" && state.optionIndent !== null && indent > state.optionIndent)) {
          state.part = "value";
        } else if (stream.match(/^\[[^\]]*\]?/)) {
          state.optionIndent = null;
          return "heading";
        } else {
          state.optionIndent = indent;
          state.part = "separator";
          if (stream.match(/^[^:=]*[^\s:=]/)) return "propertyName";
        }
      }
      if (state.part === "separator" && stream.eat(/[:=]/)) {
        state.part = "value";
        return "operator";
      }
      stream.skipToEnd();
      state.continued = dialect === "systemd" && stream.string.endsWith("\\");
      return "string";
    },
  };
}

export const ini = iniParser("ini");
export const systemdUnit = iniParser("systemd");
