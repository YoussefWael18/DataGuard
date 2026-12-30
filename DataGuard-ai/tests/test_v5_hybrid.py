"""DataGuard AI: tests for the AI model, thresholds, fusion, human review and evaluation.

The unit tests use a deterministic bag-of-words embedder (not a language model). The real WordLlama model is
exercised only by the calibration and evaluation tests, which skip when the package is not installed.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import ai_calibration as C
from src import ai_evaluation as E
from src import ai_metrics as M
from src import review as R
from src.ai_model import AIParams, CompatibilityModel, ThresholdConfigError, load_params, sigmoid
from src.decision_fusion import FusionConfigError, fuse, validate_options, apply as apply_fusion
from src.manifest import load_bundle
from src.pipeline import run_pipeline
from src.utils import read_json

ROOT = Path(__file__).resolve().parent.parent


class HashEmbedder:
    """Bag of hashed word tokens, L2-normalised. Deterministic across runs (uses hashlib, not hash())."""

    def __init__(self, dim: int = 512):
        self.dim = dim

    def embed(self, texts):
        out = np.zeros((len(texts), self.dim))
        for i, t in enumerate(texts):
            for tok in re.findall(r"[a-z]+", str(t).lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim
                out[i, h] += 1.0
        return out


class BrokenEmbedder:
    def embed(self, texts):
        raise RuntimeError("model files missing")


def params(t_low=0.2, t_high=0.8, a=1.0, b=0.0):
    return AIParams(platt_a=a, platt_b=b, t_low=t_low, t_high=t_high, model_name="hash-test")


def bundle():
    return load_bundle(ROOT / "config" / "bundles" / "customer_support")


# ---------------------------------------------------------------- AI score generation -------------------
def test_score_is_allowed_minus_forbidden_and_names_closest_uses():
    m = CompatibilityModel(HashEmbedder(), params())
    allowed = {"support analytics": ["ticket analytics"]}
    forbidden = {"advertising targeting": ["ad targeting"]}
    s_ok = m.score_purpose("support analytics of tickets", allowed, forbidden)
    s_bad = m.score_purpose("ad targeting for shoppers", allowed, forbidden)
    assert s_ok["compatibility_raw"] > 0 > s_bad["compatibility_raw"]
    assert s_ok["best_allowed"]["use"] == "support analytics"
    assert s_bad["best_forbidden"]["use"] == "advertising targeting"


def test_probability_is_sigmoid_of_platt_and_is_bounded():
    m = CompatibilityModel(HashEmbedder(), params(a=3.0, b=-1.0))
    for raw in (-1.0, 0.0, 0.5, 1.0):
        p = m.probability(raw)
        assert 0.0 < p < 1.0
        assert p == pytest.approx(sigmoid(3.0 * raw - 1.0))


def test_assess_reports_what_was_evaluated_and_thresholds_used():
    b = bundle()
    m = CompatibilityModel(HashEmbedder(), params())
    op = {"operation_id": "x", "operation_purpose": "support analytics", "fields_used": ["email"], "target": None}
    a = m.assess(op, b["manifest"], b["policy"], ["email"])
    assert a["status"] == "scored"
    assert a["evaluated"]["purpose"] == "support analytics"
    assert a["thresholds"]["t_high"] == 0.8 and a["advisory_only"] is False
    assert a["risk"]["value"] is None  # "email" is already restricted by name, so there is nothing to suggest
    assert a["model_version"] == "ai-compat-1.0"


def test_risk_similarity_is_informational_and_excludes_exact_restricted_names():
    m = CompatibilityModel(HashEmbedder(), params())
    r = m.risk_similarity(["email"], ["email"])
    assert r["value"] is None  # already restricted by name: nothing to suggest
    assert "uncalibrated" in r["note"]


# ---------------------------------------------------------------- threshold boundaries ----------------
@pytest.mark.parametrize("p,label", [(0.8, "COMPATIBLE"), (0.9, "COMPATIBLE"), (0.2, "INCOMPATIBLE"),
                                     (0.1, "INCOMPATIBLE"), (0.5, "UNCERTAIN"), (0.2000001, "UNCERTAIN"),
                                     (0.7999999, "UNCERTAIN")])
def test_threshold_boundaries(p, label):
    m = CompatibilityModel(HashEmbedder(), params(0.2, 0.8))
    assert m.label_for(p) == label


def test_uncertain_flag_is_set_only_inside_the_band():
    b = bundle()
    m = CompatibilityModel(HashEmbedder(), params(0.45, 0.55))  # narrow band: almost everything is decided
    op = {"operation_id": "x", "operation_purpose": "bake a cake for the office party", "fields_used": []}
    a = m.assess(op, b["manifest"], b["policy"], [])
    assert a["uncertain"] == (a["label"] == "UNCERTAIN")


# ---------------------------------------------------------------- invalid configuration ---------------
def test_missing_thresholds_file_is_a_clear_error(tmp_path):
    with pytest.raises(ThresholdConfigError, match="not found"):
        load_params(tmp_path / "missing.json")


@pytest.mark.parametrize("bad", [
    {"platt": {"a": 1, "b": 0}, "thresholds": {"t_low": 0.8, "t_high": 0.2}},          # reversed
    {"platt": {"a": 1, "b": 0}, "thresholds": {"t_low": 0.2, "t_high": 1.5}},          # out of range
    {"platt": {"a": -1, "b": 0}, "thresholds": {"t_low": 0.2, "t_high": 0.8}},         # inverted score
    {"platt": {"a": 1, "b": 0}, "thresholds": {"t_low": True, "t_high": 0.8}},         # boolean as number
    {"platt": {"a": "nan", "b": 0}, "thresholds": {"t_low": 0.2, "t_high": 0.8}},      # not a number
    {"platt": {"a": 1}, "thresholds": {"t_low": 0.2, "t_high": 0.8}},                  # missing field
])
def test_invalid_threshold_files_are_refused(tmp_path, bad):
    f = tmp_path / "t.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ThresholdConfigError):
        load_params(f)


def test_invalid_fusion_options_are_refused():
    with pytest.raises(FusionConfigError):
        validate_options({"ai_low_compatibility_decision": "PASS"})
    with pytest.raises(FusionConfigError):
        validate_options({"require_ai_for_pass": "yes"})
    with pytest.raises(FusionConfigError):
        validate_options({"allow_everything": True})


# ---------------------------------------------------------------- fusion ------------------------------
def det(decision, *rule_ids):
    rules = [{"rule_id": r, "severity": decision if i == 0 else "WARN", "message": r} for i, r in enumerate(rule_ids)]
    if not rules:
        rules = [{"rule_id": "R2_ALLOWED_PURPOSE", "severity": "PASS", "message": "ok"}]
    return {"decision": decision, "rules": rules, "reason": "policy reason"}


def ai(label, status="scored"):
    return {"status": status, "label": label, "compatibility_p": 0.5, "thresholds": {"t_low": 0.2, "t_high": 0.8}}


def test_policy_fail_is_final_even_when_ai_is_compatible():
    f = fuse(det("FAIL", "R1_FORBIDDEN_PURPOSE"), ai("COMPATIBLE"))
    assert f["final_decision"] == "FAIL" and f["changed_by_ai"] is False
    assert f["contributions"][0]["rule"] == "P1"


def test_unavailable_ai_never_turns_missing_evidence_into_pass():
    f = fuse(det("PASS"), ai(None, status="unavailable"))
    assert f["final_decision"] == "WARN" and f["changed_by_ai"] is True
    kept = fuse(det("PASS"), ai(None, status="unavailable"), {"require_ai_for_pass": False})
    assert kept["final_decision"] == "PASS"


def test_ai_agreement_keeps_pass_and_uncertainty_lowers_it():
    assert fuse(det("PASS"), ai("COMPATIBLE"))["final_decision"] == "PASS"
    f = fuse(det("PASS"), ai("UNCERTAIN"))
    assert f["final_decision"] == "WARN" and f["changed_by_ai"]


def test_ai_incompatible_conflicts_with_policy_pass():
    assert fuse(det("PASS"), ai("INCOMPATIBLE"))["final_decision"] == "WARN"
    assert fuse(det("PASS"), ai("INCOMPATIBLE"), {"ai_low_compatibility_decision": "FAIL"})["final_decision"] == "FAIL"


def test_ai_promotes_unrecognised_wording_only_when_nothing_else_applies():
    f = fuse(det("WARN", "R3_UNRECOGNIZED_PURPOSE"), ai("COMPATIBLE"))
    assert f["final_decision"] == "PASS" and f["contributions"][-1]["rule"] == "A5"
    # any other finding blocks the promotion: missing lineage, unknown field, unknown provenance, missing purpose
    for blocker in ("R6_MISSING_LINEAGE", "R5_UNKNOWN_FIELD", "R7_UNKNOWN_PROVENANCE", "R3_MISSING_PURPOSE"):
        d = det("WARN", "R3_UNRECOGNIZED_PURPOSE", blocker)
        assert fuse(d, ai("COMPATIBLE"))["final_decision"] == "WARN", blocker
    assert fuse(det("WARN", "R3_UNRECOGNIZED_PURPOSE"), ai("COMPATIBLE"), {"ai_may_promote": False})["final_decision"] == "WARN"


def test_missing_purpose_is_never_promoted():
    f = fuse(det("WARN", "R3_MISSING_PURPOSE"), ai("COMPATIBLE"))
    assert f["final_decision"] == "WARN"


def test_ai_not_applicable_or_failed_operation_keeps_policy_decision():
    assert fuse(det("WARN", "R3_MISSING_PURPOSE"), ai(None, "not_applicable"))["final_decision"] == "WARN"
    f = fuse(det("WARN", "R3_UNRECOGNIZED_PURPOSE"), None, not_run_reason="operation failed")
    assert f["final_decision"] == "WARN" and "operation failed" in f["contributions"][0]["effect"]


def test_fusion_is_reproducible_and_stores_contributions():
    d, a = det("WARN", "R3_UNRECOGNIZED_PURPOSE"), ai("COMPATIBLE")
    first, second = fuse(d, a), fuse(d, a)
    assert first == second
    assert first["fusion_version"] == "fusion-1.0"
    assert first["contributions"] and first["reason"].startswith("Hybrid decision PASS")


def test_apply_keeps_automated_decision_visible():
    f = fuse(det("WARN", "R3_UNRECOGNIZED_PURPOSE"), ai("COMPATIBLE"))
    fields = apply_fusion({}, f)
    assert fields["automated_decision"] == "WARN" and fields["decision"] == "PASS"
    assert fields["human_review_required"] is False and fields["review_status"] == "not_required"


# ---------------------------------------------------------------- pipeline integration ----------------
def _hybrid_model(params_=None):
    return {"model": CompatibilityModel(HashEmbedder(), params_ or params(0.2, 0.8)), "options": None}


def test_pipeline_hybrid_cannot_override_policy_fail(tmp_path):
    b = bundle()
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(120)
    ops = [dict(b["operations"][1])]  # advertising targeting: forbidden purpose
    ops[0]["operation_purpose"] = "ad targeting"
    run = run_pipeline(None, b["manifest"], b["policy"], ops, tmp_path, mode="full", df=df,
                       evidence_mode="conservative", hybrid=_hybrid_model())
    r = run["results"][0]
    assert r["decision"] == "FAIL" and r["automated_decision"] == "FAIL"
    ev = read_json(tmp_path / "evidence" / f"{ops[0]['operation_id']}.json")
    assert ev["hybrid"]["ai"]["status"] == "scored"


def test_hybrid_evidence_still_replays_with_integrity(tmp_path):
    from src.evidence import replay_evidence
    b = bundle()
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(120)
    run = run_pipeline(None, b["manifest"], b["policy"], b["operations"], tmp_path, mode="full", df=df,
                       evidence_mode="conservative", hybrid=_hybrid_model())
    for op in b["operations"]:
        ev = read_json(tmp_path / "evidence" / f"{op['operation_id']}.json")
        rp = replay_evidence(ev)
        assert rp["integrity_ok"] and rp["match"], op["operation_id"]
        assert ev["hybrid"]["hybrid_sha256"]
    assert len(run["results"]) == 3


def test_hybrid_requires_conservative_full_mode(tmp_path):
    b = bundle()
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(20)
    with pytest.raises(ValueError, match="hybrid"):
        run_pipeline(None, b["manifest"], b["policy"], b["operations"], tmp_path, mode="full", df=df,
                     evidence_mode="legacy", hybrid=_hybrid_model())


def test_deterministic_mode_is_unchanged_without_hybrid(tmp_path):
    b = bundle()
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(120)
    run = run_pipeline(None, b["manifest"], b["policy"], b["operations"], tmp_path, mode="full", df=df,
                       evidence_mode="conservative")
    assert all("hybrid" not in r for r in run["results"])
    # Same decisions as the V4.1 baseline (checked against the backup): without a runtime recorder the lineage
    # is only declared, so the PASS-candidate operation is WARN.
    assert [r["decision"] for r in run["results"]] == ["WARN", "FAIL", "WARN"]


# ---------------------------------------------------------------- human review ------------------------
def test_review_records_reviewer_reason_and_override(tmp_path):
    rec = R.record_review(tmp_path, "op1", status="confirmed", note="checked", action="accept",
                          reason="the purpose is an approved use", reviewer="analyst.one", automated_decision="WARN")
    assert rec["reviewer_id"] == "analyst.one"
    assert rec["source"] == "human_override" and rec["reviewer_outcome"] == "PASS"
    assert rec["authentication"].startswith("none")
    stored = read_json(tmp_path / "review.json")
    assert stored["op1"]["reason"].startswith("the purpose")


def test_confirming_the_automated_decision_is_not_an_override(tmp_path):
    rec = R.record_review(tmp_path, "op1", status="confirmed", automated_decision="WARN")
    assert rec["source"] == "human_review" and rec["action"] is None


def test_review_refuses_accept_without_reason_and_accepting_fail(tmp_path):
    with pytest.raises(R.ReviewError, match="reason"):
        R.record_review(tmp_path, "op1", action="accept", reason="short", automated_decision="WARN")
    with pytest.raises(R.ReviewError, match="FAIL"):
        R.record_review(tmp_path, "op1", action="accept", reason="a long enough reason", automated_decision="FAIL")


def test_review_refuses_bad_reviewer_id_and_status(tmp_path):
    with pytest.raises(R.ReviewError):
        R.record_review(tmp_path, "op1", reviewer="bad id with spaces", automated_decision="WARN")
    with pytest.raises(R.ReviewError):
        R.record_review(tmp_path, "op1", status="approved", automated_decision="WARN")


def test_reviewer_defaults_to_unconfigured_label(monkeypatch):
    monkeypatch.delenv(R.REVIEWER_ENV, raising=False)
    assert R.reviewer_id() == R.UNCONFIGURED


# ---------------------------------------------------------------- calibration and metrics -------------
def test_fit_platt_gives_positive_slope_on_separable_scores():
    raw = [-0.4, -0.3, -0.2, 0.2, 0.3, 0.4]
    y = [0, 0, 0, 1, 1, 1]
    a, b = C.fit_platt(raw, y)
    assert a > 0
    assert sigmoid(a * 0.4 + b) > 0.5 > sigmoid(a * -0.4 + b)


def test_calibration_refuses_a_split_with_the_wrong_label(tmp_path):
    f = tmp_path / "cal.csv"
    f.write_text("id,split,group,label,purpose\nX1,calibration,g,MAYBE,do a thing\n", encoding="utf-8")
    with pytest.raises(C.CalibrationError, match="unknown label"):
        C.read_split(f, "calibration")


def test_calibration_refuses_test_rows_in_the_calibration_file(tmp_path):
    f = tmp_path / "cal.csv"
    f.write_text("id,split,group,label,purpose\nX1,test,g,COMPATIBLE,do a thing\n", encoding="utf-8")
    with pytest.raises(C.CalibrationError, match="labelled split"):
        C.read_split(f, "calibration")


def test_calibrate_with_stub_embedder_writes_nothing_when_dry_run(tmp_path):
    res = C.calibrate(HashEmbedder(), out_path=tmp_path / "t.json", write=False)
    assert not (tmp_path / "t.json").exists()
    assert res["n_calibration"] == 60 and 0 < res["thresholds"]["t_low"] < res["thresholds"]["t_high"] < 1
    assert res["calibration_sha256"] == C.sha256_file(C.CAL_PATH)


def test_confusion_and_rates_on_a_known_example():
    truth = ["COMPATIBLE", "COMPATIBLE", "INCOMPATIBLE", "INCOMPATIBLE", "UNCLEAR", "UNCLEAR"]
    pred = ["COMPATIBLE", "UNCLEAR", "COMPATIBLE", "INCOMPATIBLE", "UNCLEAR", "COMPATIBLE"]
    s = M.summarise(truth, pred)
    assert s["confusion_matrix"]["counts"] == [[1, 0, 1], [1, 1, 0], [1, 0, 1]]
    assert s["false_allow"]["k"] == 2 and s["false_allow"]["n"] == 4          # INCOMPATIBLE->C and UNCLEAR->C
    assert s["false_deny"]["k"] == 1 and s["false_deny"]["n"] == 2
    assert s["abstention"]["k"] == 2 and s["abstention"]["n"] == 6
    assert s["compatible_precision"] == pytest.approx(1 / 3)
    assert s["compatible_recall"] == pytest.approx(1 / 2)


def test_clopper_pearson_matches_known_values():
    lo, hi = M.clopper_pearson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.3085, abs=1e-3)
    lo, hi = M.clopper_pearson(5, 10)
    assert lo == pytest.approx(0.1871, abs=1e-3) and hi == pytest.approx(0.8129, abs=1e-3)


def test_macro_f1_is_zero_for_a_class_never_predicted_correctly():
    assert M.macro_f1(np.zeros((3, 3))) == 0.0


def test_evaluation_refuses_thresholds_fitted_on_other_data(tmp_path):
    bad = AIParams(platt_a=1.0, platt_b=0.0, t_low=0.2, t_high=0.8, calibration_sha256="0" * 64)
    with pytest.raises(E.LeakageError, match="calibration"):
        E.evaluate(HashEmbedder(), params=bad, write=False)


def test_evaluation_writes_an_empty_folder_and_reports_scope(tmp_path):
    cal_hash = C.sha256_file(C.CAL_PATH)
    good = AIParams(platt_a=10.0, platt_b=-5.0, t_low=0.2, t_high=0.8, calibration_sha256=cal_hash, model_name="hash")
    res = E.evaluate(HashEmbedder(), params=good, out_dir=tmp_path / "eval", write=True)
    assert (tmp_path / "eval" / "report.md").exists()
    assert res["scope"]["independent_validation"] is False
    assert res["split"]["test_used_for_selection"] is False
    assert res["split"]["test_rows"] == 60
    assert set(res["summaries"]) == {"deterministic", "ai_only", "hybrid"}
    assert res["post_hoc_not_frozen"]
    assert "Post-hoc variant" in (tmp_path / "eval" / "report.md").read_text(encoding="utf-8")


def test_broken_embedder_is_reported_as_unavailable_not_as_a_pass():
    b = bundle()
    m = CompatibilityModel(BrokenEmbedder(), params())
    op = {"operation_id": "x", "operation_purpose": "support analytics", "fields_used": []}
    a = m.assess(op, b["manifest"], b["policy"], [])
    assert a["status"] == "unavailable"
    assert fuse(det("PASS"), a)["final_decision"] == "WARN"


def test_real_model_calibration_and_thresholds_file_are_consistent():
    """The shipped thresholds must match the shipped calibration file. Skipped when the model is not installed."""
    pytest.importorskip("wordllama")
    thresholds = read_json(ROOT / "config" / "ai_thresholds.json")
    assert thresholds["calibration_sha256"] == C.sha256_file(C.CAL_PATH)
    assert thresholds["thresholds"]["t_low"] < thresholds["thresholds"]["t_high"]
    assert thresholds["selection"]["constraint_met"] is True
