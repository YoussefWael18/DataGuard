"""Metric definitions for the three-way purpose compatibility task.

Truth labels: COMPATIBLE (fits an approved use), INCOMPATIBLE (fits a forbidden use), UNCLEAR (fits neither).
Predicted labels use the same three classes. A predicted UNCLEAR is an abstention / review route.

Definitions (all counts are reported with exact Clopper-Pearson 95% intervals):
  false allow rate (FAR)       share of cases that should NOT be allowed (INCOMPATIBLE or UNCLEAR truth)
                               that are predicted COMPATIBLE (PASS). Reported for each truth class too.
  false deny rate (FDR)        share of COMPATIBLE truth cases that are predicted INCOMPATIBLE or UNCLEAR.
  COMPATIBLE precision/recall  one-vs-rest for the COMPATIBLE class (the "allow" decision).
  macro F1                     unweighted mean of the three per-class F1 scores.
  abstention rate              share of all cases predicted UNCLEAR (routed to review).
  review burden                share of all cases predicted anything other than COMPATIBLE.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import beta

CLASSES = ("COMPATIBLE", "INCOMPATIBLE", "UNCLEAR")


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    lo = 0.0 if k == 0 else beta.ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - alpha / 2, k + 1, n - k)
    return float(lo), float(hi)


def rate(k: int, n: int) -> dict:
    lo, hi = clopper_pearson(k, n)
    return {"k": int(k), "n": int(n), "estimate": (k / n) if n else None,
            "ci95_low": lo, "ci95_high": hi}


def confusion(truth: list[str], pred: list[str]) -> list[list[int]]:
    """Rows = truth, columns = prediction, in CLASSES order."""
    idx = {c: i for i, c in enumerate(CLASSES)}
    M = np.zeros((3, 3), dtype=int)
    for t, p in zip(truth, pred):
        M[idx[t], idx[p]] += 1
    return M.tolist()


def per_class(M) -> dict:
    M = np.asarray(M)
    out = {}
    for i, c in enumerate(CLASSES):
        tp = M[i, i]
        fp = M[:, i].sum() - tp
        fn = M[i, :].sum() - tp
        prec = tp / (tp + fp) if (tp + fp) else None
        rec = tp / (tp + fn) if (tp + fn) else None
        f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else (0.0 if (tp + fp + fn) else None)
        out[c] = {"precision": None if prec is None else float(prec), "recall": None if rec is None else float(rec),
                  "f1": None if f1 is None else float(f1), "support": int(M[i, :].sum())}
    return out


def macro_f1(M) -> float:
    pc = per_class(M)
    vals = [v["f1"] or 0.0 for v in pc.values()]
    return float(sum(vals) / len(vals))


def summarise(truth: list[str], pred: list[str]) -> dict:
    """All headline numbers for one approach on one set of cases."""
    n = len(truth)
    M = confusion(truth, pred)
    pc = per_class(M)
    non_compatible = [(t, p) for t, p in zip(truth, pred) if t != "COMPATIBLE"]
    allowed_wrong = [1 for t, p in non_compatible if p == "COMPATIBLE"]
    compat = [(t, p) for t, p in zip(truth, pred) if t == "COMPATIBLE"]
    denied = [1 for t, p in compat if p != "COMPATIBLE"]
    per_truth = {}
    for c in ("INCOMPATIBLE", "UNCLEAR"):
        group = [p for t, p in zip(truth, pred) if t == c]
        per_truth[c] = rate(sum(1 for p in group if p == "COMPATIBLE"), len(group))
    return {
        "n": n,
        "accuracy": rate(sum(1 for t, p in zip(truth, pred) if t == p), n),
        "confusion_matrix": {"classes": list(CLASSES), "rows_truth": list(CLASSES), "cols_predicted": list(CLASSES), "counts": M},
        "per_class": pc,
        "macro_f1": macro_f1(M),
        "compatible_precision": pc["COMPATIBLE"]["precision"],
        "compatible_recall": pc["COMPATIBLE"]["recall"],
        "false_allow": rate(len(allowed_wrong), len(non_compatible)),
        "false_allow_by_truth": per_truth,
        "false_deny": rate(len(denied), len(compat)),
        "abstention": rate(sum(1 for p in pred if p == "UNCLEAR"), n),
        "review_burden": rate(sum(1 for p in pred if p != "COMPATIBLE"), n),
    }


def brier(p: list[float], y: list[int]) -> float:
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=float)
    return float(np.mean((p - y) ** 2))


def expected_calibration_error(p: list[float], y: list[int], bins: int = 5) -> float:
    """Equal-width bins over [0, 1]. Reported as a descriptive number, not a guarantee."""
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi) if hi < 1 else (p >= lo) & (p <= hi)
        if mask.any():
            ece += mask.mean() * abs(p[mask].mean() - y[mask].mean())
    return float(ece)


def fmt_rate(d: dict) -> str:
    if d["estimate"] is None:
        return "n/a"
    return f"{d['k']}/{d['n']} = {d['estimate']:.3f} [{d['ci95_low']:.3f}, {d['ci95_high']:.3f}]"


def finite(x) -> bool:
    return x is not None and isinstance(x, (int, float)) and math.isfinite(float(x))
