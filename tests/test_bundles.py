"""Stage 4: dataset bundles. Two materially different schemas and operation types must both work.

customer_support: synthetic support records, identifiers and restricted fields, 3 operation types.
penguins:         CC0 penguin morphometrics, categorical fields, missing values, no identifiers.
Neither bundle implies that other datasets are supported.
"""
import copy
import hashlib
from pathlib import Path

import pandas as pd
import pytest

from dataguard.workspace import runs as rw
from dataguard.policy.manifest import load_bundle, validate_manifest
from dataguard.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
PENGUIN_CSV = ROOT / "data" / "penguins" / "penguins.csv"
PENGUIN_SHA = "f204db2c753b0937caac3cb35258562c14f073e4bbc76be24b4c51ce22767a93"


@pytest.fixture(scope="module")
def penguins():
    return load_bundle(ROOT / "config" / "bundles" / "penguins")


@pytest.fixture(scope="module")
def support():
    return load_bundle(ROOT / "config" / "bundles" / "customer_support")


def test_penguin_sample_matches_recorded_hash_and_shape():
    data = PENGUIN_CSV.read_bytes()
    assert hashlib.sha256(data).hexdigest() == PENGUIN_SHA
    df = pd.read_csv(PENGUIN_CSV)
    assert df.shape == (344, 8) and int(df.isna().sum().sum()) == 19
    assert set(df["species"].unique()) == {"Adelie", "Chinstrap", "Gentoo"}


def test_both_bundles_validate_against_their_own_data(penguins, support):
    pen_cols = list(pd.read_csv(PENGUIN_CSV).columns)
    assert validate_manifest(penguins["manifest"], pen_cols) == []
    assert penguins["manifest"]["sensitive_fields"] == []
    assert set(support["manifest"]["sensitive_fields"]) <= {"email", "phone", "customer_id"}


def test_penguins_pipeline_decisions_and_missing_values(penguins, tmp_path):
    from dataguard.lineage import RuntimeLineageRecorder
    df = pd.read_csv(PENGUIN_CSV)
    rec = RuntimeLineageRecorder(tmp_path / "pg", run_id="pg-1")
    run = run_pipeline(None, penguins["manifest"], penguins["policy"], penguins["operations"], tmp_path / "pg",
                       mode="full", df=df, dataset_sha256=PENGUIN_SHA, evidence_mode="conservative", recorder=rec)
    by = {r["operation_id"]: r for r in run["results"]}
    assert by["species_mass_report"]["decision"] == "PASS"
    assert by["body_mass_model"]["decision"] == "PASS"
    assert by["island_segmentation"]["decision"] == "PASS"
    assert by["penguin_ad_targeting_model"]["decision"] == "FAIL"
    assert run["cleaning"]["missing_values_filled"] == 19
    assert all(r["operation_status"] == "ok" for r in run["results"])
    assert not any((tmp_path / "pg" / "processed").glob("cleaned_*.csv"))  # rows not retained by default


def test_declared_only_penguins_run_never_passes(penguins, tmp_path):
    df = pd.read_csv(PENGUIN_CSV)
    run = run_pipeline(None, penguins["manifest"], penguins["policy"], penguins["operations"][:3], tmp_path / "d",
                       mode="full", df=df, dataset_sha256=PENGUIN_SHA, evidence_mode="conservative")
    assert all(r["decision"] != "PASS" for r in run["results"])


def test_penguins_report_groups_by_declared_species(penguins, tmp_path):
    df = pd.read_csv(PENGUIN_CSV)
    run_pipeline(None, penguins["manifest"], penguins["policy"], penguins["operations"][:1], tmp_path / "g",
                 mode="full", df=df, dataset_sha256=PENGUIN_SHA)
    import json
    out = json.loads((tmp_path / "g" / "processed" / "species_mass_table.json").read_text())
    assert out["group_by"] == "species" and set(out["by_group"]["body_mass_g"]) == {"Adelie", "Chinstrap", "Gentoo"}


def test_model_with_missing_target_fails_only_that_operation(penguins, tmp_path):
    ops = copy.deepcopy(penguins["operations"])
    ops[1]["target"] = "no_such_column"  # body_mass_model
    df = pd.read_csv(PENGUIN_CSV)
    run = run_pipeline(None, penguins["manifest"], penguins["policy"], ops, tmp_path / "t", mode="full",
                       df=df, dataset_sha256=PENGUIN_SHA, evidence_mode="conservative")
    by = {r["operation_id"]: r for r in run["results"]}
    assert by["body_mass_model"]["operation_status"] == "failed"
    assert "not in the data" in by["body_mass_model"]["error"]
    assert by["species_mass_report"]["operation_status"] == "ok"
    assert not (tmp_path / "t" / "processed" / "body_mass_model_out.json").exists()


def test_bundle_manifest_mismatch_blocks_run(penguins):
    bad = copy.deepcopy(penguins["manifest"])
    bad["sensitive_fields"] = ["email"]  # not a penguins column
    prep = rw.prepare_input(PENGUIN_CSV.read_bytes(), "penguins.csv", sensitive_fields=[])
    checks = rw.preflight(prep, bad, penguins["policy"], penguins["operations"])
    assert rw.preflight_blocked(checks)
    assert any(c["check"] == "manifest matches data" and c["status"] == "FAIL" for c in checks)


def test_wrong_bundle_on_data_warns_about_missing_fields(penguins, support):
    """Customer support data with penguins operations: the missing fields are WARN, never silently PASS."""
    prep = rw.prepare_input((ROOT / "data" / "raw" / "customer_support_data.csv").read_bytes(), "support.csv",
                            sensitive_fields=support["manifest"]["sensitive_fields"])
    checks = rw.preflight(prep, penguins["manifest"], penguins["policy"], penguins["operations"])
    warns = [c for c in checks if c["status"] == "WARN" and "fields" in c["check"]]
    assert warns, checks


def test_unknown_kind_in_bundle_is_review_not_pass(penguins, tmp_path):
    ops = copy.deepcopy(penguins["operations"][:1])
    ops[0]["kind"] = "unusual_kind"
    df = pd.read_csv(PENGUIN_CSV)
    run = run_pipeline(None, penguins["manifest"], penguins["policy"], ops, tmp_path / "u", mode="full",
                       df=df, dataset_sha256=PENGUIN_SHA, evidence_mode="conservative")
    assert run["results"][0]["decision"] != "PASS"
    assert run["results"][0]["triggered_rule"] == "R9_UNKNOWN_OPERATION"


def test_load_bundle_reports_missing_files(tmp_path):
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "manifest.yaml").write_text("dataset_id: x\n")
    from dataguard.policy.manifest import ManifestError
    with pytest.raises(ManifestError, match="missing"):
        load_bundle(tmp_path / "bad")
