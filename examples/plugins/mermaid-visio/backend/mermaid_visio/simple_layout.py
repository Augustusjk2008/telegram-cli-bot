from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterator
from dataclasses import replace

from .label_placement import segment_crosses_box, text_size
from .models import FlowEdge, FlowchartIR, LayoutEdge, LayoutGroup, LayoutNode, LayoutResult
from .structure import child_groups, descendant_groups, descendant_nodes

GROUP_PADDING = 0.25
GROUP_LABEL_SPACE = 0.45
LOOP_REACH = 0.35
EMPTY_GROUP_SIZE = (1.0, 0.4)
ELLIPSE_KINDS = {"circle", "double_circle"}
DIAMOND_KINDS = {"decision"}
LANE_GAP = 0.3  # clearance between a detour and the shapes it goes around
LANE_STEP = 0.2  # spacing between detours running side by side
BAND_STEP = 0.1  # spacing between detours sharing the gap between two rows
MIN_BAND = 0.2  # narrowest gap a detour may run through
CLEARANCE = 0.01  # a route may touch a shape's box but not enter it

Box = tuple[float, float, float, float]
Point = tuple[float, float]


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
    router = _Router(ir, nodes, groups, horizontal, flow=-1 if reverse else 1)
    edges = {edge.id: router.route(edge) for edge in ir.edges}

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


