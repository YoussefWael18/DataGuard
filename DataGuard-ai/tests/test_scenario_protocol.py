"""Stage 6 protocol checks: the split is deterministic, the frozen held-out manifest still matches the
generator, and a tampered split is refused before any case runs."""
import json
from pathlib import Path

import pytest

from src import scenario_eval
from src.scenario_protocol import FAMILIES, applicable, generate, manifest_for

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "results" / "evaluation" / "scenario_manifest_heldout.json"


def test_generation_is_deterministic_for_each_split():
    assert manifest_for("development")["split_sha256"] == manifest_for("development")["split_sha256"]
    a = [c["case_id"] for c in generate("development")]
    b = [c["case_id"] for c in generate("development")]
    assert a == b and len(a) == len(set(a))


def test_frozen_heldout_manifest_still_matches_the_generator():
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    current = manifest_for("heldout")
    assert frozen["split_sha256"] == current["split_sha256"], "held-out split drifted from its frozen manifest"
    assert frozen["cases"] == current["cases"] == 210


def test_expected_decisions_come_from_the_specification():
    for c in generate("development"):
        assert c["expected_decision"] == FAMILIES[c["family"]][0]


def test_sensitive_exposure_is_not_applicable_to_penguins():
    assert applicable("sensitive_exposure", "customer_support")
    assert not applicable("sensitive_exposure", "penguins")
    assert not any(c["family"] == "sensitive_exposure" and c["bundle"] == "penguins" for c in generate("heldout"))


def test_tampered_split_is_refused_before_any_case_runs(tmp_path):
    bad = json.loads(FROZEN.read_text(encoding="utf-8"))
    bad["split_sha256"] = "0" * 64
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(RuntimeError, match="refusing to run"):
        scenario_eval.run_split("heldout", tmp_path / "out", expect_manifest=tampered)
    assert not (tmp_path / "out").exists()
