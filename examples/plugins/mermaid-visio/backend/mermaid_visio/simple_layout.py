from __future__ import annotations

import math
from collections import defaultdict, deque

from .label_placement import text_size
from .models import FlowchartIR, LayoutEdge, LayoutGroup, LayoutNode, LayoutResult
from .structure import child_groups, descendant_nodes

GROUP_PADDING = 0.25
GROUP_LABEL_SPACE = 0.45
LOOP_REACH = 0.35
EMPTY_GROUP_SIZE = (1.0, 0.4)
ELLIPSE_KINDS = {"circle", "double_circle"}
DIAMOND_KINDS = {"decision"}

Box = tuple[float, float, float, float]


def simple_layout(ir: FlowchartIR) -> LayoutResult:
    # Empty subgraphs still need a place of their own; they are ranked like nodes.
    empty_groups = {group_id for group_id in ir.groups if not descendant_nodes(ir, group_id)}
    anchors = {
        group_id: (descendant_nodes(ir, group_id) or [_empty_key(group_id)])[0] for group_id in ir.groups
    }
    entities = list(ir.nodes) + [_empty_key(group_id) for group_id in ir.groups if group_id in empty_groups]

    def entity(endpoint: str) -> str:
        return anchors[endpoint] if endpoint in ir.groups else endpoint

    ranks, cycle_detected = _ranks(entities, [(entity(edge.source), entity(edge.target)) for edge in ir.edges])
    buckets: dict[int, list[str]] = defaultdict(list)
    for entity_id in entities:
        buckets[ranks.get(entity_id, 0)].append(entity_id)

    max_rank = max(buckets.keys(), default=0)
    horizontal = ir.direction in {"LR", "RL"}
    reverse = ir.direction in {"RL", "TD", "TB"}
    boxes: dict[str, LayoutNode] = {}
    for rank, entity_ids in buckets.items():
        display_rank = max_rank - rank if reverse else rank
        for index, entity_id in enumerate(entity_ids):
            node = ir.nodes.get(entity_id)
            width, height = _node_size(node.label, node.kind) if node else EMPTY_GROUP_SIZE
            x = 1.0 + (display_rank * 2.2 if horizontal else index * 2.4)
            y = 1.0 + (index * 1.3 if horizontal else display_rank * 1.4)
            boxes[entity_id] = LayoutNode(id=entity_id, x=x, y=y, width=width, height=height)

    nodes = {node_id: boxes[node_id] for node_id in ir.nodes}
    groups = _group_bounds(ir, boxes)
    edges = {edge.id: _route(ir, edge.source, edge.target, edge.id, nodes, groups, horizontal) for edge in ir.edges}

    extents = [_node_box(node) for node in nodes.values()]
    extents += [(group.min_x, group.min_y, group.max_x, group.max_y) for group in groups.values()]
    extents += [(x, y, x, y) for edge in edges.values() for x, y in edge.points]
    width = max((box[2] for box in extents), default=1.0) + 1.0
    height = max((box[3] for box in extents), default=1.0) + 1.0
    warnings = ["已使用简单布局"]
    if cycle_detected:
        warnings.append("检测到回环，已按简单布局处理")
    if any(group.direction for group in ir.groups.values()):
        warnings.append("简单布局忽略 subgraph 内的 direction")
    return LayoutResult(width=width, height=height, nodes=nodes, edges=edges, warnings=warnings, groups=groups)


def _empty_key(group_id: str) -> str:
    return f"\0empty-subgraph\0{group_id}"


def _ranks(entities: list[str], links: list[tuple[str, str]]) -> tuple[dict[str, int], bool]:
    outgoing: dict[str, list[str]] = defaultdict(list)
    indegree = {entity_id: 0 for entity_id in entities}
    for source, target in links:
        if source == target:
            continue
        outgoing[source].append(target)
        indegree[target] = indegree.get(target, 0) + 1
    queue = deque([entity_id for entity_id, count in indegree.items() if count == 0])
    remaining = set(entities)
    ranks: dict[str, int] = {}
    cycle_detected = False
    while remaining:
        if not queue:
            cycle_detected = True
            queue.append(next(entity_id for entity_id in entities if entity_id in remaining))
        entity_id = queue.popleft()
        if entity_id not in remaining:
            continue
        remaining.remove(entity_id)
        rank = ranks.get(entity_id, 0)
        for target in outgoing[entity_id]:
            if target not in remaining:
                continue
            ranks[target] = max(ranks.get(target, 0), rank + 1)
            indegree[target] -= 1
            if indegree[target] <= 0:
                queue.append(target)
    return ranks, cycle_detected


