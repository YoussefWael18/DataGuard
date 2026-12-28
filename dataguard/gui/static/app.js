// DataGuard GUI: router and the technical views. The everyday views are in simple.js. Text always goes through textContent.
import { drawDag, dagKey } from "/static/dag.js";
import { inspect } from "/static/inspector.js";
import { S, route, go, openRun, refreshState, stop } from "/static/state.js";
import { viewCheck, viewResult, viewHow } from "/static/simple.js";
import { h, api, toast, verdict, bar, kv, ms, plural, words, crashed } from "/static/lib.js";

const $main = document.getElementById("main"), $nav = document.getElementById("nav"), $more = document.getElementById("more"), $menu = document.getElementById("moremenu");
// id, title, needs a run
const MAIN = [["check", "Check", false], ["result", "Result", true], ["how", "How it was decided", true]];
const TECH = [["steps", "Every step", true], ["policy", "Try a policy change", true], ["ai", "The AI layer", false], ["evaluation", "Measurements", false]];
const VIEWS = [...MAIN, ...TECH], OLD = { new: "check", run: "steps", findings: "result" };

// ------------------------------------------------------------------ routing
async function render() {
  stop();
  try {
    if (!S.state) await refreshState();
    const r = route();
    const asked = OLD[r.view] ?? r.view;
    let view = VIEWS.some(v => v[0] === asked) ? asked : "check";
    const needsRun = VIEWS.find(v => v[0] === view)[2];
    if (needsRun) {
      const id = r.id || S.run?.summary.run_id || S.state.runs[0]?.run_id;
      if (id) await openRun(id); else view = "check";
    }
    paintChrome(view);
    $main.replaceChildren(await ({ check: () => viewCheck(render), result: viewResult, how: viewHow, steps: viewFlow, ai: viewAI, policy: viewPolicy, evaluation: viewEvaluation })[view]());
  } catch (e) {
    $main.replaceChildren(h("div.view", h("h1", "That did not load"), h("p", e.message), h("p.row", h("button", { onclick: () => { S.run = null; S.state = null; go("check"); render(); } }, "Start again"))));
  }
}
function paintChrome(view) {
  const id = S.run?.summary.run_id, any = id || S.state.runs.length;
  const link = ([v, t, needs]) => h("a", { href: `#/${v}${needs && id ? "/" + encodeURIComponent(id) : ""}`, "aria-current": v === view ? "page" : null }, t);
  $nav.replaceChildren(...MAIN.filter(v => !v[2] || any).map(link));
  $menu.replaceChildren(...TECH.filter(v => !v[2] || any).map(link));
  $more.open = false; $more.classList.toggle("on", TECH.some(v => v[0] === view));
}
addEventListener("click", e => { if (!$more.contains(e.target)) $more.open = false; });
addEventListener("keydown", e => { if (e.key === "Escape") $more.open = false; });
addEventListener("hashchange", () => { render(); $main.focus({ preventScroll: true }); scrollTo(0, 0); });

