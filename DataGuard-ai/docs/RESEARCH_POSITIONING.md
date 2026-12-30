# Research positioning

## What DataGuard V4 is

A research prototype that checks planned data operations against declared purposes and a policy, and records evidence for each decision. It is an engineering artefact with a documented evaluation protocol. It is meant to be inspected, reproduced and criticised.

## What it claims

- The pipeline's decisions match the author's specification on the 210-case held-out scenario split and the development split (see EVALUATION.md). This is a consistency result.
- The advisor, on 30 same-author phrases, recommended matches more accurately than exact or token-overlap matching, with no critical forbidden-to-allowed errors. It never changes decisions.
- The dashboard runs locally, makes no network requests and uploads nothing, and passes 18 tests, 11 of them in real Chrome (see TESTING_REPORT.md) plus the non-browser suite.

## What it does not claim

- It does **not** claim novelty. A literature review has not been done for V4, so no statement about prior work is made. Readers should locate related work on purpose-based access control, data-use policy checking and lineage tracking themselves before comparing.
- It does **not** claim independent validation, generalisation to real data, legal compliance, or suitability for any regulatory purpose.
- It does **not** claim journal readiness.
- It does **not** claim that the advisory model is licensed for redistribution (see AI_FEATURE.md).

## How to cite or reuse

Cite the software version and the release manifest checksum. Describe the evaluation as same-author and synthetic. Report the held-out results together with the caveats in EVALUATION.md, not separately.
