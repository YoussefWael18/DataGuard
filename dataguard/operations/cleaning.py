"""Deterministic cleaning step shared by every operation."""
from __future__ import annotations

import pandas as pd


def clean_data(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop exact duplicates, fill missing numbers with the median and text with 'unknown'."""
    rows_in = len(df)
    out = df.drop_duplicates().copy()
    missing = int(out.isna().sum().sum())
    numeric = list(out.select_dtypes(include="number").columns)
    for col in numeric:
        out[col] = out[col].fillna(out[col].median())
    for col in [c for c in out.columns if c not in numeric]:
        out[col] = out[col].fillna("unknown")
    out = out.reset_index(drop=True)
    return out, {"rows_in": rows_in, "rows_out": len(out), "duplicates_removed": rows_in - len(out),
                 "missing_values_filled": missing}
