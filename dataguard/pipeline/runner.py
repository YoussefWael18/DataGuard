"""The end-to-end pipeline, one function per stage.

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

AI: two optional layers, both after the deterministic decision.
  - advisor  (original): adds result["advisory"]. It never changes a decision.
  - reviewer (dataguard.ai.reviewer): adds result["ai_review"]. With ai_mode="advisory" it never
    changes a decision. With ai_mode="guarded" it may only make a decision stricter
    (see dataguard.ai.fusion); the rule engine's own decision is kept as result["rule_decision"].

Gate: "audit" (default) reports would_block for FAIL decisions. "gate" does not write the
output of a FAIL decision. This is a simulated output filter, not an access control.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..ai.advisor import advise_operation
from ..ai.fusion import AI_MODES, apply_review
from ..core.utils import Timers, now_iso, sha256_file, sha256_obj, write_json
from ..detection.baselines import lineage_only_check, rule_only_check
from ..detection.direct import check_operation, prepare_policy
from ..enforcement.gate import MODES as GATE_MODES, gate_outcome
from ..evidence.records import attach_ai_review, build_evidence, build_propagated_evidence
from ..evidence.reports import summary_markdown, write_result_reports
from ..ingestion.input_loader import describe_table
from ..lineage.correlation import correlate, observation_status
from ..operations.cleaning import clean_data
from ..operations.executor import compute_output
from ..operations.spec import KNOWN_KINDS
from ..operations.tracked_frame import TrackedFrame
from ..policy.manifest import ManifestError, validate_manifest
from ..propagation.detector import detect_propagated
from ..propagation.policy_state import effective_policy
from ..propagation.taint import build_taints
from .steps import base_steps, build_lineage, feature_asset, operation_steps, provenance_for
from .trace import NullTrace

MODES = ("none", "rule_only", "lineage_only", "full")
EVIDENCE_MODES = ("legacy", "conservative")


@dataclass
class _Run:
    """Everything the stages share. Created once per run_pipeline() call."""
    manifest: dict
    policy: dict
    operations: list
    workdir: Path
    processed: Path
    mode: str
    recorder: object
    gate: str
    evidence_mode: str
    advisor: object
    reviewer: object
    ai_mode: str
    trace: object
    raw_csv: object = None
    df: pd.DataFrame | None = None
    dataset_hash: str | None = None
    registered: list = field(default_factory=list)
    columns: list = field(default_factory=list)
    cleaned: pd.DataFrame | None = None
    clean_stats: dict = field(default_factory=dict)
    timers: Timers = field(default_factory=Timers)
    steps: list = field(default_factory=list)
    op_runs: dict = field(default_factory=dict)
    deferred: list = field(default_factory=list)
    observations: list = field(default_factory=list)
    provenance: dict | None = None
    registration_observed: bool = False
    graph: object = None

    @property
    def dataset_id(self) -> str:
        return self.manifest["dataset_id"]

    @property
    def cleaned_id(self) -> str:
        return f"cleaned_{self.dataset_id}"

    @property
    def observed(self) -> bool:
        return self.recorder is not None

    @property
    def tracks_lineage(self) -> bool:
        return self.mode in ("lineage_only", "full")

    @property
    def defers_output(self) -> bool:
        return self.mode == "full" and self.gate == "gate"


# --------------------------------------------------------------------------
# stage 1-3: load, register, clean
# --------------------------------------------------------------------------
def _load(run: _Run, registered_columns) -> None:
    with run.timers.measure("read_csv"):
        if run.df is None:
            run.df = pd.read_csv(run.raw_csv)
    run.columns = list(run.df.columns)
    run.registered = list(registered_columns) if registered_columns is not None else run.columns


def _register(run: _Run) -> None:
    with run.trace.step("register", "Validate manifest and register dataset", outputs=[run.dataset_id]) as detail:
        with run.timers.measure("validate_manifest"):
            errors = validate_manifest(run.manifest, run.registered)
            if errors:
                raise ManifestError("; ".join(errors))
        if run.dataset_hash is None:
            with run.timers.measure("hash"):
                run.dataset_hash = sha256_file(run.raw_csv) if run.raw_csv is not None else None
        m = run.manifest

        def write_registry():
            write_json(run.workdir / "registry.json", {run.dataset_id: {
                "version": m["version"], "source": m["source"], "owner": m["owner"],
                "approved_purpose": m["approved_purpose"], "sha256": run.dataset_hash,
                "columns": run.registered, "rows": len(run.df), "registered_at": now_iso()}})

        with run.timers.measure("register"):
            if run.observed:
                with run.recorder.operation("register_dataset", outputs=[run.dataset_id], kind="register",
                                            executor="pipeline_builtin"):
                    write_registry()
            else:
                write_registry()
        detail.update(approved_purpose=m["approved_purpose"], allowed_uses=list(m["allowed_uses"]),
                      forbidden_uses=list(m["forbidden_uses"]), sensitive_fields=list(m["sensitive_fields"]),
                      sha256=run.dataset_hash)


def _clean(run: _Run, retain_data: bool) -> None:
    with run.trace.step("clean", "Clean the table", inputs=[run.dataset_id], outputs=[run.cleaned_id]) as detail:
        with run.timers.measure("clean"):
            if run.observed:
                with run.recorder.operation("clean_data", inputs=[run.dataset_id], outputs=[run.cleaned_id],
                                            kind="clean", executor="pipeline_builtin") as h:
                    run.cleaned, run.clean_stats = clean_data(run.df)
                    h.record_output(run.cleaned_id, run.cleaned)
            else:
                run.cleaned, run.clean_stats = clean_data(run.df)
        if retain_data:
            with run.timers.measure("save_processed"):
                run.cleaned.to_csv(run.processed / f"{run.cleaned_id}.csv", index=False)
        if run.tracks_lineage:
            with run.timers.measure("lineage_record"):
                run.steps += base_steps(run.dataset_id, run.clean_stats)
        detail.update(run.clean_stats)


# --------------------------------------------------------------------------
# stage 4-5: operations. Each one is isolated; a failure marks only that operation.
# --------------------------------------------------------------------------
def _execute_operation(run: _Run, op: dict) -> None:
    op_id, out_asset = op["operation_id"], op["output_asset"]
    kind = op.get("kind", "report")
    executor = op.get("executor", "pipeline_builtin" if kind in KNOWN_KINDS else "none")
    feat = feature_asset(op)
    view = TrackedFrame(run.cleaned)
    declared = [c for c in list(op.get("fields_used", [])) + ([op["target"]] if op.get("target") else [])
                if c in run.cleaned.columns]
    status, error, payload = "ok", None, None

    def features(h):
        feats = view[declared] if declared else view[[]]
        if h is not None:
            h.record_output(feat, feats)

    def compute(h):
        result = compute_output(view, op)
        if h is not None:
            h.output_hashes[out_asset] = {"payload_sha256": sha256_obj(result)}
        return result

    with run.timers.measure("operations"):
        try:
            with run.trace.step("features", "Build feature table", operation_id=op_id, inputs=[run.cleaned_id],
                                outputs=[feat]) as detail:
                detail.update(declared_columns=declared, rows=len(run.cleaned))
                if run.observed:
                    with run.recorder.operation(f"{op_id}.features", inputs=[run.cleaned_id], outputs=[feat],
                                                kind="features", executor="pipeline_builtin") as h:
                        features(h)
                else:
                    features(None)
            with run.trace.step("execute", f"Run {kind}", operation_id=op_id, inputs=[feat],
                                outputs=[out_asset]) as detail:
                if run.observed:
                    with run.recorder.operation(f"{op_id}.run", inputs=[feat], outputs=[out_asset], kind=kind,
                                                executor=executor,
                                                job_name=f"{run.recorder.job_namespace}.{op_id}") as h:
                        payload = compute(h)
                else:
                    payload = compute(None)
                detail.update(kind=kind, columns_read=view.access_record()["columns"], aggregate_output=payload)
        except Exception as exc:  # isolated: the operation fails, the run continues
            status, error, payload = "failed", f"{type(exc).__name__}: {exc}", None
    if payload is not None:
        if run.defers_output:
            run.deferred.append((op_id, out_asset, payload))
        else:
            write_json(run.processed / f"{out_asset}.json", payload)
    run.op_runs[op_id] = {"status": status, "error": error, "access": view.access_record(),
                          "declared": declared, "feature": feat}
    if run.tracks_lineage and op.get("record_lineage", True):
        with run.timers.measure("lineage_record"):
            run.steps += operation_steps(op, run.dataset_id)


# --------------------------------------------------------------------------
# stage 6-7: provenance, lineage graph, propagation
# --------------------------------------------------------------------------
def _collect_provenance(run: _Run) -> None:
    run.observations = list(run.recorder.observations) if run.observed else []
    if not run.observed:
        return
    run.provenance = {}
    boundaries = ["register_dataset", "clean_data"] + [
        b for op in run.operations for b in (f"{op['operation_id']}.features", f"{op['operation_id']}.run")]
    for bid in boundaries:
        corr = correlate(run.observations, operation_id=bid)
        failed = any(o.get("event") == "FAIL" and o.get("operation_id") == bid for o in run.observations)
        if bid == "register_dataset":
            run.registration_observed = provenance_for(corr, run.recorder.run_id)["source_kind"] == "observed"
        run.provenance[bid] = provenance_for(corr, run.recorder.run_id, failed=failed)


def _build_graph(run: _Run) -> None:
    if not run.tracks_lineage:
        return
    declared = ({"source_kind": "declared", "run_id": run.recorder.run_id, "evidence_strength": "declared_metadata"}
                if run.observed else None)
    with run.trace.step("lineage", "Build lineage DAG") as detail:
        with run.timers.measure("lineage_build"):
            run.graph = build_lineage(run.steps, run.provenance, declared)
        with run.timers.measure("save_lineage"):
            run.graph.save(run.workdir / "graphs" / "lineage.json")
        if run.trace.enabled:
            kinds = [run.graph.edge_source_kind(s, t) for s, t in run.graph.g.edges()]
            detail.update(nodes=run.graph.g.number_of_nodes(), edges=len(kinds), observed=kinds.count("observed"),
                          declared=kinds.count("declared"))


def _trace_propagation(run: _Run, roots: dict) -> None:
    """The detector propagates internally for each operation. This repeats the propagation once so that the
    trace can show every asset's record; it does not feed the decision."""
    if not run.trace.enabled:
        return
    with run.trace.step("propagate", "Propagate purpose restrictions", inputs=sorted(roots)) as detail:
        detail["records"] = {
            asset: {"origins": list(r.origin_datasets), "parents": list(r.parents), "allowed": len(r.allowed),
                    "forbidden": list(r.forbidden), "restricted": list(r.restricted), "lineage": r.lineage_source,
                    "unknown": r.unknown, "record_hash": r.record_hash()[:16]}
            for asset, r in build_taints(run.graph, roots).items()}


