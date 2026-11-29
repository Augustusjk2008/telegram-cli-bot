from __future__ import annotations

import copy
import json
import subprocess
from dataclasses import dataclass, replace
from typing import Any

from .graphviz_runtime import resolve_dot_path
from .models import FlowNode, FlowchartIR, LayoutEdge, LayoutGroup, LayoutNode, LayoutResult, PluginConfig
from .structure import child_groups, descendant_groups, descendant_nodes, ungrouped_nodes

POINTS_PER_INCH = 72.0
RANKDIR = {"TD": "TB", "TB": "TB", "BT": "BT", "LR": "LR", "RL": "RL"}
# Graphviz shapes are only used to size nodes; the VSDX writer draws the outlines.
GV_SHAPES = {
    "process": "box",
    "rounded": "box",
    "stadium": "box",
    "subroutine": "box",
    "database": "cylinder",
    "circle": "circle",
    "double_circle": "doublecircle",
    "asymmetric": "box",
    "decision": "diamond",
    "hexagon": "hexagon",
    "lean_right": "parallelogram",
    "lean_left": "parallelogram",
    "trapezoid": "trapezium",
    "trapezoid_alt": "invtrapezium",
}
GV_ARROWS = {"none": "none", "arrow": "normal", "circle": "dot", "cross": "tee"}
EMPTY_GROUP_SIZE = (1.0, 0.4)


class LayoutTimeout(RuntimeError):
    pass


class LayoutMismatch(RuntimeError):
    """Graphviz output that cannot be bound to the diagram without guessing."""


@dataclass(frozen=True)
class _DotPlan:
    clusters: dict[str, str]  # subgraph ID -> cluster name
    empty: dict[str, str]  # empty subgraph ID -> placeholder node giving it a size
    anchors: dict[str, str]  # subgraph ID -> DOT node that a link to the subgraph is routed to


def _plan(ir: FlowchartIR) -> _DotPlan:
    clusters = {group_id: f"cluster_{index}" for index, group_id in enumerate(ir.groups, start=1)}
    empty: dict[str, str] = {}
    anchors: dict[str, str] = {}
    for group_id in ir.groups:
        members = descendant_nodes(ir, group_id)
        if not members:
            empty[group_id] = _free_name(ir, f"__mv_empty_{len(empty) + 1}")
        anchors[group_id] = members[0] if members else empty[group_id]
    return _DotPlan(clusters=clusters, empty=empty, anchors=anchors)


def _free_name(ir: FlowchartIR, name: str) -> str:
    while name in ir.nodes or name in ir.groups:
        name += "_"
    return name


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def cluster_names(ir: FlowchartIR) -> dict[str, str]:
    return _plan(ir).clusters


