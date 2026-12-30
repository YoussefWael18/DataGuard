# DataGuard AI

DataGuard AI is a research prototype that checks whether planned data operations match a declared purpose and a policy. It reads a dataset, runs the operations defined for it, records what each operation did, and reports a decision per operation: `PASS`, `WARN` or `FAIL`.

The decision is **hybrid**. A deterministic policy engine runs first. A calibrated AI compatibility model then scores how close each declared purpose is to an approved use, and fixed, documented fusion rules combine the two. The AI can lower a PASS or, in one narrow case, raise a WARN to PASS. **It can never override a policy FAIL.** Every step is stored, so a reviewer can see which source changed a decision and why.

It is **not a legal compliance tool**. Human review is required for every `WARN` and `FAIL`.

Status: a research prototype. Its AI thresholds and its evaluation use author-written phrase sets. It has not been independently evaluated, peer reviewed or certified. Read [LIMITATIONS_AND_FUTURE_WORK.md](docs/LIMITATIONS_AND_FUTURE_WORK.md) and [AI_MODEL_AND_THRESHOLDS.md](docs/AI_MODEL_AND_THRESHOLDS.md) before relying on any result.

## What is new in this release

- **Hybrid decision.** The policy engine and the AI model are combined by fusion rules P1 and A1 to A7. The rules, the contributions and the AI's score are stored in each evidence file (`docs/AI_MODEL_AND_THRESHOLDS.md`).
- **Calibration without test data.** `python app.py ai-calibrate` fits the AI score on the calibration split only and writes `config/ai_thresholds.json`. The evaluation refuses to run if that file was fitted on different data.
- **AI evaluation.** `python app.py ai-evaluate` compares the deterministic policy, the AI alone and the hybrid on the test split, with confusion matrices, false-allow and false-deny rates, abstention, calibration and threshold sensitivity.
- **Human review with a reason.** Accept and reject actions need a reason of at least 10 characters, and they are recorded as human overrides. Reviewer identity is a configured label, not authentication.
- **Redesigned dashboard.** Nine pages: Guided Story (a run told stop by stop, in plain words, with animation), Overview, Data Workbench, Policy Studio, AI Decision Center, Lineage Explorer, Evidence & Audit, Evaluation Lab, Settings & Model. All numbers come from run folders and result files. The story and the main panels are React with Tailwind CSS inside Streamlit, in black, blue and green. The Lineage Explorer is an interactive graph (pan, zoom, select a node, highlight its path).

## Quick start

