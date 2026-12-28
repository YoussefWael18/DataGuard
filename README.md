# DataGuard AI

DataGuard checks whether a report, model or segment is used for a purpose that its **source data** allows, however many
steps away the source is. It follows each restriction through the lineage graph, refuses to approve what it did not observe, keeps
evidence that can be replayed, and uses small local AI models as a second reader that can only make a decision stricter.

It is a research prototype. It is not a compliance tool, not a security control, and not a replacement for human review.

## Start

Python 3.13 was used for everything reported here.

```
python -m venv .venv
. .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-ai.txt   # optional: the AI layer
cp .env.example .env                 # optional: settings, no secrets
python app.py models pull            # once, about 400 MB; the only command that uses the network
python app.py gui                    # http://127.0.0.1:8600
```

The interface has three screens: **Check** (pick the data, press one button), **Result** (one answer and one reason for each use) and
**How it was decided** (five steps, played on the graph). Everything else is under **Technical**. Start with **support ai demo**: it shows all
three answers and what the AI adds.

## Command line

```
python app.py run                                            # customer_support bundle -> outputs/runs/<run_id>/
python app.py run --bundle support_ai_demo --ai guarded      # with the AI review
python app.py run --bundle penguins --gate gate              # withhold the output of a FAIL
python app.py journal-eval                                   # rule evaluation (360 final cases)
python app.py ai-eval                                        # AI evaluation
python app.py models status                                  # are the pinned models present and unchanged?
python -m pytest -q                                          # 259 tests
```

## How it works

1. A **bundle** describes a dataset: approved and forbidden uses, restricted columns, and the operations to run.
2. Each operation runs behind instrumented boundaries, and the columns it reads are recorded.
3. A lineage DAG is built. Every edge is marked **observed** or only **declared**.
4. Restrictions flow downstream: allowed uses are intersected, forbidden uses and restricted columns are added up.
5. Rules return **PASS**, **WARN** or **FAIL**. Without fully observed lineage there is no PASS.
6. The AI reads the purpose wording and the operation's metadata. It can turn a PASS into WARN, and nothing else.
7. Each decision is stored with hashes, can be replayed, and can be judged again under a changed policy.

## Layout

```
app.py               command line entry
dataguard/           the engine, one package per responsibility (docs/ARCHITECTURE.md)
config/bundles/      customer_support, penguins, support_ai_demo
data/                synthetic and openly licensed sample data, AI benchmark
results/             evaluation output shipped with this version
docs/                documentation
tests/               pytest suite
dashboard/           the previous Streamlit interface
```

## Documentation

| Document | Content |
|---|---|
| [docs/RESEARCH.md](docs/RESEARCH.md) | Methodology, related work, research gap, contribution, results, limits |
| [docs/architecture/DataGuard_Architecture.docx](docs/architecture/DataGuard_Architecture.docx) | Architecture in Word, with 13 diagrams and a five-minute explanation |
| [docs/presentation/DataGuard_slides.pdf](docs/presentation/DataGuard_slides.pdf) | The slides, 12 pages, one idea and one picture each |
| [docs/presentation/DataGuard_slides_detailed.pdf](docs/presentation/DataGuard_slides_detailed.pdf) | The longer version, 23 pages, for questions. Its screenshots show the interface before it was simplified |
| [docs/AI_LAYER.md](docs/AI_LAYER.md) | What the AI does, what it may not do, models, measurements |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Packages, stages, lineage, evidence, web interface |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Protocol and full results of the rule evaluation |
| [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) | Commands, versions, checksums |
| [docs/AI_FEATURE.md](docs/AI_FEATURE.md) | The original WordLlama advisor |
| [docs/research/related_work_notes.md](docs/research/related_work_notes.md) | Sources and quotes behind the related work |

## Limits to know first

- Every evaluation case is synthetic. The rule cases share an author with the rules; the AI phrases were written by an LLM assistant.
  The scores are not evidence of real-world accuracy.
- Refusing to approve unobserved lineage is costly: 84% of the final cases go to a person.
- The AI reads names. When names say nothing it cannot help, and when they lie it can be fooled.
- The gate decides after the operation has run and only stops one file from being written. It is not access control.
- Hashes are not signed. They show that content changed, not who wrote it.
- Rows are not stored unless you ask (`--keep-rows`). Nothing is sent to an online service.
- SQL is not parsed. A new dataset needs its own bundle and review.

## Licences and attribution

- Penguins data: Gorman, Williams and Fraser (2014), Palmer Station LTER, from `palmerpenguins`, CC0. See `data/penguins/PROVENANCE.md`.
- Data Privacy Vocabulary purposes: W3C Community Group, W3C Software and Document License. See `data/external/dpv/PROVENANCE.md`.
- `all-MiniLM-L6-v2` and `nli-MiniLM2-L6-H768`: Apache-2.0, downloaded and not included here.
- Archivo font: SIL Open Font License, `dataguard/gui/static/archivo-LICENSE.txt`.
- WordLlama (optional): MIT code; the licence status of its weights is unresolved, see `docs/AI_FEATURE.md`.
- Project code: **no licence has been chosen yet.** Add one before any public release.
