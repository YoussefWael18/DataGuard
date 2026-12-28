# Related work: evidence notes

Compiled 2026-12-28. Every quoted sentence was copied from the text of a document that was opened. PDF line-break
hyphens and ligatures were repaired; nothing else was changed.

**Status labels**

- **VERIFIED**: the full text (or the full official web page) was opened and supports the claims.
- **ABSTRACT-ONLY**: only an abstract or project summary could be opened.
- **not confirmed**: could not be checked. Do not present it as fact.

**DataGuard features used for comparison**

- (a) per-dataset policy: allowed and forbidden purposes, restricted fields
- (b) purpose constraints propagated over a lineage DAG (allowed = intersection, forbidden = union)
- (c) no PASS when lineage was only declared, not observed at runtime
- (d) replayable hashed evidence, with replay after a policy revocation
- (e) small local language encoders as an advisory layer: free-text purpose mapping, and a check that the declared
  purpose matches behaviour metadata. AI can only make a decision stricter.

"Not covered" means *not described in the text read*. It does not prove that the system lacks the feature.

---

## 0. Legal basis

**GDPR Article 5(1)(b), purpose limitation.** VERIFIED (unofficial consolidated copy).
URL: https://gdpr-info.eu/art-5-gdpr/

> "collected for specified, explicit and legitimate purposes and not further processed in a manner that is incompatible
> with those purposes; further processing for archiving purposes in the public interest, scientific or historical research
> purposes or statistical purposes shall, in accordance with Article 89(1), not be considered to be incompatible with the
> initial purposes ('purpose limitation')"

The legal test is *compatibility*, and it has an explicit research/statistics exception. An allow/forbid list is a
simplification of that test, so DataGuard should not claim to decide GDPR compliance.

---

## 1. Kept works (14)

### 1.1 Hippocratic Databases (2002). VERIFIED

- **Citation:** Rakesh Agrawal, Jerry Kiernan, Ramakrishnan Srikant, Yirong Xu. "Hippocratic Databases." Proceedings of
  the 28th VLDB Conference, Hong Kong, China, 2002.
- **URL:** https://www.vldb.org/conf/2002/S05P02.pdf
- **What it does:** Sets out privacy principles for databases and a "strawman design" in which purpose is stored with the
  data policy. The Limited Use principle: "The database shall run only those queries that are consistent with the purposes
  for which the information has been collected."
- **Results:** no quantitative result found (vision and design paper).
- **Not covered:** (b) propagation to derived datasets or models, (c), (d) replay after revocation, (e).

### 1.2 Purpose Based Access Control, PBAC (2005 / 2008). VERIFIED

- **Citation:** Ji-Won Byun, Ninghui Li. "Purpose Based Access Control for Privacy Protection in Relational Database
  Systems." The VLDB Journal. The opened author manuscript confirms title, authors and journal. Volume 17(4), pp. 603-619,
  2008 comes from a DBLP search listing; the DBLP page itself could not be opened.
- **Earlier version:** Ji-Won Byun, Elisa Bertino, Ninghui Li. "Purpose Based Access Control of Complex Data for Privacy
  Protection." SACMAT '05, June 1-3, 2005, Stockholm.
- **URLs:** https://www.cs.purdue.edu/homes/ninghui/papers/pbac_vldbj.pdf ,
  https://www.cs.purdue.edu/homes/ninghui/papers/purpose_sacmat05.pdf
- **What it does:** Attaches intended purposes to tables, columns, tuples or elements and enforces them by query
  modification. It "also supports explicit prohibitions, thus allowing privacy officers to specify that some data should
  not be used for certain purposes."
- **Results:** results are mostly plots. In words: "our method introduces very minimal overheads in both storage and
  performance and is highly scalable." No single headline percentage found.
- **On trusting a stated purpose:** the authors say that letting users state the access purpose "requires complete trust on
  the users", and derive it from roles instead.
- **Not covered:** (b) labels on derived data, (c), (d), (e). The conclusion lists the "sticky-policy paradigm" as future work.
- **Overlap to admit:** allowed plus forbidden purposes per dataset is this model, not a DataGuard invention.

### 1.3 Data-Purpose Algebra (2007). ABSTRACT-ONLY

