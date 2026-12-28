import pytest

from dataguard.detection.baselines import lineage_only_check, rule_only_check
from dataguard.ingestion.data_generator import COLUMNS
from dataguard.evidence.records import build_evidence, replay_evidence
from dataguard.policy.policy import merge_policy
from dataguard.detection.direct import check_operation, prepare_policy
from dataguard.evidence.reports import result_to_markdown, summary_markdown, write_result_reports


def op(**kw):
    base = dict(operation_id="op1", dataset_id="customer_support_data", kind="report",
                operation_purpose="support analytics", fields_used=["response_time"], output_asset="out1")
    base.update(kw)
    return base


@pytest.fixture()
def check(manifest, policy, make_graph):
    def _check(operation, manifest_over=None, policy_over=None, columns=COLUMNS, registered=COLUMNS, lineage=True):
        m = dict(manifest, **(manifest_over or {}))
        p = merge_policy(policy, policy_over)
        graph = make_graph([operation]) if lineage else None
        return check_operation(prepare_policy(m, p), operation, graph, columns, registered)
    return _check


def test_allowed_purpose_passes(check):
    r = check(op())
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("COMPATIBLE", "PASS", "R2_ALLOWED_PURPOSE")
    assert r["rule_score"] == 1.0 and r["affected_assets"] == [] and r["human_review_required"] is False
    assert r["lineage_path"][0] == "customer_support_data"


@pytest.mark.parametrize("wording", ["CSAT reporting", "Analyze response times", "customer-support analytics"])
def test_allowed_alternative_wording(check, wording):
    r = check(op(operation_purpose=wording))
    assert (r["classification"], r["decision"]) == ("COMPATIBLE", "PASS")


def test_forbidden_purpose_fails_and_reports_impact(check):
    r = check(op(operation_purpose="Advertising Targeting", fields_used=["age", "email"]))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("INCOMPATIBLE", "FAIL", "R1_FORBIDDEN_PURPOSE")
    assert r["affected_assets"] == ["out1_features", "out1", "out1_dashboard"]
    assert r["human_review_required"] is True and "forbidden" in r["reason"]
    assert any(x["rule_id"] == "R4_RESTRICTED_FIELD" for x in r["rules"])  # also noted, primary stays R1


@pytest.mark.parametrize("wording", ["ad personalization", "sell customer data", "monitor employees"])
def test_forbidden_alternative_wording(check, wording):
    r = check(op(operation_purpose=wording))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("INCOMPATIBLE", "FAIL", "R1_FORBIDDEN_PURPOSE")


def test_forbidden_keyword(check):
    r = check(op(operation_purpose="targeting ads for advertising partners"))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("INCOMPATIBLE", "FAIL", "R1B_FORBIDDEN_KEYWORD")
    assert r["rule_score"] == 0.85


def test_unrecognized_purpose_is_unclear(check):
    r = check(op(operation_purpose="build a customer segmentation model"))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("UNCLEAR", "WARN", "R3_UNRECOGNIZED_PURPOSE")
    assert r["affected_assets"] == ["out1_features", "out1", "out1_dashboard"]


@pytest.mark.parametrize("purpose", [None, "", "   "])
def test_missing_purpose_is_unclear(check, purpose):
    r = check(op(operation_purpose=purpose))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("UNCLEAR", "WARN", "R3_MISSING_PURPOSE")
    assert r["operation_purpose"] is None


def test_restricted_field_with_allowed_purpose_warns(check):
    r = check(op(fields_used=["response_time", "email"]))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("UNCLEAR", "WARN", "R4_RESTRICTED_FIELD")
    assert r["affected_assets"]


def test_policy_can_escalate_restricted_fields_to_fail(check):
    r = check(op(fields_used=["email"]), policy_over={"field_violation_decision": "FAIL"})
    assert (r["classification"], r["decision"]) == ("INCOMPATIBLE", "FAIL")


def test_sensitive_but_not_restricted_field_is_allowed(check):
    assert check(op(fields_used=["customer_id", "response_time"]))["decision"] == "PASS"


def test_unknown_field_is_unclear(check):
    r = check(op(fields_used=["response_time", "loyalty_tier"]))
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("UNCLEAR", "WARN", "R5_UNKNOWN_FIELD")


def test_missing_lineage_adds_warning(check):
    r = check(op(), lineage=False)
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("COMPATIBLE", "WARN", "R6_MISSING_LINEAGE")
    assert r["lineage_available"] is False and r["affected_assets"] == []


def test_missing_lineage_still_fails_forbidden_use_and_names_output(check):
    r = check(op(operation_purpose="advertising targeting"), lineage=False)
    assert (r["classification"], r["decision"]) == ("INCOMPATIBLE", "FAIL")
    assert r["affected_assets"] == ["out1"]
    assert r["impact"]["lineage_traced"] is False


def test_unknown_provenance_warns(check):
    r = check(op(), manifest_over={"source": "unknown"})
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("COMPATIBLE", "WARN", "R7_UNKNOWN_PROVENANCE")


def test_schema_change_warns(check):
    cols = [c for c in COLUMNS if c != "purchase_history"]
    r = check(op(), columns=cols, registered=COLUMNS)
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("COMPATIBLE", "WARN", "R8_SCHEMA_CHANGE")
    assert "purchase_history" in r["reason"]


