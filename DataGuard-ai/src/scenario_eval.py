"""Runs a frozen scenario split and computes the metrics pre-registered in docs/evaluation/SCENARIO_PROTOCOL.md.

Usage:  python -m src.scenario_eval --split heldout --out results/evaluation
The split's manifest is re-generated and checked against the frozen file before any case runs.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .scenario_protocol import generate, manifest_for
from .scenario_runner import run_case

BOOT_SEED = 20261224
N_BOOT = 9999
LABELS = ["PASS", "WARN", "FAIL"]


def _flag_metrics(exp: np.ndarray, pred: np.ndarray) -> dict:
    exp_flag, pred_flag = exp != "PASS", pred != "PASS"
    tp = int((exp_flag & pred_flag).sum())
    fp = int((~exp_flag & pred_flag).sum())
    fn = int((exp_flag & ~pred_flag).sum())
    tn = int((~exp_flag & ~pred_flag).sum())
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = (2 * prec * rec / (prec + rec)) if prec and rec else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec, "f1": f1,
            "false_allow": fn, "false_allow_rate": fn / (tp + fn) if tp + fn else None,
            "false_deny": fp, "false_deny_rate": fp / (fp + tn) if fp + tn else None,
            "violations_detected": tp, "review_burden": float(pred_flag.mean()) if len(pred) else None,
            "warn_rate": float((pred == "WARN").mean()) if len(pred) else None}


def _cluster_bootstrap_false_allow(df: pd.DataFrame, pred_col: str) -> dict:
    """Clusters are families. Resample families with replacement; the statistic is the pooled
    false-allow rate over the resampled cases. 9,999 resamples, fixed seed."""
    rng = np.random.default_rng(BOOT_SEED)
    fams = sorted(df["family"].unique())
    groups = {f: df[df["family"] == f] for f in fams}
    rates = []
    for _ in range(N_BOOT):
        pick = rng.choice(len(fams), size=len(fams), replace=True)
        sample = pd.concat([groups[fams[i]] for i in pick])
        exp_flag = sample["expected"] != "PASS"
        fa = int((exp_flag & (sample[pred_col] == "PASS")).sum())
        denom = int(exp_flag.sum())
        if denom:
            rates.append(fa / denom)
    arr = np.array(rates)
    return {"ci95_low": float(np.percentile(arr, 2.5)), "ci95_high": float(np.percentile(arr, 97.5)),
            "resamples": N_BOOT, "seed": BOOT_SEED, "clusters": len(fams)}


def run_split(split: str, out_dir: Path, *, expect_manifest: Path | None = None) -> dict:
    current = manifest_for(split)
    if expect_manifest is not None:
        frozen = json.loads(Path(expect_manifest).read_text(encoding="utf-8"))
        if frozen.get("split_sha256") != current["split_sha256"]:
            raise RuntimeError("split does not match the frozen manifest; refusing to run")
    cases = generate(split)
    rows = []
    with tempfile.TemporaryDirectory(prefix="dg_eval_") as tmp:
        for c in cases:
            rows.append(run_case(c, workdir=Path(tmp) / c["case_id"]))
    df = pd.DataFrame(rows)
    df["bundle"] = df["bundle"].astype(str)
    summary = {}
    for approach in ("pipeline", "rule_only", "lineage_only"):
        exp, pred = df["expected"].to_numpy(), df[approach].to_numpy()
        acc3 = float((exp == pred).mean())
        summary[approach] = {
            "accuracy_three_class": acc3,
            **_flag_metrics(exp, pred),
            "false_allow_bootstrap": _cluster_bootstrap_false_allow(df, approach),
            "confusion_expected_by_predicted": pd.crosstab(df["expected"], df[approach]).reindex(
                index=LABELS, columns=LABELS, fill_value=0).to_dict(),
        }
    per_family = {}
    for fam, g in df.groupby("family"):
        per_family[fam] = {"n": int(len(g)), **{a: float((g["expected"] == g[a]).mean()) for a in
                                                ("pipeline", "rule_only", "lineage_only")}}
    disagreements = df[df["expected"] != df["pipeline"]][["case_id", "family", "expected", "pipeline",
                                                          "pipeline_rule"]]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / f"{split}_cases.csv", index=False)
    result = {"split": split, "generator_version": current["generator_version"], "cases": len(df),
              "split_sha256": current["split_sha256"], "summary": summary, "per_family_accuracy": per_family,
              "pipeline_disagreements": disagreements.to_dict(orient="records"),
              "pipeline_seconds_median": float(df["pipeline_seconds"].median()),
              "note": "Author-written scenarios. Not independent evidence."}
    (out_dir / f"{split}_results.json").write_text(json.dumps(result, indent=2, sort_keys=True, default=float),
                                                   encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["development", "heldout"])
    ap.add_argument("--out", default="results/evaluation")
    ap.add_argument("--frozen", default=None, help="frozen manifest to check against before running")
    args = ap.parse_args(argv)
    res = run_split(args.split, Path(args.out), expect_manifest=Path(args.frozen) if args.frozen else None)
    p = res["summary"]["pipeline"]
    print(f"{args.split}: {res['cases']} cases; pipeline false allows {p['false_allow']} "
          f"(rate {p['false_allow_rate']}); three-class accuracy {p['accuracy_three_class']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
