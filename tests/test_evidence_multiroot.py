"""Stage 3: multi-root evidence replay and the wording of integrity checks."""
import copy

from dataguard.evidence.records import build_propagated_evidence, validate_replay
from dataguard.pipeline import build_lineage
from dataguard.propagation import detect_propagated, effective_policy


def _two_root_setup(manifest, policy):
    man_a = copy.deepcopy(manifest)
    man_b = copy.deepcopy(manifest)
    man_b["dataset_id"] = "dataset_b"
    steps = [{"operation_id": "register", "timestamp": "t", "inputs": [],
              "outputs": [{"id": "customer_support_data", "type": "raw", "description": "a"},
                          {"id": "dataset_b", "type": "raw", "description": "b"}]},
             {"operation_id": "join", "timestamp": "t", "inputs": ["customer_support_data", "dataset_b"],
              "outputs": [{"id": "joined", "type": "table", "description": "join of two datasets"}]}]
    graph = build_lineage(steps)
    roots = {
        "customer_support_data": effective_policy(man_a, policy, registered_source="declared"),
        "dataset_b": effective_policy(man_b, policy, registered_source="declared"),
    }
    op = {"operation_id": "report_x", "kind": "report", "output_asset": "report_out",
          "operation_purpose": "reporting", "inputs": ["joined"], "fields_used": []}
    result = detect_propagated(graph, roots, op, observation_status="declared_only", columns=["a"])
    ev = build_propagated_evidence(result, manifest=man_a, policy=policy, operation=op, graph=graph,
                                   columns=["a"], registered_columns=["a"], dataset_hash="0" * 64,
                                   roots=roots, observation_status="declared_only")
    return ev, man_a, man_b, graph, op


def test_both_roots_are_recorded_and_unchanged_replay_is_ok(manifest, policy):
    ev, man_a, man_b, graph, op = _two_root_setup(manifest, policy)
    assert set(ev["inputs"]["roots"]) == {"customer_support_data", "dataset_b"}
    vr = validate_replay(ev, current_roots={
        "customer_support_data": {"manifest": man_a, "policy": policy},
        "dataset_b": {"manifest": man_b, "policy": policy}})
    assert vr["ok"], vr["changed"]


def test_change_in_second_root_policy_is_detected(manifest, policy):
    ev, man_a, man_b, graph, op = _two_root_setup(manifest, policy)
    changed_policy = copy.deepcopy(policy)
    changed_policy["forbidden_uses_extra"] = ["reporting"]  # only dataset_b receives this policy
    vr = validate_replay(ev, current_roots={
        "customer_support_data": {"manifest": man_a, "policy": policy},
        "dataset_b": {"manifest": man_b, "policy": changed_policy}})
    assert "root_policy_changed:dataset_b" in vr["changed"]
    assert "root_policy_changed:customer_support_data" not in vr["changed"]  # unchanged root not flagged


def test_missing_or_extra_root_is_detected(manifest, policy):
    ev, man_a, man_b, graph, op = _two_root_setup(manifest, policy)
    vr = validate_replay(ev, current_roots={"customer_support_data": {"manifest": man_a, "policy": policy}})
    assert "root_missing:dataset_b" in vr["changed"]


def test_content_hash_mismatch_is_named_as_hash_not_authenticity(manifest, policy):
    ev, *_ = _two_root_setup(manifest, policy)
    ev = copy.deepcopy(ev)
    ev["result_core"]["decision"] = "FAIL" if ev["result_core"]["decision"] != "FAIL" else "PASS"
    vr = validate_replay(ev)
    assert "content_hash_mismatch" in vr["changed"]
    assert "tampered" not in " ".join(vr["changed"])
