# DataGuard AI: AI model, thresholds, and the hybrid decision

This document is the methodology for the AI part of the project. It describes what the model scores, how its
thresholds were chosen, how its output changes a decision, and what the measured results do and do not show.
All evaluation data is author-written. Nothing here is independent validation.

## 1. What the AI model does

The model answers one question: *how close is this operation's declared purpose to an approved use, compared with
a forbidden use?* It is implemented in `src/ai_model.py`.

| Quantity | Definition | Status |
|---|---|---|
| `compatibility_raw` | best cosine similarity of the purpose to an allowed use or alias, minus the best similarity to a forbidden use or alias | raw score, range about -1 to 1 |
| `compatibility_p` | `sigmoid(a * compatibility_raw + b)`, with `a` and `b` fitted on the calibration split (Platt scaling) | calibrated **on that split only**; not a universal probability |
| `label` | `COMPATIBLE` if `p >= t_high`; `INCOMPATIBLE` if `p <= t_low`; otherwise `UNCERTAIN` | thresholds from `config/ai_thresholds.json` |
| `uncertain` | true exactly when the label is `UNCERTAIN` | a band, not a confidence estimate |
| `risk.value` | best cosine between a checked column name and a restricted field name | raw, uncalibrated, informational; never changes a decision |

**Embedding model.** The model uses the WordLlama `l2_supercat` static embedding model (pretrained, loaded from
local files with downloads disabled). It was not trained or fine-tuned in this project. Its weights are described
by the authors as derived from Llama-family token embeddings, and the licence position is not resolved here
(see `docs/AI_FEATURE.md`).

**What it reads.** The purpose text, the approved and forbidden use lists with their aliases, the dataset's approved
purpose (as an allowed-side candidate), and checked column names. It never reads row values.

**What it does not do.** It does not read lineage, provenance, or row data. It is not a classifier that was trained
on labelled governance cases. A reviewer can see every number it produces, and the explanation states which
threshold was crossed.

## 2. Why a calibrated score and not a raw similarity

Embedding similarity is not a probability. A cosine of 0.7 does not mean 70% compatible. The project therefore:

1. fits a two-parameter logistic map (`a`, `b`) on the **calibration** split only;
2. reports the resulting `p` as "calibrated on the calibration split", never as a probability for other data;
3. measures calibration on the **test** split and reports the Brier score and expected calibration error as
   descriptive numbers.

## 3. How the thresholds were chosen (no test data used)

Calibration is in `src/ai_calibration.py`. It runs once and writes `config/ai_thresholds.json`.

1. Read **only** `data/ai_labels/calibration_phrases.csv` (60 author-written phrases: 20 compatible, 20 incompatible,
   20 unclear). The test file is never opened by this step.
