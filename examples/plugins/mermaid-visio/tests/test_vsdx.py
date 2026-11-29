from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from mermaid_visio.flowchart_parser import parse_flowchart
from mermaid_visio.models import NODE_KINDS, FlowEdge, FlowNode, FlowchartIR, PluginConfig
from mermaid_visio.normalizer import normalize_ir
from mermaid_visio.simple_layout import simple_layout
from mermaid_visio.vsdx_writer import write_vsdx
from vsdx_assertions import NS, VsdxPackage, assert_vsdx_package


def _render_vsdx(tmp_path: Path, code: str, *, filename: str = "diagram.vsdx") -> VsdxPackage:
    output = tmp_path / filename
    ir = normalize_ir(parse_flowchart(code), PluginConfig(layout_engine="simple"))
    layout = simple_layout(ir)
    write_vsdx(ir, layout, output)
    return assert_vsdx_package(output, min_shapes=max(1, len(ir.nodes) + len(ir.edges)))


def _shape_text(shape: ET.Element) -> str:
    text = shape.find("v:Text", NS)
    return "".join(text.itertext()) if text is not None else ""


def _shape_by_text(package: VsdxPackage, text: str) -> ET.Element:
    for shape in package.shapes:
        if _shape_text(shape) == text:
            return shape
    raise AssertionError(f"shape text not found: {text}")


def _direct_cells(shape: ET.Element) -> dict[str, str]:
    return {
        cell.attrib["N"]: cell.attrib.get("V", "")
        for cell in shape.findall("v:Cell", NS)
        if "N" in cell.attrib
    }


def _all_cells(shape: ET.Element) -> dict[str, list[str]]:
    cells: dict[str, list[str]] = {}
    for cell in shape.findall(".//v:Cell", NS):
        if "N" in cell.attrib:
            cells.setdefault(cell.attrib["N"], []).append(cell.attrib.get("V", ""))
    return cells


def _edge_shapes(package: VsdxPackage) -> list[ET.Element]:
    return [
        shape
        for shape in package.shapes
        if "BeginArrow" in _direct_cells(shape)
    ]


def test_node_and_edge_labels_preserve_unicode_and_xml_characters(tmp_path: Path) -> None:
    special = "中文 & < > \" '"
    quoted = special.replace('"', "#quot;")
    package = _render_vsdx(
        tmp_path,
        # Quotes inside a label must be written as #quot; in Mermaid.
        f'flowchart TD\nA["{quoted}"] -->|"边 {quoted}"| B["结束 {quoted}"]\n',
    )

    texts = {_shape_text(shape) for shape in package.shapes}
    assert special in texts
    assert f"边 {special}" in texts
    assert f"结束 {special}" in texts


def test_style_colors_are_normalized_and_invalid_text_color_falls_back(tmp_path: Path) -> None:
    package = _render_vsdx(
        tmp_path,
        "flowchart TD\nA[Styled] --> B[Plain]\nstyle A fill:#abc,stroke:#123456,color:not-a-color\n",
    )

    styled = _shape_by_text(package, "Styled")
    direct = _direct_cells(styled)
    all_cells = _all_cells(styled)
    assert direct["FillForegnd"] == "#aabbcc"
    assert direct["LineColor"] == "#123456"
    assert "#111827" in all_cells["Color"]


def test_edge_variants_write_line_pattern_weight_and_arrow_cells(tmp_path: Path) -> None:
    package = _render_vsdx(
        tmp_path,
        "flowchart TD\nA[One] -.-> B[Two]\nB ==> C[Three]\nC --- D[Four]\n",
    )

    edge_cells = [_direct_cells(shape) for shape in _edge_shapes(package)]
    assert any(cells.get("LinePattern") == "2" and cells.get("EndArrow") == "4" for cells in edge_cells)
    assert any(cells.get("LineWeight") == "0.025" and cells.get("EndArrow") == "4" for cells in edge_cells)
    assert any(cells.get("EndArrow") == "0" for cells in edge_cells)


