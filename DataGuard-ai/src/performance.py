"""Repeated timing of run_pipeline, with startup measured separately.

Protocol (docs/evaluation/PERFORMANCE.md): fresh subprocess for startup (import + advisor load),
then for each dataset size one discarded warm-up run and N timed runs in-process. Peak Python
allocation (tracemalloc) is measured in a separate pass, because tracing slows execution.
Process RSS and CPU are NOT measured. Results describe this machine only.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "customer_support_data.csv"


def _startup_seconds(repeats: int) -> list[float]:
    code = ("import time;t=time.perf_counter();import src.pipeline as p;"
            "from src.advisor import default_advisor;default_advisor();"
            "print(time.perf_counter()-t)")
    times = []
    for _ in range(repeats):
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
        times.append(float(out.stdout.strip().splitlines()[-1]))
    return times


def _sized_csv(workdir: Path, rows: int) -> Path:
    base = pd.read_csv(SRC)
    reps = -(-rows // len(base))
    big = pd.concat([base] * reps, ignore_index=True).head(rows)
    path = workdir / f"sized_{rows}.csv"
    big.to_csv(path, index=False)
    return path


def _stats(xs: list[float]) -> dict:
    q = statistics.quantiles(xs, n=4) if len(xs) >= 2 else [xs[0], xs[0], xs[0]]
    return {"n": len(xs), "median": statistics.median(xs), "mean": statistics.fmean(xs),
            "stdev": statistics.stdev(xs) if len(xs) > 1 else 0.0, "iqr": q[2] - q[0],
            "min": min(xs), "max": max(xs)}


def run(out_dir: Path, sizes=(1000, 10000, 50000), repeats=10, startup_repeats=5) -> dict:
    from src.manifest import load_bundle
    from src.pipeline import run_pipeline
    b = load_bundle(ROOT / "config" / "bundles" / "customer_support")
    op = [o for o in b["operations"] if o["operation_id"] == "support_performance_report"]
    startup = _startup_seconds(startup_repeats)
    results = {"startup_seconds_fresh_process": _stats(startup), "sizes": {}}
    with tempfile.TemporaryDirectory(prefix="dg_perf_") as tmp:
        tmp = Path(tmp)
        for rows in sizes:
            csv = _sized_csv(tmp, rows)
            run_pipeline(csv, b["manifest"], b["policy"], op, tmp / f"warm_{rows}", mode="full", evidence_mode="legacy")  # discarded
            timings = []
            for i in range(repeats):
                t0 = time.perf_counter()
                run_pipeline(csv, b["manifest"], b["policy"], op, tmp / f"t_{rows}_{i}", mode="full", evidence_mode="legacy")
                timings.append(time.perf_counter() - t0)
            tracemalloc.start()
            run_pipeline(csv, b["manifest"], b["policy"], op, tmp / f"m_{rows}", mode="full", evidence_mode="legacy")
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            results["sizes"][str(rows)] = {
                "rows": rows, "warmup_runs_discarded": 1, "timed_runs": repeats,
                "seconds": _stats(timings), "rows_per_second_median": rows / statistics.median(timings),
                "tracemalloc_peak_mib": peak / (1024 * 1024)}
    results["environment"] = {"python": platform.python_version(), "implementation": platform.python_implementation(),
                              "platform": platform.platform(), "machine": platform.machine(),
                              "cpu_count": os.cpu_count(), "cpu_model": _cpu_model(),
                              "packages": _packages()}
    results["note"] = "Measured on this sandbox only. Not a general performance claim."
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "performance.json").write_text(json.dumps(results, indent=2, sort_keys=True), encoding="utf-8")
    return results


def _cpu_model() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def _packages() -> dict:
    import importlib.metadata as md
    out = {}
    for name in ("pandas", "numpy", "streamlit", "wordllama", "tokenizers", "pyarrow", "pyyaml"):
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            out[name] = None
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/evaluation")
    ap.add_argument("--repeats", type=int, default=10)
    a = ap.parse_args()
    r = run(Path(a.out), repeats=a.repeats)
    for k, v in r["sizes"].items():
        print(k, "rows median %.3fs IQR %.3fs peak %.1f MiB" % (v["seconds"]["median"], v["seconds"]["iqr"],
                                                                 v["tracemalloc_peak_mib"]))
    print("startup median %.2fs" % r["startup_seconds_fresh_process"]["median"])