# --------------------------------------------------------------------------
# stage 8-11: decide, AI review, gate, evidence
# --------------------------------------------------------------------------
def _operation_observation(run: _Run, op_id: str) -> tuple[dict | None, str]:
    corr = correlate(run.observations, operation_id=f"{op_id}.run") if run.observed else None
    if run.op_runs[op_id]["status"] == "failed":
        return corr, "observed_failed" if run.observed else "declared_only"
    return corr, observation_status(corr) if corr is not None else "declared_only"


def _review_with_ai(run: _Run, op: dict, result: dict) -> dict | None:
    """Returns the AI review (or None) and stores it beside the decision. Failures never stop the run."""
    if run.advisor is not None:
        try:
            result["advisory"] = advise_operation(run.advisor, op, run.manifest, run.policy, run.columns)
        except Exception as exc:
            result["advisory"] = {"status": "unavailable", "reason": type(exc).__name__, "advisory_only": True}
    if run.reviewer is None:
        return None
    with run.trace.step("ai_review", "AI review", operation_id=op["operation_id"]) as detail:
        try:
            with run.timers.measure("ai_review"):
                review = run.reviewer.review(op, run.manifest, run.policy, run.columns)
        except Exception as exc:
            review = {"status": "unavailable", "reason": type(exc).__name__}
        apply_review(result, review, mode=run.ai_mode)
        detail.update(review=review, rule_decision=result["rule_decision"], decision=result["decision"],
                      ai_changed_decision=result["ai_changed_decision"], mode=run.ai_mode)
    return review


