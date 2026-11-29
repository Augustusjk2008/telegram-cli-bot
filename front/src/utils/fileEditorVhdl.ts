import type { StreamParser } from "@codemirror/language";
import { vhdl as legacyVhdl } from "@codemirror/legacy-modes/mode/vhdl";

// Keep the preceding significant token alongside the legacy mode's indentation state.
type VhdlState = { afterPrefix?: boolean };
const base = legacyVhdl as StreamParser<VhdlState>;

export const vhdl: StreamParser<VhdlState> = {
  ...base,
  token(stream, state) {
    if (stream.peek() === "'") {
      if ((!state.afterPrefix || !stream.match(/^'[a-z(\\]/i, false)) && stream.match(/^'.'/u)) {
        state.afterPrefix = true;
        return "character";
      }
      if (stream.match(/^'(?:[a-z]\w*|\\(?:[^\\]|\\\\)+\\)/i)) {
        state.afterPrefix = true;
        return "attributeName";
      }
      stream.next();
      state.afterPrefix = false;
      return "operator";
    }
    const style = base.token(stream, state);
    const text = stream.current();
    if (style === "variable" && text.toLowerCase() === "force") {
      state.afterPrefix = false;
      return "keyword";
    }
    if (style !== "comment" && text.trim()) {
      state.afterPrefix = style === "variable" || style === "string.special"
        || text === ")" || text === "]" || text.toLowerCase() === "all";
    }
    return style;
  },
};
