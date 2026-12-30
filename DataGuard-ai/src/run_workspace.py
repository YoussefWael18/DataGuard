"""Run workspace: turn one input into one reproducible run folder.

A run folder is outputs/runs/<run_id>/ and contains:
  input/input.csv        ONLY if retain_data=True: the bytes analysed (CSV byte-for-byte; other formats as CSV)
  input_meta.json        schema, row counts, hashes, sensitive-field flags (no row values)
  config/                manifest.json, policy.json, operations.json used for this run
  observations.jsonl     START/COMPLETE/FAIL events from the runtime recorder
  evidence/, reports/, graphs/, processed/, registry.json   pipeline outputs
  run.json               status, decisions summary, warnings, timings, software
  review.json            reviewer status and notes (written by the dashboard)

Run folders are never overwritten: a repeated run ID raises FileExistsError.
"""
from __future__ import annotations

import functools
import os
import platform
import shutil
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .dataset import load_dataset
from .manifest import validate_manifest
from .operation import KNOWN_KINDS, OperationSpec, OperationSpecError
from .pipeline import run_pipeline
from .hybrid import describe as describe_hybrid
from .safety import UnsafePathError, safe_join, validate_id, validate_operations
from .runtime_lineage import RuntimeLineageRecorder, load_observations, new_run_id
from .utils import read_json, sha256_obj, write_json

SOFTWARE = "DataGuard AI (research prototype)"


def prepare_input(data: bytes, name: str, *, fmt: str | None = None, sensitive_fields=(),
                  schema: dict | None = None) -> dict:
    """Validate and load one input through the shared dataset interface. Raises InputFormatError with a
    message that is safe to show."""
    df, meta = load_dataset(data, fmt=fmt, label=name, schema=schema, sensitive_fields=sensitive_fields)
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
    id_problems = validate_operations(operations, manifest.get("dataset_id") if isinstance(manifest, dict) else None)
    checks.append(_check("identifiers", "FAIL" if id_problems else "PASS",
                         "; ".join(id_problems) if id_problems else "all run, operation and asset names are safe"))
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


class PermissionSetupError(RuntimeError):
    """A run folder could not be made owner-only, or a symbolic link was found inside it. The run is not
    reported as successful when this is raised."""


@contextmanager
def private_file_creation():
    """POSIX: files and folders created inside the block get owner-only modes (umask 077). This changes the
    process-wide umask, so it must not run while another thread creates files. No effect on Windows, where
    the user profile's ACLs apply instead."""
    if os.name != "posix":
        yield
        return
    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