def test_supported_node_geometries_render_without_breaking_package(tmp_path: Path) -> None:
    package = _render_vsdx(
        tmp_path,
        "\n".join(
            [
                "flowchart LR",
                "A{Decision} --> B((Circle))",
                "B --> C[(Database)]",
                "C --> D(Terminator)",
            ]
        ),
    )

    for label in ("Decision", "Circle", "Database", "Terminator"):
        shape = _shape_by_text(package, label)
        assert shape.find("v:Section[@N='Geometry']", NS) is not None


def test_subgraph_writes_group_boundary_with_reasonable_dimensions(tmp_path: Path) -> None:
    package = _render_vsdx(
        tmp_path,
        "\n".join(
            [
                "flowchart TD",
                "subgraph Outer[Outer Group]",
                "A[Alpha] --> B[Beta]",
                "end",
            ]
        ),
    )

    group_shape = _shape_by_text(package, "Outer Group")
    cells = _direct_cells(group_shape)
    assert float(cells["Width"]) > 1.5
    assert float(cells["Height"]) > 0.8


def _render_ir(tmp_path: Path, ir: FlowchartIR) -> tuple[VsdxPackage, list[str]]:
    output = tmp_path / "diagram.vsdx"
    warnings = write_vsdx(ir, simple_layout(ir), output)
    return assert_vsdx_package(output), warnings


def _page_boxes(package: VsdxPackage) -> dict[int, tuple[float, float, float, float]]:
    """Page-coordinate bounds of every 2-D shape, following group transforms."""
    boxes: dict[int, tuple[float, float, float, float]] = {}

    def visit(shapes: list[ET.Element], origin: tuple[float, float]) -> None:
        for shape in shapes:
            cells = _direct_cells(shape)
            if "BeginX" in cells:
                continue
            x = origin[0] + float(cells["PinX"]) - float(cells["LocPinX"])
            y = origin[1] + float(cells["PinY"]) - float(cells["LocPinY"])
            boxes[int(shape.attrib["ID"])] = (x, y, x + float(cells["Width"]), y + float(cells["Height"]))
            visit(shape.findall("v:Shapes/v:Shape", NS), (x, y))

    visit(package.xml_roots["visio/pages/page1.xml"].findall("v:Shapes/v:Shape", NS), (0.0, 0.0))
    return boxes


def _group_member_texts(group: ET.Element) -> set[str]:
    return {_shape_text(member) for member in group.findall("v:Shapes/v:Shape", NS)}


def test_edges_are_connectors_glued_to_the_shapes_they_join(tmp_path: Path) -> None:
    package = _render_vsdx(tmp_path, "flowchart TD\nA[Start] -->|Yes| B[End]\nB --> A\n")

    ids = {_shape_text(shape): int(shape.attrib["ID"]) for shape in package.shapes}
    assert sorted(package.connections.values()) == sorted([(ids["Start"], ids["End"]), (ids["End"], ids["Start"])])
    labelled = _shape_by_text(package, "Yes")
    assert "BeginX" in _direct_cells(labelled), "an edge label must be the connector's own text"
    assert package.connections[int(labelled.attrib["ID"])] == (ids["Start"], ids["End"])


def test_subgraphs_are_groups_holding_their_members(tmp_path: Path) -> None:
    package = _render_vsdx(
        tmp_path,
        "\n".join(
            [
                "flowchart TD",
                "subgraph Outer[Outer Group]",
                "A[Alpha]",
                "subgraph Inner[Inner Group]",
                "B[Beta]",
                "end",
                "end",
                "A --> B",
                "C[Gamma] --> Inner",
            ]
        ),
    )

    groups = [shape for shape in package.shapes if shape.attrib.get("Type") == "Group"]
    outer = next(group for group in groups if "Outer Group" in _group_member_texts(group))
    inner = next(group for group in groups if "Inner Group" in _group_member_texts(group))
    assert _group_member_texts(outer) == {"Outer Group", "Alpha", ""}, "outer holds its frame, Alpha and Inner"
    assert inner in outer.findall("v:Shapes/v:Shape", NS)
    assert _group_member_texts(inner) == {"Inner Group", "Beta"}
    boxes = _page_boxes(package)
    outer_frame = boxes[int(_shape_by_text(package, "Outer Group").attrib["ID"])]
    inner_frame = boxes[int(_shape_by_text(package, "Inner Group").attrib["ID"])]
    assert outer_frame[0] < inner_frame[0] and outer_frame[1] < inner_frame[1]
    assert inner_frame[2] < outer_frame[2] and inner_frame[3] < outer_frame[3]
    gamma = int(_shape_by_text(package, "Gamma").attrib["ID"])
    assert (gamma, int(inner.attrib["ID"])) in package.connections.values(), "a link to a subgraph glues to its group"


