# Comparison: V4 baseline and DataGuard AI

The V4.1 release (`dataguard-ai-v4.1.zip`) is kept unchanged as the baseline. This document lists what changed.
The product is named **DataGuard AI**. The file and folder names do not carry a version number.

| Area | V4.1 baseline | DataGuard AI |
|---|---|---|
| Decision source | policy rules only | policy rules, then a calibrated AI model, combined by fusion rules P1 and A1 to A7 (opt-in with `--hybrid`, or the dashboard switch) |
| AI role | advisory text only; never changed a decision | can lower a PASS to WARN, or raise a WARN to PASS in one narrow case; never overrides a FAIL |
| Thresholds | advisory purpose thresholds (0.35 similarity, 0.20 margin) chosen on a development phrase set; field threshold 0.60 set by hand | the AI thresholds are fitted on a separate calibration split; the file records the calibration hash |
| Calibration | advisory calibration on a development phrase set | `ai-calibrate` reads only the calibration split; `ai-evaluate` refuses mismatched thresholds |
| Evaluation of the AI | advisory phrase evaluation | deterministic vs AI-only vs hybrid on a separate test split, with confusion matrices, false-allow and false-deny with intervals, abstention, calibration, threshold sensitivity, and runtime |
| Evidence | deterministic result | deterministic result (replayable) plus a hybrid block with the AI assessment and fusion contributions, hashed separately |
| Human review | status and note | status, note, action (accept or reject with a reason of at least 10 characters), reviewer label, and a source flag (`human_review` or `human_override`) |
| Dashboard | 8 pages named by step (Start / Input, Preflight, Run, Operations, Findings, Impact / Lineage, Evidence / Review, Evaluation) | 8 pages named by purpose (Overview, Data Workbench, Policy Studio, AI Decision Center, Lineage Explorer, Evidence & Audit, Evaluation Lab, Settings & Model) |
| Dashboard data | run folders and result files | the same, plus an Overview built from all run folders and a Settings page |
| Style | black and white brutalist layout with React pipeline strip | navy, blue, teal and violet design system; PASS green, WARN amber, FAIL red; React pipeline strip and interactive lineage graph |
| Tests | 409 passed, 1 skipped (V4.1 run, unit and browser suites) | 436 passed, 1 skipped (unit); 22 passed (real browser); 49 of the 436 are the new hybrid tests. See TESTING_REPORT.md |

## What did not change

- The deterministic rules, their severities and their outputs for the bundled samples when `--hybrid` is not used
  (checked by the regression tests against the V4.1 backup).
- The privacy rules: rows are not stored unless the user keeps them, and no row values are displayed.
- The lineage model, the run-folder layout, the observation records and the replay of the deterministic evidence.
- The historical results in `results/` (for example the held-out rule-level evaluation and the V4.1 advisor calibration) are kept unchanged.

## What is new in the release files

- `src/ai_model.py`, `src/ai_calibration.py`, `src/ai_metrics.py`, `src/ai_evaluation.py`, `src/decision_fusion.py`,
  `src/hybrid.py`, `src/review.py`
- `config/ai_thresholds.json`, `data/ai_labels/calibration_phrases.csv`, `data/ai_labels/test_phrases.csv`
- `results/ai_calibration/`, `results/ai_evaluation/`
- `tests/test_v5_hybrid.py`, a page smoke test, and the updated browser tests
- `docs/AI_MODEL_AND_THRESHOLDS.md`, `docs/HYBRID_DECISION_FLOW.md`, `docs/UI_GUIDE.md`, this comparison

## Known differences that users should know about

- The hybrid under the frozen defaults scored below the AI-only model on the test phrases. The reason is in
  AI_MODEL_AND_THRESHOLDS.md.
- The test phrases were printed once during development. The thresholds and rules were not changed afterwards.
