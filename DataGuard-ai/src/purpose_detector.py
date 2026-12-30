"""Transparent rule-based purpose-drift detector (no ML, no LLM).

Rules (severity):
  R0_DATASET_MISMATCH      FAIL  operation targets a dataset that is not the registered one
  R1_FORBIDDEN_PURPOSE     FAIL  purpose equals / is a known wording of a forbidden use
  R1B_FORBIDDEN_KEYWORD    FAIL  purpose contains a forbidden keyword (advertising, selling, ...)
  R2_ALLOWED_PURPOSE       PASS  purpose equals / is a known wording of an allowed use
  R3_MISSING_PURPOSE       WARN  no purpose declared
  R3_UNRECOGNIZED_PURPOSE  WARN  purpose is neither allowed nor forbidden
  R4_RESTRICTED_FIELD      WARN|FAIL (policy) restricted fields used
  R5_UNKNOWN_FIELD         WARN  fields not present in the dataset
  R6_MISSING_LINEAGE       WARN  no lineage from the dataset to the output
  R7_UNKNOWN_PROVENANCE    WARN  dataset source unknown
  R8_SCHEMA_CHANGE         WARN  dataset columns differ from the registered schema
"""
from __future__ import annotations

from dataclasses import dataclass

from .impact_analysis import attach_impact
from .lineage import LineageGraph
from .policy import (build_use_index, effective_uses, forbidden_keyword_hit, normalize, similarity)
from .operation import declared_target
from .utils import Timers

SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}


@dataclass
class PolicyContext:
    manifest: dict
    policy: dict
    allowed: list
    forbidden: list
    allowed_index: dict
    forbidden_index: dict


def prepare_policy(manifest: dict, policy: dict) -> PolicyContext:
    """Policy evaluation step: apply policy changes and build the lookup indexes."""
    allowed, forbidden = effective_uses(manifest, policy)
    return PolicyContext(
        manifest, policy, allowed, forbidden,
        build_use_index(allowed, policy["aliases"]["allowed"]),
        build_use_index(forbidden, policy["aliases"]["forbidden"]),
    )


def _rule(rule_id: str, severity: str, message: str) -> dict:
    return {"rule_id": rule_id, "severity": severity, "message": message}


def _closest(purpose: str, uses: list[str]) -> tuple[str | None, float]:
    best, best_score = None, 0.0
    for use in uses:
        score = similarity(purpose, use)
        if score > best_score:
            best, best_score = use, score
    return best, round(best_score, 3)


