# Dashboard guide

Run it with `python -m streamlit run dashboard/streamlit_app.py` from the project folder. Every page reads run folders
in `outputs/runs/` or the result files in `results/`. No number is typed into a page.

The sidebar holds the dataset bundle selector, the page list, the recent runs, and the research-prototype notice.
The strip at the top of each page shows the six pipeline steps and a NEXT line. Clicking a step opens its page.

| Page | What it is for | Main content |
|---|---|---|
| Guided Story | follow the data, one stop at a time | nine stops (data, cleaning, tasks, data map, rule check, AI reader, AI report card, decision, evidence), each with what it is, what happened here and why it matters. The story waits at every stop until you continue. It can also play by itself, fill the screen, or jump to a stop. A finished run opens here. A run without the AI has no report card stop. |
| Overview | the state of all runs | progress strip, four counts (allowed, needs a person, not allowed, waiting for review), decisions over time, most frequent findings; more charts and all runs in an expander |
| Data Workbench | load, check, declare, run | four tabs: 1 Dataset (upload or demo, schema with types, missing counts, restricted and sensitive flags); 2 Operations (bundle or YAML upload, validated names); 3 Preflight (checks table); 4 Run (run ID, hybrid switch, output mode, keep-rows option) |
| Policy Studio | read the policy, check an edited one | allowed and forbidden uses with aliases, restricted fields, keywords, how the rules combine, and a YAML checker (validates, does not save) |
| AI Decision Center | why a decision is what it is | a plain summary of rules, AI and final answer, and the review form; under Technical details: automated (policy) decision, AI label, final decision, the calibrated score bar with thresholds, the raw margin, the column-name risk, the explanation, the fusion contributions, policy findings, and the review form |
| Lineage Explorer | where data went | the edge table with source kinds, the upstream and downstream neighbours, the lineage image |
| Evidence & Audit | what can be verified | verified evidence (integrity and replay per operation), declared values, review records, run metadata, downloads, decision history, delete a run folder |
| Evaluation Lab | how well the AI does on the test phrases | six tabs, the first in plain words; then headline table, bar chart, confusion matrices, per-family accuracy, threshold sensitivity (information only), calibration reliability, runtime, changed decisions, the post-hoc variant (labelled), and the earlier rule-level evaluation |
| Settings & Model | what is configured | model and version, thresholds and calibration hash, fusion defaults, policy settings, runtime versions, review label, limitations, what is not provided |

## Deliberate choices

- **Masked preview.** The Data Workbench shows the first 10 rows. Restricted and sensitive columns are masked unless you tick "Reveal" for the session. Schema, types, missing shares, counts and hashes are shown beside it. Nothing from the preview is written to disk, and the run folder holds no row values unless you tick "Keep rows".
- **Void black, blue and green.** Green means allowed (PASS), amber needs a person (WARN), red not allowed (FAIL), and blue the AI and neutral figures. A light theme is not provided. The two fonts (Archivo, IBM Plex Mono) are bundled, so nothing is downloaded.
- **The Guided Story is a slow replay, not a simulation.** A run takes tens of milliseconds. The story shows what the run recorded and states the real time. The text is built by `src/run_story.py`; the pictures are React and Tailwind CSS in `dashboard/pipeline_component`. After editing them, run `npm install` and `npm run build` there. The built files are shipped, so Node is not needed to run the dashboard. With the system's reduced-motion setting on, nothing moves.
- **No policy saving.** The Policy Studio checks an edited file and offers it for download. It does not write into the project.
- **Reviewer label, not login.** The reviewer field is a configured label. No authentication or roles exist.

## Accessibility notes

Decisions always carry the word PASS, WARN or FAIL, not colour alone.
Pipeline states are text as well as borders.

## Screenshots

The pages as rendered from this release (demo run with the hybrid decision): `docs/screenshots/guided-story/`.
The images directly in `docs/screenshots/` show the earlier navy theme.

- `00_Guided_Story.png` to `08_Settings_and_Model.png`, one per page, in the order above.