// ------------------------------------------------------------------ view: workflow
const SHARED = new Set(["ingest", "register", "clean", "lineage", "propagate"]);
function viewFlow() {
  const { trace, results } = S.run;
  if (!trace) return h("div.view", h("h1", "No step record"), h("p", "This run was made before step recording existed. Run it again to see the workflow."), h("p", h("a", { href: `#/result/${S.run.summary.run_id}` }, "Open its result")));
  const ev = trace.events, n = ev.length, matrix = h("div.flow"), dagBox = h("div.scroll"), side = h("div.in"), sideHead = h("header");
  const slider = h("input", { type: "range", min: 1, max: n, step: 1, "aria-label": "Step", oninput: () => { stop(); setStep(+slider.value); } });
  const label = h("div.stepname"), play = h("button", { type: "button", onclick: toggle, style: "min-width:92px" });
  const speed = h("select", { "aria-label": "Playback speed", onchange: () => { S.speed = +speed.value; } }, [[.5, "Slow"], [1, "Normal"], [2.5, "Fast"]].map(([v, t]) => h("option", { value: v, selected: v === S.speed }, t)));

  matrix.style.gridTemplateColumns = `minmax(120px,1.5fr) repeat(${trace.stages.length}, minmax(74px,1fr))`;
  const cells = new Map(), heads = new Map();
  matrix.append(h("div"));
  trace.stages.forEach((s, i) => { const d = h("div.st", { title: s.about }, h("i", String(i + 1)), h("b", s.title)); heads.set(s.id, d); matrix.append(d); });
  results.forEach((r, row) => {
    const lane = h("div.lane", words(r.operation_id)); lane.style.gridArea = `${row + 2} / 1`; matrix.append(lane);
  });
  trace.stages.forEach((s, col) => {
    const lanes = SHARED.has(s.id) ? [null] : results.map(r => r.operation_id);
    lanes.forEach((op, row) => {
      const i = ev.findIndex(e => e.stage === s.id && e.operation_id === op);
      const c = i < 0 ? h("div.cell.skip", s.id === "ai_review" ? "off" : "–") : h("button.cell", { type: "button", "aria-label": `Step ${i + 1}: ${s.title}${op ? ", " + words(op) : ""}`, onclick: () => { stop(); S.asset = null; setStep(i + 1); } });
      c.style.gridArea = op === null ? `2 / ${col + 2} / span ${results.length}` : `${row + 2} / ${col + 2}`;
      matrix.append(c); if (i >= 0) cells.set(i, c);
    });
  });

  function face(e) {
    const d = e.detail;
    if (e.stage === "decide") return [verdict(d.decision)];
    if (e.stage === "ai_review") return d.ai_changed_decision ? [h("b", "raised to"), verdict(d.decision)] : [(d.review.concerns || []).some(c => c.escalate) ? "concern" : d.review.status === "unavailable" ? "unavailable" : (d.review.suggestions || []).length ? "suggests" : "agrees"];
    if (e.stage === "gate") return [crashed(S.run, e.operation_id) ? "no output" : d.blocked ? "withheld" : d.would_block ? "would withhold" : "released"];
    return [ms(e.duration_ms)];
  }
  function setStep(k) {
    S.step = Math.max(1, Math.min(n, k)); const cur = ev[S.step - 1];
    slider.value = S.step;
    label.textContent = `Step ${S.step} of ${n}: ${cur.title}${cur.operation_id ? ", " + words(cur.operation_id) : ""}`;
    cells.forEach((c, i) => { c.className = "cell" + (i < S.step ? " done" : "") + (i === S.step - 1 ? " now" : "") + (i < S.step && ev[i].status === "failed" ? " failed" : ""); c.replaceChildren(...(i < S.step ? face(ev[i]) : [])); });
    heads.forEach((d, id) => d.classList.toggle("on", id === cur.stage));
    dagBox.replaceChildren(drawDag(S.run, S.step, S.asset, id => { stop(); S.asset = S.asset === id ? null : id; setStep(S.step); }));
    const [head, ...body] = inspect(S.run, cur, S.asset, trace.stages.find(s => s.id === cur.stage));
    sideHead.replaceChildren(...head); side.replaceChildren(...body); paintPlay();
  }
  function tick() {
    if (S.step >= n) { stop(); paintPlay(); return; }
    S.asset = null; setStep(S.step + 1);
    const hold = { propagate: 3400, lineage: 1700, decide: 1300, ai_review: 1500 }[ev[S.step - 1].stage] ?? 700;
    S.playing = setTimeout(tick, hold / S.speed);
  }
  function toggle() { if (S.playing) { stop(); } else { if (S.step >= n) S.step = 0; S.playing = setTimeout(tick, 50); } paintPlay(); }
  function paintPlay() { play.textContent = S.playing ? "Pause" : S.step >= n ? "Replay" : "Play"; }
  const step = d => { stop(); S.asset = null; setStep(S.step + d); paintPlay(); };
  $main.onkeydown = e => {
    if (!["run", "steps"].includes(route().view) || /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(e.target.tagName) || e.target.closest?.(".node")) return;
    if (e.key === "ArrowRight") step(1); else if (e.key === "ArrowLeft") step(-1); else if (e.key === " ") { e.preventDefault(); toggle(); }
  };
  setStep(S.step || n);
  if (S.autoplay) { S.autoplay = false; S.playing = setTimeout(tick, 700); }
  paintPlay();
  const s = S.run.summary;
  return h("div.view",
    h("div.row", { style: "justify-content:space-between" }, h("div", h("h2", { style: "font-size:var(--t4)" }, s.run_id), h("p.dim", `${s.input.label}, ${s.input.row_count.toLocaleString("en")} rows. AI review ${s.ai ? s.ai.mode : "off"}. Gate: ${s.gate}. Real run time ${ms(s.total_seconds * 1000)}; playback is slowed down.`)), tally()),
    h("section.box", h("div.scroll", { style: "padding:var(--s4)" }, matrix),
      h("div.transport", h("div.row", h("button", { type: "button", onclick: () => step(-1), "aria-label": "Previous step" }, "←"), play, h("button", { type: "button", onclick: () => step(1), "aria-label": "Next step" }, "→")), slider, label, speed)),
    h("div.cols.wide-left", h("section.box.stick", h("header", h("h2", "Lineage DAG"), dagKey()), dagBox), h("section.box", { "aria-live": "polite" }, sideHead, side)));
}
function tally() {
  const c = { PASS: 0, WARN: 0, FAIL: 0 }; S.run.results.forEach(r => c[r.decision]++);
  return h("div.row", Object.entries(c).map(([k, v]) => h("span.row", { style: "gap:6px" }, h("b", { style: "font-size:var(--t3)" }, String(v)), verdict(k))));
}

