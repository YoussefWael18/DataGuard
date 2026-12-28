// The three everyday views: check something, read the result, see how it was decided. Anything technical stays folded.
import { drawDag, dagKey } from "/static/dag.js";
import { inspect } from "/static/inspector.js";
import { aiReview } from "/static/aireview.js";
import { S, go, openRun, refreshState, stop } from "/static/state.js";
import { h, api, toast, verdict, kv, plural, words, crashed } from "/static/lib.js";

const fold = (title, ...body) => h("details.fold", h("summary", title), h("div.in", body));

// ------------------------------------------------------------------ 1. check
export function viewCheck(rerender) {
  const form = h("form.stack", { style: "gap:var(--s5)" }), ready = h("div", { "aria-live": "polite" }), checks = h("div");
  const bundles = [...S.state.bundles].sort((a, b) => (b.name === "support_ai_demo") - (a.name === "support_ai_demo"));
  const models = S.state.models.every(m => m.verified), start = h("button.main.big", { type: "submit" }, "Check it");
  const pick = (name, value, title, text, checked, disabled) => h("label.choice", h("input", { type: "radio", name, value, checked, disabled }), h("b", title), h("small", text));
  let ticket = 0;
  async function preflight() {
    const mine = ++ticket;
    try {
      const r = await api("/api/preflight", { method: "POST", body: new FormData(form) });
      if (mine !== ticket) return;
      start.disabled = r.blocked;
      ready.replaceChildren(r.blocked ? h("p.note.hot", "This cannot run yet. " + r.checks.filter(c => c.status === "FAIL").map(c => `${c.check}: ${c.detail}`).join("; "))
        : h("p.dim", `Ready: ${r.input.label}, ${r.input.row_count.toLocaleString("en")} rows, ${plural(r.operations.length, "use")} to check.`));
      checks.replaceChildren(...r.checks.map(c => h("div.rule", h("div", verdict(c.status)), h("div", h("b", c.check), h("div.dim", c.detail)))));
    } catch (e) { if (mine === ticket) { start.disabled = true; ready.replaceChildren(h("p.note.hot", e.message)); } }
  }
  form.addEventListener("submit", async ev => {
    ev.preventDefault(); start.disabled = true; start.textContent = "Checking…";
    try {
      const r = await api("/api/runs", { method: "POST", body: new FormData(form) });
      if (r.note) toast(r.note, true);
      S.run = null; await refreshState(); go("result", r.run_id);
    } catch (e) { toast(e.message, true); } finally { start.disabled = false; start.textContent = "Check it"; }
  });
  form.append(
    h("fieldset.cards", h("legend", "Pick the data"), bundles.map((b, i) => h("label.card", h("input", { type: "radio", name: "bundle", value: b.name, checked: i === 0, onchange: preflight }),
      h("b", words(b.name)), h("span", { dir: "auto" }, `Approved purpose: ${b.manifest.approved_purpose}`), h("span", `${plural(b.operations.length, "use")} to check`)))),
    h("div.row", start, ready),
    fold("Options",
      h("div.cols",
        h("div.stack",
          h("label.f", "Your own file", h("input", { type: "file", name: "file", accept: ".csv,.parquet,.pq,.json", onchange: preflight }), h("span.dim.small", `CSV, Parquet or JSON, up to ${S.state.limits.max_bytes / 1048576} MB, with the same columns as the data you picked. It stays on this machine.`)),
          h("label.f", "Your own list of uses", h("input", { type: "file", name: "operations", accept: ".yaml,.yml", onchange: preflight }), h("span.dim.small", "YAML with a list named operations.")),
          h("label.f", "Name", h("input", { name: "run_id", pattern: "[A-Za-z0-9][A-Za-z0-9._\\-]{0,80}", placeholder: "made for you if empty" })),
          h("label.choice", h("input", { type: "checkbox", name: "keep_rows" }), h("b", "Keep the rows on disk"), h("small", "Normally only hashes and totals are kept."))),
        h("div.stack",
          h("fieldset.choices", h("legend", "AI second reader"),
            pick("ai", "guarded", "On", "It can ask for a person to look. It can never approve.", models, !models),
            pick("ai", "advisory", "Comment only", "It writes its opinion and changes nothing.", false, !models),
            pick("ai", "off", "Off", "Exact rules only.", !models),
            models ? null : h("p.note", "The AI models are not installed. Run ", h("code", "python app.py models pull"), " once.")),
          h("fieldset.choices", h("legend", "When a use is not allowed"),
            pick("gate", "audit", "Report it", "The output file is still written.", true),
            pick("gate", "gate", "Hold the output back", "The file is not written. This is not access control.")))),
      h("h3", "Checks on the input"), checks));
  preflight();
  return h("div.view.plain", h("h1", "Is this data used for what it was collected for?"), form, saved(rerender));
}
function saved(rerender) {
  const runs = S.state.runs;
  if (!runs.length) return null;
  return fold(`Earlier checks (${runs.length})`, h("div.scroll", h("table", h("tbody", runs.map(r => h("tr",
    h("td", h("a", { href: `#/result/${encodeURIComponent(r.run_id)}` }, r.run_id), r.status === "ok" ? null : h("span.tag.hot", r.status)),
    h("td", r.input), h("td", (r.started_at || "").replace("T", " ").slice(0, 16)),
    h("td", h("button.danger", { type: "button", onclick: async e => {
      const b = e.currentTarget;
      if (!b.dataset.armed) { b.dataset.armed = 1; b.textContent = "Delete for good?"; setTimeout(() => { delete b.dataset.armed; b.textContent = "Delete"; }, 4000); return; }
      try { await api(`/api/runs/${encodeURIComponent(r.run_id)}`, { method: "DELETE" }); if (S.run?.summary.run_id === r.run_id) S.run = null; S.state = null; rerender(); toast(`Deleted ${r.run_id}`); } catch (x) { toast(x.message, true); }
    } }, "Delete"))))))));
}

