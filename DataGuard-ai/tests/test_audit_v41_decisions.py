"""V4.1 regression tests for the decision path (audit findings A1 and A2).

A1: a restricted field used as the model target was not checked by the propagated or legacy detector.
A2: an input with no taint record was silently dropped, so a known allowed input could yield PASS.
"""
import copy
from pathlib import Path

import pandas as pd
import pytest

from src.gate import gate_outcome
from src.lineage import LineageGraph
from src.manifest import load_manifest
from src.operation import declared_target
from src.policy import load_policy
from src.purpose_detector import check_operation, prepare_policy
from src.purpose_taint import detect_propagated, effective_policy

BUNDLE = Path(__file__).resolve().parents[1] / "config" / "bundles" / "customer_support"
RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "customer_support_data.csv"


@pytest.fixture()
def setup():
    manifest = load_manifest(BUNDLE / "manifest.yaml")
    policy = load_policy(BUNDLE / "policy.yaml")
    columns = list(pd.read_csv(RAW, nrows=1).columns)
    return manifest, policy, columns


def graph_for(manifest):
    g = LineageGraph()
    ds = "raw_dataset"
    g.add_node(ds, "dataset", "raw", None)
    g.add_node("out1", "asset", "out", "op1")
    g.add_edge(ds, "out1", "op1")
    return g, ds


def allowed_purpose(manifest, policy):
    eff = effective_policy(manifest, policy)
    return eff["allowed"][0]


def op(purpose, inputs, *, fields=(), target=None, kind="report"):
    return {"operation_id": "op1", "dataset_id": "customer_support_data", "kind": kind,
            "operation_purpose": purpose, "fields_used": list(fields), "target": target,
            "output_asset": "out1", "inputs": inputs}


def rules_of(result):
    return [r["rule_id"] for r in result["rules"]]


# ---- A1: restricted targets -------------------------------------------------------------------

@pytest.mark.parametrize("restricted", ["email", "phone", "purchase_history"])
def test_restricted_target_warns_under_default_policy(setup, restricted):
    manifest, policy, _ = setup
    assert restricted in policy["restricted_fields"]
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds], fields=["age"], target=restricted),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "WARN", rules_of(r)
    assert "R4_RESTRICTED_FIELD" in rules_of(r)
    assert restricted in next(x for x in r["rules"] if x["rule_id"] == "R4_RESTRICTED_FIELD")["message"]


def test_restricted_target_fails_when_policy_says_fail(setup):
    manifest, policy, _ = setup
    policy = copy.deepcopy(policy)
    policy["field_violation_decision"] = "FAIL"
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds], fields=["age"], target="email"),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "FAIL"
    assert r["classification"] == "INCOMPATIBLE"


def test_restricted_target_fail_is_blocked_in_gate_mode(setup):
    manifest, policy, _ = setup
    policy = copy.deepcopy(policy)
    policy["field_violation_decision"] = "FAIL"
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds], fields=["age"], target="email"),
                          observation_status=None, columns=None, access=None)
    out = gate_outcome(r["decision"], "gate")
    assert out["blocked"] is True and out["output_created"] is False
    audit = gate_outcome(r["decision"], "audit")
    assert audit["blocked"] is False and audit["output_created"] is True


def test_model_default_target_is_checked_when_not_declared(setup):
    """A model operation with no declared target reads purchase_history (restricted). It must be checked."""
    manifest, policy, _ = setup
    assert declared_target({"kind": "model"}) == "purchase_history"
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds], fields=["age"], kind="model"),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "WARN"
    assert "purchase_history" in next(x for x in r["rules"] if x["rule_id"] == "R4_RESTRICTED_FIELD")["message"]


def test_declared_target_helper_rules():
    assert declared_target({"kind": "report"}) is None
    assert declared_target({"kind": "report", "target": "email"}) == "email"
    assert declared_target({"kind": "model", "target": "body_mass_g"}) == "body_mass_g"


def test_legacy_detector_also_checks_the_target(setup):
    manifest, policy, columns = setup
    ctx = prepare_policy(manifest, policy)
    o = {"operation_id": "op1", "dataset_id": manifest["dataset_id"], "kind": "model",
         "operation_purpose": allowed_purpose(manifest, policy), "fields_used": ["age"], "target": "email",
         "output_asset": "out1"}
    res = check_operation(ctx, o, None, columns, columns)
    assert res["decision"] == "WARN"
    assert "R4_RESTRICTED_FIELD" in rules_of(res)


def test_restricted_field_not_in_target_or_fields_still_passes(setup):
    """Control: the check only fires for restricted columns, so unrelated fields keep PASS."""
    manifest, policy, _ = setup
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds], fields=["age"], target="satisfaction_score"),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "PASS", rules_of(r)


# ---- A2: untracked contributors ---------------------------------------------------------------

def test_known_allowed_plus_untracked_input_is_not_pass(setup):
    manifest, policy, _ = setup
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds, "untracked_external_input"]),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "WARN", rules_of(r)
    msg = next(x for x in r["rules"] if x["rule_id"] == "R6_MISSING_LINEAGE")["message"]
    assert "untracked_external_input" in msg
    assert r["human_review_required"] is True


def test_all_inputs_untracked_is_not_pass(setup):
    manifest, policy, _ = setup
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), ["ghost_a", "ghost_b"]),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] != "PASS"


def test_forbidden_purpose_with_untracked_input_still_fails(setup):
    """Adding an untracked input must never weaken a FAIL that the known inputs already justify."""
    manifest, policy, _ = setup
    eff = effective_policy(manifest, policy)
    forbidden = eff["forbidden"][0]
    g, ds = graph_for(manifest)
    roots = {ds: eff}
    r = detect_propagated(g, roots, op(forbidden, [ds, "untracked_external_input"]),
                          observation_status=None, columns=None, access=None)
    assert r["decision"] == "FAIL"


def test_untracked_input_is_listed_in_the_result(setup):
    manifest, policy, _ = setup
    g, ds = graph_for(manifest)
    roots = {ds: effective_policy(manifest, policy)}
    r = detect_propagated(g, roots, op(allowed_purpose(manifest, policy), [ds, "untracked_external_input"]),
                          observation_status=None, columns=None, access=None)
    assert "untracked_external_input" in r["inputs"]
