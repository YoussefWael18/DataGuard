"""Evidence and replay.

Two evidence formats coexist:
  * Legacy (v1): written by build_evidence(); no "approach" key. replay_evidence()
    re-runs the legacy detector. Existing files keep working unchanged.
  * Propagated (v2): written by build_propagated_evidence(); approach == "propagated".
    Stores canonical input metadata, policy/manifest hashes, the lineage, the
    runtime observations (each hashed), the inherited roots, the decision core,
    and the gate outcome. It never stores raw rows or raw SQL.

validate_replay() reports which parts changed: policy hash, lineage, observations,
operation metadata, or the result itself.
"""
from __future__ import annotations

from .lineage import LineageGraph
from .purpose_detector import check_operation, prepare_policy
from .purpose_taint import detect_propagated, effective_policy
from .runtime_lineage import observation_core_hash
from .utils import now_iso, sha256_obj

CORE_KEYS = ("classification", "decision", "triggered_rule", "rule_score", "affected_assets", "rules")
PROPAGATED_CORE_KEYS = ("classification", "decision", "triggered_rule", "rules", "reason", "affected_assets",
                        "restrictive_ancestor", "policy_path", "inherited_record_hash", "evidence_quality",
                        "lineage_source")
EVIDENCE_SCHEMA_V2 = "dataguard.evidence/2-propagated"


PROPAGATED_INPUT_KEYS = ("dataset_id", "dataset_sha256", "manifest", "policy", "effective_policy", "operation",
                         "columns", "lineage", "roots", "observation_status", "observations", "flags", "gate")


def structure_problems(evidence) -> list[str]:
    """Fail-closed structural check. A problem here means the evidence cannot be replayed at all."""
    if not isinstance(evidence, dict):
        return ["not a mapping"]
    problems = []
    for key in ("inputs", "result_core", "evidence_sha256"):
        if key not in evidence:
            problems.append(f"missing '{key}'")
    if problems:
        return problems
    inp, core = evidence["inputs"], evidence["result_core"]
    if not isinstance(inp, dict) or not isinstance(core, dict):
        return ["'inputs' and 'result_core' must be mappings"]
    if evidence.get("approach") == "propagated":
        problems += [f"inputs missing '{k}'" for k in PROPAGATED_INPUT_KEYS if k not in inp]
        problems += [f"result_core missing '{k}'" for k in ("decision", "classification") if k not in core]
    else:
        problems += [f"inputs missing '{k}'" for k in ("manifest", "policy", "operation", "columns", "lineage",
                                                        "registered_columns") if k not in inp]
        problems += [f"result_core missing '{k}'" for k in CORE_KEYS if k not in core]
    return problems


def _safe_replay(evidence: dict) -> dict:
    """replay_evidence that converts structural and computation errors into a closed failure."""
    problems = structure_problems(evidence)
    if problems:
        return {"integrity_ok": False, "match": False, "diffs": ["malformed_evidence"], "result": None,
                "problems": problems}
    try:
        return replay_evidence(evidence)
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        return {"integrity_ok": False, "match": False, "diffs": ["replay_error"], "result": None,
                "problems": [f"{type(exc).__name__}: {exc}"]}


# --------------------------------------------------------------------------
# legacy (v1), unchanged behaviour
# --------------------------------------------------------------------------
def build_evidence(result: dict, ctx, operation: dict, graph, columns, registered_columns, dataset_hash) -> dict:
    inputs = {
        "dataset_id": ctx.manifest["dataset_id"],
        "dataset_sha256": dataset_hash,
        "manifest": ctx.manifest,
        "policy": ctx.policy,
        "operation": operation,
        "columns": list(columns),
        "registered_columns": list(registered_columns) if registered_columns is not None else None,
        "lineage": graph.to_dict(include_timestamps=False) if graph is not None else None,
    }
    core = {k: result[k] for k in CORE_KEYS}
    digest = sha256_obj({"inputs": inputs, "result": core})
    return {
        "evidence_id": digest[:12],
        "evidence_sha256": digest,
        "created_at": now_iso(),
        "software": "dataguard-ai 1.0",
        "inputs": inputs,
        "result_core": core,
    }


def replay_evidence(evidence: dict) -> dict:
    """Re-run the decision from stored inputs; check integrity and that the result is identical."""
    if evidence.get("approach") == "propagated":
        return replay_propagated(evidence)
    inputs = evidence["inputs"]
    integrity_ok = sha256_obj({"inputs": inputs, "result": evidence["result_core"]}) == evidence["evidence_sha256"]
    ctx = prepare_policy(inputs["manifest"], inputs["policy"])
    graph = LineageGraph.from_dict(inputs["lineage"]) if inputs["lineage"] else None
    result = check_operation(ctx, inputs["operation"], graph, inputs["columns"], inputs["registered_columns"])
    new_core = {k: result[k] for k in CORE_KEYS}
    diffs = [k for k in CORE_KEYS if new_core[k] != evidence["result_core"][k]]
    return {"integrity_ok": integrity_ok, "match": not diffs, "diffs": diffs, "result": result}


