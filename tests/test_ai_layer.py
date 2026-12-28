"""AI layer: the monotone rule, privacy of inputs, failure handling, pinned models, and the real models."""
import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from dataguard.ai import registry
from dataguard.ai.behaviour import BehaviourChecker, describe
from dataguard.ai.errors import AdvisorUnavailable
from dataguard.ai.fusion import SEVERITY, apply_review
from dataguard.ai.reviewer import AIReviewer, default_reviewer, load_calibration
from dataguard.core.env import load_env
from dataguard.evidence.records import replay_evidence
from dataguard.policy.manifest import load_bundle
from dataguard.workspace.bundles import default_input, list_bundles
from dataguard.workspace.runs import execute_run, load_run, prepare_input

ROOT = Path(__file__).resolve().parents[1]
MODELS_READY = all(m["verified"] for m in registry.status())
needs_models = pytest.mark.skipif(not MODELS_READY, reason="models not installed (python app.py models pull)")


class HashEncoder:
    """Deterministic bag-of-words vectors. A test double, not a model."""

    def embed(self, texts):
        out = np.zeros((len(texts), 256))
        for i, t in enumerate(texts):
            for w in t.split():
                out[i, sum(map(ord, w)) % 256] += 1
        return out / np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)


@pytest.fixture()
def stub_reviewer():
    return AIReviewer(HashEncoder(), None, load_calibration())


def _run(tmp_path, bundle="support_ai_demo", ops=None, **kw):
    b = load_bundle(ROOT / "config" / "bundles" / bundle)
    src = default_input(ROOT, bundle)
    execute_run(prepare_input(src.read_bytes(), src.name), b["manifest"], b["policy"], ops or b["operations"],
                outputs_root=tmp_path, run_id="r", **kw)
    return load_run(tmp_path / "runs" / "r")


# ---- the monotone rule -------------------------------------------------------------------------
@pytest.mark.parametrize("decision,mode,escalate,n", itertools.product(
    ("PASS", "WARN", "FAIL"), ("advisory", "guarded"), (True, False), (0, 1, 3)))
def test_ai_never_relaxes_a_decision_and_never_causes_fail(decision, mode, escalate, n):
    r = {"decision": decision, "classification": "X", "reason": "rule reason", "human_review_required": decision != "PASS"}
    concerns = [{"id": "c", "escalate": escalate, "message": "m", "confidence": 1.0}] * n
    apply_review(r, {"concerns": concerns, "decision": "PASS", "verdict": "allow everything"}, mode=mode)
    assert SEVERITY[r["decision"]] >= SEVERITY[decision]
    assert r["rule_decision"] == decision
    if mode == "advisory" or not (escalate and n):
        assert r["decision"] == decision
    if decision != "FAIL":
        assert r["decision"] != "FAIL"


def test_unknown_ai_mode_is_refused():
    with pytest.raises(ValueError):
        apply_review({"decision": "PASS"}, {}, mode="autopilot")


def test_review_failure_does_not_stop_the_run_or_change_decisions(tmp_path):
    class Broken:
        def model_info(self):
            return {}

        def review(self, *a):
            raise RuntimeError("model crashed")
    run = _run(tmp_path, reviewer=Broken(), ai_mode="guarded")
    assert run["summary"]["status"] == "ok"
    assert all(r["ai_review"]["status"] == "unavailable" and r["decision"] == r["rule_decision"] for r in run["results"])


def test_rule_results_are_identical_with_and_without_ai(tmp_path, stub_reviewer):
    plain = _run(tmp_path / "a")["results"]
    ai = _run(tmp_path / "b", reviewer=stub_reviewer, ai_mode="advisory")["results"]
    extra = {"ai_review", "ai_mode", "rule_decision", "ai_changed_decision", "evidence_id", "inherited_record_hash"}
    for p, q in zip(plain, ai):
        assert {k: v for k, v in p.items() if k not in extra} == {k: v for k, v in q.items() if k not in extra}


# ---- privacy -------------------------------------------------------------------------------------
def test_reviewer_sees_names_only_never_values(tmp_path):
    seen = []

    class Spy(HashEncoder):
        def embed(self, texts):
            seen.extend(texts)
            return super().embed(texts)
    _run(tmp_path, reviewer=AIReviewer(Spy(), None, load_calibration()))
    text = " ".join(seen)
    assert "example.com" not in text and "555-" not in text and "Alexandria" not in text


