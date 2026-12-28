# Architecture

The illustrated version is [architecture/DataGuard_Architecture.docx](architecture/DataGuard_Architecture.docx).

## Layers

```mermaid
flowchart TB
  subgraph UI[Ways in]
    CLI[app.py / cli.py]
    GUI[gui/<br/>web interface]
  end
  WS[workspace/<br/>run folders, bundles, policy lab]
  PIPE[pipeline/<br/>one function per stage, trace]
  subgraph ENGINE[Engine]
    ING[ingestion/] --> OPS[operations/]
    POL[policy/] --> PROP[propagation/]
    OPS --> LIN[lineage/]
    LIN --> PROP
    PROP --> ENF[enforcement/]
    PROP --> EV[evidence/]
  end
  AI[ai/<br/>local models, at most WARN]
  CLI --> WS
  GUI --> WS
  WS --> PIPE --> ENGINE
  PIPE --> AI
```

`dataguard/` was split out of the former flat `src/` folder. The engine behaves the same: 163 output files from the old
and the new code were compared and none differed, leaving out timestamps, timings, environment details and evidence IDs,
which change on every run. One fault in replay was fixed on purpose (see `CHANGELOG.md`).

| Package | Responsibility | Main files |
|---|---|---|
| `core/` | Hashing, JSON, `.env` loading | `utils.py`, `env.py` |
| `ingestion/` | Read CSV, Parquet, JSON with size limits; make the synthetic sample | `input_loader.py`, `data_generator.py` |
| `policy/` | Manifest and policy: load, validate, normalise terms | `manifest.py`, `policy.py` |
| `operations/` | Operation specification, tracked column access, cleaning, execution | `spec.py`, `tracked_frame.py`, `cleaning.py`, `executor.py` |
| `lineage/` | Runtime events, matching events to operations, the DAG, drawing, impact | `recorder.py`, `correlation.py`, `graph.py`, `render.py`, `impact.py` |
| `propagation/` | Policy state per asset, propagation, the main detector, revocation | `policy_state.py`, `taint.py`, `ancestry.py`, `detector.py`, `revocation.py` |
| `detection/` | The v1 checker and the simple baselines, kept for comparison | `direct.py`, `baselines.py` |
| `ai/` | Local AI review: models, three tasks, and the rule that bounds them | `reviewer.py`, `fusion.py`, `registry.py`, `purpose_matcher.py`, `behaviour.py`, `columns.py` |
| `enforcement/` | Audit or withhold the output of a FAIL | `gate.py` |
| `evidence/` | Evidence files, replay, reports | `records.py`, `reports.py` |
| `pipeline/` | Runs the stages in order and records the trace | `runner.py`, `steps.py`, `trace.py` |
| `workspace/` | Run folders, bundles, policy what-if | `runs.py`, `bundles.py`, `policy_lab.py` |
| `evaluation/` | Held-out protocol, regression set, AI evaluation | `heldout.py`, `heldout_protocol.py`, `regression.py`, `ai_evaluation.py` |
| `gui/` | JSON API and static page | `server.py`, `static/` |

Outside the package: `config/bundles/<name>/` (one dataset each: `manifest.yaml`, `policy.yaml`, `operations.yaml`),
`dashboard/streamlit_app.py` (the previous interface, still working), `data/`, `results/`, `tests/`.

## The eleven stages of a run

| # | Stage | What happens | Written to the run folder |
|---|---|---|---|
| 1 | Ingest | Parse, hash, read the schema | `input_meta.json` (no values) |
| 2 | Register | Bind the manifest to the dataset hash | `config/` |
| 3 | Clean | Remove duplicates, fill gaps | – |
| 4 | Features | Each operation reads its columns through a tracked view | Observations |
| 5 | Execute | Compute the output | Observations |
| 6 | Lineage | Build the DAG, label each edge observed or declared | `graphs/lineage.json` |
| 7 | Propagate | Push restrictions to every derived asset | – |
| 8 | Decide | Rules give PASS, WARN or FAIL | `reports/` |
| 9 | AI review | Optional second reader | Stored beside the decision |
| 10 | Gate | Record, or withhold the output of a FAIL | Output file, unless withheld |
| 11 | Evidence | Hash inputs and result | `evidence/<operation>.json` |

`trace.json` records what each stage read, produced and decided, and is what the interface plays back. It holds no row
values and is not an input to any decision.

## Web interface

`python app.py gui` starts a Starlette server on 127.0.0.1:8600. The page is plain ES modules with no build step and loads
nothing from other sites. There is no login, so it is meant for one person on their own machine. Requests with an unknown Host
header are refused, and requests that change something need an `X-DataGuard` header, which another website cannot send.

| View | Shows |
|---|---|
| Check | Pick the data and start. Own files, AI mode, gate and earlier checks are folded away |
| Result | One sentence for the run, then one answer and one reason for each use. Opens to the details, the evidence and your own answer |
| How it was decided | The lineage graph in five steps: read, work, connect, pass limits on, judge |
| Technical: every step | All stages of every operation, with a player |
| Technical: try a policy change | Change a policy as a draft and see which decisions would change |
| Technical: the AI layer | What the AI may and may not do, and its measurements |
| Technical: measurements | Results of the rule evaluation |

The everyday views are in `static/simple.js`, the technical ones in `static/app.js`.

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
Operation outputs are aggregates (for example, mean values by group). `--keep-rows` or "Keep rows" in the interface writes the
input copy and the cleaned table. Run folders can be deleted with `delete_run` or the web interface.

## AI layer

See [AI_LAYER.md](AI_LAYER.md). The models run on the CPU of this machine and see names and phrases, never row values.

## Extension points and their limits

- New dataset: a new bundle folder with a manifest, a policy and operations. Run the preflight; treat WARN and FAIL seriously.
- New operation kind: add to `KNOWN_KINDS` and to `operations/executor.py`. Unknown kinds are recorded as generic and reviewed,
  never PASS.
- Not supported: SQL parsing, streaming input, multi-user access control, signed evidence.
