# Limitations and future work (DataGuard AI)

## Limitations added in this release (read first)

1. **Author-written AI data.** The calibration and test phrase sets were written by the same author as the policy rules. The AI's numbers describe these phrase sets only.
2. **The test split was seen once during development.** Its numbers were printed while debugging the evaluation script, before the frozen configuration was reported. Nothing was tuned afterwards, but the test numbers are not a clean held-out estimate.
3. **The hybrid scores below the AI alone under the frozen defaults.** With A6 off, the hybrid keeps AI "incompatible" cases at WARN. A post-hoc variant with A6 on matches the AI alone; it is labelled and was not used to choose anything.
4. **The chosen low threshold is at the bottom of the search grid** (0.05). The optimum may be below it.
5. **Platt probabilities saturate.** The slope is about 27.6, so `p` sits at about 0 or 1 for raw scores outside the calibration range. The dashboard shows the value, but it is not a calibrated probability across the full range.
6. **Small sets.** 60 calibration and 60 test phrases. Intervals are wide.
7. **Phrase-level evaluation only.** Lineage, provenance, restricted fields and observation are not part of the AI metric. They are covered by unit tests.
8. **The AI reads purposes and column names only.** It does not read the dataset's rows, lineage or observations.
9. **Reviewer identity is a label.** No login, roles, or access control. The review record says `authentication: none`.
10. **No light theme.** No policy saving. The Data Workbench preview shows the first 10 rows with restricted and sensitive columns masked by default.
11. **Calibration must be repeated** when the policy bundle, the phrasing style, or the embedding model changes.
12. **Embedding model licence is unresolved** (see AI_FEATURE.md). Weights are installed by pip, not redistributed by this project.

## Limitations carried from earlier releases

### Evaluation

1. **No independent evaluation data.** All scenario, rule and phrase data were written by the same author. Results measure consistency with that author's specification.
2. **Held-out sets are small.** The advisor held-out set has 30 phrases; intervals are wide (for example, WordLlama minus token overlap: 0.067 to 0.367).
3. **Held-out viewed once, with one deviation.** A held-out run aborted before any metrics were produced (missing work folder); the cause was fixed and the attempt is logged. A later change to the input read path was made after the held-out run and was not re-run; it is disclosed in `SCENARIO_PROTOCOL.md`.
4. **The review-burden figure is by design.** It reflects the base rate chosen for the scenario split, not real data.
5. **The field-level advisor threshold (0.60) is not calibrated or validated.**

### Advisor and licensing

6. **Llama-family licence question unresolved** for the WordLlama `l2_supercat` weights (see AI_FEATURE.md). Weights are not included; redistribution is not cleared.
7. **Advisor value is limited.** It abstains on about 70% of held-out phrases, and it never changes decisions.

### Security and privacy

8. **Hashes are unkeyed.** They detect accidental change, not deliberate forgery. No keyed signing, signed manifests or trusted timestamps are implemented.
9. **No access control.** The gate mode is a simulated output filter, not an access control.
10. **POSIX permissions are not tested on Windows** (the permission test is skipped there).
11. **`pip-audit` was not run.** The dependency vulnerability status is unknown.
12. **Three bandit B105 false positives** are documented, not suppressed.

### Dashboard and testing

13. **Dashboard coverage is partial.** Browser tests cover the start page, privacy text, demo run, keep-rows choice, run ID validation, uploader rejections, JSON upload, oversized upload, delete, operations YAML upload, the operations page, lineage, evidence and review saving, and the advisor option. Not covered: the evaluation page in the browser, and exports beyond the save action.
14. **Browser testing is limited to Google Chrome 159 on Linux.** No other browser, mobile, or accessibility audit (no axe run).
15. **Schemas are not exposed in the dashboard;** they are a CLI option.
16. **Dashboard uploads are held in memory** by Streamlit before the app checks size; the server limit is the effective bound.
17. **Windows and macOS were not tested in this release.** The sandbox environment was Linux. Install instructions for Windows are provided but were not run.

### Functionality

18. **Rules and scenario families cover only what the author specified.** Real data may contain cases outside them.
19. **Only three input formats:** CSV, JSON and Parquet. No database, Excel or streaming input.
20. **The lineage graph depends on the declared operations** and, for observed edges, on instrumented boundaries. Unrecorded operations are not seen.

## Future work (not started in V4)

- An independent evaluation with data from outside the author's control, with a pre-registered protocol.
- Resolve the Llama-family licence question for the advisory weights, or replace the model.
- Keyed signing or signed manifests if integrity against deliberate change is needed, with a key-management design.
- Run `pip-audit` and a full dependency review in a dated report.
- Accessibility audit of the dashboard; test in Firefox and Safari; Windows and macOS clean-install runs.
- Expose the schema option in the dashboard; support more input formats.
- Expand scenario families through review by people outside the project.

### Bundled sample data

21. **Penguins sample.** `data/penguins/penguins.csv` is copied from the `palmerpenguins` package, whose metadata states CC0. The upstream Environmental Data Initiative record's licence was not separately checked (see `data/penguins/PROVENANCE.md`). The customer-support sample is synthetic, generated by `src/data_generator.py`, and contains no real personal data.