@pytest.mark.parametrize("kind", sorted(NODE_KINDS))
def test_every_node_kind_has_an_outline_scaled_to_its_box(tmp_path: Path, kind: str) -> None:
    ir = FlowchartIR(direction="TD", nodes={"A": FlowNode(id="A", label="Shape", kind=kind)})
    package, _warnings = _render_ir(tmp_path, ir)

    shape = _shape_by_text(package, "Shape")
    cells = _direct_cells(shape)
    width, height = float(cells["Width"]), float(cells["Height"])
    for row in shape.findall("v:Section[@N='Geometry']/v:Row", NS):
        values = {cell.attrib["N"]: cell for cell in row.findall("v:Cell", NS)}
        for name in ("X", "Y") if row.attrib["T"] != "Ellipse" else ("X", "Y", "A", "B", "C", "D"):
            assert values[name].attrib.get("F"), f"{kind}: {row.attrib['T']}.{name} must scale with the shape"
            limit = width if name in {"X", "A", "C"} else height
            assert -1e-6 <= float(values[name].attrib["V"]) <= limit + 1e-6, f"{kind}: {name} outside the box"
    if kind in {"circle", "double_circle"}:
        ellipse = shape.find("v:Section[@N='Geometry']/v:Row[@T='Ellipse']", NS)
        assert float(ellipse.find("v:Cell[@N='A']", NS).attrib["V"]) == pytest.approx(width)


def test_simple_layout_draws_self_loops_and_stops_edges_at_outlines(tmp_path: Path) -> None:
    ir = normalize_ir(parse_flowchart("flowchart TD\nA[Alpha] --> A\nA --> B{Beta}\n"), PluginConfig())
    layout = simple_layout(ir)

    alpha, beta = layout.nodes["A"], layout.nodes["B"]
    loop = layout.edges["e1"].points
    assert len(set(loop)) == 4 and max(x for x, _y in loop) > alpha.x + alpha.width / 2
    start, end = layout.edges["e2"].points
    assert start != (alpha.x, alpha.y) and end != (beta.x, beta.y)
    assert abs(end[0] - beta.x) / (beta.width / 2) + abs(end[1] - beta.y) / (beta.height / 2) == pytest.approx(1.0)


def test_styles_map_to_visio_cells_and_unusable_values_are_reported(tmp_path: Path) -> None:
    ir = FlowchartIR(
        direction="LR",
        nodes={
            "A": FlowNode(id="A", label="Styled", style={"fill": "rgb(255, 0, 0)", "stroke-width": "3px", "stroke-dasharray": "5 5"}),
            "B": FlowNode(id="B", label="Odd", style={"fill": "chartreuse-ish", "rx": "5"}),
        },
        edges=[
            FlowEdge(id="e1", source="A", target="B", style={"stroke": "#0f0"}),
            FlowEdge(id="e2", source="B", target="A", kind="invisible"),
        ],
    )
    package, warnings = _render_ir(tmp_path, ir)

    styled = _direct_cells(_shape_by_text(package, "Styled"))
    assert styled["FillForegnd"] == "#ff0000"
    assert float(styled["LineWeight"]) == pytest.approx(3 / 96)
    assert styled["LinePattern"] == "2"
    connectors = _edge_shapes(package)
    assert len(connectors) == 1, "an invisible link only affects layout"
    assert _direct_cells(connectors[0])["LineColor"] == "#00ff00"
    assert any("chartreuse-ish" in warning for warning in warnings)
    assert any("rx" in warning for warning in warnings)
