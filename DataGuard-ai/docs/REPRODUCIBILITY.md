# Reproducibility (V4)

## Environment used for verification

- OS: Linux (sandbox). Windows and macOS were not tested in V4.
- Python: 3.13.18.
- Installed from `requirements-tested.txt` and `requirements-browser.txt` (67 packages in the clean environment).
- Browser tests: Google Chrome for Testing 159 at `/usr/bin/google-chrome`, driven by Playwright 1.66.1.

## Steps to reproduce

1. Create a fresh virtual environment and install the pinned requirements (README, Quick start).
2. Run the full test suite: `python -m pytest -q`. Expect all tests to pass with no skips when Chrome is installed. A skip is reported; a skip is never counted as a pass.
3. Run the documented commands: `generate`, `run`, `demo`, `evaluate`, `journal-eval`, `scenario-manifest --split heldout` (regenerates the frozen manifest hash `128ca6d4…`), `scenario-eval --split development`, `advisor-eval`, `performance --repeats 3`.
4. Check the hashes listed in RELEASE_MANIFEST.md.

Random seeds are fixed: scenario generation (5501 development, 6602 held-out), bootstrap seeds 20261224 (scenarios) and 20261223 (advisor). Reruns of `advisor-eval` reproduced the saved results exactly.

## Frozen artefacts

- `results/evaluation/scenario_manifest_heldout.json`: 210 cases. File SHA-256 `128ca6d45eb433cf25e3e169f538f7cf6437af75141e7d299ceb84c952d80c8b`; split hash `54327ee12a4c75475732efe4d8d2ad0fb860f321bb7a0e85bb5d576c8d0c0f11`.
- `results/advisor_calibration/advisor_calibration.json`.
- `data/advisor_phrases/SHA256SUMS.txt`.

Running `scenario-eval --split heldout` checks the manifest against the frozen hash and refuses to run on mismatch.

## Clean-environment verification

The release ZIP was extracted into a new folder, a new virtual environment was created, the pinned requirements were installed, and the full test suite was run there. Results are in TESTING_REPORT.md.

## Not reproducible from this release

- Model weights are not included (`*.safetensors` is excluded). The advisor needs the `wordllama` package to be installed; without it, the advisor reports unavailability.
- Times vary with hardware. Published timings are from one sandbox machine.
