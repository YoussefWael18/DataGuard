"""Draw the architecture diagrams as SVG files in diagrams/.

    python app.py run --bundle support_ai_demo --ai guarded --run-id ai-demo     # the run shown in diagram 7
    python docs/architecture/draw_diagrams.py

The dependency matrix is read from the import statements and the lineage graph from the run folder. The PNG files used by the
Word document were exported from these SVG files with a browser, using the Archivo font in dataguard/gui/static.
"""
import ast, collections, json, pathlib
from html import escape as E

OUT = pathlib.Path(__file__).resolve().parent / "diagrams"
ROOT = pathlib.Path(__file__).resolve().parents[2]


def imports():
    """How many import statements in each part of dataguard/ point at each other part."""
    base, found = ROOT / "dataguard", collections.defaultdict(collections.Counter)
    for path in base.rglob("*.py"):
        parts = path.relative_to(base).with_suffix("").parts
        module, part = ("dataguard", *parts), parts[0]
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level: continue
            start = module[:len(module) - node.level]
            for target in ([start + tuple(node.module.split("."))] if node.module else [start + (a.name,) for a in node.names]):
                if len(target) > 1 and target[1] != part: found[part][target[1]] += 1
    return found


def run_data(run=ROOT / "outputs" / "runs" / "ai-demo"):
    graph, results = (json.loads((run / p).read_text("utf-8")) for p in ("graphs/lineage.json", "reports/results_full.json"))
    return {**graph, "final": {r["operation_id"]: r["decision"] for r in results}, "rules": {r["operation_id"]: r["rule_decision"] for r in results}}


