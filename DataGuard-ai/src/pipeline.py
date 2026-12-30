"""Small end-to-end pipeline.

mode = "none"          data work only (clean and run operations), no DataGuard checks
       "rule_only"     baseline: basic rule checks, no lineage
       "lineage_only"  baseline: lineage and dependency query, no purpose comparison
       "full"          validate, hash, lineage, purpose detection, impact, evidence, reports

Instrumentation (only when a RuntimeLineageRecorder is passed):
  - register_dataset, clean_data, and for each operation two boundaries: "<op>.features"
    (builds the feature table the operation reads) and "<op>.run" (computes the output).
  - A lineage edge is labelled observed only when the boundary that produced it completed.
    Downstream publishing steps have no code here, so their edges stay declared.
  - An exception inside an operation is caught per operation: the result is marked failed,
    no output is written, and the output's lineage is not labelled observed.

Data retention: by default the cleaned table is not written to disk and no raw rows are
kept after the run. Pass retain_data=True to write the cleaned CSV (demo and reproducibility).

Advisor: an optional advisory.Advisor adds result["advisory"] (suggestions only). It never changes
decision, classification or triggered_rule.

Gate: "audit" (default) reports would_block for FAIL decisions. "gate" does not write the
output of a FAIL decision. This is a simulated output filter, not an access control.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

from .advisor import advise_operation
from .decision_fusion import apply as apply_fusion, fuse
from .baselines import lineage_only_check, rule_only_check
from .evidence import build_evidence, build_propagated_evidence
from .gate import MODES as GATE_MODES, gate_outcome
from .dataset import load_dataset
from .input_loader import describe_table
from .lineage import LineageGraph
from .manifest import ManifestError, validate_manifest
from .operation import KNOWN_KINDS, TrackedFrame, declared_target
from .purpose_detector import check_operation, prepare_policy
from .purpose_taint import detect_propagated, effective_policy
from .reports import summary_markdown, write_result_reports
from .runtime_lineage import correlate, observation_status
from .safety import UnsafePathError, safe_join, safe_write_json, validate_operations
from .utils import Timers, now_iso, sha256_file, sha256_obj, write_json

MODES = ("none", "rule_only", "lineage_only", "full")
EVIDENCE_MODES = ("legacy", "conservative")


# --------------------------------------------------------------------------
# data work
# --------------------------------------------------------------------------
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
        target_name = declared_target(op)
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


def _compute_output(df, op: dict) -> dict:
    if op.get("kind", "report") in KNOWN_KINDS:
        return run_operation_work(df, op)
    return _generic_output(df, op)


# --------------------------------------------------------------------------
# step records and lineage
# --------------------------------------------------------------------------
def _step(name, operation_id, inputs, outputs, *, boundary=None, **extra) -> dict:
    return {"step": name, "operation_id": operation_id, "boundary": boundary, "inputs": list(inputs),
            "outputs": [{"id": i, "type": t, "description": d} for i, t, d in outputs],
            "timestamp": now_iso(), **extra}


def feature_asset(op: dict) -> str:
    return op.get("feature_asset") or f"{op['output_asset']}_features"


def base_steps(dataset_id: str, clean_stats: dict | None = None) -> list[dict]:
    cleaned = f"cleaned_{dataset_id}"
    return [
        _step("register_dataset", "register_dataset", [], [(dataset_id, "raw_dataset", "Raw customer support dataset")],
              boundary="register_dataset"),
        _step("clean_data", "clean_data", [dataset_id],
              [(cleaned, "cleaned_dataset", "Deduplicated dataset with missing values filled")],
              boundary="clean_data", **(clean_stats or {})),
    ]


def operation_steps(op: dict, dataset_id: str) -> list[dict]:
    """features (instrumented) -> output (instrumented) -> downstream consumers (declared only)."""
    op_id, out = op["operation_id"], op["output_asset"]
    feat = feature_asset(op)
    chain = op.get("downstream_chain")
    if chain is None:
        chain = [f"{out}_dashboard"]
    kind = op.get("kind", "report")
    steps = [
        _step("build_features", op_id, [f"cleaned_{dataset_id}"],
              [(feat, "feature_table", f"Feature table built from fields {op.get('fields_used', [])}")],
              boundary=f"{op_id}.features"),
        _step("run_operation", op_id, [feat], [(out, kind, f"Output of {op_id}")], boundary=f"{op_id}.run"),
    ]
    prev = out
    for i, asset in enumerate(chain):
        steps.append(_step("publish", op_id, [prev],
                           [(asset, "dashboard" if i == 0 else "export", f"Downstream consumer of {out}")],
                           boundary=None))
        prev = asset
    return steps


def build_lineage(steps: list[dict], provenance: dict | None = None, declared: dict | None = None) -> LineageGraph:
    """provenance maps boundary id -> provenance attributes. A step whose boundary is missing or
    not in provenance gets `declared` (or nothing, when no recorder was used: the v1 behaviour)."""
    graph = LineageGraph()
    for s in steps:
        if provenance is None:
            p = {}
        else:
            p = provenance.get(s.get("boundary")) or dict(declared or {})
        for o in s["outputs"]:
            graph.add_node(o["id"], o["type"], o["description"], s["operation_id"], s["timestamp"], **p)
        for i in s["inputs"]:
            for o in s["outputs"]:
                graph.add_edge(i, o["id"], s["operation_id"], **p)
    return graph


def _provenance_for(corr: dict, run_id: str, *, failed: bool = False) -> dict:
    """Only a completed, high or medium confidence match counts as observed."""
    obs = corr.get("observation")
    if failed:
        return {"source_kind": "declared", "run_id": run_id, "status": "failed", "evidence_strength": "declared_metadata"}
    if corr["status"] == "matched" and obs is not None and corr.get("confidence") != "low" and obs.get("event") == "COMPLETE":
        return {"source_kind": "observed", "run_id": run_id, "status": obs.get("status"),
                "observed_at": obs.get("observed_at"), "evidence_strength": "observed_runtime"}
    return {"source_kind": "declared", "run_id": run_id, "evidence_strength": "declared_metadata"}


def _gate_fields(outcome: dict) -> dict:
    return {"gate_mode": outcome["mode"], "would_block": outcome["would_block"],
            "blocked": outcome["blocked"], "output_created": outcome["output_created"]}


# --------------------------------------------------------------------------
# the pipeline
# --------------------------------------------------------------------------
def run_pipeline(raw_csv, manifest: dict, policy: dict, operations: list[dict], workdir, mode: str = "full",
                 registered_columns=None, processed_dir=None, *, recorder=None, gate: str = "audit",
                 evidence_mode: str = "conservative", df: pd.DataFrame | None = None,
                 dataset_sha256: str | None = None, retain_data: bool = False, advisor=None,
                 schema: dict | None = None, hybrid: dict | None = None) -> dict:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if gate not in GATE_MODES:
        raise ValueError(f"gate must be one of {GATE_MODES}")
    if evidence_mode not in EVIDENCE_MODES:
        raise ValueError(f"evidence_mode must be one of {EVIDENCE_MODES}")
    if hybrid is not None and (evidence_mode != "conservative" or mode != "full"):
        raise ValueError("the hybrid decision needs mode='full' and evidence_mode='conservative'")
    problems = validate_operations(operations, manifest.get("dataset_id"))
    if problems:  # fail before any directory or file is created
        raise UnsafePathError("; ".join(problems))
    workdir = Path(workdir)
    processed = Path(processed_dir) if processed_dir else workdir / "processed"
    for d in (workdir / "evidence", workdir / "reports", workdir / "graphs"):
        d.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)  # operation summaries live here; rows only if retain_data

    timers = Timers()
    t_start = time.perf_counter()
    dataset_id = manifest["dataset_id"]
    if df is None and raw_csv is None:
        raise ValueError("pass raw_csv or df")
    cleaned_id = f"cleaned_{dataset_id}"
    track = mode in ("lineage_only", "full")
    observed = recorder is not None
    steps: list[dict] = []
    dataset_hash = dataset_sha256

    load_meta = None
    with timers.measure("read_csv"):
        if df is None:  # every file path goes through the shared loader (format, size, duplicate-column checks)
            df, load_meta = load_dataset(raw_csv, schema=schema,
                                         sensitive_fields=manifest.get("sensitive_fields") or [])
            if dataset_hash is None:
                dataset_hash = load_meta["sha256"]
    columns = list(df.columns)
    registered = list(registered_columns) if registered_columns is not None else columns

    if mode == "full":
        with timers.measure("validate_manifest"):
            errors = validate_manifest(manifest, registered)
            if errors:
                raise ManifestError("; ".join(errors))
        if dataset_hash is None and raw_csv is not None:
            with timers.measure("hash"):
                dataset_hash = sha256_file(raw_csv)

        def _register():
            write_json(workdir / "registry.json", {dataset_id: {
                "version": manifest["version"], "source": manifest["source"], "owner": manifest["owner"],
                "approved_purpose": manifest["approved_purpose"], "sha256": dataset_hash,
                "columns": registered, "rows": len(df), "registered_at": now_iso()}})

        with timers.measure("register"):
            if observed:
                with recorder.operation("register_dataset", outputs=[dataset_id], kind="register",
                                        executor="pipeline_builtin"):
                    _register()
            else:
                _register()

    with timers.measure("clean"):
        if observed:
            with recorder.operation("clean_data", inputs=[dataset_id], outputs=[cleaned_id], kind="clean",
                                    executor="pipeline_builtin") as h:
                cleaned, stats = clean_data(df)
                h.record_output(cleaned_id, cleaned)
        else:
            cleaned, stats = clean_data(df)
    if retain_data:
        with timers.measure("save_processed"):
            cleaned.to_csv(safe_join(processed, cleaned_id, suffix=".csv"), index=False)
    if track:
        with timers.measure("lineage_record"):
            steps += base_steps(dataset_id, stats)

    # ---- operations: each one is isolated; a failure marks only that operation -----------
    gate_defer = mode == "full" and gate == "gate"
    op_runs: dict = {}
    deferred: list[tuple[str, dict]] = []
    for op in operations:
        op_id, out_asset = op["operation_id"], op["output_asset"]
        kind = op.get("kind", "report")
        executor = op.get("executor", "pipeline_builtin" if kind in KNOWN_KINDS else "none")
        feat = feature_asset(op)
        view = TrackedFrame(cleaned)
        # A field may be both a declared field and the target; each column is selected once, in order.
        declared_cols = list(dict.fromkeys(
            c for c in list(op.get("fields_used", [])) + ([op["target"]] if op.get("target") else [])
            if c in cleaned.columns))
        status, error, payload = "ok", None, None
        with timers.measure("operations"):
            try:
                def _features(h):
                    feats = view[declared_cols] if declared_cols else view[[]]
                    if h is not None:
                        h.record_output(feat, feats)
                    return feats

                def _run(h):
                    result = _compute_output(view, op)
                    if h is not None:
                        h.output_hashes[out_asset] = {"payload_sha256": sha256_obj(result)}
                    return result

                if observed:
                    with recorder.operation(f"{op_id}.features", inputs=[cleaned_id], outputs=[feat],
                                            kind="features", executor="pipeline_builtin") as h:
                        _features(h)
                    with recorder.operation(f"{op_id}.run", inputs=[feat], outputs=[out_asset], kind=kind,
                                            executor=executor, job_name=f"{recorder.job_namespace}.{op_id}") as h:
                        payload = _run(h)
                else:
                    _features(None)
                    payload = _run(None)
            except Exception as exc:  # isolated: the operation fails, the run continues
                status, error = "failed", f"{type(exc).__name__}: {exc}"
                payload = None
        if payload is not None:
            if gate_defer:
                deferred.append((out_asset, payload))
            else:
                safe_write_json(processed, out_asset, payload)
        op_runs[op_id] = {"status": status, "error": error, "access": view.access_record(),
                          "declared": declared_cols, "feature": feat}
        if track and op.get("record_lineage", True):
            with timers.measure("lineage_record"):
                steps += operation_steps(op, dataset_id)

    # ---- provenance per boundary ---------------------------------------------------------
    observations = list(recorder.observations) if observed else []
    provenance = None
    registration_observed = False
    if observed:
        provenance = {}
        ids = ["register_dataset", "clean_data"] + [b for op in operations for b in
                                                    (f"{op['operation_id']}.features", f"{op['operation_id']}.run")]
        for bid in ids:
            corr = correlate(observations, operation_id=bid)
            failed = any(o.get("event") == "FAIL" and o.get("operation_id") == bid for o in observations)
            if bid == "register_dataset":
                registration_observed = _provenance_for(corr, recorder.run_id)["source_kind"] == "observed"
            provenance[bid] = _provenance_for(corr, recorder.run_id, failed=failed)

    graph = None
    if track:
        declared = {"source_kind": "declared", "run_id": recorder.run_id,
                    "evidence_strength": "declared_metadata"} if observed else None
        with timers.measure("lineage_build"):
            graph = build_lineage(steps, provenance, declared)
        with timers.measure("save_lineage"):
            graph.save(workdir / "graphs" / "lineage.json")

    results: list[dict] = []
    if mode == "rule_only":
        with timers.measure("detection"):
            results = [rule_only_check(manifest, op, columns) for op in operations]
    elif mode == "lineage_only":
        with timers.measure("impact"):
            results = [lineage_only_check(op, graph, dataset_id) for op in operations]
    elif mode == "full":
        conservative = evidence_mode == "conservative"
        with timers.measure("policy_evaluation"):
            ctx = prepare_policy(manifest, policy)
            roots = ({dataset_id: effective_policy(manifest, policy,
                                                   registered_source="observed" if registration_observed else "declared")}
                     if conservative else None)
        input_meta = None
        if conservative:
            input_meta = describe_table(df)
            input_meta.update({"format": "csv", "label": Path(raw_csv).name if raw_csv else "dataframe",
                               "sha256": dataset_hash})
        results_by_op: dict = {}
        for op in operations:
            op_id = op["operation_id"]
            run = op_runs[op_id]
            if conservative:
                run_bid = f"{op_id}.run"
                corr = correlate(observations, operation_id=run_bid) if observed else None
                if run["status"] == "failed" and observed:
                    st = "observed_failed"
                elif run["status"] == "failed":
                    st = "declared_only"
                elif corr is not None:
                    st = observation_status(corr)
                else:
                    st = "declared_only"
                access = run["access"]
                result = detect_propagated(graph, roots, op, observation_status=st, columns=columns, access=access)
                result["observation"] = ({"method": corr["method"], "confidence": corr["confidence"],
                                          "status": corr["status"]} if corr is not None else {"status": "not_recorded"})
                det_snapshot = dict(result)  # the deterministic result: this is what the evidence records
                fused = None
                if hybrid is not None:
                    if run["status"] == "failed":
                        ai_assessment = None
                        fusion = fuse(det_snapshot, None, hybrid.get("options"),
                                      not_run_reason="The operation failed and produced no output, so the AI was not applied.")
                    else:
                        ai_assessment = hybrid["model"].assess(op, manifest, policy, columns)
                        fusion = fuse(det_snapshot, ai_assessment, hybrid.get("options"))
                    fused = apply_fusion(result, fusion)
                    final_decision = fusion["final_decision"]
                else:
                    final_decision = result["decision"]
                outcome = gate_outcome(final_decision, gate)
                result.update(_gate_fields(outcome))
                with timers.measure("evidence"):
                    ev = build_propagated_evidence(
                        det_snapshot, manifest=manifest, policy=policy, operation=op, graph=graph, columns=columns,
                        registered_columns=registered, dataset_hash=dataset_hash, roots=roots,
                        observation_status=st, observations=observations, input_meta=input_meta, gate=outcome,
                        access=access)
                    if fused is not None:  # stored beside the deterministic evidence; the integrity hash covers the block
                        block = {"ai": ai_assessment, "fusion": fusion}
                        ev["hybrid"] = {**block, "hybrid_sha256": sha256_obj(block)}
                        result.update(fused)
            else:
                result = check_operation(ctx, op, graph, columns, registered, timers)
                outcome = gate_outcome(result["decision"], gate)
                result.update(_gate_fields(outcome))
                with timers.measure("evidence"):
                    ev = build_evidence(result, ctx, op, graph, columns, registered, dataset_hash)
            result["operation_status"] = run["status"]
            result["error"] = run["error"]
            if advisor is not None:  # advisory only: stored beside the decision, never used to make it
                try:
                    result["advisory"] = advise_operation(advisor, op, manifest, policy, columns)
                except Exception as exc:
                    result["advisory"] = {"status": "unavailable", "reason": type(exc).__name__, "advisory_only": True}
            if run["status"] == "failed":
                result["reason"] = f"The operation failed and produced no output: {run['error']}. " + result["reason"]
            result["evidence_id"] = ev["evidence_id"]
            with timers.measure("evidence"):
                safe_write_json(workdir / "evidence", op_id, ev)
            with timers.measure("report"):
                write_result_reports(result, workdir / "reports")
            results.append(result)
            results_by_op[op_id] = result
        if gate_defer:
            with timers.measure("operations"):
                for out_asset, payload in deferred:
                    op_id = next(o["operation_id"] for o in operations if o["output_asset"] == out_asset)
                    if not results_by_op[op_id]["blocked"]:
                        safe_write_json(processed, out_asset, payload)
        with timers.measure("report"):
            (workdir / "reports" / "summary.md").write_text(summary_markdown(results), encoding="utf-8")
    if mode != "none":
        with timers.measure("save_results"):
            write_json(workdir / "reports" / f"results_{mode}.json", results)

    total = time.perf_counter() - t_start
    return {"mode": mode, "results": results, "steps": steps, "graph": graph, "cleaning": stats,
            "dataset_sha256": dataset_hash, "timings": dict(timers.t), "total_seconds": total,
            "workdir": str(workdir), "gate": gate, "evidence_mode": evidence_mode,
            "run_id": recorder.run_id if observed else None, "observations": observations,
            "warnings": list(recorder.warnings) if observed else []}
