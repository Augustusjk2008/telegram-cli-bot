import { ensureSyntaxTree, foldable, language } from "@codemirror/language";
import { EditorState } from "@codemirror/state";
import { highlightTree, tags, type Tag } from "@lezer/highlight";
import { expect, test } from "vitest";
import { FILE_EDITOR_HIGHLIGHT_STYLE } from "../utils/fileEditorHighlight";
import { inferFileEditorLanguageId, loadFileEditorExtensions } from "../utils/fileEditorLanguage";

async function openFile(path: string, doc: string) {
  return EditorState.create({ doc, extensions: await loadFileEditorExtensions(path) });
}

function treeOf(state: EditorState) {
  return ensureSyntaxTree(state, state.doc.length, 1000)!;
}

function expectHighlights(state: EditorState, expected: [string, Tag][]) {
  const spans = new Map<string, string>();
  highlightTree(treeOf(state), FILE_EDITOR_HIGHLIGHT_STYLE, (from, to, classes) => {
    spans.set(state.sliceDoc(from, to), classes);
  });
  for (const [text, tag] of expected) {
    expect(spans.get(text), text).toBe(FILE_EDITOR_HIGHLIGHT_STYLE.style([tag]));
  }
}

test.each([
  ["C:\\tools\\run.CMD", "bat"], ["scripts/build.bash", "shell"], ["home/.bashrc", "shell"],
  ["modules/Tools.PSM1", "powershell"], ["Tools.psd1", "powershell"], ["stubs/pathlib.pyi", "python"],
  ["config.YaMl", "yaml"], [".env", "dotenv"], ["app/.env.production.local", "dotenv"],
  ["pytest.ini", "ini"], ["events.ndjson", "jsonl"], ["layout.xml", "xml"], ["logic.vhdl", "vhdl"],
])("opens %s with the %s grammar", async (path, name) => {
  expect((await openFile(path, "")).facet(language)?.name).toBe(name);
});

test("matches special basenames within the selected directory", () => {
  expect(inferFileEditorLanguageId("C:\\repo\\tsconfig.build.json")).toBe("jsonc");
  expect(inferFileEditorLanguageId(".env.example/package.json")).toBe("json");
  expect(inferFileEditorLanguageId("other-tsconfig.json")).toBe("json");
  expect(inferFileEditorLanguageId("etc.bashrc")).toBe("");
});

test("YAML workflow steps can be highlighted and folded", async () => {
  const state = await openFile("ci.yml", 'jobs:\n  build:\n    name: "Build"\n    # step\n    runs-on: linux');
  expectHighlights(state, [["jobs", tags.propertyName], ['"Build"', tags.string], ["# step", tags.comment]]);
  const line = state.doc.line(2);
  expect(foldable(state, line.from, line.to)).toEqual({ from: line.to, to: state.doc.length });
});

test("dotenv handles expansion, quoted hashes, multiline values and trailing comments", async () => {
  const state = await openFile("config\\.env.example", [
    'export URL="https://host/#anchor"',
    'RAW=abc#def # inline',
    'EMPTY= \t# disabled',
    'COLOR=#ffeecc',
    'MULTI="line one',
    '# still quoted ${ROOT}" # after quote',
    "NEXT='end'",
  ].join("\r\n"));
  expectHighlights(state, [
    ["export", tags.keyword], ["URL", tags.propertyName], ['"https://host/#anchor"', tags.string],
    ["abc#def", tags.string], ["# inline", tags.comment], ["# still quoted ", tags.string],
    ["# disabled", tags.comment], ["#ffeecc", tags.string],
    ["${ROOT}", tags.variableName], ["# after quote", tags.comment], ["NEXT", tags.propertyName],
  ]);
});

test("literal quotes in nested Tcl braced words leave following commands in command mode", async () => {
  const sample = 'set pattern {[^"]+}\nset nested {before { " } after \\} }\nputs "done"';
  expectHighlights(await openFile("sample.tcl", sample), [["puts", tags.keyword], ['"done"', tags.string]]);
});

test("Tcl recognizes comments at command boundaries and follows escaped newlines", async () => {
  const state = await openFile("build.tcl", [
    "  #*** build settings",
    "set color #ff00aa; # comment after a command",
    "set other \\",
    "  #literal",
    "# continued \\",
    "still a comment",
    "# ends here \\\\",
    "puts $color",
  ].join("\n"));
  expectHighlights(state, [
    ["#*** build settings", tags.comment], ["#ff00aa", tags.string],
    ["# comment after a command", tags.comment], ["#literal", tags.string],
    ["still a comment", tags.comment], ["puts", tags.keyword],
  ]);
});

test("Tcl distinguishes braced data from script bodies and stops comments at the enclosing brace", async () => {
  const state = await openFile("colors.tcl", [
    "set c {red;#ff0000}; puts done",
    "if {1} {#*banner",
    "  set x [# nested",
    "    list item]; # end of body}; return $x",
  ].join("\n"));
  expectHighlights(state, [
    ["{red;#ff0000}", tags.string], ["puts", tags.keyword], ["#*banner", tags.comment],
    ["# nested", tags.comment], ["list", tags.keyword], ["# end of body", tags.comment],
    ["return", tags.keyword],
  ]);
});

test("Tcl highlights callbacks, switch arms, and if branch markers", async () => {
  const state = await openFile("callbacks.tcl", [
    "after 0 {# later", "  puts done}",
    "switch -glob -- $name {", "  {two words} {# arm", "    incr count}", "  default {break}", "}",
    "if {$a} then {list a} elseif {$b} {list b} else {list c}",
  ].join("\n"));
  expectHighlights(state, [
    ["# later", tags.comment], ["puts", tags.keyword], ["# arm", tags.comment], ["incr", tags.keyword],
    ["break", tags.keyword], ["then", tags.keyword], ["elseif", tags.keyword], ["else", tags.keyword],
  ]);
});

