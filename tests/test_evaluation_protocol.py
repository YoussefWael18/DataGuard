"""Stage 6 guarantees: seeds, interval method, comparators, latency and review burden."""
import json

import dataguard.evaluation.heldout_protocol as jp
import dataguard.evaluation.heldout as je


def _digests(split):
    return [c["case_sha256"] for c in jp.generate_split(split)]


def test_version_label_does_not_change_generated_cases(monkeypatch):
    base = _digests("dev")
    monkeypatch.setattr(jp, "GENERATOR_VERSION", "journal-gen/9.9-label-only")
    assert _digests("dev") == base  # seeds are fixed; only the manifest label changes


def test_split_seeds_are_fixed():
    assert jp.SPLIT_SEEDS == {"dev": 1101, "validation": 2202, "final_heldout": 3303}


def test_manifest_records_version_and_families():
    m = jp.build_manifest()
    assert m["generator_version"] == "journal-gen/1.1"
    assert len(m["families"]) == 15 and "inherited_second_input" in m["families"]


def test_rate_intervals_are_cluster_bootstrap_primary():
    df = je.case_rows(jp.generate_split("dev"), "P4_propagated")
    m = je.metrics_for(df)
    fa = m["false_allow"]
    assert fa["ci_method"].startswith("cluster bootstrap by family")
    assert fa["naive_clopper_pearson_95"] is not None
    assert "NAIVE" in je._rate(1, 2)["ci_method"]  # the naive helper is labelled as naive


def test_b4_is_the_observed_only_computation():
    cases = jp.generate_split("dev")
    for c in cases[:40]:
        b4 = je.run_case(c, "B4_any_ancestor_union")
        ab = je.run_case(c, "P4_propagated", ablation=je.ABLATIONS["A_observed_only_assumption"])
        assert b4["decision"] == ab["decision"] and b4["classification"] == ab["classification"]


def test_latency_and_review_burden_are_recorded():
    df = je.case_rows(jp.generate_split("dev"), "B1_immediate_rule")
    assert (df["latency_us"] > 0).all()
    m = je.metrics_for(df)
    assert "latency_us" in m and m["latency_us"]["n"] == len(df)
    assert set(m["review_burden"]) >= {"k", "n", "rate", "ci95_low", "ci95_high"}


def test_history_archive_is_kept_and_readable():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "docs" / "evaluation_history"
    old = json.loads((root / "gen1.0_14families_before_family_addition_metrics.json").read_text())
    assert old["metrics"]["final_heldout"]["P4_propagated"]["n_cases"] == 336  # 14 families x 24


def test_paired_differences_run_and_reference_is_not_compared_with_itself():
    cases = jp.generate_split("dev")
    frames = {a: je.case_rows(cases, a) for a in ["P4_propagated", "B1_immediate_rule", "B2_lineage_only"]}
    out = je.paired_differences(frames)
    assert set(out) == {"B1_immediate_rule", "B2_lineage_only"}
    assert out["B2_lineage_only"]["false_allow_rate_diff"]["estimate"] is not None
