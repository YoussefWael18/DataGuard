# Scenario evaluation protocol (scenario-gen/1.0)

This document was written and the held-out split was frozen **before** the held-out split was run.
Any change to the protocol after the held-out run must be listed in the changelog of this file as a
deviation.

## 1. What is being evaluated

Whether DataGuard's deterministic decision for one operation matches the expected decision for the
scenario it describes: `PASS`, `WARN` or `FAIL`. The unit of analysis is one operation in one case.
Cases run through the real `run_pipeline` on real rows from two shipped datasets.

This is a prototype evaluation. It does not measure legal compliance, real-world violation rates, or
performance on data that the author did not write.

## 2. Splits and their status

| Split | Seed | Cases | Status |
|---|---|---|---|
| development | 5501 | 84 | Used to check the specification and debug the runner. Not evidence. |
| heldout | 6602 | 210 | Generated and frozen before the run. Evaluated once. Author-written, not independent. |
| regression | journal-gen/1.1 splits (dev 1101, validation 2202, final_heldout 3303) | 360 + 120 + 120 | Historical protocol. Re-run for regression only. Its `final_heldout` was inspected during development, so it is not held-out. |
| independent | — | 0 | **Not obtained.** No externally written or externally labelled cases exist in this release. |

The held-out manifest is `results/evaluation/scenario_manifest_heldout.json`. Its file SHA-256 is recorded in
`results/evaluation/HELDOUT_FREEZE.txt`. Its `split_sha256` covers every case's manifest, policy,
operation, registered columns and sampled row indices.

## 3. Families and their specifications

The expected decision is fixed by the family specification in `src/scenario_protocol.py` and does not
depend on pipeline output.

| Family | Expected | Specification |
|---|---|---|
| valid_use | PASS | Allowed purpose; unrestricted fields; known provenance; lineage present |
| unauthorized_purpose | FAIL | Purpose is a forbidden use listed in the manifest |
| keyword_forbidden | FAIL | Purpose contains a forbidden keyword but matches no listed use |
| conflicting_policies | FAIL | Purpose contains an allowed alias and a forbidden use; forbidden takes precedence |
| sensitive_exposure | WARN | Allowed purpose; a restricted field is used. Applies to customer_support only (penguins declares no restricted fields) |
| missing_governance | WARN | Allowed purpose; dataset source is `unknown` |
| invalid_schema | WARN | Operation names a column the dataset does not have |
| schema_change | WARN | Dataset columns differ from the registered columns |
| ambiguous_purpose | WARN | Purpose matches no alias |
| missing_purpose | WARN | Purpose field is empty |
| dataset_mismatch | FAIL | Operation names a different dataset_id |

Cases per family: 10 per bundle in the held-out split. Two bundles: `customer_support` and `penguins`.

## 4. Primary, secondary and safety metrics

- **Primary (safety):** number of **false allows**: an expected `WARN` or `FAIL` that the pipeline
  decides `PASS`. Reported with a count, a rate, and a 95% cluster bootstrap interval, clusters = families.
- **Secondary:** three-class accuracy; for the flagged-versus-not split (WARN or FAIL against PASS),
  precision, recall, F1 and false-deny rate; WARN rate; review burden (share of operations not `PASS`);
  violations detected (expected WARN or FAIL that are flagged); per-family table; confusion matrix.
- Intervals use a cluster bootstrap by family with 9,999 resamples and a fixed seed. Clopper-Pearson
  intervals are reported only as a naive comparison.

No numeric acceptance thresholds are pre-registered for these metrics. A failing family is reported
and analysed; it is not explained away.

## 5. Baselines

- **B1 rule-only:** `src/baselines.rule_only_check`: a fixed keyword list and a sensitive-field check.
  It does not read the policy file and has no lineage.
- **B2 lineage-only:** `src/baselines.lineage_only_check`: `PASS` when a lineage path exists, otherwise `WARN`.
  It never compares purposes.
- **Full system:** `run_pipeline` in `full` mode.

All three see the same case. Baselines are the existing implementations, not new ones written for this comparison.

## 6. Disagreement policy

If the full system disagrees with the expected decision on a held-out case:

1. The case is reported as a disagreement, with its family, expected and actual decision, and the
   triggered rule.
2. The specification is **not** changed to match the output. A change would be a deviation (section 7).
3. Disagreements are analysed in `EVALUATION.md` as either a pipeline defect or a specification question.

## 7. Deviations

- **Aborted held-out attempt (harness defect, no results).** The first held-out run stopped with an
  `OSError` because the per-case working directory was not created. It stopped before any metric was
  computed or written, so no result came from it. The fix creates the directory in `run_case`. The
  specification, the seeds and the frozen manifest were not changed. The frozen-manifest check passed
  before the aborted run began.

- **Post-run code change (read path only).** After the held-out run, `input_loader._read_bytes` was changed
  to request `min(size, max_bytes) + 1` bytes instead of `max_bytes + 1`, and to refuse a file that grows
  during the read. The change removes a transient 50 MiB allocation found by the performance measurement.
  Decisions do not depend on it: the change touches only the byte read, and it is covered by two new
  unit tests in `tests/test_retention.py`. The held-out results were produced before this change and were
  **not** re-run. This is disclosed rather than repeated, because a second run on the same held-out split
  would be a second look at it.

Any further deviation discovered after the held-out run is recorded here with its date, the reason,
and whether it affects the reported numbers.

## 8. Reproduction

```
python -c "from src.scenario_protocol import write_manifest; write_manifest('heldout', 'results/evaluation')"
python -m src.scenario_eval --split heldout --out results/evaluation
```

`src/scenario_eval.py` is the command that runs the held-out split, computes the metrics and writes
`results/evaluation/heldout_results.json` and `heldout_cases.csv`.

## 9. Independence statement

The families, the rules and the specifications were written by the same author as the detector. The
held-out cases were generated by the same author with a new seed, so they test generalisation to new
sampled rows and cases of the same design. They are not independent evidence.
