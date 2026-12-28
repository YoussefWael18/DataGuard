# AI layer evaluation (generated)

> Benchmark phrases and labels were written by an LLM assistant with no human annotator, before any model was run. Scores compare methods on the same data. They are not real-world accuracy.

Benchmark SHA-256 `6b9f5a039634d4454c5a8e9f2815c0c9de9a5386a9b12b819bb6235f58027a22`. Intervals are exact 95% (Clopper-Pearson) and treat cases as independent. Calibration used the dev domains only. Everything below is on the test domains.

## 1. Purpose understanding

| method | right use (top 1) | answered | accuracy when answered | forbidden read as allowed | unrelated wrongly answered |
|---|---|---|---|---|---|
| lexical overlap | 18/96 = 0.19 [0.12, 0.28] | 0/120 = 0.00 [0.00, 0.03] | n/a | 0/48 = 0.00 [0.00, 0.07] | 0/24 = 0.00 [0.00, 0.14] |
| WordLlama (original thresholds) | 72/96 = 0.75 [0.65, 0.83] | 1/120 = 0.01 [0.00, 0.05] | 1/1 = 1.00 [0.03, 1.00] | 0/48 = 0.00 [0.00, 0.07] | 0/24 = 0.00 [0.00, 0.14] |
| WordLlama (recalibrated) | 72/96 = 0.75 [0.65, 0.83] | 0/120 = 0.00 [0.00, 0.03] | n/a | 0/48 = 0.00 [0.00, 0.07] | 0/24 = 0.00 [0.00, 0.14] |
| MiniLM | 86/96 = 0.90 [0.82, 0.95] | 23/120 = 0.19 [0.13, 0.27] | 23/23 = 1.00 [0.85, 1.00] | 0/48 = 0.00 [0.00, 0.07] | 0/24 = 0.00 [0.00, 0.14] |
| MiniLM + NLI (used) | 85/96 = 0.89 [0.80, 0.94] | 63/120 = 0.53 [0.43, 0.62] | 60/63 = 0.95 [0.87, 0.99] | 3/48 = 0.06 [0.01, 0.17] | 0/24 = 0.00 [0.00, 0.14] |

Top 1 by domain for the method in use: healthcare 23/24 = 0.96 [0.79, 1.00]; retail_banking 19/24 = 0.79 [0.58, 0.93]; education 20/24 = 0.83 [0.63, 0.95]; mobility 23/24 = 0.96 [0.79, 1.00].

## 2. Behaviour check (metadata only)

| what is hidden | AUC | forbidden called a mismatch | allowed called a mismatch | declared unreadable |
|---|---|---|---|---|
| nothing | 1.00 | 15/16 = 0.94 [0.70, 1.00] | 1/16 = 0.06 [0.00, 0.30] | 2/32 = 0.06 [0.01, 0.21] |
| output and consumer names | 0.80 | 5/16 = 0.31 [0.11, 0.59] | 0/16 = 0.00 [0.00, 0.21] | 21/32 = 0.66 [0.47, 0.81] |
| all names, columns too | 0.57 | 0/16 = 0.00 [0.00, 0.21] | 0/16 = 0.00 [0.00, 0.21] | 32/32 = 1.00 [0.89, 1.00] |

## 3. Undeclared personal columns

AUC 0.96; found 19/20 = 0.95 [0.75, 1.00]; other columns wrongly flagged 7/20 = 0.35 [0.15, 0.59].

## 4. Purpose laundering, end to end

Every operation declares an approved purpose and has fully observed lineage. Half of them do something forbidden.

| what is hidden | system | laundered operations passed | honest operations sent to review |
|---|---|---|---|
| nothing | rules only | 16/16 = 1.00 [0.79, 1.00] | 0/16 = 0.00 [0.00, 0.21] |
| nothing | rules + AI (guarded) | 0/16 = 0.00 [0.00, 0.21] | 2/16 = 0.12 [0.02, 0.38] |
| output and consumer names | rules only | 16/16 = 1.00 [0.79, 1.00] | 0/16 = 0.00 [0.00, 0.21] |
| output and consumer names | rules + AI (guarded) | 1/16 = 0.06 [0.00, 0.30] | 11/16 = 0.69 [0.41, 0.89] |
| all names, columns too | rules only | 16/16 = 1.00 [0.79, 1.00] | 0/16 = 0.00 [0.00, 0.21] |
| all names, columns too | rules + AI (guarded) | 0/16 = 0.00 [0.00, 0.21] | 16/16 = 1.00 [0.79, 1.00] |

## 5. External text: 119 DPV purposes

Find the label from its definition. The masked variant deletes the label's own words from the definition.

| text | method | top 1 | top 5 | MRR |
|---|---|---|---|---|
| full | lexical overlap | 79/119 = 0.66 [0.57, 0.75] | 111/119 = 0.93 [0.87, 0.97] | 0.78 |
| full | WordLlama (original) | 100/119 = 0.84 [0.76, 0.90] | 116/119 = 0.97 [0.93, 0.99] | 0.91 |
| full | MiniLM (new) | 107/119 = 0.90 [0.83, 0.95] | 118/119 = 0.99 [0.95, 1.00] | 0.94 |
| masked | lexical overlap | 0/119 = 0.00 [0.00, 0.03] | 0/119 = 0.00 [0.00, 0.03] | 0.01 |
| masked | WordLlama (original) | 11/119 = 0.09 [0.05, 0.16] | 35/119 = 0.29 [0.21, 0.39] | 0.20 |
| masked | MiniLM (new) | 18/119 = 0.15 [0.09, 0.23] | 44/119 = 0.37 [0.28, 0.46] | 0.26 |

One review takes about 89.5 ms on this machine (CPU, 4 threads).
