"""Step records and the lineage graph built from them."""
from __future__ import annotations

from ..core.utils import now_iso
from ..lineage.graph import LineageGraph


def _step(name, operation_id, inputs, outputs, *, boundary=None, **extra) -> dict:
    return {"step": name, "operation_id": operation_id, "boundary": boundary, "inputs": list(inputs),
            "outputs": [{"id": i, "type": t, "description": d} for i, t, d in outputs],
            "timestamp": now_iso(), **extra}


def feature_asset(op: dict) -> str:
    return op.get("feature_asset") or f"{op['output_asset']}_features"


def base_steps(dataset_id: str, clean_stats: dict | None = None) -> list[dict]:
    cleaned = f"cleaned_{dataset_id}"
    return [
        _step("register_dataset", "register_dataset", [], [(dataset_id, "raw_dataset", "Raw customer support dataset")],
              boundary="register_dataset"),
        _step("clean_data", "clean_data", [dataset_id],
              [(cleaned, "cleaned_dataset", "Deduplicated dataset with missing values filled")],
              boundary="clean_data", **(clean_stats or {})),
    ]


def operation_steps(op: dict, dataset_id: str) -> list[dict]:
    """features (instrumented) -> output (instrumented) -> downstream consumers (declared only)."""
    op_id, out = op["operation_id"], op["output_asset"]
    feat = feature_asset(op)
    chain = op.get("downstream_chain")
    if chain is None:
        chain = [f"{out}_dashboard"]
    kind = op.get("kind", "report")
    steps = [
        _step("build_features", op_id, [f"cleaned_{dataset_id}"],
              [(feat, "feature_table", f"Feature table built from fields {op.get('fields_used', [])}")],
              boundary=f"{op_id}.features"),
        _step("run_operation", op_id, [feat], [(out, kind, f"Output of {op_id}")], boundary=f"{op_id}.run"),
    ]
    prev = out
    for i, asset in enumerate(chain):
        steps.append(_step("publish", op_id, [prev],
                           [(asset, "dashboard" if i == 0 else "export", f"Downstream consumer of {out}")],
                           boundary=None))
        prev = asset
    return steps


def build_lineage(steps: list[dict], provenance: dict | None = None, declared: dict | None = None) -> LineageGraph:
    """provenance maps boundary id -> provenance attributes. A step whose boundary is missing or
    not in provenance gets `declared` (or nothing, when no recorder was used: the v1 behaviour)."""
    graph = LineageGraph()
    for s in steps:
        if provenance is None:
            p = {}
        else:
            p = provenance.get(s.get("boundary")) or dict(declared or {})
        for o in s["outputs"]:
            graph.add_node(o["id"], o["type"], o["description"], s["operation_id"], s["timestamp"], **p)
        for i in s["inputs"]:
            for o in s["outputs"]:
                graph.add_edge(i, o["id"], s["operation_id"], **p)
    return graph


def provenance_for(corr: dict, run_id: str, *, failed: bool = False) -> dict:
    """Only a completed, high or medium confidence match counts as observed."""
    obs = corr.get("observation")
    if failed:
        return {"source_kind": "declared", "run_id": run_id, "status": "failed", "evidence_strength": "declared_metadata"}
    if corr["status"] == "matched" and obs is not None and corr.get("confidence") != "low" and obs.get("event") == "COMPLETE":
        return {"source_kind": "observed", "run_id": run_id, "status": obs.get("status"),
                "observed_at": obs.get("observed_at"), "evidence_strength": "observed_runtime"}
    return {"source_kind": "declared", "run_id": run_id, "evidence_strength": "declared_metadata"}
