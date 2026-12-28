"""Build DataGuard_Architecture.docx from the text below and the PNGs in diagrams/.

    pip install python-docx
    python docs/architecture/build_document.py [contents.json]

contents.json (optional) maps heading text to page number, so that the contents list is filled in before Word updates it.
"""
import json, sys
from pathlib import Path
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
PAGES = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else {}
K, W, O, G, P = "0C0C0C", "F1F0EC", "FF4D1C", "5B5A56", "DCDBD6"
WIDTH = 174  # mm of text width
doc = Document()
HEADINGS, FIGURES = [], []


def rgb(h): return RGBColor.from_string(h)
def el(tag, **a):
    e = OxmlElement(tag)
    for k, v in a.items(): e.set(qn("w:" + k), str(v))
    return e
def font(style, name, size, bold=None, color=K):
    f = style.font; f.name, f.size, f.bold, f.color.rgb = name, Pt(size), bold, rgb(color)
    rf = style.element.get_or_add_rPr().get_or_add_rFonts()
    for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"): rf.attrib.pop(qn("w:" + a), None)
    for a in ("ascii", "hAnsi", "cs", "eastAsia"): rf.set(qn("w:" + a), name)
def space(style, before, after, line=1.0, keep=False):
    p = style.paragraph_format; p.space_before, p.space_after, p.line_spacing, p.keep_with_next = Pt(before), Pt(after), line, keep
def shade(cell, fill): cell._tc.get_or_add_tcPr().append(el("w:shd", val="clear", color="auto", fill=fill))
def borders(cell, **sides):
    b = el("w:tcBorders")
    for s in ("top", "left", "bottom", "right"):
        if s in sides: size, color = sides[s]; b.append(el("w:" + s, val="single" if size else "nil", sz=size * 8, space=0, color=color))
    cell._tc.get_or_add_tcPr().append(b)
def margins(cell, top=80, left=140, bottom=80, right=140):
    m = el("w:tcMar")
    for s, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)): m.append(el("w:" + s, w=v, type="dxa"))
    cell._tc.get_or_add_tcPr().append(m)
def grid(t, widths, indent=100):
    t.autofit = False; t.alignment = WD_TABLE_ALIGNMENT.LEFT
    pr = t._tbl.tblPr; pr.append(el("w:tblInd", w=indent, type="dxa"))
    for i, w in enumerate(widths):
        t.columns[i].width = Mm(w)
        for c in t.columns[i].cells: c.width = Mm(w)
