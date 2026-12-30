"""The Guided Story must say only what the run recorded."""
from pathlib import Path

import pytest

from src.manifest import load_bundle
from src.run_story import ai_quality, build_story
from src.run_workspace import execute_run, load_run, prepare_input
from src.utils import read_json

ROOT = Path(__file__).resolve().parents[1]
AI_EVAL = ROOT / "results" / "ai_evaluation" / "metrics.json"


def _run(tmp_path, *, hybrid=None, break_op=False, purpose=None):
    b = load_bundle(ROOT / "config" / "bundles" / "customer_support")
    ops = [dict(o) for o in b["operations"]]
    if break_op:
        ops[1]["target"] = "city"  # text target: the simulated model cannot be fitted
    if purpose:
        ops[0]["operation_purpose"] = purpose
    raw = ROOT / "data" / "raw" / "customer_support_data.csv"
    prep = prepare_input(raw.read_bytes(), raw.name, sensitive_fields=b["manifest"]["sensitive_fields"])
    execute_run(prep, b["manifest"], b["policy"], ops, outputs_root=tmp_path, run_id="story", hybrid=hybrid)
    d = tmp_path / "runs" / "story"
    run, lin = load_run(d), read_json(d / "graphs" / "lineage.json")
    return run, lin, build_story(run, lin, b["manifest"], b["policy"], read_json(d / "input_meta.json"), read_json(AI_EVAL))


def test_map_draws_the_recorded_graph_once_and_in_order(tmp_path):
    _, lin, story = _run(tmp_path)
    seen, edges = [], []
    for step in story["map"]:
        seen += step["nodes"]
        assert all(a in seen and b in seen for a, b in step["edges"]), "an arrow appeared before its boxes"
        edges += [tuple(e) for e in step["edges"]]
    assert sorted(seen) == sorted(n["id"] for n in lin["nodes"])
    assert sorted(edges) == sorted((e["source"], e["target"]) for e in lin["edges"])


def test_final_decisions_and_counts_match_the_stored_results(tmp_path):
    run, _, story = _run(tmp_path)
    assert {t["id"]: t["final"] for t in story["tasks"]} == run["summary"]["decisions"]
    assert sum(story["counts"].values()) == len(run["results"])


def test_every_stop_is_explained(tmp_path):
    _, _, story = _run(tmp_path)
    assert len({s["id"] for s in story["stops"]}) == len(story["stops"])
    assert all(s["title"] and s["what"] and s["here"] and s["why"] for s in story["stops"])


def test_policy_only_run_says_the_ai_was_off(tmp_path):
    _, _, story = _run(tmp_path)
    ai = next(s for s in story["stops"] if s["id"] == "ai")
    assert "switched off" in ai["here"] and all(t["ai"] is None for t in story["tasks"])
    assert not any(s["id"] == "quality" for s in story["stops"]), "no report card for an AI that was not used"


def test_a_failed_task_is_marked(tmp_path):
    _, _, story = _run(tmp_path, break_op=True)
    assert [t["id"] for t in story["tasks"] if t["failed"]] == ["advertising_model_training"]


def test_ai_quality_counts_come_from_the_stored_confusion_matrix():
    raw = read_json(AI_EVAL)
    q = ai_quality(raw)["together"]
    s = raw["summaries"]["hybrid"]
    assert (q["wrong_approvals"], q["not_valid"]) == (s["false_allow"]["k"], s["false_allow"]["n"])
    assert q["valid"] - q["valid_approved"] == s["false_deny"]["k"]
    assert q["as_expected"] / q["total"] == pytest.approx(s["accuracy"]["estimate"], abs=1e-3)
    assert ai_quality(None) is None


def test_hybrid_story_uses_the_recorded_score_and_explains_a_change(tmp_path):
    pytest.importorskip("wordllama")
    from src.hybrid import load_hybrid
    run, _, story = _run(tmp_path, hybrid=load_hybrid("customer_support"), purpose="how quickly support issues are settled")
    t = story["tasks"][0]
    assert t["ai"]["p"] == run["evidence"][t["id"]]["hybrid"]["ai"]["compatibility_p"]
    assert (t["policy"], t["final"], t["changed"]) == ("WARN", "PASS", True)
    assert "recognised the wording" in t["because"]
    assert any(s["id"] == "quality" for s in story["stops"])
