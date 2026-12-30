# Research methodology (V4)

## Question

Given a dataset, a declared purpose for each operation, and a policy, does each operation's observed and declared data use match what the policy allows? The pipeline returns PASS, WARN or FAIL per operation, with evidence.

## Method

1. **Declared inputs.** Each operation declares its purpose, the fields it uses, its target (if any), and its downstream assets.
2. **Observed inputs.** Where an operation runs through an instrumented boundary, the runtime recorder captures the data it touched. Otherwise the edge is marked declared-only.
3. **Taint propagation.** Purpose labels propagate along observed or declared lineage.
4. **Detector rules.** The full inventory, with severities and conditions, is in RULES.md. The propagated detector checks forbidden purposes before allowed ones, covers restricted fields in fields and in the target, and never lets an input with no lineage record support PASS. The decision is the most severe finding.
5. **Evidence replay.** Stored evidence can be replayed and checked for consistency; changed labels are reported.

## Evaluation design

Evaluation is split by purpose, and each split is kept separate:

- **Historical:** earlier generations, read-only.
- **Development:** tuning and debugging. Thresholds are chosen here only.
- **Regression:** a fixed legacy set to detect changes; same author.
- **Held-out:** scenario split generated from a frozen manifest, run once. Its manifest hash is recorded before the run (see SCENARIO_PROTOCOL.md).
- **Independent:** not obtained.

Baselines: a rule-only check (fixed keywords and sensitive fields) and a lineage-only check. The comparison is paired, and intervals come from a cluster bootstrap by scenario family (9,999 resamples, seed 20261224). Advisor comparisons use a paired bootstrap (2,000 resamples, seed 20261223).

## Measures

False allow count and rate (non-PASS cases allowed), flag precision, recall and F1, false deny count, review burden, WARN rate, three-class accuracy, and a confusion matrix. Timing: one discarded warm-up, then repeated runs reported as median, mean, standard deviation, IQR, minimum and maximum. Memory is measured in a separate pass with tracemalloc.

## Known weaknesses of this design

- The author wrote the rules, the scenarios and the phrases. Agreement is expected and does not validate the rules.
- Scenario families are chosen by the author. Cases outside them are not tested.
- Review burden depends on the base rate chosen for the split.
- The held-out set was used once per protocol; one run aborted for a fixable reason, and one post-run code change is disclosed.
