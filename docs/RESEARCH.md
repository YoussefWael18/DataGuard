# Research document: methodology, research gap and contribution

Status: research prototype, 28 December 2026. Numbers come from `results/`; every related work is documented with its
source and reading status in [research/related_work_notes.md](research/related_work_notes.md).

## 1. The problem

A dataset is collected for some purposes and not for others. The rule is easy to state for the dataset itself. It gets
lost once the data is transformed: a table becomes features, features become a model, a model feeds a dashboard, and the
last step no longer mentions the first one. GDPR Article 5(1)(b) names the principle (purpose limitation). This project
supports checking it. It does not decide legal compliance: the legal test is *compatibility* with the original purpose,
and an allow/forbid list is a simplification of that.

Three questions guide the work:

- **RQ1.** Can a purpose restriction on a source dataset be checked on everything derived from it, and does it matter
  whether each lineage link was *observed* while the code ran or only *declared* by someone?
- **RQ2.** When a policy is tightened later, can the decisions already made be judged again from stored evidence?
- **RQ3.** Can small language models that run locally cover what exact rules cannot read (free wording, and an approved
  purpose declared for a forbidden job) without weakening the guarantees of the rules?

## 2. How far others got

| Work | What it achieved | Reported result (theirs) | What its text does not describe |
|---|---|---|---|
| Hippocratic Databases, Agrawal et al. 2002 | Purpose as a first-class part of a database | Vision and design paper | Derived data, evidence quality, replay |
| Purpose Based Access Control, Byun and Li 2008 | Allowed **and prohibited** purposes, enforced by query rewriting | "very minimal overheads" | Labels on derived data |
| Data-Purpose Algebra, Hanson et al. 2007 (abstract read) | Computes the allowed purposes of results as data moves and is combined | Not read | Not confirmed |
| Grok and Legalease, Sen et al. 2014 | Labelled data-flow graph over Bing's pipeline, checked daily | 77 thousand jobs a day | Low confidence ranks violations; it does not withhold a pass |
| Thoth 2016, Riverbed 2019 | Real enforcement, in the kernel and in the language runtime | 0.7% and 3.6% overhead; worst case 10% | Named purposes, replay of decisions |
| PrivGuard, Wang et al. 2022 | Static analysis of unmodified Python against policies, outputs stay encrypted | 23 programs, overhead typically under 1% | Replay, free-text purposes |
| PurPliance, Bui et al. 2021 | Compares the purposes a policy states with the purposes traffic shows | 23.1k apps; precision 95%, recall 50% | Per-dataset policies, derived data |
| Zhang et al. 2019 (preprint) | Algebra for allowed and prohibited purposes on a provenance DAG | Timing on synthetic data | Observed or declared links, evidence |
| Dr.Aid, Zhao et al. 2021 | Derives data-use obligations from recorded workflow traces | Two scientific workflows, 15 repositories' rules | Purpose decisions, revocation replay |
| Meta Policy Zones 2024–2025 | Purpose limitation enforced at run time, including downstream models | "tens of millions of data flows per day" (self-reported) | Replay of past decisions, free-text purposes; not open |
| DUO and DUOS 2021 | Machine-readable permitted uses, matched to access requests | 200,000 annotated datasets; agreed with the committee in all evaluated cases | What happens after access is granted |
| Patel, Oct 2026 | Strictest-condition inheritance through features, embeddings and models | 117 simulated cases | Evidence quality, replay, language understanding |
| Das, Internet-Draft, Sept 2026 | Refuses an effect when required provenance is missing | 88 tests, 2,000 mutation trials (author's own) | Re-judging past decisions, language models |

"Does not describe" means we did not find it in the text we read. It is not proof that the system lacks it.

**Where they are clearly stronger.** Grok, Policy Zones and DUO run at a scale this prototype never approached. Thoth,
Riverbed, PrivGuard and Policy Zones block bad flows; DataGuard gives a verdict, and can at most hold back one output file.
PurPliance and DUOS were evaluated on real apps and real committee decisions; our cases are synthetic.

## 3. Research gap

The parts exist. Allowed and forbidden purposes are PBAC. Propagation over provenance is Data-Purpose Algebra, Zhang et
al., Policy Zones and Patel. Declared against actual purpose is PurPliance. To the best of our knowledge, after 13
searches and 14 works read, these remain open:

1. **Evidence quality is not a condition for approval.** Lineage that someone wrote in a file and lineage that was seen
   at run time are treated alike, or the difference only ranks alerts. The closest work is the Das draft, which denies when
   provenance is missing, and reports that its own reference code does not enforce this yet.
2. **Old decisions are not judged again.** After a purpose is revoked, systems relabel or delete live data, or reject
   stale authorisations. We found none that re-runs a stored decision under the new policy to list what is no longer valid.
3. **Language understanding is not tied to a safety rule.** Language models are used on policy documents and apps. We
   found no work that applies small local encoders to the purpose text of single data operations and bounds them so that
   they can only make a decision stricter.

## 4. Our contribution

| | Contribution | Where | Evidence |
|---|---|---|---|
| C1 | **Observation-gated approval.** Each lineage edge is labelled observed or declared. An operation whose lineage is not fully observed cannot PASS | `lineage/`, `propagation/detector.py` | Without the gate, the same rules let 48 of 301 bad cases pass; with it, 0 of 301 (section 6.1) |
| C2 | **Replayable decisions and revocation what-if.** Every decision is stored with its inputs and hashes, can be recomputed, and can be judged again under an edited policy | `evidence/`, `propagation/revocation.py`, `workspace/policy_lab.py` | Tampering, lineage, operation and policy changes all detected on the synthetic set |
| C3 | **A bounded AI reviewer.** Local encoders read the purpose wording and the operation's metadata. `final = max(rules, AI)` with AI capped at WARN, so no model output can relax a decision or block an output | `ai/` | The bound is checked by test over all combinations; effect measured in section 6.2 |
| C4 | **A workflow the user can see.** Eleven traced stages and the lineage DAG, replayed step by step from a recorded run | `pipeline/trace.py`, `gui/` | Working software; no user study was done |

We claim the **combination** and C1 to C3 as described. We do not claim to be first at purpose propagation, purpose
policies or purpose-honesty checks.

## 5. Methodology

### 5.1 Overview

```mermaid
flowchart LR
  subgraph IN[Inputs]
    D[(Dataset)]
    M[Manifest + policy]
    O[Operations + purpose]
  end
  subgraph RUN[Run and observe]
    C[Clean] --> F[Features] --> X[Execute]
    X -.events.-> R[Recorder]
  end
  subgraph JUDGE[Judge]
    G[Lineage DAG<br/>observed / declared] --> P[Propagate<br/>restrictions] --> R1[Rules<br/>PASS WARN FAIL]
    R1 --> FU{{max}}
    AI[AI review<br/>at most WARN] --> FU
  end
  D --> C
  R --> G
  M --> P
  O --> X
  O --> R1
  O --> AI
  M --> AI
  FU --> GA[Gate] --> E[(Evidence<br/>hash + replay)]
```

### 5.2 Propagation

Each asset `a` carries a state: allowed uses `A`, forbidden uses `F`, forbidden keywords `K`, restricted columns `R`, and
lineage quality `L`. For an asset derived from parents `p1 … pn`:

```
A(a) = A(p1) ∩ … ∩ A(pn)      F, K, R (a) = union over the parents
L(a) = observed   only if every edge and every parent is observed
unknown parent  →  unknown child
```

The state can only get stricter downstream. The cost is over-restriction: an aggregate that no longer holds personal data
still inherits everything. Meta calls this label creep. DataGuard has no reclassification step.

### 5.3 Observed and declared lineage

Operations run between instrumented boundaries that emit START, COMPLETE and FAIL events. Columns are read through a
tracked view, so a read that was not declared is reported. An edge is *observed* only if its boundary completed and matched one
operation with enough confidence. Downstream publishing steps are *declared*, because no code runs for them.

### 5.4 Rule decision

Rules compare the declared purpose with the inherited state. Forbidden purpose or keyword gives FAIL. A restricted column
gives FAIL or WARN as the policy says. A missing or unknown purpose, unobserved lineage, an undeclared column or an unknown operation type gives
WARN. PASS needs an approved purpose **and** none of the above. The strictest rule wins.

### 5.5 AI review

Two pretrained encoders run on the CPU, offline: `all-MiniLM-L6-v2` for sentence similarity and `nli-MiniLM2-L6-H768` for
entailment. Neither was trained or fine-tuned here. They do three tasks: read the purpose, compare it with what the operation's metadata suggests, and
point out undeclared personal columns. They see names and phrases, never row values. When confidence is below a calibrated threshold the reviewer
abstains. Details are in [AI_LAYER.md](AI_LAYER.md).

### 5.6 Evidence

The evidence file stores the policy of every source, the lineage, the operation, the observations, the rule result and
SHA-256 hashes. Replay recomputes the *rule* decision and compares it. Hashes show that content changed. They are not signed, so they
do not show who wrote it.

### 5.7 Evaluation design

- **Rules:** 360 frozen synthetic cases in 15 families, ground truth from the construction rule and not from the detector,
  four baselines, intervals from a cluster bootstrap by family.
- **AI:** 7 domains, split by domain. Thresholds were fitted on 3 domains only and results are reported on the other 4.
  Compared with word overlap and with the project's original model (WordLlama), and on 119 purposes from the
  Data Privacy Vocabulary, which we did not write.

## 6. Results

### 6.1 Rules on the frozen set (360 cases, 301 that must not pass)

| Method | Bad cases allowed | Accuracy | Sent to review |
|---|---|---|---|
| B1 only the direct input's policy | 120 (0.40) | 0.47 | 0.50 |
| B2 lineage only, no purpose check | 301 (1.00) | 0.16 | 0.00 |
| B3 nearest source, no propagation | 72 (0.24) | 0.73 | 0.64 |
| B4 propagation without the observation gate | 48 (0.16) | 0.87 | 0.70 |
| **DataGuard** | **0 (0.00)** | **1.00** | **0.84** |

The perfect score is a regression result. The cases were written by the author of the rules, and the final split was
looked at during development. The informative parts are the gap between B4 and DataGuard, which isolates the observation
gate, and the last column: safety is bought by sending 84% of cases to a person.

### 6.2 AI layer on the four test domains

| Question | Result |
|---|---|
| Is the right use ranked first? | MiniLM + NLI 85/96 (0.89); original WordLlama 72/96 (0.75); word overlap 18/96 (0.19) |
| How often does it answer, and is it right? | Answers 63/120, right in 60 (0.95). MiniLM alone answers 23/120, all right |
| Does it read a forbidden purpose as allowed? | 3/48 |
| Does it answer on unrelated text? | 0/24 |
| Forbidden work under an approved purpose, readable names | Rules pass 16/16. Rules + AI pass 0/16, and send 2/16 honest operations to review |
| Same, output and consumer names hidden | Rules + AI pass 1/16, and send 11/16 honest operations to review |
| Same, all names hidden | Rules + AI pass 0/16, but send **16/16** honest operations to review |
| Undeclared personal columns | 19/20 found, 7/20 ordinary columns wrongly flagged |
| 119 external purposes, from their definitions | MiniLM 107 (0.90), WordLlama 100 (0.84), word overlap 79 (0.66) |

How to read this. The AI helps when names carry meaning. When names are hidden it has nothing to read (AUC 0.57), and the
zero in that row comes from refusing to approve anything, not from detection. The entailment model does not improve the ranking
(85 against 86); it lets the reviewer answer more often, at the price of 3 wrong readings.

## 7. Threats to validity

- **Same author.** Rules and rule cases have one author. The AI phrases and labels were written by an LLM assistant with
  no human annotator, before any model was run on them.
- **One change after seeing test results.** The "unreadable" status of the behaviour check was added after the hidden-names
  test showed the check flagging everything. Its threshold comes from the development domains, but the idea came from the test.
- **Small samples.** 16 laundering cases per condition: 0/16 still allows a true rate of up to 0.21 (95% interval).
- **Metadata can lie.** Someone who falsifies both the purpose and the names gets past the AI review.
- **One operation at a time.** Misuse spread over several harmless-looking operations is not detected.
- **Known rule gap.** A restricted column used only as a model's `target` is not reported by rule R4.
- **No real deployment, no user study, no comparison by running the systems of section 2.**

## 8. Next steps

1. An independent case set, written by someone else, with practitioner labels for purposes.
2. Observed lineage from a real pipeline, for example OpenLineage events.
3. A reviewed reclassification step for outputs that no longer carry personal data, to reduce the review load.
4. Signed evidence, and rules that look across several operations.