def build_dot(ir: FlowchartIR, fixed_sizes: dict[str, tuple[float, float]] | None = None) -> str:
    fixed_sizes = fixed_sizes or {}
    plan = _plan(ir)
    children = child_groups(ir)
    lines = [
        "digraph G {",
        f'  graph [rankdir={RANKDIR.get(ir.direction, "TB")}, splines=ortho, nodesep=0.6, ranksep=0.8, '
        'compound=true, fontname="Microsoft YaHei", fontsize=12];',
        '  node [fontname="Microsoft YaHei", fontsize=12, margin="0.12,0.08"];',
    ]

    def emit_node(node_id: str, indent: str) -> None:
        if node_id in fixed_sizes:
            width, height = fixed_sizes[node_id]
            lines.append(f'{indent}{_quote(node_id)} [label="", shape=box, fixedsize=true, width={width:.4f}, height={height:.4f}];')
            return
        node = ir.nodes[node_id]
        style = ", style=rounded" if node.kind in {"rounded", "stadium"} else ""
        shape = GV_SHAPES.get(node.kind, "box")
        lines.append(f"{indent}{_quote(node.id)} [label={_quote(node.label)}, shape={shape}{style}, width=1.2, height=0.5];")

    def emit_group(group_id: str, indent: str) -> None:
        lines.append(f"{indent}subgraph {plan.clusters[group_id]} {{")
        lines.append(f"{indent}  label={_quote(ir.groups[group_id].label)};")
        for child_id in children.get(group_id, []):
            emit_group(child_id, indent + "  ")
        for node_id in ir.groups[group_id].node_ids:
            emit_node(node_id, indent + "  ")
        if group_id in plan.empty:
            width, height = EMPTY_GROUP_SIZE
            lines.append(f'{indent}  {_quote(plan.empty[group_id])} [label="", shape=box, width={width}, height={height}];')
        lines.append(f"{indent}}}")

    for group_id in children.get("", []):
        emit_group(group_id, "  ")
    for node_id in ungrouped_nodes(ir):
        emit_node(node_id, "  ")
    for edge in ir.edges:
        # The id is how the layout is bound back to this edge; Graphviz does not
        # print edges in declaration order.
        attrs = [f"id={_quote(edge.id)}"]
        if edge.label:
            attrs.append(f"label={_quote(edge.label)}")
        if edge.kind == "invisible":
            attrs.append("style=invis")
        elif edge.kind == "dotted":
            attrs.append("style=dashed")
        elif edge.kind == "thick":
            attrs.append("penwidth=2")
        if edge.length > 1:
            attrs.append(f"minlen={edge.length}")
        attrs.append(f"arrowhead={GV_ARROWS.get(edge.arrow_end, 'normal')}")
        if edge.arrow_start != "none":
            attrs.append(f"dir=both, arrowtail={GV_ARROWS.get(edge.arrow_start, 'normal')}")
        if edge.source in ir.groups:
            attrs.append(f"ltail={plan.clusters[edge.source]}")
        if edge.target in ir.groups:
            attrs.append(f"lhead={plan.clusters[edge.target]}")
        source = plan.anchors.get(edge.source, edge.source)
        target = plan.anchors.get(edge.target, edge.target)
        lines.append(f"  {_quote(source)} -> {_quote(target)} [{', '.join(attrs)}];")
    lines.append("}")
    return "\n".join(lines) + "\n"


def run_graphviz_layout(ir: FlowchartIR, config: PluginConfig) -> LayoutResult:
    # Mermaid applies a subgraph's own `direction` only when none of its nodes link
    # outside it. Graphviz has no per-cluster rankdir, so such a subgraph is laid
    # out on its own and placed into the outer layout as one fixed-size block.
    blocks = _direction_blocks(ir)
    inner = {group_id: run_graphviz_layout(_block_ir(ir, group_id), config) for group_id in blocks}
    outer, placeholders = _replace_blocks(ir, blocks)
    sizes = {placeholders[group_id]: (layout.width, layout.height) for group_id, layout in inner.items()}
    layout = parse_json_layout(_run_dot(build_dot(outer, sizes), config), outer)
    return _merge_blocks(layout, inner, placeholders, ir)


