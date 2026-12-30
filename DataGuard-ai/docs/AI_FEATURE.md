# AI feature: embedding model, advisory suggestions and the hybrid decision

This file covers the embedding model's source and licence, and the earlier advisory feature. The current AI
decision (hybrid, calibrated thresholds, fusion rules, evaluation) is in [AI_MODEL_AND_THRESHOLDS.md](AI_MODEL_AND_THRESHOLDS.md).
The advisory suggestions still work and still never change a decision. The licence question below is unchanged.

## What it does

The advisor suggests which declared purpose a free-text operation purpose is closest to, and flags operations for review. It adds suggestions to a run. **It never changes a decision.** Decisions come from the deterministic pipeline (purpose taint, observed and declared lineage, and detector rules listed in RULES.md). A browser test and a unit test check that the advisor setting leaves decisions unchanged.

The advisor is optional. It is off by default and is enabled with `--advisor` or the dashboard checkbox. If the model is unavailable, the run continues and the page states that the advisory model was not used.

## Model

- Method: WordLlama `l2_supercat` (package `wordllama==0.4.0.post1`, MIT licence per the package's LICENSE file).
- Weight file `l2_supercat_256.safetensors`: 16,384,096 bytes, SHA-256 `64b47a2dc493cb8e85944076601189739852d7b64e0e1eedcb1937a251cd9fd5`.
- Tokenizer configuration: 1,842,796 bytes, SHA-256 `93248f2a9ec36c7b35f700a033d5f36228aae48db61aee31007fa49062cdeb68`.
- The code also has a fallback tokenizer reference `meta-llama/Llama-2-70b-hf` (see `config/models.py`).
- Dependency pinned: `tokenizers==0.22.2` (newer 1.x breaks this wordllama version).

The code records a provenance block (`model_provenance()`): package version, file hashes, dependency versions and the calibrated thresholds. Each advisory result carries `risk_explanation_template` = `template_v1`; the risk text is a fixed template, not generated text.

## Calibration protocol

- Purpose matching has two thresholds: `PURPOSE_THRESHOLD = 0.35` and `PURPOSE_MARGIN = 0.20`. They were chosen **on the development phrase set only** (36 phrases, `data/advisor_phrases/phrases_dev.csv`). The objective was fewest critical forbidden-to-allowed errors, then accuracy, with ties going to the higher threshold.
- The held-out set (30 phrases, `phrases_test.csv`) was evaluated **once**, after thresholds were frozen. Its results were viewed once. This is disclosed in the protocol log.
- Method comparison uses paired bootstrap with 2,000 resamples, seed 20261223.
- Calibration output: `results/advisor_calibration/advisor_calibration.json`. Re-running `advisor-eval` reproduced the saved results exactly.
- **Field-level threshold `FIELD_THRESHOLD = 0.60` was set manually and is not calibrated or validated.** Do not rely on it.

### Held-out results (30 author-written phrases)

| Method | Accuracy |
|---|---|
| Exact string match | 0.200 |
| Token overlap (Jaccard) | 0.267 |
| WordLlama | 0.467 |

Paired differences (proposed minus baseline): token minus exact +0.067 (95% CI 0.000 to 0.167); WordLlama minus token +0.200 (CI 0.067 to 0.367); WordLlama minus exact +0.267 (CI 0.133 to 0.433).

Safety-relevant counts: critical errors (a forbidden use labelled as allowed) were **0** on development and **0** on the held-out set. False suggestions on no-use phrases were **0** on the held-out set. WordLlama recalled 0.333 of true uses and abstained on about 70% of phrases; the abstention is deliberate and sends those cases to review.

**Caveat:** the phrases were written by the same author who wrote the rules. They are not independent, and 30 phrases gives wide intervals. These numbers describe this phrase set only.

Because the advisor never changes decisions, its decision-level value is zero by design. Its only claimed value is better suggestions for review on this phrase set.

## Behaviour change from V3

Calibrated thresholds changed the V3 phrase "show personalised ads…": the advisor now abstains and recommends review, where V3 suggested a mapping. This is conservative and is noted in the CHANGELOG.

## Licence status: UNRESOLVED

- The `wordllama` wheel's LICENSE file is MIT (copyright Lee Miller, 2024).
- The Hugging Face repository `dleemiller/word-llama-l2-supercat` is listed as MIT in a search result. The model card itself could not be fetched from the sandbox, because its host is not on the network allowlist. This was not worked around.
- The model card describes `l2_supercat` as using the Llama 2 vocabulary. A secondary summary says it was built from codebooks of Llama 2 70B and Phi-3 medium. **Whether the Llama 2 Community License applies to derived weights is unresolved.** If it does, its terms (including its acceptable-use policy and attribution conditions) would apply to the weights.

Consequences in this release:

- The weights are **not included**. They are installed by pip from the package.
- Redistribution of the weights is **not cleared**, and this release does not claim it is.
- A user who redistributes the weights, or uses the model in a product, should resolve the licence question first and seek their own legal advice. This document is not legal advice.

## Dependencies on installation

`requirements-ai.txt` lists the advisor dependencies. `requirements-tested.txt` includes them for the verified environment. Without the package, `--advisor` reports that the model is unavailable and the run proceeds without suggestions.