// ------------------------------------------------------------------ 2. result
const RANK = { PASS: 0, WARN: 1, FAIL: 2 };
const PLAIN = {
  R1_FORBIDDEN_PURPOSE: "This use is forbidden for this data.", R1P_INHERITED_FORBIDDEN: "This use is forbidden for the data it was made from.",
  R1B_FORBIDDEN_KEYWORD: "The purpose contains a forbidden word.", R2_ALLOWED_PURPOSE: "This use is approved.",
  R3_MISSING_PURPOSE: "Nobody wrote down what this is for.", R3_UNRECOGNIZED_PURPOSE: "The policy does not know this wording, so a person decides.",
  R4_RESTRICTED_FIELD: "It uses a restricted column.", R5_UNKNOWN_FIELD: "It names a column that does not exist.",
  R6_MISSING_LINEAGE: "We cannot trace it back to its source.", R9_UNKNOWN_OPERATION: "We cannot tell which step made this.",
  R10_UNOBSERVED_OUTPUT: "We were told about this step but did not see it run.", R11_FAILED_OBSERVATION: "The step failed or did not finish.",
  R12_UNDECLARED_FIELD: "It read a column it did not mention.", R12_UNDECLARED_RESTRICTED_FIELD: "It read a restricted column it did not mention.",
  R13_UNTRACKED_ACCESS: "It read the whole table at once.",
};
function why(r) {
  const ai = r.ai_review, m = ai?.purpose_match, mismatch = ai?.concerns?.some(c => c.id === "AI2_BEHAVIOUR_MISMATCH") && ai.behaviour?.nearest_forbidden?.use;
  if (r.ai_changed_decision) return mismatch ? `The words are approved, but the AI thinks the work looks like ${mismatch}.` : "The words are approved. The AI asked for a person to look.";
  const top = [...r.rules].sort((a, b) => RANK[b.severity] - RANK[a.severity])[0], text = PLAIN[top?.rule_id] ?? r.reason;
  // The rules read Latin letters only, so a purpose in another script counts as missing. It was still written.
  if (top?.rule_id === "R3_MISSING_PURPOSE" && r.operation_purpose?.trim()) return "The rules cannot read this wording, so a person decides.";
  return top?.rule_id === "R3_UNRECOGNIZED_PURPOSE" && m?.status === "matched" ? `The policy does not know this wording. The AI reads it as ${m.use}.` : text;
}
function aiSays(r) {
  const ai = r.ai_review;
  if (!ai) return "Off";
  if (ai.status === "unavailable") return "Not available. The rules decided alone.";
  return ai.concerns.find(c => c.escalate)?.message ?? ai.suggestions[0]?.message ?? "Nothing to add.";
}
export function viewResult() {
  const { results, manifest, summary } = S.run, n = results.length, c = { PASS: 0, WARN: 0, FAIL: 0 }; results.forEach(r => c[r.decision]++);
  const be = k => k === 1 ? "is" : "are", need = k => k === 1 ? "needs" : "need";
  const head = !n ? "Nothing was checked" : c.FAIL ? `${c.FAIL} of ${n} uses ${be(c.FAIL)} not allowed` : c.WARN ? `${c.WARN} of ${n} uses ${need(c.WARN)} a person to look` : n === 1 ? "The use is approved" : `All ${n} uses are approved`;
  const rest = [c.FAIL && c.WARN ? `${c.WARN} ${need(c.WARN)} a person to look.` : "", c.PASS && c.PASS < n ? `${c.PASS} ${be(c.PASS)} approved.` : ""].join(" ").trim();
  const list = h("div.uses"), paint = () => list.replaceChildren(...results.map(r => use(r, paint)));
  paint();
  const dl = (k, t) => h("a", { href: `/api/runs/${encodeURIComponent(summary.run_id)}/download/${k}` }, t);
  return h("div.view.plain", h("div.stack", h("h1", head), rest ? h("p.lead", rest) : null),
    h("div.tree",
      h("div.source", h("span.dim", "The data"), h("b", words(manifest.dataset_id)),
        h("div", h("h3", "Approved for"), h("ul", manifest.allowed_uses.map(u => h("li", { dir: "auto" }, u)))),
        h("div", h("h3", "Forbidden for"), h("ul.hot", manifest.forbidden_uses.map(u => h("li", { dir: "auto" }, u))))),
      list),
    h("div.row", h("button.main", { type: "button", onclick: () => go("how", summary.run_id) }, "See how it was decided"), h("button", { type: "button", onclick: () => go("check") }, "Check something else")),
    fold("Files of this check", h("div.row", { style: "gap:var(--s5)" }, dl("evidence", "Evidence"), dl("observations", "What was observed"), dl("review", "Summary with your answers"))));
}
function use(r, repaint) {
  const cur = S.run.review[r.operation_id] || { status: "pending", note: "" }, rep = S.run.replays[r.operation_id], ai = r.ai_review;
  const note = h("textarea", { rows: 2, name: "note", dir: "auto", placeholder: "Note (optional)", "aria-label": "Note" }, cur.note);
  const save = async status => {
    try { S.run.review = await api(`/api/runs/${encodeURIComponent(S.run.summary.run_id)}/review`, { method: "POST", json: { operation_id: r.operation_id, status, note: note.value } }); S.op = r.operation_id; repaint(); toast("Saved"); } catch (x) { toast(x.message, true); }
  };
  const answer = (v, t) => h("button", { type: "button", "aria-pressed": String(cur.status === v), onclick: () => save(v) }, t);
  const el = h("details.use", { class: r.decision, open: S.op === r.operation_id, ontoggle: () => { if (el.open) S.op = r.operation_id; else if (S.op === r.operation_id) S.op = null; } },
    h("summary", verdict(r.decision), h("span.name", h("b", words(r.operation_id)), h("span.why", { dir: "auto" }, why(r))), cur.status !== "pending" ? h("span.tag", { confirmed: "you agree", false_positive: "you disagree", needs_more_info: "you asked for more" }[cur.status] ?? words(cur.status)) : null),
    h("div.in",
      kv([["It says it is for", r.operation_purpose || "nothing written"], ["The AI says", aiSays(r)],
          ["Output", crashed(S.run, r.operation_id) ? "None, the step crashed" : r.blocked ? "Withheld, the file was not written" : "Written"],
          r.affected_assets.length ? ["It would reach", r.affected_assets.map(words).join(", ")] : null]),
      h("div.stack", h("h3", "Do you agree?"), note, h("div.row", answer("confirmed", "Yes"), answer("false_positive", "No"), answer("needs_more_info", "Need more information"))),
      fold("Technical details", h("p", { dir: "auto" }, r.reason),
        h("div", r.rules.map(x => h("div.rule", h("div", verdict(x.severity)), h("div", h("code", x.rule_id), h("div", { dir: "auto" }, x.message))))),
        kv([["Columns", r.fields_used.join(", ") || "none"], ["Lineage", `${r.lineage_source}, evidence ${r.evidence_quality}`], ["Evidence ID", h("code", rep?.evidence_id ?? "none")], ["Stored hash", rep?.integrity_ok ? "matches the content" : "DOES NOT match the content"], ["Replay", rep?.match ? "gives the same rule decision" : "differs: " + (rep?.diffs || []).join(", ")]]),
        ai && ai.status !== "unavailable" ? aiReview(r, x => { S.prefill = { action: "alias", value: x.phrase, use: x.use }; go("policy", S.run.summary.run_id); }) : null)));
  return el;
}