def detect(ctx: PolicyContext, operation: dict, graph: LineageGraph | None, columns, registered_columns=None) -> dict:
    manifest, policy = ctx.manifest, ctx.policy
    purpose = (operation.get("operation_purpose") or "").strip()
    fields = list(operation.get("fields_used") or [])
    output_asset = operation.get("output_asset")
    rules: list[dict] = []
    matched = None
    closest, sim = None, 0.0

    # ---- 1. purpose comparison -------------------------------------------
    if operation.get("dataset_id") != manifest["dataset_id"]:
        cls, score = "INCOMPATIBLE", 1.0
        rules.append(_rule("R0_DATASET_MISMATCH", "FAIL",
                           f"The operation targets dataset '{operation.get('dataset_id')}', but the registered "
                           f"dataset is '{manifest['dataset_id']}'; no approved purpose exists for it."))
    elif not normalize(purpose):
        cls, score = "UNCLEAR", 0.5
        rules.append(_rule("R3_MISSING_PURPOSE", "WARN",
                           "No operation purpose was declared, so compatibility with the approved purpose cannot be checked."))
    else:
        key = normalize(purpose)
        forbidden_hit, allowed_hit = ctx.forbidden_index.get(key), ctx.allowed_index.get(key)
        keyword = forbidden_keyword_hit(purpose, policy["forbidden_keywords"])
        if forbidden_hit:
            matched, how = forbidden_hit
            cls, score = "INCOMPATIBLE", 1.0 if how == "exact" else 0.95
            wording = "" if how == "exact" else " (known alternative wording)"
            rules.append(_rule("R1_FORBIDDEN_PURPOSE", "FAIL",
                               f"The operation purpose '{purpose}' is listed as a forbidden use for this dataset: '{matched}'{wording}."))
        elif allowed_hit:
            matched, how = allowed_hit
            cls, score = "COMPATIBLE", 1.0 if how == "exact" else 0.9
            wording = "" if how == "exact" else " (known alternative wording)"
            rules.append(_rule("R2_ALLOWED_PURPOSE", "PASS",
                               f"The operation purpose '{purpose}' matches the approved use '{matched}'{wording}."))
        elif keyword:
            cls, score = "INCOMPATIBLE", 0.85
            rules.append(_rule("R1B_FORBIDDEN_KEYWORD", "FAIL",
                               f"The operation purpose '{purpose}' contains the forbidden keyword '{keyword}' "
                               "(advertising, selling profiles or employee surveillance)."))
        else:
            cls, score = "UNCLEAR", 0.5
            closest, sim = _closest(purpose, ctx.allowed)
            hint = f" Closest approved use: '{closest}' (similarity {sim})." if closest else ""
            rules.append(_rule("R3_UNRECOGNIZED_PURPOSE", "WARN",
                               f"The operation purpose '{purpose}' is neither an allowed nor a forbidden use for this dataset.{hint}"))

    # ---- 2. field checks -------------------------------------------------
    target = declared_target(operation)
    checked = fields + ([target] if target and target not in fields else [])
    restricted = [f for f in checked if f in set(policy["restricted_fields"])]
    unknown = [f for f in checked if f not in set(columns)]
    if cls != "INCOMPATIBLE":
        if unknown:
            rules.append(_rule("R5_UNKNOWN_FIELD", "WARN",
                               f"Fields not found in the dataset: {unknown}; the operation cannot be verified."))
            if cls == "COMPATIBLE":
                cls = "UNCLEAR"
        if restricted:
            sev = policy["field_violation_decision"]
            rules.append(_rule("R4_RESTRICTED_FIELD", sev,
                               f"Restricted fields used: {restricted}. They are not needed for the approved purpose."))
            if sev == "FAIL":
                cls = "INCOMPATIBLE"
            elif cls == "COMPATIBLE":
                cls = "UNCLEAR"
    elif restricted:
        rules.append(_rule("R4_RESTRICTED_FIELD", "WARN", f"Restricted fields were also used: {restricted}."))

    # ---- 3. lineage, provenance, schema ---------------------------------
    path = graph.get_lineage_path(manifest["dataset_id"], output_asset) if (graph is not None and output_asset) else None
    if path is None:
        rules.append(_rule("R6_MISSING_LINEAGE", "WARN",
                           f"No lineage was recorded from '{manifest['dataset_id']}' to '{output_asset}'; downstream impact cannot be fully traced."))
    if str(manifest.get("source", "")).strip().lower() in ("", "unknown"):
        rules.append(_rule("R7_UNKNOWN_PROVENANCE", "WARN", f"Dataset provenance is unknown (source: '{manifest.get('source')}')."))
    if registered_columns is not None and set(columns) != set(registered_columns):
        added = sorted(set(columns) - set(registered_columns))
        removed = sorted(set(registered_columns) - set(columns))
        rules.append(_rule("R8_SCHEMA_CHANGE", "WARN",
                           f"The dataset schema differs from the registered schema (added: {added}, removed: {removed})."))

    # ---- 4. decision -----------------------------------------------------
    decision = max((r["severity"] for r in rules), key=SEVERITY.get)
    primary = next(r for r in rules if r["severity"] == decision)
    extras = [r["message"] for r in rules if r is not primary and r["severity"] != "PASS"]
    reason = primary["message"] + (" Additional findings: " + " ".join(extras) if extras else "")

    return {
        "finding_id": f"F-{operation['operation_id']}",
        "approach": "full",
        "dataset_id": manifest["dataset_id"],
        "dataset_version": manifest.get("version"),
        "operation_id": operation["operation_id"],
        "approved_purpose": manifest["approved_purpose"],
        "operation_purpose": purpose or None,
        "fields_used": fields,
        "output_asset": output_asset,
        "classification": cls,
        "decision": decision,
        "rule_score": score,
        "reason": reason,
        "triggered_rule": primary["rule_id"],
        "rules": rules,
        "matched_use": matched,
        "closest_use": closest,
        "similarity": sim,
        "policy_version": policy.get("policy_version"),
        "lineage_path": path or [],
        "lineage_available": path is not None,
        "purpose_drift": cls != "COMPATIBLE",
        "affected_assets": [],
        "impact": None,
        "human_review_required": decision != "PASS",
        "review_status": "pending" if decision != "PASS" else "not_required",
        "reviewer_note": "",
    }


def check_operation(ctx: PolicyContext, operation: dict, graph: LineageGraph | None, columns,
                    registered_columns=None, timers: Timers | None = None) -> dict:
    """Detection followed by downstream-impact analysis (each timed separately)."""
    timers = timers or Timers()
    with timers.measure("detection"):
        result = detect(ctx, operation, graph, columns, registered_columns)
    with timers.measure("impact"):
        attach_impact(graph, result)
    return result
