import { language } from "@codemirror/language";
import { EditorState } from "@codemirror/state";
import { TreeFragment, type Input, type Parser, type Tree } from "@lezer/common";
import { describe, expect, it } from "vitest";
import { loadFileEditorExtensions } from "../utils/fileEditorLanguage";

const PYTHON = Array.from({ length: 24 }, (_, index) => [
  `def step_${index}(value: int, names: list[str]) -> dict[str, int]:`,
  `    """Counts the names of step ${index}."""`,
  "    found: dict[str, int] = {}",
  "    for name in names:",
  "        if name.startswith(\"_\"):",
  "            continue",
  `        found[name] = value + ${index}`,
  "    return found",
  "", "", "",
].join("\n")).join("");

const YAML = `services:\n${Array.from({ length: 24 }, (_, index) => [
  `  service-${index}:`,
  `    image: registry.example/app:${index}`,
  "    ports:",
  `      - "80:${index}"`,
  `      - "81:${index}"`,
  "    environment:",
  `      NAME: value ${index}`,
  "      LIST:",
  "        - first: 1",
  "          second: 2",
  "        - first: 3",
  "", "",
].join("\n")).join("")}`;

function inputOf(text: string): Input {
  return { length: text.length, lineChunks: false, chunk: (from) => text.slice(from), read: (from, to) => text.slice(from, to) };
}

/** Parses the way the editor does: up to a stop first, and from there on with what it has. */
function parseWithStop(parser: Parser, text: string, stop: number) {
  const run = (fragments: readonly TreeFragment[], end?: number) => {
    const parse = parser.startParse(inputOf(text), fragments, [{ from: 0, to: text.length }]);
    if (end !== undefined) parse.stopAt(end);
    let tree: Tree | null = null;
    while (!tree) tree = parse.advance();
    return tree;
  };
  return run(TreeFragment.addTree(run([], stop), [], true));
}

function blocksOf(tree: Tree) {
  const blocks: string[] = [];
  tree.iterate({ enter: ({ name, from, to }) => { if (/Definition|Pair|Body/.test(name)) blocks.push(`${name} ${from}-${to}`); } });
  return blocks.join("\n");
}

function wrongStops(parser: Parser, text: string) {
  const whole = blocksOf(parser.parse(text));
  const stops = Array.from({ length: Math.floor(text.length / 150) }, (_, index) => 100 + index * 150);
  return stops.filter((stop) => blocksOf(parseWithStop(parser, text, stop)) !== whole);
}

describe("languages with indented blocks", () => {
  it.each([["scripts/run.py", PYTHON], ["compose.yaml", YAML]])("finds the same blocks in %s wherever a parse stopped", async (path, text) => {
    const state = EditorState.create({ extensions: await loadFileEditorExtensions(path) });
    expect(wrongStops(state.facet(language)!.parser, text)).toEqual([]);
  });
});
