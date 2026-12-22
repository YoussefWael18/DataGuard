# Architecture

## Components

| module | role |
|---|---|
| `app.py` | command line: `generate`, `pipeline`, `evaluate`, `demo`, `journal-eval`, `run` |
| `dashboard/streamlit_app.py` | local run workspace: input, preflight, run, operations, findings, lineage, evidence, evaluation |
| `config/bundles/<name>/` | one dataset bundle: `manifest.yaml`, `policy.yaml`, `operations.yaml` |
| `src/input_loader.py` | CSV, Parquet, JSON loading; size limit checked before the full read; metadata without row values |
| `src/manifest.py`, `src/policy.py` | manifest validation, policy loading, bundle loading |
| `src/operation.py` | operation specification; `TrackedFrame`, a read-only view that records which columns an operation reads |
| `src/pipeline.py` | cleaning, instrumented operations, lineage steps, detection, evidence, gate, optional advisory |
| `src/runtime_lineage.py` | recorder for START / COMPLETE / FAIL events; conservative correlation of events to operations |
| `src/lineage.py` | lineage graph with per-edge provenance |
| `src/purpose_taint.py` | purpose-taint records, propagation through the graph, `detect_propagated`, policy-version replay |
| `src/purpose_detector.py` | the v1 checker (`check_operation`, `detect`), kept for legacy runs and comparison |
| `src/evidence.py` | evidence files (legacy v1 and propagated v2), `replay_evidence`, `validate_replay` |
| `src/gate.py` | audit mode and the simulated output filter |
| `src/advisor.py` | optional advisory mapping with a local embedding model; never decides |
| `src/run_workspace.py` | run folders: create, list, load, delete, review notes |
| `src/journal_protocol.py`, `src/journal_evaluation.py` | held-out case generator, baselines, ablations, cluster-bootstrap metrics, report |
| `src/evaluation.py` | the older 30-case regression evaluation |
| `src/baselines.py`, `src/impact_analysis.py`, `src/reports.py`, `src/data_generator.py`, `src/utils.py` | smaller helpers |

## Data flow for one run

```
input (CSV / Parquet / JSON, held in memory)
  -> input metadata (schema, counts, hashes; no values)      input_meta.json
  -> register_dataset  (observed if the recorder saw it)
  -> clean_data        (observed boundary)
  -> for each operation:
       <op>.features   builds the feature table through TrackedFrame   (observed boundary)
       <op>.run        computes the output, writes a summary JSON        (observed boundary)
       publish steps   downstream consumers: declared only, no code runs here
  -> lineage graph (edges labelled observed or declared)
  -> detect_propagated per operation (policy inherited from every input root)
  -> gate outcome (audit: record; gate: do not write a FAIL output)
  -> evidence file, reports, run.json
```

## Observed and declared lineage

- An edge is **observed** only if the boundary that produced it was instrumented and completed, with a high or
  medium confidence match. Anything else is **declared**, including downstream publish steps and any step whose
  matching is ambiguous.
- A failed operation produces no output and no observed output edge. Its result is reported as failed, with the error text.
- Declared-only lineage cannot produce PASS in conservative evidence mode. The detector returns WARN instead.
- Access checks: the model target must be declared in the operation. Columns read but not declared produce R12 (WARN,
  or FAIL when a restricted field is inherited with a FAIL decision). Whole-frame access produces R13 (WARN).

## Policy propagation

Each dataset with a registered manifest and policy is a root. A derived asset gets an immutable taint record computed
from its parents: allowed uses are intersected, forbidden, restricted and keyword rules are unioned, and an unknown
parent makes the child unknown. An operation's declared purpose is checked against the effective policy of its inputs.

## Evidence and replay

Evidence stores the manifest and policy of each root, the effective policy hash per root, the lineage, the operation,
observation records with their hashes, the gate outcome, and a result core. `validate_replay` recomputes the result,
compares content hashes, and compares each root's effective policy hash when current roots are supplied.

These are integrity and replay checks based on unkeyed SHA-256 hashes. They do not establish who wrote the evidence.

## Gate

The gate is a simulated output filter. It decides after the operation has computed its result, and it prevents only
the write of that operation's output file, within this process. It is not an access control.

## Data retention

By default nothing that contains row values is written: the input copy and the cleaned table are kept in memory only.
Operation outputs are aggregates (for example, mean values by group). `--keep-rows` or the dashboard checkbox writes the
input copy and the cleaned table. Run folders can be deleted with `delete_run` or the dashboard.

## Advisory layer

The advisor receives purpose phrases, policy use names and column names. It returns suggestions that are stored in
`result["advisory"]`. It is not consulted by any decision code. See `docs/AI_FEATURE.md`.

## Extension points and their limits

- New dataset: a new bundle folder with a manifest, a policy and operations. Run the preflight; treat WARN and FAIL seriously.
- New operation kind: add to `KNOWN_KINDS` and to `run_operation_work`. Unknown kinds are recorded as generic and reviewed,
  never PASS.
- Not supported: SQL parsing, streaming input, multi-user access control, signed evidence.