// ------------------------------------------------------------------ 3. how
const PHASES = [["Read", ["ingest", "register", "clean"]], ["Work", ["features", "execute"]], ["Connect", ["lineage"]], ["Pass limits on", ["propagate"]], ["Judge", ["decide", "ai_review", "gate", "evidence"]]];
export function viewHow() {
  const { trace, results, summary } = S.run, back = h("a", { href: `#/result/${encodeURIComponent(summary.run_id)}` }, "Back to the result");
  if (!trace) return h("div.view.plain", h("h1", "No recording"), h("p", "This check was made before steps were recorded. Check it again to see them."), h("p", back));
  const ev = trace.events, of = st => ev.find(e => e.stage === st)?.detail ?? {}, last = ids => ev.reduce((m, e, i) => ids.includes(e.stage) ? i + 1 : m, 0);
  const inp = of("ingest"), lin = of("lineage"), ai = summary.ai?.mode;
  const say = [
    `The file has ${inp.row_count?.toLocaleString("en")} rows. Its rules of use are tied to this exact file.`,
    `${plural(results.length, "piece")} of work ran on it. DataGuard noted every column they read.`,
    `Now we know what came from what. A solid line was seen happening. A dashed line is only what we were told.`,
    `What was forbidden for the first file is now forbidden for everything made from it. The orange bar marks it.`,
    `Exact rules judge every use against those limits. ${ai === "guarded" ? "Then the AI may ask for a person to look. It cannot approve." : ai ? "Then the AI adds its opinion. It changes nothing." : ""} The proof is saved.`];
  const bar = h("div.phases"), text = h("p.lead", { "aria-live": "polite" }), dag = h("div.scroll"), about = h("div.stack");
  const play = h("button.main", { type: "button", onclick: () => { if (S.playing) stop(); else { if (S.phase >= 4) show(0); S.playing = setTimeout(tick, 2600); } paint(); } });
  const prev = h("button", { type: "button", onclick: () => { stop(); show(S.phase - 1); } }, "Back"), next = h("button", { type: "button", onclick: () => { stop(); show(S.phase + 1); } }, "Next");
  const paint = () => { play.textContent = S.playing ? "Pause" : S.phase >= 4 ? "Play again" : "Play"; prev.disabled = S.phase === 0; next.disabled = S.phase === 4; };
  function show(k, asset = null) {
    S.phase = Math.max(0, Math.min(4, k)); S.asset = asset;
    const step = last(PHASES[S.phase][1]) || ev.length;
    bar.replaceChildren(...PHASES.map(([t], i) => h("button.phase", { type: "button", "aria-current": i === S.phase ? "step" : null, class: i < S.phase ? "done" : "todo", onclick: () => { stop(); show(i); } }, h("i", String(i + 1)), t)));
    text.textContent = say[S.phase];
    dag.replaceChildren(drawDag(S.run, step, S.asset, id => { stop(); show(S.phase, S.asset === id ? null : id); }, true));
    if (S.asset) { const [hd, ...body] = inspect(S.run, ev[step - 1], S.asset); about.replaceChildren(h("section.box", h("header", hd), h("div.in", body))); } else about.replaceChildren();
    paint();
  }
  function tick() { if (S.phase >= 4) { stop(); paint(); return; } S.playing = 1; show(S.phase + 1); if (S.phase < 4) S.playing = setTimeout(tick, S.phase === 3 ? 5200 : 3800); else { stop(); paint(); } }
  show(S.phase ?? 0);
  return h("div.view.plain.wide", h("h1", "How it was decided"), bar, text, h("section.box", dag, h("div.in", dagKey())),
    h("div.row", play, prev, next, h("span", { style: "margin-left:auto" }, back)), about);
}
