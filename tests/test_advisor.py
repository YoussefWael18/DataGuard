"""Stage 5: advisory semantic mapping.

Logic tests use a LookupEmbedder that returns fixed vectors, so abstention and margin rules are exact.
It is a test double, not a language model. Real-model tests use the pip-installed WordLlama model and are
skipped when that package is absent. They use author-written phrases and show behaviour on those phrases
only; they are not an accuracy claim.
"""
import copy
import socket

import numpy as np
import pandas as pd
import pytest

from dataguard.ai.advisor import Advisor, advise_operation
from dataguard.ai.errors import AdvisorUnavailable
from dataguard.policy.manifest import load_bundle
from dataguard.pipeline import run_pipeline

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


class LookupEmbedder:
    """Returns the vector registered for each text (lower-cased). Unknown text gets a fixed far-away vector."""

    def __init__(self, table: dict, dim: int = 4):
        self.table = {k.lower(): np.asarray(v, float) for k, v in table.items()}
        self.dim = dim

    def embed(self, texts):
        out = []
        for t in texts:
            v = self.table.get(t.lower(), np.full(self.dim, 0.01))
            out.append(v)
        return np.vstack(out)


class BrokenEmbedder:
    def embed(self, texts):
        raise OSError("model files missing")


POLICY_USES = {"allowed": {"support analytics": ["support quality improvement"]},
               "forbidden": {"advertising targeting": ["targeted advertising"]}}


def _table(**extra):
    base = {"support analytics": [1, 0, 0, 0], "support quality improvement": [1, 0, 0, 0],
            "advertising targeting": [0, 1, 0, 0], "targeted advertising": [0, 1, 0, 0]}
    base.update(extra)
    return base


def test_clear_allowed_match_is_suggested_with_similarity():
    adv = Advisor(LookupEmbedder(_table(**{"measure support": [0.9, 0.1, 0, 0]})))
    r = adv.suggest_purpose("measure support", POLICY_USES)
    assert r.status == "suggested" and r.kind == "allowed" and r.suggestion == "support analytics"
    assert r.similarity > 0.9


def test_forbidden_match_is_suggested_but_is_only_advice():
    adv = Advisor(LookupEmbedder(_table(**{"personalised ads": [0, 1, 0, 0]})))
    r = adv.suggest_purpose("personalised ads", POLICY_USES)
    assert r.status == "suggested" and r.kind == "forbidden"
    assert r.as_dict()["advisory_only"] is True


def test_weak_best_match_abstains():
    adv = Advisor(LookupEmbedder(_table(**{"bread": [0.1, 0.1, 0.1, 0.99]})))
    r = adv.suggest_purpose("bread", POLICY_USES)
    assert r.status == "abstain" and r.suggestion is None and "review" in r.reason


def test_ambiguous_tie_abstains():
    adv = Advisor(LookupEmbedder(_table(**{"mixed": [1, 1, 0, 0]})))  # equal similarity to both uses
    r = adv.suggest_purpose("mixed", POLICY_USES)
    assert r.status == "abstain" and r.suggestion is None and "too close" in r.reason


def test_empty_purpose_abstains_without_calling_model():
    adv = Advisor(BrokenEmbedder())
    r = adv.suggest_purpose("   ", POLICY_USES)
    assert r.status == "abstain"


def test_model_failure_is_reported_as_unavailable_not_raised():
    r = Advisor(BrokenEmbedder()).suggest_purpose("anything", POLICY_USES)
    assert r.status == "unavailable" and "OSError" in r.reason


def test_only_plain_strings_are_accepted():
    adv = Advisor(LookupEmbedder(_table()))
    with pytest.raises(TypeError):
        adv.suggest_fields([1.5, 2.5], ["email"])  # e.g. row values must never reach the advisor
    with pytest.raises(TypeError):
        adv.suggest_purpose(["not", "a", "string"], POLICY_USES)


def test_field_suggestions_use_names_and_skip_declared_restricted():
    table = {"mail": [1, 0, 0, 0], "email": [1, 0, 0, 0], "age": [0, 0, 1, 0], "phone": [0, 1, 0, 0]}
    adv = Advisor(LookupEmbedder(table))
    out = adv.suggest_fields(["mail", "age", "email"], ["email", "phone"])
    assert [o["column"] for o in out] == ["mail"]  # "email" is already restricted, "age" is not close
    assert out[0]["similar_to"] == "email" and out[0]["status"] == "suggested"


