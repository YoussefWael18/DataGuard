// One AI review, as shown in the workflow panel and in Findings.
import { h, bar } from "/static/lib.js";

export function aiReview(r, onTry) {
  const ai = r.ai_review, m = ai.purpose_match, b = ai.behaviour, out = [];
  if (m.ranking.length) {
    const top = Math.max(1, ...m.ranking.map(x => x.score));
    out.push(h("div.stack", h("h3", "1. What does the purpose mean?"), h("div.bars", m.ranking.slice(0, 4).map((x, i) => bar(x.use, x.score / top, x.score.toFixed(2), { us: i === 0 && x.side === "allowed", hot: x.side === "forbidden" }))),
      h("p.dim", m.status === "matched" ? `Answer: ${m.use} (${m.side}), confidence ${m.confidence.toFixed(2)}. It answers from ${m.threshold} up.` : `No answer: confidence ${m.confidence.toFixed(2)} is below ${m.threshold}.`)));
  } else out.push(h("div.stack", h("h3", "1. What does the purpose mean?"), h("p.dim", "No purpose was declared.")));
  if (b.nearest) out.push(h("div.stack", h("h3", "2. Does the work fit the words?"), h("p", "It read: ", h("code", b.description)),
    h("div.bars", bar(b.nearest_allowed.use, b.nearest_allowed.similarity, b.nearest_allowed.similarity.toFixed(2), { us: b.nearest_allowed.similarity >= b.nearest_forbidden.similarity }), bar(b.nearest_forbidden.use, b.nearest_forbidden.similarity, b.nearest_forbidden.similarity.toFixed(2), { hot: true })),
    h("p.dim", { mismatch: "Closer to a forbidden use than to any allowed one.", consistent: "Closer to an allowed use.", unreadable: "The names resemble no policy use, so it cannot tell." }[b.status])));
  if (ai.undeclared_columns.length) out.push(h("div.stack", h("h3", "3. Personal columns missing from the manifest"), h("p", ai.undeclared_columns.map(c => h("span.tag", { style: "margin-right:6px" }, `${c.column}: ${c.category}`))), h("p.dim", "A note for the data owner. This check over-reports and never changes a decision.")));
  ai.concerns.filter(c => c.escalate).forEach(c => out.push(h("p.note.hot", { dir: "auto" }, c.message)));
  ai.suggestions.forEach(s => out.push(h("div.note.stack", h("p", { dir: "auto" }, s.message), onTry && s.id === "S1_ADD_ALIAS" ? h("div", h("button", { type: "button", onclick: () => onTry(s) }, "Try it in the policy lab")) : null)));
  return out;
}
