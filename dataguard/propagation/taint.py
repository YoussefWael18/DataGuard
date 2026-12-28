"""Immutable purpose-taint records and their propagation through the lineage DAG.

Combination rule for a derived asset (most restrictive wins):
  allowed = intersection of parents, forbidden / keywords / restricted = union of parents,
  unknown = any parent unknown or no parents at all. Unknown is never an implicit allow.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx

from ..core.utils import sha256_obj
from ..lineage.graph import LineageGraph

LINEAGE_RANK = {"missing": 0, "declared": 1, "observed": 2}
EVIDENCE_FOR_LINEAGE = {"missing": "missing", "declared": "declared_metadata", "observed": "observed_runtime"}


@dataclass(frozen=True)
class TaintRecord:
    asset_id: str
    origin_datasets: tuple
    parents: tuple
    allowed: tuple
    forbidden: tuple
    keywords: tuple
    restricted: tuple
    field_decision: str
    sources: tuple            # ((source_dataset, policy_hash, forbidden_terms), ...)
    policy_versions: tuple    # ((version, policy_hash), ...)
    creating_operation: str | None
    lineage_source: str       # missing | declared | observed
    evidence_strength: str
    unknown: bool
    run_id: str | None = field(default=None, compare=False)

    def core(self) -> dict:
        """Everything that defines the record. run_id is excluded so reruns hash identically."""
        return {
            "asset_id": self.asset_id, "origin_datasets": list(self.origin_datasets),
            "parents": list(self.parents), "allowed": list(self.allowed), "forbidden": list(self.forbidden),
            "keywords": list(self.keywords), "restricted": list(self.restricted),
            "field_decision": self.field_decision,
            "sources": [[s, h, list(f)] for s, h, f in self.sources],
            "policy_versions": [list(p) for p in self.policy_versions],
            "creating_operation": self.creating_operation, "lineage_source": self.lineage_source,
            "evidence_strength": self.evidence_strength, "unknown": self.unknown,
        }

    def record_hash(self) -> str:
        return sha256_obj(self.core())


def root_record(asset_id: str, eff: dict) -> TaintRecord:
    observed = eff.get("registered_source") == "observed"
    lin = "observed" if observed else "declared"
    return TaintRecord(
        asset_id=asset_id,
        origin_datasets=(eff["dataset_id"],),
        parents=(),
        allowed=tuple(eff["allowed"]),
        forbidden=tuple(eff["forbidden"]),
        keywords=tuple(eff["keywords"]),
        restricted=tuple(eff["restricted"]),
        field_decision=eff["field_decision"],
        sources=((eff["dataset_id"], eff["policy_hash"], tuple(eff["forbidden"])),),
        policy_versions=((eff["policy_version"], eff["policy_hash"]),),
        creating_operation=None,
        lineage_source=lin,
        evidence_strength=EVIDENCE_FOR_LINEAGE[lin],
        unknown=False,
    )


def combine(asset_id: str, parents: list, *, creating_operation: str | None = None,
            lineage_source: str = "observed", parent_ids=None, run_id: str | None = None) -> TaintRecord:
    """Conservative combination of parent records. No parents means unknown lineage."""
    parent_ids = sorted(parent_ids if parent_ids is not None else [p.asset_id for p in parents])
    if not parents:
        return TaintRecord(
            asset_id=asset_id, origin_datasets=(), parents=tuple(parent_ids), allowed=(), forbidden=(),
            keywords=(), restricted=(), field_decision="WARN", sources=(), policy_versions=(),
            creating_operation=creating_operation, lineage_source="missing", evidence_strength="missing",
            unknown=True, run_id=run_id,
        )
    allowed = set(parents[0].allowed)
    for p in parents[1:]:
        allowed &= set(p.allowed)
    forbidden, keywords, restricted, origins = set(), set(), set(), set()
    sources, versions = set(), set()
    for p in parents:
        forbidden |= set(p.forbidden)
        keywords |= set(p.keywords)
        restricted |= set(p.restricted)
        origins |= set(p.origin_datasets)
        sources |= set(p.sources)
        versions |= set(p.policy_versions)
    field_decision = "FAIL" if any(p.field_decision == "FAIL" for p in parents) else "WARN"
    lin = min([lineage_source] + [p.lineage_source for p in parents], key=LINEAGE_RANK.get)
    unknown = any(p.unknown for p in parents) or lin == "missing"
    return TaintRecord(
        asset_id=asset_id,
        origin_datasets=tuple(sorted(origins)),
        parents=tuple(parent_ids),
        allowed=tuple(sorted(allowed)),
        forbidden=tuple(sorted(forbidden)),
        keywords=tuple(sorted(keywords)),
        restricted=tuple(sorted(restricted)),
        field_decision=field_decision,
        sources=tuple(sorted(sources)),
        policy_versions=tuple(sorted(versions)),
        creating_operation=creating_operation,
        lineage_source=lin,
        evidence_strength=EVIDENCE_FOR_LINEAGE[lin],
        unknown=unknown,
        run_id=run_id,
    )


class TaintStore:
    """Asset -> TaintRecord. A record is written once; overwriting raises."""

    def __init__(self) -> None:
        self._records: dict[str, TaintRecord] = {}

    def put(self, record: TaintRecord) -> None:
        if record.asset_id in self._records:
            raise ValueError(f"immutable: {record.asset_id} already has a taint record")
        self._records[record.asset_id] = record

    def get(self, asset_id: str) -> TaintRecord | None:
        return self._records.get(asset_id)

    def __contains__(self, asset_id: str) -> bool:
        return asset_id in self._records

    def __len__(self) -> int:
        return len(self._records)

    def items(self):
        return sorted(self._records.items())


def build_taints(graph: LineageGraph, roots: dict, *, observation_aware: bool = True,
                 lineage_aware: bool = True) -> TaintStore:
    """Propagate records through the graph in topological order.

    roots: {dataset_asset_id: effective_policy}. observation_aware=False treats every
    edge as declared. lineage_aware=False ignores edges, so every derived asset is unknown.
    """
    store = TaintStore()
    for node in nx.topological_sort(graph.g):
        if node in roots:
            store.put(root_record(node, roots[node]))
            continue
        creating = graph.g.nodes[node].get("operation_id")
        preds = sorted(graph.g.predecessors(node)) if lineage_aware else []
        if not preds:
            store.put(combine(node, [], creating_operation=creating, parent_ids=[]))
            continue
        edge_kinds = [graph.edge_source_kind(p, node) if observation_aware else "declared" for p in preds]
        lin = min(edge_kinds, key=LINEAGE_RANK.get)
        store.put(combine(node, [store.get(p) for p in preds], creating_operation=creating,
                          lineage_source=lin, parent_ids=preds))
    return store
