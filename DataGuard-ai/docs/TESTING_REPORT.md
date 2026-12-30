# Testing and verification report (DataGuard AI)

Results below come from runs recorded during this release. Final numbers for the release ZIP are in the section "Clean-environment run" and are filled in from that run's output.

## Stage 1 to 7 test coverage

- Pipeline correctness, regression, evidence replay, edge cases, security, retention, dataset interface (CSV, JSON, Parquet, explicit schema, third sensor schema), CLI, advisor (boundary, NaN and shape errors, missing weights, absent package, fallback invariance), scenario protocol (frozen manifest, tampered split refused).
- Real-browser tests (Stage 7): 18 tests in Google Chrome 159 through Playwright.
  - Start page privacy text; demo run stores no rows by default; keep-rows stores input only when ticked; invalid run IDs refused with nothing created; uploader refuses `.xlsx`; mislabelled JSON refused by the app; JSON upload runs; oversized upload (51 MB) refused by the server; delete removes exactly one run.
  - Operations YAML: valid file accepted; unsafe operation names rejected; malformed YAML shown as an error.
  - Operations page renders and the run's operations are recorded; lineage page shows the source-of-truth table and neighbour summary; evidence page offers downloads and saves a review to `review.json`; the advisor option leaves every decision unchanged.
- Not covered in the browser: other browsers, mobile, accessibility audit, the evaluation page, and the schema option (not exposed).

## DataGuard AI: results of the final run

Environment: Linux, Python 3.13.18 in a virtual environment, pandas, numpy, streamlit 1.69.0, wordllama 0.4.0.post1
(model loaded from local files), scipy, pyflakes, pytest, Playwright 1.66.1 with Google Chrome 159.

| Check | Command | Result |
|---|---|---|
| Unit and integration tests | `python -m pytest -q --ignore=tests/browser` | **436 passed, 1 skipped** |
| Browser tests (real Chrome) | `python -m pytest -q -m browser tests/browser` | **22 passed** |
| Static analysis | `python -m pyflakes src tests app.py dashboard` | clean |
| Hybrid tests (new) | `tests/test_v5_hybrid.py` | **49 passed** |
| AI evaluation (frozen configuration) | `python app.py ai-evaluate` | written to `results/ai_evaluation/` |
| Calibration | `python app.py ai-calibrate` | written to `config/ai_thresholds.json` (constraint met) |

The skipped test is `test_unreadable_file_is_refused` (`tests/test_audit_v41_cli_inputs.py`). It checks file
permission bits, which root ignores, so it runs only as an ordinary user. It passed in the V4.1 run as an
unprivileged user. It was **not re-run** as an unprivileged user for this release. The CLI code path it covers
is unchanged by this release except for the optional `--hybrid` flag.

### What the new tests cover

- AI score generation (allowed minus forbidden), probability bounds, the closest-use explanation, uncertainty flag.
- Threshold boundaries at and around `t_high` and `t_low`, including `UNCERTAIN` inside the band.
- Invalid configurations: missing file, reversed or out-of-range thresholds, non-positive slope, boolean and NaN values, missing fields, unknown or invalid fusion options.
- Fusion: policy FAIL is final; AI unavailable never produces PASS; agreement; uncertainty lowers PASS; conflict; promotion only when the purpose-wording rule is the only finding; missing purpose never promoted; failed operation not sent to the AI; reproducibility; contributions stored.
- Pipeline integration: the AI cannot override a policy FAIL; evidence with the hybrid block still replays with integrity; hybrid requires the conservative full mode; deterministic mode unchanged.
- Human review: reviewer label, reason required for accept or reject, FAIL cannot be accepted, override vs confirmation source, invalid reviewer ID and status refused, default label.
- Calibration: positive slope on separable scores, wrong-label and wrong-split files refused, dry run writes nothing.
- Metrics: confusion matrix and rates on a known example; Clopper-Pearson known values; macro F1 for a class never predicted correctly.
- Leakage: evaluation refuses thresholds fitted on different data.
- Failure modes: broken embedder reported as unavailable and never as PASS.
- Shipped consistency: thresholds file matches the calibration file hash (skipped if the model is not installed).

### Regression and disclosures

- Without `--hybrid`, the decisions for the bundled sample match the V4.1 backup exactly (`['WARN', 'FAIL', 'WARN']` without a runtime recorder, checked against `v4_pre_v5_backup`).
- Browser tests were updated for the new page names. One browser test was first written against the wrong start page and was fixed; it passed after the fix.
- In the clean-extraction run of the release, the review-save browser test failed once: the success message was cleared by the rerun that follows a save, so the test could miss it. The message now persists across that rerun. The test then passed, and the full browser suite passed (22 of 22) in the working tree and in the release.
- The test phrase set was printed once during development (to debug the evaluation script) before the report was generated. Thresholds and fusion rules were not changed after that. See `AI_MODEL_AND_THRESHOLDS.md`.
- No browser test was written for the Policy Studio YAML checker or the Settings page; they are covered only by the page smoke test (every page renders without exceptions).

## Development environment

| Check | Result |
|---|---|
| `python -m pytest -q` | 359 passed, 0 failed, 0 skipped (about 78 s). |
| `pyflakes src tests app.py dashboard` | Clean. |
| `bandit` 1.9.4 on `src`, `app.py`, `dashboard` | 3 Low B105 findings, all false positives on the `SEVERITY` dictionary (documented, not suppressed). |
| `pip-audit` | **Not run.** |

## Clean-environment run (Stage 8)

Environment: fresh virtual environment, Python 3.13.18, pinned requirements, from a copy of the working tree. The final release ZIP was verified separately; see the section below.

- Full suite: 352 passed, 0 skipped at the first clean run. The 7 later browser tests (operations YAML, operations, lineage, evidence, advisor) brought the total to 359; the final number is in the release verification section.
- Dashboard startup on a fresh profile: health check OK, after the credentials file is present. Without it, Streamlit shows its onboarding email prompt, which is expected on a first run.

## Documented command runs (clean environment)

All exit 0 unless noted: `generate` (sample SHA-256 `035980607055d4a6c47baa77ab05e67f73e9976c6a959e834493bbf11ba78ab2`); `run --bundle customer_support`; `run --bundle penguins --run-id penguins-1`; `penguins-2 --advisor`; duplicate run ID refused (exit 2); `pipeline`; `evaluate` (30 of 30 replays consistent); `demo`; `journal-eval`; `scenario-manifest --split heldout` (hash identical to frozen); `scenario-eval --split development` (84 cases, 0 false allows); `advisor-eval` (reproduces saved results); `performance --repeats 3`; `run --bundle "../etc"` refused (exit 2).

## Network trace

During dashboard testing, the browser contacted only `127.0.0.1`. A `checkip.amazonaws.com` lookup occurred only with `headless = true`, which the project does not use. Its refusal by the sandbox proxy was observed in a debugging run.

## Clean-environment run from the release ZIP

See the release section of the final response and RELEASE_MANIFEST.md for the exact counts and checksums of the ZIP that was verified.
