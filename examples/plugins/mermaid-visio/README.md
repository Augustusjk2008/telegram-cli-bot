# Mermaid Visio

Exports Mermaid flowcharts (`flowchart`/`graph`) from `.mmd`, `.mermaid` and Markdown files to
editable Visio `.vsdx` drawings.

## Syntax

The parser follows Mermaid 11.14's flowchart grammar and bookkeeping: every node shape, edge
operator and label form, `&`, chains, `classDef`/`class`/`:::`/`style`/`linkStyle`, subgraph
headers and membership, front matter and directives. Input Mermaid rejects is rejected with a
line number; `click`, `accTitle`, `accDescr`, a front matter title and shapes Visio cannot draw
are reported as warnings.

`tests/mermaid_oracle/` holds diagrams with the result Mermaid itself produces for each. After
upgrading Mermaid in `front/`, regenerate them with
`node examples/plugins/mermaid-visio/tests/mermaid_oracle/dump.mjs` and rerun the plugin tests.

## What the drawing contains

- Each edge is a Visio dynamic connector glued to the shapes at both ends, with its label as the
  connector's own text, so moving a shape in Visio keeps its connections.
- Each subgraph is a Visio group holding its frame, its member nodes and its nested subgraphs.
  Links to a subgraph are glued to the group.
- Every Mermaid node shape has its own outline that scales when resized. Arrowheads map to Visio's
  filled triangle (`-->`), filled dot (`--o`) and crossed slash (`--x`; Visio has no ✕ head).
  Invisible links (`~~~`) affect layout only.
- `fill`, `stroke`, `color`, `stroke-width`, `stroke-dasharray`, `font-weight` and `font-size`
  from `style`, `classDef`/`class`/`:::` and `linkStyle` are exported. Other properties and
  values that cannot be read are listed as warnings instead of being dropped silently.

## Layout

Graphviz `dot` lays the diagram out with orthogonal routes. A subgraph's own `direction` applies
when none of its nodes link outside it, as in Mermaid; such a subgraph is laid out separately and
placed as one block. Edge labels are placed beside their own line, clear of other lines and nodes.

Without Graphviz, the plugin falls back to a simple layered layout when
`allowSimpleLayoutFallback` is on. It reports that it was used and ignores subgraph directions.
A link whose straight line would cross another node or an unrelated subgraph is drawn as a
right-angle detour around them.

## Markdown

Diagrams are found with CommonMark rules (markdown-it-py), the same way the app's Markdown
preview reads the file. A fenced block is exported when the preview draws it as a diagram: its
info string's first word starts with `mermaid`. Each diagram is titled by the nearest preceding
heading, and batch exports give every file a unique name, compared case-insensitively.

## Optional Graphviz Runtime

With `bundledGraphvizEnabled` enabled (the default), the plugin uses
`vendor/graphviz/win-x64/bin/dot.exe` when that file exists. Otherwise it uses
the configured `dotPath`, which defaults to `dot` on PATH.
Graphviz binaries are not committed to this repository. If installed through the plugin action,
the runtime is stored in the user plugin directory and can be removed by deleting `vendor/graphviz`.

The host installer records the runtime's Eclipse Public License 2.0 notice in
`vendor/graphviz/win-x64/MERMAID_VISIO_GRAPHVIZ_NOTICE.txt`:
https://graphviz.org/license/