def _run_dot(dot: str, config: PluginConfig) -> str:
    dot_path = resolve_dot_path(config)
    try:
        completed = subprocess.run(
            [dot_path, "-Tjson0"],
            input=dot,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=config.graphviz_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LayoutTimeout(f"Graphviz 超时: {config.graphviz_timeout_seconds}s") from exc
    except OSError as exc:
        raise RuntimeError(f"Graphviz 不可用: {dot_path}") from exc
    if completed.returncode != 0:
        raise RuntimeError(f"Graphviz 失败: {completed.stderr.strip()}")
    return completed.stdout


def _direction_blocks(ir: FlowchartIR) -> list[str]:
    """Outermost subgraphs whose own direction applies and differs from the diagram's."""
    blocks: list[str] = []
    effective = RANKDIR.get(ir.direction, "TB")
    for group_id, group in ir.groups.items():
        if not group.direction or RANKDIR.get(group.direction, "TB") == effective:
            continue
        if not _is_isolated(ir, group_id) or any(ancestor in blocks for ancestor in _ancestors(ir, group_id)):
            continue
        blocks.append(group_id)
    return blocks


def _ancestors(ir: FlowchartIR, group_id: str) -> list[str]:
    result = []
    parent = ir.groups[group_id].parent_id
    while parent in ir.groups and parent not in result:
        result.append(parent)
        parent = ir.groups[parent].parent_id
    return result


def _inside(ir: FlowchartIR, group_id: str) -> set[str]:
    return set(descendant_nodes(ir, group_id)) | set(descendant_groups(ir, group_id))


def _is_isolated(ir: FlowchartIR, group_id: str) -> bool:
    # Mermaid's `externalConnections`: an edge with exactly one end inside. A link
    # to the subgraph itself does not count, since the subgraph is not its own descendant.
    inside = _inside(ir, group_id)
    return all((edge.source in inside) == (edge.target in inside) for edge in ir.edges)


def _block_ir(ir: FlowchartIR, group_id: str) -> FlowchartIR:
    inside = _inside(ir, group_id)
    keep_groups = [group_id, *descendant_groups(ir, group_id)]
    groups = {gid: copy.deepcopy(ir.groups[gid]) for gid in keep_groups}
    groups[group_id].parent_id = ""
    return FlowchartIR(
        direction=ir.groups[group_id].direction,
        nodes={node_id: ir.nodes[node_id] for node_id in descendant_nodes(ir, group_id)},
        edges=[edge for edge in ir.edges if edge.source in inside],
        groups=groups,
    )


def _replace_blocks(ir: FlowchartIR, blocks: list[str]) -> tuple[FlowchartIR, dict[str, str]]:
    outer = copy.deepcopy(ir)
    placeholders: dict[str, str] = {}
    for group_id in blocks:
        inside = _inside(outer, group_id)
        parent_id = outer.groups[group_id].parent_id
        for node_id in descendant_nodes(outer, group_id):
            outer.nodes.pop(node_id, None)
        for gid in [group_id, *descendant_groups(outer, group_id)]:
            outer.groups.pop(gid, None)
        name = _free_name(outer, f"__mv_block_{len(placeholders) + 1}")
        placeholders[group_id] = name
        # Links to the subgraph itself are routed to its block.
        outer.edges = [
            replace(
                edge,
                source=name if edge.source == group_id else edge.source,
                target=name if edge.target == group_id else edge.target,
            )
            for edge in outer.edges
            if edge.source not in inside
        ]
        outer.nodes[name] = FlowNode(id=name, label="", group_id=parent_id if parent_id in outer.groups else "")
        if parent_id in outer.groups:
            outer.groups[parent_id].node_ids.append(name)
    return outer, placeholders


def _merge_blocks(
    layout: LayoutResult, inner: dict[str, LayoutResult], placeholders: dict[str, str], ir: FlowchartIR
) -> LayoutResult:
    if not inner:
        return layout
    nodes = dict(layout.nodes)
    original = {edge.id: edge for edge in ir.edges}
    edges = {
        edge_id: replace(edge, source=original[edge_id].source, target=original[edge_id].target)
        for edge_id, edge in layout.edges.items()
    }
    groups = dict(layout.groups)
    warnings = list(layout.warnings)
    for group_id, block in inner.items():
        anchor = nodes.pop(placeholders[group_id])
        dx, dy = anchor.x - block.width / 2, anchor.y - block.height / 2
        for node in block.nodes.values():
            nodes[node.id] = replace(node, x=node.x + dx, y=node.y + dy)
        for edge in block.edges.values():
            edges[edge.id] = replace(edge, points=[(x + dx, y + dy) for x, y in edge.points])
        for group in block.groups.values():
            groups[group.id] = replace(
                group, min_x=group.min_x + dx, min_y=group.min_y + dy, max_x=group.max_x + dx, max_y=group.max_y + dy
            )
        warnings.extend(block.warnings)
    return replace(layout, nodes=nodes, edges=edges, groups=groups, warnings=warnings)


def parse_json_layout(text: str, ir: FlowchartIR) -> LayoutResult:
    """Read `dot -Tjson0` output and bind it to `ir` by node name, cluster name and edge id.

    Any edge or node that cannot be matched exactly raises LayoutMismatch instead of
    producing a drawing whose labels or styles sit on the wrong route.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LayoutMismatch(f"Graphviz 输出无法解析: {exc}") from exc
    if not isinstance(data, dict):
        raise LayoutMismatch("Graphviz 输出无法解析")
    min_x, min_y, max_x, max_y = _numbers(data.get("bb"), 4, "bb")

    def point(x: float, y: float) -> tuple[float, float]:
        return (x - min_x) / POINTS_PER_INCH, (y - min_y) / POINTS_PER_INCH

    plan = _plan(ir)
    group_by_cluster = {name: group_id for group_id, name in plan.clusters.items()}
    node_names: dict[int, str] = {}
    nodes: dict[str, LayoutNode] = {}
    groups: dict[str, LayoutGroup] = {}
    for item in data.get("objects") or []:
        name = str(item.get("name") or "")
        if "bb" in item:
            group_id = group_by_cluster.get(name)
            if group_id is not None:
                x0, y0, x1, y1 = _numbers(item["bb"], 4, f"{name}.bb")
                (gx0, gy0), (gx1, gy1) = point(x0, y0), point(x1, y1)
                groups[group_id] = LayoutGroup(id=group_id, min_x=gx0, min_y=gy0, max_x=gx1, max_y=gy1)
            continue
        if "pos" not in item:
            continue
        x, y = point(*_numbers(item["pos"], 2, f"{name}.pos"))
        node_names[int(item["_gvid"])] = name
        nodes[name] = LayoutNode(
            id=name,
            x=x,
            y=y,
            width=float(item.get("width") or 0),
            height=float(item.get("height") or 0),
        )

    missing_nodes = [node_id for node_id in ir.nodes if node_id not in nodes]
    missing_nodes += [group_id for group_id in ir.groups if group_id not in groups]
    if missing_nodes:
        raise LayoutMismatch(f"Graphviz 布局缺少节点或 subgraph: {', '.join(missing_nodes)}")

    expected = {edge.id: edge for edge in ir.edges}
    edges: dict[str, LayoutEdge] = {}
    for item in data.get("edges") or []:
        edge_id = str(item.get("id") or "")
        flow_edge = expected.get(edge_id)
        if flow_edge is None or edge_id in edges:
            raise LayoutMismatch(f"Graphviz 返回了无法对应的连线: {edge_id or '(无 id)'}")
        source = node_names.get(int(item.get("tail", -1)))
        target = node_names.get(int(item.get("head", -1)))
        wanted = (plan.anchors.get(flow_edge.source, flow_edge.source), plan.anchors.get(flow_edge.target, flow_edge.target))
        if (source, target) != wanted:
            raise LayoutMismatch(
                f"Graphviz 连线 {edge_id} 端点不一致: {source} -> {target}，应为 {wanted[0]} -> {wanted[1]}"
            )
        # `lp` is not read: label_placement explains why labels are placed from routes.
        # Links to a subgraph end at its anchor node (the orthogonal router ignores
        # lhead/ltail); the writer cuts every route at the outline it draws.
        points = [point(x, y) for x, y in _spline_points(str(item.get("pos") or ""), edge_id)]
        edges[edge_id] = LayoutEdge(id=edge_id, source=flow_edge.source, target=flow_edge.target, points=points)

    missing_edges = [edge.id for edge in ir.edges if edge.id not in edges]
    if missing_edges:
        raise LayoutMismatch(f"Graphviz 布局缺少连线: {', '.join(missing_edges)}")
    return LayoutResult(
        width=(max_x - min_x) / POINTS_PER_INCH,
        height=(max_y - min_y) / POINTS_PER_INCH,
        nodes=nodes,
        edges=edges,
        groups=groups,
    )


def _spline_points(pos: str, edge_id: str) -> list[tuple[float, float]]:
    """Return the route of a Graphviz `pos` spline, including arrow tips (`s,`/`e,`)."""
    start: tuple[float, float] | None = None
    end: tuple[float, float] | None = None
    controls: list[tuple[float, float]] = []
    for token in pos.split(";", 1)[0].split():
        if token.startswith(("s,", "e,")):
            tip = _numbers(token[2:], 2, f"{edge_id}.pos")
            if token[0] == "s":
                start = tip
            else:
                end = tip
        else:
            controls.append(_numbers(token, 2, f"{edge_id}.pos"))
    if not controls:
        raise LayoutMismatch(f"Graphviz 连线 {edge_id} 缺少路径")
    route = ([start] if start else []) + controls + ([end] if end else [])
    deduped = [route[0]]
    for item in route[1:]:
        if item != deduped[-1]:
            deduped.append(item)
    return deduped


def _numbers(value: Any, count: int, field_name: str) -> tuple[float, ...]:
    try:
        numbers = tuple(float(part) for part in str(value).split(","))
    except ValueError as exc:
        raise LayoutMismatch(f"Graphviz 坐标无效: {field_name}={value!r}") from exc
    if len(numbers) != count:
        raise LayoutMismatch(f"Graphviz 坐标无效: {field_name}={value!r}")
    return numbers