def test_dataset_mismatch_fails(check):
    r = check(op(dataset_id="other_data"), lineage=False)
    assert (r["classification"], r["decision"], r["triggered_rule"]) == ("INCOMPATIBLE", "FAIL", "R0_DATASET_MISMATCH")


def test_policy_changes_move_the_decision(check):
    purpose = op(operation_purpose="customer satisfaction reporting")
    assert check(purpose)["decision"] == "PASS"
    removed = check(purpose, policy_over={"removed_allowed_uses": ["customer-satisfaction reporting"]})
    assert (removed["classification"], removed["decision"]) == ("UNCLEAR", "WARN")
    forbidden = check(op(operation_purpose="customer segmentation"), policy_over={"forbidden_uses_extra": ["customer segmentation"]})
    assert (forbidden["classification"], forbidden["decision"]) == ("INCOMPATIBLE", "FAIL")
    added = check(op(operation_purpose="support ticket routing"), policy_over={"allowed_uses_extra": ["support ticket routing"]})
    assert (added["classification"], added["decision"]) == ("COMPATIBLE", "PASS")


def test_detection_is_deterministic(check):
    a, b = check(op(operation_purpose="advertising targeting")), check(op(operation_purpose="advertising targeting"))
    assert a == b


def test_result_has_required_output_fields(check):
    r = check(op())
    for key in ("dataset_id", "operation_id", "approved_purpose", "operation_purpose", "fields_used", "lineage_path",
                "classification", "decision", "rule_score", "reason", "triggered_rule", "affected_assets",
                "human_review_required", "review_status", "reviewer_note"):
        assert key in r


# ---- evidence -------------------------------------------------------------
def _evidence(manifest, policy, make_graph, operation):
    graph = make_graph([operation])
    ctx = prepare_policy(manifest, policy)
    result = check_operation(ctx, operation, graph, COLUMNS, COLUMNS)
    return result, build_evidence(result, ctx, operation, graph, COLUMNS, COLUMNS, "abc123")


def test_evidence_generation_and_replay(manifest, policy, make_graph):
    result, ev = _evidence(manifest, policy, make_graph, op(operation_purpose="advertising targeting"))
    assert len(ev["evidence_id"]) == 12 and ev["evidence_sha256"].startswith(ev["evidence_id"])
    assert ev["inputs"]["dataset_sha256"] == "abc123" and ev["result_core"]["decision"] == "FAIL"
    replay = replay_evidence(ev)
    assert replay["integrity_ok"] and replay["match"] and replay["diffs"] == []


def test_evidence_survives_json_roundtrip_and_detects_tampering(manifest, policy, make_graph):
    import json
    _, ev = _evidence(manifest, policy, make_graph, op(operation_purpose="advertising targeting"))
    loaded = json.loads(json.dumps(ev))
    assert replay_evidence(loaded)["match"]
    loaded["result_core"]["decision"] = "PASS"
    replay = replay_evidence(loaded)
    assert not replay["integrity_ok"] and "decision" in replay["diffs"]


def test_evidence_hash_is_stable(manifest, policy, make_graph):
    _, a = _evidence(manifest, policy, make_graph, op())
    _, b = _evidence(manifest, policy, make_graph, op())
    assert a["evidence_sha256"] == b["evidence_sha256"]


# ---- reports --------------------------------------------------------------
def test_report_generation(check, tmp_path):
    r = check(op(operation_purpose="advertising targeting", fields_used=["age", "email"]))
    md = result_to_markdown(r)
    for text in ("INCOMPATIBLE", "FAIL", "R1_FORBIDDEN_PURPOSE", "out1_dashboard", "not legal advice"):
        assert text in md
    json_path, md_path = write_result_reports(r, tmp_path)
    assert json_path.exists() and md_path.read_text(encoding="utf-8") == md
    assert "advertising targeting" in summary_markdown([r])


def test_compatible_report_has_no_impact(check):
    assert "No affected assets" in result_to_markdown(check(op()))


# ---- baselines --------------------------------------------------------------
def test_rule_only_baseline(manifest):
    assert rule_only_check(manifest, op(operation_purpose="advertising targeting"))["decision"] == "FAIL"
    assert rule_only_check(manifest, op(operation_purpose="support analytics"))["decision"] == "PASS"
    assert rule_only_check(manifest, op(fields_used=["email"]))["triggered_rule"] == "B1_FORBIDDEN_FIELD"
    missed = rule_only_check(manifest, op(operation_purpose="ad personalization"))
    assert missed["decision"] == "PASS"  # wording it does not know
    flagged = rule_only_check(manifest, op(operation_purpose="selling customer data"))
    assert flagged["affected_assets"] == ["out1"]  # declared output only, no lineage


def test_lineage_only_baseline(make_graph):
    o = op(operation_purpose="advertising targeting")
    r = lineage_only_check(o, make_graph([o]), "customer_support_data")
    assert (r["classification"], r["decision"]) == ("NOT_TESTED", "PASS")  # never compares purpose
    assert r["affected_assets"] == ["out1_features", "out1", "out1_dashboard"]
    missing = lineage_only_check(o, None, "customer_support_data")
    assert missing["decision"] == "WARN" and missing["affected_assets"] == []
