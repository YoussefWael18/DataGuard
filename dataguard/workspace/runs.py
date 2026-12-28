"""Run workspace: turn one input into one reproducible run folder.

A run folder is outputs/runs/<run_id>/ and contains:
  input/input.csv        ONLY if retain_data=True: the bytes analysed (CSV byte-for-byte; other formats as CSV)
  input_meta.json        schema, row counts, hashes, sensitive-field flags (no row values)
  config/                manifest.json, policy.json, operations.json used for this run
  observations.jsonl     START/COMPLETE/FAIL events from the runtime recorder
  evidence/, reports/, graphs/, processed/, registry.json   pipeline outputs
  trace.json             every step with its inputs, outputs and timing, for the GUI (no row values)
  run.json               status, decisions summary, warnings, timings, software
  review.json            reviewer status and notes (written by the dashboard)

Run folders are never overwritten: a repeated run ID raises FileExistsError.
"""
from __future__ import annotations

import platform
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ..ingestion.input_loader import load_table
from ..policy.manifest import validate_manifest
from ..operations import KNOWN_KINDS, OperationSpec, OperationSpecError
from ..pipeline import PipelineTrace, run_pipeline
from ..lineage import RuntimeLineageRecorder, load_observations, new_run_id
from ..core.utils import read_json, sha256_obj, write_json

SOFTWARE = "dataguard-ai 3.0 (research prototype)"


def prepare_input(data: bytes, name: str, *, fmt: str | None = None, sensitive_fields=()) -> dict:
    """Validate and load one input. Raises InputFormatError with a message that is safe to show."""
    df, meta = load_table(data, fmt=fmt, label=name, sensitive_fields=sensitive_fields)
    if meta["format"] == "csv":
        csv_bytes = data
    else:
        csv_bytes = df.to_csv(index=False).encode("utf-8")
    return {"df": df, "meta": meta, "csv_bytes": csv_bytes}


def _check(name: str, status: str, detail: str) -> dict:
    return {"check": name, "status": status, "detail": detail}


def preflight(prep: dict, manifest: dict, policy: dict, operations: list[dict]) -> list[dict]:
    """Checks run before a run starts. FAIL blocks the run button; WARN is shown and allowed."""
    checks = []
    df, meta = prep["df"], prep["meta"]
    checks.append(_check("input parsed", "PASS",
                         f"{meta['format'].upper()} · {meta['row_count']:,} rows · {meta['column_count']} columns"))
    flagged = meta["privacy"]["contains_sensitive_fields"]
    checks.append(_check("sensitive fields", "WARN" if flagged else "PASS",
                         ("Flagged, not removed: " + ", ".join(flagged)) if flagged else "none flagged"))
    errors = validate_manifest(manifest, list(df.columns))
    checks.append(_check("manifest matches data", "FAIL" if errors else "PASS",
                         "; ".join(errors) if errors else "every registered field is present"))
    if not operations:
        checks.append(_check("operations", "FAIL", "No operations were supplied."))
    for op in operations:
        try:
            spec = OperationSpec.from_dict(op)
        except OperationSpecError as exc:
            checks.append(_check(f"operation {op.get('operation_id', '?')}", "FAIL", str(exc)))
            continue
        missing = [f for f in spec.fields_used if f not in df.columns]
        if spec.kind not in KNOWN_KINDS:
            checks.append(_check(f"operation {spec.operation_id}", "WARN",
                                 f"Unknown kind '{op.get('kind')}': it will be recorded as UNKNOWN and reviewed, never PASS."))
        if missing:
            checks.append(_check(f"operation {spec.operation_id} fields", "WARN", f"Fields not in the data: {missing}"))
        if not (spec.operation_purpose or "").strip():
            checks.append(_check(f"operation {spec.operation_id} purpose", "WARN", "No purpose declared."))
    ids = [o.get("operation_id") for o in operations]
    if len(ids) != len(set(ids)):
        checks.append(_check("operation ids", "FAIL", "Operation IDs must be unique."))
    return checks


def preflight_blocked(checks: list[dict]) -> bool:
    return any(c["status"] == "FAIL" for c in checks)


