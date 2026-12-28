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
font(S["Heading 1"], "Arial Black", 25, False); space(S["Heading 1"], 0, 8, 0.95, True)
font(S["Heading 2"], "Arial Black", 13, False); space(S["Heading 2"], 14, 5, 1.0, True)
font(S["Title"], "Arial Black", 58, False, W); space(S["Title"], 0, 6, 0.9)
b = S["Title"].element.pPr.find(qn("w:pBdr"))
if b is not None: S["Title"].element.pPr.remove(b)
font(S["Caption"], "Arial", 9, True, G); space(S["Caption"], 5, 12)
font(S["List Bullet"], "Arial", 10.5); space(S["List Bullet"], 0, 4, 1.15)
for name, f, size, bold, color, sp in (("Say", "Arial", 12.5, True, W, (0, 0, 1.2)), ("Mono", "Consolas", 9, None, K, (0, 0, 1.25)),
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
    p = doc.add_paragraph(style="Heading 1"); p.paragraph_format.page_break_before = True
    pb = el("w:pBdr"); pb.append(el("w:top", val="single", sz=96, space=10, color=K)); p._p.get_or_add_pPr().append(pb)
    if n: r = p.add_run(f"{n}  "); r.font.color.rgb = rgb(O)
    p.add_run(title); HEADINGS.append((n, title))
def h2(t, new_page=False): doc.add_heading(t, 2).paragraph_format.page_break_before = new_page
def say(t):
    """The black plate: the one sentence to say out loud."""
    tb = doc.add_table(1, 2); grid(tb, (24, WIDTH - 24), 150); a, c = tb.rows[0].cells
    shade(a, O); shade(c, K)
    for x in (a, c): margins(x, 130, 150, 130, 150)
    a.paragraphs[0].style = S["Say"]; r = a.paragraphs[0].add_run("SAY"); r.font.name = "Arial Black"; r.font.color.rgb = rgb(K); r.font.size = Pt(12)
    c.paragraphs[0].style = S["Say"]; c.paragraphs[0].add_run(t); gap(5)
def gap(pt):
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = Pt(pt)
FIG = 0
def figure(name, caption, alt, width=WIDTH, max_h=None):
    global FIG
    FIG += 1
    p = doc.add_paragraph(); p.paragraph_format.keep_with_next = True; p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
    pic = p.add_run().add_picture(str(HERE / "diagrams" / f"{name}.png"), width=Mm(width))
    d = pic._inline.docPr; d.set("descr", alt); d.set("name", f"Figure {FIG}"); FIGURES.append((FIG, caption))
    c = doc.add_paragraph(style="Caption"); c._p.append(el("w:bookmarkStart", id=str(200 + FIG), name=f"fig{FIG}")); r = c.add_run("Figure "); r.font.color.rgb = rgb(O)
    field(c, " SEQ Figure \\* ARABIC ", str(FIG), color=rgb(O)); c.add_run("  " + caption); c._p.append(el("w:bookmarkEnd", id=str(200 + FIG)))
def table(head, rows, widths, mono=()):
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
cover("Architecture", size=30, color=O, name="Arial Black", after=16)
cover("How a limit written once on a dataset reaches everything made from it, and how each decision can be checked again.", size=14, after=60)
cover("Version 4  /  December 2026  /  Research prototype", size=10, color="AEADA8")

# ---------------------------------------------------------------- body section
sec = doc.add_section(WD_SECTION.NEW_PAGE)
sec.left_margin = sec.right_margin = Mm(18); sec.top_margin, sec.bottom_margin = Mm(22), Mm(20); sec.header_distance, sec.footer_distance = Mm(9), Mm(9)
sec.header.is_linked_to_previous = sec.footer.is_linked_to_previous = False
hp = sec.header.paragraphs[0]; r = hp.add_run("DATAGUARD"); r.font.name = "Arial Black"; r.font.size = Pt(8); r = hp.add_run("   Architecture"); r.font.size = Pt(8); r.font.color.rgb = rgb(G)
fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT; field(fp, " PAGE ", "2", size=Pt(9), bold=True)
last = doc.paragraphs[-1] if doc.paragraphs else None

p = doc.add_paragraph(); r = p.add_run("Contents"); r.font.name = "Arial Black"; r.font.size = Pt(25); p.paragraph_format.space_after = Pt(10)
CONTENTS_AT = p

# ---------------------------------------------------------------- 1
chapter(1, "The whole system")
say("Data goes in at the top, follows one orange line through eleven stages, and comes out as a decision with proof.")
figure("01_system", "The whole system on one page. Follow the numbers.", "Four inputs lead into eleven numbered stages, from ingest to evidence, then to four results used by the web interface and the command line", 158)
first = text("DataGuard answers one question: **is a report, model or segment used for a purpose that its source data allows?** The difficulty is distance. The limit is written on the first dataset, and the output is made several steps later by someone who never saw it.")
first.paragraph_format.page_break_before = True
text("The design has three ideas. Each one has its own chapter.")
table(("Idea", "What it means", "Where"), [
    ("The limit travels", "Every derived asset inherits the strictest mix of the limits of its parents.", "Chapter 6"),
    ("No proof, no PASS", "A step that was only declared, not seen running, cannot be approved.", "Chapter 5"),
    ("The AI can only be stricter", "Local models read what exact rules cannot. They may turn PASS into WARN, and nothing else.", "Chapter 8")], (44, 104, 26))
h2("The three answers")
table(("Answer", "Meaning", "What happens to the output"), [
    ("PASS", "The purpose is approved by every source, and every step was observed.", "Written"),
    ("WARN", "Something is unknown, undeclared or doubtful. A person has to look.", "Written, and marked for review"),
    ("FAIL", "A source forbids this purpose, or this column.", "Written in audit mode. Withheld in gate mode")], (24, 96, 54))
h2("How to read the diagrams")
bullets("**Orange** always means a restriction, or the path that the text is following.", "**White box**: this is where the decision is made. **Dotted border**: the AI, which is optional.", "**Solid line**: seen while the code was running. **Dashed line**: somebody declared it.", "PASS is solid white, WARN is hatched, FAIL is solid orange. They can be told apart without colour.")

# ---------------------------------------------------------------- 2
chapter(2, "Where it runs")
say("Everything stays on one machine. The only thing that ever comes from the network is the AI models, once, when you ask for them.")
figure("02_boundaries", "Trust boundaries. The thick frame is the edge of your machine.", "Browser, local server, command line, engine, run folders and AI models inside one machine; other web sites are refused; Hugging Face is used once to download models", 156)
h2("How the local server protects itself")
table(("Risk", "Protection"), [
    ("Someone else on the network", "The server listens on 127.0.0.1 only. There is no login: it is meant for one person on their own machine."),
    ("Another web site in the same browser", "Requests with an unknown Host name are refused. Every request that changes something needs an `X-DataGuard` header, which another site cannot send."),
    ("A file name or purpose that contains HTML", "The page writes text as text, never as HTML, and a content security policy blocks outside scripts."),
    ("A very large file", "Uploads stop at 50 MB."),
    ("A changed AI model", "Each model file is compared with a fixed SHA-256 every time it is loaded. A different file is refused.")], (58, 116))

# ---------------------------------------------------------------- 3
chapter(3, "How the code is divided")
say("One package, one responsibility. A package may use what is below it and never what is above it.")
figure("03_layers", "Fourteen packages and the command line, in five layers.", "Five layers named Enter, Organise, Judge, Observe and Share, each with its packages and their size in lines", 160)
table(("Package", "Responsibility", "Main files"), [
    ("gui", "Local server and the page", "`server.py`, `static/`"), ("cli", "Commands. `app.py` only calls it", "`cli.py`"),
    ("workspace", "Run folders, dataset bundles, policy what-if", "`runs.py`, `bundles.py`, `policy_lab.py`"), ("evaluation", "Rule evaluation and AI evaluation", "`heldout.py`, `ai_evaluation.py`"),
    ("pipeline", "Calls the stages in order and records the trace", "`runner.py`, `trace.py`"), ("propagation", "Limits per asset, and the rules that decide", "`taint.py`, `detector.py`"),
    ("ai", "Three model tasks and the rule that bounds them", "`reviewer.py`, `fusion.py`"), ("enforcement", "Audit, or withhold the output of a FAIL", "`gate.py`"),
    ("evidence", "Evidence files, replay, reports", "`records.py`, `reports.py`"), ("detection", "The first checker and simple baselines, for comparison", "`direct.py`, `baselines.py`"),
    ("operations", "Clean, run, and track the columns read", "`executor.py`, `tracked_frame.py`"), ("lineage", "Runtime events, matching, the graph", "`recorder.py`, `correlation.py`, `graph.py`"),
    ("ingestion", "Read CSV, Parquet and JSON within limits", "`input_loader.py`"), ("policy", "Load and check the manifest and the policy", "`manifest.py`, `policy.py`"), ("core", "Hashing, JSON, settings", "`utils.py`, `env.py`")], (30, 78, 66))
h2("Proof that the layers hold")
text("The matrix below was read from the import statements in the code. Every mark is under the diagonal, so there is an order in which no package needs a later one, and there are no circular imports.")
figure("04_dependencies", "Who imports whom. Read a row to see what a package needs.", "Matrix of fifteen parts; all import counts are below the diagonal", 132)

# ---------------------------------------------------------------- 4
chapter(4, "One run, step by step")
say("First the work is done and watched. Then it is judged. The judge never sees the rows.")
figure("05_sequence", "One run started from the browser. Time goes down.", "Sequence between browser, server, pipeline, recorder, rules and AI: preflight, run, observation of each operation, decision for each operation, and loading the result", 150)
h2("The eleven stages", True)
table(("Stage", "What happens", "Written to the run folder"), [
    ("1  Ingest", "Parse the file, hash it, read its columns", "`input_meta.json`, no values"), ("2  Register", "Tie the manifest to the hash of this file", "`config/`, `registry.json`"),
    ("3  Clean", "Remove duplicates, fill gaps", "Nothing"), ("4  Features", "Each operation reads its columns through a tracked view", "`observations.jsonl`"),
    ("5  Execute", "Compute the report, model or segment", "`observations.jsonl`"), ("6  Lineage", "Build the graph and label each link observed or declared", "`graphs/lineage.json`"),
    ("7  Propagate", "Push the limits to every derived asset", "Shown in `trace.json`"), ("8  Decide", "The rules give PASS, WARN or FAIL", "`reports/`"),
    ("9  AI review", "Optional second reader", "Beside the decision"), ("10  Gate", "Record, or withhold the output of a FAIL", "`processed/`, unless withheld"), ("11  Evidence", "Hash the inputs and the result", "`evidence/<operation>.json`")], (30, 84, 60))
text("Stages 4 and 5 repeat for each operation, and so do stages 8 to 11. A demo run with five operations records 35 steps. `trace.json` holds these steps for the interface to play back. No decision reads it.")
h2("What stays on disk")
bullets("By default no row of the input is stored: only column names, hashes, counts and aggregate results.", "Keeping the input and the cleaned table is an explicit choice for each run.", "If an operation crashes, the run continues. That operation has no output and its result is WARN or FAIL, never PASS.")

# ---------------------------------------------------------------- 5
chapter(5, "Seen, or only told")
say("Not having seen something is never a yes.")
text("Lineage usually comes from what people write down. DataGuard keeps two kinds apart: a link is **observed** when the code ran behind an instrumented boundary, and **declared** when somebody only said that it happens.")
figure("06_observed", "How a step earns the label observed, and what it changes.", "A step runs behind a boundary, its columns are noted, its events are matched by a ladder of four keys, and only strong matches can lead to PASS", 168)
h2("Why the matching never guesses")
text("Events and operations are matched by the strongest key available. The search stops at the first key that matches. If that key points to more than one candidate, none is chosen and the status is ambiguous, which leads to WARN. Names that are merely similar are never matched.")
h2("What the boundary cannot see")
text("It is not a tracer. Code that does not pass through the boundary is invisible, and that is exactly why missing observation leads to WARN and not to PASS.")

# ---------------------------------------------------------------- 6
chapter(6, "How a limit travels")
say("A child takes the strictest mix of its parents. It can never become looser on the way down.")
figure("08_propagation", "Joining two sources: approvals shrink, limits add up.", "Support tickets and a customer survey are joined; only research stays allowed, and all forbidden uses and restricted columns are kept", 160)
table(("Part of the limit", "How it is combined", "Why"), [
    ("Allowed uses", "Intersection", "A use needs the approval of every source"), ("Forbidden uses and keywords", "Union", "One source is enough to forbid"),
    ("Restricted columns", "Union, keeping the stricter decision", "A restriction on one source still holds after a join"), ("Lineage strength", "The weakest link", "One declared step makes the path declared"), ("Unknown parent", "The child is unknown", "What cannot be traced cannot be approved")], (50, 58, 66))
text("Each asset gets one record that is written once and never changed. It lists the origins, the parents, the policy versions and a hash of its own content.")
h2("The same idea in a real run", True)
figure("07_real_run", "Run ai-demo: one source, five operations, 17 assets.", "Real lineage graph with five operations: one PASS, three WARN and one FAIL; one WARN was raised by the AI", 172)
text("Two rows deserve attention. **Ad click model** fails because of a rule written on the first dataset, two steps away. **Ad campaign audience** passed the exact rules, because its stated purpose uses approved words, and the AI asked for a second look.")

# ---------------------------------------------------------------- 7
chapter(7, "How a decision is made")
say("Every check runs, and the strictest answer wins.")
figure("09_rule_board", "The rule board. One filled square is enough to set the answer.", "Twelve checks in three groups, purpose, columns and lineage, each marked as leading to PASS, WARN or FAIL", 134)
text("Only one check can produce PASS: the purpose is approved by every source. It wins only when no other check has anything to say. This is why a clean PASS is rare and means something.")
h2("How a purpose is recognised")
bullets("The text is normalised: lower case, no punctuation, simple plurals removed.", "It must equal an approved use, a forbidden use, or a listed wording of one. There is no fuzzy match.", "A forbidden keyword such as `advertis` or `sell` is enough to forbid.", "Any other wording is unknown, which means WARN. This is the gap that the AI layer helps with.")
h2("Known gap")
text("A restricted column that is used only as the target of a model is not reported by rule R4.")

# ---------------------------------------------------------------- 8
chapter(8, "What the AI does")
say("The rules decide. The AI is a second reader that may ask a person to look.")
figure("10_ai_layer", "Three questions, two small models, one limited way out.", "Three lanes: purpose text, names and column names go to MiniLM and NLI models; concerns enter a fusion step that takes the stricter of rules and WARN", 160)
table(("Question", "Example", "If the answer is bad"), [
    ("What does this purpose mean?", "“package user details for third party purchase” reads as selling customer profiles", "Concern"), ("Does the work fit the words?", "Purpose “support analytics”, output “ad campaign audience”", "Concern"),
    ("Is a personal column undeclared?", "A column “age” that the manifest does not list as sensitive", "A note to the data owner, never a change")], (50, 84, 40))
h2("The limit on the AI", True)
figure("11_fusion", "Twelve situations. The AI changes the answer in one.", "Grid of rule decisions against AI mode and concern; only PASS with a concern in guarded mode changes, to WARN", 168)
text("This limit is one small file, `ai/fusion.py`, and a test checks every combination of rule decision, AI answer and mode. The models return numbers, not text, so there is no prompt to attack and no sentence to invent.")
h2("What was measured")
table(("Test", "Result"), [
    ("Right use ranked first, paraphrased purposes", "85 of 96. The earlier model: 72 of 96. Word overlap: 18 of 96"), ("Gives an answer instead of abstaining", "63 of 120, of which 60 right"),
    ("Forbidden phrase read as allowed", "3 of 48. This is why the AI may not approve"), ("Approved words on forbidden work, readable names", "Rules let 16 of 16 pass. With the AI, 0 of 16"), ("The same with all names hidden", "0 of 16 pass, but honest work also goes to a person: 16 of 16")], (74, 100))
text("The phrases were written by an LLM assistant for this project, and the samples are small. The numbers compare methods. They do not predict accuracy on real data.")

# ---------------------------------------------------------------- 9
chapter(9, "The proof that is kept")
say("Each decision is saved with everything it was based on, so it can be judged again, even under a new policy.")
figure("12_evidence", "Inside one evidence file, and the three things you can do with it.", "Evidence file with eight inputs under one SHA-256 and the AI review beside it; it can be replayed, compared with today, or tested under a changed policy", 142)
h2("The gate")
table(("Mode", "PASS or WARN", "FAIL"), [("Audit, the default", "Output written", "Output written, decision recorded"), ("Gate", "Output written", "Output not written")], (50, 56, 68))
text("The gate acts after the work has been computed, inside this program only. It is an output filter, not access control: a copy made elsewhere is not stopped.")
h2("What the hash proves")
text("SHA-256 shows that a file changed after it was written. It does not show who wrote it, because the evidence is not signed.")

# ---------------------------------------------------------------- 10
chapter(10, "The interface")
say("Three screens: check, result, and how it was decided. Everything technical is behind one button.")
figure("13_screen", "The result screen: the data on the left, every use on the right, one answer and one reason each.", "Result screen of the web interface with one source box connected to five uses", 172)
table(("Screen", "What it is for"), [("Check", "Pick the data and press one button. Options stay folded"), ("Result", "One sentence for the whole run, then one line for each use. Open a line to see why, or to disagree"), ("How it was decided", "The graph, played back in five moments instead of 35 steps"), ("Technical", "Every step, policy changes, the AI layer, measurements")], (46, 128))
text("The page is plain JavaScript modules with no build step and no outside files. It uses the same engine as the command line.")
h2("The calls behind it", True)
table(("Call", "Purpose"), [("GET /api/state", "Bundles, saved runs, whether the models are installed"), ("POST /api/preflight", "Check the input without running"), ("POST /api/runs", "Run the pipeline"), ("GET /api/runs/{id}", "Load a run and replay its evidence"), ("POST /api/runs/{id}/review", "Save a person’s answer"), ("POST /api/runs/{id}/whatif", "Judge again under a draft policy"), ("GET /api/runs/{id}/download/{kind}", "Evidence, observations or summary"), ("DELETE /api/runs/{id}", "Delete one run folder"), ("GET /api/evaluation", "Measured results")], (76, 98), mono=(0,))

# ---------------------------------------------------------------- 11
chapter(11, "Why it is built this way")
say("Every choice bought something and cost something.")
table(("Decision", "What it gives", "What it costs"), [
    ("Unobserved lineage cannot PASS", "Wrong approvals fell from 48 to 0 of 301 synthetic bad cases", "84% of the 360 test cases go to a person, up from 70%"),
    ("Exact matching in the rules", "Repeatable, explainable, easy to replay", "New wordings are unknown until somebody adds them"),
    ("AI limited to WARN", "A wrong model cannot approve or block anything", "A correct suggestion still needs a person"),
    ("Small local models", "Offline, no row leaves the machine, fixed by hash", "Weaker than a large model, and mainly English"),
    ("AI review outside the sealed hash", "Rule decisions replay on a machine without models", "The AI part is stored but not replayed"),
    ("Strictest mix, never looser", "A limit cannot be lost by a join", "A harmless average keeps every limit of its source"),
    ("Files instead of a database", "A run is one folder that can be read, copied or deleted", "Not made for many users at the same time")], (50, 64, 60))
h2("What this version does not do")
bullets("No real pipeline was tested. The cases are synthetic, and rules and cases share an author.", "Each operation is judged alone. Misuse spread over several harmless steps is not seen.", "Someone who falsifies both the purpose and the names can get past the AI.", "It does not parse SQL, read streams, sign evidence or control access.", "It is not a legal compliance tool.")
h2("Where to extend it")
table(("To add", "Change"), [("A dataset", "A new folder in `config/bundles/` with a manifest, a policy and operations"), ("A wording", "One line in `policy.yaml`. The policy lab shows the effect first"), ("A kind of operation", "`operations/spec.py` and `operations/executor.py`. Unknown kinds never PASS"), ("A rule", "`propagation/detector.py`, with its severity"), ("An AI question", "A module in `ai/`, called by `reviewer.py`. The limit in `fusion.py` stays")], (46, 128))

# ---------------------------------------------------------------- 12
chapter(12, "Explain it in five minutes")
say("Six pictures and one live demo, in this order. One sentence each.")
table(("Show", "Say"), [
    ("Figure 1", "“You bring data and its rules. It follows the orange line and gives a decision with proof.”"),
    ("Figure 7", "“When two sources are joined, approvals shrink and limits add up.”"),
    ("Figure 8", "“This is a real run. The orange bar was written once, and it is on every box.”"),
    ("Figure 6", "“We approve only what we saw running. If we were only told, a person looks.”"),
    ("Figure 11", "“Twelve situations, and the AI changes one. It can ask, it cannot approve.”"),
    ("Figure 12", "“Every decision is a file that can be judged again, even after the policy changes.”"),
    ("Live demo", "`python app.py gui`, press **Check it**, open **campaign audience**, then **See how it was decided**")], (34, 140))
h2("Questions you may be asked")
table(("Question", "Short answer"), [
    ("Is the AI making the decision?", "No. The rules decide first. The AI can only turn a PASS into a WARN."),
    ("What if the AI is wrong?", "A person reads one more case. If the models are missing, the rules work alone and the run says so."),
    ("Does my data leave the machine?", "No. The models run locally and never receive a row."),
    ("Why so many WARN answers?", "Because it refuses to approve what it did not observe. That is the price of no wrong approvals in the tests."),
    ("Can someone cheat it?", "Yes, with a false purpose and false names together. It raises the effort. It is not a security control."),
    ("How accurate is it in real life?", "Not known. It was tested on synthetic cases only.")], (58, 116))
h2("Commands")
for l in ("python app.py gui", "python app.py run --bundle support_ai_demo --ai guarded", "python app.py ai-eval", "python -m pytest -q"): text(l, "Mono")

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
p = doc.add_paragraph(); r = p.add_run("Diagrams"); r.font.name = "Arial Black"; r.font.size = Pt(13); p.paragraph_format.space_before = Pt(24); anchor._p.addnext(p._p); anchor = p
for n, caption in FIGURES: entry("FigureList", n, caption, f"fig{n}", PAGES.get(f"fig{n}", ""), False)
cp = doc.core_properties; cp.title, cp.subject, cp.author, cp.keywords, cp.comments = "DataGuard: Architecture", "Architecture documentation", "DataGuard project", "purpose limitation, lineage, policy", ""
doc.save(HERE / "DataGuard_Architecture.docx"); print("saved,", FIG, "figures")
