# Remediation ledger (DataGuard AI upgrade)

Status values: Confirmed, Already fixed, Partially fixed, Not reproducible, Not applicable, Unverified.
Statuses are based on the source and the tests in this release. Nothing here is an independent validation.

## Issues from the audit

| # | Issue | Status | Evidence / action |
|---|---|---|---|
| 1 | Calibration and thresholds shared across bundles | **Fixed** (P0) | The thresholds file names its bundle. `load_params(bundle=...)` and `load_hybrid(bundle, ...)` refuse another bundle's calibration. Penguins has no calibration, so it runs in deterministic mode. Tests: `tests/test_bundle_calibration.py`. |
| 2 | AI looks only at purpose text | **Confirmed, open** | The model embeds the purpose, the allowed and forbidden lists and the dataset purpose. Dataset description, fields, target and lineage are not embedded. See "AI context still open" below. |
| 3 | Deterministic, AI-only and hybrid need clearer evaluation | **Partially fixed** | `results/ai_evaluation/` compares all three, with accuracy and macro F1 confidence intervals, confusion matrices and per-class precision and recall. The test split is author-written and was seen once during development. |
| 4 | Hybrid produces too many WARN | **Confirmed, open** | On the test split the hybrid's false-deny rate is 11 of 20. A6 (escalate incompatible to FAIL) is off by default. Changing it now would mean tuning on the test split, so it stays open until a new held-out set exists. |
| 5 | UI visually limited | **Fixed** (P1) | Navy, blue, teal and violet design system (`dashboard/ui.py`). PASS green, WARN amber, FAIL red, AI violet. Cards, KPI tiles, flow strip. |
| 6 | Lineage Explorer not interactive | **Fixed** (P1) | React graph (`dashboard/pipeline_component/src/Lineage.jsx`): pan, zoom, click a node, highlighted path. Layout and path come from recorded lineage (`src/lineage_view.py`). Browser test: `tests/browser/test_v5_ui_browser.py`. |
| 7 | Evaluation Lab needs richer charts | **Partially fixed** (P1) | Model comparison with intervals, confusion heatmaps, precision and recall, false allow against false deny scatter, threshold curves for a chosen t_low, per-family bars, reliability diagram. Runtime and memory are shown as measured values. |
| 8 | Policy Studio has no persistence | **Confirmed, open** (P2) | The YAML checker validates and downloads. It does not save. |
| 9 | Dataset and target governance checks incomplete | **Already fixed, covered by tests** | The declared target field is checked (R4). `tests/test_audit_v41_decisions.py`. |
| 10 | Mixed known and missing taint inputs | **Fixed** (P0) | The conservative result stands. The missing or unknown input is now named in the R6 finding. `tests/test_mixed_taint_inputs.py`. |
| 11 | Docs and code consistency | **Partially fixed** | README, UI guide, architecture, comparison and limitations updated for the navy design and the masked preview. This ledger lists what is still open. |
| 12 | Test and release claims must be reproduced | **Verified for this release** | Test counts are in the release report, from clean extraction. |

## Items added by the brief

| Area | Status | Notes |
|---|---|---|
| Overview with real KPIs and charts | Done (P1) | Every figure is computed from stored run folders. Empty states when there are no runs. |
| Data Workbench with actual preview and schema | Done (P1) | First 10 rows. Restricted and sensitive columns masked by default, revealed only by an explicit toggle for the session. Column profile, missing share, bundle fit. |
| AI Decision Center | Done (P1) | Input, AI assessment, policy evaluation, fusion, final result. Calibrated gauge with both thresholds. Findings, fusion steps, decision history, human review form. |
| Human Review Center as its own page | Open (P2) | Review is handled inside the AI Decision Center and in Evidence & Audit. |
| Light theme | Open | Dark navy only. |
| Policy Studio saving | Open (P2) | Validation and download only. |
| Evidence & Audit classes | Done | Verified evidence, untrusted declarations, missing evidence, invalid evidence. Counts are computed per run. |

## AI context still open (P2 and later)

These were in the brief and are not implemented. Each one changes the AI assessment, so each needs a new calibration and a new evaluation before any result is reported.

- Dataset name and description, and dataset metadata, as model input.
- Declared fields, target and output fields as model input. The target is checked by the deterministic rules today.
- Policy descriptions and provenance information as model input.
- Available lineage information as model input.
- An AI-assessed uncertainty indicator beyond the review band.
- Restricted-field and lineage scenarios in the AI evaluation. Only unit tests cover them now.

## Other limits

- Platt probabilities saturate: values above the calibration range display 1.00. The score is labelled as a calibrated score, not a probability.
- Evidence hashes are unkeyed. They are integrity checks, not authentication of authorship or time.
- The reviewer label is not authentication. There are no roles.
- The embedding model's weights licence is unresolved.
- Only Linux has been tested.