- **Citation:** Chris Hanson, Tim Berners-Lee, Lalana Kagal, Gerald Jay Sussman, Daniel Weitzner. "Data-Purpose Algebra:
  Modeling Data Usage Policies." Eighth IEEE International Workshop on Policies for Distributed Systems and Networks
  (POLICY'07), June 2007, pp. 173-177. DOI 10.1109/policy.2007.14 (metadata checked through Crossref).
- **URL opened:** https://publications.csail.mit.edu/abstracts/abstracts07/ChrisHanson1/ChrisHanson1.html
  (project abstract by Hanson and Sussman; the paper PDF could not be downloaded)
- **What it does:** Computes how use restrictions change as data moves and is combined. "The purpose of this project is to
  build systems that track the provenance of data, as it is transmitted, aggregated, and distilled, and to compute the
  allowable purposes for the use of these results at each step."
- **Results:** no quantitative result found (paper not read).
- **Not covered:** (c), (d), (e) are not mentioned in the abstract; full paper not confirmed.
- **Overlap to admit:** **this is the core idea of (b), published in 2007. It must be cited.**

### 1.4 Grok and Legalease (2014). VERIFIED

- **Citation:** Shayak Sen, Saikat Guha, Anupam Datta, Sriram K. Rajamani, Janice Tsai, Jeannette M. Wing. "Bootstrapping
  Privacy Compliance in Big Data Systems." 2014 IEEE Symposium on Security and Privacy. DOI 10.1109/SP.2014.28.
- **URL:** https://www.cs.columbia.edu/~wing/publications/Sen-Wing14.pdf
- **What it does:** Legalease is a policy language with ALLOW/DENY clauses, including a `UseForPurpose` attribute. Grok
  builds a labelled data-dependency graph over Bing's big-data pipeline, from logs plus static analysis, and checks it daily.
- **Results:**
  - "On average, we process over 77 thousand jobs each day, submitted by over 7 thousand entities in over 300 functional units."
  - "We process daily, on average, 1.1 million unique lines of code"
  - "Our data inventory takes twenty minutes (daily), and evaluating the complete LEGALEASE encoding of Bing's privacy
    policy over the entire data takes ten minutes."
  - "The entire effort was bootstrapped from scratch by a team of five people."
- **Closest to (c):** each label carries a confidence value that depends on how it was inferred. "We associate a low
  confidence value for UseForPurpose attributes since it is based on a heuristic." Confidence is used "to rank violations";
  no rule was found that withholds a pass.
- **Not covered:** (c) as a hard gate, (d) replay after revocation, (e) free-text purpose or an honesty check.

### 1.5 Thoth (2016). VERIFIED

- **Citation:** Eslam Elnikety, Aastha Mehta, Anjo Vahldiek-Oberwagner, Deepak Garg, Peter Druschel. "Thoth: Comprehensive
  Policy Compliance in Data Retrieval Systems." 25th USENIX Security Symposium, 2016.
- **URL:** https://www.usenix.org/system/files/conference/usenixsecurity16/sec16_paper_elnikety.pdf
- **What it does:** A kernel-level layer that attaches policies to files, key-value tuples and connections, tracks real
  data flow between processes, and enforces read, update and declassification rules downstream.
- **Results:** "we measure an overhead of 0.7% on indexing and 3.6% on query throughput in the widely used search engine
  Apache Lucene."
- **Not covered:** (a) purpose as a policy concept (policies concern access and flow conditions), (d) replay after
  revocation, (e).
- **Stronger than DataGuard:** it observes and *blocks* flows in the kernel, despite application bugs.

### 1.6 Riverbed (2019). VERIFIED

- **Citation:** Frank Wang, Ronny Ko, James Mickens. "Riverbed: Enforcing User-defined Privacy Constraints in Distributed
  Web Services." 16th USENIX NSDI, 2019.
- **URL:** https://www.usenix.org/system/files/nsdi19-wang-frank.pdf
- **What it does:** Users set limits on aggregation, storage and network destinations. A modified Python runtime propagates
  taint to derived values, and remote attestation proves which runtime is executing.
- **Results:** "Riverbed imposes only modest performance overheads, with worst-case slowdowns of 10% for several real
  applications."
- **Policy change:** discusses "re-tainting" when a user changes policy, up to deleting stored data. That acts on live data;
  it is not a replay of past decisions.
- **Not covered:** (a) named purposes, (d) decision replay, (e).

### 1.7 Data Capsule (2019). VERIFIED

- **Citation:** Lun Wang, Joseph P. Near, Neel Somani, Peng Gao, Andrew Low, David Dao, Dawn Song. "Data Capsule: A New
  Paradigm for Automatic Compliance with Data Privacy Regulations." arXiv:1909.00077, 2019. Workshop venue: not confirmed.
- **URL:** https://arxiv.org/pdf/1909.00077
- **What it does:** Binds a formal policy to the data. Static analysis computes a *residual policy* that stays attached to
  the output of each program, including across multi-step pipelines.
- **Results:** tested with 2 to 1024 data capsules. "The results demonstrate that the performance overhead of PRIVGUARD is
  negligible for these programs when the policy guard approach is used, and the bottleneck of PRIVGUARD is the ingestion
  operation."
- **On purpose:** the authors leave out part of it. They "filter out requirements like 'legitimate business purpose' in
  GDPR, which is almost impossible to formalize and have to rely on auditing".
- **Not covered:** (a) full purpose semantics, (c), (d), (e).

### 1.8 PrivGuard (2022). VERIFIED

- **Citation:** Lun Wang, Usmann Khan, Joseph Near, Qi Pang, Jithendaraa Subramanian, Neel Somani, Peng Gao, Andrew Low,
  Dawn Song. "PrivGuard: Privacy Regulation Compliance Made Easier." 31st USENIX Security Symposium, 2022.
- **URL:** https://www.usenix.org/system/files/sec22-wang-lun.pdf
- **What it does:** Static analysis (abstract interpretation) of unmodified Python programs against Legalease-style policies
  that include a PURPOSE attribute. Outputs that do not meet the policy stay encrypted under a residual policy; programs run
  inside a trusted execution environment.
- **Results:**
  - "We evaluated the prototype experimentally on 23 open-source Python programs that perform data analytics and machine
    learning tasks."
  - "the performance overhead of deploying PRIVGUARD is typically less than 1%" (long-running programs)
  - "The maximum relative performance overhead in our experiments was about 35%, for a program taking only 13.33 seconds."
  - "the performance overhead for ingesting one million policies is under 150 seconds."
- **Stated limit:** "we assume the data analysts are honest but reckless".
- **Not covered:** (c) as a declared/observed distinction (it analyses the real program, which is a stronger basis than
  declared lineage), (d) replay after revocation, (e).

### 1.9 PurPliance (2021). VERIFIED

- **Citation:** Duc Bui, Yuan Yao, Kang G. Shin, Jong-Min Choi, Junbum Shin. "Consistency Analysis of Data-Usage Purposes
  in Mobile Apps." ACM CCS 2021. (PurPliance is the system name, not the paper title.)
- **URL:** https://kabru.eecs.umich.edu/rtclweb/assets/publications/2021/ccs21-duc.pdf
- **What it does:** Extracts purposes from privacy-policy text, infers *actual* purposes from app network traffic, and
  reports contradictions between them.
- **Results:**
  - "PurPliance to improve detection precision from 19% to 95% and recall from 10% to 50% compared to a state-of-the-art method."
  - "Our analysis of 23.1k Android apps has also shown PurPliance to detect contradictions in 18.14% of privacy policies
    and flow-to-policy inconsistencies in 69.66% of apps"
  - Purpose clauses: "Of 510 randomly-selected samples in the test set, PurPliance achieved 97.8% precision on average."
  - Purpose inferred from traffic: average precision 0.81, recall 0.78, F1 0.79 (Table 6).
- **Not covered:** (a) per-dataset policy, (b) propagation through derived datasets, (c), (d).
- **Overlap to admit:** **"does the declared purpose match behaviour?" is an established question, answered here at far
  larger scale on mobile apps.**

### 1.10 Purpose-based access policy on provenance (2019). VERIFIED

- **Citation:** Faen Zhang, Xinyu Fan, Wenfeng Zhou, Pengcheng Zhou. "Purpose-based access policy on provenance and data
  algebra." arXiv:1912.00445, 2019 (preprint; peer-reviewed venue not confirmed).
- **URL:** https://arxiv.org/pdf/1912.00445
- **What it does:** Determines "a set of allowed or prohibited purposes based on provenance", where provenance is a DAG, and
  defines algebra operators that merge purpose sets, including union and intersection variants.
- **Results:** timing of policy generation and algebra operations on synthetic data, shown as plots. No headline number found.
- **Not covered:** (c), (d), (e); no implementation over real pipelines.
- **Overlap to admit:** allowed and prohibited purpose sets, provenance DAG and merge operators are all present.

### 1.11 Dr.Aid (2021). VERIFIED

- **Citation:** Rui Zhao, Malcolm Atkinson, Petros Papapanagiotou, Federica Magnoni, Jacques Fleuriot. "Dr.Aid: Supporting
  Data-governance Rule Compliance for Decentralized Collaboration in an Automated Way." Proc. ACM Hum.-Comput. Interact. 5,
  CSCW2, Article 460, October 2021.
- **URL:** https://arxiv.org/pdf/2110.01056
- **What it does:** Reasons over data-flow graphs from *recorded provenance traces* of scientific workflows, to find which
  data-use rules and obligations apply to derived outputs.
- **Results:** "We demonstrated this success using two real-world scientific workflows from meteorology and computational
  seismology. We also assessed our coverage by encoding the rules published by 15 data repositories." The pilot study was
  "conducted with four research scientists in diverse domains."
- **Not covered:** (a) allowed/forbidden purposes as the central concept (it is obligation-oriented), (c) as a gate on
  weaker evidence, (d) replay after revocation, (e).

### 1.12 Meta Privacy Aware Infrastructure / Policy Zones (2024-2025). VERIFIED (vendor's own claims)

- **Citations:** Engineering at Meta blog:
  - Wenlong Dong, Rituraj Kirti, Diana Marsala, et al. "How Meta enforces purpose limitation via Privacy Aware Infrastructure at scale", 27 Aug 2024.
  - Lucas Waye, Wenlong Dong, Boris Shulman, Yizhou Yan, Yuxuan Zhang. "Policy Zones: How Meta enforces purpose limitation
    at scale in batch processing systems", 23 Jul 2025.
  - Rishab Mangla, David Taieb, Wenlong Dong, et al. "How Meta discovers data flows via lineage at scale", 22 Jan 2025.
  - Diana Marsala. "Purpose Limitation with Policy Zones: What We Tried That Didn't Work", USENIX PEPR 2025 (talk abstract).
- **URLs:** https://engineering.fb.com/2024/08/27/security/privacy-aware-infrastructure-purpose-limitation-meta/ ,
  https://engineering.fb.com/2025/07/23/security/policy-zones-meta-purpose-limitation-batch-processing-systems/ ,
  https://engineering.fb.com/2025/01/22/security/how-meta-discovers-data-flows-via-lineage-at-scale/ ,
  https://www.usenix.org/conference/pepr25/presentation/marsala
- **What it does:** Runtime information-flow control for purpose limitation. "The restrictions on downstream data must be
  equal to or more restrictive than those of the upstream source from which the data originates." It covers tables, stream
  processing and AI training: annotations are inferred "from upstream data dependencies" and applied to "downstream
  dependent models or assets".
- **Results (self-reported, not independently evaluated):**
  - "propagate and enforce privacy annotations across millions of daily data flows per day, performing trillions of user
    consent checks per hour"
  - "Analyzing the processing of tens of millions of data flows per day across hundreds of thousands of unique queries"
  - "achieving 10x improvements in computational efficiency"
- **Closest to (c):** the lineage post combines static analysis, which can give "false positives from unexecuted code", with
  runtime "Privacy Probes". It does distinguish evidence quality.
- **Not covered in the posts:** (d) replay of past decisions after revocation, (e) free-text purpose mapping or an honesty
  check. The posts mention an ML classifier for finding data assets, not for purposes. Not an open or local system.
- **Overlap to admit:** **propagating purpose restrictions to derived tables and models, with real blocking, already runs in
  production.**

### 1.13 Data Use Ontology (DUO) and DUOS (2021). DUO: VERIFIED. DUOS: ABSTRACT-ONLY

- **Citations:**
  - Jonathan Lawson, Moran N. Cabili, et al. (57 authors per Crossref). "The Data Use Ontology to streamline responsible
    access to human biomedical datasets." Cell Genomics, Nov 2021. DOI 10.1016/j.xgen.2021.100028.
  - Cabili MN, Lawson J, Saltzman A, Rushton G, O'Rourke P, Wilbanks J, Rodriguez LL, Nyronen T, Courtot M, Donnelly S,
    Philippakis AA. "Empirical validation of an automated approach to data use oversight." Cell Genomics, Nov 2021.
    DOI 10.1016/j.xgen.2021.100031.
- **URLs:** https://pmc.ncbi.nlm.nih.gov/articles/PMC8591903 ; the DUOS abstract was read through the Europe PMC API
  (record PMC9903839).
- **What it does:** Machine-readable codes for permitted uses of biomedical datasets. DUOS matches access requests to them.
- **Results:**
  - "Over 200,000 datasets worldwide have been annotated using the Data Use Ontology"
  - "We were able to structure 118/123 of the evaluated DULs (96%) and 52/52 (100%) of research proposals using DUO
    terminology, and we find that DUOS' automated data access adjudication in all cases agreed with the DAC manual review."
- **Not covered:** (b), (c), (d); (e) no language-model mapping described. It acts at the access request, not after derivation.
- **Extension:** Harshvardhan J. Pandit, Beatriz Esteves. "Enhancing Data Use Ontology (DUO) for Health-Data Sharing by
  Extending it with ODRL and DPV", Semantic Web journal manuscript, https://www.semantic-web-journal.net/system/files/swj3583.pdf .
  It expresses DUO conditions as ODRL permissions and prohibitions and matches requests to them.

### 1.14 Two 2026 works very close to DataGuard

**(i) Purpose Persistence in AI Data Pipelines. VERIFIED**

- **Citation:** Jaimin Suketu Patel. "Purpose Persistence in AI Data Pipelines: Preserving Data-Use Constraints Across
  Derived Data, Embeddings, and AI Models." International Journal of Computer Applications 187(147), October 2026.
- **URL:** https://ijcaonline.org/archives/volume187/number147/patel-ijca-2026-a4d73c7a8926.pdf
- **What it does:** Carries purpose, allowed and restricted uses and provenance through derived data, embeddings, training
  and output, with pass / review / blocked gates. "In cases where multiple inputs were used to derive an object, the result
  object was given the most restrictive condition". It uses the term "purpose drift".
- **Results:** a simulation on "117 internally generated cases". Model training: "104 passes, 8 cases that require review and
  5 blocks." No accuracy against independent ground truth and no external data. Its "retention" scores (88-98) are the
  author's own metric; do not compare them with DataGuard's numbers.
- **Not covered:** (c), (d) hashed evidence or replay after revocation, (e).

**(ii) Data-Purpose Laundering Prevention. VERIFIED (individual Internet-Draft, not peer reviewed, not an IETF standard)**

- **Citation:** S. Das. "Data-Purpose Laundering Prevention: Execution-Finality for Preventing Cross-Domain Data Reuse."
  draft-das-purpose-execution-finality-03, 12 September 2026.
- **URL:** https://www.ietf.org/archive/id/draft-das-purpose-execution-finality-03.txt
- **What it does:** Withholds the effect of a request until it is checked against trusted binding records. "A self-asserted
  string is evidence of intent, not proof of authority". Restrictions follow derived values through source lineage.
- **Closest to (c):** the stated rule is "provenance required but unavailable -> deny / remain non-effective". The draft
  admits its own reference implementation does not yet meet it: stripping the lineage field "results in EFFECTUATED".
- **Closest to (d):** a "hash-chained, HMAC-authenticated decision log", plus rejection when the binding state was revoked
  after validation. Its "replay" means blocking replay *attacks*, not re-evaluating old decisions.
- **Results (author's own):** "88 automated Python tests, 19 deterministic conformance vectors" and "2,000 seeded adversarial
  mutation trials ... all denied as expected". The draft calls its latency figures "a local Python microbenchmark".
- **Useful caution for (b):** on combining datasets, "There is no universal rule that can safely be reduced to simple set
  intersection."
- **Not covered:** (e) language models; re-evaluation of past decisions after revocation.

---

## 2. Supporting works (short)

| Work | Status | Why it matters |
|---|---|---|
| Harkous et al., "Polisis", USENIX Security 2018. https://www.usenix.org/system/files/conference/usenixsecurity18/sec18-harkous.pdf | VERIFIED | Domain language model "built with 130K privacy policies"; "we can achieve an accuracy of 88.4%" on assigning privacy icons. Classifies policy text, including purpose labels; does not govern datasets. |
| Andow et al., "Actions Speak Louder than Words ... PoliCheck", USENIX Security 2020. https://www.usenix.org/system/files/sec20-andow.pdf | VERIFIED | "13,796 applications ... up to 42.4% of applications either incorrectly disclose or omit disclosing their privacy-sensitive data flows." Compares declaration with behaviour by entity and data type; purpose is not in its model. |
| Cory et al., "Word-level Annotation of GDPR Transparency Compliance in Privacy Policies using Large Language Models", arXiv:2503.10727, accepted to PoPETs 2026(1). https://arxiv.org/abs/2503.10727 | ABSTRACT-ONLY | LLM annotation over "21 GDPR-derived transparency requirements", "200 manually annotated policies", seven LLMs compared. Works on policy documents, not on data operations. |
| Pandey, Jain, Chen, Maple, "Local Allow, Global Deny", accepted at IEEE TPS 2026, arXiv:2610.27620. https://arxiv.org/pdf/2610.27620 | VERIFIED (abstract and results sections) | Shows limits of checking one action at a time: relational purpose violations "become visible only under cross-execution monitoring". DataGuard also judges one operation at a time, so this limit probably applies to it. |
| Cao et al., "Authorization Drift in LLM Agents", arXiv:2611.09113. https://arxiv.org/pdf/2611.09113 | VERIFIED (abstract and definitions) | 648-sample benchmark; frontier-capable models show "drift rates of 0.43 to 0.61". Includes purpose limitation as a violation label. About agents, not dataset lineage. |
| Daga, Gangemi, Motta, "Reasoning with data flows and policy propagation rules", Semantic Web, DOI 10.3233/SW-170266. Read through the OpenAlex API record | ABSTRACT-ONLY | Which licence policies propagate from sources to outputs, using rules per data-flow relation. Shows that not every policy should propagate through every step. |

### Governance tools and vocabularies: what do they propagate?

- **OpenLineage** (docs v1.56.0, VERIFIED: https://openlineage.io/docs/spec/facets/). Events describe jobs, runs, inputs and
  outputs, extended with "facets", including custom ones. No purpose check is described on the page read. DataGuard could
  consume OpenLineage events as *observed* lineage. Marquez: not checked.
- **DataHub Glossary Term Propagation** (docs v1.10.0, VERIFIED:
  https://docs.datahub.com/docs/automations/glossary-term-propagation). "Automatically propagate Glossary Terms to all
  downstream lineage assets & sibling assets"; public beta in DataHub Cloud. Asset-level propagation is limited to datasets
  and excludes "Charts, Dashboards, Data Pipelines, Data Tasks". It propagates labels; no purpose decision is described.
- **Microsoft Fabric / Power BI sensitivity labels** (VERIFIED:
  https://learn.microsoft.com/en-us/fabric/governance/service-security-sensitivity-label-downstream-inheritance).
  "Downstream inheritance never overwrites a label with a less restrictive label", but it "is limited to 80 items". This is
  sensitivity, not purpose.
- **W3C community group Data Privacy Vocabulary (DPV) 2.0, purposes module** (VERIFIED:
  https://www.w3.org/community/reports/dpvcg/CG-FINAL-dpv-20240801/modules/purposes.html). A purpose taxonomy; no enforcement.
  It is a Community Group report, **not** a W3C Recommendation. Good candidate for DataGuard's purpose names.

---

## 3. Comparison matrix

From the texts read only. "no" means not described there; "unknown" means the text read was not enough to judge.

| Work | Purpose policy | Propagation through derived data | Observed vs declared lineage | Free-text purpose understanding | Declared-purpose honesty check | Replay after revocation | Open / local |
|---|---|---|---|---|---|---|---|
| Hippocratic DB 2002 | yes | no | no | no | no | no | unknown |
| PBAC (Byun & Li) | yes | no | no | no | partial (purpose from roles) | no | unknown |
| Data-Purpose Algebra 2007 | yes | yes | unknown | unknown | unknown | unknown | unknown |
| Grok / Legalease 2014 | yes | yes | partial (label confidence) | no | no | no | no (internal to Bing) |
| Thoth 2016 | no | yes | partial (observes only) | no | no | no | unknown |
| Riverbed 2019 | no | yes | partial (observes only) | no | no | partial (re-tainting) | unknown |
| Data Capsule 2019 | partial | yes | no | no | no | no | unknown |
| PrivGuard 2022 | yes | yes | no (analyses the program) | no | no | no | unknown |
| PurPliance 2021 | partial (from policy text) | no | no | yes | yes | no | unknown |
| Zhang et al. 2019 | yes | partial | no | no | no | no | unknown |
| Dr.Aid 2021 | partial (obligations) | yes | partial (recorded traces) | no | no | no | yes (source on GitHub) |
| Meta Policy Zones 2024-25 | yes | yes | partial (static + runtime signals) | no | no | unknown | no |
| DUO / DUOS 2021 | yes | no | no | no | no | no | yes (DUOS described as open source) |
| Patel 2026 | yes | yes (simulated) | no | no | no | no | unknown |
| Das draft 2026 | yes | yes | partial (missing provenance = deny) | no | partial (does not trust the string) | partial (revoked state rejected) | yes (reference code linked) |
| **DataGuard (as described in the brief)** | yes | yes | yes | yes (advisory) | yes (advisory, metadata only) | yes | yes |

The DataGuard row repeats the project's own description. It was not tested for these notes.

---

## 4. Honest gap statements

1. **The combination is the contribution, not the parts.** Allowed/forbidden purposes (PBAC), propagation of purposes over
   provenance (Data-Purpose Algebra, Zhang et al., Policy Zones, Patel) and declared-versus-actual purpose (PurPliance) all
   exist already. None of the texts read describes all of (a)-(e) together. This comes from 13 web searches, so write
   "to the best of our knowledge", never "the first".

2. **Strongest gap: evidence quality as a condition for PASS.** Grok ranks violations by confidence, and Meta merges static
   and runtime signals. The Das draft states that an effect must not happen when required provenance is missing, but reports that its reference code does not yet
   enforce it. No kept work was found to separate *declared* from *observed* lineage and refuse a PASS on declared lineage
   alone. The nearest rival is the Das draft; cite it next to this claim.

3. **Second gap: re-judging past decisions after revocation.** Riverbed relabels or deletes live data, and the Das draft
   rejects stale authorisations. Re-running a stored, hashed decision under the revoked policy to show what is now invalid
   was not found in the texts read.

4. **Third gap: small local encoders on operation-level purpose text, limited to making decisions stricter.** Existing
   language work targets privacy-policy documents and mobile apps. Data Capsule calls some purposes "almost impossible to
   formalize", which motivates an advisory layer. Two cautions: PurPliance has a far stronger evaluation, and DataGuard's
   check sees only behaviour *metadata*, so a requester who falsifies both purpose and metadata can still pass it.

5. **Where earlier systems are clearly stronger:**
   - **Scale:** Grok processed over 77 thousand jobs a day; Meta reports tens of millions of data flows a day. DataGuard is a
     small prototype on small examples.
   - **Enforcement:** Thoth (kernel), Riverbed (runtime plus attestation), PrivGuard (static analysis plus trusted hardware)
     and Policy Zones (runtime blocking) stop bad flows. DataGuard issues a verdict and evidence.
   - **Evaluation:** PurPliance studied 23.1k apps; DUOS was compared with real committee decisions.
   - **Deployment:** Grok ran in Bing, Policy Zones runs at Meta, and DUO annotates over 200,000 datasets.
   - **Precision:** DataGuard's intersection/union rule is conservative and can over-restrict. Meta names this "label creep"
     and built a reclassification process for it.

## 5. Safe and unsafe wording for the documentation

| Unsafe | Safe |
|---|---|
| "First system to propagate purpose through lineage" | "Applies known purpose propagation, and adds a rule that declared-only lineage cannot pass" |
| "Ensures GDPR compliance" | "Supports checking of purpose limitation, GDPR Art. 5(1)(b)" |
| "Detects lying users" | "Flags operations whose metadata does not fit the declared purpose" |
| "W3C standard purposes (DPV)" | "Purpose terms can be mapped to DPV, a W3C Community Group vocabulary" |

## 6. Not confirmed

- Full text of Data-Purpose Algebra (2007) and of the DUOS paper; Daga et al. beyond the abstract.
- Workshop venue of Data Capsule; peer-reviewed venue of Zhang et al.
- Whether code is public for the works marked "unknown" under Open / local.
- Rainer Mühlhoff and Hannah Ruschemeier's work on purpose limitation for AI models appeared in searches (IJLIT,
  https://academic.oup.com/ijlit/article/8121663), but the page blocked access. Authors, title and claims: not confirmed.
