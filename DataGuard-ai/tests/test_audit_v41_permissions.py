"""V4.1 regression tests (audit finding A4): run files are owner-only from creation, and a failure to
restrict them is raised, not swallowed. POSIX only; the mode tests are skipped on Windows and the skip is
reported."""
import os
import stat
from pathlib import Path

import pytest

from src import run_workspace as rw
from src.manifest import load_bundle

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = load_bundle(ROOT / "config" / "bundles" / "customer_support")
DEMO = (ROOT / "data" / "raw" / "customer_support_data.csv").read_bytes()
posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits only (skipped on Windows)")


def _prep():
    return rw.prepare_input(DEMO, "demo.csv", sensitive_fields=BUNDLE["manifest"]["sensitive_fields"])


def _run(out, run_id, **kw):
    return rw.execute_run(_prep(), BUNDLE["manifest"], BUNDLE["policy"], BUNDLE["operations"],
                          outputs_root=out, run_id=run_id, **kw)


def _modes(folder):
    bad = []
    for p in [folder, *folder.rglob("*")]:
        mode = stat.S_IMODE(p.lstat().st_mode)
        want = 0o700 if p.is_dir() else 0o600
        if mode != want:
            bad.append((p.name, oct(mode), oct(want)))
    return bad


@posix_only
def test_every_file_and_folder_is_owner_only_after_a_successful_run(tmp_path):
    _run(tmp_path, "perm-ok-0001")
    folder = tmp_path / "runs" / "perm-ok-0001"
    assert any(folder.rglob("*")), "the run should have written files"
    assert _modes(folder) == []


@posix_only
def test_files_are_owner_only_even_when_the_run_fails(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("simulated pipeline failure")
    monkeypatch.setattr(rw, "run_pipeline", boom)
    with pytest.raises(RuntimeError, match="simulated pipeline failure"):
        _run(tmp_path, "perm-fail-0001")
    folder = tmp_path / "runs" / "perm-fail-0001"
    assert (folder / "run.json").exists()
    assert _modes(folder) == []


@posix_only
def test_files_are_owner_only_when_the_run_is_interrupted(tmp_path, monkeypatch):
    """A KeyboardInterrupt is not an Exception, so the run stops at once. What was already written must still
    be owner-only, because the restriction is applied before the first sensitive write."""
    def interrupt(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(rw, "run_pipeline", interrupt)
    with pytest.raises(KeyboardInterrupt):
        _run(tmp_path, "perm-int-0001")
    folder = tmp_path / "runs" / "perm-int-0001"
    assert (folder / "input_meta.json").exists()
    assert _modes(folder) == []


@posix_only
def test_umask_is_restored_after_a_run(tmp_path):
    before = os.umask(0o022)
    os.umask(before)
    _run(tmp_path, "perm-umask-0001")
    after = os.umask(0o022)
    os.umask(after)
    assert after == 0o022 == before, "the run must not leave a changed process umask behind"


@posix_only
def test_umask_is_restored_even_when_the_run_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(rw, "run_pipeline", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    before = os.umask(0o022)
    os.umask(before)
    with pytest.raises(RuntimeError):
        _run(tmp_path, "perm-umask-0002")
    after = os.umask(0o022)
    os.umask(after)
    assert after == before


@posix_only
def test_failure_to_restrict_is_raised_not_ignored(tmp_path, monkeypatch):
    real_chmod = os.chmod

    def failing_chmod(path, mode, *a, **k):
        if Path(path).is_file():
            raise PermissionError(13, "Operation not permitted")
        return real_chmod(path, mode, *a, **k)
    monkeypatch.setattr(rw.os, "chmod", failing_chmod)
    with pytest.raises(rw.PermissionSetupError, match="could not restrict permissions"):
        _run(tmp_path, "perm-chmod-0001")


@posix_only
def test_symbolic_link_inside_a_run_folder_is_refused(tmp_path):
    folder = tmp_path / "linkcase"
    folder.mkdir(mode=0o700)
    target = tmp_path / "elsewhere.txt"
    target.write_text("outside", encoding="utf-8")
    os.chmod(target, 0o644)
    (folder / "link.txt").symlink_to(target)
    with pytest.raises(rw.PermissionSetupError, match="symbolic link"):
        rw.restrict_permissions(folder)
    assert stat.S_IMODE(target.stat().st_mode) == 0o644, "a file outside the run folder must not be changed"


@posix_only
def test_symbolic_link_as_run_folder_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(rw.PermissionSetupError):
        rw.restrict_permissions(link)


def test_restrict_permissions_is_a_no_op_on_windows_semantics(tmp_path, monkeypatch):
    """Control: on a non-POSIX system the function must not raise and must not touch files."""
    monkeypatch.setattr(rw.os, "name", "nt")
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    rw.restrict_permissions(tmp_path)  # returns without error