def _private_umask(func):
    """Run func inside private_file_creation() so that every file it writes is owner-only on POSIX."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with private_file_creation():
            return func(*args, **kwargs)
    return wrapper


@_private_umask
def execute_run(prep: dict, manifest: dict, policy: dict, operations: list[dict], *, outputs_root,
                run_id: str | None = None, gate: str = "audit", evidence_mode: str = "conservative",
                retain_data: bool = False, advisor=None, hybrid: dict | None = None) -> dict:
    """Run the full pipeline into a new run folder. Raises FileExistsError for a reused run ID.
    Permissions: files and folders are created owner-only (POSIX) and restricted again after the run. A
    failure to restrict raises PermissionSetupError; it is never ignored.

    retain_data=False (default): the table is used in memory only. No input copy and no cleaned
    table are written. Operation summaries (aggregates) and hashes are still written.
    retain_data=True: the input bytes and the cleaned table are also written under the run folder.
    """
    run_id = validate_id(new_run_id() if run_id is None else run_id, "run_id")
    problems = validate_operations(operations, manifest.get("dataset_id"))
    if problems:  # validated before any run folder is created
        raise UnsafePathError("; ".join(problems))
    recorder = RuntimeLineageRecorder(outputs_root, run_id=run_id)
    workdir = recorder.run_dir
    restrict_permissions(workdir)  # before any sensitive file is written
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
    try:
        run = run_pipeline(None, manifest, policy, operations, workdir, mode="full", recorder=recorder,
                           gate=gate, evidence_mode=evidence_mode, processed_dir=workdir / "processed",
                           df=prep["df"], dataset_sha256=prep["meta"]["sha256"], retain_data=retain_data,
                           advisor=advisor, hybrid=hybrid)
        status, error = "ok", None
    except Exception as exc:  # the run folder keeps what was written, with the failure stated
        run, status, error = None, "failed", f"{type(exc).__name__}: {exc}"
    summary = {
        "run_id": run_id, "status": status, "error": error, "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "software": SOFTWARE, "gate": gate, "evidence_mode": evidence_mode,
        "advisor": getattr(advisor, "model_name", None),
        "decision_mode": "hybrid" if hybrid is not None else "deterministic",
        "hybrid": describe_hybrid(hybrid),
        "retention": {"retain_data": bool(retain_data),
                      "stored": ["input_meta.json", "config/", "observations.jsonl", "evidence/", "reports/",
                                 "graphs/", "processed/*.json (aggregates)", "run.json"]
                               + (["input/input.csv", "processed/cleaned_*.csv"] if retain_data else []),
                      "not_stored": [] if retain_data else ["input/input.csv", "processed/cleaned_*.csv"]},
        "input": {"label": prep["meta"]["label"], "format": prep["meta"]["format"],
                  "sha256": prep["meta"]["sha256"], "schema_hash": prep["meta"]["schema_hash"],
                  "row_count": prep["meta"]["row_count"], "raw_rows_stored": bool(retain_data),
                  "schema": prep["meta"].get("schema")},
        "config_sha256": sha256_obj({"manifest": manifest, "policy": policy, "operations": operations}),
        "observation_count": len(recorder.observations), "warnings": list(recorder.warnings),
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
                        "pandas": pd.__version__, "numpy": np.__version__},
    }
    if run is not None:
        summary["total_seconds"] = run["total_seconds"]
        summary["timings"] = run["timings"]
        summary["decisions"] = {r["operation_id"]: r["decision"] for r in run["results"]}
    write_json(workdir / "run.json", summary)
    restrict_permissions(workdir)
    if run is None:
        raise RuntimeError(error)
    return summary


def restrict_permissions(path) -> None:
    """Owner-only permissions for a run folder (POSIX): 0700 for folders, 0600 for files. A symbolic link
    inside the run folder is refused rather than followed or skipped. Any failure raises
    PermissionSetupError. On Windows the ACLs of the user profile apply and this is a no-op."""
    if os.name != "posix":
        return
    root = Path(path)
    if root.is_symlink():
        raise PermissionSetupError("refusing to change permissions of a symbolic link")
    for p in [root, *root.rglob("*")]:
        if p.is_symlink():
            raise PermissionSetupError(f"a symbolic link was found inside the run folder: {p.name}")
        try:
            os.chmod(p, 0o700 if p.is_dir() else 0o600)
        except OSError as exc:
            raise PermissionSetupError(f"could not restrict permissions on {p.name}: {exc.strerror}") from exc


def delete_run(outputs_root, run_id: str) -> None:
    """Delete one run folder. Only names matching the run-ID pattern inside outputs/runs are removed."""
    validate_id(run_id, "run_id")
    target = safe_join(Path(outputs_root) / "runs", run_id)
    if not target.is_dir():
        raise FileNotFoundError(f"no run named {run_id}")
    shutil.rmtree(target)


class TamperedRunError(ValueError):
    """A run folder's run.json does not describe the folder it sits in. The run is not opened."""


def open_run(outputs_root, run_id: str) -> Path:
    """Return the folder of an existing run, or raise. The run ID is validated; a symbolic link at the runs
    folder or at the run folder is refused; and run.json, when present, must name the same run as the folder.
    The folder name is the identity of a run: the ID stored inside run.json is never used to build a path."""
    rid = validate_id(run_id, "run_id")
    base = Path(outputs_root) / "runs"
    if base.is_symlink():
        raise UnsafePathError("the runs folder is a symbolic link")
    target = safe_join(base, rid)
    if not target.is_dir():
        raise FileNotFoundError(f"no run named {rid}")
    summary = target / "run.json"
    if summary.exists():
        try:
            named = read_json(summary).get("run_id")
        except (ValueError, AttributeError) as exc:
            raise TamperedRunError(f"the run.json of {rid} is unreadable") from exc
        if named != rid:
            raise TamperedRunError(f"the run.json of {rid} does not name that run")
    return target


def list_runs(outputs_root) -> list[dict]:
    """Runs found in outputs/runs. The folder name is the run ID. Links and invalid names are skipped; a run
    whose run.json names another run is listed with status 'inconsistent' and cannot be opened."""
    base = Path(outputs_root) / "runs"
    if not base.exists() or base.is_symlink():
        return []
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        if d.is_symlink() or not d.is_dir():
            continue
        try:
            rid = validate_id(d.name, "run_id")
        except UnsafePathError:
            continue
        p = d / "run.json"
        if not p.exists():
            continue
        try:
            s = read_json(p)
            if s.get("run_id") != rid:
                out.append({"run_id": rid, "status": "inconsistent", "started_at": "", "input": "", "gate": ""})
                continue
            out.append({"run_id": rid, "status": s["status"], "started_at": s["started_at"],
                        "input": s["input"]["label"], "gate": s["gate"]})
        except (ValueError, KeyError, TypeError):
            out.append({"run_id": rid, "status": "unreadable", "started_at": "", "input": "", "gate": ""})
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