def _apply_gate(run: _Run, result: dict) -> dict:
    with run.trace.step("gate", "Apply gate", operation_id=result["operation_id"],
                        outputs=[result["output_asset"]]) as detail:
        outcome = gate_outcome(result["decision"], run.gate)
        fields = {"gate_mode": outcome["mode"], "would_block": outcome["would_block"],
                  "blocked": outcome["blocked"], "output_created": outcome["output_created"]}
        result.update(fields)
        detail.update(fields)
    return outcome


def _decide_conservative(run: _Run, op: dict, roots: dict, input_meta: dict) -> tuple[dict, dict]:
    op_id = op["operation_id"]
    access = run.op_runs[op_id]["access"]
    corr, status = _operation_observation(run, op_id)
    with run.trace.step("decide", "Check purpose against inherited policy", operation_id=op_id) as detail:
        result = detect_propagated(run.graph, roots, op, observation_status=status, columns=run.columns, access=access)
        result["observation"] = ({"method": corr["method"], "confidence": corr["confidence"], "status": corr["status"]}
                                 if corr is not None else {"status": "not_recorded"})
        detail.update(purpose=result["operation_purpose"], decision=result["decision"], rules=result["rules"],
                      observation_status=status, affected_assets=result["affected_assets"],
                      policy_path=result["policy_path"])
    rule_result = dict(result)  # evidence replays the deterministic decision, so it is taken before any AI escalation
    review = _review_with_ai(run, op, result)
    outcome = _apply_gate(run, result)
    with run.trace.step("evidence", "Write evidence", operation_id=op_id) as detail:
        with run.timers.measure("evidence"):
            ev = build_propagated_evidence(
                rule_result, manifest=run.manifest, policy=run.policy, operation=op, graph=run.graph, columns=run.columns,
                registered_columns=run.registered, dataset_hash=run.dataset_hash, roots=roots,
                observation_status=status, observations=run.observations, input_meta=input_meta, gate=outcome,
                access=access)
            if review is not None:
                attach_ai_review(ev, review, mode=run.ai_mode, final_decision=result["decision"])
        detail.update(evidence_id=ev["evidence_id"], evidence_sha256=ev["evidence_sha256"])
    return result, ev


