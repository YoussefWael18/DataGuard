"""Stage 3 edge cases: malformed, failed and incomplete evidence; observed-edge accuracy; policy revocation."""
import copy
import json

import pytest

from src.evidence import validate_replay
from src.pipeline import run_pipeline
from src.purpose_taint import effective_policy
from src.runtime_lineage import RuntimeLineageRecorder
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def good_evidence(manifest, policy, scenario_ops, raw_csv, tmp_path):
    rec = RuntimeLineageRecorder(tmp_path / "o", run_id="ev-good")
    run_pipeline(raw_csv, manifest, policy, [scenario_ops["support_performance_report"]], tmp_path / "o",
                       mode="full", recorder=rec, evidence_mode="conservative")
    return json.loads((tmp_path / "o" / "evidence" / "support_performance_report.json").read_text())


# ---- malformed and incomplete evidence --------------------------------------------------------
@pytest.mark.parametrize("mutate", [
    lambda e: "not a dict",
    lambda e: {k: v for k, v in e.items() if k != "inputs"},
    lambda e: {k: v for k, v in e.items() if k != "result_core"},
    lambda e: {**e, "inputs": "text"},
    lambda e: {**e, "inputs": {k: v for k, v in e["inputs"].items() if k != "roots"}},
    lambda e: {**e, "result_core": {}},
    lambda e: {k: v for k, v in e.items() if k != "evidence_sha256"},
])
def test_malformed_evidence_fails_closed(good_evidence, mutate):
    bad = mutate(copy.deepcopy(good_evidence))
    vr = validate_replay(bad)
    assert vr["ok"] is False
    assert "malformed_evidence" in vr["changed"] or "content_hash_mismatch" in vr["changed"]


def test_truncated_json_is_not_parsed_into_a_pass(tmp_path, good_evidence):
    p = tmp_path / "e.json"
    p.write_text(json.dumps(good_evidence)[:200])
    with pytest.raises(json.JSONDecodeError):
        json.loads(p.read_text())  # callers must treat unreadable evidence as failure, never as PASS


def test_evidence_marking_failed_operation_as_pass_is_flagged(good_evidence):
    bad = copy.deepcopy(good_evidence)
    bad["inputs"]["operation_status"] = "failed"
    bad["result_core"]["decision"] = "PASS"
    vr = validate_replay(bad)
    assert "failed_operation_marked_pass" in vr["changed"] and vr["ok"] is False


def test_clean_evidence_replays_ok(good_evidence):
    assert validate_replay(good_evidence)["ok"] is True


# ---- observed-edge accuracy ----------------------------------------------------------------------
def test_observed_edges_only_for_completed_boundaries(manifest, policy, scenario_ops, raw_csv, tmp_path, monkeypatch):
    """Features boundary completes, run boundary fails. Only the completed boundary's edge may be observed."""
    import src.pipeline as pl
    op = dict(scenario_ops["support_performance_report"])
    op["kind"] = "report"

    def boom(df, op):
        raise RuntimeError("simulated failure inside the run boundary")
    monkeypatch.setattr(pl, "_compute_output", boom)
    rec = RuntimeLineageRecorder(tmp_path / "o", run_id="edge-1")
    run = run_pipeline(raw_csv, manifest, policy, [op], tmp_path / "o", mode="full", recorder=rec,
                       evidence_mode="conservative")
    edges = run["graph"].to_dict()["edges"]
    observed = {e["target"] for e in edges if e.get("source_kind") == "observed"}
    declared = {e["target"] for e in edges if e.get("source_kind") != "observed"}
    assert op["output_asset"] not in observed          # failed output: never observed
    assert op["output_asset"] in declared
    completed = {o["operation_id"] for o in run["observations"] if o["event"] == "COMPLETE"}
    assert "support_performance_report.features" in completed or any(c.endswith(".features") for c in completed)
    assert run["results"][0]["operation_status"] == "failed"


def test_each_operation_is_recorded_under_its_own_boundary(manifest, policy, scenario_ops, raw_csv, tmp_path):
    rec = RuntimeLineageRecorder(tmp_path / "o", run_id="edge-2")
    ops = list(scenario_ops.values())
    run = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "o", mode="full", recorder=rec,
                       evidence_mode="conservative")
    ids = {o["operation_id"] for o in run["observations"] if o["event"] == "COMPLETE"}
    for op in ops:
        assert f"{op['operation_id']}.features" in ids and f"{op['operation_id']}.run" in ids


# ---- policy replay: missing roots, revocation -----------------------------------------------------
def _two_root(manifest, policy):
    from tests.test_evidence_multiroot import _two_root_setup
    return _two_root_setup(manifest, policy)


def test_missing_root_is_detected_not_ignored(manifest, policy):
    ev, man_a, man_b, graph, op = _two_root(manifest, policy)
    vr = validate_replay(ev, current_roots={"customer_support_data": {"manifest": man_a, "policy": policy}})
    assert "root_missing:dataset_b" in vr["changed"] and vr["ok"] is False


def test_revocation_tightening_changes_the_decision(manifest, policy):
    """A policy that newly forbids the operation's purpose must produce a different replayed decision."""
    ev, man_a, man_b, graph, op = _two_root(manifest, policy)
    tighter = copy.deepcopy(policy)
    tighter["forbidden_uses_extra"] = ["reporting"]
    vr = validate_replay(ev, current_roots={
        "customer_support_data": {"manifest": man_a, "policy": tighter},
        "dataset_b": {"manifest": man_b, "policy": tighter}})
    assert vr["ok"] is False and any(c.startswith("root_policy_changed") for c in vr["changed"])


def test_policy_hash_is_stable_across_identical_inputs(manifest, policy):
    a = effective_policy(manifest, policy)["policy_hash"]
    b = effective_policy(copy.deepcopy(manifest), copy.deepcopy(policy))["policy_hash"]
    assert a == b
