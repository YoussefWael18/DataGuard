"""Runs scenario_protocol cases through the full pipeline and through two baselines.

Each case gets its own temporary workdir. Expected decisions were fixed by scenario_protocol before this
module runs; nothing here writes to them.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from .baselines import lineage_only_check, rule_only_check
from .lineage import LineageGraph
from .pipeline import run_pipeline
from .scenario_protocol import materialise


def _graph_for(case: dict) -> LineageGraph:
    """Minimal lineage for the baseline: the dataset feeds the declared output, if the operation names one."""
    g = LineageGraph()
    dataset = case["manifest"]["dataset_id"]
    op = case["operation"]
    g.add_node(dataset, "dataset", "dataset", None)
    if op.get("output_asset"):
        g.add_node(op["output_asset"], "output", "output", op["operation_id"])
        g.add_edge(dataset, op["output_asset"], op["operation_id"])
    return g


def run_case(case: dict, *, workdir: Path | None = None) -> dict:
    tmp = Path(workdir) if workdir is not None else Path(tempfile.mkdtemp(prefix="dg_scn_"))
    tmp.mkdir(parents=True, exist_ok=True)
    csv_path = materialise(case, tmp)
    columns = list(__import__("pandas").read_csv(csv_path, nrows=0).columns)
    t0 = time.perf_counter()
    run = run_pipeline(csv_path, case["manifest"], case["policy"], [case["operation"]], tmp / "pipeline",
                       mode="full", registered_columns=case["registered_columns"], gate="audit",
                       evidence_mode="legacy")  # pinned: the frozen 210-case results were produced under legacy
    elapsed = time.perf_counter() - t0
    result = run["results"][0]
    rule = rule_only_check(case["manifest"], case["operation"], columns)
    lineage = lineage_only_check(case["operation"], _graph_for(case), case["manifest"]["dataset_id"])
    return {"case_id": case["case_id"], "family": case["family"], "bundle": case["bundle"],
            "expected": case["expected_decision"],
            "pipeline": result["decision"], "pipeline_rule": result.get("triggered_rule"),
            "rule_only": rule["decision"], "lineage_only": lineage["decision"],
            "pipeline_seconds": elapsed}
