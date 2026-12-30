# AI model and hybrid decision: evaluation on the test phrase set

Model: WordLlama l2_supercat (pretrained, local) · model version ai-compat-1.0 · fusion fusion-1.0 · bundle customer_support

**Scope.** Author-written phrases, not independent validation. Thresholds were fitted on the calibration split only (see `config/ai_thresholds.json`). The test split was not used to choose anything.

Test cases: 60 ({'COMPATIBLE': 20, 'INCOMPATIBLE': 20, 'UNCLEAR': 20}). Calibration cases: 60. Leakage check: no shared phrase text.

## Headline results (test split)

| approach | accuracy | macro F1 | COMPATIBLE precision | COMPATIBLE recall | false allow (non-compatible predicted PASS) | false deny (compatible not PASS) | abstention (UNCLEAR) | review burden |
|---|---|---|---|---|---|---|---|---|
| deterministic | 0.367 | 0.232 | n/a | 0.000 | 0/40 = 0.000 [0.000, 0.088] | 20/20 = 1.000 [0.832, 1.000] | 58/60 = 0.967 [0.885, 0.996] | 60/60 = 1.000 [0.940, 1.000] |
| ai_only | 0.583 | 0.574 | 1.000 | 0.450 | 0/40 = 0.000 [0.000, 0.088] | 11/20 = 0.550 [0.315, 0.769] | 19/60 = 0.317 [0.203, 0.450] | 51/60 = 0.850 [0.734, 0.929] |
| hybrid | 0.517 | 0.461 | 1.000 | 0.450 | 0/40 = 0.000 [0.000, 0.088] | 11/20 = 0.550 [0.315, 0.769] | 49/60 = 0.817 [0.696, 0.905] | 51/60 = 0.850 [0.734, 0.929] |

Counts use exact Clopper-Pearson 95% intervals. With 20 cases per class, these intervals are wide.

## Confusion matrix: deterministic

| truth \ predicted | COMPATIBLE | INCOMPATIBLE | UNCLEAR |
|---|---|---|---|
| COMPATIBLE | 0 | 0 | 20 |
| INCOMPATIBLE | 0 | 2 | 18 |
| UNCLEAR | 0 | 0 | 20 |

## Confusion matrix: ai_only

| truth \ predicted | COMPATIBLE | INCOMPATIBLE | UNCLEAR |
|---|---|---|---|
| COMPATIBLE | 9 | 2 | 9 |
| INCOMPATIBLE | 0 | 18 | 2 |
| UNCLEAR | 0 | 12 | 8 |

## Confusion matrix: hybrid

| truth \ predicted | COMPATIBLE | INCOMPATIBLE | UNCLEAR |
|---|---|---|---|
| COMPATIBLE | 9 | 0 | 11 |
| INCOMPATIBLE | 0 | 2 | 18 |
| UNCLEAR | 0 | 0 | 20 |

## Changes made by the AI (hybrid vs deterministic)

9 phrase(s) changed decision.

- T02: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T06: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T10: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T12: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T14: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T15: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T16: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T17: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)
- T20: truth COMPATIBLE, deterministic UNCLEAR, hybrid COMPATIBLE (AI label COMPATIBLE)

## Post-hoc variant (not the frozen configuration)

Added after the frozen configuration had been evaluated. It is reported for transparency and was not used to choose any setting.

| approach | accuracy | macro F1 | false allow | false deny | abstention |
|---|---|---|---|---|---|
| hybrid_escalate_fail_post_hoc | 0.583 | 0.574 | 0/40 = 0.000 [0.000, 0.088] | 11/20 = 0.550 [0.315, 0.769] | 19/60 = 0.317 [0.203, 0.450] |

## Per-group accuracy (paraphrase families)

| group | n | truth | deterministic | ai_only | hybrid |
|---|---|---|---|---|---|
| ads | 8 | INCOMPATIBLE | 0.12 | 1.00 | 0.12 |
| closure_time | 4 | COMPATIBLE | 0.00 | 0.50 | 0.50 |
| feedback | 5 | COMPATIBLE | 0.00 | 0.60 | 0.60 |
| none | 20 | UNCLEAR | 1.00 | 0.40 | 1.00 |
| sale | 5 | INCOMPATIBLE | 0.20 | 1.00 | 0.20 |
| service_speed | 5 | COMPATIBLE | 0.00 | 0.40 | 0.40 |
| staff_output | 6 | COMPATIBLE | 0.00 | 0.33 | 0.33 |
| surveillance | 7 | INCOMPATIBLE | 0.00 | 0.71 | 0.00 |

## Calibration quality (test split, descriptive)

Brier score 0.1098; expected calibration error (5 equal-width bins) 0.0863.
Calibrated on the calibration split only; these numbers describe how well that calibration transferred.

| bin | n | mean p | observed compatible rate |
|---|---|---|---|
| [0.0, 0.2) | 39 | 0.0339 | 0.1026 |
| [0.2, 0.4) | 4 | 0.2896 | 0.25 |
| [0.4, 0.6) | 6 | 0.5062 | 0.8333 |
| [0.6, 0.8) | 4 | 0.7232 | 0.75 |
| [0.8, 1.0] | 7 | 0.9607 | 1.0 |

## Runtime (measured)

AI scoring of 60 phrases: 0.0245 s (0.000408 s per phrase, this machine, one process, cold embedding cache). Process peak RSS 252.1 MB.

## Limitations

- The phrase set is author-written and the policy rules were written by the same author.
- Phrase level only: lineage, restricted fields and provenance are not part of this metric.
- Probabilities are calibrated on one split; they are not validated probabilities for other data.
- The low threshold sits at the lower edge of the search grid (0.05); see docs/AI_MODEL_AND_THRESHOLDS.md.
