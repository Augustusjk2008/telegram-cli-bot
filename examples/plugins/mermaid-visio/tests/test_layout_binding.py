from __future__ import annotations

import copy
import json
import math
import shutil
from pathlib import Path

import pytest

from mermaid_visio.dot_layout import LayoutMismatch, _direction_blocks, parse_json_layout, run_graphviz_layout
from mermaid_visio.flowchart_parser import parse_flowchart
from mermaid_visio.graphviz_runtime import vendor_dot_path
from mermaid_visio.label_placement import label_box, label_size, place_label, segment_crosses_box
from mermaid_visio.models import PluginConfig
from mermaid_visio.normalizer import normalize_ir
from mermaid_visio.simple_layout import simple_layout
from mermaid_visio.source_extractor import extract_diagrams
from mermaid_visio.vsdx_writer import edge_label_positions

SAMPLES_ROOT = Path(__file__).resolve().parents[3] / "mermaid-visio-samples"
ORACLE_CASES = Path(__file__).resolve().parent / "mermaid_oracle" / "cases"
FALLBACK_SOURCES = sorted(
    [path for path in SAMPLES_ROOT.iterdir() if path.suffix in {".md", ".mmd", ".mermaid"} and path.name != "README.md"]
    + [path for path in ORACLE_CASES.glob("*.mmd") if not path.name.startswith("error_")]
)
APPROVAL = "\n".join(
    [
        "flowchart TD",
        "subgraph Flow[审批流]",
        "Approve[人工审批] -->|通过| Publish[发布]",
        "end",
        "Approve -->|驳回| Draft[创建草稿]",
    ]
)
# Shaped like `dot -Tjson0` output. Graphviz does not print edges in declaration
# order: here the second Mermaid edge (e2) comes first.
APPROVAL_JSON = {
    "bb": "0,0,216,288",
    "objects": [
        {"_gvid": 0, "name": "cluster_1", "bb": "8,108,144,280", "label": "审批流", "nodes": [1, 2]},
        {"_gvid": 1, "name": "Approve", "pos": "72,252", "width": "1.2", "height": "0.5"},
        {"_gvid": 2, "name": "Publish", "pos": "72,144", "width": "1.2", "height": "0.5"},
        {"_gvid": 3, "name": "Draft", "pos": "180,36", "width": "1.2", "height": "0.5"},
    ],
    "edges": [
        {"_gvid": 0, "tail": 1, "head": 3, "id": "e2", "label": "驳回", "lp": "60,180",
         "pos": "e,180,54 115,252 180,252 180,252 180,64"},
        {"_gvid": 1, "tail": 1, "head": 2, "id": "e1", "label": "通过", "lp": "200,150",
         "pos": "e,72,162 72,234 72,234 72,172 72,172"},
    ],
}


SUBGRAPH_DIRECTIONS = "\n".join(
    [
        "flowchart TB",
        "Start[开始] --> APP",
        "subgraph APP[任务应用层]",
        "direction LR",
        "SEEK[导引头] --> FC[飞控] --> NAV[导航]",
        "end",
        "subgraph SVC[服务层]",
        "direction LR",
        "Log[日志] --> Store[存储]",
        "end",
        "APP --> Done[完成]",
        "Log --> Done",
    ]
)


def _approval_ir():
    return normalize_ir(parse_flowchart(APPROVAL), PluginConfig())


def _inches(x: float, y: float) -> tuple[float, float]:
    return x / 72, y / 72


def test_graphviz_routes_bind_to_mermaid_edges_by_id_not_output_order() -> None:
    layout = parse_json_layout(json.dumps(APPROVAL_JSON), _approval_ir())

    approved, rejected = layout.edges["e1"], layout.edges["e2"]
    assert (approved.source, approved.target) == ("Approve", "Publish")
    assert approved.points[0] == _inches(72, 234)
    assert approved.points[-1] == _inches(72, 162), "route must end at the arrow tip"
    assert (rejected.source, rejected.target) == ("Approve", "Draft")
    assert rejected.points[-1] == _inches(180, 54)
    frame = layout.groups["Flow"]
    assert (frame.min_x, frame.min_y, frame.max_x, frame.max_y) == (*_inches(8, 108), *_inches(144, 280))


def _drop_id(data: dict) -> None:
    del data["edges"][0]["id"]


def _swap_head(data: dict) -> None:
    data["edges"][1]["head"] = 3


def _drop_edge(data: dict) -> None:
    del data["edges"][0]


def _drop_node(data: dict) -> None:
    del data["objects"][3]


@pytest.mark.parametrize("corrupt", [_drop_id, _swap_head, _drop_edge, _drop_node])
def test_graphviz_output_that_cannot_be_bound_exactly_is_rejected(corrupt) -> None:
    data = copy.deepcopy(APPROVAL_JSON)
    corrupt(data)

    with pytest.raises(LayoutMismatch):
        parse_json_layout(json.dumps(data), _approval_ir())


