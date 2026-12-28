# Changelog

## v4: modular engine, AI review layer, new interface

Structure
- The flat `src/` folder became the `dataguard/` package, one sub-package per responsibility. `app.py` is a thin entry point.
- `pipeline/runner.py` has one function per stage and writes `trace.json`, which the interface replays.
- Outputs of the old and the new code were compared on 163 files with no difference (timestamps, timings, environment and evidence IDs left out).

AI layer (`dataguard/ai`, `docs/AI_LAYER.md`)
- Three tasks with two pinned local models: purpose understanding, behaviour check, undeclared personal columns.
- Modes off, advisory and guarded. In guarded mode a concern can raise PASS to WARN. It can never relax a decision or cause FAIL.
- `models pull`, `models status`, `ai-eval`, and a benchmark in `data/ai_benchmark`. The WordLlama advisor is unchanged.

Interface
- New local web interface (`python app.py gui`) with three screens: check, result, how it was decided. The step player, policy lab, AI layer and
  measurements are in a separate Technical menu.
- The Streamlit dashboard remains in `dashboard/`.

Documentation
- `docs/RESEARCH.md`: methodology, related work, gap and contribution. `docs/architecture/`: Word document with its diagrams and build scripts.
- `docs/presentation/`: slides, short and detailed.

Fixed
- Evidence replay ignored the recorded column access, so valid evidence of an operation that read an undeclared column replayed
  to a different decision. Replay now uses it. This fault was in the previous version.

Changed claims
- "No network calls" now has one exception: `python app.py models pull`. Runs and reviews are offline.

Known and not changed
- A restricted column used only as a model's `target` is not reported by R4.

## v3: revision of the v2 research prototype

Privacy and retention
- Input rows and the cleaned table are not written by default. `--keep-rows` and a dashboard checkbox opt in.
- Uploads and files are size-checked before the full read (50 MB). `delete_run` and "Clear input from memory" added.
- The code has no network calls; a test checks for common HTTP libraries.

Lineage and access
- Per-operation feature and run boundaries. Failed operations produce no output and no observed output edge.
- Model targets are declared. Undeclared column access is reported (R12) and whole-frame access is reported (R13).

Evidence and claims
- "Gate" is described as a simulated output filter. Hashes are described as integrity and replay checks.
- Replay checks each root's effective policy hash, so a change in any contributing dataset's policy is detected.
- Wording changed from "tampered" to "content hash mismatch".

Generalisation
- Dataset bundles: `config/bundles/customer_support` and `config/bundles/penguins` (CC0 sample with provenance).
- `group_by` is declared per operation rather than assumed.
- CLI `run --bundle`; dashboard bundle selector.

Advisory feature
- `src/advisor.py`: local WordLlama embedding model (pip package, pinned), advisory only, abstains on weak or ambiguous matches.
- Optional `--advisor` (CLI) and checkbox (dashboard). Off by default.

Evaluation
- Generator label journal-gen/1.1; seed string no longer includes the version label. History of 1.0 kept in `docs/evaluation_history/`.
- Rate intervals: cluster bootstrap by family is primary; Clopper-Pearson is labelled naive.
- Baseline B4 added (any-ancestor union, all lineage observed). Review burden and WARN rates added.
- Per-case latency and Python allocation peaks measured; other resources listed as not measured.
- Limitations and next research steps documented; no claim of journal readiness.

Cleanup
- Removed: generated outputs, PowerPoint and its build script, duplicate run folders, old research report and changelog,
  superseded documentation and diagrams, Python caches.
- Added: `.gitignore`, `requirements-ai.txt`, `.streamlit/config.toml` (upload limit), one README, and the docs listed in README.

## v2 (previous release)
Purpose-taint propagation, runtime lineage, policy-version replay, held-out protocol with 14 then 15 families. Kept unchanged
in its original folder; not part of this release.
