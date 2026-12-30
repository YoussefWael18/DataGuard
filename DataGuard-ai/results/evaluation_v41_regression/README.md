# Regression rerun of the frozen 210-case scenario set (V4.1)

- Command: `python -m src.scenario_eval --split heldout --frozen results/evaluation/scenario_manifest_heldout.json --out results/evaluation_v41_regression`
- The manifest is checked against the frozen hash before any case runs.
- Result: zero differences in decision metrics against `results/evaluation/heldout_results.json` (timings excluded).
- Status: REGRESSION RERUN. These cases have been viewed and used by the project. They are not independent evidence and are not a held-out result.