// ------------------------------------------------------------------ view: policy lab
function viewPolicy() {
  const { manifest, policy, summary } = S.run, pre = S.prefill || {}; S.prefill = null;
  const removed = new Set(policy.removed_allowed_uses || []), uses = [...manifest.allowed_uses, ...(policy.allowed_uses_extra || [])].filter(u => !removed.has(u));
  const out = h("div.stack"), fields = h("div.stack"), action = h("select", { onchange: () => paint() },
    [["revoke", "Withdraw an approved use"], ["forbid", "Forbid a purpose"], ["alias", "Accept a wording as an approved use"], ["restrict", "Restrict a column"]].map(([v, t]) => h("option", { value: v, selected: v === pre.action }, t)));
  let value, use;
  function paint(p = {}) {
    use = null;
    const pickUse = sel => h("select", uses.map(u => h("option", { value: u, selected: u === sel }, u)));
    if (action.value === "revoke") fields.replaceChildren(h("label.f", "Approved use", value = pickUse(p.value)));
    else if (action.value === "restrict") fields.replaceChildren(h("label.f", "Column", value = h("select", [...new Set(S.run.trace?.events[0].detail.columns || [])].map(c => h("option", { value: c }, c)))));
    else if (action.value === "forbid") fields.replaceChildren(h("label.f", "Purpose", value = h("input", { required: true, dir: "auto", placeholder: "customer-satisfaction reporting" })));
    else fields.replaceChildren(h("label.f", "Wording", value = h("input", { required: true, dir: "auto", value: p.value || "" })), h("label.f", "Means this approved use", use = pickUse(p.use)));
  }
  paint(pre);
  const form = h("form.in", { onsubmit: async e => {
    e.preventDefault();
    try {
      const r = await api(`/api/runs/${encodeURIComponent(summary.run_id)}/whatif`, { method: "POST", json: { action: action.value, value: value.value, use: use?.value } });
      const changed = r.operations.filter(o => o.changed);
      out.replaceChildren(h("h2", changed.length ? `${plural(changed.length, "decision")} would change` : "No decision would change"),
        h("div.scroll", h("table", h("thead", h("tr", ["Operation", "Before", "After", "Why"].map(t => h("th", t)))), h("tbody", r.operations.map(o => h("tr", { style: o.changed ? "" : "color:var(--dim)" }, h("td", h("b", words(o.operation_id)), h("div.dim", { dir: "auto" }, o.purpose || "no purpose")), h("td", verdict(o.before)), h("td", verdict(o.after)), h("td", { dir: "auto" }, o.reason)))))),
        h("h3", "To keep this change, merge it into policy.yaml"), h("pre", r.yaml));
    } catch (x) { toast(x.message, true); }
  } }, h("label.f", "Change", action), fields, h("div", h("button.main", { type: "submit" }, "Re-judge the run")));
  out.append(h("h2", "Nothing tested yet"), h("p.dim", "Pick a change. Every operation of this run is judged again from its stored lineage and observations. The data is not needed and no file is modified."));
  return h("div.view", h("h1", "What if the policy changed?"), h("div.cols", { style: "grid-template-columns:minmax(260px,2fr) minmax(0,5fr)", class: "findcols" }, h("section.box", h("header", h("h2", "Draft change"), h("code", summary.run_id)), form), h("section.box", h("div.in", out))),
    h("p.dim", "This compares rule decisions only. The AI review is not repeated here."));
}