def execute_run(prep: dict, manifest: dict, policy: dict, operations: list[dict], *, outputs_root,
                run_id: str | None = None, gate: str = "audit", evidence_mode: str = "conservative",
                retain_data: bool = False, advisor=None, reviewer=None, ai_mode: str = "advisory") -> dict:
    """Run the full pipeline into a new run folder. Raises FileExistsError for a reused run ID.

    retain_data=False (default): the table is used in memory only. No input copy and no cleaned
    table are written. Operation summaries (aggregates) and hashes are still written.
    retain_data=True: the input bytes and the cleaned table are also written under the run folder.
    """
    run_id = run_id or new_run_id()
    recorder = RuntimeLineageRecorder(outputs_root, run_id=run_id)
    workdir = recorder.run_dir
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(workdir / "input_meta.json", prep["meta"])  # schema, counts and hashes only; no row values
    if retain_data:
        (workdir / "input").mkdir(parents=True, exist_ok=True)
        (workdir / "input" / "input.csv").write_bytes(prep["csv_bytes"])
    cfg = workdir / "config"
    cfg.mkdir(exist_ok=True)
    write_json(cfg / "manifest.json", manifest)
    write_json(cfg / "policy.json", policy)
    write_json(cfg / "operations.json", operations)
    trace = PipelineTrace()
    with trace.step("ingest", "Read input", outputs=[manifest.get("dataset_id")]) as detail:
        detail.update({k: prep["meta"][k] for k in ("label", "format", "row_count", "column_count", "columns",
                                                    "sha256", "schema_hash")})
        detail["sensitive"] = prep["meta"]["privacy"]["contains_sensitive_fields"]
    try:
        run = run_pipeline(None, manifest, policy, operations, workdir, mode="full", recorder=recorder,
                           gate=gate, evidence_mode=evidence_mode, processed_dir=workdir / "processed",
                           df=prep["df"], dataset_sha256=prep["meta"]["sha256"], retain_data=retain_data,
                           advisor=advisor, reviewer=reviewer, ai_mode=ai_mode, trace=trace)
        status, error = "ok", None
    except Exception as exc:  # the run folder keeps what was written, with the failure stated
        run, status, error = None, "failed", f"{type(exc).__name__}: {exc}"
    write_json(workdir / "trace.json", trace.as_dict())
    summary = {
        "run_id": run_id, "status": status, "error": error, "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "software": SOFTWARE, "gate": gate, "evidence_mode": evidence_mode,
        "advisor": getattr(advisor, "model_name", None),
        "ai": {"mode": ai_mode, "models": reviewer.model_info()} if reviewer is not None else None,
        "retention": {"retain_data": bool(retain_data),
                      "stored": ["input_meta.json", "config/", "observations.jsonl", "evidence/", "reports/",
                                 "graphs/", "processed/*.json (aggregates)", "trace.json", "run.json"]
                               + (["input/input.csv", "processed/cleaned_*.csv"] if retain_data else []),
                      "not_stored": [] if retain_data else ["input/input.csv", "processed/cleaned_*.csv"]},
        "input": {"label": prep["meta"]["label"], "format": prep["meta"]["format"],
                  "sha256": prep["meta"]["sha256"], "schema_hash": prep["meta"]["schema_hash"],
                  "row_count": prep["meta"]["row_count"], "raw_rows_stored": bool(retain_data)},
        "config_sha256": sha256_obj({"manifest": manifest, "policy": policy, "operations": operations}),
        "observation_count": len(recorder.observations), "warnings": list(recorder.warnings),
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
                        "pandas": pd.__version__, "numpy": np.__version__},
    }
    if run is not None:
        summary["total_seconds"] = run["total_seconds"]
        summary["timings"] = run["timings"]
        summary["decisions"] = {r["operation_id"]: r["decision"] for r in run["results"]}
        summary["ai_changed"] = [r["operation_id"] for r in run["results"] if r.get("ai_changed_decision")]
    write_json(workdir / "run.json", summary)
    if run is None:
        raise RuntimeError(error)
    return summary


_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def delete_run(outputs_root, run_id: str) -> None:
    """Delete one run folder. Only names matching the run-ID pattern inside outputs/runs are removed."""
    if not _RUN_ID.match(run_id or ""):
        raise ValueError("invalid run ID")
    base = (Path(outputs_root) / "runs").resolve()
    target = (base / run_id).resolve()
    if target.parent != base or not target.is_dir():
        raise FileNotFoundError(f"no run named {run_id}")
    shutil.rmtree(target)


def list_runs(outputs_root) -> list[dict]:
    base = Path(outputs_root) / "runs"
    if not base.exists():
        return []
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        p = d / "run.json"
        if p.exists():
            try:
                s = read_json(p)
                out.append({"run_id": s["run_id"], "status": s["status"], "started_at": s["started_at"],
                            "input": s["input"]["label"], "gate": s["gate"]})
            except (ValueError, KeyError):
                out.append({"run_id": d.name, "status": "unreadable", "started_at": "", "input": "", "gate": ""})
    return out


def load_run(run_dir) -> dict:
    run_dir = Path(run_dir)
    summary = read_json(run_dir / "run.json")
    results = read_json(run_dir / "reports" / "results_full.json") if (run_dir / "reports" / "results_full.json").exists() else []
    observations, obs_warnings = load_observations(run_dir)
    evidence = {}
    for p in sorted((run_dir / "evidence").glob("*.json")) if (run_dir / "evidence").exists() else []:
        evidence[p.stem] = read_json(p)
    review = read_json(run_dir / "review.json") if (run_dir / "review.json").exists() else {}
    return {"summary": summary, "results": results, "observations": observations,
            "observation_warnings": obs_warnings, "evidence": evidence, "review": review}


def save_review(run_dir, review: dict) -> None:
    write_json(Path(run_dir) / "review.json", review)


def run_markdown(run: dict) -> str:
    s = run["summary"]
    lines = [f"# DataGuard AI run {s['run_id']}", "",
             f"Status: **{s['status']}** · gate: {s['gate']} · evidence: {s['evidence_mode']} · {s['software']}", "",
             f"Input: {s['input']['label']} ({s['input']['format']}, {s['input']['row_count']} rows), "
             f"SHA-256 `{s['input']['sha256']}`", "",
             "Raw rows are not stored. Observations are runtime records of instrumented boundaries only.", "",
             "## Findings", "", "| operation | decision | classification | rule | observation | review |",
             "|---|---|---|---|---|---|"]
    review = run.get("review", {})
    for r in run["results"]:
        rv = review.get(r["operation_id"], {}).get("status", "pending")
        lines.append(f"| {r['operation_id']} | {r['decision']} | {r['classification']} | {r['triggered_rule']} | "
                     f"{(r.get('observation') or {}).get('status', 'n/a')} | {rv} |")
    lines += ["", "## Warnings", ""] + ([f"- {w}" for w in s["warnings"] + run["observation_warnings"]] or ["- none"])
    return "\n".join(lines) + "\n"
