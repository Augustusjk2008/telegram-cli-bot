import { simpleMode, type Rule } from "@codemirror/legacy-modes/mode/simple-mode";

const space: Rule = { regex: /[ \t]+/ };
const comment: Rule = { regex: /#.*/, token: "comment" };
const trailingComment: Rule = { regex: /([ \t]+)(#.*)/, token: ["", "comment"] };
const variable: Rule = { regex: /\$\{[\w.]+(?::-[^}]*)?\}/, token: "variableName" };
// A quoted value can span lines. All other states start a fresh binding on the next line.
const nextBinding: Rule = { sol: true, regex: /(?:)/, next: "start" };

export const dotenv = simpleMode({
  start: [
    space, comment,
    { regex: /export(?=[ \t])/, token: "keyword" },
    { regex: /'[^']+'|[^=\s#]+/, token: "propertyName", next: "assignment" },
  ],
  assignment: [nextBinding, space, comment, { regex: /=/, token: "operator", next: "value" }],
  value: [
    nextBinding, trailingComment, space,
    { regex: /"/, token: "string", next: "doubleQuoted" },
    { regex: /'/, token: "string", next: "singleQuoted" },
    { regex: /(?:)/, next: "unquoted" },
  ],
  unquoted: [
    nextBinding, variable,
    trailingComment,
    { regex: /[^\s$]+|[ \t]+|\$/, token: "string" },
  ],
  doubleQuoted: [
    variable,
    { regex: /\\[\\'"abfnrtv]/, token: "escape" },
    { regex: /"/, token: "string", next: "afterValue" },
    { regex: /[^"\\$]+|[\\$]/, token: "string" },
  ],
  singleQuoted: [
    variable,
    { regex: /\\[\\']/, token: "escape" },
    { regex: /'/, token: "string", next: "afterValue" },
    { regex: /[^'\\$]+|[\\$]/, token: "string" },
  ],
  afterValue: [nextBinding, space, comment],
  languageData: { name: "dotenv", commentTokens: { line: "#" } },
});