def test_advisory_never_changes_the_deterministic_decision(manifest, policy, tmp_path):
    """Give the advisor a wrong, optimistic mapping: the forbidden operation must still FAIL."""
    bundle = load_bundle(ROOT / "config" / "bundles" / "penguins")
    ops = [copy.deepcopy(bundle["operations"][3])]  # penguin_ad_targeting_model, purpose 'advertising targeting'
    df = pd.read_csv(ROOT / "data" / "penguins" / "penguins.csv")
    table = {"advertising targeting": [1, 0, 0, 0], "ecological research": [1, 0, 0, 0],
             "morphometric reporting": [1, 0, 0, 0], "body-size analysis": [1, 0, 0, 0]}
    lying = Advisor(LookupEmbedder(table))
    kw = dict(mode="full", df=df, dataset_sha256="0" * 64, evidence_mode="conservative")
    with_adv = run_pipeline(None, bundle["manifest"], bundle["policy"], ops, tmp_path / "a", advisor=lying, **kw)
    without = run_pipeline(None, bundle["manifest"], bundle["policy"], ops, tmp_path / "b", **kw)
    r1, r0 = with_adv["results"][0], without["results"][0]
    assert r1["decision"] == r0["decision"] == "FAIL"
    assert r1["classification"] == r0["classification"] and r1["triggered_rule"] == r0["triggered_rule"]
    assert "advisory" in r1 and r1["advisory"]["advisory_only"] is True
    assert "advisory" not in r0


def test_advise_operation_packages_both_suggestions(manifest, policy):
    adv = Advisor(LookupEmbedder(_table(**{"measure support": [0.9, 0.1, 0, 0]}) | {"mail": [1, 0, 0, 0],
                                                                                      "email": [1, 0, 0, 0]}))
    op = {"operation_purpose": "measure support"}
    block = advise_operation(adv, op, manifest, policy, ["mail", "age"])
    assert block["purpose_mapping"]["status"] in ("suggested", "abstain")
    assert block["advisory_only"] is True and "never change" in block["note"]


# ---- real model (skipped if the pip package is not installed) -------------------------------
def test_real_model_loads_and_suggests_offline(tmp_path, monkeypatch):
    pytest.importorskip("wordllama")
    from dataguard.ai.wordllama_backend import default_advisor

    def no_network(*a, **k):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "socket", no_network)  # any socket use fails the test
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    try:
        adv = default_advisor(cache_dir=tmp_path / "cache")
    except AdvisorUnavailable as exc:
        pytest.skip(f"model could not be loaded here: {exc}")
    b = load_bundle(ROOT / "config" / "bundles" / "customer_support")
    al = {u: list((b["policy"].get("aliases") or {}).get("allowed", {}).get(u, [])) for u in b["manifest"]["allowed_uses"]}
    fb = {u: list((b["policy"].get("aliases") or {}).get("forbidden", {}).get(u, [])) for u in b["manifest"]["forbidden_uses"]}
    uses = {"allowed": al, "forbidden": fb}
    ads = adv.suggest_purpose("show personalised ads to customers based on their history", uses)
    assert ads.status == "suggested" and ads.kind == "forbidden" and ads.suggestion == "advertising targeting"
    bread = adv.suggest_purpose("bake sourdough bread", uses)
    assert bread.status == "abstain"


def test_real_model_penguin_purpose_mapping(tmp_path):
    pytest.importorskip("wordllama")
    from dataguard.ai.wordllama_backend import default_advisor
    try:
        adv = default_advisor(cache_dir=tmp_path / "cache")
    except AdvisorUnavailable as exc:
        pytest.skip(f"model could not be loaded here: {exc}")
    b = load_bundle(ROOT / "config" / "bundles" / "penguins")
    al = {u: list((b["policy"].get("aliases") or {}).get("allowed", {}).get(u, [])) for u in b["manifest"]["allowed_uses"]}
    fb = {u: list((b["policy"].get("aliases") or {}).get("forbidden", {}).get(u, [])) for u in b["manifest"]["forbidden_uses"]}
    r = adv.suggest_purpose("study body mass of penguins by species", {"allowed": al, "forbidden": fb})
    assert r.status == "suggested" and r.kind == "allowed"
