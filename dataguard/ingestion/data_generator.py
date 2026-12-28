"""Synthetic Customer Support Dataset. No real personal data is used."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = [
    "customer_id", "age", "city", "email", "phone", "support_category",
    "response_time", "resolution_time", "satisfaction_score",
    "purchase_history", "created_at",
]
CITIES = ["Cairo", "Alexandria", "Giza", "Luxor", "Aswan", "Tanta", "Mansoura", "Suez"]
CATEGORIES = ["billing", "technical", "account", "shipping", "general"]


def generate_customer_support_data(n_rows: int = 1000, seed: int = 42) -> pd.DataFrame:
    """Return a deterministic synthetic dataset.

    response_time / resolution_time are in minutes, purchase_history is the
    number of past orders, emails use the reserved example.com domain and the
    phone numbers use a fictional 555 prefix.
    """
    rng = np.random.default_rng(seed)
    idx = np.arange(1, n_rows + 1)
    response = np.round(rng.lognormal(mean=3.0, sigma=0.6, size=n_rows), 1)
    resolution = np.round(response + rng.lognormal(mean=4.0, sigma=0.7, size=n_rows), 1)
    satisfaction = np.clip(
        np.round(4.5 - 0.01 * response - 0.002 * resolution + rng.normal(0, 0.7, n_rows)), 1, 5
    ).astype(int)
    created = pd.Timestamp("2025-01-01") + pd.to_timedelta(
        rng.integers(0, 365 * 24 * 60, n_rows), unit="m"
    )
    return pd.DataFrame(
        {
            "customer_id": [f"C{i:06d}" for i in idx],
            "age": np.clip(np.round(rng.normal(38, 12, n_rows)), 18, 80).astype(int),
            "city": rng.choice(CITIES, n_rows),
            "email": [f"user{i:06d}@example.com" for i in idx],
            "phone": [f"555-{p:04d}" for p in rng.integers(0, 10000, n_rows)],
            "support_category": rng.choice(CATEGORIES, n_rows, p=[0.25, 0.30, 0.20, 0.15, 0.10]),
            "response_time": response,
            "resolution_time": resolution,
            "satisfaction_score": satisfaction,
            "purchase_history": rng.poisson(3, n_rows).astype(int),
            "created_at": created.strftime("%Y-%m-%d %H:%M"),
        }
    )[COLUMNS]


def inject_quality_issues(df: pd.DataFrame, kind: str, seed: int = 0) -> pd.DataFrame:
    """Return a copy of df with duplicated rows or missing values."""
    rng = np.random.default_rng(seed)
    if kind == "duplicates":
        dup = df.sample(frac=0.10, random_state=seed)
        return pd.concat([df, dup], ignore_index=True)
    if kind == "missing_values":
        out = df.copy()
        for col in ("response_time", "satisfaction_score"):
            out[col] = out[col].astype(float)
            rows = rng.choice(len(out), size=max(1, int(0.05 * len(out))), replace=False)
            out.loc[out.index[rows], col] = np.nan
        return out
    raise ValueError(f"unknown quality issue: {kind}")


def save_raw(df: pd.DataFrame, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path
