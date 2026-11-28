import type { StreamParser } from "@codemirror/language";
import { properties } from "@codemirror/legacy-modes/mode/properties";

export const ini: StreamParser<unknown> = {
  ...properties,
  name: "ini",
  token(stream, state) {
    const style = properties.token(stream, state);
    if (style === "def") return "propertyName";
    if (style === "quote") return "string";
    return style;
  },
  languageData: { commentTokens: { line: "#" } },
};
