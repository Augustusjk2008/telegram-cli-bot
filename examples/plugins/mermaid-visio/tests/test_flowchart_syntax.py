"""Flowchart parser against Mermaid 11.14 itself.

tests/mermaid_oracle/expected/*.json are produced from tests/mermaid_oracle/cases/*.mmd by
Mermaid's own parser (`node examples/plugins/mermaid-visio/tests/mermaid_oracle/dump.mjs`),
so these tests need no Node at run time. Regenerate them after adding a case or upgrading Mermaid.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mermaid_visio.flowchart_parser import FlowchartParseError, parse_flowchart
from mermaid_visio.models import FlowchartIR

ORACLE = Path(__file__).resolve().parent / "mermaid_oracle"
CASES = sorted(path.stem for path in (ORACLE / "cases").glob("*.mmd"))

# Mermaid's rendered shape name (getData().nodes[].shape) -> IR kind; mirrors mermaid's shapesDefs.
MERMAID_SHAPE_KINDS = {
    "process": "squareRect rect proc process rectangle",
    "rounded": "roundedRect rounded event",
    "stadium": "stadium terminal pill",
    "subroutine": "subroutine fr-rect subprocess subproc framed-rectangle",
    "database": "cylinder cyl db database",
    "circle": "circle circ",
    "double_circle": "doublecircle dbl-circ double-circle",
    "decision": "diamond diam decision question",
    "hexagon": "hexagon hex prepare",
    "lean_right": "lean_right lean-r lean-right in-out",
    "lean_left": "lean_left lean-l lean-left out-in",
    "trapezoid": "trapezoid trap-b priority trapezoid-bottom",
    "trapezoid_alt": "inv_trapezoid trap-t manual trapezoid-top inv-trapezoid",
    "asymmetric": "odd rect_left_inv_arrow",
}
SHAPE_TO_KIND = {name: kind for kind, names in MERMAID_SHAPE_KINDS.items() for name in names.split()}
STROKE_TO_KIND = {"normal": "solid", "dotted": "dotted", "thick": "thick", "invisible": "invisible", "INVALID": "solid"}
ARROW_TO_KIND = {"none": "none", "arrow_point": "arrow", "arrow_circle": "circle", "arrow_cross": "cross"}


def _expected(case: str) -> dict:
    return json.loads((ORACLE / "expected" / f"{case}.json").read_text(encoding="utf-8"))


def _parse(case: str) -> FlowchartIR:
    return parse_flowchart((ORACLE / "cases" / f"{case}.mmd").read_text(encoding="utf-8"))


def _direction(value: str) -> str:
    return "TB" if value == "TD" else value


@pytest.mark.parametrize("case", [case for case in CASES if "error" not in _expected(case)])
def test_parser_matches_mermaid(case: str) -> None:
    expected = _expected(case)
    ir = _parse(case)
    group_ids = {group["id"] for group in expected["subgraphs"]}

    assert _direction(ir.direction) == expected["direction"]
    assert [
        (node.id, node.label, node.kind, node.style)
        for node in ir.nodes.values()
    ] == [
        (
            node["id"],
            node["label"],
            # A vertex named like a subgraph is that subgraph; the normalizer handles it.
            ir.nodes[node["id"]].kind if node["id"] in group_ids else SHAPE_TO_KIND.get(node["shape"], "process"),
            node["style"],
        )
        for node in expected["nodes"]
    ]
    assert [
        (edge.id, edge.source, edge.target, edge.label, edge.kind, edge.arrow_start, edge.arrow_end, edge.length, edge.style)
        for edge in ir.edges
    ] == [
        (
            f"e{index}",
            edge["start"],
            edge["end"],
            edge["label"],
            STROKE_TO_KIND[edge["stroke"]],
            ARROW_TO_KIND[edge["arrow_start"]],
            ARROW_TO_KIND[edge["arrow_end"]],
            edge.get("length", 1),  # Mermaid leaves it unset for mismatched link ends
            edge["style"],
        )
        for index, edge in enumerate(expected["edges"], start=1)
    ]
    vertex_ids = {node["id"] for node in expected["nodes"]}
    assert [
        (group.id, group.label, sorted(group.node_ids), group.parent_id, group.direction, group.style)
        for group in ir.groups.values()
    ] == [
        (
            group["id"],
            group["title"],
            # Mermaid also lists nested subgraph IDs here; the IR expresses those with parent_id.
            sorted(node for node in group["nodes"] if node in vertex_ids),
            group["parent"],
            group["dir"],
            group["style"],
        )
        for group in expected["subgraphs"]
    ]
    owners = {node: group["id"] for group in expected["subgraphs"] for node in group["nodes"]}
    assert {node.id: node.group_id for node in ir.nodes.values()} == {
        node["id"]: owners.get(node["id"], "") for node in expected["nodes"]
    }


@pytest.mark.parametrize("case", [case for case in CASES if "error" in _expected(case)])
def test_parser_rejects_what_mermaid_rejects(case: str) -> None:
    with pytest.raises(FlowchartParseError):
        _parse(case)


def _error(code: str) -> FlowchartParseError:
    with pytest.raises(FlowchartParseError) as caught:
        parse_flowchart(code)
    return caught.value


def test_unknown_statement_reports_its_line_counted_from_the_original_source() -> None:
    error = _error("---\ntitle: T\n---\n%%{init: {}}%%\nflowchart TD\n%% note\nA --> B\nB C\n")

    assert error.line == 8
    assert "C" in error.message


@pytest.mark.parametrize(
    ("code", "line", "fragment"),
    [
        ("flowchart TD\nA[call (x)] --> B\n", 2, "双引号"),
        ("flowchart TD\nA --> B\nlinkStyle 4 stroke:red\n", 3, "linkStyle"),
        ("flowchart TD\nA@{ shape: banana }\n", 2, "banana"),
        ("flowchart lr\nA --> B\n", 1, "方向"),
        ("flowchart TD\nA(-x-)\n", 2, "椭圆"),
        ("flowchart TD\nA[\nopen\n", 2, "闭合"),
        ('flowchart TD\nA["go direction LR"] --> B\n', 2, "direction LR"),
    ],
)
def test_errors_name_the_problem_and_its_line(code: str, line: int, fragment: str) -> None:
    error = _error(code)

    assert (error.line, fragment in error.message) == (line, True), error.message


def test_known_diagram_types_are_named_and_other_text_gets_the_generic_error() -> None:
    assert "sequenceDiagram" in _error("sequenceDiagram\nAlice->>Bob: Hi\n").message
    assert "第一条有效语句必须是 flowchart 或 graph" in _error("sequenceDiagram\n").message
    assert _error("hello world\n").message == "第一条有效语句必须是 flowchart 或 graph"


def test_direction_outside_a_subgraph_is_ignored_with_a_warning() -> None:
    ir = parse_flowchart("flowchart TD\ndirection LR\nA\n")

    assert ir.direction == "TD"
    assert any("direction" in warning for warning in ir.warnings)


def test_interactive_and_accessibility_statements_are_kept_out_with_warnings() -> None:
    ir = parse_flowchart(
        "---\ntitle: Pipeline\n---\nflowchart LR\naccTitle: T\naccDescr: D\n"
        'A --> B\nclick A "https://example.com" _blank\n'
    )

    assert [(edge.source, edge.target) for edge in ir.edges] == [("A", "B")]
    assert any("Pipeline" in warning for warning in ir.warnings)
    assert any("accTitle" in warning for warning in ir.warnings)
    assert any("accDescr" in warning for warning in ir.warnings)
    assert any("click" in warning for warning in ir.warnings)


def test_unsupported_shapes_and_mismatched_link_ends_warn_instead_of_dropping() -> None:
    ir = parse_flowchart("flowchart LR\nA@{ shape: cloud, label: Sky } x-- mixed --> B\n")

    assert (ir.nodes["A"].kind, ir.nodes["A"].label) == ("process", "Sky")
    assert (ir.edges[0].kind, ir.edges[0].arrow_end, ir.edges[0].label) == ("solid", "arrow", "mixed")
    assert any("cloud" in warning for warning in ir.warnings)
    assert any("A → B" in warning for warning in ir.warnings)


def test_bare_comment_marker_is_a_comment_and_crlf_is_accepted() -> None:
    # Mermaid 11.14 turns a lone `%%` line into a node named "%%"; the exporter treats it as a comment.
    ir = parse_flowchart("flowchart TD\r\n%%\r\nA --> B\r\n")

    assert list(ir.nodes) == ["A", "B"]


def test_repeated_subgraph_id_is_merged_into_one_group() -> None:
    ir = parse_flowchart("flowchart TD\nsubgraph S[First]\nA\nend\nsubgraph S[Second]\nB\nend\n")

    assert list(ir.groups) == ["S"]
    assert (ir.groups["S"].label, ir.groups["S"].node_ids) == ("First", ["A", "B"])
    assert any("S" in warning and "合并" in warning for warning in ir.warnings)