def field(par, code, cached="1", **style):
    for kind in ("begin", None, "separate", "text", "end"):
        r = par.add_run()
        for k, v in style.items(): setattr(r.font, k, v) if k != "color" else setattr(r.font.color, "rgb", v)
        if kind is None: t = el("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = code; r._r.append(t)
        elif kind == "text": r.text = cached
        else: r._r.append(el("w:fldChar", fldCharType=kind))


# ---------------------------------------------------------------- styles
S = doc.styles
font(S["Normal"], "Arial", 10.5); space(S["Normal"], 0, 7, 1.18)
font(S["Heading 1"], "Arial Black", 22, False); space(S["Heading 1"], 0, 8, 0.95, True)
font(S["Heading 2"], "Arial Black", 13, False); space(S["Heading 2"], 14, 5, 1.0, True)
font(S["Title"], "Arial Black", 58, False, W); space(S["Title"], 0, 6, 0.9)
b = S["Title"].element.pPr.find(qn("w:pBdr"))
if b is not None: S["Title"].element.pPr.remove(b)
font(S["Caption"], "Arial", 9, True, G); space(S["Caption"], 5, 12)
font(S["List Bullet"], "Arial", 10.5); space(S["List Bullet"], 0, 4, 1.15)
for name, f, size, bold, color, sp in (("Mono", "Consolas", 9, None, K, (0, 0, 1.25)),
                                       ("Cell", "Arial", 9, None, K, (0, 0, 1.12)), ("Contents", "Arial", 11.5, True, K, (0, 6, 1.0)), ("FigureList", "Arial", 9.5, None, K, (0, 3, 1.0))):
    st = S.add_style(name, WD_STYLE_TYPE.PARAGRAPH); st.base_style = S["Normal"]; font(st, f, size, bold, color); space(st, *sp)


# ---------------------------------------------------------------- blocks
def text(t, style=None, into=None, color=None):
    p = (into or doc).add_paragraph(style=style)
    for i, part in enumerate(t.split("`")):
        for j, seg in enumerate(part.split("**")):
            if not seg: continue
            r = p.add_run(seg)
            if i % 2: r.font.name = "Consolas"; r._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Consolas"); r.font.size = Pt((9.5 if style is None else 8.5))
            if j % 2: r.bold = True
            if color: r.font.color.rgb = rgb(color)
    return p
def bullets(*items):
    for i in items: text(i, "List Bullet")
def chapter(n, title):
    global SECTION
    SECTION = 0
    p = doc.add_paragraph(style="Heading 1"); p.paragraph_format.page_break_before = True
    pb = el("w:pBdr"); pb.append(el("w:top", val="single", sz=96, space=10, color=K)); p._p.get_or_add_pPr().append(pb)
    if n: r = p.add_run(f"{n}  "); r.font.color.rgb = rgb(O)
    p.add_run(title); HEADINGS.append((n, title))
def h2(t, new_page=False):
    global SECTION
    SECTION += 1
    doc.add_heading(f"{HEADINGS[-1][0]}.{SECTION}  {t}", 2).paragraph_format.page_break_before = new_page
def gap(pt):
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = Pt(pt)
FIG = TAB = SECTION = 0
def figure(name, caption, alt, width=WIDTH, max_h=None):
    global FIG
    FIG += 1
    p = doc.add_paragraph(); p.paragraph_format.keep_with_next = True; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
    pic = p.add_run().add_picture(str(HERE / "diagrams" / f"{name}.png"), width=Mm(width))
    d = pic._inline.docPr; d.set("descr", alt); d.set("name", f"Figure {FIG}"); FIGURES.append((FIG, caption))
    c = doc.add_paragraph(style="Caption"); c._p.append(el("w:bookmarkStart", id=str(200 + FIG), name=f"fig{FIG}")); r = c.add_run("Figure "); r.font.color.rgb = rgb(O)
    field(c, " SEQ Figure \\* ARABIC ", str(FIG), color=rgb(O)); c.add_run("  " + caption); c._p.append(el("w:bookmarkEnd", id=str(200 + FIG)))
def table(caption, head, rows, widths, mono=()):
    global TAB
    TAB += 1
    c = doc.add_paragraph(style="Caption"); c.paragraph_format.keep_with_next = True; c.paragraph_format.space_before, c.paragraph_format.space_after = Pt(6), Pt(4)
    r = c.add_run("Table "); r.font.color.rgb = rgb(O); field(c, " SEQ Table \\* ARABIC ", str(TAB), color=rgb(O)); c.add_run("  " + caption)
    t = doc.add_table(1, len(head)); grid(t, widths)
    for c, h in zip(t.rows[0].cells, head):
        shade(c, K); margins(c, 70, 100, 70, 100); c.paragraphs[0].style = S["Cell"]; r = c.paragraphs[0].add_run(h); r.bold = True; r.font.color.rgb = rgb(W)
    t.rows[0]._tr.get_or_add_trPr().append(el("w:tblHeader"))
    for row in rows:
        cells = t.add_row().cells; t.rows[-1]._tr.get_or_add_trPr().append(el("w:cantSplit"))
        for i, (c, v) in enumerate(zip(cells, row)):
            c.width = Mm(widths[i]); margins(c, 60, 100, 60, 100); borders(c, bottom=(1, K))
            fill = {"PASS": "FFFFFF", "WARN": K, "FAIL": O}.get(v)
            c._tc.remove(c.paragraphs[0]._p)
            p = text(f"`{v}`" if i in mono else v, "Cell", c, W if v == "WARN" else None)
            if fill: shade(c, fill)
            if fill or i == 0 and i not in mono:
                for r in p.runs: r.bold = True
    gap(9)


# ---------------------------------------------------------------- cover
sec = doc.sections[0]; sec.page_width, sec.page_height = Mm(210), Mm(297)
for m in ("left_margin", "right_margin", "top_margin", "bottom_margin", "header_distance", "footer_distance"): setattr(sec, m, Mm(0))
t = doc.add_table(1, 1); grid(t, (210,), 0); t.rows[0].height = Mm(295); t.rows[0]._tr.get_or_add_trPr().find(qn("w:trHeight")).set(qn("w:hRule"), "exact")
c = t.rows[0].cells[0]; shade(c, K); margins(c, 0, 0, 0, 0)
p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
pic = p.add_run().add_picture(str(HERE / "diagrams" / "00_cover.png"), width=Mm(210)); pic._inline.docPr.set("descr", "A source dataset whose limit, drawn as an orange bar, is carried through every derived asset until a gate stops one of them")
def cover(txt, style=None, size=None, color=W, name=None, before=0, after=6):
    p = c.add_paragraph(style=style); p.paragraph_format.left_indent = Mm(18); p.paragraph_format.right_indent = Mm(18); p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
    r = p.add_run(txt); r.font.color.rgb = rgb(color)
    if size: r.font.size = Pt(size)
    if name: r.font.name = name
cover("DataGuard", "Title", before=40)
cover("Architecture Documentation", size=26, color=O, name="Arial Black", after=16)
cover("Verification of purpose limitation across data lineage, with observed evidence, bounded AI review and reproducible decisions", size=14, after=60)
cover("Version 4  |  28 December 2026  |  Research prototype", size=10, color="AEADA8")

# ---------------------------------------------------------------- body section
sec = doc.add_section(WD_SECTION.NEW_PAGE)
sec.left_margin = sec.right_margin = Mm(18); sec.top_margin, sec.bottom_margin = Mm(22), Mm(20); sec.header_distance, sec.footer_distance = Mm(9), Mm(9)
sec.header.is_linked_to_previous = sec.footer.is_linked_to_previous = False
hp = sec.header.paragraphs[0]; r = hp.add_run("DATAGUARD"); r.font.name = "Arial Black"; r.font.size = Pt(8); r = hp.add_run("   Architecture Documentation"); r.font.size = Pt(8); r.font.color.rgb = rgb(G)
fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT; field(fp, " PAGE ", "2", size=Pt(9), bold=True)
last = doc.paragraphs[-1] if doc.paragraphs else None

p = doc.add_paragraph(); r = p.add_run("Contents"); r.font.name = "Arial Black"; r.font.size = Pt(25); p.paragraph_format.space_after = Pt(10)
CONTENTS_AT = p

# ---------------------------------------------------------------- 1
chapter(1, "Introduction")
h2("Purpose of this document")
text("This document describes the architecture of DataGuard, version 4. It covers the components of the system, the interactions between them, the rules by which decisions are made, the evidence that is stored, and the reasons for the main design decisions. It is intended for reviewers, researchers and developers.")
h2("Problem statement")
text("A dataset is collected for specific purposes. When it is transformed, the resulting features, models and reports no longer refer to the original restrictions, and an output can be used for a purpose that its source data does not permit. The principle concerned is purpose limitation, as stated in Article 5(1)(b) of the General Data Protection Regulation (GDPR).")
text("DataGuard addresses the following question: **is a derived output used for a purpose that is permitted by every dataset from which it was produced?**")
h2("Scope")
text("DataGuard is a research prototype that runs on a single machine. It evaluates operations on tabular data (CSV, Parquet and JSON) against a policy provided by the data owner. It supports the assessment of purpose limitation. It does not determine legal compliance and does not control access to data.")
h2("Terms")
table("Terms used in this document", ("Term", "Definition"), [
    ("Asset", "A dataset or anything derived from it, such as a feature table, a model, a report or a segment"),
    ("Manifest", "A file that states what a dataset was collected for and lists its sensitive columns"),
    ("Policy", "The approved uses, forbidden uses, forbidden keywords and restricted columns of a dataset"),
    ("Operation", "A computation on a dataset, together with its declared purpose"),
    ("Lineage", "The directed acyclic graph that links each asset to the assets it was derived from"),
    ("Observed / declared", "A lineage link confirmed by run-time events / a link stated only in metadata"),
    ("Evidence", "The stored inputs and result of a decision, protected by a SHA-256 hash"),
    ("Replay", "The re-evaluation of a stored decision from its evidence")], (40, 134))
h2("Diagram conventions")
bullets("Orange marks a restriction or the main processing path.", "In the system and component diagrams, a white box on a dark background marks the decision component. A dotted border marks the AI component, which is optional.", "In lineage diagrams, a solid line is an observed link and a dashed line is a declared link.", "PASS is shown in white, WARN is hatched and FAIL is orange, so that the results remain distinguishable without colour.")

# ---------------------------------------------------------------- 2
chapter(2, "System Overview")
text("DataGuard receives a dataset, a manifest, a policy and a list of operations. It processes them in eleven stages and produces a decision, an explanation, the output of the operation and an evidence file. Figure 1 shows the complete system.")
figure("01_system", "System overview", "Four inputs lead into eleven numbered stages, from ingest to evidence, then to four results used by the web interface and the command line", 150)
h2("Design principles", True)
table("Design principles", ("Principle", "Description", "Chapter"), [
    ("Restriction propagation", "Each derived asset inherits the combined restrictions of all its parents.", "7"),
    ("Observation-gated approval", "An operation whose lineage was declared but not observed at run time cannot receive PASS.", "6"),
    ("Bounded AI", "Local language models review what exact rules cannot interpret. They can change PASS to WARN and have no other effect on the decision.", "9"),
    ("Reproducible decisions", "Each decision is stored with its inputs and can be re-evaluated later, including under a revised policy.", "10")], (48, 108, 18))
h2("Decision outcomes")
table("Decision outcomes", ("Outcome", "Meaning", "Effect on the output"), [
    ("PASS", "The declared purpose is approved by every source, and the lineage of the operation was observed.", "Written"),
    ("WARN", "Information is missing, unknown, undeclared or doubtful. Human review is required.", "Written and marked for review"),
    ("FAIL", "The purpose or a column in use is forbidden by at least one source.", "Written in audit mode, withheld in gate mode")], (24, 96, 54))

# ---------------------------------------------------------------- 3
chapter(3, "Deployment and Trust Boundaries")
text("All components run on the user’s machine. The only external connection is the one-time download of the AI models, which is started by an explicit command. Figure 2 shows the components and the trust boundary, and Table 4 lists the security measures.")
figure("02_boundaries", "Deployment and trust boundaries", "Browser, local server, command line, engine, run folders and AI models inside one machine; other web sites are rejected; Hugging Face is used once to download models", 150)
h2("Security measures of the local server")
table("Threats and countermeasures", ("Threat", "Countermeasure"), [
    ("Access from the network", "The server listens on 127.0.0.1 only. There is no authentication, because the system is designed for a single local user."),
    ("Requests from other web sites", "Requests with an unknown Host name are rejected. Requests that change data require an `X-DataGuard` header, which other sites cannot send."),
    ("Script injection through names or purposes", "Values are inserted as text and never as HTML. A content security policy blocks external scripts."),
    ("Oversized files", "Uploads are limited to 50 MB."),
    ("Modified AI models", "Each model file is verified against a fixed SHA-256 value whenever it is loaded.")], (58, 116))

# ---------------------------------------------------------------- 4
chapter(4, "Component Architecture")
text("The code is organised as one Python package, `dataguard`, with fourteen sub-packages and a command-line module. Each sub-package has a single responsibility. The sub-packages form five layers, and dependencies point only downwards or stay within a layer, as shown in Figure 3.")
figure("03_layers", "Component layers", "Five layers named Interface, Control, Decision, Execution and Base, each with its packages and their size in lines", 160)
h2("Component responsibilities", True)
table("Components and their responsibilities", ("Component", "Responsibility", "Main files"), [
    ("gui", "Local web server and user interface", "`server.py`, `static/`"), ("cli", "Command-line interface, started through `app.py`", "`cli.py`"),
    ("workspace", "Run folders, dataset bundles and policy what-if analysis", "`runs.py`, `bundles.py`, `policy_lab.py`"), ("evaluation", "Evaluation of the rules and of the AI component", "`heldout.py`, `ai_evaluation.py`"),
    ("pipeline", "Execution of the stages and recording of the trace", "`runner.py`, `trace.py`"), ("propagation", "Restrictions of each asset and the decision rules", "`taint.py`, `detector.py`"),
    ("ai", "Three model tasks and the bounded combination with the rules", "`reviewer.py`, `fusion.py`"), ("enforcement", "Audit mode and gate mode", "`gate.py`"),
    ("evidence", "Evidence files, replay and reports", "`records.py`, `reports.py`"), ("detection", "Direct checker and baselines used for comparison", "`direct.py`, `baselines.py`"),
    ("operations", "Cleaning, execution and column tracking", "`executor.py`, `tracked_frame.py`"), ("lineage", "Run-time events, event matching and the lineage graph", "`recorder.py`, `correlation.py`, `graph.py`"),
    ("ingestion", "Reading of CSV, Parquet and JSON within size limits", "`input_loader.py`"), ("policy", "Loading and validation of the manifest and the policy", "`manifest.py`, `policy.py`"), ("core", "Hashing, JSON handling and settings", "`utils.py`, `env.py`")], (30, 78, 66))
h2("Dependency analysis", True)
text("Figure 4 was generated from the import statements of the source code. All dependencies lie below the diagonal. The components can therefore be ordered so that none depends on a later one, which shows that there are no cyclic imports between them.")
figure("04_dependencies", "Dependency matrix of the components", "Matrix of fifteen parts; all import counts are below the diagonal", 150)

# ---------------------------------------------------------------- 5
chapter(5, "Processing Pipeline")
text("A run has two phases. In the first phase, the operations are executed and observed. In the second phase, each operation is evaluated against the policy. The decision rules and the AI component receive metadata only and no data rows. Figure 5 shows the interactions between the components.")
figure("05_sequence", "Sequence of a run started from the web interface", "Sequence between browser, server, pipeline, recorder, rules and AI: preflight, run, observation of each operation, decision for each operation, and loading the result", 144)
h2("Processing stages", True)
table("Processing stages and stored results", ("Stage", "Description", "Stored in the run folder"), [
    ("1  Ingest", "Parse the file, compute its hash and read its columns", "`input_meta.json`, without values"), ("2  Register", "Bind the manifest to the hash of the file", "`config/`, `registry.json`"),
    ("3  Clean", "Remove duplicates and fill missing values", "Not stored by default"), ("4  Features", "Read the columns of each operation through a tracked view", "`observations.jsonl`"),
    ("5  Execute", "Compute the report, model or segment", "`observations.jsonl`"), ("6  Lineage", "Build the graph and label each link as observed or declared", "`graphs/lineage.json`"),
    ("7  Propagate", "Pass the restrictions to every derived asset", "Summary in `trace.json`"), ("8  Decide", "Evaluate the rules: PASS, WARN or FAIL", "`reports/`"),
    ("9  AI review", "Perform the optional second review", "Stored with the decision"), ("10  Gate", "Record the result, or withhold the output of a FAIL", "`processed/`, unless withheld"), ("11  Evidence", "Compute the hash of the inputs and the result", "`evidence/<operation>.json`")], (30, 84, 60))
text("Stages 4 and 5 are repeated for each operation, as are stages 8 to 11. A run with five operations therefore records 35 steps. The file `trace.json` contains these steps for display in the interface and has no influence on the decisions.")
h2("Data retention")
bullets("By default, no input row is stored. The run folder contains column names, hashes, counts and aggregate results.", "Storing the input and the cleaned table requires an explicit option for each run.", "If an operation fails, the run continues. The failed operation produces no output and receives WARN or FAIL, never PASS.")

# ---------------------------------------------------------------- 6
chapter(6, "Lineage Observation")
text("Lineage information often originates from documentation and may be incomplete. DataGuard therefore distinguishes two types of link. A link is **observed** if the code was executed inside an instrumented boundary and its events were matched to the operation. A link is **declared** if it was stated only in metadata. Figure 6 shows the classification and its effect on the decision.")
figure("06_observed", "Classification of lineage as observed or declared", "A step is executed inside a boundary, its columns are tracked, its events are matched by a sequence of four keys, and only strong matches can lead to PASS", 164)
h2("Event matching")
text("Events are matched to operations by the strongest available key, and the search ends at the first key that applies. If this key identifies more than one candidate, no candidate is selected, the match is recorded as ambiguous and the operation cannot receive PASS. Similarity between names is not used.")
h2("Limits of observation")
text("The instrumented boundary is not a general tracing mechanism. Code that is executed outside it is not visible to the system. For this reason, missing observation leads to WARN.")

# ---------------------------------------------------------------- 7
chapter(7, "Policy Propagation")
text("Each derived asset receives a policy that combines the policies of all its parents. The combination is monotonic: restrictions can be kept or added along the lineage, but never removed. Figure 7 gives an example, and Table 7 lists the combination rules.")
figure("08_propagation", "Combination of two source policies", "Support tickets and a customer survey are joined; only research stays allowed, and all forbidden uses and restricted columns are kept", 156)
table("Combination rules", ("Policy element", "Combination", "Rationale"), [
    ("Allowed uses", "Intersection", "A use requires the approval of every source"), ("Forbidden uses and keywords", "Union", "A prohibition by one source is sufficient"),
    ("Restricted columns", "Union, with the stricter decision", "A restriction remains valid after a join"), ("Lineage quality", "Weakest link", "One declared link makes the path declared"), ("Unknown parent", "Asset becomes unknown", "An untraceable asset cannot be approved")], (50, 58, 66))
text("The result is stored as one immutable record for each asset. The record contains the origins, the parents, the policy versions and a hash of its content.")
h2("Example from a recorded run", True)
text("Figure 8 shows the lineage graph of the recorded run `ai-demo`, which applies five operations to one synthetic dataset.")
figure("07_real_run", "Lineage graph of the recorded run ai-demo", "Real lineage graph with five operations: one PASS, three WARN and one FAIL; one WARN was raised by the AI", 172)
text("Two operations illustrate the approach. The **ad click model** receives FAIL because of a restriction that was defined on the source dataset and inherited through the intermediate assets. The **ad campaign audience** satisfies the exact rules, because its declared purpose uses approved wording, but the AI review detects that its names indicate advertising and changes the result to WARN.")

# ---------------------------------------------------------------- 8
chapter(8, "Decision Rules")
text("The rules compare the declared purpose, the columns in use and the lineage of an operation with the combined policy. All rules are evaluated, and the strictest result determines the decision. Figure 9 lists the conditions with their rule identifiers.")
figure("09_rule_board", "Decision rules and their results", "Twelve conditions in three groups, purpose, columns and lineage, each marked as leading to PASS, WARN or FAIL", 128)
text("Rule R2, approval of the purpose by every source, is the only rule that results in PASS. It determines the decision only if no other rule reports a WARN or a FAIL.")
h2("Purpose matching")
bullets("The text is normalised: it is converted to lower case, and punctuation and simple plural endings are removed.", "The normalised text must equal an approved use, a forbidden use or one of their listed wordings. Approximate matching is not applied.", "A forbidden keyword, for example `advertis` or `sell`, is sufficient for FAIL.", "Any other wording is unknown and results in WARN. The AI review described in Chapter 9 addresses these cases.")

# ---------------------------------------------------------------- 9
chapter(9, "AI Review Component")
text("Exact rules cannot interpret new wording, and they cannot detect an approved purpose that is declared for a different activity. The AI component addresses both cases with two pretrained language models that run locally. It is optional and performs the three tasks shown in Figure 10.")
figure("10_ai_layer", "Tasks and models of the AI review", "Three lanes: purpose text, names and column names go to MiniLM and NLI models; concerns enter a fusion step that takes the stricter of rules and WARN", 152)
table("Tasks of the AI review", ("Task", "Example", "Effect of a finding"), [
    ("Purpose meaning", "“package user details for third party purchase” is interpreted as selling customer profiles", "Concern"), ("Consistency of purpose and names", "Declared purpose “support analytics”, output “ad campaign audience”", "Concern"),
    ("Undeclared personal columns", "Column “age”, not listed as sensitive in the manifest", "Notice to the data owner, no effect on the decision")], (50, 80, 44))
h2("Operating modes", True)
bullets("**Off:** the AI review is not performed.", "**Advisory:** the findings are recorded, and the decision of the rules is unchanged.", "**Guarded:** a concern changes PASS to WARN.")
h2("Bounded influence")
figure("11_fusion", "Combination of the rule decision and the AI review", "Grid of rule decisions against AI mode and concern; only PASS with a concern in guarded mode changes, to WARN", 164)
text("Figure 11 shows all combinations of rule decision, AI result and mode. The combination is implemented in a single module, `ai/fusion.py`, and an automated test verifies each case. The models return numerical scores and do not generate text. They are therefore not exposed to prompt injection and cannot produce invented statements.")
h2("Models")
table("Language models", ("Model", "Function", "Size", "Licence"), [
    ("all-MiniLM-L6-v2", "Sentence similarity", "about 87 MB", "Apache 2.0"), ("nli-MiniLM2-L6-H768", "Entailment between two sentences", "about 315 MB", "Apache 2.0")], (56, 62, 30, 26))
text("Neither model was trained or fine-tuned in this project. Only the confidence function and the decision thresholds were fitted, using separate development domains.")

# ---------------------------------------------------------------- 10
chapter(10, "Evidence and Replay")
text("For each operation, DataGuard stores an evidence file that contains the inputs and the result of the decision. The decision can therefore be verified later without access to the original data rows. Figure 12 shows the structure of the file and its three uses.")
figure("12_evidence", "Structure and use of an evidence file", "Evidence file with eight fields under one SHA-256 and the AI review beside it; it can be replayed, checked for validity, or evaluated under a changed policy", 136)
h2("Integrity")
text("The SHA-256 hash shows whether an evidence file was modified after it was written. It does not identify the author, because the evidence is not digitally signed.")
h2("Enforcement modes")
table("Enforcement modes", ("Mode", "PASS or WARN", "FAIL"), [("Audit (default)", "Output written", "Output written, decision recorded"), ("Gate", "Output written", "Output withheld")], (50, 56, 68))
text("The gate is applied after the computation and only within DataGuard. It filters outputs and does not replace access control.")

# ---------------------------------------------------------------- 11
chapter(11, "User Interface and API")
text("The web interface consists of three main screens. Technical details are available in a separate menu. The interface and the command line use the same engine. Figure 13 shows the result of the run `ai-demo`.")
figure("13_screen", "Result screen of the web interface", "Result screen of the web interface with one source box connected to five uses", 166)
table("Screens of the web interface", ("Screen", "Function"), [("Check", "Selection of the data and start of a run"), ("Result", "Summary of the run, and one decision with its reason for each operation. Reviewers can record their own assessment"), ("How it was decided", "Playback of the lineage graph in five steps"), ("Technical", "All processing steps, policy what-if analysis, AI component and evaluation results")], (46, 128))
h2("Application programming interface", True)
text("The interface communicates with the local server through the following endpoints.")
table("API endpoints", ("Endpoint", "Function"), [("GET /api/state", "List the bundles, the stored runs and the model status"), ("POST /api/preflight", "Validate the inputs without starting a run"), ("POST /api/runs", "Start a run"), ("GET /api/runs/{id}", "Load a run and replay its evidence"), ("POST /api/runs/{id}/review", "Store the assessment of a reviewer"), ("POST /api/runs/{id}/whatif", "Evaluate a run under a draft policy"), ("GET /api/runs/{id}/download/{kind}", "Download evidence, observations or a summary"), ("DELETE /api/runs/{id}", "Delete a run folder"), ("GET /api/evaluation", "Return the evaluation results")], (76, 98), mono=(0,))

# ---------------------------------------------------------------- 12
chapter(12, "Evaluation")
text("The rules and the AI component were evaluated separately. The method and the complete results are given in the research document, `docs/RESEARCH.md`.")
h2("Decision rules")
text("The rules were tested on 360 synthetic cases in 15 families. In 301 of these cases, PASS is an incorrect decision. Four baselines were evaluated on the same cases.")
table("Results of the rule evaluation", ("Method", "Incorrect PASS (of 301)", "Accuracy", "Sent to review"), [
    ("Policy of the direct input only", "120", "0.47", "50%"), ("Lineage without a purpose check", "301", "0.16", "0%"), ("Nearest source without propagation", "72", "0.73", "64%"),
    ("Propagation without the observation requirement", "48", "0.87", "70%"), ("DataGuard", "0", "1.00", "84%")], (74, 42, 26, 32))
text("The comparison of the last two rows shows the effect of the observation requirement: incorrect approvals decrease from 48 to 0, while the share of cases sent to human review increases from 70% to 84%. The accuracy of 1.00 is to be read as a regression result, because the rules and the test cases have the same author.")
h2("AI component")
table("Results of the AI evaluation on four test domains", ("Measurement", "Result"), [
    ("Correct use ranked first for paraphrased purposes", "85 of 96. Previous model (WordLlama): 72 of 96. Word overlap: 18 of 96"), ("Purposes answered without abstention", "63 of 120, of which 60 correct"),
    ("Forbidden purpose interpreted as allowed", "3 of 48"), ("Forbidden activity under an approved purpose, readable names", "Incorrect PASS: 16 of 16 with rules only, 0 of 16 with the AI review"),
    ("Same condition, all names hidden", "Incorrect PASS: 0 of 16. All 16 legitimate operations are also sent to review")], (80, 94))
text("The phrases and labels of this benchmark were generated by a large language model without human annotation, and the samples are small. The results allow a comparison of methods. They do not predict accuracy on real data.")

# ---------------------------------------------------------------- 13
chapter(13, "Design Decisions and Limitations")
h2("Design decisions")
table("Design decisions, benefits and costs", ("Decision", "Benefit", "Cost"), [
    ("PASS requires observed lineage", "No incorrect approval in the 301 synthetic cases concerned", "More cases require human review"),
    ("Exact matching in the rules", "Decisions are reproducible and explainable", "New wording is unknown until it is added to the policy"),
    ("AI influence limited to WARN", "An incorrect model result can neither approve nor block an operation", "Correct suggestions also require human confirmation"),
    ("Small local models", "Offline operation, and no data row leaves the machine", "Lower language capability, mainly for English"),
    ("Separate hash for the AI review", "Rule decisions can be replayed without the models", "The AI review is stored but not replayed"),
    ("Monotonic propagation", "Restrictions cannot be lost through a join", "Aggregates keep all restrictions of their sources"),
    ("Files instead of a database", "Each run is a self-contained folder", "Not suitable for many concurrent users")], (50, 64, 60))
h2("Limitations")
bullets("The system was evaluated on synthetic cases only. It was not tested on a production pipeline, and no user study was conducted.", "Each operation is evaluated individually. Misuse that is distributed over several operations is not detected.", "The AI review can be circumvented if both the purpose and the names are falsified.", "A restricted column that is used only as the target of a model is not reported by rule R4.", "SQL parsing, streaming data, signed evidence and access control are not supported.")
h2("Extension points", True)
table("Extension points", ("Extension", "Required change"), [("New dataset", "A folder in `config/bundles/` with a manifest, a policy and operations"), ("New purpose wording", "An entry in `policy.yaml`. Its effect can be examined in advance in the policy lab"), ("New operation type", "`operations/spec.py` and `operations/executor.py`. Unknown types cannot receive PASS"), ("New rule", "`propagation/detector.py`, including its severity"), ("New AI task", "A module in `ai/` that is called by `reviewer.py`. The bound in `fusion.py` remains unchanged")], (46, 128))
h2("Future work")
bullets("Evaluation on an independent set of cases with purposes labelled by practitioners.", "Observed lineage from a production pipeline, for example through OpenLineage events.", "A reviewed reclassification step for outputs that no longer contain personal data.", "Digitally signed evidence, and rules that cover several operations.")

# ---------------------------------------------------------------- appendix
chapter("A", "Installation and References")
h2("Installation")
for l in ("python -m venv .venv", "source .venv/bin/activate", "pip install -r requirements.txt", "pip install -r requirements-ai.txt"): text(l, "Mono")
gap(8)
text("The second requirements file is needed only for the AI component.")
h2("Commands")
table("Main commands", ("Command", "Function"), [("python app.py gui", "Start the web interface at http://127.0.0.1:8600"), ("python app.py models pull", "Download the AI models once, about 400 MB"), ("python app.py run --bundle support_ai_demo --ai guarded", "Run the demonstration dataset with the AI review"),
    ("python app.py journal-eval", "Repeat the evaluation of the rules"), ("python app.py ai-eval", "Repeat the evaluation of the AI component"), ("python -m pytest -q", "Run the automated tests")], (100, 74), mono=(0,))
h2("Related project documents")
table("Related project documents", ("Document", "Content"), [("docs/RESEARCH.md", "Methodology, related work, research gap, contribution and threats to validity"), ("docs/AI_LAYER.md", "Detailed description of the AI component"), ("results/ai_evaluation/report.md", "Complete results of the AI evaluation"), ("CHANGELOG.md", "Changes between versions")], (72, 102), mono=(0,))
h2("References")
for r in ("Regulation (EU) 2016/679 (General Data Protection Regulation), Article 5(1)(b).", "sentence-transformers/all-MiniLM-L6-v2. Hugging Face model repository.", "cross-encoder/nli-MiniLM2-L6-H768. Hugging Face model repository."): bullets(r)

# ---------------------------------------------------------------- contents, filled last
anchor = CONTENTS_AT
def entry(style, number, title, mark, page, rule):
    global anchor
    p = doc.add_paragraph(style=style); p.paragraph_format.tab_stops.add_tab_stop(Mm(12)); p.paragraph_format.tab_stops.add_tab_stop(Mm(WIDTH), 2)
    if rule:
        pb = el("w:pBdr"); pb.append(el("w:bottom", val="single", sz=8, space=4, color=K)); pb.append(el("w:between", val="single", sz=8, space=4, color=K))
        p._p.get_or_add_pPr().insert_element_before(pb, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc")
    link = el("w:hyperlink", anchor=mark)
    for txt, color in ((f"{number}\t", O), (title, K)):
        r = p.add_run(txt); r.font.color.rgb = rgb(color); r.bold = True if color == O or rule else None; link.append(r._r)
    p._p.append(link); p.add_run("\t"); field(p, f" PAGEREF {mark} \\h ", str(page)); anchor._p.addnext(p._p); anchor = p
for i, (n, title) in enumerate(HEADINGS):
    head = next(p for p in doc.paragraphs if p.style.name == "Heading 1" and p.text.endswith(title)); bid = str(100 + i)
    head._p.insert(1, el("w:bookmarkStart", id=bid, name=f"ch{n}")); head._p.append(el("w:bookmarkEnd", id=bid))
    entry("Contents", n, title, f"ch{n}", PAGES.get(f"ch{n}", ""), True)
p = doc.add_paragraph(); r = p.add_run("List of figures"); r.font.name = "Arial Black"; r.font.size = Pt(13); p.paragraph_format.space_before = Pt(24); anchor._p.addnext(p._p); anchor = p
for n, caption in FIGURES: entry("FigureList", n, caption, f"fig{n}", PAGES.get(f"fig{n}", ""), False)
cp = doc.core_properties; cp.title, cp.subject, cp.author, cp.keywords, cp.comments = "DataGuard: Architecture Documentation", "Architecture documentation", "DataGuard project", "purpose limitation, lineage, policy", ""
doc.save(HERE / "DataGuard_Architecture.docx"); print("saved,", FIG, "figures")
