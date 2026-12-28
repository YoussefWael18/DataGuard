from pathlib import Path

import pytest

from dataguard.evaluation.regression import (APPROACHES, approach_metrics, binary, efficiency_benchmark, evaluate_cases,
                            load_cases, truth_affected, build_report)

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "data" / "scenarios" / "eval_cases.yaml"


def test_ground_truth_file_is_well_formed():
    cases = load_cases(CASES)
    assert len(cases) == 30
    assert len({c["id"] for c in cases}) == 30
    groups = {c["group"] for c in cases}
    # every category the brief asks for is represented
    for required in ("compatible", "incompatible", "unclear", "missing_purpose", "forbidden_field",
                     "missing_lineage", "unknown_provenance", "policy_change", "schema_change",
                     "duplicated_data", "missing_values", "different_wording"):
        assert required in groups, required


def test_load_cases_rejects_bad_labels(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("cases:\n  - id: X1\n    group: g\n    purpose: p\n    kind: report\n    fields: []\n"
                 "    expected_classification: MAYBE\n    expected_decision: PASS\n"
                 "    expected_affected: none\n    truth: t\n")
    with pytest.raises(ValueError):
        load_cases(p)


def test_truth_affected_modes():
    assert truth_affected({"id": "A1", "expected_affected": "none"}) == []
    assert truth_affected({"id": "A1", "expected_affected": None}) is None
    assert truth_affected({"id": "A1", "expected_affected": "chain"}) == ["a1_out_features", "a1_out", "a1_out_dashboard"]


def test_binary_metrics_hand_example():
    pairs = [(True, True), (True, False), (False, True), (False, False), (False, False)]
    m = binary(pairs)
    assert (m["tp"], m["fp"], m["tn"], m["fn"]) == (1, 1, 2, 1)
    assert m["precision"] == 0.5 and m["recall"] == 0.5 and m["f1"] == 0.5
    assert m["accuracy"] == 0.6
    assert m["false_positive_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert m["false_negative_rate"] == 0.5


def test_binary_metrics_undefined_cases():
    m = binary([(True, False), (False, False)])  # no positive predictions
    assert m["precision"] is None and m["f1"] is None and m["recall"] == 0.0


def _row(expected_cls, expected_dec, pred_cls, pred_dec, truth=None, pred_assets=()):
    res = {"classification": pred_cls, "decision": pred_dec, "triggered_rule": "R", "affected_assets": list(pred_assets),
           "reason": "x", "rule_count": 1}
    return {"case_id": "T", "group": "g", "purpose": "p", "description": "", "expected_classification": expected_cls,
            "expected_decision": expected_dec, "truth_affected": truth, "full": res, "rule_only": res, "lineage_only": res}


def test_approach_metrics_false_allow_and_impact():
    rows = [
        _row("INCOMPATIBLE", "FAIL", "INCOMPATIBLE", "FAIL", truth=["a", "b"], pred_assets=["a", "b"]),
        _row("INCOMPATIBLE", "FAIL", "COMPATIBLE", "PASS", truth=["a", "b"], pred_assets=[]),
        _row("COMPATIBLE", "PASS", "COMPATIBLE", "PASS", truth=[], pred_assets=[]),
        _row("COMPATIBLE", "PASS", "UNCLEAR", "WARN", truth=[], pred_assets=[]),
    ]
    m = approach_metrics(rows, "full")
    assert m["false_allow_count"] == 1 and m["false_allow_rate"] == 0.5
    assert m["false_alarm_rate_expected_pass"] == 0.5
    assert m["decision_accuracy"] == 0.5  # rows 1 and 3 match; rows 2 and 4 do not
    assert m["impact_exact_match_rate"] == 0.75  # rows 1, 3, 4 exact; row 2 misses both assets
    assert m["impact_asset_recall"] == 0.5 and m["impact_asset_precision"] == 1.0


def test_evaluation_on_small_subset(raw_csv, manifest, policy, tmp_path):
    cases = [c for c in load_cases(CASES) if c.get("data", "base") == "base" and c["id"] in ("C01", "I01", "U01")]
    env = {"base_csv": raw_csv, "dirty": {}, "base_columns": None, "manifest": manifest, "policy": policy,
           "dataset_id": manifest["dataset_id"]}
    import pandas as pd
    env["base_columns"] = list(pd.read_csv(raw_csv).columns)
    rows, replay = evaluate_cases(cases, env)
    assert [r["case_id"] for r in rows] == ["C01", "I01", "U01"]
    assert all(a in rows[0] for a in APPROACHES)
    assert replay["count"] == 3 and replay["matches"] == 3 and replay["integrity_ok"] == 3
    by_id = {r["case_id"]: r for r in rows}
    assert by_id["I01"]["full"]["decision"] == "FAIL"
    assert by_id["I01"]["lineage_only"]["decision"] == "PASS"  # lineage-only never compares purposes


def test_efficiency_benchmark_structure(tmp_path):
    out = efficiency_benchmark(ROOT, sizes=(200,), repeats=1)
    block = out["200"]
    assert set(block["modes"]) == {"none", "rule_only", "lineage_only", "full"}
    assert block["modes"]["none"]["overhead_pct"] is None
    assert "overhead_pct" in block["modes"]["full"] and "metadata_bytes" in block["modes"]["full"]
    assert block["modes"]["full"]["peak_python_memory_bytes"] > 0


def test_report_generation_contains_key_sections(raw_csv, manifest, policy):
    import pandas as pd
    cases = [c for c in load_cases(CASES) if c["id"] in ("C01", "I01")]
    env = {"base_csv": raw_csv, "dirty": {}, "base_columns": list(pd.read_csv(raw_csv).columns),
           "manifest": manifest, "policy": policy, "dataset_id": manifest["dataset_id"]}
    rows, replay = evaluate_cases(cases, env)
    metrics = {a: approach_metrics(rows, a) for a in APPROACHES}
    eff = {"200": {"modes": {m: {"median_total_s": 0.1, "overhead_pct": 0.0 if m != "none" else None,
                                  "stage_median_s": {}, "peak_python_memory_bytes": 1000}
                             for m in ("none", "rule_only", "lineage_only", "full")}}}
    eff["200"]["modes"]["full"]["metadata_bytes"] = 2048
    eff["200"]["modes"]["full"]["dataguard_stage_median_s"] = 0.001
    eff["200"]["modes"]["full"]["attributed_overhead_pct"] = 1.0
    meta = {"generated_at": "t", "ground_truth_sha256": "h", "python": "3", "pandas": "2", "numpy": "2"}
    md = build_report(metrics, rows, eff, replay, meta)
    for section in ("## Effectiveness", "## Efficiency", "## Replay", "## Limitations of this evaluation", "## Per-case results"):
        assert section in md
