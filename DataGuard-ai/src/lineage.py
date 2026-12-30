"""Simple lineage graph on top of NetworkX.

Node attributes: type, description, timestamp, operation_id (the operation that created it).
Edge attributes: operation (the operation that created the relationship).
"""
from __future__ import annotations

import json
from pathlib import Path

import networkx as nx

from .utils import now_iso


class LineageGraph:
    def __init__(self) -> None:
        self.g = nx.DiGraph()

    # ---- building -------------------------------------------------------
    def add_node(self, node_id, node_type, description, operation_id, timestamp=None, **provenance) -> None:
        """Provenance keyword arguments (see PROVENANCE_KEYS) are optional; legacy calls are unchanged."""
        if node_id in self.g:
            return
        self.g.add_node(
            node_id, type=node_type, description=description,
            timestamp=timestamp if timestamp is not None else now_iso(),
            operation_id=operation_id, **_provenance_attrs(provenance),
        )

    def add_edge(self, source, target, operation_id, **provenance) -> None:
        for n in (source, target):
            if n not in self.g:
                raise KeyError(f"unknown asset: {n}")
        if self.g.has_edge(source, target):
            return
        if nx.has_path(self.g, target, source):
            raise ValueError(f"edge {source} -> {target} would create a cycle")
        self.g.add_edge(source, target, operation=operation_id, **_provenance_attrs(provenance))

    def edge_source_kind(self, source, target) -> str:
        """'observed' or 'declared'. Edges created by legacy code have no attribute and count as declared."""
        return self.g.edges[source, target].get("source_kind", "declared")

    # ---- queries --------------------------------------------------------
    def has_asset(self, asset_id) -> bool:
        return asset_id in self.g

    def _ordered(self, nodes) -> list[str]:
        nodes = set(nodes)
        return [n for n in nx.topological_sort(self.g) if n in nodes]

    def get_upstream_assets(self, asset_id) -> list[str]:
        if asset_id not in self.g:
            return []
        return self._ordered(nx.ancestors(self.g, asset_id))

    def get_downstream_assets(self, asset_id) -> list[str]:
        if asset_id not in self.g:
            return []
        return self._ordered(nx.descendants(self.g, asset_id))

    def direct_downstream(self, asset_id) -> list[str]:
        return list(self.g.successors(asset_id)) if asset_id in self.g else []

    def get_lineage_path(self, source_id, target_id):
        """Shortest path of asset ids from source to target, or None."""
        if source_id not in self.g or target_id not in self.g:
            return None
        try:
            return nx.shortest_path(self.g, source_id, target_id)
        except nx.NetworkXNoPath:
            return None

    def assets_created_by(self, operation_id) -> list[str]:
        return self._ordered(n for n, d in self.g.nodes(data=True) if d.get("operation_id") == operation_id)

    def get_affected_assets(self, operation_id) -> list[str]:
        """Assets created by the operation plus everything downstream of them."""
        affected = set(self.assets_created_by(operation_id))
        for node in list(affected):
            affected |= nx.descendants(self.g, node)
        return self._ordered(affected)

    def node_info(self, asset_id) -> dict:
        return dict(self.g.nodes[asset_id])

    # ---- persistence ----------------------------------------------------
    def to_dict(self, include_timestamps: bool = True) -> dict:
        nodes = []
        for n, d in self.g.nodes(data=True):
            item = {"id": n, "type": d["type"], "description": d["description"], "operation_id": d["operation_id"]}
            if include_timestamps:
                item["timestamp"] = d["timestamp"]
            item.update(_provenance_attrs(d))
            nodes.append(item)
        edges = []
        for s, t, d in self.g.edges(data=True):
            edge = {"source": s, "target": t, "operation": d["operation"]}
            edge.update(_provenance_attrs(d))
            edges.append(edge)
        return {"nodes": nodes, "edges": edges}

    @classmethod
    def from_dict(cls, data: dict) -> "LineageGraph":
        graph = cls()
        for n in data["nodes"]:
            graph.add_node(n["id"], n["type"], n["description"], n["operation_id"], n.get("timestamp", ""),
                           **_provenance_attrs(n))
        for e in data["edges"]:
            graph.add_edge(e["source"], e["target"], e["operation"], **_provenance_attrs(e))
        return graph

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path) -> "LineageGraph":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


# Optional provenance attributes (added in v2). Legacy graphs simply do not carry them.
PROVENANCE_KEYS = ("source_kind", "run_id", "status", "observed_at", "schema_hash", "content_hash",
                   "evidence_strength")


def _provenance_attrs(src: dict) -> dict:
    return {k: src[k] for k in PROVENANCE_KEYS if src.get(k) is not None}


_TONES = {"FAIL": ("#FBE9E7", "#B03A2E"), "WARN": ("#FEF5E7", "#B9770E"), "PASS": ("#E9F7EF", "#1E8449")}
_NEUTRAL = ("#F2F3F4", "#5D6D7E")
_SHARED_OPS = {"register_dataset", "clean_data"}


def draw_lineage(graph: LineageGraph, path, decisions: dict | None = None, title: str = "Data lineage") -> Path:
    """Draw the graph left to right. Colour is paired with a [PASS]/[WARN]/[FAIL] text tag."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    decisions = decisions or {}
    layers = list(nx.topological_generations(graph.g))
    x_step, box_w, box_h = 3.0, 2.5, 0.72
    rows = max(len(layer) for layer in layers)
    fig, ax = plt.subplots(figsize=(2.9 * len(layers) + 0.6, 1.0 * rows + 1.4), dpi=150)
    pos = {}
    for x, layer in enumerate(layers):
        for i, node in enumerate(layer):
            pos[node] = (x * x_step, ((len(layer) - 1) / 2 - i) * 1.0)
    for s, t in graph.g.edges():
        ax.annotate("", xy=(pos[t][0] - box_w / 2, pos[t][1]), xytext=(pos[s][0] + box_w / 2, pos[s][1]),
                    arrowprops=dict(arrowstyle="-|>", color="#7F8C8D", lw=1.0, shrinkA=0, shrinkB=0))
    for node, (x, y) in pos.items():
        info = graph.g.nodes[node]
        dec = decisions.get(info["operation_id"])
        fill, edge = _TONES.get(dec, _NEUTRAL) if info["operation_id"] not in _SHARED_OPS else _NEUTRAL
        ax.add_patch(FancyBboxPatch((x - box_w / 2, y - box_h / 2), box_w, box_h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=fill, ec=edge, lw=1.4))
        tag = f"  [{dec}]" if dec and info["operation_id"] not in _SHARED_OPS else ""
        ax.text(x, y + 0.12, node, ha="center", va="center", fontsize=7, fontweight="bold", color="#1B2631")
        ax.text(x, y - 0.17, f"{info['type']}{tag}", ha="center", va="center", fontsize=6.5, color=edge)
    ax.set_xlim(-box_w / 2 - 0.2, (len(layers) - 1) * x_step + box_w / 2 + 0.2)
    ax.set_ylim(-rows / 2 - 0.4, rows / 2 + 0.6)
    ax.set_title(title, fontsize=10, loc="left", color="#1B2631")
    ax.axis("off")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path