RUN, DEP = run_data(), imports()
K,P,W,O,G,D="#0c0c0c","#dcdbd6","#f4f3ef","#ff4d1c","#6b6a65","#aeada8"
F="Archivo, 'Arial Black', Arial, sans-serif"; M="'JetBrains Mono', Consolas, 'DejaVu Sans Mono', monospace"
class Fig:
    def __init__(s,name,w,h,dark,alt): s.n,s.w,s.h,s.dark,s.alt=name,w,h,dark,alt; s.bg=K if dark else P; s.fg=W if dark else K; s.dim=D if dark else G; s.b=[]
    def raw(s,x): s.b.append(x)
    def t(s,x,y,txt,size=20,w=500,c=None,a="start",mono=False,mx=None):
        s.raw(f'<text x="{x}" y="{y}" font-family="{M if mono else F}" font-size="{size}" font-weight="{w}" fill="{c or s.fg}" text-anchor="{a}"'+(f' data-mx="{mx}"' if mx else "")+f'>{E(txt)}</text>')
    def r(s,x,y,w,h,fill="none",st=None,sw=4,dash=None): s.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"'+(f' stroke="{st}" stroke-width="{sw}"' if st else "")+(f' stroke-dasharray="{dash}"' if dash else "")+"/>")
    def box(s,x,y,w,h,title,lines=(),mono=None,k="n",num=None,ts=25):
        sty={"n":("#1b1b1b" if s.dark else W,s.fg,s.fg),"inv":(s.fg,s.fg,s.bg),"hot":(O,O,K),"ai":("#1b1b1b" if s.dark else W,s.fg,s.fg),"t":("#1b1b1b" if s.dark else W,s.fg,s.fg)}[k]
        s.r(x,y,w,h,sty[0],sty[1],4,"4 8" if k=="ai" else None)
        if k=="t": s.r(x-2,y-2,16,h+4,O)
        px=x+(30 if k=="t" else 20)
        ty=y+38
        if num is not None:
            s.r(x,y,54,46,O); s.t(x+27,y+33,str(num),26,900,K,"middle"); s.t(x+66,ty-4,title,ts,800,sty[2],mx=w-78); ty+=6
        else: s.t(px,ty,title,ts,800,sty[2],mx=w-(px-x)-12)
        for l in lines: ty+=28; s.t(px,ty,l,20,500,sty[2],mx=w-(px-x)-10)
        if mono: s.t(px,y+h-18,mono,18,500,sty[2] if k in("hot","inv") else s.dim,mono=True,mx=w-(px-x)-10)
    def line(s,pts,c=None,w=5,dash=None,head=True):
        c=c or s.fg; pts=[list(p) for p in pts]
        if head:
            (x1,y1),(x2,y2)=pts[-2],pts[-1]; dx,dy=(x2>x1)-(x2<x1),(y2>y1)-(y2<y1); h=w*2.6+4
            s.raw(f'<path d="M{x2} {y2}L{x2-dx*h-dy*h*.6:.1f} {y2-dy*h-dx*h*.6:.1f}L{x2-dx*h+dy*h*.6:.1f} {y2-dy*h+dx*h*.6:.1f}Z" fill="{c}"/>'); pts[-1]=[x2-dx*h*.8,y2-dy*h*.8]
        s.raw(f'<path d="M'+"L".join(f"{x:.1f} {y:.1f}" for x,y in pts)+f'" fill="none" stroke="{c}" stroke-width="{w}" stroke-linejoin="miter"'+(f' stroke-dasharray="{dash}"' if dash else "")+"/>")
    def tag(s,x,y,txt,fill=None,c=None,size=20):
        w=len(txt)*size*.68+24; s.r(x,y,w,size+16,fill or s.fg); s.t(x+w/2,y+size+4,txt,size,900,c or s.bg,"middle",mx=w-8); return w
    def save(s):
        (OUT/f"{s.n}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s.w} {s.h}" width="{s.w}" height="{s.h}" role="img" aria-label="{E(s.alt)}"><rect width="{s.w}" height="{s.h}" fill="{s.bg}"/>\n'+"\n".join(s.b)+"\n</svg>\n","utf-8")
def stamp(f,x,y,d,w=110,h=40):
    if d=="PASS": f.r(x,y,w,h,W,K if not f.dark else W,4); c=K
    elif d=="WARN":
        f.raw(f'<defs><pattern id="ht{x}{y}" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="10" height="10" fill="{K}"/><rect width="4" height="10" fill="{W}"/></pattern></defs>')
        f.r(x,y,w,h,f"url(#ht{x}{y})",W if f.dark else K,4); f.r(x+15,y+4,w-30,h-8,K); c=W
    else: f.r(x,y,w,h,O,O,4); c=K
    f.t(x+w/2,y+h/2+8,d,21 if w>=100 else 18,900,c,"middle")

# 1 ------------------------------------------------------------------ overview
f=Fig("01_system",1200,1530,True,"The whole system: four inputs, eleven numbered stages in one winding path, and the results")
f.tag(40,36,"INPUTS")
for i,(a,b) in enumerate([("Dataset",("CSV, Parquet","or JSON")),("Manifest",("Purpose of the","collection")),("Policy",("Wordings and","restricted columns")),("Operations",("Computation and","declared purpose"))]): f.box(40+i*284,88,268,120,a,b)
for i in range(4): f.line([(174+i*284,210),(174+i*284,244)],w=4,head=False)
f.line([(174,244),(1026,244)],w=4,head=False); f.line([(174,244),(174,322)],w=5)
f.tag(40,268,"THE ENGINE",O,K) if False else None
f.t(1160,290,"Processing order, stages 1 to 11",22,700,O,"end")
bw,bh=250,170; xs=[50,337,624,911]; ys=[322,560,798]
st=[(1,"Ingest",("Read and hash","the file"),"ingestion/"),(2,"Register",("Bind the policy to","the file hash"),"policy/"),(3,"Clean",("Remove duplicates,","fill missing values"),"operations/"),(4,"Features",("Record every","column read"),"operations/"),
    (5,"Execute",("Report, model","or segment"),"operations/"),(6,"Lineage",("Build the graph:","observed or declared"),"lineage/"),(7,"Propagate",("Pass restrictions","to derived assets"),"propagation/"),(8,"Decide",("Exact rules:","PASS, WARN, FAIL"),"propagation/"),
    (9,"AI review",("Second review,","can only be stricter"),"ai/"),(10,"Gate",("Record the result or","withhold the output"),"enforcement/"),(11,"Evidence",("Hash and store","for later replay"),"evidence/")]
pos=[(xs[i],ys[0]) for i in range(4)]+[(xs[3-i],ys[1]) for i in range(4)]+[(xs[i],ys[2]) for i in range(3)]
for a,b in zip(pos,pos[1:]):
    if a[1]==b[1]: s=1 if b[0]>a[0] else -1; f.line([(a[0]+(bw if s>0 else 0),a[1]+85),(b[0]+(0 if s>0 else bw),b[1]+85)],O,8)
    else: f.line([(a[0]+bw/2,a[1]+bh),(b[0]+bw/2,b[1])],O,8)
for (x,y),(n,a,b,m) in zip(pos,st): f.box(x,y,bw,bh,a,b,m,"inv" if n==8 else "ai" if n==9 else "n",n)
f.t(923,836,"Dotted = optional",20,600,D); f.t(923,866,"White = decision",20,600,D); f.t(923,896,"One package per",20,600,D); f.t(923,922,"responsibility",20,600,D)
f.line([(749,968),(749,1010),(600,1010),(600,1064)],O,8)
f.tag(40,1018,"OUTPUTS")
for i,(a,b,k) in enumerate([("Decision",("PASS, WARN","or FAIL"),"inv"),("Reason",("Rules that fired,","with explanation"),"n"),("Output",("Result file,","unless withheld"),"n"),("Evidence",("Supports replay and","policy comparison"),"t")]): f.box(40+i*284,1068,268,120,a,b,None,k)
for i in range(4): f.line([(174+i*284,1190),(174+i*284,1262)],w=4,head=False)
f.line([(174,1226),(1026,1226)],w=4,head=False)
f.tag(40,1206,"YOU USE") if False else None
f.box(40,1262,552,150,"Web interface",("Data selection, results and","playback of the decision"),"gui/   workspace/")
f.box(608,1262,552,150,"Command line",("Runs, evaluation, model checks,","start of the interface"),"app.py   cli.py")
f.t(40,1470,"pipeline/ calls the stages in this order. core/ provides hashing and settings to all packages.",20,500,D,mx=1120)
f.t(40,1500,"evaluation/ and detection/ support measurement and comparison; they are not part of a normal run.",20,500,D,mx=1120)
f.save()

# 2 ------------------------------------------------------------------ boundaries
f=Fig("02_boundaries",1200,1010,False,"Trust boundaries: everything runs on one machine, with one optional download")
f.r(40,70,850,900,W,K,10); f.tag(40,34,"LOCAL MACHINE",K,W,24)
f.box(80,130,340,140,"Browser",("Static page without","external resources"),"gui/static/")
f.box(510,130,340,140,"Local server",("127.0.0.1:8600 only.","Single user, no login"),"gui/server.py","inv")
f.line([(420,185),(510,185)],K,5); f.line([(510,225),(420,225)],K,5)
f.box(510,360,340,140,"Engine",("Rows held in memory,","not stored by default"),"pipeline/")
f.line([(680,270),(680,360)],K,5)
f.box(80,360,340,140,"Command line",("Same engine,","no server required"),"app.py"); f.line([(420,430),(510,430)],K,5)
f.box(80,590,340,150,"Run folders",("Hashes, lineage, decisions.","No data rows by default"),"outputs/runs/","t"); f.line([(595,500),(595,545),(250,545),(250,590)],K,5)
f.box(510,590,340,150,"AI models",("Verified against a fixed","SHA-256 at every load"),"models/","ai"); f.line([(740,590),(740,500)],K,5)
f.r(80,800,770,130,P,K,4); f.t(100,836,"Input of the AI component",24,800); f.t(100,868,"Purpose text, policy wordings, output names and column names.",20,mx=730); f.t(100,898,"Data rows are never passed. Any other type of input raises an error.",20,mx=730)
f.box(950,130,215,190,"Other sites",("Rejected: unknown","Host name or no","X-DataGuard"),None,"n"); f.line([(950,200),(866,200)],O,8,None,False); 
f.raw(f'<path d="M888 178L932 222M932 178L888 222" stroke="{O}" stroke-width="10"/>')
f.box(950,590,215,190,"Hugging Face",("One-time download:","models pull","About 400 MB"),None,"n"); f.line([(950,665),(850,665)],K,5,"12 8")
f.t(1057,840,"Only external",20,700,K,"middle"); f.t(1057,866,"connection",20,700,K,"middle")
f.save()

# 3 ------------------------------------------------------------------ layers
f=Fig("03_layers",1200,1000,True,"Packages in five layers; imports only go down")
L=[("INTERFACE",[("gui","274","Server and page"),("cli","235","Commands")]),("CONTROL",[("workspace","306","Runs, bundles, policy lab"),("evaluation","1,609","Measurements"),("pipeline","603","Stage control")]),
("DECISION",[("propagation","513","Limits and rules"),("ai","633","AI review"),("enforcement","28","Gate"),("evidence","260","Hash, replay"),("detection","254","Baselines")]),
("EXECUTION",[("operations","247","Execution, tracking"),("lineage","480","Events, graph"),("ingestion","239","File parsing")]),("BASE",[("policy","191","Manifest, wordings"),("core","92","Hashes, settings")])]
y=40
for li,(nm,ps) in enumerate(L):
    f.r(40,y,1120,158,"#1b1b1b",W,4); f.r(40,y,170,158,O if li==2 else W); f.t(125,y+88,nm,23,900,K,"middle",mx=162)
    w=(926-16*(len(ps)-1))/len(ps)
    for i,(p,n,d) in enumerate(ps):
        x=222+i*(w+16); f.r(x,y+14,w-4,130,W if p=="propagation" else K,W,4,"4 8" if p=="ai" else None); c=K if p=="propagation" else W
        f.t(x+14,y+52,p,22 if len(ps)==5 else 26,800,c,mx=w-22); f.t(x+14,y+84,d,17 if len(ps)==5 else 20,500,c,mx=w-20); f.t(x+14,y+122,n+" lines",18,500,c if p=="propagation" else D,mono=True)
    if li<4: f.line([(620,y+158),(620,y+186)],O,8)
    y+=186
f.t(40,y+22,"Sizes are lines of Python code. Imports point downwards or stay within a layer, never upwards.",20,500,D,mx=1120)
f.save()

# 4 ------------------------------------------------------------------ dependency matrix
order=["core","policy","ingestion","operations","lineage","propagation","detection","enforcement","evidence","ai","pipeline","workspace","evaluation","gui","cli"]
f=Fig("04_dependencies",1200,1230,False,"Dependency matrix of the 15 parts: every mark is below the diagonal, so there are no import cycles")
c0,x0,y0=60,250,210
for i,p in enumerate(order):
    f.t(x0-16,y0+i*c0+39,p,22,800,K,"end"); f.raw(f'<text transform="translate({x0+i*c0+39} {y0-14}) rotate(-60)" font-family="{F}" font-size="22" font-weight="800" fill="{K}">{p}</text>')
    for j,q in enumerate(order):
        n=DEP.get(p,{}).get(q,0); f.r(x0+j*c0,y0+i*c0,c0,c0,K if i==j else (O if n else (W if j<i else P)),K,2)
        if n: f.t(x0+j*c0+30,y0+i*c0+39,str(n),24,900,K,"middle"); assert j<i,(p,q)
f.r(x0+480,y0+88,404,136,K); f.t(x0+500,y0+130,"No cyclic imports:",30,900,W); f.t(x0+500,y0+168,"no component imports one",24,600,W); f.t(x0+500,y0+198,"that is listed after it.",24,600,W)
f.t(60,y0+15*c0+46,"A row imports the marked columns. Numbers count import statements. Black: the component itself.",21,600,K,mx=1100)
f.t(60,y0+15*c0+78,"Generated from the import statements of the source code.",21,500,G)
f.save()

# 5 ------------------------------------------------------------------ sequence
f=Fig("05_sequence",1200,1360,True,"Sequence of one run started from the browser")
A=[("Browser",""),("Server",""),("Pipeline",""),("Recorder",""),("Rules",""),("AI","")]; cx=[110+i*196 for i in range(6)]
for i,(a,_) in enumerate(A):
    f.r(cx[i]-82,34,164,56,W if i in(4,) else "#1b1b1b",W,4,"4 8" if i==5 else None); f.t(cx[i],70,a,24,800,K if i==4 else W,"middle"); f.line([(cx[i],90),(cx[i],1290)],"#5b5a56",3,"6 8",False)
def msg(y,a,b,txt,c=W,dash=None):
    f.line([(cx[a],y),(cx[b],y)],c,4,dash); l=min(cx[a],cx[b])+14
    w=len(txt)*10.6+12; f.r(l-6,y-34,w,26,K); f.t(l,y-14,txt,20,600,c)
def selfm(y,a,txt,c=W): f.r(cx[a]-9,y-26,18,44,c); w=len(txt)*10.6+12; f.r(cx[a]+16,y-20,w,30,K); f.t(cx[a]+22,y+3,txt,20,600,c)
msg(150,0,1,"Preflight request"); msg(205,1,0,"Validation result",D,"10 7"); msg(270,0,1,"Run request")
msg(325,1,2,"Table, policy, operations"); 
f.r(cx[2]-60,365,470,170,"none",O,5); f.tag(cx[2]-60,349,"EACH OPERATION",O,K,17)
msg(425,2,3,"START"); selfm(465,2,"compute, track columns"); msg(515,2,3,"COMPLETE or FAIL")
msg(590,3,2,"Observed events",D,"10 7"); selfm(635,2,"build graph, propagate restrictions")
f.r(cx[2]-60,690,742,390,"none",O,5); f.tag(cx[2]-60,674,"EACH OPERATION",O,K,17)
msg(755,2,4,"Purpose, graph, evidence"); msg(810,4,2,"PASS, WARN or FAIL",D,"10 7"); msg(875,2,5,"Purpose text and names only"); msg(930,5,2,"Concerns, suggestions",D,"10 7")
selfm(975,2,"select the stricter decision"); selfm(1015,2,"gate: record or withhold"); selfm(1055,2,"write the evidence file")
msg(1130,2,1,"Summary",D,"10 7"); msg(1185,1,0,"Run ID",D,"10 7"); msg(1240,0,1,"Load run"); f.t(cx[1]+22,1246,"loads the trace and replays every evidence file",20,600,W)
f.t(40,1335,"Solid: call. Dashed: response. The AI review is skipped when the AI mode is off.",20,500,D)
f.save()

# 6 ------------------------------------------------------------------ observed
f=Fig("06_observed",1200,980,False,"How a step earns the label observed")
f.box(40,60,340,150,"Execution",("inside a boundary that","emits start and end events"),"recorder.py","n",1); f.box(430,60,340,150,"Column tracking",("Each read passes through","a tracked view"),"tracked_frame.py","n",2); f.box(820,60,340,150,"Event matching",("to the operation,","strongest key first"),"correlation.py","n",3)
f.line([(380,135),(430,135)],O,8); f.line([(770,135),(820,135)],O,8); f.line([(990,210),(990,268)],O,8)
R=[("Same operation ID","High",1),("Same job name","High",1),("Same output name","Medium",1),("Same input dataset only","Low",0)]
f.t(300,262,"Matching key",22,800); f.t(690,262,"Confidence",22,800)
for i,(a,b,ok) in enumerate(R):
    y=280+i*78; f.r(260,y,900,64,W,K,4); f.r(260,y,54,64,K); f.t(287,y+42,str(i+1),26,900,W,"middle"); f.t(334,y+41,a,24,700); f.t(690,y+41,b,24,700)
    f.r(860,y,300,64,K if ok else W,K,4); f.t(1010,y+41,"can be observed" if ok else "ambiguous",24,800,W if ok else K,"middle")
f.t(40,310,"First match",22,800); f.t(40,338,"applies. With",22,800); f.t(40,366,"several",22,800); f.t(40,394,"candidates:",22,800); f.t(40,422,"ambiguous,",22,800); f.t(40,450,"no selection.",22,800)
f.line([(990,592),(990,640),(300,640),(300,690)],K,5); f.line([(990,592),(990,690)],K,5)
f.box(40,690,540,200,"Observed",("The boundary completed and exactly one","strong match exists.","All parents must also be observed."),None,"inv"); stamp(f,440,834,"PASS",124,44); f.t(60,864,"With an approved purpose:",20,600,W)
f.box(620,690,540,200,"Declared, missing or ambiguous",("The link was only stated in metadata, or","the match was insufficient. Not verified."),None,"n"); stamp(f,1020,834,"WARN",124,44); f.t(640,864,"Even with an approved purpose:",20,600)
f.t(40,944,"Core principle: lineage that was not observed cannot lead to an approval.",24,800,mx=1120)
f.save()

# 7 ------------------------------------------------------------------ real DAG
f=Fig("07_real_run",1200,1090,True,"Lineage graph of the recorded run ai-demo: 17 assets and 16 links")
nodes={n["id"]:n for n in RUN["nodes"]}; fin=RUN["final"]; rule=RUN["rules"]; ops=["satisfaction_report","happiness_summary","campaign_audience","partner_feed","ad_model"]
cxs=[30,262,494,726,958]; nw,nh=206,96; ry=lambda r:100+r*160
def wrapn(s):
    ws=s.split("_"); a="";i=0
    while i<len(ws) and len((a+" "+ws[i]).strip())<=16: a=(a+" "+ws[i]).strip(); i+=1
    return [a," ".join(ws[i:])] if i<len(ws) else [a]
P2={"customer_support_data":(0,2),"cleaned_customer_support_data":(1,2)}
for r,o in enumerate(ops):
    for c,n in enumerate([n for n in RUN["nodes"] if n["operation_id"]==o]): P2[n["id"]]=(2+c,r)
for i,h in enumerate(["Source","Cleaned","Features","Output","Consumer"]): f.t(cxs[i],64,h,24,800)
for e in RUN["edges"]:
    a,b=P2[e["source"]],P2[e["target"]]; x1,y1=cxs[a[0]]+nw,ry(a[1])+nh/2; x2,y2=cxs[b[0]],ry(b[1])+nh/2; m=(x1+x2)/2-4; obs=e["source_kind"]=="observed"
    f.line([(x1,y1),(m,y1),(m,y2),(x2,y2)] if y1!=y2 else [(x1,y1),(x2,y2)],W if obs else D,4,None if obs else "9 7",True)
for i,(c,r) in P2.items():
    n=nodes[i]; x,y=cxs[c],ry(r); d=fin.get(n["operation_id"]) if c>=2 else None; obs=n["source_kind"]=="observed"
    f.r(x,y,nw,nh,O if d=="FAIL" else W if d=="PASS" else "#1b1b1b",W if d!="FAIL" else O,4,None if obs else "9 7"); f.r(x-3,y-2,12,nh+4,O)
    col=K if d in("FAIL","PASS") else W
    for k,l in enumerate(wrapn(i)): f.t(x+20,y+32+k*23,l,19,800,col,mx=nw-26)
    f.t(x+20,y+84,"observed" if obs else "declared",18,500,col if d in("FAIL","PASS") else D)
for r,o in enumerate(ops):
    y=ry(r)+nh+8; f.t(cxs[2],y+24,rule[o],18,900,W); f.t(cxs[2]+62,y+24,"by rules; final:",17,500,D); stamp(f,cxs[2]+186,y,fin[o],92,34); 
    if rule[o]!=fin[o]: f.t(cxs[2]+290,y+24,"raised by the AI review",18,800,O)
f.line([(30,935),(100,935)],W,4,None,False); f.t(116,942,"observed at run time",20); f.line([(380,935),(450,935)],D,4,"9 7",False); f.t(466,942,"declared",20); f.r(680,922,12,26,O); f.t(706,942,"inherits the source restrictions",20)
f.t(30,996,"Run ai-demo: 1,000 synthetic rows, 24 recorded events. The restrictions defined on the source",20,500,D,mx=1140); f.t(30,1024,"dataset reached all 16 derived assets, as the orange bars show.",20,500,D)
f.save()

# 8 ------------------------------------------------------------------ propagation
f=Fig("08_propagation",1200,900,False,"Two parents and one child: allowed uses are intersected, limits are added")
def chips(x,y,items,w):
    for i,(t,k) in enumerate(items):
        yy=y+i*46; fill={"a":W,"f":O,"x":P,"c":K}[k]; f.r(x,yy,w,38,fill,K,3,"6 6" if k=="x" else None); f.t(x+14,yy+26,t,20,700,W if k=="c" else (G if k=="x" else K),mx=w-22)
        if k=="x": f.raw(f'<path d="M{x+w-34} {yy+10}l18 18M{x+w-16} {yy+10}l-18 18" stroke="{K}" stroke-width="5"/>')
for x,n,it in ((40,"Support tickets",[("support analytics","a"),("research","a"),("advertising","f"),("column: email","c")]),(780,"Customer survey",[("research","a"),("service quality","a"),("selling profiles","f"),("column: phone","c")])):
    f.r(x,50,380,270,"#c9c8c2",K,6); f.t(x+22,92,n,28,900); chips(x+22,112,it,336)
f.line([(230,320),(230,400),(600,400),(600,470)],O,10); f.line([(970,320),(970,400),(600,400)],O,10,None,False)
f.r(300,470,600,330,"#c9c8c2",K,8); f.t(324,516,"Joined table",28,900); f.t(876,516,"combined policy",22,700,K,"end")
chips(324,536,[("research","a"),("support analytics","x"),("service quality","x")],262); chips(614,536,[("advertising","f"),("selling profiles","f"),("column: email","c"),("column: phone","c")],262)
f.t(324,772,"Allowed: intersection",20,800); f.t(614,772,"Restrictions: union",20,800)
f.t(40,560,"Unknown parent",24,900); f.t(40,592,"The derived asset is",20,600); f.t(40,618,"unknown: no PASS.",20,600)
f.t(930,560,"Monotonic",24,900); f.t(930,592,"Restrictions are kept",20,600); f.t(930,618,"or added, never",20,600); f.t(930,644,"removed.",20,600)
f.t(40,860,"Illustrative example. White: allowed. Orange: forbidden. Black: restricted column. Crossed: approved by only one parent.",20,500,K,mx=1120)
f.save()

# 9 ------------------------------------------------------------------ rule board
f=Fig("09_rule_board",1200,1270,True,"Rule board: which check leads to PASS, WARN or FAIL")
for i,h in enumerate(("PASS","WARN","FAIL")): stamp(f,800+i*124,40,h,112,44)
f.t(40,72,"Condition",26,900)
RB=[("PURPOSE",[("Purpose approved by every source","R2",1,0,0),("Purpose missing or wording unknown","R3",0,1,0),("Purpose forbidden by any source","R1, R1P",0,0,1),("Purpose contains a forbidden keyword","R1B",0,0,1)]),
("COLUMNS",[("Restricted column used","R4",0,1,1),("Named column does not exist","R5",0,1,0),("Column read but not declared","R12",0,1,2),("Whole table read at once","R13",0,1,0)]),
("LINEAGE",[("Path to a source missing","R6",0,1,0),("Step declared but not observed","R10",0,1,0),("Step failed or did not finish","R11",0,1,0),("Match ambiguous or operation type unknown","R9",0,1,0)])]
y=108
for g,rs in RB:
    f.r(40,y,44,len(rs)*78,O); f.raw(f'<text transform="translate({70} {y+len(rs)*39}) rotate(-90)" text-anchor="middle" font-family="{F}" font-size="21" font-weight="900" fill="{K}">{g}</text>')
    for a,rid,p,w,fl in rs:
        f.r(84,y,1076,78,"#1b1b1b","#5b5a56",2); f.t(106,y+47,a,24,600,mx=560); f.t(772,y+47,rid,19,500,D,"end",mono=True)
        for i,v in enumerate((p,w,fl)):
            x=800+i*124+36
            if v: f.r(x,y+19,40,40,(W,W,O)[i] if v==1 and not(rid in("R4",) and i==2) else "none",O if i==2 else W,5,None if v==1 and not(rid=="R4" and i==2) else "7 5")
        y+=78
    y+=16
f.line([(980,y),(980,y+54)],O,10); f.r(40,y+58,1120,72,W); f.t(600,y+105,"All rules are evaluated. The strictest result applies.",32,900,K,"middle")
f.t(40,y+168,"Dashed: FAIL replaces WARN where the policy specifies it for a restricted column.",20,500,D)
f.save()

# 10 ----------------------------------------------------------------- AI lanes
f=Fig("10_ai_layer",1200,1130,False,"The AI layer in three lanes, all ending in one bounded fusion step")
for x,h in ((40,"Input"),(336,"Model"),(596,"Question"),(896,"Possible results")): f.t(x,56,h,26,900)
LN=[("Purpose text",("and every wording","in the policy"),[("MiniLM","similarity"),("NLI","entailment")],"Meaning",("Which use does the","purpose describe?"),[("Forbidden meaning","AI1",1),("Suggested use","S1",0),("No answer","abstain",0)]),
("Names",("of the output, its","columns, its consumers"),[("MiniLM","similarity")],"Consistency",("Do the names fit","the purpose?"),[("Behaviour mismatch","AI2",1),("Unreadable names","AI4",1),("Consistent","",0)]),
("Column names",("of the dataset",),[("MiniLM","similarity")],"Personal data",("Is a personal column","undeclared?"),[("Owner notice","AI3",0)])]
for i,(a,b,ms,q,q2,ans) in enumerate(LN):
    y=80+i*248; f.r(20,y,1160,228,"#c9c8c2"); f.box(40,y+42,250,140,a,b)
    for j,(m,d) in enumerate(ms): yy=y+(20 if len(ms)==2 else 66)+j*98; f.r(336,yy,214,86,K,K,4); f.t(354,yy+36,m,24,900,W); f.t(354,yy+66,d,19,500,D)
    f.line([(290,y+112),(336,y+112)],K,5); f.line([(550,y+112),(596,y+112)],K,5); f.box(596,y+42,250,140,q,q2); f.line([(846,y+112),(896,y+112)],K,5)
    h=60; oy=y+114-len(ans)*34
    for j,(t,c,esc) in enumerate(ans):
        yy=oy+j*68; f.r(896,yy,264,h,O if esc else W,K,4); f.t(910,yy+27,t,20,800,K,mx=244); f.t(910,yy+50,c if c else "no finding",17,500,K,mono=True)
f.t(40,866,"Orange results are concerns. Only concerns can affect the decision, and only in guarded mode.",22,700,mx=1120)
f.line([(600,884),(600,926)],O,10); f.r(40,930,1120,96,K); f.t(600,990,"final = stricter of ( rule decision , WARN if a concern exists )",30,800,W,"middle",mx=1090)
f.t(40,1072,"Both models are pretrained and run on the CPU. Only thresholds were fitted in this project.",20,500,K,mx=1120); f.t(40,1100,"If a model is missing or altered, the review is marked unavailable and the rule decision stands.",20,500,K,mx=1120)
f.save()

# 11 ----------------------------------------------------------------- fusion grid
f=Fig("11_fusion",1200,700,True,"Fusion grid: twelve situations, and the AI changes the answer in one of them")
f.t(40,150,"Rule decision",26,900); f.t(505,60,"AI in advisory mode",26,900,W,"middle"); f.t(945,60,"AI in guarded mode",26,900,W,"middle")
for i,h in enumerate(("no concern","concern")*2): f.t(395+i*220,104,h,22,600,D,"middle")
for r,d in enumerate(("PASS","WARN","FAIL")):
    y=130+r*150
    stamp(f,60,y+48,d,150,54)
    for c in range(4):
        hot=(d=="PASS" and c==3); x=290+c*220; f.r(x,y,206,136,O if hot else "#1b1b1b",O if hot else "#5b5a56",4); 
        if hot:
            f.t(x+103,y+36,"changed to",20,800,K,"middle")
            stamp(f,x+38,y+52,"WARN",130,50)
        else: stamp(f,x+38,y+43,d,130,50)
f.t(40,636,"The AI changes one of twelve combinations.",32,900); f.t(40,672,"It can request a human review. It cannot approve an operation or block an output.",20,500,D)
f.save()

# 12 ----------------------------------------------------------------- evidence
f=Fig("12_evidence",1200,1120,False,"Anatomy of an evidence file and its three uses")
f.r(40,70,600,1010,W,K,8); f.tag(40,34,"EVIDENCE FILE",K,W,22)
f.r(70,100,540,640,"none",O,8); 
inp=[("Dataset","hash and shape, never rows"),("Manifest and policy","at the time of the run"),("Effective policy","after merging all wordings"),("Operation","with declared purpose"),("Lineage","observed or declared"),("Observations","each with its own hash"),("Columns read","declared or not"),("Rule result","decision, rules, reason")]
for i,(a,b) in enumerate(inp): y=122+i*62; f.r(90,y,500,54,K if i==7 else P,K,3); f.t(106,y+35,a,21,900,W if i==7 else K); f.t(578,y+35,b,18,500,W if i==7 else K,"end",mx=300)
f.r(90,632,500,88,O); f.t(110,668,"SHA-256 over all fields above",24,900,K); f.t(110,700,"The first 12 characters are the evidence ID",19,600,K)
f.r(70,770,540,190,W,K,4,"4 8"); f.t(92,808,"AI review",25,900); f.t(92,840,"Models, results, final decision.",20); f.t(92,868,"Stored under a separate hash, so that",20); f.t(92,896,"the rule decision can be replayed",20); f.t(92,924,"without the AI models.",20)
f.t(70,1006,"Not signed: the hash shows modification",20,700); f.t(70,1034,"but not authorship.",20,700)
us=[("1","Replay",("Re-evaluate the rules on the","stored inputs and compare."),"replay_evidence()"),("2","Validity check",("Detect later changes in policy,","lineage or operation."),"validate_replay()"),("3","Policy what-if",("Evaluate stored decisions","under a draft policy."),"policy_lab.what_if()")]
for i,(n,a,b,m) in enumerate(us): y=100+i*240; f.line([(640,y+90),(730,y+90)],O,10); f.box(730,y,430,180,a,b,m,"inv" if i==2 else "n",n)
f.r(730,830,430,250,K); f.t(752,872,"Example",25,900,W); 
for i,l in enumerate(("Forbidding “support analytics”","in the policy lab changes","campaign_audience from")): f.t(752,906+i*28,l,20,500,W,mx=396)
stamp(f,752,996,"PASS",120,50); f.line([(884,1021),(944,1021)],O,8); stamp(f,956,996,"FAIL",120,50)
f.save()

# cover art ---------------------------------------------------------- 
f=Fig("00_cover",1240,820,True,"A source dataset whose limit is carried through every derived asset")
cols=[(70,[390]),(330,[250,530]),(590,[150,330,510,690]),(850,[90,210,330,450,570,690])]; bwz=170
for hotpass in (0,1):
  for (x1,a),(x2,b) in zip(cols,cols[1:]):
    for j,yb in enumerate(b):
      if ((x2,j) in((330,0),(590,1),(850,2)))==bool(hotpass): ya=a[j*len(a)//len(b)]; m=(x1+bwz+x2)/2; f.line([(x1+bwz,ya),(m,ya),(m,yb),(x2,yb)] if ya!=yb else [(x1+bwz,ya),(x2,yb)],O if (x2,j) in((330,0),(590,1),(850,2)) else "#8b8a85",10 if (x2,j) in((330,0),(590,1),(850,2)) else 4,None,False)
for x,ys_ in cols:
    for j,y in enumerate(ys_):
        hot=(x,j)==(850,2); hh=84 if x<850 else 74; f.r(x,y-hh/2,bwz,hh,O if hot else "#1b1b1b",O if hot else W,5); f.r(x-3,y-hh/2-2,16,hh+4,O)
f.line([(1020,330),(1110,330)],O,10,None,False); f.r(1106,230,18,200,O); 
f.save()
