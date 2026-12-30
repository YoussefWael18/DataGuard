"""Path-traversal and identifier security tests.

Each test checks the real filesystem: the attack is attempted against a sandbox that has a sibling "victim"
directory, and the test asserts that nothing was created or modified outside the intended run or output directory.
"""
import copy
import os
from pathlib import Path

import pytest
import yaml

from src import run_workspace as rw
from src.manifest import ManifestError, load_bundle
from src.pipeline import run_pipeline
from src.reports import write_result_reports
from src.runtime_lineage import RuntimeLineageRecorder
from src.safety import UnsafePathError, safe_write_json, validate_id, validate_operations

ROOT = Path(__file__).resolve().parents[1]
PENGUIN_CSV = ROOT / "data" / "penguins" / "penguins.csv"
BAD_IDS = [
    "../escape", "..", ".", "a/b", "a\\b", "/abs/path", "C:\\x", "x/../../y", "a\x00b", "",
    " lead", "trail ", "has space", "dot.name", "x" * 70, "-leading", "_leading", "é", "a;rm -rf",
    "%2e%2e", "..%2f..%2fetc",
]


@pytest.fixture()
def demo_bytes(raw_csv):
    return raw_csv.read_bytes()


@pytest.fixture()
def sandbox(tmp_path):
    outputs = tmp_path / "outputs"
    victim = tmp_path / "victim"
    outputs.mkdir()
    victim.mkdir()
    (victim / "keep.txt").write_text("untouched")
    return outputs, victim


def _tree(path):
    return sorted(str(p.relative_to(path)) for p in path.rglob("*"))


# ---- identifiers -------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", BAD_IDS)
def test_malformed_identifiers_are_rejected(bad):
    with pytest.raises(UnsafePathError):
        validate_id(bad, "identifier")


def test_good_identifiers_pass():
    for good in ["run-20261222T101010-ab12cd34", "support_performance_report", "A1", "x-y_z"]:
        assert validate_id(good) == good


@pytest.mark.parametrize("bad", BAD_IDS)
def test_malformed_run_id_creates_nothing(sandbox, bad):
    outputs, victim = sandbox
    before_victim, before_out = _tree(victim), _tree(outputs)
    with pytest.raises((UnsafePathError, ValueError)):
        RuntimeLineageRecorder(outputs, run_id=bad)
    assert _tree(victim) == before_victim and _tree(outputs) == before_out


def test_execute_run_rejects_bad_run_id_before_creating_anything(sandbox, demo_bytes, manifest, policy, scenario_ops):
    outputs, victim = sandbox
    ops = list(scenario_ops.values())
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    before_victim, before_out = _tree(victim), _tree(outputs)
    with pytest.raises((UnsafePathError, ValueError)):
        rw.execute_run(prep, manifest, policy, ops, outputs_root=outputs, run_id="../../victim/evil")
    assert _tree(victim) == before_victim and _tree(outputs) == before_out


def test_delete_run_cannot_escape_runs_directory(sandbox):
    outputs, victim = sandbox
    for bad in ["../../victim", "..", "../victim", "/" + str(victim).lstrip("/")]:
        with pytest.raises((UnsafePathError, ValueError, FileNotFoundError)):
            rw.delete_run(outputs, bad)
    assert (victim / "keep.txt").read_text() == "untouched"


# ---- operations and assets ----------------------------------------------------------------------
def _ops_with(scenario_ops, **changes):
    op = copy.deepcopy(list(scenario_ops.values())[0])
    op.update(changes)
    return [op]


@pytest.mark.parametrize("field,value", [
    ("output_asset", "../../victim/pwned"),
    ("output_asset", "/tmp/absolute_asset"),
    ("output_asset", "a/b"),
    ("output_asset", "nested/../../x"),
    ("feature_asset", "../feat"),
    ("operation_id", "../../evil"),
    ("operation_id", "bad\x00id"),
    ("downstream_chain", ["ok_asset", "../../victim/dash"]),
    ("outputs", ["../../victim/out"]),
])
def test_unsafe_operation_fields_fail_before_any_write(sandbox, manifest, policy, raw_csv, scenario_ops, field, value):
    outputs, victim = sandbox
    run_dir = outputs / "runs" / "t1"
    before_victim = _tree(victim)
    ops = _ops_with(scenario_ops, **{field: value})
    with pytest.raises(UnsafePathError):
        run_pipeline(raw_csv, manifest, policy, ops, run_dir, mode="full")
    assert _tree(victim) == before_victim
    assert not run_dir.exists()  # validation happens before the run folder is created


