# Evaluation results (V4)

Each kind of evidence below is kept separate. No number here is an independent validation. The rules and the synthetic scenarios were written by the same author, so every scenario result is a **consistency check against the author's own specification**, not evidence that the rules are correct for real use.

| Evaluation type | Data | Purpose | Status |
|---|---|---|---|
| Historical | Earlier generations `docs/evaluation_history/` | Record earlier results. | Read-only record. |
| Development | Scenario split `development` (84 cases, seed 5501) and advisor development phrases (36) | Tune and debug. | Used freely. |
| Regression | Legacy 30-case / 301-item set `results/journal_evaluation_gen1.1/` | Detect changes from the earlier version. | Same author; regression only. |
| Held-out | Scenario split `heldout` (210 cases, seed 6602, manifest frozen) and advisor held-out phrases (30) | Final check, run once. | Run once per protocol; see the deviation log. |
| Independent | **None.** | Would show generalisation to data the author did not produce. | **Not obtained.** |

The held-out protocol is pre-registered in [docs/evaluation/SCENARIO_PROTOCOL.md](evaluation/SCENARIO_PROTOCOL.md), which includes a deviation log. The held-out manifest's file hash is `128ca6d45eb433cf25e3e169f538f7cf6437af75141e7d299ceb84c952d80c8b` (`results/evaluation/HELDOUT_FREEZE.txt`), and running `scenario-manifest --split heldout` regenerates the same split hash.

## Scenario held-out results (210 cases, one run)

Expected decisions: `valid_use` should be PASS. Unauthorised purpose, keyword forbidden, conflicting policies and dataset mismatch should be FAIL. Sensitive exposure, missing governance, invalid schema, schema change, ambiguous purpose and missing purpose should be WARN.

| Method | Three-class accuracy | False allows (non-PASS cases allowed) | False denies | Flag F1 |
|---|---|---|---|---|
| Full pipeline | 1.000 | 0 of 190 | 0 | 1.000 |
| Rule-only baseline (fixed keywords and sensitive fields) | 0.395 | 104 of 190 (rate 0.547; cluster-bootstrap CI 0.283 to 0.779) | 1 | 0.621 |
| Lineage-only baseline | 0.095 | 190 of 190 (rate 1.0) | 0 | — |

- The full pipeline's **review burden is 0.905**. That is the base rate of non-PASS cases in this split by design, not a pipeline measurement on real data.
- WARN rate of the full pipeline: 0.524.
- The lineage-only baseline never compares purposes, so it allows every case; it is included to show what lineage alone does not catch.
- The full pipeline agreed with the specification on all 210 cases. A perfect score on a set the author designed to match the rules shows only that the implementation matches the specification.

Bootstrap resamples cluster by family and use seed 20261224 (9,999 resamples).

## Development results

Scenario development split: 84 cases, 0 false allows.

## Regression results (legacy set)

Replay of stored evidence: 30 of 30 consistent. The legacy same-author regression set (301 items) gives proposed accuracy 1.000 and 0 false allows. The manifest hash is recorded in `results/journal_evaluation_gen1.1/manifest.json`. The set is kept only to detect regressions; it is not evidence of generalisation.

## Performance (single machine, 10 timed runs, warm-up discarded)

| Rows | Median pipeline time | IQR | Peak traced memory (tracemalloc) |
|---|---|---|---|
| 1,000 | 0.010 s | 0.001 s | 0.3 MiB |
| 10,000 | 0.013 s | 0.001 s | 3.0 MiB |
| 50,000 | 0.041 s | 0.002 s | 15.2 MiB |

Fresh-process startup median is about 0.56 s. Process RSS and CPU time were not measured. These are measurements on one sandbox machine, not a general performance claim. Memory was measured in a separate pass from timing. An earlier defect showed a constant 50 MiB peak; that was a read allocation, now fixed.

## Advisor results

See [AI_FEATURE.md](AI_FEATURE.md). Held-out accuracy 0.467 for WordLlama versus 0.200 exact and 0.267 token overlap, on 30 same-author phrases, with 0 critical errors.

## What these results do not show

- Real-world accuracy, legal correctness, or fitness for any use.
- Performance on data other than the synthetic scenarios and the bundled samples.
- That the rules are complete. The scenario families cover only the cases the author chose to specify.

## V4.1 notes (read with the sections above)

- **Baselines are weak comparators.** The rule-only baseline has fixed keywords and sensitive fields. The lineage-only baseline never compares purposes. Their results show that these simple checks miss what the full pipeline is designed to catch. They do not show superiority over a representative policy engine, and no representative system was evaluated.
- **The scenario families do not cover the V4.1 defects.** None of the 210 cases contains a restricted target, mixed known and untracked inputs, or a missing lineage record. The historical results cannot show whether A1 or A2 are fixed.
- **Regression rerun (V4.1).** `results/evaluation_v41_regression/heldout_results.json` reproduces the frozen 210-case run under V4.1 code. Zero differences in decision metrics. Labelled a regression rerun: these cases have been viewed and used, so they are not held-out evidence.
- **Development split (V4.1).** 84 cases; decision metrics identical to the pre-change code.
- **Advisor calibration.** The historical artifact is unchanged; a regenerated artifact (`results/advisor_calibration_v41/`) reproduces every score; only the stored metadata block differs (see AUDIT_LEDGER_V4_1.md, A7).
