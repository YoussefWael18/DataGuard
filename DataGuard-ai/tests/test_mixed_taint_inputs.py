"""Regression tests for mixed known and missing taint inputs (brief section 6.2).

A known, allowed input must never carry an operation to PASS when another input has no lineage record.
The missing input is named in the findings. Restricted fields from the known input still apply.
"""
from pathlib import Path

import pytest

from src.lineage import LineageGraph
from src.manifest import load_manifest
from src.policy import load_policy
from src.purpose_taint import detect_propagated, effective_policy

BUNDLE = Path(__file__).resolve().parents[1] / "config" / "bundles" / "customer_support"


@pytest.fixture()
def ctx():
    manifest = load_manifest(BUNDLE / "manifest.yaml")
    policy = load_policy(BUNDLE / "policy.yaml")
    eff = effective_policy(manifest, policy)
    g = LineageGraph()
    g.add_node("raw_dataset", "dataset", "raw", None)
    g.add_node("out1", "asset", "out", "op1")
    g.add_node("ghost_input", "asset", "ghost", None)  # exists in the graph, has no taint record
    g.add_edge("raw_dataset", "out1", "op1")
    g.add_edge("ghost_input", "out1", "op1")
    roots = {"raw_dataset": eff}
    return manifest, policy, g, roots, eff


def _op(purpose, inputs, fields=()):
    return {"operation_id": "op1", "dataset_id": "customer_support_data", "kind": "report",
            "operation_purpose": purpose, "fields_used": list(fields), "target": None,
            "output_asset": "out1", "inputs": inputs}


def _rule_ids(res):
    return [r["rule_id"] for r in res["rules"]]


def test_missing_input_is_named_and_blocks_pass(ctx):
    manifest, policy, g, roots, eff = ctx
    purpose = eff["allowed"][0]
    res = detect_propagated(g, roots, _op(purpose, ["raw_dataset", "ghost_input"], fields=["age"]),
                            manifest=manifest, policy=policy) if _accepts_manifest() else \
        detect_propagated(g, roots, _op(purpose, ["raw_dataset", "ghost_input"], fields=["age"]))
    assert res["decision"] != "PASS"
    msgs = [r["message"] for r in res["rules"] if r["rule_id"] == "R6_MISSING_LINEAGE"]
    assert any("ghost_input" in m for m in msgs)


def test_known_allowed_input_alone_still_passes(ctx):
    manifest, policy, g, roots, eff = ctx
    purpose = eff["allowed"][0]
    res = detect_propagated(g, roots, _op(purpose, ["raw_dataset"], fields=["age"]),
                            manifest=manifest, policy=policy) if _accepts_manifest() else \
        detect_propagated(g, roots, _op(purpose, ["raw_dataset"], fields=["age"]))
    assert res["decision"] == "PASS", res["rules"]


def test_restricted_field_from_known_input_still_applies_with_missing_input(ctx):
    manifest, policy, g, roots, eff = ctx
    purpose = eff["allowed"][0]
    restricted = sorted(eff["restricted"])[0]
    res = detect_propagated(g, roots, _op(purpose, ["raw_dataset", "ghost_input"], fields=[restricted]),
                            manifest=manifest, policy=policy) if _accepts_manifest() else \
        detect_propagated(g, roots, _op(purpose, ["raw_dataset", "ghost_input"], fields=[restricted]))
    assert "R4_RESTRICTED_FIELD" in _rule_ids(res)
    assert res["decision"] in ("WARN", "FAIL")


def _accepts_manifest():
    import inspect
    return "manifest" in inspect.signature(detect_propagated).parameters