def _decide_legacy(run: _Run, op: dict, ctx) -> tuple[dict, dict]:
    result = check_operation(ctx, op, run.graph, run.columns, run.registered, run.timers)
    rule_result = dict(result)
    _review_with_ai(run, op, result)
    _apply_gate(run, result)
    with run.timers.measure("evidence"):
        ev = build_evidence(rule_result, ctx, op, run.graph, run.columns, run.registered, run.dataset_hash)
    return result, ev


def _decide_all(run: _Run) -> list[dict]:
    conservative = run.evidence_mode == "conservative"
    with run.timers.measure("policy_evaluation"):
        ctx = prepare_policy(run.manifest, run.policy)
        roots = ({run.dataset_id: effective_policy(
            run.manifest, run.policy, registered_source="observed" if run.registration_observed else "declared")}
            if conservative else None)
    input_meta = None
    if conservative:
        input_meta = describe_table(run.df)
        input_meta.update({"format": "csv", "label": Path(run.raw_csv).name if run.raw_csv else "dataframe",
                           "sha256": run.dataset_hash})
        _trace_propagation(run, roots)
    results = []
    for op in run.operations:
        op_id, state = op["operation_id"], run.op_runs[op["operation_id"]]
        result, ev = (_decide_conservative(run, op, roots, input_meta) if conservative
                      else _decide_legacy(run, op, ctx))
        result["operation_status"] = state["status"]
        result["error"] = state["error"]
        if state["status"] == "failed":
            result["reason"] = f"The operation failed and produced no output: {state['error']}. " + result["reason"]
        result["evidence_id"] = ev["evidence_id"]
        with run.timers.measure("evidence"):
            write_json(run.workdir / "evidence" / f"{op_id}.json", ev)
        with run.timers.measure("report"):
            write_result_reports(result, run.workdir / "reports")
        results.append(result)
    _release_deferred(run, results)
    with run.timers.measure("report"):
        (run.workdir / "reports" / "summary.md").write_text(summary_markdown(results), encoding="utf-8")
    return results


