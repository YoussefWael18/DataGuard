"""Turns a run's recorded lineage (graphs/lineage.json) into a view model for the Lineage Explorer.

Only recorded nodes and edges are used. Nothing is inferred or added to make the picture look fuller.
Layers are longest-path depths in the recorded graph, so a left-to-right layout respects the data flow.
Cycles are reported (never hidden), and their nodes are placed by breadth-first depth instead.
"""
from __future__ import annotations

from collections import deque

import networkx as nx

ROLE_SOURCE = "source"          # no recorded input edge into this asset
ROLE_OUTPUT = "output"          # no recorded edge out of this asset
ROLE_INTERMEDIATE = "intermediate"


def _graph(lineage: dict) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph()
    for n in lineage.get("nodes", []):
        G.add_node(n["id"], **{k: v for k, v in n.items() if k != "id"})
    for e in lineage.get("edges", []):
        if e["source"] not in G:  # an edge can name an asset with no node record; keep it visible as such
            G.add_node(e["source"], type="unrecorded", description="referenced by an edge, no node record")
        if e["target"] not in G:
            G.add_node(e["target"], type="unrecorded", description="referenced by an edge, no node record")
        G.add_edge(e["source"], e["target"], **{k: v for k, v in e.items() if k not in ("source", "target")})
    return G


def _layers(G: nx.MultiDiGraph) -> tuple[dict, bool]:
    """Longest-path depth for a DAG. For a graph with a cycle, breadth-first depth from the sources."""
    simple = nx.DiGraph(G)
    if nx.is_directed_acyclic_graph(simple):
        depth = {}
        for n in nx.topological_sort(simple):
            preds = list(simple.predecessors(n))
            depth[n] = 0 if not preds else 1 + max(depth[p] for p in preds)
        return depth, False
    depth: dict = {}
    starts = [n for n in simple if simple.in_degree(n) == 0] or list(simple.nodes)[:1]
    queue = deque((s, 0) for s in starts)
    while queue:
        n, d = queue.popleft()
        if n in depth:
            continue
        depth[n] = d
        for m in simple.successors(n):
            if m not in depth:
                queue.append((m, d + 1))
    for n in simple:
        depth.setdefault(n, 0)
    return depth, True


def build_view(lineage: dict, *, decisions: dict | None = None) -> dict:
    """View model: nodes with role and layer, edges with the decision of the operation that produced them.

    decisions maps operation_id to PASS/WARN/FAIL for colouring. Edges whose operation has no decision stay neutral.
    """
    decisions = decisions or {}
    G = _graph(lineage)
    depth, has_cycle = _layers(G)
    nodes = []
    for nid in G.nodes:
        data = G.nodes[nid]
        preds = list(G.predecessors(nid))
        succs = list(G.successors(nid))
        role = ROLE_SOURCE if not preds else ROLE_OUTPUT if not succs else ROLE_INTERMEDIATE
        nodes.append({"id": nid, "type": data.get("type", "unknown"), "role": role,
                      "layer": depth.get(nid, 0), "description": data.get("description", ""),
                      "status": data.get("status", "n/a"), "source_kind": data.get("source_kind", "n/a"),
                      "evidence_strength": data.get("evidence_strength", "missing"),
                      "operation_id": data.get("operation_id"),
                      "upstream": sorted(set(preds)), "downstream": sorted(set(succs))})
    nodes.sort(key=lambda n: (n["layer"], n["id"]))
    edges = []
    for u, v, data in G.edges(data=True):
        op = data.get("operation", "")
        edges.append({"source": u, "target": v, "operation": op,
                      "source_kind": data.get("source_kind", "n/a"), "status": data.get("status", "n/a"),
                      "evidence_strength": data.get("evidence_strength", "missing"),
                      "decision": decisions.get(op)})
    edges.sort(key=lambda e: (e["source"], e["target"], e["operation"]))
    return {"nodes": nodes, "edges": edges, "has_cycle": has_cycle,
            "layers": (max(depth.values()) + 1) if depth else 0}


def neighbourhood(view: dict, node_id: str) -> dict:
    """Every ancestor and descendant of a node, and the edges on those paths. Used to highlight the selected path."""
    G = nx.DiGraph()
    for n in view["nodes"]:
        G.add_node(n["id"])
    for e in view["edges"]:
        G.add_edge(e["source"], e["target"])
    if node_id not in G:
        return {"upstream": [], "downstream": [], "nodes": [], "edges": []}
    up = sorted(nx.ancestors(G, node_id))
    down = sorted(nx.descendants(G, node_id))
    keep = set(up) | set(down) | {node_id}
    path_edges = [[e["source"], e["target"]] for e in view["edges"] if e["source"] in keep and e["target"] in keep]
    return {"upstream": up, "downstream": down, "nodes": sorted(keep), "edges": path_edges}


def summary(view: dict) -> dict:
    roles = {ROLE_SOURCE: 0, ROLE_INTERMEDIATE: 0, ROLE_OUTPUT: 0}
    for n in view["nodes"]:
        roles[n["role"]] += 1
    return {"nodes": len(view["nodes"]), "edges": len(view["edges"]), "layers": view["layers"],
            "has_cycle": view["has_cycle"], "roles": roles,
            "observed_edges": sum(1 for e in view["edges"] if e["source_kind"] == "observed"),
            "declared_edges": sum(1 for e in view["edges"] if e["source_kind"] != "observed")}
