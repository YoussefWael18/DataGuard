"""Calibration of the AI compatibility model: fit Platt parameters and choose the two thresholds.

Protocol (fixed before any test result is seen):
  1. Read ONLY data/ai_labels/calibration_phrases.csv. The test file is never opened here.
  2. Score every calibration purpose with the compatibility model (raw margin).
  3. Fit p = sigmoid(a*raw + b) by logistic regression on target COMPATIBLE vs not (Newton, tiny ridge).
     A non-positive slope means the score does not order cases; calibration then refuses to write a file.
  4. Grid-search t_low < t_high (step 0.05, gap >= 0.05). For each pair, predict COMPATIBLE if p >= t_high,
     INCOMPATIBLE if p <= t_low, UNCLEAR otherwise. Keep pairs whose calibration false-allow rate
     (non-compatible cases predicted COMPATIBLE) is at most FAR_TARGET. Among those, maximise macro F1.
     If none meets the target, choose the lowest false-allow rate and record constraint_met = False.
  5. Write config/ai_thresholds.json (parameters, thresholds, calibration file SHA-256, selection record)
     and results/ai_calibration/calibration_grid.csv. Nothing here is a test result.

FAR_TARGET = 0.05 is a project choice (it bounds how often a non-compatible purpose may be allowed on the
calibration data). It is not derived from a legal or regulatory standard.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from . import ai_metrics as M
from .ai_model import AIParams, CompatibilityModel, MODEL_VERSION, METHOD, THRESHOLDS_PATH, ROOT
from .manifest import load_bundle

CAL_PATH = ROOT / "data" / "ai_labels" / "calibration_phrases.csv"
TEST_PATH = ROOT / "data" / "ai_labels" / "test_phrases.csv"
GRID_OUT = ROOT / "results" / "ai_calibration" / "calibration_grid.csv"
FAR_TARGET = 0.05
GRID = [round(x, 2) for x in np.arange(0.05, 0.96, 0.05)]
MIN_GAP = 0.05
SCHEMA = "ai-thresholds-1"


class CalibrationError(RuntimeError):
    pass


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_split(path, expected_split: str) -> list[dict]:
    """Phrase rows with a fixed schema. Labels must be one of the three classes; IDs and texts unique."""
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise CalibrationError(f"{Path(path).name} has no rows")
    ids, texts = set(), set()
    for r in rows:
        if r.get("split") != expected_split:
            raise CalibrationError(f"row {r.get('id')} in {Path(path).name} is labelled split '{r.get('split')}'")
        if r["label"] not in M.CLASSES:
            raise CalibrationError(f"row {r['id']} has unknown label '{r['label']}'")
        text = (r.get("purpose") or "").strip()
        if not text:
            raise CalibrationError(f"row {r['id']} has an empty purpose")
        if r["id"] in ids or text.lower() in texts:
            raise CalibrationError(f"row {r['id']} duplicates another row")
        ids.add(r["id"])
        texts.add(text.lower())
    return rows


def bundle_context(bundle: str = "customer_support") -> tuple[dict, dict]:
    b = load_bundle(ROOT / "config" / "bundles" / bundle)
    return b["manifest"], b["policy"]


def score_rows(model: CompatibilityModel, rows: list[dict], manifest: dict, policy: dict) -> list[float]:
    aliases = policy.get("aliases") or {}
    allowed = {u: list((aliases.get("allowed") or {}).get(u, [])) for u in manifest["allowed_uses"]}
    forbidden = {u: list((aliases.get("forbidden") or {}).get(u, [])) for u in manifest["forbidden_uses"]}
    allowed.setdefault(manifest["approved_purpose"], [])
    return [model.score_purpose(r["purpose"], allowed, forbidden)["compatibility_raw"] for r in rows]


def fit_platt(raw, y, ridge: float = 1e-3, iters: int = 100) -> tuple[float, float]:
    x = np.asarray(raw, dtype=float)
    t = np.asarray(y, dtype=float)
    X = np.column_stack([x, np.ones_like(x)])
    w = np.zeros(2)
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-(X @ w)))
        g = X.T @ (p - t) + ridge * w
        H = X.T @ (X * (p * (1 - p))[:, None]) + ridge * np.eye(2)
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-10:
            break
    return float(w[0]), float(w[1])


def predict_from_p(p, t_low: float, t_high: float) -> list[str]:
    return ["COMPATIBLE" if v >= t_high else "INCOMPATIBLE" if v <= t_low else "UNCLEAR" for v in p]


def choose_thresholds(p, truth: list[str]) -> tuple[float, float, dict, list[dict]]:
    grid_rows = []
    for t_low in GRID:
        for t_high in GRID:
            if t_high - t_low < MIN_GAP - 1e-9:
                continue
            pred = predict_from_p(p, t_low, t_high)
            s = M.summarise(truth, pred)
            grid_rows.append({"t_low": t_low, "t_high": t_high,
                              "macro_f1": round(s["macro_f1"], 6),
                              "false_allow": s["false_allow"]["estimate"],
                              "false_deny": s["false_deny"]["estimate"],
                              "abstention": s["abstention"]["estimate"],
                              "feasible": s["false_allow"]["estimate"] is not None
                              and s["false_allow"]["estimate"] <= FAR_TARGET + 1e-12})
    feasible = [g for g in grid_rows if g["feasible"]]
    if feasible:
        best = min(feasible, key=lambda g: (-g["macro_f1"], g["t_high"], g["t_low"]))
        met = True
    else:
        best = min(grid_rows, key=lambda g: (g["false_allow"], -g["macro_f1"], g["t_high"], g["t_low"]))
        met = False
    record = {"rule": "maximise calibration macro F1 subject to false allow rate <= FAR_TARGET; "
                      "ties broken by lower t_high then lower t_low",
              "far_target": FAR_TARGET, "constraint_met": met, "grid_size": len(grid_rows),
              "calibration_macro_f1": best["macro_f1"], "calibration_false_allow": best["false_allow"],
              "calibration_false_deny": best["false_deny"], "calibration_abstention": best["abstention"]}
    return best["t_low"], best["t_high"], record, grid_rows


def calibrate(embedder, *, cal_path=CAL_PATH, out_path=THRESHOLDS_PATH, bundle: str = "customer_support",
              model_name: str = "unnamed", provenance: dict | None = None, write: bool = True) -> dict:
    rows = read_split(cal_path, "calibration")
    manifest, policy = bundle_context(bundle)
    probe = AIParams(platt_a=1.0, platt_b=0.0, t_low=0.1, t_high=0.9)
    model = CompatibilityModel(embedder, probe, model_name=model_name)
    raw = score_rows(model, rows, manifest, policy)
    y = [1 if r["label"] == "COMPATIBLE" else 0 for r in rows]
    a, b = fit_platt(raw, y)
    if not a > 0:
        raise CalibrationError("calibration produced a non-positive slope: the score does not order the cases, "
                               "so no thresholds were written")
    p = [1.0 / (1.0 + np.exp(-(a * r + b))) for r in raw]
    truth = [r["label"] for r in rows]
    t_low, t_high, selection, grid = choose_thresholds(p, truth)
    cal_hash = sha256_file(cal_path)
    result = {
        "schema": SCHEMA, "model_version": MODEL_VERSION, "method": METHOD, "model": model_name,
        "bundle": bundle, "platt": {"a": round(a, 8), "b": round(b, 8)},
        "thresholds": {"t_low": t_low, "t_high": t_high},
        "calibration_file": Path(cal_path).name, "calibration_sha256": cal_hash, "n_calibration": len(rows),
        "selection": selection, "embedder": provenance,
        "calibration_brier": round(M.brier(p, y), 6),
        "calibration_ece": round(M.expected_calibration_error(p, y), 6),
        "note": ("Thresholds and Platt parameters were chosen on the calibration split only. The split is author-written "
                 "and is not independent validation. See docs/AI_MODEL_AND_THRESHOLDS.md."),
    }
    if write:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        GRID_OUT.parent.mkdir(parents=True, exist_ok=True)
        with open(GRID_OUT, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(grid[0].keys()))
            w.writeheader()
            w.writerows(grid)
    return result
