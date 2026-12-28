"""Downstream-impact analysis on top of the lineage graph."""
from __future__ import annotations

from ..lineage.graph import LineageGraph


def get_affected_assets(graph: LineageGraph | None, finding: dict) -> list[str]:
    """Assets affected by a finding. Compatible operations affect nothing.

    If no lineage was recorded for the operation, the only known asset is the
    declared output asset (and the report says lineage is missing).
    """
    if finding.get("classification") == "COMPATIBLE":
        return []
    op_id = finding["operation_id"]
    if graph is not None and graph.assets_created_by(op_id):
        return graph.get_affected_assets(op_id)
    out = finding.get("output_asset")
    return [out] if out else []


def impact_report(graph: LineageGraph | None, finding: dict) -> dict:
    affected = list(finding.get("affected_assets", []))
    output = finding.get("output_asset")
    dataset = finding["dataset_id"]
    traced = graph is not None and bool(graph.assets_created_by(finding["operation_id"]))
    additional = graph.get_downstream_assets(output) if traced and output else []
    intermediate = [a for a in affected if a != output and a not in additional]
    paths = []
    if traced:
        leaves = [a for a in affected if not any(s in affected for s in graph.direct_downstream(a))]
        paths = [p for p in (graph.get_lineage_path(dataset, leaf) for leaf in leaves) if p]
    return {
        "original_dataset": dataset,
        "operation": finding["operation_id"],
        "fields_used": list(finding.get("fields_used", [])),
        "intermediate_assets": intermediate,
        "direct_output": output,
        "additional_downstream": additional,
        "full_lineage_paths": paths,
        "lineage_traced": traced,
        "reason": finding.get("reason", ""),
    }


def attach_impact(graph: LineageGraph | None, finding: dict) -> dict:
    finding["affected_assets"] = get_affected_assets(graph, finding)
    finding["impact"] = impact_report(graph, finding) if finding["affected_assets"] else None
    return finding
