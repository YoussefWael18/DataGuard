"""The small analytics / simulated models that operations run. No policy logic lives here."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .spec import KNOWN_KINDS


def _py(obj):
    if isinstance(obj, dict):
        return {str(k): _py(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_py(v) for v in obj]
    if isinstance(obj, np.generic):
        return obj.item()
    return obj


def _encode(series: pd.Series) -> np.ndarray:
    values = series.to_numpy(dtype=float) if pd.api.types.is_numeric_dtype(series) else pd.factorize(series)[0].astype(float)
    sd = values.std()
    return (values - values.mean()) / sd if sd > 0 else values * 0.0


def run_operation_work(df, op: dict) -> dict:
    """The small analytics or simulated model for one operation.

    df may be a TrackedFrame. Only the columns named in fields_used (and the model target)
    are read; the tracker records any other column the code asks for.
    """
    kind = op.get("kind", "report")
    fields = [f for f in op.get("fields_used", []) if f in df.columns]
    feats = df[fields] if fields else pd.DataFrame(index=range(len(df)))
    numeric = feats.select_dtypes(include="number")
    if kind == "report":
        out = {"kind": kind, "rows": len(df), "means": numeric.mean().round(3).to_dict()}
        group = op.get("group_by")  # declared grouping column; only used when it is also a declared field
        if group and group in feats.columns and not numeric.empty:
            out["group_by"] = group
            out["by_group"] = feats.groupby(group)[list(numeric.columns)].mean().round(3).to_dict()
    elif kind == "model":
        target_name = op.get("target", "purchase_history")
        if target_name not in df.columns:
            raise ValueError(f"model target '{target_name}' is not in the data")
        X = np.column_stack([_encode(feats[c]) for c in fields]) if fields else np.zeros((len(df), 0))
        target = df[target_name].to_numpy(float)  # the target is read here, so it is recorded
        design = np.column_stack([np.ones(len(df)), X])
        coef = np.linalg.lstsq(design, target, rcond=None)[0]
        out = {"kind": kind, "model": "linear propensity (simulated)", "target": target_name,
               "coefficients": dict(zip(["intercept"] + fields, np.round(coef, 4)))}
    elif kind == "segmentation":
        out = {"kind": kind, "segments": {}}
        if not numeric.empty:
            seg = pd.qcut(numeric.iloc[:, 0].rank(method="first"), 3, labels=False)
            out["segments"] = seg.value_counts().sort_index().to_dict()
    else:
        raise ValueError(f"unknown operation kind: {kind}")
    return _py(out)


def _generic_output(df, op: dict) -> dict:
    """Unknown kinds get a summary only. No analytics are guessed for them."""
    return _py({"kind": op.get("kind", "unknown"), "status": "generic_not_computed",
                "rows": len(df), "columns": len(df.columns),
                "note": "unknown operation kind: no analytics computed; output is a summary only"})


def compute_output(df, op: dict) -> dict:
    if op.get("kind", "report") in KNOWN_KINDS:
        return run_operation_work(df, op)
    return _generic_output(df, op)
