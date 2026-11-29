"""Read-only queries over the subgraph tree of a FlowchartIR."""

from __future__ import annotations

from .models import FlowchartIR


def child_groups(ir: FlowchartIR) -> dict[str, list[str]]:
    """Subgraph IDs by parent ID; top-level subgraphs are under ""."""
    children: dict[str, list[str]] = {}
    for group in ir.groups.values():
        parent = group.parent_id if group.parent_id in ir.groups else ""
        children.setdefault(parent, []).append(group.id)
    return children


def descendant_groups(ir: FlowchartIR, group_id: str) -> list[str]:
    children = child_groups(ir)
    result: list[str] = []
    pending = list(children.get(group_id, []))
    while pending:
        current = pending.pop(0)
        result.append(current)
        pending.extend(children.get(current, []))
    return result


def descendant_nodes(ir: FlowchartIR, group_id: str) -> list[str]:
    nodes = list(ir.groups[group_id].node_ids)
    for child_id in descendant_groups(ir, group_id):
        nodes.extend(ir.groups[child_id].node_ids)
    return nodes


def ungrouped_nodes(ir: FlowchartIR) -> list[str]:
    grouped = {node_id for group in ir.groups.values() for node_id in group.node_ids}
    return [node_id for node_id in ir.nodes if node_id not in grouped]
