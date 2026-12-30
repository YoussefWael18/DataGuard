# Changelog

## DataGuard AI (Guided Story, React and Tailwind)

- Guided Story: a finished run opens as a story. The data travels from component to component and waits at each one, with what it is, what happened and why it matters in plain words. Text and numbers come only from the run's own records and the stored evaluation (`src/run_story.py`).
- AI explained for non-technical readers: a "does not fit, not sure, fits" scale and a report card in counts.
- The story, decision summary, report card, lineage graph and progress strip are React with Tailwind CSS inside Streamlit.
- Void black, blue and green theme. Page names lost their numbers. Technical detail moved into tabs and expanders; nothing was removed from the evaluations.
- The engine, policy rules, AI model, thresholds, evidence format and stored evaluation results are unchanged.

## DataGuard AI (navy redesign, P0 correctness fixes)

Product name is DataGuard AI. The earlier name "DataGuard AI Supported" is kept in the history below.

- Bundle identity: AI thresholds calibrated for one policy bundle are refused for any other bundle. Penguins runs deterministic mode until it has its own calibration.
- Mixed taint inputs: a missing or unknown input is named in the R6 finding. It never becomes PASS.
- Lineage Explorer: interactive graph built from recorded lineage (pan, zoom, select, highlight the path). Empty state when no lineage is recorded.
- Data Workbench: first 10 rows preview, restricted and sensitive columns masked unless revealed for the session, column profile, missing shares, bundle-fit note.
- Overview, AI Decision Center and Evaluation Lab: charts built from stored run folders and evaluation files, with empty states.
- Active run selector in the sidebar; the newest run is the default.
- Visual design: navy, blue, teal and violet. PASS green, WARN amber, FAIL red, AI violet.
- Tests added: bundle calibration, mixed taint inputs, lineage view, dashboard data functions, three browser tests for lineage, preview and run selection.

## DataGuard AI Supported

Built on the V4.1 baseline (`dataguard-ai-v4.1.zip`, kept unchanged). The product name has no version number.
The earlier sections below are the history and keep their version labels.

### Added: hybrid decision
- `src/decision_fusion.py`: fusion of the policy result with the AI assessment, rules P1 and A1 to A7, every step stored as a contribution. A policy FAIL is final.
- `src/ai_model.py`: AI compatibility model: raw margin (allowed minus forbidden similarity), Platt-scaled probability, labels COMPATIBLE / UNCERTAIN / INCOMPATIBLE, column-name risk (informational), explanation.
- `src/ai_calibration.py` and `python app.py ai-calibrate`: fit on the calibration split only; threshold grid; false-allow target 0.05; writes `config/ai_thresholds.json` with the calibration file hash.
- `src/ai_evaluation.py` and `python app.py ai-evaluate`: deterministic vs AI-only vs hybrid on the test split, with leakage checks; writes `results/ai_evaluation/`.
- `src/ai_metrics.py`: confusion matrix, per-class precision, recall, F1, macro F1, false-allow and false-deny rates, abstention, review burden, Brier score, ECE, Clopper-Pearson intervals.
- `src/hybrid.py`; `run --hybrid`; `run_workspace.execute_run(hybrid=...)`; `run.json` records `decision_mode` and the hybrid configuration.
- Evidence files carry a `hybrid` block (AI assessment, fusion) with its own hash. The deterministic part is unchanged and replays.
- `src/review.py`: reviews with a reviewer label, a reason (required for accept or reject), an override flag, and no authentication claim.
- Author-written phrase sets: `data/ai_labels/calibration_phrases.csv` (60) and `test_phrases.csv` (60), with no shared text.

### Changed: dashboard
- Eight pages named by purpose: Overview, Data Workbench, Policy Studio, AI Decision Center, Lineage Explorer, Evidence & Audit, Evaluation Lab, Settings & Model.
- The Overview reads all run folders. The Data Workbench shows schema and counts, not row values. The AI Decision Center shows the score, thresholds, fusion contributions and the review form.
- The Policy Studio checks an edited policy file and does not save it.
- Hybrid mode is a switch on the Run tab; it is off when the thresholds file cannot be loaded.
- Pipeline strip mapping updated: Decide opens the AI Decision Center, Lineage the Lineage Explorer, Evidence the Evidence & Audit.

### Changed: behaviour
- Without `--hybrid` the decisions are the V4.1 decisions. Checked against the backup on the bundled sample.
- `SOFTWARE` string in new runs: "DataGuard AI Supported (research prototype)". Old runs keep their recorded string.

### Known
- Under the frozen defaults the hybrid scores below the AI alone on the test phrases (see docs/AI_MODEL_AND_THRESHOLDS.md).
- The test split was seen once during development. See LIMITATIONS_AND_FUTURE_WORK.md.

## V4.1 (audit remediation)

Source of the work: `docs/AUDIT_LEDGER_V4_1.md`. The V4.0 release ZIP is unchanged and kept as the historical baseline.

### Dashboard (V4.1, UI)
- Black-and-white brutalist layout (theme in `.streamlit/config.toml`, CSS block in `dashboard/streamlit_app.py`).
- React pipeline strip (`dashboard/pipeline_component/`, built to `dist/`) shown on every page: Input, Check, Run, Decide, Lineage, Evidence, with state, a NEXT line, and click-to-navigate.
- Page names and the sidebar are unchanged. Streamlit's own agent-skills popup is hidden.
- Browser tests for the strip and layout: `tests/browser/test_pipeline_browser.py` (4 tests).

