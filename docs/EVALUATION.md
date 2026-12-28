# Evaluation of the rules

The AI layer is evaluated separately: [AI_LAYER.md](AI_LAYER.md) and `results/ai_evaluation/report.md`.

Status: a regression check on a frozen synthetic set written by the author of the rules. It is not an independent
test, not a real-world accuracy estimate, and not a basis for journal submission.

## Protocol (generator journal-gen/1.1)

- Three splits with fixed seeds: `dev` 1101 (8 cases per family, 120 total), `validation` 2202 (8 per family, 120),
  `final_heldout` 3303 (24 per family, 360). Fifteen scenario families.
- Each case has a ground truth built from the family's construction rule. The generator does not import the detector,
  the taint code, the policy code or the recorder (a test enforces this). The truth is not detector output.
- Manifest SHA-256 for this release: `89b5a0b4e68b14c7f2953cc2a52db5d8aff3d4c7caa0a6eed6d0dc902bf19736`
  (the stored digest is in `results/journal_evaluation_gen1.1/manifest.json`). Each case has its own hash.
- Intervals: rate intervals are **cluster bootstrap by family**, 9,999 resamples, seed 20261123. Clopper-Pearson values
  appear only where labelled "naive" and assume independent cases. Clusters are the 15 families (24 cases each on the final split).

### Version history

| version | families | what changed | status |
|---|---|---|---|
| journal-gen/1.0, before family addition | 14 | first generator; `inherited_second_input` not yet present | archived: `docs/evaluation_history/gen1.0_14families_before_family_addition_metrics.json` |
| journal-gen/1.0, after family addition | 15 | `inherited_second_input` added after an ablation run was inspected | archived: `docs/evaluation_history/gen1.0_15families_after_family_addition_metrics.json` |
| journal-gen/1.1 (current) | 15 | the seed string no longer contains the version label, so the version is recorded only in the manifest. Seeds are unchanged. Case content therefore differs slightly from 1.0 | `results/journal_evaluation_gen1.1/` |

The `inherited_second_input` family was added after an ablation run had been inspected. The final split was therefore already
inspected during development. Results on it are regression results. The 1.0 archives are kept as history; their
interval method is the earlier one (estimates are the same, intervals for rates differ).

## Approaches compared

| id | description | why it is included |
|---|---|---|
| B1 | immediate rule: compares the operation purpose only with the policies of its direct inputs | the simplest rule a practitioner might write |
| B2 | lineage only: reports impact, never decides a purpose | shows what lineage alone does |
| B3 | nearest root, no propagation: uses the closest root policy, no taint | the obvious non-propagating alternative |
| B4 | any-ancestor union, every edge assumed observed | the strongest comparator without observation gating |
| P4 | proposed: propagation with observation gating | the method under study |

B4 is the same computation as the ablation `A_observed_only_assumption`, so their numbers match by construction.
The legacy v1 declared-lineage checker is not part of the journal comparison.

## Results (final split, journal-gen/1.1)

Decision accuracy, false allows and review burden with 95% cluster-bootstrap intervals. Full tables are in
`results/journal_evaluation_gen1.1/report.md`.

| approach | decision accuracy | false-allow (non-PASS cases allowed) | review burden (not auto-passed) | median latency per case |
|---|---|---|---|---|
| B1 immediate rule | 0.467 [0.200, 0.733] | 120/301 = 0.399 [0.143, 0.667] | 0.503 | 73 µs |
| B2 lineage only | 0.164 [0.000, 0.364] | 301/301 = 1.000 | 0.000 | 69 µs |
| B3 nearest root | 0.733 [0.533, 0.933] | 72/301 = 0.239 [0.000, 0.497] | 0.636 | 167 µs |
| B4 any-ancestor union | 0.867 [0.667, 1.000] | 48/301 = 0.159 [0.000, 0.394] | 0.703 | 187 µs |
| P4 proposed | 1.000 [1.000, 1.000] | 0/301 = 0.000 | 0.836 [0.636, 1.000] | 181 µs |

Interpretation, plainly:

- P4 has no false allows on this set. That is expected for a set written against its own rules.
- Its review burden is high (0.836). Many families are built without observed lineage, and WARN is the designed outcome for
  them. A reviewer would see most cases. This cost is real and is the price of refusing to PASS unobserved lineage.
- Among the ablations, removing runtime observation raises false allows to 0.239 (72/301), and removing policy-version
  replay drops revocation coverage to 0/24. Removing taint leaves false allows at 0 but lowers accuracy to 0.933.

Replay and integrity checks (final split): result-hash mismatch 360/360 detected; lineage change 336/336; operation change
360/360; policy change 288/288 (single-root cases only); clean control false alarms 0/360. These are checks against
unkeyed hashes. They show that stored content and recorded hashes disagree; they do not establish authenticity.

## Resource use

Measured: per-case latency (`time.perf_counter` around the approach's run, one process, one run) and Python allocation
peaks (`tracemalloc`, second pass, final split). Latency figures for the final split: B1 73 µs, B2 69 µs, B3 167 µs,
B4 187 µs, P4 181 µs (median). Single run on one machine; no repeat variance is estimated.

Not measured: process RSS, CPU time, disk use, and model load time for the advisory feature (which is not part of this evaluation).

## Advisory feature

The advisory model is not part of the held-out evaluation. Its behaviour on author-written phrases is described in
`docs/AI_FEATURE.md`. Those phrases are exploratory and are not an accuracy claim.

## Legacy 30-case evaluation

`python app.py evaluate` runs an older 30-case synthetic evaluation (outputs under `outputs/evaluation/`). It is
regression evidence only. On this run: decision accuracy 96.7% for DataGuard (full), 60.0% for rule-only, 30.0% for
lineage-only. It is not part of the held-out result and is not shipped in `results/`.

## Limitations and next research steps

- All cases are synthetic, written by the same author as the rules. Agreement on them says nothing about real datasets,
  real pipelines or real policies.
- The final split was inspected during development. It is not an independent test.
- Rate intervals come from 15 family clusters. Few clusters give wide, unstable intervals.
- Baselines B1 to B4 are simple, documented comparators. They are not the strongest alternatives in the literature.
- Not done: an independent case set written by someone else; real operations from a logged pipeline; practitioner
  judgments of purpose-matching errors; repeated timing runs; measurement of process memory and CPU time.
- This work is not ready for journal submission. A proper study would need an external dataset and an independent author.
