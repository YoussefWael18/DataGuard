import pandas as pd
import pytest

from dataguard.ingestion.data_generator import COLUMNS, generate_customer_support_data, inject_quality_issues
from dataguard.policy.manifest import ManifestError, file_sha256, load_manifest, validate_manifest


def test_generation_is_deterministic_and_has_columns():
    a = generate_customer_support_data(200, seed=7)
    b = generate_customer_support_data(200, seed=7)
    c = generate_customer_support_data(200, seed=8)
    assert list(a.columns) == COLUMNS
    assert len(a) == 200
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(c)


def test_generated_values_are_in_range_and_synthetic():
    df = generate_customer_support_data(500, seed=1)
    assert df["satisfaction_score"].between(1, 5).all()
    assert df["age"].between(18, 80).all()
    assert (df["resolution_time"] >= df["response_time"]).all()
    assert df["email"].str.endswith("@example.com").all()


def test_quality_issue_injection():
    df = generate_customer_support_data(200, seed=1)
    dup = inject_quality_issues(df, "duplicates")
    assert len(dup) > len(df) and dup.duplicated().sum() > 0
    miss = inject_quality_issues(df, "missing_values")
    assert miss["response_time"].isna().sum() > 0
    with pytest.raises(ValueError):
        inject_quality_issues(df, "nonsense")


def test_manifest_loads_and_validates(manifest_path):
    m = load_manifest(manifest_path, columns=COLUMNS)
    assert m["dataset_id"] == "customer_support_data"
    assert validate_manifest(m, COLUMNS) == []


def test_manifest_validation_errors(manifest_path):
    m = load_manifest(manifest_path)
    bad = dict(m)
    del bad["owner"]
    assert any("owner" in e for e in validate_manifest(bad))
    bad = dict(m, allowed_uses=[])
    assert any("allowed_uses" in e for e in validate_manifest(bad))
    bad = dict(m, forbidden_uses=m["forbidden_uses"] + ["Support-Analytics"])
    assert any("both allowed and forbidden" in e for e in validate_manifest(bad))
    bad = dict(m, version=1.0)
    assert any("version" in e for e in validate_manifest(bad))
    assert any("sensitive_fields" in e for e in validate_manifest(m, ["age"]))


def test_load_manifest_raises_on_invalid(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text("dataset_id: x\n")
    with pytest.raises(ManifestError):
        load_manifest(p)


def test_file_hash_is_stable_and_sensitive(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("a,b\n1,2\n")
    h1 = file_sha256(p)
    assert h1 == file_sha256(p) and len(h1) == 64
    p.write_text("a,b\n1,3\n")
    assert file_sha256(p) != h1
