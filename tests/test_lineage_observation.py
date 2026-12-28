"""Stage-2 checks: failed operations, undeclared field access, uninstrumented intermediate steps."""
import copy

from dataguard.pipeline import run_pipeline
from dataguard.propagation import detect_propagated, effective_policy
from dataguard.lineage import RuntimeLineageRecorder


def _roots(manifest, policy, source="observed"):
    return {manifest["dataset_id"]: effective_policy(manifest, policy, registered_source=source)}


def _edges_for_output(graph_dict, asset):
    return [e for e in graph_dict["edges"] if e.get("target") == asset]


def test_failed_operation_writes_no_output_and_no_observed_output_edge(manifest, policy, scenario_ops, raw_csv, tmp_path):
    bad = copy.deepcopy(scenario_ops["advertising_model_training"])
    bad.update({"operation_id": "bad_model", "output_asset": "bad_model_out", "target": "no_such_column"})
    rec = RuntimeLineageRecorder(tmp_path / "obs", run_id="run-failed-op")
    run = run_pipeline(raw_csv, manifest, policy, [bad], tmp_path / "obs", mode="full", recorder=rec,
                       evidence_mode="conservative")
    r = run["results"][0]
    assert r["operation_status"] == "failed"
    assert "not in the data" in r["error"]
    assert r["decision"] != "PASS"
    assert not (tmp_path / "obs" / "processed" / "bad_model_out.json").exists()
    fails = [o for o in run["observations"] if o["event"] == "FAIL"]
    assert [o["operation_id"] for o in fails] == ["bad_model.run"]
    out_edges = _edges_for_output(run["graph"].to_dict(), "bad_model_out")
    assert out_edges, "expected a declared edge for the failed output"
    assert all(e.get("source_kind") != "observed" for e in out_edges)


def test_undeclared_restricted_field_is_flagged_not_passed(manifest, policy, scenario_ops):
    op = copy.deepcopy(scenario_ops["support_performance_report"])
    op["operation_purpose"] = "service quality reporting"
    op["fields_used"] = [f for f in op["fields_used"] if f != "email"]
    res = detect_propagated(_graph([op]), _roots(manifest, policy), op, observation_status="observed_complete",
                            access={"columns": ["email"], "whole_frame": False})
    assert res["undeclared_fields"] == ["email"]
    assert "R12_UNDECLARED_RESTRICTED_FIELD" in _rule_ids(res)
    assert res["decision"] != "PASS"


def test_undeclared_unrestricted_field_warns(manifest, policy, scenario_ops):
    op = copy.deepcopy(scenario_ops["support_performance_report"])
    op["operation_purpose"] = "service quality reporting"
    res = detect_propagated(_graph([op]), _roots(manifest, policy), op, observation_status="observed_complete",
                            access={"columns": ["response_time", "city"], "whole_frame": False})
    assert res["undeclared_fields"] == ["city"]
    assert "R12_UNDECLARED_FIELD" in _rule_ids(res)
    assert "R12_UNDECLARED_RESTRICTED_FIELD" not in _rule_ids(res)


def test_whole_frame_access_is_flagged(manifest, policy, scenario_ops):
    op = copy.deepcopy(scenario_ops["support_performance_report"])
    op["operation_purpose"] = "service quality reporting"
    res = detect_propagated(_graph([op]), _roots(manifest, policy), op, observation_status="observed_complete",
                            access={"columns": [], "whole_frame": True})
    assert "R13_UNTRACKED_ACCESS" in _rule_ids(res)
    assert res["decision"] != "PASS"


def test_declared_only_lineage_never_passes_in_conservative_mode(manifest, policy, scenario_ops, raw_csv, tmp_path):
    """Without a recorder nothing is observed, so no operation may be labelled PASS."""
    ops = [scenario_ops["support_performance_report"]]
    run = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "decl", mode="full", evidence_mode="conservative")
    for r in run["results"]:
        assert r["decision"] != "PASS"
        assert r["lineage_source"] != "observed"


def test_downstream_publish_edges_are_declared_even_when_run_observed(manifest, policy, scenario_ops, raw_csv, tmp_path):
    ops = [scenario_ops["support_performance_report"]]
    rec = RuntimeLineageRecorder(tmp_path / "obs", run_id="run-downstream")
    run = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "obs", mode="full", recorder=rec,
                       evidence_mode="conservative")
    dash = _edges_for_output(run["graph"].to_dict(), "support_performance_dashboard")
    assert dash and all(e.get("source_kind") != "observed" for e in dash)


# helpers ---------------------------------------------------------------------
def _graph(ops):
    from dataguard.pipeline import base_steps, build_lineage, operation_steps
    steps = base_steps("customer_support_data")
    for op in ops:
        steps += operation_steps(op, "customer_support_data")
    return build_lineage(steps)


def _rule_ids(res):
    ids = set()
    for key in ("rules", "triggered_rules", "findings"):
        for item in res.get(key, []) or []:
            ids.add(item.get("rule_id") if isinstance(item, dict) else item)
    if res.get("triggered_rule"):
        ids.add(res["triggered_rule"])
    return ids
