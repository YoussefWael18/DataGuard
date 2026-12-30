# Hybrid decision flow

This is the path one operation takes from its declaration to its final decision. The code is in
`src/purpose_taint.py` (policy rules), `src/ai_model.py` (AI score), `src/decision_fusion.py` (fusion) and
`src/pipeline.py` (ordering, gate and evidence). The methodology is in [AI_MODEL_AND_THRESHOLDS.md](AI_MODEL_AND_THRESHOLDS.md).

## Diagram

```
 operation: purpose, fields, target, output asset
 dataset: manifest (approved and forbidden uses), policy (aliases, restricted fields)
 runtime: lineage graph, provenance, observed boundaries
                     |
                     v
 +-----------------------------------------------+
 | 1. Deterministic policy rules                 |   src/purpose_taint.py
 |    R0 dataset mismatch, R1 forbidden purpose, |
 |    R1B keyword, R2 allowed, R3 unrecognised,  |
 |    R4 restricted field, R5/R6/R7 ... lineage  |
 +-----------------------------------------------+
                     |  policy decision (PASS / WARN / FAIL)
                     v
        policy FAIL? ------- yes ------> FINAL = FAIL          (rule P1, the AI is not consulted)
                     | no
                     v
 +-----------------------------------------------+
 | 2. AI compatibility model                     |   src/ai_model.py
 |    raw = sim(allowed) - sim(forbidden)        |
 |    p   = sigmoid(a * raw + b)  (calibrated)   |
 |    label: COMPATIBLE / UNCERTAIN / INCOMPAT.  |
 +-----------------------------------------------+
                     |
                     v
 +-----------------------------------------------+
 | 3. Fusion rules A1 to A7                      |   src/decision_fusion.py
 |    stored as contributions (rule, before,     |
 |    after, reason)                             |
 +-----------------------------------------------+
                     |  final decision
                     v
 gate (audit: write all outputs; gate: a FAIL does not write its output)
                     |
                     v
 evidence file: deterministic result (replayable) + hybrid block
                     |
                     v
 review queue: every non-PASS decision needs a human review (review.json)
```

## Fusion rules in one table

| Rule | When it applies | Result |
|---|---|---|
| P1 | policy FAIL | FAIL. Final. The AI is not consulted. |
| A1 | AI missing or unavailable | a PASS becomes WARN (default). A WARN or FAIL stays. |
| A2 | policy PASS, AI COMPATIBLE | PASS |
| A3 | policy PASS, AI UNCERTAIN | WARN |
| A4 | policy PASS, AI INCOMPATIBLE | WARN (or FAIL if `ai_low_compatibility_decision = FAIL`) |
| A5 | policy WARN, the only finding is "purpose not recognised", AI COMPATIBLE | PASS (if `ai_may_promote`) |
| A6 | policy WARN, AI INCOMPATIBLE, `ai_low_compatibility_decision = FAIL` | FAIL |
| A7 | otherwise | the policy decision stands; the AI result is recorded |

## Guarantees the tests check

- A policy FAIL is never changed (`test_policy_fail_is_final_even_when_ai_is_compatible`, and the browser test
  that runs the same input with the hybrid on and off).
- The AI never turns a missing purpose into a PASS (`test_missing_purpose_is_never_promoted`).
- Unknown fields, missing lineage, unknown provenance and restricted fields block the A5 promotion
  (`test_ai_promotes_unrecognised_wording_only_when_nothing_else_applies`).
- A failed operation is not sent to the AI (`test_ai_not_applicable_or_failed_operation_keeps_policy_decision`).
- The fusion is pure, so the same inputs give the same contributions (`test_fusion_is_reproducible_and_stores_contributions`).
- The evidence still replays and its integrity check passes with the hybrid block present
  (`test_hybrid_evidence_still_replays_with_integrity`).
