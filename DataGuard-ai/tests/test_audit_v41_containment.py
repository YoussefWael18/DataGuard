"""V4.1 regression tests (audit finding A5): a run's identity is its folder name. A run.json that names a
different run, a symbolic link at the runs folder or at a run folder, or an invalid name must not be opened,
loaded or deleted through a path built from untrusted content.

Scope: this protects against mistakes and against a tampered outputs folder in the stated threat model. It is
not protection against an attacker who can already write to the project's own code or configuration."""
import json
from pathlib import Path

import pytest

from src import run_workspace as rw
from src.manifest import load_bundle
from src.safety import UnsafePathError

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = load_bundle(ROOT / "config" / "bundles" / "customer_support")
DEMO = (ROOT / "data" / "raw" / "customer_support_data.csv").read_bytes()


@pytest.fixture()
def one_run(tmp_path):
    prep = rw.prepare_input(DEMO, "demo.csv", sensitive_fields=BUNDLE["manifest"]["sensitive_fields"])
    rw.execute_run(prep, BUNDLE["manifest"], BUNDLE["policy"], BUNDLE["operations"],
                   outputs_root=tmp_path, run_id="contain-ok-0001")
    return tmp_path


def _rewrite_run_json(out, folder, **changes):
    path = out / "runs" / folder / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(changes)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_a_normal_run_opens_and_is_listed(one_run):
    assert rw.open_run(one_run, "contain-ok-0001").name == "contain-ok-0001"
    assert [r["run_id"] for r in rw.list_runs(one_run)] == ["contain-ok-0001"]


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "x" * 80, "", "run id"])
def test_invalid_run_ids_are_refused(one_run, bad):
    with pytest.raises((UnsafePathError, ValueError)):
        rw.open_run(one_run, bad)


def test_run_json_naming_another_run_is_listed_inconsistent_and_not_opened(one_run):
    _rewrite_run_json(one_run, "contain-ok-0001", run_id="../../escape")
    listed = rw.list_runs(one_run)
    assert listed[0]["run_id"] == "contain-ok-0001"  # identity is the folder name, not the stored ID
    assert listed[0]["status"] == "inconsistent"
    with pytest.raises(rw.TamperedRunError, match="does not name that run"):
        rw.open_run(one_run, "contain-ok-0001")


def test_unreadable_run_json_is_refused_for_opening(one_run):
    (one_run / "runs" / "contain-ok-0001" / "run.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(rw.TamperedRunError, match="unreadable"):
        rw.open_run(one_run, "contain-ok-0001")


def test_run_json_with_a_non_string_run_id_does_not_crash_listing(one_run):
    _rewrite_run_json(one_run, "contain-ok-0001", run_id=["list", "not", "a", "name"])
    listed = rw.list_runs(one_run)
    assert listed[0]["status"] == "inconsistent"


def test_symlinked_run_folder_is_not_opened_or_listed(one_run, tmp_path):
    real = tmp_path / "somewhere_else"
    real.mkdir()
    (real / "run.json").write_text("{}", encoding="utf-8")
    (one_run / "runs" / "link-run-0001").symlink_to(real, target_is_directory=True)
    with pytest.raises(UnsafePathError):
        rw.open_run(one_run, "link-run-0001")
    assert "link-run-0001" not in [r["run_id"] for r in rw.list_runs(one_run)]


def test_symlinked_runs_folder_is_refused(tmp_path):
    elsewhere = tmp_path / "elsewhere_runs"
    elsewhere.mkdir()
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "runs").symlink_to(elsewhere, target_is_directory=True)
    assert rw.list_runs(out) == []
    with pytest.raises(UnsafePathError, match="symbolic link"):
        rw.open_run(out, "any-run-0001")


def test_delete_removes_only_the_named_folder_and_refuses_links(one_run, tmp_path):
    real = tmp_path / "keep_me"
    real.mkdir()
    (real / "precious.txt").write_text("do not delete", encoding="utf-8")
    (one_run / "runs" / "link-run-0002").symlink_to(real, target_is_directory=True)
    with pytest.raises((UnsafePathError, FileNotFoundError)):
        rw.delete_run(one_run, "link-run-0002")
    assert (real / "precious.txt").exists(), "the link target outside the runs folder must survive"
    rw.delete_run(one_run, "contain-ok-0001")
    assert not (one_run / "runs" / "contain-ok-0001").exists()


def test_delete_of_a_run_with_a_tampered_run_json_removes_only_that_folder(one_run):
    _rewrite_run_json(one_run, "contain-ok-0001", run_id="../../escape")
    rw.delete_run(one_run, "contain-ok-0001")
    assert not (one_run / "runs" / "contain-ok-0001").exists()
