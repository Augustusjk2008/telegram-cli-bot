import { jsonLanguage } from "@codemirror/lang-json";
import { LRLanguage } from "@codemirror/language";
import { parseMixed } from "@lezer/common";
import { parser } from "./fileEditorJsonLines.grammar";

export const jsonLines = LRLanguage.define({
  name: "jsonl",
  parser: parser.configure({
    wrap: parseMixed((node) => node.name === "Record" ? { parser: jsonLanguage.parser } : null),
  }),
});