def test_unsafe_dataset_id_in_manifest_is_rejected(sandbox, manifest, policy, raw_csv, scenario_ops):
    outputs, victim = sandbox
    bad = copy.deepcopy(manifest)
    bad["dataset_id"] = "../../victim"
    before = _tree(victim)
    with pytest.raises(UnsafePathError):
        run_pipeline(raw_csv, bad, policy, list(scenario_ops.values()), outputs / "runs" / "t2", mode="full")
    assert _tree(victim) == before


def test_safe_writer_refuses_to_write_outside_base(sandbox):
    outputs, victim = sandbox
    with pytest.raises(UnsafePathError):
        safe_write_json(outputs, "../victim/evil", {"a": 1})
    assert not (victim / "evil.json").exists()


def test_report_writer_cannot_be_steered_by_operation_id(sandbox):
    outputs, victim = sandbox
    result = {"operation_id": "../victim/evil", "decision": "PASS"}
    with pytest.raises(UnsafePathError):
        write_result_reports(result, outputs / "reports")
    assert _tree(victim) == ["keep.txt"]


def test_symlink_inside_output_directory_is_not_followed(sandbox):
    outputs, victim = sandbox
    (outputs / "processed").mkdir()
    os.symlink(victim / "keep.txt", outputs / "processed" / "trap.json")
    with pytest.raises(UnsafePathError):
        safe_write_json(outputs / "processed", "trap", {"x": 1})
    assert (victim / "keep.txt").read_text() == "untouched"


def test_symlinked_run_directory_is_refused(sandbox):
    outputs, victim = sandbox
    (outputs / "runs").mkdir()
    os.symlink(victim, outputs / "runs" / "linked")
    with pytest.raises((UnsafePathError, FileExistsError)):
        RuntimeLineageRecorder(outputs, run_id="linked")
    assert _tree(victim) == ["keep.txt"]


# ---- YAML and dashboard-uploaded configurations -------------------------------------------------
def _write_bundle(tmp_path, name, ops, dataset_id="penguin_test"):
    d = tmp_path / "bundles" / name
    d.mkdir(parents=True)
    src = ROOT / "config" / "bundles" / "penguins"
    (d / "manifest.yaml").write_text(
        (src / "manifest.yaml").read_text().replace("dataset_id: palmer_penguins", f"dataset_id: {dataset_id}"))
    (d / "policy.yaml").write_text((src / "policy.yaml").read_text())
    (d / "operations.yaml").write_text(yaml.safe_dump({"operations": ops}))
    return d


def test_malicious_yaml_asset_names_block_bundle_loading(tmp_path):
    ops = [{"operation_id": "x", "dataset_id": "palmer_penguins", "kind": "report",
            "operation_purpose": "body-size analysis", "fields_used": ["body_mass_g"],
            "output_asset": "../../../../tmp/owned"}]
    d = _write_bundle(tmp_path, "evil", ops)
    with pytest.raises(ManifestError, match="output_asset"):
        load_bundle(d)
    assert not Path("/tmp/owned").exists()


def test_bundle_directory_name_must_be_safe(tmp_path):
    d = _write_bundle(tmp_path, "bad name", [])  # a real folder with valid contents, but an unsafe name
    with pytest.raises(ManifestError, match="bundle name"):
        load_bundle(d)
    good = _write_bundle(tmp_path, "good_name", [])
    assert load_bundle(good)["name"] == "good_name"


def test_preflight_reports_unsafe_uploaded_operations(demo_bytes, manifest, policy):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    ops = [{"operation_id": "../evil", "kind": "report", "operation_purpose": "support analytics",
            "fields_used": ["response_time"], "output_asset": "x"}]
    checks = rw.preflight(prep, manifest, policy, ops)
    ident = [c for c in checks if c["check"] == "identifiers"][0]
    assert ident["status"] == "FAIL" and rw.preflight_blocked(checks)


def test_cli_bundle_name_traversal_is_refused(tmp_path):
    import subprocess, sys
    out = subprocess.run([sys.executable, str(ROOT / "app.py"), "run", "--bundle", "../../../etc", "--run-id", "x1"],
                         capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 2 and "invalid bundle name" in out.stdout
    assert not (ROOT / "outputs" / "runs" / "x1").exists()


def test_validate_operations_accepts_the_shipped_bundles():
    for name in ["customer_support", "penguins"]:
        b = load_bundle(ROOT / "config" / "bundles" / name)
        assert validate_operations(b["operations"], b["manifest"]["dataset_id"]) == []
