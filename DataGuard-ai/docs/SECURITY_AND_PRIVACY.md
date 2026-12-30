# Security, privacy and threat model (DataGuard AI)

This document states what DataGuard V4 protects, against which threats, and what it does not do. Each control below names the test that exercises it. Where a control is missing, the document says so.

## Scope

DataGuard is a local, single-user research prototype. It runs as a command-line tool and a local Streamlit dashboard bound to the local machine. It has no accounts, no network service and no upload to any third party. The dashboard's privacy text states this and the browser test checks that text.

Out of scope: multi-user deployment, hostile network exposure, access control over the output folder, and any claim that a run is a legal compliance decision.

## Assets

- Input datasets supplied by the user, which may contain personal or sensitive fields.
- Run folders in `outputs/runs/`: decisions, evidence, lineage graphs, and (only if opted in) copies of input rows.
- Policy and manifest files.

## Threats and controls

| Threat | Control | Test |
|---|---|---|
| Path traversal through a run ID or bundle name (`../x`, `a/b`, over-long IDs) | Run IDs and bundle names pass `validate_id` and `safe_join`; refused with `Not run:` (exit 2) or a dashboard error; nothing is created. | `tests/test_security.py`; browser test `test_invalid_run_id_is_refused_and_nothing_is_created`; CLI check `run --bundle "../etc"` refused. |
| Overwriting an earlier run | A run ID that already exists is refused. | `tests/test_cli.py` (duplicate run ID refused); browser run tests. |
| Oversized input exhausting memory | Reads at most `limit + 1` bytes; refuses a file that grows during the read; server limit 50 MB. | `tests/test_retention.py` read-allocation and growth tests; browser oversized-upload test. Performance peak measured in `results/evaluation/performance.json`. |
| Malformed or mislabelled input causing a crash or traceback | Loader rejects empty files, duplicate or empty column names, and malformed content with a message. Malformed operations YAML is shown as an error, not raised. | `tests/test_dataset_interface.py`; browser tests for mislabelled JSON and malformed YAML. |
| Malformed or tampered evidence causing a crash or a false pass | `structure_problems` runs before any field is read; malformed evidence fails closed. | `tests/test_evidence_edge_cases.py`. |
| Stored raw data persisting without consent | Raw rows are not stored by default. Keeping rows is an explicit opt-in (`--keep-rows` or the dashboard checkbox). A failed run stores no raw rows. | `tests/test_retention.py`; browser test `test_keep_rows_stores_the_input_copy_only_when_ticked`. |
| Residual data after deletion | Deleting a run removes only that run's folder; other runs are untouched. | `tests/test_retention.py` (delete completeness and isolation); browser delete test. |
| Overly permissive file permissions on run folders (POSIX) | Run folders are created 0700 and files 0600. Not tested on Windows, where POSIX permissions do not apply. | `tests/test_retention.py` (skipped on Windows; the skip is reported). |
| The advisor changing a decision | The advisor only adds suggestions; decisions are computed by the deterministic pipeline. | `tests/test_advisor.py` (fallback invariance); browser test `test_advisor_option_never_changes_decisions`. |
| Network use by the dashboard | The dashboard makes no network requests and uploads nothing. Observed in a trace during testing: the browser contacted only `127.0.0.1`. | Browser start-page text test; manual trace (see TESTING_REPORT.md). |

## Integrity of evidence: what the hashes do and do not do

DataGuard records SHA-256 digests for input files, evidence records, and the run's lineage and decision data. These digests detect **accidental change and mismatched replays**. They are **unkeyed**: anyone who can edit a run folder can recompute and replace the digests. Therefore:

- The digests are **integrity checks, not authentication**. They do not prove who produced a run or that the run was not altered deliberately.
- **No keyed signing or signed manifest is implemented in V4.** There is no secret key, no signature, and no trusted timestamp. Adding them would need a key-management design that this release does not contain.
- `evaluate` replays stored evidence and reports changes it can detect; it cannot detect a fully recomputed, self-consistent forgery.

