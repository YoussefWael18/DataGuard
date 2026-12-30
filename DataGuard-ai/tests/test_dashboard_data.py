"""Dashboard data functions: they must return exactly what is stored, and mask restricted columns in previews."""
import pandas as pd

from src.dashboard_data import (activity_over_time, column_profile, decision_distribution, decision_rows,
                                kpis, mode_split, preview_frame, violation_breakdown)


def _runs():
    return [
        {"run_id": "r1", "started_at": "2026-12-01T10:00:00+00:00", "mode": "deterministic", "ai_scored_ops": set(),
         "review": {}, "evidence": {},
         "results": [{"operation_id": "a", "decision": "PASS", "rules": [{"rule_id": "R2", "severity": "PASS"}]},
                     {"operation_id": "b", "decision": "FAIL",
                      "rules": [{"rule_id": "R1", "severity": "FAIL"}, {"rule_id": "R3", "severity": "WARN"}]}]},
        {"run_id": "r2", "started_at": "2026-12-02T10:00:00+00:00", "mode": "hybrid", "ai_scored_ops": {"c"},
         "review": {"c": {"status": "confirmed"}}, "evidence": {},
         "results": [{"operation_id": "c", "decision": "WARN", "automated_decision": "PASS", "rules": []}]},
    ]


def test_counts_and_kpis_match_the_stored_results():
    df = decision_rows(_runs())
    k = kpis(df, n_runs=2, n_datasets=1)
    assert (k["PASS"], k["WARN"], k["FAIL"], k["decisions"]) == (1, 1, 1, 3)
    assert k["ai_assisted"] == 1 and k["ai_changed"] == 1
    assert k["pending_reviews"] == 1  # b is FAIL with no review; c is reviewed


def test_distribution_has_all_three_decisions_even_when_zero():
    d = decision_distribution(decision_rows([]))
    assert list(d["decision"]) == ["PASS", "WARN", "FAIL"] and list(d["count"]) == [0, 0, 0]


def test_empty_inputs_do_not_crash():
    df = decision_rows([])
    assert kpis(df, 0, 0)["decisions"] == 0
    assert activity_over_time(df).empty and mode_split(df).empty and violation_breakdown([]).empty


def test_activity_and_mode_split():
    df = decision_rows(_runs())
    act = activity_over_time(df)
    assert set(act["date"]) == {"2026-12-01", "2026-12-02"}
    ms = mode_split(df)
    assert int(ms[ms["approach"] == "Hybrid (AI-assisted)"]["count"].sum()) == 1


def test_violation_breakdown_counts_warn_and_fail_only():
    vb = violation_breakdown(_runs())
    assert set(zip(vb["rule"], vb["severity"])) == {("R1", "FAIL"), ("R3", "WARN")}


def test_preview_masks_restricted_and_sensitive_by_default():
    df = pd.DataFrame({"name": ["Ann", "Bo"], "email": ["a@x", "b@x"], "age": [30, 41]})
    masked = preview_frame(df, restricted=["email"], sensitive=["name"])
    assert list(masked["email"]) == ["••••", "••••"]
    assert list(masked["name"]) == ["••••", "••••"]
    assert list(masked["age"]) == ["30", "41"]


def test_preview_reveal_is_explicit_and_limited_to_rows():
    df = pd.DataFrame({"email": [f"{i}@x" for i in range(25)]})
    shown = preview_frame(df, restricted=["email"], sensitive=[], reveal=True)
    assert len(shown) == 10 and shown["email"].iloc[0] == "0@x"


def test_column_profile_flags_and_missing_share():
    df = pd.DataFrame({"a": [1, None], "b": ["x", "y"]})
    p = column_profile(df, restricted=["b"], sensitive=[]).set_index("column")
    assert p.loc["a", "missing_pct"] == 50.0 and bool(p.loc["a", "numeric"]) is True
    assert bool(p.loc["b", "restricted"]) is True
