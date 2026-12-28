# Original advisory feature: WordLlama

This is the advisor of the previous version, kept for comparison (`--advisor`). The current AI layer is described in
[AI_LAYER.md](AI_LAYER.md), including a measured comparison with this model.

## What it does

`dataguard/ai/advisor.py` adds two kinds of advice to a run. Both are advisory only.

1. **Purpose mapping.** Maps an operation's free-text purpose to the closest policy use, allowed or forbidden, including
   the policy's alias phrases. It returns a suggestion, the similarity, the runner-up, and a status.
2. **Field matching.** Flags dataset column names that look close to a restricted policy field. Only column names are
   compared, never row values.

Rules that keep the engine in control:

- The advice is stored in `result["advisory"]`. It never changes `decision`, `classification` or `triggered_rule`.
  A test gives the advisor a wrong, optimistic mapping for a forbidden operation and checks that the decision stays FAIL.
- If the best match is below 0.50 similarity, or within 0.10 of the runner-up, the status is `abstain` and the reason says
  "please review".
- If the model cannot be loaded, the status is `unavailable`. The run continues without advice.
- Inputs must be lists of plain strings. Any other type raises `TypeError`, so row values cannot reach the model by accident.
- The thresholds (0.50 and 0.10 for purposes, 0.60 for fields) were chosen by the author on a handful of
  author-written phrases. They are not tuned on any independent data.

## The model

- **Name and version:** WordLlama `l2_supercat` from the PyPI package `wordllama` 0.4.0.post1 (pinned in `requirements-ai.txt`).
- **Type:** a pretrained static embedding model. It is not a generative language model. It was **not trained or fine-tuned
  in this project**, and no training data was created.
- **Source and licence of the code:** MIT, per the package metadata and `LICENSE` in the wheel.
- **Weights:** `weights/l2_supercat_256.safetensors`, 16,384,096 bytes, inside the wheel. The authors' results notes
  say these supercat models are trained from concatenated token embeddings of several Llama-family models. **The Llama
  licence terms may therefore apply to the weights. This has not been resolved here.** Anyone redistributing or
  commercially using the model should check the upstream terms first.
- **Weights in this repository:** none. The weights are not copied into the project; they come from the pip install.
- **Install:** `pip install -r requirements-ai.txt`. `tokenizers` is pinned to 0.22.2 because the 1.x line removed an API
  that wordllama 0.4.0.post1 uses.
- **First use and network:** the model loads from files inside the installed package with downloads disabled
  (`disable_download=True`). A small workaround copies the packaged tokenizer config into
  `~/.cache/dataguard_wordllama/tokenizers/`, because the package looks for it under a different folder name. Nothing is
  downloaded. The test `test_real_model_loads_and_suggests_offline` blocks socket creation and sets `HF_HUB_OFFLINE=1`,
  and passes in this environment.
- **What is not verified:** behaviour on other machines, other operating systems, and other Python versions.

## Measured behaviour (exploratory)

On the author's own phrases only, with the policies in the customer-support and penguins bundles. These are a sanity check,
not an accuracy estimate. Similarities are cosine values from the model.

| dataset | purpose phrase (author-written) | status | suggestion | similarity |
|---|---|---|---|---|
| customer support | show personalised ads to customers based on their history | suggested | advertising targeting (forbidden) | 0.56 |
| customer support | sell customer contact lists to partners | suggested | selling customer profiles (forbidden) | 0.70 |
| customer support | measure customer satisfaction scores | suggested | customer-satisfaction reporting (allowed) | 0.73 |
| customer support | analyse how fast support tickets get a first reply | abstain | none | 0.42 vs runner-up 0.32 |
| customer support | bake sourdough bread | abstain | none | 0.06 |
| penguins | study body mass of penguins by species | suggested | ecological research (allowed), with aliases | 0.67 |
| penguins | marketing targeting of shoppers | suggested | advertising targeting (forbidden) | 0.80 |
| penguins | bake sourdough bread | abstain | none | 0.01 |

Field matching found `phone_number` close to the restricted field `phone` (0.82), and did not flag `mail` for `email`.
Both results are examples. Some misses are real: the model does not reliably handle short abbreviations or paraphrases such as
"analyse how fast … first reply" (abstained). The advisor should be read as a prompt for review, not as a classifier.

## Tests

- Logic tests use a deterministic lookup embedder that returns fixed vectors. It is a test double, not a model.
  These tests check thresholds, the margin, abstention, failure handling, text-only inputs and the rule that advice never
  changes a decision.
- Real-model tests use `pytest.importorskip("wordllama")` and are skipped when the package is absent. Run with `-rs` to see skips.

## Recommendations for a later study (not done)

- Build an evaluation set of purpose phrases written by someone other than the author, with practitioner labels.
- Compare against a simple lexical baseline and against at least one other locally runnable embedding model.
- Resolve the Llama licence question before any redistribution.