test("Tcl switch parses quoted list patterns as data and quoted bodies as scripts", async () => {
  const state = await openFile("switch.tcl", 'switch -- {[} { "[" {puts match} default "return other" }');
  expectHighlights(state, [['"["', tags.string], ["puts", tags.keyword], ["return", tags.keyword]]);
});

test("Tcl highlights decoded switch scripts at their original source offsets", async () => {
  const source = 'switch -- a { a "puts \\"x;#y\\"; incr n" default "# skip\\nreturn ok" }';
  const state = await openFile("switch.tcl", source);
  expectHighlights(state, [
    ['\\"x;#y\\"', tags.string], ["incr", tags.keyword], ["# skip", tags.comment], ["return", tags.keyword],
  ]);
});

test.each(["$a(foo;#bar)", "$(foo;#bar)"])("Tcl keeps the hash and semicolon inside %s", async name => {
  const state = await openFile("lookup.tcl", "puts " + name + "; return done");
  expectHighlights(state, [[name, tags.variableName], ["return", tags.keyword]]);
});

test("INI keeps indented continuation lines in the preceding option's value", async () => {
  const state = await openFile("pytest.ini", [
    "[pytest]", "  testpaths =", "    tests", "    examples/plugins",
    "  markers =", "    # note", "    smoke: smoke tests", "", "  addopts = -q",
    "[another]", "\tpatterns =", "  !keep.txt", "\tkey = value",
  ].join("\n"));
  expectHighlights(state, [
    ["tests", tags.string], ["examples/plugins", tags.string], ["markers", tags.propertyName],
    ["# note", tags.comment], ["smoke: smoke tests", tags.string],
    ["addopts", tags.propertyName], ["!keep.txt", tags.string], ["key", tags.propertyName],
  ]);
});

test.each(["", " \t "])("systemd backslash continuation skips comments and ends at a blank line (%j)", async blank => {
  const state = await openFile("example.service", [
    "[Service]", "ExecStart=/bin/program \\", "# note", "  --flag=value \\",
    blank, "  WorkingDirectory=/srv",
  ].join("\n"));
  expectHighlights(state, [["--flag=value \\", tags.string], ["WorkingDirectory", tags.propertyName]]);
});

test("VHDL distinguishes attributes, qualified expressions and character literals", async () => {
  const state = await openFile("logic.vhd", [
    "if data'length > 0 then", "  flag <= std_logic'('1');", "  ch <= '(';", "  n := cfg'X'length;",
    "  clk <= force 'H';", "  clk <= FORCE '0';", "end if;",
  ].join("\n"));
  expectHighlights(state, [
    ["'length", tags.attributeName], ["0", tags.number], ["then", tags.keyword],
    ["'1'", tags.character], ["'('", tags.character], ["'X'length", tags.attributeName],
    ["'H'", tags.character], ["'0'", tags.character],
  ]);
});

test("JSONC handles both comment forms and trailing commas while ordinary JSON stays strict", async () => {
  const source = '{\n// option\n"url": "https://site", /* first\nsecond */\n}';
  for (const path of ["project.jsonc", "configs/TSCONFIG.JSON"]) {
    const state = await openFile(path, source);
    expectHighlights(state, [
      ["// option", tags.comment], ["/* first\nsecond */", tags.comment],
      ['"url"', tags.propertyName], ['"https://site"', tags.string],
    ]);
    expect(treeOf(state).toString()).not.toContain("⚠");
  }
  expect(treeOf(await openFile("package.json", source)).toString()).toContain("⚠");
});

test("JSON Lines isolates an incomplete record from later objects and scalar records during edits", async () => {
  const state = await openFile("trace.jsonl", '{"bad":\r\n{"next":42}\r\ntrue\r\n');
  function records(current: EditorState) {
    return treeOf(current).topNode.getChildren("JsonText").map(node => node.toString());
  }
  const before = records(state);
  expect(before).toHaveLength(3);
  expect(before[0]).toContain("⚠");
  expect(before[1]).not.toContain("⚠");
  expect(before[2]).toBe("JsonText(True)");
  expectHighlights(state, [['"next"', tags.propertyName], ["42", tags.number], ["true", tags.bool]]);
  const fixed = state.update({ changes: { from: state.doc.line(1).to, insert: "null}" } }).state;
  const after = records(fixed);
  expect(after[0]).not.toContain("⚠");
  expect(after.slice(1)).toEqual(before.slice(1));
});

test.each<{ path: string; doc: string; tokens: [string, Tag][] }>([
  { path: "frps.toml", doc: 'port = 7000\nname = "test"', tokens: [["port", tags.propertyName], ["7000", tags.number], ['"test"', tags.string]] },
  { path: "orbit.service", doc: "[Service]\nExecStart=/bin/app", tokens: [["[Service]", tags.heading], ["ExecStart", tags.propertyName], ["/bin/app", tags.string]] },
  { path: "logo.svg", doc: '<svg width="12"/>', tokens: [["svg", tags.tagName], ["width", tags.attributeName], ['"12"', tags.attributeValue]] },
  {
    path: "build.tcl", doc: '# prepare\nset jobs 2\nputs "run #$jobs"',
    tokens: [["# prepare", tags.comment], ["set", tags.keyword], ["2", tags.number], ['"run #', tags.string], ["$jobs", tags.variableName]],
  },
  { path: "clock.vhd", doc: "-- clock\nentity clk is", tokens: [["-- clock", tags.comment], ["entity", tags.keyword]] },
])("highlights $path in the active editor palette", async ({ path, doc, tokens }) => {
  expectHighlights(await openFile(path, doc), tokens);
});
