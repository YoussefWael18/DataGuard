"""Regression tests: AI thresholds calibrated for one policy bundle must never be used for another."""
import json
from pathlib import Path

import pytest

from src.ai_model import ThresholdConfigError, load_params, THRESHOLDS_PATH
from src.hybrid import load_hybrid


class _Emb:
    def embed(self, texts):
        import numpy as np
        return np.ones((len(texts), 4))


def _write(tmp_path: Path, bundle) -> Path:
    raw = json.loads(THRESHOLDS_PATH.read_text(encoding="utf-8"))
    if bundle is None:
        raw.pop("bundle", None)
    else:
        raw["bundle"] = bundle
    f = tmp_path / "t.json"
    f.write_text(json.dumps(raw), encoding="utf-8")
    return f


def test_matching_bundle_loads(tmp_path):
    f = _write(tmp_path, "customer_support")
    assert load_params(f, bundle="customer_support").t_high > load_params(f, bundle="customer_support").t_low


def test_other_bundle_is_refused(tmp_path):
    f = _write(tmp_path, "customer_support")
    with pytest.raises(ThresholdConfigError, match="calibrated for bundle 'customer_support'"):
        load_params(f, bundle="penguins")


def test_file_without_bundle_is_refused_when_a_bundle_is_asked(tmp_path):
    f = _write(tmp_path, None)
    with pytest.raises(ThresholdConfigError, match="does not name a bundle"):
        load_params(f, bundle="customer_support")


def test_no_bundle_argument_keeps_old_behaviour(tmp_path):
    f = _write(tmp_path, "customer_support")
    assert load_params(f).model_name  # unchanged call path for tools that do not pass a bundle


def test_hybrid_refuses_penguins_with_shipped_thresholds():
    # The shipped thresholds are for customer_support only; penguins has no calibration.
    with pytest.raises(ThresholdConfigError, match="not 'penguins'"):
        load_hybrid("penguins", embedder=_Emb())


def test_hybrid_builds_for_matching_bundle_and_records_it():
    from src.hybrid import describe
    h = load_hybrid("customer_support", embedder=_Emb())
    assert describe(h)["bundle"] == "customer_support"


def test_bundle_is_required_for_hybrid():
    with pytest.raises(TypeError):
        load_hybrid(embedder=_Emb())  # type: ignore[call-arg]