### Changed (behaviour; read before upgrading)
- `run_pipeline` now defaults to `evidence_mode="conservative"`, matching `execute_run` and the CLI. Before, the API default was `legacy`, which can PASS declared-only lineage. Callers that depended on the old default must pass `evidence_mode="legacy"` explicitly. Known effect on the bundled customer-support sample: `support_performance_report` is PASS under `legacy` and WARN under `conservative` when called without a recorder.
- Restricted fields are checked on the operation's target as well as `fields_used`, in both detectors. Severity still follows the policy's `field_violation_decision`.
- An input with no lineage record now produces R6_MISSING_LINEAGE (WARN) and cannot support PASS. Forbidden purposes still FAIL.
- Run permissions: files and folders are created owner-only during a run (POSIX) and restricted immediately after the run folder is created. A failure to restrict raises `PermissionSetupError`; it is no longer ignored.
- Run identity is the folder name. A `run.json` that names a different run is listed as `inconsistent` and cannot be opened.
- `advisor-eval` writes to `--out` (default `results/advisor_calibration_v41`) and refuses a non-empty folder. It no longer overwrites `results/advisor_calibration/`.
- The CLI reads input files through a bounded reader; the missing-file message shows only the file name.

### Fixed
- Restricted target fields could produce PASS (A1).
- Inputs without a lineage record were silently dropped (A2).
- The CLI read whole files before the size check (A3).
- Run files were made restrictive after they were written, and chmod failures were ignored (A4).
- The dashboard built run paths from an ID stored in `run.json` (A5).
- The stored calibration metadata block recorded 0.5 / 0.1 thresholds; the scored parameters were correct (A7, metadata only).

### Added
- `docs/RULES.md`: rule inventory from source (18 IDs, including overloaded IDs).
- `docs/AUDIT_LEDGER_V4_1.md`: findings, status and evidence.
- Regression tests: `tests/test_audit_v41_*.py` (decisions, CLI inputs, permissions, containment, entrypoints).
- `results/evaluation_v41_regression/`: regression rerun of the frozen 210 scenarios. Not a held-out result; the set has been used.

### Verified
- Full suite (see TESTING_REPORT.md for counts and the clean-environment run).
- Development-split scenario metrics unchanged from the pre-change code (84 cases).
- Regression rerun of the frozen 210 cases: zero differences in decision metrics against the historical result.

### Not done in V4.1
- Independent scenario authors and labels; a new held-out evaluation.
- Policy-profile workbench and side-by-side experiments.
- Dataset acquisition with verified licences.
- OPA comparison.
- Pillow advisory (no fixed version available; see ledger D6).

## V4 (this release)

### Fixed
- Pipeline crash when an operation used the same column as an input field and its target (`purchase_history` in the advertising operation). Declared columns are now de-duplicated.
- `validate_replay` read evidence before checking its structure; malformed evidence now fails closed with a message.
- The pipeline bypassed the shared loader; it now reads every file through `dataset.load_dataset`.
- Declared text columns lost leading zeros before a schema applied; the CSV parser now reads declared text columns as text.
- Reading a file allocated 50 MiB regardless of size; reads are now bounded by the size limit. A file that grows during a read is refused.
- Dashboard Run page asked the user to visit Preflight first; it now computes the checks itself and lists any failing check.
- Dashboard Run ID field lost typed values after a run; it is now a plain field with a placeholder.
- Dashboard privacy text said "no network"; it now says no network requests and no uploads, which is what is verified.

### Added
- One dataset interface for the CLI, dashboard, pipeline and evaluation: CSV, JSON and Parquet, with optional explicit schema (`--schema`).
- Privacy controls: raw rows are not stored by default; `--keep-rows` and the dashboard checkbox opt in; deletion removes exactly one run.
- Upload and read limits enforced before the data is read.
- Optional advisory model (WordLlama) with `--advisor`, calibrated on a development set only. It never changes decisions.
- Scenario protocol with development and held-out splits, frozen manifests, and cluster-bootstrap metrics; baselines for rule-only and lineage-only checks.
- Performance command with repeated timing and separate memory measurement.
- New commands: `scenario-manifest`, `scenario-eval`, `advisor-eval`, `performance`.
- Real-browser test suite: 18 tests with Playwright and a local Chrome.
- `.streamlit/config.toml` (50 MB upload limit; no usage statistics; no headless external-IP lookup).

### Changed
- The advisor's calibrated margin makes the V3 phrase "show personalised ads…" abstain and recommend review, where V3 gave a mapping. This is a deliberate, conservative change.
- Run folders record input metadata (`raw_rows_stored`, retention, schema).
- Run IDs and bundle names are validated; unsafe names are refused.

### Documentation
- All documents rewritten for V4 (README, architecture, methodology, evaluation, AI feature, security and privacy, reproducibility, testing report, limitations, research positioning, dataset formats, configuration).
- The V4 evaluation protocol was pre-registered before the held-out run; its deviation log is in `docs/evaluation/SCENARIO_PROTOCOL.md`.

### Known deviations and issues
- A held-out run aborted before producing metrics (missing work folder). It was fixed and rerun as the recorded run; the aborted attempt produced no results.
- A change to the input read path was made after the held-out run; the held-out split was not re-run. Disclosed in the protocol.
- The Llama-family licence question for the advisory weights is unresolved; see docs/AI_FEATURE.md.
- The field-level advisor threshold (0.60) is manual and not validated.

## V3 and earlier

See `docs/evaluation_history/` and `docs/verification_log.txt` for earlier evaluation records. The V3 release is unchanged and retained as a backup.
