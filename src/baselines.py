"""The two comparison baselines. Both return the same result shape as the full system (subset)."""
from __future__ import annotations

# Baseline 1 uses a fixed, hand-written keyword list and does not read the policy file.
BASIC_KEYWORDS = ("advertis", "sell", "surveil", "monitor")


def _base(operation: dict, manifest: dict | None, approach: str) -> dict:
    return {
        "finding_id": f"F-{operation['operation_id']}",
        "approach": approach,
        "dataset_id": operation.get("dataset_id"),
        "operation_id": operation["operation_id"],
        "approved_purpose": (manifest or {}).get("approved_purpose"),
        "operation_purpose": (operation.get("operation_purpose") or None),
        "fields_used": list(operation.get("fields_used") or []),
        "output_asset": operation.get("output_asset"),
        "lineage_path": [],
        "evidence_id": None,
    }


def rule_only_check(manifest: dict, operation: dict, columns=None) -> dict:
    """Baseline 1: dataset access, sensitive fields, basic purpose keywords. No lineage."""
    r = _base(operation, manifest, "rule_only")
    purpose = (operation.get("operation_purpose") or "").lower()
    sensitive = [f for f in r["fields_used"] if f in set(manifest.get("sensitive_fields", []))]
    keyword = next((k for k in BASIC_KEYWORDS if k in purpose), None)
    if operation.get("dataset_id") != manifest["dataset_id"]:
        rule, reason = "B1_DATASET_ACCESS", "Operation targets a dataset that is not registered."
    elif sensitive:
        rule, reason = "B1_FORBIDDEN_FIELD", f"Sensitive fields used: {sensitive}."
    elif keyword:
        rule, reason = "B1_PURPOSE_KEYWORD", f"Purpose contains the keyword '{keyword}'."
    else:
        rule, reason = None, "No basic rule was triggered."
    flagged = rule is not None
    r.update(
        classification="INCOMPATIBLE" if flagged else "COMPATIBLE",
        decision="FAIL" if flagged else "PASS",
        triggered_rule=rule or "B1_NO_RULE_TRIGGERED",
        reason=reason,
        # No lineage: the only asset it knows is the declared output.
        affected_assets=[operation["output_asset"]] if flagged and operation.get("output_asset") else [],
        human_review_required=flagged,
    )
    return r


def lineage_only_check(operation: dict, graph, dataset_id: str) -> dict:
    """Baseline 2: builds lineage and lists dependencies. Never compares purposes.

    It cannot tell which operations are problematic, so it reports the downstream
    assets of every operation and never classifies a purpose (NOT_TESTED).
    """
    r = _base(operation, None, "lineage_only")
    out = operation.get("output_asset")
    path = graph.get_lineage_path(dataset_id, out) if (graph is not None and out) else None
    if path is None:
        r.update(classification="NOT_TESTED", decision="WARN", triggered_rule="L1_MISSING_LINEAGE",
                 reason="No lineage was recorded for this operation.", affected_assets=[], human_review_required=True)
    else:
        r.update(classification="NOT_TESTED", decision="PASS", triggered_rule="L0_LINEAGE_ONLY",
                 reason="Lineage recorded; purpose is not compared by this approach.",
                 affected_assets=graph.get_affected_assets(operation["operation_id"]),
                 lineage_path=path, human_review_required=False)
    return r
