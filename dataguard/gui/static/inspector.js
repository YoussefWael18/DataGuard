// The panel beside the DAG: what happened in this step, or what is known about the selected asset.
import { h, kv, ms, verdict, words, plural, crashed } from "/static/lib.js";
import { aiReview } from "/static/aireview.js";

const codes = a => h("span.path", a.map(x => h("code", x)));

export function inspect(run, e, asset, stage) {
  if (asset) return assetPanel(run, asset);
  const d = e.detail;
  return [[h("h2", e.title), h("span.dim", ms(e.duration_ms))], h("p.dim", stage.about), ...(BODY[e.stage]?.(d, run, e) ?? []), d.error ? h("p.note.hot", d.error) : null].filter(Boolean);
}
const BODY = {
  ingest: d => [kv([["File", h("code", d.label)], ["Size", `${d.row_count.toLocaleString("en")} rows, ${plural(d.column_count, "column")}`], ["Columns", codes(d.columns)], ["Sensitive", d.sensitive.length ? codes(d.sensitive) : "none flagged"], ["SHA-256", h("code", d.sha256)]])],
  register: d => [kv([["Approved for", d.approved_purpose], ["Allowed", d.allowed_uses.join(", ")], ["Forbidden", d.forbidden_uses.join(", ")], ["Bound to", h("code", d.sha256)]])],
  clean: d => [kv([["Rows in", d.rows_in.toLocaleString("en")], ["Rows out", d.rows_out.toLocaleString("en")], ["Duplicates removed", d.duplicates_removed], ["Gaps filled", d.missing_values_filled]])],
  features: (d, r, e) => [kv([["Reads", codes(e.inputs)], ["Columns", d.declared_columns.length ? codes(d.declared_columns) : "none"], ["Writes", codes(e.outputs)]])],
  execute: d => [kv([["Kind", d.kind], ["Columns read", codes(d.columns_read || [])]]), d.aggregate_output ? h("div.stack", h("h3", "Aggregate result, held in memory"), h("pre", { style: "max-height:260px" }, JSON.stringify(d.aggregate_output, null, 1))) : null],
  lineage: d => [kv([["Assets", d.nodes], ["Edges", d.edges], ["Observed", d.observed], ["Declared only", d.declared]]), h("p", "A step that was only declared cannot earn a PASS. Downstream consumers have no code here, so their edges are declared.")],
  propagate: d => {
    const rec = Object.entries(d.records), root = rec.find(([, r]) => !r.parents.length)?.[1];
    return [h("p", "Each asset takes the strictest mix of its parents: allowed uses are intersected, forbidden uses and restricted columns are added up."),
      kv([["Assets reached", rec.length], ["Forbidden wordings", root?.forbidden.length ?? 0], ["Restricted columns", root?.restricted.length ? codes(root.restricted) : "none"]]), h("p.dim", "Select an asset in the graph to see what it inherited.")];
  },
  decide: (d, r) => [h("div.row", verdict(d.decision, true), h("span", { dir: "auto" }, d.purpose ? `“${d.purpose}”` : "no purpose declared")), h("div", d.rules.map(x => h("div.rule", h("div", verdict(x.severity)), h("div", h("code", x.rule_id), h("div", { dir: "auto" }, x.message))))), d.affected_assets.length ? kv([["Affected", codes(d.affected_assets)]]) : null],
  ai_review: (d, r, e) => {
    if (d.review.status === "unavailable") return [h("p.note", `The model did not answer (${d.review.reason}). The rule decision stands.`)];
    const res = r.results.find(x => x.operation_id === e.operation_id);
    return [h("div.row", verdict(d.rule_decision), h("b", "→"), verdict(d.decision), h("span.tag.ai", `AI, ${d.mode}`)), h("p", d.ai_changed_decision ? "The rules passed this. The AI asked for a person to look." : "The AI did not change this decision."), ...aiReview(res)];
  },
  gate: (d, r, e) => [h("p", { style: "font-size:var(--t2);font-weight:700" }, crashed(r, e.operation_id) ? "No output: the operation crashed, so there was nothing to release." : d.blocked ? "Output withheld: the file was not written." : d.would_block ? "Output written. In withhold mode this one would have been stopped." : "Output written."), kv([["Mode", d.gate_mode]])],
  evidence: (d, r, e) => { const p = r.replays[e.operation_id]; return [kv([["Evidence ID", h("code", d.evidence_id)], ["SHA-256", h("code", d.evidence_sha256)], ["Replay now", p?.match && p?.integrity_ok ? "same decision, hash intact" : "DIFFERS"]])]; },
};
function assetPanel(run, id) {
  const n = run.lineage.nodes.find(x => x.id === id), rec = run.trace.events.find(e => e.stage === "propagate")?.detail.records?.[id];
  const up = run.lineage.edges.filter(e => e.target === id).map(e => e.source), down = run.lineage.edges.filter(e => e.source === id).map(e => e.target);
  return [[h("h2", words(id)), h("span.tag", n.source_kind === "observed" ? "observed" : "declared only")], h("p.dim", n.description),
    kv([["Type", words(n.type)], ["Made by", h("code", n.operation_id)], ["Comes from", up.length ? codes(up) : "nothing, it is a source"], ["Feeds", down.length ? codes(down) : "nothing"]]),
    rec ? h("div.stack", h("h3", "What it inherited"), kv([["From", codes(rec.origins)], ["Allowed", plural(rec.allowed, "wording")], ["Forbidden", h("details", h("summary", plural(rec.forbidden.length, "wording")), h("span", rec.forbidden.join(", ")))], ["Restricted", rec.restricted.length ? codes(rec.restricted) : "none"], ["Lineage", rec.lineage], ["Record", h("code", rec.record_hash)]])) : null].filter(Boolean);
}
