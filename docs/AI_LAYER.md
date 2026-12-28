# The AI layer

## Its role in one paragraph

The rules decide. They are exact and repeatable, and they only understand the policy's own words. The AI reads what the
rules cannot: a purpose written in other words, and an operation whose outputs do not fit its purpose. It may ask a person to
look. It can never approve anything, never soften a decision, and never block an output.

| | Rules | AI review |
|---|---|---|
| Reads | Policy terms, lineage, columns | Meaning of the purpose text and of names |
| Answers | PASS, WARN, FAIL | A concern, a suggestion, or "I don't know" |
| Can approve | Yes | **No** |
| Can turn PASS into WARN | – | Only in `guarded` mode |
| Can cause FAIL or withhold an output | Yes | **No** |
| In the replayable evidence hash | Yes | No. The review is stored beside it |

```
final decision = max(rule decision, AI concern ? WARN : PASS)        PASS < WARN < FAIL
```

This is the only place where AI and rules meet: `dataguard/ai/fusion.py`, about 30 lines.

## What it does

| Task | Question | Model | Output |
|---|---|---|---|
| 1. Purpose | Which policy use does this phrase mean? | MiniLM similarity + NLI entailment | Matched use with a confidence, or abstain |
| 2. Behaviour | Do the output, columns and consumers look like a forbidden use? | MiniLM | consistent, mismatch, or unreadable |
| 3. Columns | Which columns look personal but are not declared? | MiniLM | A note for the manifest owner. Never affects a decision |

Findings: `AI1_FORBIDDEN_MEANING`, `AI2_BEHAVIOUR_MISMATCH` and `AI4_UNREADABLE_METADATA` can escalate in guarded mode.
`AI3_UNDECLARED_PERSONAL_COLUMN` cannot. Suggestions: `S1_ADD_ALIAS` (add this wording to the policy) and `S2_LIKELY_PURPOSE`.
A suggestion takes effect only when a person edits the policy. The policy lab shows beforehand what that would change.

## Modes

| Mode | Effect |
|---|---|
| `off` | No model is loaded |
| `advisory` | The review is shown beside the decision. Nothing changes |
| `guarded` | A concern turns PASS into WARN |

If a model is missing, changed or fails, the status is `unavailable` and the rule decision stands. This means guarded mode
does **not** fail closed: without the models it behaves like the rules alone, and says so.

## Example

`python app.py run --bundle support_ai_demo --ai guarded --run-id ai-demo`

| Operation | Declared purpose | Rules | With AI | Why |
|---|---|---|---|---|
| satisfaction_report | customer-satisfaction reporting | PASS | PASS | Both agree |
| happiness_summary | summarise how happy customers are after contacting us | WARN | WARN | The AI suggests an alias. It cannot approve |
| campaign_audience | support analytics | PASS | **WARN** | The output is an advertising audience |
| partner_feed | package user details for third party purchase | WARN | WARN | The AI reads it as selling profiles |
| ad_model | targeted advertising | FAIL | FAIL | The AI cannot change a FAIL |

These five operations were written to show the behaviour. They are not a measurement.

## Models

| Model | Licence | Size on disk | Source |
|---|---|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` | Apache-2.0 | about 87 MB | Hugging Face, pinned revision |
| `cross-encoder/nli-MiniLM2-L6-H768` | Apache-2.0 | about 315 MB | Hugging Face, pinned revision |

- Pretrained. Nothing was trained or fine-tuned here. Only a three-weight logistic confidence and three thresholds were
  fitted, on the development domains (`dataguard/ai/calibration.json`).
- `python app.py models pull` downloads them once into `models/`. It is the only command that uses the network.
- Every file is checked against a pinned SHA-256 each time it is loaded. A changed file is refused.
- They are encoders, not chat models: they return numbers, so there is no prompt to inject and no text to invent.
- Input is text only: purpose, policy names, asset names, column names. Anything else raises `TypeError`.
- The models are mainly English. A purpose in Arabic, for example, should be expected to abstain; this was not measured.

## Measured behaviour

Full report: `results/ai_evaluation/report.md`. Repeat with `python app.py ai-eval` (about 25 seconds).

- Purpose: right use first in 85/96. Answers 63/120 and is right in 60. Three forbidden phrases were read as allowed.
- Those three are why the AI may not approve: the rules still return WARN for wording they do not know.
- Behaviour: AUC 1.00 with readable names, 0.80 with output names hidden, 0.57 with everything hidden.
- Columns: 19/20 found, 7/20 ordinary names wrongly flagged.
- One review takes about 90 ms in the benchmark (4 CPU threads). The time grows with the number of wordings in the policy: with the 38 wordings of
  `support_ai_demo` it was about 290 ms.

The original WordLlama advisor is still available with `--advisor`; see [AI_FEATURE.md](AI_FEATURE.md).
Limits and threats to validity are in [RESEARCH.md](RESEARCH.md), section 7.
