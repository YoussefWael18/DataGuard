"""Builds the hybrid decision configuration used by the pipeline, the CLI and the dashboard.

load_hybrid() needs two things: a calibrated thresholds file (config/ai_thresholds.json, written by
`python app.py ai-calibrate`) and a loadable embedding model. If either is missing the caller gets an
exception and falls back to the deterministic decision. No silent substitute is used.
"""
from __future__ import annotations

from .advisor import WordLlamaEmbedder
from .ai_model import MODEL_VERSION, CompatibilityModel, THRESHOLDS_PATH, load_params
from .decision_fusion import FUSION_VERSION, validate_options


def load_hybrid(bundle: str, options: dict | None = None, *, embedder=None, thresholds_path=None) -> dict:
    """Build the hybrid configuration for one policy bundle. The bundle name is required so that a
    calibration made for another bundle is refused rather than silently reused."""
    opts = validate_options(options)
    params = load_params(thresholds_path or THRESHOLDS_PATH, bundle=bundle)
    emb = embedder if embedder is not None else WordLlamaEmbedder()
    model = CompatibilityModel(emb, params, model_name=params.model_name)
    return {"model": model, "options": opts, "params": params, "bundle": bundle}


def describe(hybrid: dict | None) -> dict | None:
    """What a run records about the hybrid configuration. No secrets, no row values."""
    if hybrid is None:
        return None
    p = hybrid["params"]
    return {"fusion_version": FUSION_VERSION, "bundle": hybrid.get("bundle"), "model": hybrid["model"].model_name,
            "model_version": MODEL_VERSION,
            "thresholds": {"t_low": p.t_low, "t_high": p.t_high},
            "platt": {"a": p.platt_a, "b": p.platt_b},
            "calibration_sha256": p.calibration_sha256, "options": hybrid["options"]}

