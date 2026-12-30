# Architecture (DataGuard AI)

## Data flow

```
input file (CSV / JSON / Parquet)
  -> input_loader.load_table     size check, encoding, format detection, empty/duplicate column checks
  -> dataset.load_dataset        optional explicit schema; typed columns; schema hash; per-column conversion counts
  -> pipeline.run_pipeline       operations, purpose taint, observed and declared lineage
       -> purpose_taint, runtime_lineage, lineage
       -> purpose_detector        detector rules (see RULES.md; decision = most severe finding)
       -> advisor (optional)      suggestions only
       -> hybrid (optional)       AI compatibility model, then decision_fusion (rules P1, A1-A7)
  -> run_workspace.execute_run   writes the run folder (run.json, evidence, graphs, reports)
  -> evidence.validate_replay    replays stored evidence; fails closed on malformed evidence
```

The CLI (`app.py`), the dashboard (`dashboard/streamlit_app.py`), the pipeline and the evaluation code all read data through `input_loader` and `dataset`. There is one loader, so a format fix applies everywhere.

## Modules

| Module | Role |
|---|---|
| `src/input_loader.py` | Reads bytes into a table; enforces the size limit before reading; refuses growing files. |
| `src/dataset.py` | Explicit schema handling (`normalise_schema`, `apply_schema`, `load_dataset`). Reports conversion failures as counts per column, never as values. |
| `src/pipeline.py` | Runs the operations for a dataset and returns results. Declared columns are de-duplicated (fixes a V3 crash). |
| `src/purpose_taint.py`, `src/runtime_lineage.py`, `src/lineage.py` | Purpose propagation and observed versus declared lineage. |
| `src/purpose_detector.py` | Detector rules and the decision rule. |
| `src/policy.py`, `src/manifest.py`, `src/operation.py` | Policy, manifest and operation definitions and validation. |
| `src/evidence.py` | Evidence records, structure checks, replay. Integrity digests are unkeyed (see SECURITY_AND_PRIVACY.md). |
| `src/run_workspace.py` | Run folders, IDs, retention, deletion. |
| `src/advisor.py`, `src/advisor_calibration.py` | Optional advisory model and its calibration protocol. |
| `src/ai_model.py` | AI compatibility model: raw margin, Platt probability, labels, column-name risk, explanation. Loads the thresholds file. |
| `src/ai_calibration.py` | Calibration on the calibration split only: Platt fit, threshold grid, selection rule, thresholds file. |
| `src/ai_metrics.py` | Confusion matrix, per-class metrics, false-allow and false-deny rates, Clopper-Pearson intervals, Brier, ECE. |
| `src/ai_evaluation.py` | Deterministic vs AI-only vs hybrid on the test split; leakage checks; report writer. |
| `src/decision_fusion.py` | Fusion rules P1 and A1 to A7; contributions; options validation. Pure function. |
| `src/hybrid.py` | Builds the hybrid configuration (model + thresholds + options) used by the pipeline, CLI and dashboard. |
| `src/review.py` | Human review records: reviewer label, reason, accept or reject, override flag. |
| `src/baselines.py` | Rule-only and lineage-only baselines for comparison. |
| `src/scenario_protocol.py`, `src/scenario_runner.py`, `src/scenario_eval.py` | Scenario families, frozen manifests, one-shot split evaluation. |
| `src/performance.py` | Repeated timing and separate memory measurement. |
| `src/journal_protocol.py`, `src/journal_evaluation.py` | Legacy same-author regression set. |
| `src/reports.py`, `src/impact_analysis.py`, `src/evaluation.py`, `src/gate.py`, `src/safety.py`, `src/utils.py` | Reports, impact analysis, evaluation helpers, gate mode, path safety and small utilities. |

## Run folder layout

```
outputs/runs/<run-id>/
  run.json              status, decisions, warnings, timings, software, input metadata (raw_rows_stored, retention, schema)
  input/input.csv       only if rows were kept (opt-in)
  graphs/lineage.json   and lineage.png when drawn
  processed/*.json      aggregates
  review.json           written when a reviewer saves a decision (reviewer label, reason, source)
  evidence/<op>.json    deterministic result, replayable; with --hybrid also a "hybrid" block (AI assessment, fusion)
```

## Configuration

The AI thresholds and Platt parameters live in `config/ai_thresholds.json`. They are written by `python app.py ai-calibrate` from `data/ai_labels/calibration_phrases.csv`, and checked against that file's hash before evaluation.

Bundles live in `config/bundles/<name>/` (`manifest.yaml`, `policy.yaml`, `operations.yaml`). The dashboard reads the same files. Streamlit settings are in `.streamlit/config.toml` (see CONFIGURATION.md).

## Hybrid decision path

```
purpose, fields, lineage, provenance
   -> deterministic rules (purpose_taint.detect_propagated)   automated decision
   -> if FAIL: final = FAIL                                    (P1)
   -> else AI assessment (ai_model.CompatibilityModel.assess) label, p, thresholds, explanation
   -> fuse (decision_fusion.fuse)                              contributions, final decision
   -> gate_outcome(final)                                      audit or gate
   -> evidence (deterministic result + hybrid block)            replayable
   -> result.update(decision = final, automated_decision = automated, hybrid = fusion)
```

The same functions are called by the CLI (`run --hybrid`), the dashboard (Run tab), and the evaluation (`ai-evaluate`).
Full detail: [HYBRID_DECISION_FLOW.md](HYBRID_DECISION_FLOW.md).
