# Note added in V4.1 (the JSON in this folder is unchanged)

`advisor_calibration.json` in this folder is the historical V4 artifact and is kept as recorded.

Its `methods` block (the parameters used for scoring) records the frozen WordLlama thresholds 0.35 and margin 0.2, matching the code. Its `model.thresholds` block records purpose_threshold 0.5 and purpose_margin 0.1, which is stale metadata that does not match the code.

Regenerating the protocol in V4.1 (`python app.py advisor-eval`, written to `results/advisor_calibration_v41/`) reproduced every score and comparison in this file exactly. The only difference is that the regenerated `model.thresholds` block records 0.35 and 0.2.