def _release_deferred(run: _Run, results: list[dict]) -> None:
    """Gate mode: outputs were held in memory. Write the ones that were not blocked."""
    blocked = {r["operation_id"]: r["blocked"] for r in results}
    with run.timers.measure("operations"):
        for op_id, out_asset, payload in run.deferred:
            if not blocked[op_id]:
                write_json(run.processed / f"{out_asset}.json", payload)


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def run_pipeline(raw_csv, manifest: dict, policy: dict, operations: list[dict], workdir, mode: str = "full",
                 registered_columns=None, processed_dir=None, *, recorder=None, gate: str = "audit",
                 evidence_mode: str = "legacy", df: pd.DataFrame | None = None,
                 dataset_sha256: str | None = None, retain_data: bool = False, advisor=None,
                 reviewer=None, ai_mode: str = "advisory", trace=None) -> dict:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if gate not in GATE_MODES:
        raise ValueError(f"gate must be one of {GATE_MODES}")
    if evidence_mode not in EVIDENCE_MODES:
        raise ValueError(f"evidence_mode must be one of {EVIDENCE_MODES}")
    if ai_mode not in AI_MODES:
        raise ValueError(f"ai_mode must be one of {AI_MODES}")
    if df is None and raw_csv is None:
        raise ValueError("pass raw_csv or df")
    workdir = Path(workdir)
    processed = Path(processed_dir) if processed_dir else workdir / "processed"
    for d in (workdir / "evidence", workdir / "reports", workdir / "graphs", processed):
        d.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    run = _Run(manifest=manifest, policy=policy, operations=operations, workdir=workdir, processed=processed,
               mode=mode, recorder=recorder, gate=gate, evidence_mode=evidence_mode, advisor=advisor,
               reviewer=reviewer, ai_mode=ai_mode, trace=trace or NullTrace(), raw_csv=raw_csv, df=df,
               dataset_hash=dataset_sha256)
    _load(run, registered_columns)
    if mode == "full":
        _register(run)
    _clean(run, retain_data)
    for op in operations:
        _execute_operation(run, op)
    _collect_provenance(run)
    _build_graph(run)

    results: list[dict] = []
    if mode == "rule_only":
        with run.timers.measure("detection"):
            results = [rule_only_check(manifest, op, run.columns) for op in operations]
    elif mode == "lineage_only":
        with run.timers.measure("impact"):
            results = [lineage_only_check(op, run.graph, run.dataset_id) for op in operations]
    elif mode == "full":
        results = _decide_all(run)
    if mode != "none":
        with run.timers.measure("save_results"):
            write_json(workdir / "reports" / f"results_{mode}.json", results)

    return {"mode": mode, "results": results, "steps": run.steps, "graph": run.graph, "cleaning": run.clean_stats,
            "dataset_sha256": run.dataset_hash, "timings": dict(run.timers.t),
            "total_seconds": time.perf_counter() - started, "workdir": str(workdir), "gate": gate,
            "evidence_mode": evidence_mode, "run_id": recorder.run_id if run.observed else None,
            "observations": run.observations, "warnings": list(recorder.warnings) if run.observed else []}
