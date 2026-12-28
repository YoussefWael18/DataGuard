"""Static PNG rendering of a lineage graph (used by the CLI; the GUI draws its own live DAG)."""
from __future__ import annotations

from pathlib import Path

import networkx as nx

from .graph import LineageGraph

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
