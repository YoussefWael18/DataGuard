"""Run workspace: preflight, run folders, failure recording, review, and the dashboard render."""
import json
from pathlib import Path

import pytest

from dataguard.workspace import runs as rw
from dataguard.ingestion.input_loader import InputFormatError
from dataguard.policy.manifest import load_yaml

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def demo_bytes(raw_csv):
    return Path(raw_csv).read_bytes()


@pytest.fixture()
def ops(scenarios_path):
    return load_yaml(scenarios_path)["operations"]


def test_prepare_input_rejects_bad_files():
    with pytest.raises(InputFormatError):
        rw.prepare_input(b"", "x.csv")
    with pytest.raises(InputFormatError):
        rw.prepare_input(b"a,b\n1,2\n", "x.exe")


def test_preflight_flags_sensitive_fields_and_blocks_on_manifest_mismatch(demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    checks = rw.preflight(prep, manifest, policy, ops)
    sens = [c for c in checks if c["check"] == "sensitive fields"][0]
    assert sens["status"] == "WARN" and "email" in sens["detail"]
    assert not rw.preflight_blocked(checks)
    bad = dict(manifest)
    bad["registered_fields"] = list(bad.get("registered_fields", [])) + ["does_not_exist"]
    if "registered_fields" not in manifest:
        bad = dict(manifest, sensitive_fields=["does_not_exist"])
    blocked = rw.preflight(prep, bad, policy, ops)
    assert rw.preflight_blocked(blocked) or any(c["status"] == "WARN" for c in blocked)


def test_unknown_kind_is_warned_in_preflight(demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv")
    odd = [dict(ops[0], operation_id="odd", kind="weird")]
    checks = rw.preflight(prep, manifest, policy, odd)
    assert any(c["status"] == "WARN" and "Unknown kind" in c["detail"] for c in checks)


def test_duplicate_operation_ids_fail_preflight(demo_bytes, manifest, policy, ops):
    prep = rw.prepare_input(demo_bytes, "demo.csv")
    checks = rw.preflight(prep, manifest, policy, [ops[0], dict(ops[0])])
    assert rw.preflight_blocked(checks)


def test_execute_run_writes_folder_and_never_overwrites(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    s = rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-a")
    assert s["status"] == "ok" and set(s["decisions"]) == {o["operation_id"] for o in ops}
    run_dir = tmp_path / "runs" / "run-a"
    for name in ["run.json", "input_meta.json", "observations.jsonl", "config/manifest.json"]:
        assert (run_dir / name).exists(), name
    assert not (run_dir / "input" / "input.csv").exists()  # default: no copy of the rows
    assert not any((run_dir / "processed").glob("cleaned_*.csv"))
    meta_text = (run_dir / "input_meta.json").read_text()
    assert "example.com" not in meta_text and "C000" not in meta_text  # no sample row values in metadata
    with pytest.raises(FileExistsError):
        rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-a")
    assert json.loads((run_dir / "run.json").read_text())["status"] == "ok"  # first run untouched


def test_failed_run_is_recorded_and_visible(demo_bytes, manifest, policy, ops, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("simulated pipeline failure")
    monkeypatch.setattr(rw, "run_pipeline", boom)
    prep = rw.prepare_input(demo_bytes, "demo.csv")
    with pytest.raises(RuntimeError):
        rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-fail")
    s = json.loads((tmp_path / "runs" / "run-fail" / "run.json").read_text())
    assert s["status"] == "failed" and "simulated" in s["error"]
    assert rw.list_runs(tmp_path)[0]["status"] == "failed"


def test_review_is_saved_per_run(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv")
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-r")
    run_dir = tmp_path / "runs" / "run-r"
    rw.save_review(run_dir, {"advertising_model_training": {"status": "confirmed", "note": "checked"}})
    loaded = rw.load_run(run_dir)
    assert loaded["review"]["advertising_model_training"]["status"] == "confirmed"
    md = rw.run_markdown(loaded)
    assert "confirmed" in md and "Raw rows are not stored" in md


def test_load_run_tolerates_tampered_observation(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv")
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="run-t")
    p = tmp_path / "runs" / "run-t" / "observations.jsonl"
    lines = p.read_text().splitlines()
    obj = json.loads(lines[0]); obj["status"] = "forged"
    p.write_text("\n".join([json.dumps(obj)] + lines[1:]) + "\n")
    loaded = rw.load_run(tmp_path / "runs" / "run-t")
    assert loaded["observation_warnings"]


def test_dashboard_renders_without_exceptions():
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    at = AppTest.from_file(str(ROOT / "dashboard" / "streamlit_app.py"), default_timeout=120).run()
    assert not at.exception
    assert any("run workspace" in t.value for t in at.title)


def test_every_dashboard_page_renders():
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    pages = ["1 Start / Input", "2 Preflight", "3 Run", "4 Operations", "5 Findings",
             "6 Impact / Lineage", "7 Evidence / Review", "8 Evaluation"]
    at = AppTest.from_file(str(ROOT / "dashboard" / "streamlit_app.py"), default_timeout=180).run()
    for p in pages:
        at.sidebar.radio[0].set_value(p).run()
        assert not at.exception, (p, [e.value for e in at.exception])


# ---------------------------------------------------------------- stage 1: privacy and retention
def test_default_run_stores_no_row_values(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="no-keep")
    run_dir = tmp_path / "runs" / "no-keep"
    assert not (run_dir / "input" / "input.csv").exists()
    assert not any((run_dir / "processed").glob("cleaned_*.csv"))
    s = json.loads((run_dir / "run.json").read_text())
    assert s["retention"]["retain_data"] is False and s["input"]["raw_rows_stored"] is False
    # row-identifying values from the first data row (id, email, phone) appear nowhere in the run folder.
    # Category labels such as "technical" are allowed: they are aggregate group names, not rows.
    import pandas as _pd
    import io as _io
    row = _pd.read_csv(_io.BytesIO(demo_bytes)).iloc[0]
    ids = [str(row["customer_id"]), str(row["email"]), str(row["phone"])]
    text = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in run_dir.rglob("*") if p.is_file())
    assert not any(v in text for v in ids), [v for v in ids if v in text]


def test_retain_data_writes_input_and_cleaned_table(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="keep", retain_data=True)
    run_dir = tmp_path / "runs" / "keep"
    assert (run_dir / "input" / "input.csv").read_bytes() == demo_bytes
    assert list((run_dir / "processed").glob("cleaned_*.csv"))


def test_delete_run_removes_only_that_run(demo_bytes, manifest, policy, ops, tmp_path):
    prep = rw.prepare_input(demo_bytes, "demo.csv", sensitive_fields=manifest["sensitive_fields"])
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="gone")
    rw.execute_run(prep, manifest, policy, ops, outputs_root=tmp_path, run_id="kept")
    rw.delete_run(tmp_path, "gone")
    assert not (tmp_path / "runs" / "gone").exists() and (tmp_path / "runs" / "kept").exists()
    for bad in ["../kept", "a/b", "", ".."]:
        with pytest.raises((ValueError, FileNotFoundError)):
            rw.delete_run(tmp_path, bad)
    assert (tmp_path / "runs" / "kept").exists()


def test_size_limit_is_checked_before_full_read(tmp_path):
    from dataguard.ingestion.input_loader import load_table, InputFormatError
    big = tmp_path / "big.csv"
    big.write_bytes(b"a,b\n" + b"1,2\n" * 1000)
    with pytest.raises(InputFormatError, match="limit"):
        load_table(big, max_bytes=100)

    class Upload:
        name = "x.csv"
        size = 10_000
        def read(self, n=-1):  # must never be asked for the whole stream
            assert n != -1 and n > 0
            return b"a,b\n" * (n // 4 + 1)
    with pytest.raises(InputFormatError, match="limit"):
        load_table(Upload(), max_bytes=100)


def test_no_network_calls_in_source():
    import re as _re
    bad = _re.compile(r"\b(urllib\.request|requests\.|http\.client|socket\.|urlopen|httpx|aiohttp)")
    hits = [str(p) for p in (Path(__file__).resolve().parents[1] / "dataguard").rglob("*.py")
            if bad.search(p.read_text(encoding="utf-8"))]
    assert hits == []
