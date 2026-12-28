"""Which ancestor imposed a restriction, and along which lineage path."""
from __future__ import annotations

from ..lineage.graph import LineageGraph
from .taint import TaintRecord, TaintStore


def restrictive_sources(record: TaintRecord, term: str) -> list[tuple[str, str]]:
    """(source_dataset, policy_hash) pairs whose policy forbids the normalised purpose term."""
    return sorted((s, h) for s, h, forb in record.sources if term in forb)


def restrictive_ancestor(graph: LineageGraph, store: TaintStore, asset_id: str, term: str) -> dict | None:
    rec = store.get(asset_id)
    if rec is None:
        return None
    hits = restrictive_sources(rec, term)
    if not hits:
        return None
    source, phash = hits[0]  # deterministic: lexicographically first
    return {"source": source, "policy_hash": phash, "path": graph.get_lineage_path(source, asset_id) or [],
            "candidates": [s for s, _ in hits]}


def nearest_root(graph: LineageGraph, asset_id: str, roots: dict) -> str | None:
    if asset_id in roots:
        return asset_id
    anc = sorted(a for a in graph.get_upstream_assets(asset_id) if a in roots)
    return anc[0] if anc else None


def policy_path(graph: LineageGraph, asset_id: str, roots: dict) -> list[str]:
    """Shortest lineage path from the nearest registered root to the asset, or []."""
    root = nearest_root(graph, asset_id, roots)
    if root is None:
        return []
    return graph.get_lineage_path(root, asset_id) or []
