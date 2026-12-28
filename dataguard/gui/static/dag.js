// The lineage DAG at one moment of the run. State is folded from the trace: what exists after step k?
import { s, h } from "/static/lib.js";

const W = 168, H = 66, GX = 46, GY = 26, PAD = 14;

function layout(lineage, operations) {
  const parents = new Map(lineage.nodes.map(n => [n.id, []])), depth = new Map();
  lineage.edges.forEach(e => parents.get(e.target).push(e.source));
  const d = id => { if (!depth.has(id)) depth.set(id, Math.max(-1, ...parents.get(id).map(d)) + 1); return depth.get(id); };
  lineage.nodes.forEach(n => d(n.id));
  const order = operations.map(o => o.operation_id), lanes = Math.max(1, order.length), pos = new Map();
  const taken = new Map();
  lineage.nodes.forEach(n => {
    let row = order.indexOf(n.operation_id); if (row < 0) row = (lanes - 1) / 2;
    const col = depth.get(n.id); while (taken.has(`${col}:${row}`)) row += 1; taken.set(`${col}:${row}`, 1);
    pos.set(n.id, { x: PAD + col * (W + GX), y: PAD + row * (H + GY), col, row });
  });
  const cols = Math.max(...depth.values()) + 1, rows = Math.max(...[...pos.values()].map(p => p.row)) + 1;
  return { pos, parents, width: PAD * 2 + cols * W + (cols - 1) * GX, height: PAD * 2 + rows * H + (rows - 1) * GY };
}
// Two lines at most; only a single very long word is cut.
function wrap(text, n = 21) {
  const lines = [""];
  for (const w of text.split(" ")) { const l = lines.length - 1; if ((lines[l] + " " + w).trim().length <= n || !lines[l]) lines[l] = (lines[l] + " " + w).trim(); else lines.push(w); }
  if (lines.length > 2) lines.splice(1, lines.length, lines.slice(1).join(" "));
  return lines.map(l => l.length > n + 2 ? l.slice(0, n + 1) + "…" : l);
}
const elbow = (a, b) => { const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, m = x1 + (x2 - x1) / 2; return `M${x1} ${y1}H${m}V${y2}H${x2}`; };

/** overview: show every operation at once instead of dimming all but the current one. */
export function drawDag(run, step, selected, onSelect, overview = false) {
  const { lineage, trace, results } = run, ev = trace.events.slice(0, step), cur = ev[ev.length - 1];
  const { pos, parents, width, height } = layout(lineage, results), did = st => ev.some(e => e.stage === st);
  const made = new Set(); ev.forEach(e => { if (["ingest", "register", "clean", "features", "execute"].includes(e.stage)) e.outputs.forEach(o => made.add(o)); });
  const known = did("lineage"), tainted = did("propagate"), records = trace.events.find(e => e.stage === "propagate")?.detail.records || {};
  const now = new Set(["ingest", "register", "clean", "features", "execute"].includes(cur.stage) ? cur.outputs : []);
  const state = {}, final = {}, held = new Set();
  ev.forEach(e => {
    if (e.stage === "decide") state[e.operation_id] = e.detail.decision;
    if (e.stage === "ai_review") state[e.operation_id] = e.detail.decision;
    if (e.stage === "gate" && e.detail.blocked) e.outputs.forEach(o => held.add(o));
  });
  Object.entries(state).forEach(([op, v]) => lineage.nodes.filter(n => n.operation_id === op).forEach(n => { final[n.id] = v; }));
  // selection: keep everything upstream and downstream, dim the rest
  let keep = null;
  const focusOp = !overview && !selected && cur.operation_id && ["decide", "ai_review", "gate", "evidence"].includes(cur.stage) ? cur.operation_id : null;
  if (selected || focusOp) {
    keep = new Set(selected ? [selected] : lineage.nodes.filter(n => n.operation_id === focusOp).map(n => n.id));
    const walk = (id, next) => next(id).forEach(x => { if (!keep.has(x)) { keep.add(x); walk(x, next); } });
    const seeds = [...keep]; seeds.forEach(id => walk(id, i => parents.get(i)));
    if (selected) walk(selected, i => lineage.edges.filter(e => e.source === i).map(e => e.target));
  }
  const svg = s("svg", { class: "dag", viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": `Lineage graph, ${lineage.nodes.length} assets. Select an asset for details.` },
    s("defs", {}, s("pattern", { id: "hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, s("rect", { width: 7, height: 7, fill: "#1f1f1f" }), s("rect", { width: 2, height: 7, fill: "#8a8a8a" }))));
  lineage.edges.forEach(e => {
    const a = pos.get(e.source), b = pos.get(e.target), path = elbow(a, b), live = known || (made.has(e.source) && made.has(e.target));
    svg.append(s("path", { d: path, class: `edge ${known ? (e.source_kind === "observed" ? "observed" : "declared") : ""} ${live ? "" : "ghost"} ${keep && !(keep.has(e.source) && keep.has(e.target)) ? "off" : ""}` }));
    if (cur.stage === "propagate" && !selected) { svg.append(s("path", { d: path, class: "carry" }), s("path", { d: path, class: "pulse", style: `animation-delay:${b.col * .22}s` })); }
    if (held.has(e.source)) { const x = a.x + W + GX / 2; svg.append(s("path", { d: `M${x} ${a.y - 6}V${a.y + H + 6}`, class: "gate" })); }
  });
  lineage.nodes.forEach(n => {
    const p = pos.get(n.id), alive = made.has(n.id) || known, rec = records[n.id], v = final[n.id];
    const cls = ["node", alive ? "" : "ghost", known && n.source_kind !== "observed" ? "declared" : "", v && n.type !== "raw_dataset" ? v : "", n.id === selected ? "sel" : "", now.has(n.id) ? "now" : "", keep && !keep.has(n.id) ? "off" : ""].join(" ");
    const sub = held.has(n.id) ? "withheld" : v ? `${n.type.replaceAll("_", " ")}, ${v}` : n.type.replaceAll("_", " ");
    const g = s("g", { class: cls, tabindex: 0, role: "button", "aria-label": `${n.id}, ${sub}`, onclick: () => onSelect(n.id), onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(n.id); } } },
      s("title", {}, `${n.id}\n${n.description}`), s("rect", { class: "bx", x: p.x, y: p.y, width: W, height: H }),
      s("rect", { class: "plate", x: p.x + 8, y: p.y + 6, width: W - 16, height: H - 12 }),
      ...wrap(n.id.replaceAll("_", " ")).map((l, i, all) => s("text", { class: "nm", x: p.x + 13, y: p.y + (all.length > 1 ? 21 : 28) + i * 15 }, l)),
      s("text", { class: "ty", x: p.x + 13, y: p.y + 53 }, sub));
    if (tainted && rec && rec.forbidden.length + rec.restricted.length) g.append(s("rect", { class: "taint", x: p.x - 3, y: p.y, width: 7, height: H }));
    svg.append(g);
  });
  return svg;
}
export function dagKey() {
  const line = (cls, st) => { const v = s("svg", { width: 28, height: 10, class: "dag", style: "min-width:0;width:28px" }, s("path", { d: "M0 5H28", class: `edge ${cls}` })); return v; };
  const chip = s("svg", { width: 7, height: 16 }, s("rect", { width: 7, height: 16, fill: "#ff4d1c" }));
  return h("div.key", h("span", line("observed"), "we saw it run"), h("span", line("declared"), "we were only told"), h("span", chip, "carries limits"));
}
