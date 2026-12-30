"""V4.1 regression tests (audit finding A6): run_pipeline and execute_run use the same evidence default.

Before V4.1 run_pipeline defaulted to evidence_mode='legacy' and execute_run to 'conservative', so the same
input could receive different decisions depending on the entrypoint. The API default is now 'conservative'.
The legacy mode remains available only when requested explicitly."""
from pathlib import Path

import pandas as pd

from src import run_workspace as rw
from src.manifest import load_bundle
from src.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = load_bundle(ROOT / "config" / "bundles" / "customer_support")
RAW = ROOT / "data" / "raw" / "customer_support_data.csv"


def _decisions(run):
    return {r["operation_id"]: r["decision"] for r in run["results"]}


def test_default_api_and_product_path_differ_only_by_recorded_observation(tmp_path):
    """run_pipeline called without a recorder sees declared lineage only; execute_run records runtime
    observations. Under the conservative default, declared-only lineage cannot justify PASS, so the only
    expected difference on this bundle is support_performance_report: WARN via the bare API, PASS via
    execute_run. This is intended: a bare call has no observation to support a PASS."""
    df = pd.read_csv(RAW)
    ops = BUNDLE["operations"]
    via_pipeline = run_pipeline(RAW, BUNDLE["manifest"], BUNDLE["policy"], ops, tmp_path / "p",
                                registered_columns=list(df.columns))
    prep = rw.prepare_input(RAW.read_bytes(), RAW.name, sensitive_fields=BUNDLE["manifest"]["sensitive_fields"])
    via_run = rw.execute_run(prep, BUNDLE["manifest"], BUNDLE["policy"], ops, outputs_root=tmp_path / "e",
                             run_id="parity-0001")
    a, b = _decisions(via_pipeline), via_run["decisions"]
    diff = {k: (a[k], b[k]) for k in a if a[k] != b[k]}
    assert diff == {"support_performance_report": ("WARN", "PASS")}


def test_default_evidence_mode_is_conservative(tmp_path):
    import inspect
    default = inspect.signature(run_pipeline).parameters["evidence_mode"].default
    assert default == "conservative"


def test_legacy_mode_is_still_available_and_differs_only_where_documented(tmp_path):
    """Legacy mode may pass declared-only lineage that conservative mode reports as unverified. The known
    difference on this bundle is support_performance_report (PASS under legacy, WARN under conservative)."""
    df = pd.read_csv(RAW)
    ops = BUNDLE["operations"]
    legacy = run_pipeline(RAW, BUNDLE["manifest"], BUNDLE["policy"], ops, tmp_path / "l",
                          registered_columns=list(df.columns), evidence_mode="legacy")
    conservative = run_pipeline(RAW, BUNDLE["manifest"], BUNDLE["policy"], ops, tmp_path / "c",
                                registered_columns=list(df.columns), evidence_mode="conservative")
    diff = {k: (_decisions(legacy)[k], _decisions(conservative)[k])
            for k in _decisions(legacy) if _decisions(legacy)[k] != _decisions(conservative)[k]}
    assert diff == {"support_performance_report": ("PASS", "WARN")}


def test_unknown_evidence_mode_is_rejected(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="evidence_mode must be one of"):
        run_pipeline(RAW, BUNDLE["manifest"], BUNDLE["policy"], BUNDLE["operations"], tmp_path / "x",
                     evidence_mode="permissive")