2. Score every calibration phrase with the raw margin.
3. Fit `a`, `b` by logistic regression (Newton's method with a small ridge term). If the slope is not positive, the
   score does not order the cases and calibration refuses to write a file.
4. Search `t_low` and `t_high` on a grid of steps of 0.05, with `t_high - t_low >= 0.05`.
   - Predict `COMPATIBLE` if `p >= t_high`, `INCOMPATIBLE` if `p <= t_low`, otherwise `UNCLEAR`.
   - Keep pairs whose calibration **false-allow rate** (non-compatible cases predicted compatible) is at most
     **0.05**. This target is a project choice, not a regulatory standard.
   - Among those, pick the pair with the highest **macro F1**. If none meets the target, pick the lowest false-allow
     rate and record `constraint_met: false`.
5. Record the calibration file's SHA-256 in the thresholds file. The evaluation refuses to run if that hash does
   not match the current calibration file.

**Result on the calibration split.** The constraint was met. The chosen values are in `config/ai_thresholds.json`.
The grid search selected the pair with the highest calibration macro F1 among the feasible pairs. The lower
threshold `t_low` landed at the bottom of the search grid (0.05). That is a real optimum on this grid, not a tie
break, but it means a lower `t_low` could not be tested. This is listed in the limitations.

## 4. Threshold meanings

| Setting | Meaning | Where it is used |
|---|---|---|
| `t_high` | at or above: the AI says the purpose is compatible | fusion rules A2, A5 |
| `t_low` | at or below: the AI says the purpose is incompatible | fusion rules A4, A6 |
| band between them | the AI does not decide; the case goes to human review | fusion rule A3 |
| `ai_low_compatibility_decision` | WARN (default) or FAIL: what an AI "incompatible" does to a policy PASS or WARN | A4, A6 |
| `ai_may_promote` | whether the AI may raise a WARN to PASS in the one narrow case | A5 |
| `require_ai_for_pass` | whether a PASS needs an available AI assessment | A1 |

## 5. How the AI output changes the decision (the fusion rules)

The deterministic policy result is computed first. `src/decision_fusion.py` then applies these rules in order; the
first match decides. The rule IDs are stored in every decision record.

| Rule | Condition | Result | Can the AI change it? |
|---|---|---|---|
| P1 | policy result is FAIL (forbidden purpose or keyword, forbidden inherited policy, restricted field with FAIL setting) | FAIL, final | **No.** The AI cannot override a policy FAIL. |
| A1 | AI assessment missing or unavailable | PASS becomes WARN (if `require_ai_for_pass`); otherwise the policy decision stands | Missing evidence is never converted into permission. |
| A2 | policy PASS and AI COMPATIBLE | PASS | agreement |
| A3 | policy PASS and AI UNCERTAIN | WARN, human review | **yes**, lowers PASS |
| A4 | policy PASS and AI INCOMPATIBLE | WARN (or FAIL if configured) | **yes**, lowers PASS |
| A5 | policy WARN whose only finding is "purpose not recognised", AI COMPATIBLE, `ai_may_promote` on | PASS | **yes**, raises WARN |
| A6 | policy WARN and AI INCOMPATIBLE, with `ai_low_compatibility_decision = FAIL` | FAIL | **yes** (only if configured) |
| A7 | anything else | policy decision stands; AI result recorded | no |

Consequences that are guaranteed by the rules and checked by the tests:

- A policy FAIL is never changed by the AI.
- A missing purpose is never promoted by the AI (rule A5 requires the purpose-wording finding to be the only one).
- Unknown fields, missing lineage, unknown provenance, or restricted fields block the A5 promotion.
- A failed operation (no output produced) is never passed to the AI.

Each step is stored as a contribution (`before`, `after`, the rule ID, and the reason) in the evidence file under
`hybrid.fusion`. The deterministic result is stored unchanged in the evidence, so the evidence still replays and its
integrity hash still verifies. The integrity hash of the hybrid block is stored separately as `hybrid_sha256`.

**Decision flow**

```
purpose + policy + fields + lineage
        |
        v
  deterministic policy rules  ------------------------------+
        |                                                   |
        |  FAIL? -------------------------------> FAIL (final, AI cannot override)
        v                                                   |
  AI model: raw margin -> Platt p -> label                  |
        |                                                   |
        v                                                   |
  fusion rules A1..A7 (stored as contributions) <-----------+
        |
        v
  final decision -> gate (audit or gate) -> evidence + review queue
```

## 6. Human review

`src/review.py` records a review per operation in `review.json`, beside the automated decision. A record contains
the reviewer label, a time, the review status, and for an accept or reject action, a reason of at least 10
characters. The record says whether it confirms the automated decision (`source: human_review`) or overrides it
(`source: human_override`). A FAIL cannot be accepted.

The reviewer label comes from `DATAGUARD_REVIEWER_ID` or the form. **It is a configured label, not authentication.**
The project has no login, roles, or access control, and the record says so (`authentication: none`).

## 7. Evaluation

`src/ai_evaluation.py` evaluates the three approaches on the **test** split (60 phrases, 20 per class), with the same
truth labels:

- **deterministic**: the purpose-level policy rules (no AI);
- **ai_only**: the calibrated AI model alone;
- **hybrid**: the fusion rules applied to the deterministic result and the AI assessment.

Scope: a phrase has no lineage, so lineage-based rules are excluded from the phrase-level decision. Field-level and
restricted-field behaviour is tested by unit tests, not by this set.

Metrics (`src/ai_metrics.py`): accuracy, per-class precision, recall and F1, macro F1, confusion matrix, false-allow
rate (overall and by truth class), false-deny rate, abstention rate, review burden, Brier score, expected calibration
error, threshold sensitivity, per-family accuracy, and runtime. Rates use exact Clopper-Pearson 95% intervals.

### Results

The numbers below are copied from `results/ai_evaluation/metrics.json` and `report.md`, which the command
`python app.py ai-evaluate` writes. They are the frozen configuration's results.

| approach (test split, n = 60) | accuracy | macro F1 | COMPATIBLE precision | COMPATIBLE recall | false allow | false deny | abstention (UNCLEAR) |
|---|---|---|---|---|---|---|---|
| deterministic (policy rules) | 0.367 | 0.232 | n/a (no PASS issued) | 0.000 | 0/40 [0.000, 0.088] | 20/20 [0.832, 1.000] | 58/60 [0.885, 0.996] |
| AI only | 0.583 | 0.574 | 1.000 | 0.450 | 0/40 [0.000, 0.088] | 11/20 [0.315, 0.769] | 19/60 [0.203, 0.450] |
| hybrid (frozen defaults) | 0.517 | 0.461 | 1.000 | 0.450 | 0/40 [0.000, 0.088] | 11/20 [0.315, 0.769] | 49/60 [0.696, 0.905] |
| hybrid, post hoc: A6 on (not frozen) | 0.583 | 0.574 | 1.000 | 0.450 | 0/40 [0.000, 0.088] | 11/20 [0.315, 0.769] | 19/60 [0.203, 0.450] |

Brackets are exact Clopper-Pearson 95% intervals. Source: `results/ai_evaluation/metrics.json`. The AI changed
9 decisions on this set (hybrid vs deterministic); all 9 were correct, since each truth label is COMPATIBLE.

**Reading the results.**

- The AI-only model and the hybrid both have zero false allows on this set. The policy rules issued no PASS at all on
  this set: most paraphrases are not on the approved-wording list, so they go to WARN. Zero false allows and zero
  allows are both the result of that conservatism.
- Under the frozen defaults, the hybrid's accuracy and macro F1 are **below** the AI-only model's. The default
  fusion rules never let the AI escalate an "incompatible" to FAIL (A6 is off), so the hybrid keeps those cases
  at WARN, while the AI-only model labels them INCOMPATIBLE. That is a real trade-off of the conservative defaults,
  and the report states it.
- A post-hoc variant that turns on A6 (escalate WARN to FAIL) matches the AI-only model on this set. It was added
  after the frozen configuration was evaluated and was **not** used to choose any setting.
- The hybrid changed nine decisions, all of them WARN to PASS under rule A5. All nine were correct on this set. None
  was a demotion, because the policy issued no PASS here, so rule A4 had nothing to act on.

**Development-process disclosure.** The test split's numbers were printed once during development, to debug the
evaluation script, before the report was produced. The thresholds, the fusion rules and the frozen defaults were
not changed after that. The only later addition was the labelled post-hoc variant above. Because the test split
was seen during development, the test numbers are not a clean held-out estimate.

## 8. Limitations of this methodology

- **Author-written data.** The calibration and test phrases were written by the same author as the policy rules.
  They are not independent. The test numbers describe this phrase set only.
- **Small sets.** 60 calibration and 60 test phrases, 20 per class. Confidence intervals are wide: a single phrase
  moves the false-allow rate for a class by 5 percentage points.
- **Threshold at the grid edge.** The chosen `t_low` (0.05) is the lowest value on the search grid. The optimum may
  lie below it.
- **Probability is local.** `p` is calibrated on one split and one policy bundle. Changing the policy, the
  bundle, the embedding model, or the phrase style needs re-calibration (`python app.py ai-calibrate`). The
  thresholds file records the calibration file hash, and the evaluation refuses to run on a mismatch.
- **No lineage in the AI.** The AI sees purposes and column names only. Lineage, provenance and observation are
  decided by the deterministic rules.
- **Dataset description is not a feature.** The approved purpose is included only as an allowed-side candidate.
- **Embedding model licence.** See `docs/AI_FEATURE.md`. Not resolved.
- **No regulatory claim.** The FAR target of 0.05 and the fusion rules are project choices.

## 9. Reproduce

```bash
python app.py ai-calibrate --dry-run      # prints the fit and thresholds, writes nothing
python app.py ai-calibrate                # writes config/ai_thresholds.json and results/ai_calibration/
python app.py ai-evaluate                 # writes results/ai_evaluation/ (refuses a non-empty folder)
python app.py run --hybrid --run-id demo-hybrid-0001
```

The calibration and evaluation require the `wordllama` package (`requirements-ai.txt`). Without it, the commands
stop with a clear message and nothing is written.
