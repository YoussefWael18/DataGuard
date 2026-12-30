"""Data behind the DataGuard AI dashboard. Pure functions: they read stored run folders and result files and
return numbers and frames. Nothing here is hard-coded, and nothing here invents activity.

A run is 'AI-assisted' per operation when its evidence file holds a hybrid block with a scored AI assessment.
Deterministic runs have no such block, so they contribute to the deterministic count only.
"""
from __future__ import annotations

from collections import Counter

import pandas as pd

from .run_workspace import load_run, list_runs  # noqa: F401  (list_runs re-exported for callers)

DECISIONS = ("PASS", "WARN", "FAIL")


def collect_runs(outputs_root) -> list[dict]:
    """Loads every readable, consistent run. Unreadable or inconsistent runs are counted separately by the caller."""
    from .run_workspace import open_run
    from .safety import UnsafePathError
    from .run_workspace import TamperedRunError
    loaded = []
    for h in list_runs(outputs_root):
        if h["status"] != "ok":
            continue
        try:
            run = load_run(open_run(outputs_root, h["run_id"]))
        except (UnsafePathError, TamperedRunError, FileNotFoundError, ValueError):
            continue
        s = run["summary"]
        mode = s.get("decision_mode") or ("hybrid" if s.get("hybrid") else "deterministic")
        ai_ops = {op for op, ev in run["evidence"].items()
                  if ((ev or {}).get("hybrid") or {}).get("ai", {}).get("status") == "scored"}
        loaded.append({"run_id": h["run_id"], "started_at": s.get("started_at", ""), "mode": mode,
                       "input_sha": (s.get("input") or {}).get("sha256"),
                       "results": run["results"], "evidence": run["evidence"], "review": run["review"],
                       "ai_scored_ops": ai_ops, "status": s.get("status")})
    return loaded


def decision_rows(runs: list[dict]) -> pd.DataFrame:
    """One row per operation decision across runs."""
    rows = []
    for run in runs:
        for r in run["results"]:
            op = r["operation_id"]
            automated = r.get("automated_decision", r["decision"])
            rows.append({"run_id": run["run_id"], "date": (run["started_at"] or "")[:10], "mode": run["mode"],
                         "operation": op, "decision": r["decision"], "automated": automated,
                         "ai_scored": op in run["ai_scored_ops"],
                         "ai_changed": automated != r["decision"],
                         "review_status": (run["review"].get(op) or {}).get("status", "pending"),
                         "rules": [x["rule_id"] for x in r.get("rules", []) if x.get("severity", x.get("decision")) in ("WARN", "FAIL")]})
    return pd.DataFrame(rows, columns=["run_id", "date", "mode", "operation", "decision", "automated", "ai_scored",
                                       "ai_changed", "review_status", "rules"])


def kpis(df: pd.DataFrame, n_runs: int, n_datasets: int) -> dict:
    counts = {d: int((df["decision"] == d).sum()) if len(df) else 0 for d in DECISIONS}
    pending = int(((df["decision"] != "PASS") & (df["review_status"] == "pending")).sum()) if len(df) else 0
    return {"runs": n_runs, "datasets": n_datasets, "decisions": len(df), **counts,
            "ai_assisted": int(df["ai_scored"].sum()) if len(df) else 0,
            "ai_changed": int(df["ai_changed"].sum()) if len(df) else 0,
            "pending_reviews": pending}


def decision_distribution(df: pd.DataFrame) -> pd.DataFrame:
    counts = Counter(df["decision"]) if len(df) else Counter()
    return pd.DataFrame({"decision": list(DECISIONS), "count": [counts.get(d, 0) for d in DECISIONS]})


def activity_over_time(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["date", "decision", "count"])
    d = df[df["date"] != ""]
    out = d.groupby(["date", "decision"]).size().reset_index(name="count")
    return out


def mode_split(df: pd.DataFrame) -> pd.DataFrame:
    """Decisions made by a deterministic-only run versus decisions in a run with the hybrid AI decision."""
    if df.empty:
        return pd.DataFrame(columns=["approach", "decision", "count"])
    labels = df["mode"].map({"hybrid": "Hybrid (AI-assisted)", "deterministic": "Deterministic only"}).fillna("Other")
    out = pd.DataFrame({"approach": labels, "decision": df["decision"]})
    return out.groupby(["approach", "decision"]).size().reset_index(name="count")


def ai_scores(runs: list[dict]) -> pd.DataFrame:
    """Calibrated scores and raw risk values from the stored hybrid blocks. Only scored assessments are returned."""
    rows = []
    for run in runs:
        for op, ev in run["evidence"].items():
            ai = ((ev or {}).get("hybrid") or {}).get("ai") or {}
            if ai.get("status") != "scored":
                continue
            risk = (ai.get("risk") or {}).get("value")
            rows.append({"run_id": run["run_id"], "operation": op, "compatibility_p": ai.get("compatibility_p"),
                         "compatibility_raw": ai.get("compatibility_raw"), "label": ai.get("label"),
                         "risk": risk})
    return pd.DataFrame(rows, columns=["run_id", "operation", "compatibility_p", "compatibility_raw", "label", "risk"])


def violation_breakdown(runs: list[dict]) -> pd.DataFrame:
    """How often each policy rule fired as a WARN or FAIL, across all stored decisions."""
    c = Counter()
    for run in runs:
        for r in run["results"]:
            for rule in r.get("rules", []):
                sev = rule.get("severity", rule.get("decision"))
                if sev in ("WARN", "FAIL"):
                    c[(rule["rule_id"], sev)] += 1
    if not c:
        return pd.DataFrame(columns=["rule", "severity", "count"])
    return pd.DataFrame([{"rule": k[0], "severity": k[1], "count": v} for k, v in sorted(c.items())])


def preview_frame(df: pd.DataFrame, restricted, sensitive, *, reveal: bool = False, rows: int = 10) -> pd.DataFrame:
    """First rows of an in-memory table. Restricted and sensitive columns are masked unless reveal is True.
    Nothing is written to disk by this function."""
    head = df.head(rows).copy()
    hide = [c for c in head.columns if c in set(restricted) | set(sensitive)]
    if not reveal:
        for c in hide:
            head[c] = "••••"
    return head.astype(str) if not reveal else head


def column_profile(df: pd.DataFrame, restricted, sensitive) -> pd.DataFrame:
    """Column-level metadata: type, missing share, distinct count, and which policy flags apply."""
    rows = []
    for c in df.columns:
        s = df[c]
        rows.append({"column": c, "type": str(s.dtype), "missing_pct": round(100.0 * float(s.isna().mean()), 1),
                     "distinct": int(s.nunique(dropna=True)),
                     "restricted": c in set(restricted), "sensitive": c in set(sensitive),
                     "numeric": bool(pd.api.types.is_numeric_dtype(s))})
    return pd.DataFrame(rows)