A release-level integrity check (`RELEASE_MANIFEST.md`) uses the same unkeyed SHA-256 digests. It guards against corruption and mismatched files, not against a malicious author of the release.

## Dependency and supply-chain notes

- `requirements-tested.txt` pins the versions used for the verified runs. Other versions were not tested.
- The advisory model is installed from the `wordllama` package, a third-party package. Its weight file's SHA-256 is recorded in `AI_FEATURE.md`. The weights are not stored in this release (`*.safetensors` is ignored).
- `pip-audit` was **not run** in V4. No vulnerability database check of the dependencies was performed.
- Static analysis: `pyflakes` clean. `bandit` 1.9.4 reports three Low-severity B105 findings on the `SEVERITY` dictionary, which contains strings like `"FAIL"` and is a false positive. They are documented, not suppressed.

## Known gaps

- No keyed or signed evidence (see above).
- No access control: anyone with the folder can read or delete runs. The "gate" mode is a simulated output filter and **is not an access control**.
- The dashboard does not expose the schema option; schemas are CLI-only.
- Browser coverage is limited to Google Chrome 159 on Linux. No other browser, no mobile, and no accessibility audit has been run.
- The privacy claim covers the application's own behaviour. It does not cover the operating system, the browser, or whatever the user does with exported files.

## V4.1 changes to this document

- **Permissions.** During a run, new files and folders are created owner-only (umask 077, POSIX), and the run folder is restricted immediately after it is created, before any sensitive file is written. A failure to restrict raises `PermissionSetupError`. Symbolic links inside a run folder are refused. The umask is process-wide; a run must not run concurrently with unrelated file creation in the same process (not verified under concurrent dashboard sessions).
- **Containment.** `open_run()` validates the run ID, refuses a symlinked runs folder or run folder, and refuses a `run.json` that names a different run. The dashboard opens runs only through it. A tampered `run.json` cannot redirect a load or a delete. This protects against mistakes and a tampered outputs folder. It does not protect against someone who can edit the project's own code or configuration.
- **Input reads.** The CLI and the bundled demo read files through a bounded reader that checks size before reading and refuses a file that grows during the read.
- **Dependency audit.** `pip-audit` on `requirements-tested.txt` reports one known vulnerability: `pillow==13.0.0` (GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940, ImageMath integer division crash). No fixed version was available in the package index used. The project does not import `ImageMath`. Whether matplotlib or streamlit reach the affected function was not verified. Recorded as open.
- **Static analysis.** Bandit reports only Low-severity items on the changed code: two B105 hits on the `SEVERITY` dictionary (false positives), B311 seeded random generators used for reproducible benchmark seeds (not security), and B404/B603 for the fixed-argument fresh-process call in `performance.py`. No suppressions were added.

## Hybrid decision and review (this release)

- **AI cannot override policy.** A policy FAIL is final. The fusion function is pure and fixed, so the AI cannot
  change a decision outside rules P1 and A1 to A7. Tests check this.
- **No row values to the AI.** The model receives purpose text, use lists, aliases and checked column names. It
  does not read the table.
- **No network.** The model loads from the installed package with downloads disabled. The calibration and
  evaluation commands do not contact any host.
- **Thresholds cannot silently drift.** The thresholds file records the SHA-256 of the calibration file. Evaluation
  refuses to run on a mismatch.
- **Hybrid evidence integrity.** The deterministic evidence keeps its integrity hash. The hybrid block has its own
  SHA-256 (`hybrid_sha256`). Both are unkeyed hashes: they detect accidental change, not deliberate forgery.
- **Review is a label.** The reviewer ID is a configured label (`DATAGUARD_REVIEWER_ID`), validated for characters
  and length. It is not authenticated, and records say `authentication: none`.
- **Override is visible.** A review that moves the outcome away from the automated decision is stored with
  `source: human_override`, and it does not edit the automated decision in `run.json` or the evidence.
- **Secrets.** The Settings page shows the reviewer label and library versions. It does not show environment
  variables or any credential.
