import json

import pandas as pd
import pytest

from src.data_generator import generate_customer_support_data, inject_quality_issues, save_raw
from src.evidence import replay_evidence
from src.manifest import ManifestError, load_yaml
from src.pipeline import MODES, clean_data, run_operation_work, run_pipeline


def _run(raw_csv, manifest, policy, scenario_ops, tmp_path, mode="full", **kw):
    return run_pipeline(raw_csv, manifest, policy, list(scenario_ops.values()), tmp_path, mode=mode, **{"evidence_mode": "legacy", **kw})


def test_three_main_scenarios(raw_csv, manifest, policy, scenario_ops, tmp_path):
    run = _run(raw_csv, manifest, policy, scenario_ops, tmp_path)
    got = {r["operation_id"]: (r["classification"], r["decision"]) for r in run["results"]}
    assert got == {
        "support_performance_report": ("COMPATIBLE", "PASS"),
        "advertising_model_training": ("INCOMPATIBLE", "FAIL"),
        "customer_segmentation_analysis": ("UNCLEAR", "WARN"),
    }
    by_op = {r["operation_id"]: r for r in run["results"]}
    assert by_op["advertising_model_training"]["affected_assets"] == ["customer_features", "advertising_model", "advertising_dashboard"]
    assert by_op["customer_segmentation_analysis"]["affected_assets"] == ["segmentation_features", "customer_segments", "segment_export"]
    assert by_op["support_performance_report"]["affected_assets"] == []


def test_outputs_are_written_and_replayable(raw_csv, manifest, policy, scenario_ops, tmp_path):
    run = _run(raw_csv, manifest, policy, scenario_ops, tmp_path)
    for op_id in scenario_ops:
        assert (tmp_path / "reports" / f"{op_id}.json").exists() and (tmp_path / "reports" / f"{op_id}.md").exists()
        ev = json.loads((tmp_path / "evidence" / f"{op_id}.json").read_text())
        assert replay_evidence(ev)["match"]
    assert (tmp_path / "graphs" / "lineage.json").exists() and (tmp_path / "reports" / "summary.md").exists()
    registry = json.loads((tmp_path / "registry.json").read_text())
    assert registry["customer_support_data"]["sha256"] == run["dataset_sha256"] and len(run["dataset_sha256"]) == 64


def test_step_records_have_inputs_and_outputs(raw_csv, manifest, policy, scenario_ops, tmp_path):
    run = _run(raw_csv, manifest, policy, scenario_ops, tmp_path)
    names = [s["step"] for s in run["steps"]]
    assert names[:2] == ["register_dataset", "clean_data"] and "build_features" in names and "publish" in names
    assert all("inputs" in s and "outputs" in s and s["timestamp"] for s in run["steps"])


def test_timing_stages_recorded(raw_csv, manifest, policy, scenario_ops, tmp_path):
    t = _run(raw_csv, manifest, policy, scenario_ops, tmp_path)["timings"]
    for stage in ("policy_evaluation", "detection", "lineage_build", "impact", "evidence", "report", "read_csv", "clean"):  # hash is computed inside read_csv since v4
        assert stage in t and t[stage] >= 0


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_runs_and_does_the_same_data_work(raw_csv, manifest, policy, scenario_ops, tmp_path, mode):
    run = _run(raw_csv, manifest, policy, scenario_ops, tmp_path, mode=mode)
    assert (tmp_path / "processed" / "advertising_model.json").exists()
    assert len(run["results"]) == (0 if mode == "none" else 3)
    assert (run["graph"] is None) == (mode in ("none", "rule_only"))
    assert (tmp_path / "evidence" / "advertising_model_training.json").exists() == (mode == "full")


def test_missing_lineage_flag_skips_recording(raw_csv, manifest, policy, scenario_ops, tmp_path):
    ops = [dict(o, record_lineage=False) if o["operation_id"] == "advertising_model_training" else o for o in scenario_ops.values()]
    run = run_pipeline(raw_csv, manifest, policy, ops, tmp_path, evidence_mode="legacy")
    r = next(x for x in run["results"] if x["operation_id"] == "advertising_model_training")
    assert r["lineage_available"] is False and r["decision"] == "FAIL" and r["affected_assets"] == ["advertising_model"]


def test_invalid_manifest_is_rejected(raw_csv, manifest, policy, scenario_ops, tmp_path):
    bad = dict(manifest, allowed_uses=[])
    with pytest.raises(ManifestError):
        _run(raw_csv, bad, policy, scenario_ops, tmp_path)
    with pytest.raises(ValueError):
        _run(raw_csv, manifest, policy, scenario_ops, tmp_path, mode="bogus")


def test_cleaning_handles_duplicates_and_missing_values():
    df = generate_customer_support_data(200, seed=3)
    dup, stats = clean_data(inject_quality_issues(df, "duplicates"))
    assert stats["duplicates_removed"] > 0 and len(dup) == 200
    miss, stats = clean_data(inject_quality_issues(df, "missing_values"))
    assert stats["missing_values_filled"] > 0 and not miss.isna().any().any()


def test_dirty_data_does_not_change_the_decision(manifest, policy, scenario_ops, tmp_path):
    base = generate_customer_support_data(200, seed=3)
    outcomes = []
    for i, kind in enumerate(("duplicates", "missing_values")):
        path = tmp_path / f"{kind}.csv"
        save_raw(inject_quality_issues(base, kind), path)
        run = run_pipeline(path, manifest, policy, list(scenario_ops.values()), tmp_path / f"w{i}", registered_columns=list(base.columns), evidence_mode="legacy")
        outcomes.append([(r["classification"], r["decision"]) for r in run["results"]])
    assert outcomes[0] == outcomes[1] == [("COMPATIBLE", "PASS"), ("INCOMPATIBLE", "FAIL"), ("UNCLEAR", "WARN")]


def test_operation_work_outputs(scenario_ops):
    df = generate_customer_support_data(300, seed=1)
    report = run_operation_work(df, scenario_ops["support_performance_report"])
    assert set(report["means"]) == {"response_time", "resolution_time", "satisfaction_score"} and "billing" in report["by_group"]["response_time"]
    model = run_operation_work(df, scenario_ops["advertising_model_training"])
    assert "intercept" in model["coefficients"]
    seg = run_operation_work(df, scenario_ops["customer_segmentation_analysis"])
    assert sum(seg["segments"].values()) == 300
    json.dumps([report, model, seg])  # must be JSON serialisable
    with pytest.raises(ValueError):
        run_operation_work(df, {"kind": "nonsense", "fields_used": []})


def test_scenarios_file_matches_brief(scenario_ops):
    assert set(scenario_ops) == {"support_performance_report", "advertising_model_training", "customer_segmentation_analysis"}
    assert not scenario_ops["customer_segmentation_analysis"]["operation_purpose"]
    assert isinstance(load_yaml, object) and isinstance(pd.DataFrame, object)