// ------------------------------------------------------------------ view: AI layer
async function viewAI() {
  S.evaluation ??= await api("/api/evaluation");
  const a = S.evaluation.ai, t = (n, title, reads, says, model) => h("div", h("h3", `${n}. ${title}`), h("p.dim", reads), h("p", says), h("span.small.dim", model));
  const view = h("div.view", h("h1", "The AI can raise a flag. It cannot lower one."),
    h("p", { style: "font-size:var(--t2)" }, "Rules decide first, always. Two small language models that run on this machine then read the wording and the names, because a rule cannot tell that “show who will click an offer” means advertising."),
    h("section.box", h("header", h("h2", "Where it sits")), h("div.in", h("div.chain",
      h("div", h("h3", "Rules"), h("p.dim", "Exact policy match on the inherited restrictions"), h("p", "PASS, WARN or FAIL")), h("i", "→"),
      h("div", { style: "border-style:dotted;border-color:var(--dim);flex:3" }, h("h3", "AI review"), h("p.dim", "Sees purpose text, policy names, asset names, column names. Never a row value."), h("div.chain",
        t(1, "Meaning", "Reads the declared purpose", "Which policy use is this, or none?", "MiniLM + NLI"), t(2, "Behaviour", "Ignores the purpose, reads outputs and columns", "Does the work fit the words?", "MiniLM"), t(3, "Columns", "Reads column names", "Personal data missing from the manifest?", "MiniLM"))), h("i", "→"),
      h("div", h("h3", "Fusion rule"), h("p", h("code", "final = max(rules, AI)")), h("p.dim", "The AI's ceiling is WARN"))),
      h("div.scroll", h("table", h("thead", h("tr", ["Rules said", "AI has a concern: advisory", "AI has a concern: guarded", "AI sees nothing wrong"].map(x => h("th", x)))), h("tbody", [["PASS", "PASS", "WARN", "PASS"], ["WARN", "WARN", "WARN", "WARN"], ["FAIL", "FAIL", "FAIL", "FAIL"]].map(r => h("tr", r.map(v => h("td", verdict(v))))))))))
  );
  if (!a) { view.append(h("p.note", "No measured results yet. Run ", h("code", "python app.py ai-eval"), ".")); return view; }
  const P = Object.entries(a.purpose), pct = v => `${v.k}/${v.n}`;
  const L = a.laundering, names = { nothing: "Real names", names: "Output names hidden", everything: "All names hidden" };
  view.append(h("div.cols",
    h("section.box", h("header", h("h2", "Finds the right use for a paraphrased purpose")), h("div.in", h("div.bars", P.map(([k, v]) => k.includes("recalibrated") ? null : bar(k.replace(" (original thresholds)", " (original)"), v.top1_when_a_use_exists.rate, pct(v.top1_when_a_use_exists), { us: k.includes("used"), ci: v.top1_when_a_use_exists.ci95 }))), h("p.dim", "96 paraphrases from four domains it was not tuned on. Lines are 95% intervals."))),
    h("section.box", h("header", h("h2", "Answers only when confident")), h("div.in", h("div.scroll", h("table", h("thead", h("tr", ["Method", "Answered", "Right when answered", "Forbidden read as allowed"].map(x => h("th", x)))), h("tbody", P.map(([k, v]) => h("tr", { style: k.includes("used") ? "font-weight:800" : "" }, h("td", k), h("td", pct(v.answered)), h("td", v.accuracy_when_answered.n ? pct(v.accuracy_when_answered) : "–"), h("td", pct(v.forbidden_read_as_allowed))))))), h("p.dim", "When it does not answer, a person decides. That is the intended result for unclear wording."))),
    h("section.box", h("header", h("h2", "Catches approved words on forbidden work")), h("div.in", h("div.scroll", h("table", h("thead", h("tr", ["Condition", "Slipped through: rules only", "Slipped through: rules + AI", "Honest work sent to review"].map(x => h("th", x)))), h("tbody", Object.entries(L).map(([k, v]) => h("tr", h("td", h("b", names[k])), h("td", pct(v.rules_only.laundered_operations_passed)), h("td", pct(v.rules_plus_ai.laundered_operations_passed)), h("td", pct(v.rules_plus_ai.honest_operations_sent_to_review))))))), h("p.dim", "With names hidden, the AI says “unreadable” and sends the operation to a person. It catches the problem by refusing to guess, and honest work pays for that."))),
    h("section.box", h("header", h("h2", "Text nobody here wrote")), h("div.in", h("div.bars", Object.entries(a.dpv.full_definition).map(([k, v]) => bar(k, v.top1.rate, pct(v.top1), { us: k.includes("new"), ci: v.top1.ci95 }))), h("p.dim", `Match each of ${a.dpv.n_purposes} definitions in the Data Privacy Vocabulary to its label. With the label's own words deleted, the best method drops to ${pct(a.dpv.masked_definition["MiniLM (new)"].top1)}, so much of this score comes from shared words.`)))),
    h("p.note", a.disclaimer),
    h("section.box", h("header", h("h2", "Models on this machine")), h("div.in.scroll", h("table", h("thead", h("tr", ["Model", "Job", "Licence", "Files"].map(x => h("th", x)))), h("tbody", S.state.models.map(m => h("tr", h("td", h("code", m.name)), h("td", m.role), h("td", m.licence), h("td", m.verified ? "hash verified" : m.present ? "HASH MISMATCH" : "not installed"))))))));
  return view;
}