def _group_bounds(ir: FlowchartIR, boxes: dict[str, LayoutNode]) -> dict[str, LayoutGroup]:
    """Each frame encloses its member nodes and nested frames, plus room for its title."""
    children = child_groups(ir)
    bounds: dict[str, LayoutGroup] = {}

    def visit(group_id: str) -> LayoutGroup:
        if group_id in bounds:
            return bounds[group_id]
        members = ir.groups[group_id].node_ids or ([] if descendant_nodes(ir, group_id) else [_empty_key(group_id)])
        parts = [_node_box(boxes[member]) for member in members if member in boxes]
        for child_id in children.get(group_id, []):
            child = visit(child_id)
            parts.append((child.min_x, child.min_y, child.max_x, child.max_y))
        bounds[group_id] = LayoutGroup(
            id=group_id,
            min_x=min(part[0] for part in parts) - GROUP_PADDING,
            min_y=min(part[1] for part in parts) - GROUP_PADDING,
            max_x=max(part[2] for part in parts) + GROUP_PADDING,
            max_y=max(part[3] for part in parts) + GROUP_LABEL_SPACE,
        )
        return bounds[group_id]

    for group_id in ir.groups:
        visit(group_id)
    return bounds


def _route(
    ir: FlowchartIR,
    source: str,
    target: str,
    edge_id: str,
    nodes: dict[str, LayoutNode],
    groups: dict[str, LayoutGroup],
    horizontal: bool,
) -> LayoutEdge:
    source_center, source_outline = _outline(ir, source, nodes, groups)
    target_center, target_outline = _outline(ir, target, nodes, groups)
    if source == target:
        # A loop goes on a side that the main flow does not use.
        (x, y), (half_w, half_h, _kind) = source_center, source_outline
        if horizontal:
            top, reach = y + half_h, y + half_h + LOOP_REACH
            points = [(x - half_w / 2, top), (x - half_w / 2, reach), (x + half_w / 2, reach), (x + half_w / 2, top)]
        else:
            right, reach = x + half_w, x + half_w + LOOP_REACH
            points = [(right, y + half_h / 2), (reach, y + half_h / 2), (reach, y - half_h / 2), (right, y - half_h / 2)]
    else:
        points = [
            _boundary_point(source_center, source_outline, target_center),
            _boundary_point(target_center, target_outline, source_center),
        ]
    return LayoutEdge(id=edge_id, source=source, target=target, points=points)


def _outline(
    ir: FlowchartIR, endpoint: str, nodes: dict[str, LayoutNode], groups: dict[str, LayoutGroup]
) -> tuple[tuple[float, float], tuple[float, float, str]]:
    if endpoint in groups:
        group = groups[endpoint]
        center = ((group.min_x + group.max_x) / 2, (group.min_y + group.max_y) / 2)
        return center, ((group.max_x - group.min_x) / 2, (group.max_y - group.min_y) / 2, "process")
    node = nodes[endpoint]
    return (node.x, node.y), (node.width / 2, node.height / 2, ir.nodes[endpoint].kind)


def _boundary_point(
    center: tuple[float, float], outline: tuple[float, float, str], toward: tuple[float, float]
) -> tuple[float, float]:
    """Where the line from `center` to `toward` leaves the shape's outline."""
    half_w, half_h, kind = outline
    dx, dy = toward[0] - center[0], toward[1] - center[1]
    if dx == 0 and dy == 0:
        return center
    if kind in ELLIPSE_KINDS:
        t = 1 / math.hypot(dx / half_w, dy / half_h)
    elif kind in DIAMOND_KINDS:
        t = 1 / (abs(dx) / half_w + abs(dy) / half_h)
    else:
        t = min(half_w / abs(dx) if dx else math.inf, half_h / abs(dy) if dy else math.inf)
    t = min(t, 1.0)
    return center[0] + dx * t, center[1] + dy * t


def _node_box(node: LayoutNode) -> Box:
    return node.x - node.width / 2, node.y - node.height / 2, node.x + node.width / 2, node.y + node.height / 2


def _node_size(label: str, kind: str) -> tuple[float, float]:
    text_width, text_height = text_size(label)
    width = max(1.2, min(3.2, text_width + 0.4))
    height = max(0.8 if kind == "decision" else 0.6, text_height + 0.3)
    if kind in ELLIPSE_KINDS:
        width = height = max(width, height)
    return width, height
