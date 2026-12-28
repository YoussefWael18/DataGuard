"""The propagated detector: an operation's purpose against the policy inherited by its inputs.

Deterministic and offline. No AI model is consulted here (see dataguard.ai for the AI layer).
"""
from __future__ import annotations

from ..lineage.graph import LineageGraph
from ..operations.spec import KNOWN_KINDS
from ..policy.policy import forbidden_keyword_hit, normalize
from .ancestry import nearest_root, restrictive_sources
from .taint import build_taints, combine

SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}
DEFAULT_FLAGS = {"use_taint": True, "use_observation": True, "use_fields": True,
                 "use_lineage": True, "use_version": True}


def _rule(rule_id, severity, message):
    return {"rule_id": rule_id, "severity": severity, "message": message}


def detect_propagated(graph: LineageGraph, roots: dict, operation: dict, *,
                      observation_status: str | None = None, columns=None, flags: dict | None = None,
                      access: dict | None = None) -> dict:
    """Check an operation's declared purpose against the policy inherited by its inputs.

    observation_status: observed_complete | observed_failed | missing | declared_only |
    ambiguous | None (not checked). Unknown or unobserved evidence never yields PASS.
    access: {"columns": [...], "whole_frame": bool} recorded while the operation ran, or None when
    access was not recorded. Columns read but not declared (fields_used or the target) are reported.
    """
    fl = dict(DEFAULT_FLAGS)
    fl.update(flags or {})
    op_id = operation["operation_id"]
    out = operation["output_asset"]
    purpose = (operation.get("operation_purpose") or "").strip()
    term = normalize(purpose)
    fields = list(operation.get("fields_used") or [])
    inputs = list(operation.get("inputs") or [])
    if not inputs and out in graph.g:
        inputs = sorted(graph.g.predecessors(out))
    if fl["use_observation"] is False:
        observation_status = None

    store = build_taints(graph, roots, observation_aware=fl["use_observation"], lineage_aware=fl["use_lineage"])
    if fl["use_taint"]:
        recs = [r for r in (store.get(i) for i in inputs) if r is not None]
        inherited = combine(f"{out}::inherited", recs, creating_operation=op_id,
                            lineage_source="observed", parent_ids=inputs)
    else:
        root = next((r for r in (nearest_root(graph, i, roots) for i in inputs) if r), None)
        rec = store.get(root) if root else None
        inherited = rec if rec is not None else combine(f"{out}::inherited", [], parent_ids=inputs)

    rules: list[dict] = []
    fail_class = warn_class = False
    restrictive = None
    if not term:
        rules.append(_rule("R3_MISSING_PURPOSE", "WARN",
                           "No operation purpose was declared, so it cannot be checked against the inherited policy."))
        warn_class = True
    elif term in inherited.forbidden:
        hits = restrictive_sources(inherited, term)
        src = hits[0][0] if hits else None
        path = graph.get_lineage_path(src, out) if (src and out in graph.g) else []
        restrictive = {"source": src, "policy_hash": hits[0][1] if hits else None,
                       "path": path or [], "candidates": [s for s, _ in hits]}
        if src is not None and src not in inputs:
            rules.append(_rule("R1P_INHERITED_FORBIDDEN", "FAIL",
                               f"The purpose '{purpose}' is forbidden by the policy of '{src}', which this output "
                               "inherits through its lineage, not by the immediate input."))
        else:
            rules.append(_rule("R1_FORBIDDEN_PURPOSE", "FAIL",
                               f"The purpose '{purpose}' is listed as forbidden for the input data."))
        fail_class = True
    elif forbidden_keyword_hit(purpose, list(inherited.keywords)):
        kw = forbidden_keyword_hit(purpose, list(inherited.keywords))
        rules.append(_rule("R1B_FORBIDDEN_KEYWORD", "FAIL",
                           f"The purpose '{purpose}' contains the forbidden keyword '{kw}'."))
        fail_class = True
    elif term in inherited.allowed:
        rules.append(_rule("R2_ALLOWED_PURPOSE", "PASS",
                           f"The purpose '{purpose}' matches an approved use of every input."))
    else:
        rules.append(_rule("R3_UNRECOGNIZED_PURPOSE", "WARN",
                           f"The purpose '{purpose}' is not an approved use of every input, and it is not forbidden."))
        warn_class = True

    if fl["use_fields"]:
        restricted = set(inherited.restricted)
        used = [f for f in fields if f in restricted]
        if used:
            if inherited.field_decision == "FAIL":
                rules.append(_rule("R4_RESTRICTED_FIELD", "FAIL", f"Restricted fields used: {used}."))
                fail_class = True
            else:
                rules.append(_rule("R4_RESTRICTED_FIELD", "WARN", f"Restricted fields used: {used}."))
                warn_class = True
        if columns is not None:
            unknown_fields = [f for f in fields if f not in set(columns)]
            if unknown_fields:
                rules.append(_rule("R5_UNKNOWN_FIELD", "WARN",
                                   f"Fields not found in the data: {unknown_fields}."))
                warn_class = True

    undeclared: list = []
    if fl["use_fields"] and access is not None:
        target = operation.get("target")
        declared = set(fields) | ({target} if target else set())
        undeclared = sorted(set(access.get("columns", [])) - declared)
        restricted_hit = sorted(set(undeclared) & set(inherited.restricted))
        if restricted_hit:
            sev = "FAIL" if inherited.field_decision == "FAIL" else "WARN"
            rules.append(_rule("R12_UNDECLARED_RESTRICTED_FIELD", sev,
                               f"The code read restricted fields it did not declare: {restricted_hit}."))
            fail_class = fail_class or sev == "FAIL"
            warn_class = warn_class or sev == "WARN"
        elif undeclared:
            rules.append(_rule("R12_UNDECLARED_FIELD", "WARN",
                               f"The code read fields it did not declare: {undeclared}."))
            warn_class = True
        if access.get("whole_frame"):
            rules.append(_rule("R13_UNTRACKED_ACCESS", "WARN",
                               "The operation used whole-table access, so the columns it read cannot be fully recorded."))
            warn_class = True

    if inherited.unknown:
        rules.append(_rule("R6_MISSING_LINEAGE", "WARN",
                           "Lineage to the registered datasets is missing or unknown, so inherited restrictions "
                           "cannot be verified. This is not treated as permission."))
        warn_class = True

    if operation.get("kind") not in KNOWN_KINDS:
        rules.append(_rule("R9_UNKNOWN_OPERATION", "WARN",
                           "The operation type is unknown to this prototype, so its behaviour cannot be checked."))
        warn_class = True

    st = observation_status
    if st in ("observed_failed", "observed_incomplete"):
        rules.append(_rule("R11_FAILED_OBSERVATION", "WARN",
                           f"The runtime observation for this operation is '{st}'; the output cannot be confirmed."))
        warn_class = True
    elif st == "ambiguous":
        rules.append(_rule("R9_UNKNOWN_OPERATION", "WARN",
                           "The runtime observation matches more than one operation or is low confidence. "
                           "No candidate was chosen; a human must confirm the link."))
        warn_class = True
    elif st in ("missing", "declared_only"):
        rules.append(_rule("R10_UNOBSERVED_OUTPUT", "WARN",
                           "No runtime observation confirms this output; it is declared-only or missing."))
        warn_class = True
    elif st == "observed_complete" and fl["use_observation"] and inherited.lineage_source != "observed":
        rules.append(_rule("R10_UNOBSERVED_OUTPUT", "WARN",
                           "This operation was observed, but an input's lineage is only declared, not observed."))
        warn_class = True

    decision = max((r["severity"] for r in rules), key=SEVERITY.get, default="PASS")
    primary = next((r for r in rules if r["severity"] == decision), rules[0] if rules else None)
    classification = "INCOMPATIBLE" if fail_class else ("UNCLEAR" if warn_class else "COMPATIBLE")
    extras = [r["message"] for r in rules if r is not primary and r["severity"] != "PASS"]
    reason = (primary["message"] if primary else "No rule applied.") + (" " + " ".join(extras) if extras else "")

    if inherited.unknown:
        quality = "missing"
    elif inherited.lineage_source == "observed" and st == "observed_complete":
        quality = "observed"
    else:
        quality = "declared"

    if classification != "COMPATIBLE" and out in graph.g:
        affected = graph.get_affected_assets(op_id) or [out] + graph.get_downstream_assets(out)
    elif classification != "COMPATIBLE":
        affected = [out]
    else:
        affected = []

    return {
        "finding_id": f"F-{op_id}",
        "approach": "propagated",
        "operation_id": op_id,
        "dataset_ids": list(inherited.origin_datasets),
        "operation_purpose": purpose or None,
        "fields_used": fields,
        "inputs": inputs,
        "output_asset": out,
        "classification": classification,
        "decision": decision,
        "triggered_rule": primary["rule_id"] if primary else None,
        "rules": rules,
        "reason": reason,
        "restrictive_ancestor": restrictive,
        "policy_path": (restrictive or {}).get("path", []) if restrictive else [],
        "policy_versions": [list(p) for p in inherited.policy_versions],
        "inherited_record_hash": inherited.record_hash(),
        "lineage_source": inherited.lineage_source,
        "observation_status": observation_status,
        "evidence_quality": quality,
        "affected_assets": affected,
        "human_review_required": decision != "PASS",
        "access": access,
        "undeclared_fields": undeclared,
        "flags": fl,
    }