class _Router:
    """Routes a link straight when that line passes no other shape, and otherwise along the
    first clear right-angle detour, keeping detours from running on top of each other.

    Detours are built in (u, v) coordinates, where v runs across the ranks and u along
    them, so the same shapes serve every direction. A link that no detour clears keeps
    its straight line.
    """

    def __init__(
        self, ir: FlowchartIR, nodes: dict[str, LayoutNode], groups: dict[str, LayoutGroup], horizontal: bool, flow: int
    ) -> None:
        self.ir = ir
        self.nodes = nodes
        self.groups = groups
        self.horizontal = horizontal
        self.flow = flow  # the sign of v from one rank to the next
        self.inside = {
            group_id: {group_id, *descendant_groups(ir, group_id), *descendant_nodes(ir, group_id)} for group_id in groups
        }
        self.along_u: list[tuple[float, float, float]] = []  # (v, u0, u1) of each detour segment in use
        self.along_v: list[tuple[float, float, float]] = []  # (u, v0, v1)

    def route(self, edge: FlowEdge) -> LayoutEdge:
        straight = _route(self.ir, edge.source, edge.target, edge.id, self.nodes, self.groups, self.horizontal)
        if edge.source == edge.target or edge.kind == "invisible":
            return straight
        obstacles = self._obstacles(edge.source, edge.target)
        if _clear(straight.points, obstacles):
            return straight
        uv_obstacles = [self._swap_box(box) for box in obstacles]
        for candidate in self._detours(edge.source, edge.target, uv_obstacles):
            uv_points = _simplify(candidate)
            if len(uv_points) >= 2 and _clear(uv_points, uv_obstacles):
                self._claim(uv_points)
                return replace(straight, points=[self._swap(point) for point in uv_points])
        return straight

    def _obstacles(self, source: str, target: str) -> list[Box]:
        """Other nodes, and the frames of subgraphs that hold neither end."""
        boxes = [_node_box(node) for node_id, node in self.nodes.items() if node_id not in (source, target)]
        boxes += [
            (frame.min_x, frame.min_y, frame.max_x, frame.max_y)
            for group_id, frame in self.groups.items()
            if source not in self.inside[group_id] and target not in self.inside[group_id]
        ]
        return boxes

    def _detours(self, source: str, target: str, boxes: list[Box]) -> Iterator[list[Point]]:
        (us, vs), (hus, hvs) = self._extent(source)
        (ut, vt), (hut, hvt) = self._extent(target)
        d = (vt > vs) - (vt < vs)
        if d == 0:
            # Both ends in one row: out and back in through the gap on either side of it.
            for b in (self.flow, -self.flow):
                face = max(vs + b * hvs, vt + b * hvt) if b > 0 else min(vs + b * hvs, vt + b * hvt)
                v = self._band(face, b, us, ut, boxes, None)
                if v is not None:
                    yield [(us, vs + b * hvs), (us, v), (ut, v), (ut, vt + b * hvt)]
            return
        # Links against the flow go round the other side from those along it.
        sides = (-1, 1) if d == -self.flow else (1, -1)
        for side in sides:
            # Out of the same side of both ends, along a lane beside everything between them.
            faces = (us + side * hus, ut + side * hut)
            lane = self._lane(side, boxes, min(vs - hvs, vt - hvt), max(vs + hvs, vt + hvt), faces)
            yield [(faces[0], vs), (lane, vs), (lane, vt), (faces[1], vt)]
        start, end = (us, vs + d * hvs), (ut, vt - d * hvt)
        # Across the gap next to either end.
        for v in (self._band(start[1], d, us, ut, boxes, end[1]), self._band(end[1], -d, us, ut, boxes, start[1])):
            if v is not None:
                yield [start, (us, v), (ut, v), end]
        # Across the gaps next to both ends, joined by a lane beside everything between them.
        for side in sides:
            lane = self._lane(side, boxes, min(start[1], end[1]), max(start[1], end[1]), (us, ut))
            near_start = self._band(start[1], d, us, lane, boxes, end[1])
            near_end = self._band(end[1], -d, ut, lane, boxes, start[1])
            if near_start is not None and near_end is not None:
                yield [start, (us, near_start), (lane, near_start), (lane, near_end), (ut, near_end), end]

    def _lane(self, side: int, boxes: list[Box], low: float, high: float, faces: tuple[float, float]) -> float:
        """A u beyond `faces` and every box overlapping low..high in v, on `side`, clear of
        the detours already beside them."""
        outer = max(faces) if side > 0 else min(faces)
        for u0, v0, u1, v1 in boxes:
            if v1 > low and v0 < high:
                outer = max(outer, u1) if side > 0 else min(outer, u0)
        for step in range(64):
            lane = outer + side * (LANE_GAP + step * LANE_STEP)
            if not any(abs(u - lane) < LANE_STEP / 2 and v0 < high and v1 > low for u, v0, v1 in self.along_v):
                break
        return lane

    def _band(
        self, face: float, direction: int, u0: float, u1: float, boxes: list[Box], limit: float | None
    ) -> float | None:
        """A v in the gap that starts at `face` and runs in `direction` up to the nearest box
        spanning u0..u1 (or `limit`), clear of detours already in it; None if it is too narrow."""
        low, high = min(u0, u1), max(u0, u1)
        far = limit
        for bu0, bv0, bu1, bv1 in boxes:
            if bu1 <= low or bu0 >= high:
                continue
            near = bv0 if direction > 0 else bv1
            if (near - face) * direction > 0 and (far is None or (far - near) * direction > 0):
                far = near
        if far is None:
            far = face + direction * 2 * LANE_GAP
        if (far - face) * direction < MIN_BAND:
            return None
        middle = (face + far) / 2
        steps = max(0, int((abs(far - face) / 2 - BAND_STEP / 2) / BAND_STEP))
        for index in range(2 * steps + 1):
            v = middle + BAND_STEP * ((index + 1) // 2) * (1 if index % 2 else -1)
            if not any(abs(v - rv) < BAND_STEP / 2 and r0 < high and r1 > low for rv, r0, r1 in self.along_u):
                return v
        return middle

    def _claim(self, points: list[Point]) -> None:
        for (u0, v0), (u1, v1) in zip(points, points[1:]):
            if _same(v0, v1):
                self.along_u.append((v0, min(u0, u1), max(u0, u1)))
            elif _same(u0, u1):
                self.along_v.append((u0, min(v0, v1), max(v0, v1)))

    def _extent(self, endpoint: str) -> tuple[Point, Point]:
        """Centre and half size of an end, in (u, v)."""
        if endpoint in self.groups:
            frame = self.groups[endpoint]
            box = (frame.min_x, frame.min_y, frame.max_x, frame.max_y)
        else:
            box = _node_box(self.nodes[endpoint])
        u0, v0, u1, v1 = self._swap_box(box)
        return ((u0 + u1) / 2, (v0 + v1) / 2), ((u1 - u0) / 2, (v1 - v0) / 2)

    def _swap(self, point: Point) -> Point:
        """Page (x, y) to (u, v) and back."""
        return (point[1], point[0]) if self.horizontal else point

    def _swap_box(self, box: Box) -> Box:
        return (box[1], box[0], box[3], box[2]) if self.horizontal else box


def _clear(points: list[Point], boxes: list[Box]) -> bool:
    inner = [(x0 + CLEARANCE, y0 + CLEARANCE, x1 - CLEARANCE, y1 - CLEARANCE) for x0, y0, x1, y1 in boxes]
    return not any(segment_crosses_box(box, a, b) for a, b in zip(points, points[1:]) for box in inner)


def _simplify(points: list[Point]) -> list[Point]:
    """Drop repeated points and corners that do not turn."""
    result: list[Point] = []
    for point in points:
        if result and _same(point[0], result[-1][0]) and _same(point[1], result[-1][1]):
            continue
        if len(result) >= 2 and any(
            _same(result[-2][axis], result[-1][axis]) and _same(result[-1][axis], point[axis]) for axis in (0, 1)
        ):
            result[-1] = point
            continue
        result.append(point)
    return result


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, abs_tol=1e-9)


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
