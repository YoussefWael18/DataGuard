"""V4.1 regression tests (audit finding A3): the CLI bounds input reads before allocating the file.

Each test calls the real `cmd_run` used by `python app.py run`; ROOT is redirected to a temporary folder so
the repository's outputs/ is never written.
"""
import argparse
import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAX = 50 * 1024 * 1024


@pytest.fixture()
def app(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    module = importlib.import_module("app")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    return module


def _args(path, run_id):
    return argparse.Namespace(input=str(path), run_id=run_id, gate="audit", bundle="customer_support",
                              keep_rows=False, advisor=False, schema=None)


def _runs(tmp_path):
    base = tmp_path / "outputs" / "runs"
    return sorted(p.name for p in base.iterdir()) if base.exists() else []


def test_oversized_file_is_refused_before_it_is_read(app, tmp_path, capsys, monkeypatch):
    f = tmp_path / "huge.csv"
    with open(f, "wb") as fh:
        fh.write(b"a,b\n")
        fh.truncate(MAX + 1)  # sparse file just over the limit
    def forbidden(self, *a, **k):
        raise AssertionError("the whole file must not be read with Path.read_bytes()")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    with pytest.raises(SystemExit) as exc:
        app.cmd_run(_args(f, "v41-oversize-0001"))
    assert exc.value.code == 2
    out = capsys.readouterr().out
    assert out.startswith("Not run:") and "larger than the limit" in out
    assert _runs(tmp_path) == [], "no run folder may be created for a refused input"


def test_cli_no_longer_uses_read_bytes_for_inputs(app, tmp_path, capsys, monkeypatch):
    """Control: a normal file runs, and the CLI reaches the bounded reader rather than Path.read_bytes()."""
    import pandas as pd
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(60)
    f = tmp_path / "small.csv"
    df.to_csv(f, index=False)
    def forbidden(self, *a, **k):
        raise AssertionError("CLI input must be read through read_bounded_file")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    app.cmd_run(_args(f, "v41-small-0001"))
    assert "v41-small-0001" in capsys.readouterr().out
    assert _runs(tmp_path) == ["v41-small-0001"]


def test_missing_file_is_refused_with_a_safe_message(app, tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        app.cmd_run(_args(tmp_path / "nope.csv", "v41-missing-0001"))
    assert exc.value.code == 2
    out = capsys.readouterr().out
    assert "Not run: input file not found: nope.csv" in out
    assert str(tmp_path) not in out, "the message must not expose an absolute path"


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="permission bits are not enforced for root; run as an ordinary user")
def test_unreadable_file_is_refused(app, tmp_path, capsys):
    f = tmp_path / "locked.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")
    f.chmod(0)
    try:
        with pytest.raises(SystemExit) as exc:
            app.cmd_run(_args(f, "v41-locked-0001"))
        assert exc.value.code == 2
        assert "Could not read locked.csv" in capsys.readouterr().out
    finally:
        f.chmod(0o600)


def test_file_that_grows_while_read_is_refused(tmp_path, monkeypatch):
    from src import input_loader
    f = tmp_path / "grow.csv"
    f.write_bytes(b"a,b\n" + b"1,2\n" * 100)
    real_stat = Path.stat

    class Shrunk:
        def __init__(self, st):
            self._st = st
            self.st_size = 8  # report a smaller size than the bytes the file really holds
        def __getattr__(self, name):
            return getattr(self._st, name)

    monkeypatch.setattr(Path, "stat", lambda self, *a, **k: Shrunk(real_stat(self, *a, **k)))
    with pytest.raises(input_loader.InputFormatError, match="changed while it was being read"):
        input_loader.read_bounded_file(f)


def test_bounded_reader_returns_exact_bytes_for_a_normal_file(tmp_path):
    from src.input_loader import read_bounded_file
    f = tmp_path / "ok.csv"
    data = b"a,b\n1,2\n"
    f.write_bytes(data)
    assert read_bounded_file(f) == data


def test_bounded_reader_refuses_over_limit_before_reading(tmp_path, monkeypatch):
    from src.input_loader import InputFormatError, read_bounded_file
    f = tmp_path / "big.csv"
    with open(f, "wb") as fh:
        fh.truncate(MAX + 5)
    monkeypatch.setattr(Path, "read_bytes", lambda self, *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    with pytest.raises(InputFormatError, match="larger than the limit"):
        read_bounded_file(f)
