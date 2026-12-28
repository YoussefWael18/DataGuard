import pytest

from dataguard.policy.policy import (PolicyError, build_use_index, effective_uses, forbidden_keyword_hit,
                        load_policy, merge_policy, normalize, similarity)


def test_policy_loads_with_expected_sections(policy):
    assert policy["policy_version"] == "1.0"
    assert "advertising targeting" in policy["aliases"]["forbidden"]
    assert "email" in policy["restricted_fields"]
    assert policy["field_violation_decision"] == "WARN"


def test_invalid_field_decision_rejected(tmp_path):
    p = tmp_path / "p.yaml"
    p.write_text('policy_version: "1"\nfield_violation_decision: MAYBE\n')
    with pytest.raises(PolicyError):
        load_policy(p)


def test_normalize_folds_case_hyphens_and_plurals():
    assert normalize("Response-Time Analysis") == normalize("response time analysis")
    assert normalize("analyze response times") == "analyze response time"
    assert normalize("access") == "access"  # 'ss' endings are kept


def test_use_index_prefers_exact_over_alias(manifest, policy):
    allowed, _ = effective_uses(manifest, policy)
    idx = build_use_index(allowed, policy["aliases"]["allowed"])
    assert idx[normalize("support analytics")] == ("support analytics", "exact")
    assert idx[normalize("CSAT reporting")] == ("customer-satisfaction reporting", "alias")


def test_effective_uses_apply_policy_changes(manifest, policy):
    changed = merge_policy(policy, {"allowed_uses_extra": ["support ticket routing"],
                                    "forbidden_uses_extra": ["customer segmentation"],
                                    "removed_allowed_uses": ["customer-satisfaction reporting"]})
    allowed, forbidden = effective_uses(manifest, changed)
    assert "support ticket routing" in allowed
    assert "customer-satisfaction reporting" not in allowed
    assert "customer segmentation" in forbidden
    # original policy untouched
    assert effective_uses(manifest, policy)[0] == manifest["allowed_uses"]


def test_keyword_rule(policy):
    kws = policy["forbidden_keywords"]
    assert forbidden_keyword_hit("targeted advertising campaign", kws) == "advertis"
    assert forbidden_keyword_hit("monitoring employees all day", kws) == "monitor employee"
    assert forbidden_keyword_hit("selling data", kws) in ("sell", "selling")
    assert forbidden_keyword_hit("support analytics", kws) is None
    assert forbidden_keyword_hit("sales dashboard", kws) is None


def test_similarity_is_bounded_and_symmetric():
    assert similarity("support analytics", "support analytics") == 1.0
    assert similarity("a b", "c d") == 0.0
    assert similarity("customer segmentation", "customer profile") == similarity("customer profile", "customer segmentation")