# --------------------------------------------------------------------------
# propagated (v2)
# --------------------------------------------------------------------------
def build_propagated_evidence(result: dict, *, manifest: dict, policy: dict, operation: dict, graph: LineageGraph,
                              columns, registered_columns, dataset_hash, roots: dict, observation_status,
                              observations=(), input_meta: dict | None = None, gate: dict | None = None,
                              flags: dict | None = None, access: dict | None = None) -> dict:
    obs_clean = [{k: v for k, v in o.items() if k != "integrity_ok"} for o in observations]
    inputs = {
        "approach": "propagated",
        "dataset_id": manifest["dataset_id"],
        "dataset_sha256": dataset_hash,
        "input_meta": input_meta,
        "manifest": manifest,
        "policy": policy,
        "effective_policy": effective_policy(manifest, policy),
        "operation": operation,
        "columns": list(columns),
        "registered_columns": list(registered_columns) if registered_columns is not None else None,
        "lineage": graph.to_dict(include_timestamps=False),
        "roots": roots,
        "observation_status": observation_status,
        "observations": obs_clean,
        "observations_sha256": sha256_obj([o.get("observation_sha256") for o in obs_clean]),
        "flags": dict(flags or {}),
        "gate": dict(gate or {}),
        "access": dict(access or {}),
        "operation_status": result.get("operation_status"),
        "software": "DataGuard AI",
    }
    core = {k: result.get(k) for k in PROPAGATED_CORE_KEYS}
    digest = sha256_obj({"inputs": inputs, "result": core})
    return {
        "evidence_id": digest[:12],
        "evidence_sha256": digest,
        "created_at": now_iso(),
        "approach": "propagated",
        "schema": EVIDENCE_SCHEMA_V2,
        "inputs": inputs,
        "result_core": core,
    }


def replay_propagated(evidence: dict) -> dict:
    inp = evidence["inputs"]
    integrity_ok = sha256_obj({"inputs": inp, "result": evidence["result_core"]}) == evidence["evidence_sha256"]
    graph = LineageGraph.from_dict(inp["lineage"])
    result = detect_propagated(graph, inp["roots"], inp["operation"], observation_status=inp["observation_status"],
                               columns=inp["columns"], flags=inp["flags"] or None)
    new_core = {k: result.get(k) for k in PROPAGATED_CORE_KEYS}
    stored = evidence["result_core"]
    diffs = [k for k in PROPAGATED_CORE_KEYS if sha256_obj(new_core[k]) != sha256_obj(stored.get(k))]
    return {"integrity_ok": integrity_ok, "match": not diffs, "diffs": diffs, "result": result}


def validate_replay(evidence: dict, *, current_policy: dict | None = None, current_manifest: dict | None = None,
                    current_graph: LineageGraph | None = None, current_operation: dict | None = None,
                    current_observations: list | None = None, current_roots: dict | None = None) -> dict:
    """Replay plus explicit change checks. Each supplied 'current_*' is compared with what the evidence stored.

    These are integrity and replay checks based on unkeyed SHA-256 hashes. They detect that stored
    content no longer matches its recorded hash or that a supplied input differs from the recorded one.
    They do not establish who wrote the evidence (no signature or key is involved).

    current_roots: {root_dataset_id: {"manifest": ..., "policy": ...}}. Every contributing root is
    compared with its own stored effective-policy hash, so a multi-root run cannot hide a change
    in one of its datasets' policies.
    """
    problems = structure_problems(evidence)
    if problems:
        return {"ok": False, "changed": ["malformed_evidence"], "integrity_ok": False, "match": False,
                "diffs": [], "problems": problems}
    inp = evidence["inputs"]
    rep = _safe_replay(evidence)
    changed: list[str] = []
    if not rep["integrity_ok"]:
        changed.append("content_hash_mismatch")
    if not rep["match"]:
        changed.append("result_mismatch")
    stored_obs = inp.get("observations", []) if evidence.get("approach") == "propagated" else []
    if any(observation_core_hash(o) != o.get("observation_sha256") for o in stored_obs):
        changed.append("observation_hash_mismatch")
    if current_observations is not None:
        cur = {o["observation_id"]: observation_core_hash(o) for o in current_observations}
        old = {o["observation_id"]: o.get("observation_sha256") for o in stored_obs}
        if cur != old:
            changed.append("observation_changed")
    if current_policy is not None or current_manifest is not None:
        man = current_manifest or inp["manifest"]
        pol = current_policy or inp["policy"]
        if "effective_policy" in inp:
            if effective_policy(man, pol)["policy_hash"] != inp["effective_policy"]["policy_hash"]:
                changed.append("policy_hash_mismatch")
        elif sha256_obj(pol) != sha256_obj(inp["policy"]):
            changed.append("policy_hash_mismatch")
    if inp.get("operation_status") == "failed" and evidence["result_core"].get("decision") == "PASS":
        changed.append("failed_operation_marked_pass")
    if current_roots is not None:
        stored_roots = inp.get("roots") or {}
        for rid in sorted(set(stored_roots) | set(current_roots)):
            if rid not in current_roots:
                changed.append(f"root_missing:{rid}")
            elif rid not in stored_roots:
                changed.append(f"root_added:{rid}")
            else:
                cur = effective_policy(current_roots[rid]["manifest"], current_roots[rid]["policy"])
                if cur["policy_hash"] != stored_roots[rid]["policy_hash"]:
                    changed.append(f"root_policy_changed:{rid}")
    if current_graph is not None and sha256_obj(current_graph.to_dict(include_timestamps=False)) != sha256_obj(inp["lineage"]):
        changed.append("lineage_changed")
    if current_operation is not None and sha256_obj(current_operation) != sha256_obj(inp["operation"]):
        changed.append("operation_changed")
    return {"ok": not changed and rep["integrity_ok"] and rep["match"], "changed": changed,
            "integrity_ok": rep["integrity_ok"], "match": rep["match"], "diffs": rep["diffs"],
            "problems": rep.get("problems", [])}
