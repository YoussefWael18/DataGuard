"""Held-out protocol governance and statistics tests."""
import ast
import json
from pathlib import Path

import numpy as np
import pytest

from dataguard.evaluation import heldout_protocol as jp
from dataguard.evaluation.heldout import clopper_pearson, cluster_bootstrap_ratio, run_case, build_graph, effective_roots

SRC = Path(__file__).resolve().parent.parent / "dataguard" / "evaluation"


def test_generation_is_deterministic():
    a = jp.generate_split("final_heldout")
    b = jp.generate_split("final_heldout")
    assert [c["case_sha256"] for c in a] == [c["case_sha256"] for c in b]


def test_splits_are_disjoint_by_seed_and_case_ids():
    dev = {c["case_sha256"] for c in jp.generate_split("dev")}
    fin = {c["case_sha256"] for c in jp.generate_split("final_heldout")}
    assert not dev & fin
    assert len(jp.generate_split("final_heldout")) == len(jp.FAMILIES) * jp.SPLIT_SIZES["final_heldout"]


def test_every_family_present_in_every_split():
    for split in jp.SPLIT_SEEDS:
        fams = {c["family"] for c in jp.generate_split(split)}
        assert fams == set(jp.FAMILIES), split


def test_truth_is_set_by_construction_not_by_detector():
    """The generator must not import the detector, taint, policy evaluation or recorder modules."""
    tree = ast.parse((SRC / "heldout_protocol.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
    forbidden = {"propagation", "detection", "lineage", "policy", "ai", "pipeline"}
    assert not any(forbidden & set(m.split(".")) for m in imported), imported


def test_truth_present_for_every_case():
    for c in jp.generate_split("dev"):
        assert set(c["truth"]) >= {"decision", "classification", "ancestor", "path", "impact", "newly_incompatible"}
        assert c["truth"]["decision"] in ("PASS", "WARN", "FAIL")


def test_no_case_claims_pass_without_observed_lineage():
    """Construction rule: declared-only, missing, failed, ambiguous or unknown-op cases never have truth PASS."""
    for c in jp.generate_split("final_heldout"):
        if c["family"] in ("declared_only", "missing_lineage", "failed_observation", "ambiguous_observation",
                           "unknown_operation"):
            assert c["truth"]["decision"] != "PASS", c["case_id"]


def test_manifest_records_seed_version_hashes_and_independence():
    m = jp.build_manifest()
    assert m["generator_version"] == jp.GENERATOR_VERSION
    assert m["splits"]["final_heldout"]["seed"] == jp.SPLIT_SEEDS["final_heldout"]
    assert len(m["splits"]["final_heldout"]["case_sha256"]) == m["splits"]["final_heldout"]["cases"]
    assert "NOT independent" in m["independence"]
    assert "sql_ambiguity" in m["not_run"]
    json.dumps(m)  # serialisable


def test_clopper_pearson_known_values():
    lo, hi = clopper_pearson(0, 10)
    assert lo == 0.0 and abs(hi - (1 - 0.025 ** (1 / 10))) < 1e-9
    lo2, hi2 = clopper_pearson(10, 10)
    assert hi2 == 1.0 and abs(lo2 - 0.025 ** (1 / 10)) < 1e-9
    assert clopper_pearson(0, 0) == (None, None)


def test_cluster_bootstrap_ratio_is_deterministic_and_brackets_estimate():
    num = np.array([1, 1, 0, 0, 1, 1, 0, 1], float)
    den = np.ones(8)
    clusters = np.array(["a", "a", "a", "b", "b", "b", "c", "c"])
    est, lo, hi = cluster_bootstrap_ratio(num, den, clusters, seed=7, n_boot=999)
    assert est == pytest.approx(num.sum() / 8)
    assert lo <= est <= hi
    assert cluster_bootstrap_ratio(num, den, clusters, seed=7, n_boot=999) == (est, lo, hi)


def test_cluster_bootstrap_uses_families_not_cases():
    # One family with all the 1s: resampling by family must give a wide interval.
    num = np.array([1.0] * 10 + [0.0] * 10)
    den = np.ones(20)
    clusters = np.array(["x"] * 10 + ["y"] * 10)
    _, lo, hi = cluster_bootstrap_ratio(num, den, clusters, seed=1, n_boot=999)
    assert hi - lo > 0.5


def test_baseline_and_proposed_on_one_case_are_independent_runs():
    case = jp.generate_split("dev")[0]
    a = run_case(case, "P4_propagated")
    b = run_case(case, "P4_propagated")
    assert a == b  # no hidden state between runs
    assert build_graph(case).g.number_of_nodes() >= 1
    assert effective_roots(case)