Requires Python 3.13 (the version used for all verified runs). Verified on Linux only. Windows and macOS instructions are included but were not run for this release.

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-tested.txt
pip install -r requirements-ai.txt       # optional: the AI model (WordLlama, pinned)
pip install -r requirements-browser.txt  # optional: browser tests only
```

Generate the sample data and run the demo:

```bash
python app.py generate
python app.py demo
python app.py run --bundle customer_support --run-id my-first-run            # policy rules only
python app.py run --bundle customer_support --run-id my-hybrid-run --hybrid  # policy + AI
```

The `--hybrid` option needs the calibrated thresholds file, which is shipped in `config/ai_thresholds.json`. To re-create it, run `python app.py ai-calibrate`.

Start the dashboard from the project folder, so the bundled `.streamlit/config.toml` is used:

```bash
python -m streamlit run dashboard/streamlit_app.py
```

A React pipeline strip sits at the top of every page. It shows the six main steps (Input, Check, Run, Decide, Lineage, Evidence) with their state, and clicking a step opens its page. The strip is built and shipped in `dashboard/pipeline_component/dist`, so Node is not needed to run the dashboard. To change the strip, edit `dashboard/pipeline_component/src` and rebuild:

```bash
cd dashboard/pipeline_component
npm install
npm run build
```

Run the tests:

```bash
python -m pytest -q
```

Browser tests run only when a local Chrome or Chromium is installed. Without one they are reported as skipped, and a skipped test is never counted as a pass.

## Reviewer identity

Set the reviewer label used in the review records:

```bash
export DATAGUARD_REVIEWER_ID="analyst.one"     # Windows: set DATAGUARD_REVIEWER_ID=analyst.one
```

Without it, reviews are recorded as `unconfigured-reviewer`. The label is not authenticated. The project has no login, roles or access control.

## Input formats

| Format | Extensions | Notes |
|---|---|---|
| CSV | `.csv` | UTF-8. Declared text columns keep leading zeros. |
| JSON | `.json` | A list of records. |
| Parquet | `.parquet`, `.pq` | Requires `pyarrow`. |

Limits: 50 MB per file by default; the server limit is set in `.streamlit/config.toml`. Empty files, files with empty or duplicate column names, and malformed content are rejected with a message. Full details: [DATASET_FORMATS.md](docs/DATASET_FORMATS.md).

## Command-line reference

| Command | Purpose |
|---|---|
| `generate` | Write the synthetic sample datasets. |
| `run --bundle NAME --run-id ID [--input FILE] [--schema FILE] [--hybrid] [--advisor] [--keep-rows]` | Run one analysis and write a run folder. `--hybrid` adds the calibrated AI decision. Refuses an existing run ID. |
| `ai-calibrate [--dry-run]` | Fit the AI score and choose the thresholds on the calibration split only. Writes `config/ai_thresholds.json` unless `--dry-run`. |
| `ai-evaluate [--out DIR]` | Evaluate the deterministic, AI-only and hybrid decisions on the test split. Writes to a new folder (default `results/ai_evaluation`); refuses a non-empty folder. |
| `pipeline` | Run the pipeline on the bundled samples. |
| `demo` | Short end-to-end demonstration. |
| `evaluate` | Replay stored evidence and check it. |
| `journal-eval` | Regression evaluation on the same-author legacy set (see EVALUATION.md). |
| `scenario-manifest --split development\|heldout` | Write a scenario manifest. |
| `scenario-eval --split development\|heldout [--frozen]` | Run a scenario split once and write metrics. |
| `advisor-eval [--out DIR]` | Calibrate advisor thresholds on the development phrases and evaluate the held-out phrases once. Refuses a non-empty folder. |
| `performance [--repeats N]` | Timing and memory measurements. |

Exit codes: `0` success, `2` refused or invalid input (the message begins with `Not run:`).

## Documentation map

- [AI_MODEL_AND_THRESHOLDS.md](docs/AI_MODEL_AND_THRESHOLDS.md): the AI model, calibration, the fusion rules, human review, evaluation results and their limits.
- [HYBRID_DECISION_FLOW.md](docs/HYBRID_DECISION_FLOW.md): the decision flow, with the rules as a table and a diagram.
- [ARCHITECTURE.md](docs/ARCHITECTURE.md): modules and data flow.
- [UI_GUIDE.md](docs/UI_GUIDE.md): the nine dashboard pages and what each one shows.
- [COMPARISON_V4_TO_AI_SUPPORTED.md](docs/COMPARISON_V4_TO_AI_SUPPORTED.md): what changed from the V4 baseline.
- [RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md): what is measured and how.
- [EVALUATION.md](docs/EVALUATION.md): results, kept separate by evaluation type.
- [AI_FEATURE.md](docs/AI_FEATURE.md): the embedding model's source, its licence status, and the earlier advisory feature.
- [SECURITY_AND_PRIVACY.md](docs/SECURITY_AND_PRIVACY.md): threat model, privacy controls and integrity limits.
- [REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md): how to reproduce the install, tests and results.
- [TESTING_REPORT.md](docs/TESTING_REPORT.md): test and static-analysis results.
- [LIMITATIONS_AND_FUTURE_WORK.md](docs/LIMITATIONS_AND_FUTURE_WORK.md): known limits and open issues.
- [RESEARCH_POSITIONING.md](docs/RESEARCH_POSITIONING.md): what the project does and does not claim.
- [DATASET_FORMATS.md](docs/DATASET_FORMATS.md) and [CONFIGURATION.md](docs/CONFIGURATION.md): inputs and settings.
- [CHANGELOG.md](CHANGELOG.md): the change history, including earlier versions.
- [RULES.md](docs/RULES.md): rule inventory from source, with severities.
- [RELEASE_MANIFEST.md](RELEASE_MANIFEST.md): files and checksums of this release.

## Licence and redistribution

The project code is provided as-is for research. The embedding model is installed by pip from the `wordllama` package, and the model files are read from that installation. Whether the model's weights may be redistributed is **unresolved** (see [AI_FEATURE.md](docs/AI_FEATURE.md)). Nothing in this release claims that redistribution of model weights or any dataset is cleared.