def test_labels_on_close_parallel_lines_are_placed_on_the_outer_sides() -> None:
    down = [(1.0, 2.0), (1.0, 0.0)]
    up = [(1.17, 0.0), (1.17, 2.0)]
    routes = [down, up]
    occupied: list = []
    centers = {}
    for name, route in (("需要", down), ("驳回", up)):
        size = label_size(name)
        centers[name] = place_label(route, size, routes, occupied)
        occupied.append(label_box(centers[name], size))

    assert centers["需要"][0] < 1.0 < 1.17 < centers["驳回"][0]
    for box in occupied:
        assert not (box[0] < 1.0 < box[2] or box[0] < 1.17 < box[2]), "a label must not cover any line"


@pytest.mark.parametrize("path", FALLBACK_SOURCES, ids=lambda path: path.name)
def test_simple_layout_keeps_links_and_labels_off_other_nodes(path: Path) -> None:
    for source in extract_diagrams(path.name, path.read_text(encoding="utf-8")):
        ir = normalize_ir(parse_flowchart(source.code), PluginConfig())
        layout = simple_layout(ir)
        boxes = {
            node_id: label_box((node.x, node.y), (node.width - 0.02, node.height - 0.02))
            for node_id, node in layout.nodes.items()
        }
        for edge in ir.edges:
            route = layout.edges[edge.id].points
            for node_id, box in boxes.items():
                if edge.kind != "invisible" and node_id not in (edge.source, edge.target):
                    crossed = any(segment_crosses_box(box, a, b) for a, b in zip(route, route[1:]))
                    assert not crossed, f"{source.title}: {edge.id} runs through {node_id}"
        for edge_id, (center, size) in edge_label_positions(ir, layout).items():
            x0, y0, x1, y1 = label_box(center, size)
            for node_id, (bx0, by0, bx1, by1) in boxes.items():
                covered = x0 < bx1 and bx0 < x1 and y0 < by1 and by0 < y1
                assert not covered, f"{source.title}: label of {edge_id} covers {node_id}"


def _available_dot() -> str | None:
    vendor = vendor_dot_path()
    return str(vendor) if vendor.is_file() else shutil.which("dot")


def _segment_distance(point, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = point, a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _route_distance(point, route) -> float:
    return min(_segment_distance(point, a, b) for a, b in zip(route, route[1:]))


@pytest.mark.skipif(_available_dot() is None, reason="Graphviz dot is not installed")
def test_real_graphviz_layout_keeps_labels_and_frames_with_their_own_elements() -> None:
    config = PluginConfig(layout_engine="graphviz", dot_path=_available_dot() or "dot")
    sources = [
        *extract_diagrams("markdown-multiple.md", (SAMPLES_ROOT / "markdown-multiple.md").read_text(encoding="utf-8")),
        *extract_diagrams("subgraph-styled.mermaid", (SAMPLES_ROOT / "subgraph-styled.mermaid").read_text(encoding="utf-8")),
    ]
    for source in sources:
        ir = normalize_ir(parse_flowchart(source.code), config)
        layout = run_graphviz_layout(ir, config)

        for edge_id, (center, _size) in edge_label_positions(ir, layout).items():
            nearest = min(layout.edges.values(), key=lambda other: _route_distance(center, other.points))
            assert nearest.id == edge_id, f"{source.title}: label of {edge_id} is nearest to {nearest.id}"
        for group in ir.groups.values():
            frame = layout.groups[group.id]
            inside = {
                node_id
                for node_id, node in layout.nodes.items()
                if frame.min_x <= node.x <= frame.max_x and frame.min_y <= node.y <= frame.max_y
            }
            assert inside == set(group.node_ids), f"{source.title}: frame {group.id} holds {sorted(inside)}"


def test_subgraph_direction_applies_only_without_outside_links() -> None:
    ir = normalize_ir(parse_flowchart(SUBGRAPH_DIRECTIONS), PluginConfig())

    # As in Mermaid: links to the subgraph itself do not count, Log --> Done does.
    assert _direction_blocks(ir) == ["APP"]


@pytest.mark.skipif(_available_dot() is None, reason="Graphviz dot is not installed")
def test_real_graphviz_lays_out_a_subgraph_in_its_own_direction() -> None:
    config = PluginConfig(layout_engine="graphviz", dot_path=_available_dot() or "dot")
    ir = normalize_ir(parse_flowchart(SUBGRAPH_DIRECTIONS), config)
    layout = run_graphviz_layout(ir, config)

    seek, fc, nav = (layout.nodes[node_id] for node_id in ("SEEK", "FC", "NAV"))
    assert seek.y == pytest.approx(fc.y) == pytest.approx(nav.y) and seek.x < fc.x < nav.x
    log, store = layout.nodes["Log"], layout.nodes["Store"]
    assert log.x == pytest.approx(store.x) and log.y > store.y, "a subgraph linked outside keeps the diagram direction"
    frame = layout.groups["APP"]
    assert all(frame.min_x < node.x < frame.max_x and frame.min_y < node.y < frame.max_y for node in (seek, fc, nav))
    assert (layout.edges["e1"].source, layout.edges["e1"].target) == ("Start", "APP")
