from __future__ import annotations

from .models import FlowNode, FlowchartIR, PluginConfig


def normalize_ir(ir: FlowchartIR, config: PluginConfig) -> FlowchartIR:
    for edge in ir.edges:
        for endpoint in (edge.source, edge.target):
            if endpoint not in ir.nodes and endpoint not in ir.groups:
                ir.nodes[endpoint] = FlowNode(id=endpoint, label=endpoint)
    # As in Mermaid, an ID that names a subgraph means the subgraph even where it
    # was mentioned like a node: links to it link to the subgraph, and styles or
    # classes given to it style the subgraph.
    for group in ir.groups.values():
        node = ir.nodes.pop(group.id, None)
        if node is not None:
            group.style = {**node.style, **group.style}
    if len(ir.nodes) > config.max_nodes_per_diagram:
        raise ValueError(f"节点数超过限制: {len(ir.nodes)} > {config.max_nodes_per_diagram}")
    if len(ir.edges) > config.max_edges_per_diagram:
        raise ValueError(f"连线数超过限制: {len(ir.edges)} > {config.max_edges_per_diagram}")
    for group in ir.groups.values():
        group.node_ids = [node_id for node_id in group.node_ids if node_id in ir.nodes]
    return ir