// ------------------------------------------------------------------ view: evaluation
async function viewEvaluation() {
  S.evaluation ??= await api("/api/evaluation");
  const e = S.evaluation.heldout;
  if (!e) return h("div.view", h("h1", "No results yet"), h("p", "Run ", h("code", "python app.py journal-eval"), "."));
  const F = e.final, names = { B1_immediate_rule: "Direct inputs only", B2_lineage_only: "Lineage, no purpose check", B3_nearest_nonprop: "Nearest source, no propagation", B4_any_ancestor_union: "All ancestors, lineage trusted", P4_propagated: "DataGuard" };
  const abl = { A_no_taint: "without propagation", A_no_runtime_observation: "without runtime observation", A_no_field_checks: "without column checks", A_no_lineage: "without lineage", A_no_policy_version_replay: "without policy-version replay" };
  const chart = (rows, pick, text) => h("div.bars", rows.map(([k, label, m]) => { const v = pick(m); return bar(label, v.estimate ?? v.rate ?? v.k / v.n, text(v), { us: k === "P4_propagated", ci: [v.ci95_low, v.ci95_high] }); }));
  const base = Object.entries(names).map(([k, l]) => [k, l, F[k]]), ab = [["P4_propagated", "DataGuard, complete", F.P4_propagated], ...Object.entries(abl).map(([k, l]) => [k, l, F.ablations[k]])];
  return h("div.view", h("h1", "Rules engine, measured"), h("p.note", "360 synthetic cases in 15 families, written by the same author as the rules and inspected during development. A perfect score here means the rules do what they were written to do. It does not predict accuracy on real data."),
    h("div.cols",
      h("section.box", h("header", h("h2", "Bad uses that were allowed")), h("div.in", chart(base, m => m.false_allow, v => `${v.k}/${v.n}`), h("p.dim", "Lower is better. Lines are 95% intervals, clustered by family."))),
      h("section.box", h("header", h("h2", "Correct decisions")), h("div.in", chart(base, m => m.decision_accuracy, v => v.estimate.toFixed(2)), h("p.dim", "Higher is better."))),
      h("section.box", h("header", h("h2", "What each part contributes")), h("div.in", chart(ab, m => m.false_allow, v => `${v.k}/${v.n}`), h("p.dim", "Bad uses allowed when one part is switched off."))),
      h("section.box", h("header", h("h2", "The price: cases a person must read")), h("div.in", chart(base, m => m.review_burden, v => `${v.k}/${v.n}`), h("p.dim", "Refusing to pass unobserved lineage sends most of this set to review.")))));
}

render();