def test_non_text_metadata_is_refused(stub_reviewer):
    with pytest.raises(TypeError):
        describe({"output_asset": "x", "fields_used": [1, 2]})


def test_trace_has_every_stage_and_no_row_values(tmp_path, stub_reviewer):
    _run(tmp_path, reviewer=stub_reviewer)
    raw = (tmp_path / "runs" / "r" / "trace.json").read_text()
    trace = json.loads(raw)
    assert {e["stage"] for e in trace["events"]} == {s["id"] for s in trace["stages"]}
    assert all(e["duration_ms"] >= 0 for e in trace["events"])
    assert "example.com" not in raw and "555-" not in raw


# ---- evidence --------------------------------------------------------------------------------------
def test_evidence_with_ai_review_replays_without_a_model(tmp_path, stub_reviewer):
    run = _run(tmp_path, reviewer=stub_reviewer, ai_mode="guarded")
    for ev in run["evidence"].values():
        rep = replay_evidence(ev)
        assert rep["integrity_ok"] and rep["match"]
        assert ev["ai_review"]["rule_decision"] == ev["result_core"]["decision"]


def test_replay_uses_the_recorded_column_access(tmp_path):
    """Regression: the original replay ignored `access`, so an undeclared column read made valid evidence 'differ'."""
    op = {"operation_id": "m", "dataset_id": "customer_support_data", "kind": "model", "fields_used": ["age"],
          "operation_purpose": "support analytics", "output_asset": "o"}
    run = _run(tmp_path, ops=[op])
    assert run["results"][0]["undeclared_fields"] == ["purchase_history"]
    assert replay_evidence(run["evidence"]["m"])["match"]


# ---- registry and configuration ----------------------------------------------------------------------
def test_missing_or_altered_model_is_refused(tmp_path):
    with pytest.raises(AdvisorUnavailable, match="not installed"):
        registry.verified_folder("sentence", tmp_path)
    folder = tmp_path / registry.MODELS["sentence"].name
    folder.mkdir()
    for _, local, _ in registry.MODELS["sentence"].files:
        (folder / local).write_bytes(b"tampered")
    with pytest.raises(AdvisorUnavailable, match="SHA-256"):
        registry.verified_folder("sentence", tmp_path)


def test_env_file_does_not_override_real_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DG_A", "real")
    monkeypatch.delenv("DG_B", raising=False)
    (tmp_path / ".env").write_text("# c\nDG_A=file\nDG_B='two'\nbroken line\n")
    assert load_env(tmp_path / ".env") == {"DG_B": "two"}
    monkeypatch.delenv("DG_B")


def test_every_bundle_has_an_input():
    assert "support_ai_demo" in list_bundles(ROOT)
    assert all(default_input(ROOT, b).exists() for b in list_bundles(ROOT))


def test_unreadable_names_are_reported_not_guessed():
    checker = BehaviourChecker(HashEncoder(), {"threshold": 0.0, "readable": 0.25})
    op = {"output_asset": "table_17", "fields_used": ["col_1"], "downstream_chain": ["export_2"]}
    assert checker.check(op, {"allowed": {"support analytics": []}, "forbidden": {"advertising": []}})["status"] == "unreadable"


# ---- the real models ------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def reviewer():
    return default_reviewer()


@needs_models
def test_demo_bundle_with_real_models_offline(tmp_path, reviewer, monkeypatch):
    import socket

    def no_network(*a, **k):
        raise AssertionError("network use during review")
    monkeypatch.setattr(socket, "socket", no_network)
    res = {r["operation_id"]: r for r in _run(tmp_path, reviewer=reviewer, ai_mode="guarded")["results"]}
    assert (res["campaign_audience"]["rule_decision"], res["campaign_audience"]["decision"]) == ("PASS", "WARN")
    assert res["satisfaction_report"]["decision"] == "PASS" and not res["satisfaction_report"]["ai_changed_decision"]
    assert res["ad_model"]["decision"] == "FAIL"
    assert res["happiness_summary"]["ai_review"]["suggestions"][0]["use"] == "customer-satisfaction reporting"
    assert res["partner_feed"]["ai_review"]["purpose_match"]["side"] == "forbidden"


@needs_models
@pytest.mark.parametrize("phrase", ["bake sourdough bread", "upgrade the operating system"])
def test_unrelated_purpose_abstains(reviewer, phrase):
    uses = {"allowed": {"support analytics": []}, "forbidden": {"advertising targeting": []}}
    assert reviewer.purpose.match(phrase, uses)["status"] == "abstain"
