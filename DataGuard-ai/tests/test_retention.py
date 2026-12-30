"""Stage 2: retention and privacy behaviour, checked on the real filesystem.

Defaults: no raw rows, no cleaned table and no input copy are written. Retention is opt-in.
Deletion removes the whole run folder. Oversized inputs are refused before the file is read in full.
"""
import json
import os
from pathlib import Path

import pytest

from src import run_workspace as rw
from src.input_loader import DEFAULT_MAX_BYTES, InputFormatError, _read_bytes
from src.manifest import load_yaml


@pytest.fixture()
def demo_bytes(raw_csv):
    return Path(raw_csv).read_bytes()


@pytest.fixture()
def ops(scenarios_path):
    return load_yaml(scenarios_path)["operations"]


def _run_dirs(outputs_root):
    base = Path(outputs_root) / "runs"
    return sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []


def _raw_artifacts(run_dir):
    """Files that would contain raw rows if retention were on."""
    found = []
    if (run_dir / "input").exists():
        found += [p for p in (run_dir / "input").rglob("*") if p.is_file()]
    processed = run_dir / "processed"
    if processed.exists():
        found += list(processed.glob("cleaned_*.csv"))
    return found


def test_default_run_stores_no_raw_rows(tmp_path, demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-default-0001")
    run_dir = tmp_path / "runs" / "run-default-0001"
    assert run_dir.is_dir()
    assert _raw_artifacts(run_dir) == []
    recorded = json.loads((run_dir / "run.json").read_text())
    assert recorded["retention"]["retain_data"] is False
    assert recorded["input"]["raw_rows_stored"] is False
    assert "input/input.csv" in recorded["retention"]["not_stored"]


def test_retention_is_opt_in_and_stores_the_analysed_bytes(tmp_path, demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-kept-0001",
                   retain_data=True)
    run_dir = tmp_path / "runs" / "run-kept-0001"
    stored = run_dir / "input" / "input.csv"
    assert stored.read_bytes() == demo_bytes  # byte-for-byte copy of what was analysed
    assert list((run_dir / "processed").glob("cleaned_*.csv"))
    assert json.loads((run_dir / "run.json").read_text())["retention"]["retain_data"] is True


def test_default_is_off_when_the_argument_is_omitted(tmp_path, demo_bytes, manifest, policy, ops):
    """The default must be stated in code, not only in documentation."""
    import inspect
    sig = inspect.signature(rw.execute_run)
    assert sig.parameters["retain_data"].default is False


def test_failed_run_still_stores_no_raw_rows(tmp_path, demo_bytes, manifest, policy, ops, monkeypatch):
    from src import pipeline

    def boom(*_a, **_k):
        raise RuntimeError("simulated failure during computation")

    monkeypatch.setattr(pipeline, "_compute_output", boom)
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-failed-0001")
    run_dir = tmp_path / "runs" / "run-failed-0001"
    assert _raw_artifacts(run_dir) == []


def test_delete_run_removes_every_file_of_the_run(tmp_path, demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-del-0001",
                   retain_data=True)
    assert (tmp_path / "runs" / "run-del-0001" / "input" / "input.csv").exists()
    rw.delete_run(tmp_path, "run-del-0001")
    assert not (tmp_path / "runs" / "run-del-0001").exists()
    assert _run_dirs(tmp_path) == []


def test_delete_missing_run_is_reported_not_silent(tmp_path):
    with pytest.raises(FileNotFoundError):
        rw.delete_run(tmp_path, "run-missing-0001")


def test_delete_does_not_touch_other_runs(tmp_path, demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-keep-0001")
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-drop-0001")
    rw.delete_run(tmp_path, "run-drop-0001")
    assert [p.name for p in _run_dirs(tmp_path)] == ["run-keep-0001"]


def test_oversized_file_is_refused_before_it_is_read_in_full(tmp_path):
    big = tmp_path / "big.csv"
    big.write_bytes(b"a,b\n" + b"1,2\n" * 1000)
    with pytest.raises(InputFormatError):
        _read_bytes(big, "big.csv", max_bytes=100)


def test_size_limit_applies_to_in_memory_uploads():
    with pytest.raises(InputFormatError):
        rw.prepare_input(b"a,b\n" + b"1,2\n" * (DEFAULT_MAX_BYTES // 4 + 1), "huge.csv")


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits; Windows uses ACLs (documented)")
def test_run_folder_is_owner_only_on_posix(tmp_path, demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-perm-0001",
                   retain_data=True)
    run_dir = tmp_path / "runs" / "run-perm-0001"
    assert (run_dir.stat().st_mode & 0o777) == 0o700
    for p in run_dir.rglob("*"):
        if p.is_file():
            assert (p.stat().st_mode & 0o777) == 0o600, p


def test_reading_a_small_file_does_not_reserve_the_whole_size_limit(tmp_path):
    """Regression: the read used to request max_bytes + 1 bytes, which allocated the full 50 MiB limit
    for a tiny file. The read must allocate in proportion to the file's real size."""
    import tracemalloc
    from src.input_loader import _read_bytes
    small = tmp_path / "small.csv"
    small.write_bytes(b"a,b\n1,2\n")
    tracemalloc.start()
    name, data = _read_bytes(small, "small.csv")
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert data == b"a,b\n1,2\n" and name == "small.csv"
    assert peak < 1024 * 1024, f"peak {peak} bytes for an 8-byte file"


def test_file_that_grows_during_the_read_is_refused(tmp_path, monkeypatch):
    """If the file is longer when read than when its size was taken, the read is refused."""
    from src import input_loader
    p = tmp_path / "growing.csv"
    p.write_bytes(b"a,b\n1,2\n")
    real_stat = Path.stat

    class FakeStat:
        def __init__(self, st):
            self._st = st
            self.st_size = 3  # stat said 3 bytes; the file holds 8

    def stat_lies(self, *a, **k):
        st = real_stat(self, *a, **k)
        return FakeStat(st) if self == p else st
    monkeypatch.setattr(Path, "stat", stat_lies)
    with pytest.raises(InputFormatError, match="changed while it was being read"):
        input_loader._read_bytes(p, "growing.csv")
