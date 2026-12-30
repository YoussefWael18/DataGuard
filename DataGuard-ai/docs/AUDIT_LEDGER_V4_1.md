# Audit issue ledger (V4.1)

Scope: the nine items in the V4.1 brief, plus defects found while working. Each entry states what was **reproduced from source**, what was **not reproduced or only partly confirmed**, and the evidence. No independent assessment file was present in the workspace (searched the uploads folder and the whole filesystem); the findings below come from source, not from that report.

Status key: CONFIRMED (reproduced, fixed, regression-tested); PARTLY (part reproduced); NOT REPRODUCED; OPEN (known, not fixed).

| ID | Area | Status | Severity (as found) | Evidence (before the fix) | Fix and tests |
|---|---|---|---|---|---|
| A1 | Restricted target not checked | CONFIRMED | High (PASS path) | `detect_propagated` checked only `fields_used`; the target was never checked. Reproduced: a restricted target gave PASS. The legacy `detect` did the same. | `declared_target()` in `src/operation.py`; both detectors check fields plus target. `tests/test_audit_v41_decisions.py` (8 defect tests fail on pre-change code; 5 controls pass). |
| A2 | Untracked input dropped, enabling PASS | CONFIRMED (reachability conditional) | High (if reachable) | `build_taints` store lookup returned None and the input was filtered out before combining. Reproduced: allowed root plus untracked input gave PASS. Reachable when `inputs` names an asset that is not in the lineage graph. Pipeline-built inputs come from graph edges, so the pipeline path is not reachable this way. | New R6_MISSING_LINEAGE WARN for missing inputs; PASS cannot result. Same test file. |
| A3 | CLI reads whole file before size check | CONFIRMED | Medium (memory) | `app.py` called `Path.read_bytes()` before `prepare_input`. | `read_bounded_file()` in `input_loader`; CLI and bundled demo use it. `tests/test_audit_v41_cli_inputs.py`. The unreadable-file test is skipped under root and passes when run as an ordinary user (verified as `nobody`). |
| A4 | Permissions applied late; chmod errors swallowed | CONFIRMED | High (sensitive data) | `restrict_permissions()` ran only at the end; `input_meta.json` and config were written first; `except OSError: pass`. | Umask 077 during `execute_run`; restriction right after the run folder exists; `PermissionSetupError` raised on failure; symlinks refused. `tests/test_audit_v41_permissions.py` (5 of 9 fail on pre-change code; the other 4 are controls). Caveat: umask is process-wide (see OPEN-2). |
| A5 | Run identity from run.json; symlinked base | CONFIRMED (partly) | Medium | Dashboard built `OUT/runs/<id>` from an ID read from run.json; a tampered run.json could redirect loads. `delete_run` was already protected by `safe_join`. A symlinked outputs base is accepted by design (trusted developer setting); symlinks *below* it are refused. | `open_run()` and `list_runs()` use the folder name; mismatched run.json is listed `inconsistent` and not opened; symlinked runs folder refused. Dashboard routed through `open_run`. `tests/test_audit_v41_containment.py` (14 tests). Not browser-tested (OPEN-3). |
| A6 | Different evidence defaults by entrypoint | CONFIRMED | Medium | `run_pipeline` default `legacy`; `execute_run` and CLI `conservative`. | API default is now `conservative`. Legacy still available explicitly. Historical runners (scenario, evaluation, performance) pinned to `legacy` so their recorded results remain reproducible. `tests/test_audit_v41_entrypoints.py`. Finding: the remaining difference between the bare API and `execute_run` is driven by recorded observations, not only by the mode (documented). |
| A7 | Calibration artifact vs provenance | PARTLY | Low (metadata) | Historical `model.thresholds` says 0.5 / 0.1, but the scored method parameters (wordllama 0.35 / 0.2) match the code. The earlier V4 claim that a re-run reproduced the artifact exactly was incomplete. Regenerating gives identical scores and comparisons; only the metadata block differs. | Historical JSON left unchanged, note added (`NOTE_V41.md`). New run in `results/advisor_calibration_v41/`. `advisor-eval` now takes `--out` and refuses a non-empty folder; before, it overwrote the historical path. |
| A8 | Rule documentation lists only R0–R8 | CONFIRMED | Medium (documentation) | Code emits 18 rule IDs (R0–R13, R1P, R1B, R3 two variants, R9 and R12 two variants). | `docs/RULES.md` lists them from source, including overloaded IDs (R3, R6, R9). ARCHITECTURE, RESEARCH_METHODOLOGY and AI_FEATURE corrected. |
| A9 | Evaluation claims conflate evidence types; baselines | PARTLY | Medium (interpretation) | The docs already separated same-author and independent evidence; baselines were described as "fair" without caveat. | EVALUATION.md states the baselines are weak and why. Scenario families lack the adversarial cases (see D4). |
| A10 | Performance overclaim | NOT REPRODUCED as a defect | — | Existing docs state single-machine, in-memory, tracemalloc, up to 50,000 rows. | No change needed beyond keeping that wording. |

## Defects found while working (not in the brief)

| ID | Finding | Status | Fix |
|---|---|---|---|
| D1 | CLI printed the absolute input path in "Input not found". | CONFIRMED | Prints the file name only. |
| D2 | `advisor-eval` overwrote the historical calibration folder. | CONFIRMED | `--out` option; refuses non-empty folder. |
| D3 | Frozen scenario results depended silently on the pipeline default. | CONFIRMED | Pinned to `legacy` in the historical runners. Development split re-run: identical decision metrics to the pre-change code (84 cases). |
| D4 | The 210 scenario families contain no restricted-target, mixed-root, untracked-input or missing-lineage cases. | CONFIRMED (coverage gap) | Not fixed: needs new families (see Phase 4 status). Result: the held-out set cannot measure A1 or A2. |
| D5 | Regression rerun of the frozen 210 cases after the fixes. | Done | Zero differences in decision metrics versus the historical result. Written to `results/evaluation_v41_regression/`, labelled a regression rerun, not a held-out result. |
| D6 | Dependency: pinned `pillow==13.0.0` has GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940 (ImageMath integer divide by -1, crash). | OPEN | No fixed version exists in the package index available here. Not called by this project's own code (no `ImageMath` or `PIL` import in src, app or dashboard). Reachability through matplotlib or streamlit not verified. Recorded; not hidden. |
| D7 | Bandit on changed code: 2 B105 (`SEVERITY` dict, false positive), B311 (seeded RNG for reproducible benchmarks, not security), B404/B603 (`performance.py` launches a fresh Python process with fixed arguments). | Reviewed | No code change; notes in SECURITY_AND_PRIVACY.md. |

## Open items

- CLOSED (was OPEN-1): the unreadable-file CLI test passes as an ordinary user. All 47 V4.1 regression tests passed as `nobody` in the clean-environment copy.
- OPEN-2: `private_file_creation` changes the process umask. Unsafe if other threads create files during a run. The dashboard runs runs in Streamlit's threads; this is not verified under concurrent sessions.
- OPEN-3: no browser test for the run-loading containment path yet.
- OPEN-4: D6 pillow advisory, see above.
- OPEN-5: `pip-audit` was run only against `requirements-tested.txt` (1 known vulnerability: D6).
