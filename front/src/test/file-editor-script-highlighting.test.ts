import { ensureSyntaxTree } from "@codemirror/language";
import { EditorState } from "@codemirror/state";
import { highlightTree, tags, type Tag } from "@lezer/highlight";
import { expect, test } from "vitest";
import { FILE_EDITOR_HIGHLIGHT_STYLE } from "../utils/fileEditorHighlight";
import { inferFileEditorLanguageId, loadFileEditorExtensions } from "../utils/fileEditorLanguage";

const scripts: { path: string; languageId: string; doc: string; tokens: [string, Tag][] }[] = [
  {
    path: "scripts\\start.BaT",
    languageId: "bat",
    doc: [
      "@EcHo off",
      "  @ReM setup",
      ":: entry point",
      ":start",
      'set "root=%~dp0"',
      'for %%i in ("%root%") do echo !name!',
      'echo "rem & text" & rem finished',
    ].join("\r\n"),
    tokens: [
      ["EcHo", tags.keyword], ["ReM setup", tags.comment], [":: entry point", tags.comment],
      [":start", tags.labelName], ["%~dp0", tags.variableName], ["%%i", tags.variableName],
      ["%root%", tags.variableName], ["!name!", tags.variableName], ['"rem & text"', tags.string],
      ["rem finished", tags.comment],
    ],
  },
  {
    path: "scripts/start.SH",
    languageId: "shellscript",
    doc: "#!/bin/sh\n# setup\nif [ \"$name\" ]; then echo 'ready'; fi",
    tokens: [
      ["#!/bin/sh", tags.meta], ["# setup", tags.comment], ["if", tags.keyword],
      ["$name", tags.variableName], ["'ready'", tags.string],
    ],
  },
  {
    path: "scripts/start.Ps1",
    languageId: "powershell",
    doc: "<# setup\ncontinues #>\nif ($name) { Write-Output 'ready' }",
    tokens: [
      ["continues #>", tags.comment], ["if", tags.keyword], ["$name", tags.variableName],
      ["Write-Output", tags.standard(tags.variableName)], ["'ready'", tags.string],
    ],
  },
];

test.each(scripts)("applies the editor's syntax colours to $path", async ({ path, languageId, doc, tokens }) => {
  expect(inferFileEditorLanguageId(path)).toBe(languageId);
  const state = EditorState.create({ doc, extensions: await loadFileEditorExtensions(path) });
  const tree = ensureSyntaxTree(state, state.doc.length, 1000)!;
  const spans = new Map<string, string>();
  highlightTree(tree, FILE_EDITOR_HIGHLIGHT_STYLE, (from, to, classes) => {
    spans.set(state.sliceDoc(from, to), classes);
  });
  for (const [token, tag] of tokens) {
    expect(spans.get(token), token).toBe(FILE_EDITOR_HIGHLIGHT_STYLE.style([tag]));
  }
});
