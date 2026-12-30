# Configuration reference (V4)

## Streamlit: `.streamlit/config.toml`

| Setting | Value | Why |
|---|---|---|
| `server.maxUploadSize` | 50 | Upload limit in MB. The effective bound; the app's own check uses the same 50 MB. |
| `server.headless` | false | Leave false. With `headless = true`, Streamlit looks up the machine's external IP at startup (`checkip.amazonaws.com`), which the dashboard otherwise never contacts. |
| `browser.gatherUsageStats` | false | No usage statistics. |

Run the dashboard from the project folder so this file is picked up: `python -m streamlit run dashboard/streamlit_app.py`.

On first run Streamlit asks for an email for onboarding. Leave it empty, or create `~/.streamlit/credentials.toml` containing `[general]` and `email = ""`. The browser tests do this in a throwaway home folder.

## Bundles: `config/bundles/<name>/`

- `manifest.yaml`: dataset identifier, sensitive fields, target.
- `policy.yaml`: purposes allowed and forbidden, keywords, and `field_violation_decision` (the severity for restricted-field findings, WARN by default).
- `operations.yaml`: the operations to run, each with `operation_id`, `dataset_id`, `kind`, `operation_purpose`, `fields_used`, optional `target`, `output_asset`, `feature_asset`, `downstream_chain`.

Operation IDs, dataset IDs and asset names are validated before use. Unsafe or malformed names are refused with a message.

## Advisor

`src/advisor.py` constants: `PURPOSE_THRESHOLD = 0.35`, `PURPOSE_MARGIN = 0.20` (calibrated on development data), `FIELD_THRESHOLD = 0.60` (manual, not calibrated). Changing them changes advisory suggestions only, not decisions.

## Retention

Raw rows are kept only when `--keep-rows` (CLI) or the dashboard checkbox is used. Run folders are created with owner-only permissions on POSIX systems.

## Environment

Python 3.13 and the pinned versions in `requirements-tested.txt` were used for verification. `requirements-browser.txt` adds Playwright for the browser tests; the tests use an installed Chrome or Chromium and do not download a browser.
