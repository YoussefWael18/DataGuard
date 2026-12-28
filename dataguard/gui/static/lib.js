// Small DOM and API helpers.
export function h(sel, ...args) {
  const [tag, ...cls] = sel.split("."), el = document.createElement(tag);
  if (cls.length) el.className = cls.join(" ");
  if (args[0] && typeof args[0] === "object" && !(args[0] instanceof Node) && !Array.isArray(args[0])) {
    for (const [k, v] of Object.entries(args.shift())) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.classList.add(...v.split(" "));
      else if (k === "style") el.style.cssText = v;
      else if (k in el && typeof v === "boolean") el[k] = v;
      else if (k === "value" && tag !== "option") el.value = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
  }
  add(el, args); return el;
}
function add(el, kids) { for (const c of kids) { if (Array.isArray(c)) add(el, c); else if (c !== null && c !== undefined && c !== false) el.append(c); } }
export function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) k.startsWith("on") ? el.addEventListener(k.slice(2), v) : el.setAttribute(k, v);
  add(el, kids); return el;
}
export async function api(url, opt = {}) {
  const init = { method: opt.method || "GET", headers: { "X-DataGuard": "1" }, body: opt.body };
  if (opt.json) { init.body = JSON.stringify(opt.json); init.headers["Content-Type"] = "application/json"; }
  let r; try { r = await fetch(url, init); } catch { throw new Error("The DataGuard server is not answering. Is `python app.py gui` still running?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`);
  return data;
}
let timer;
export function toast(text, bad) {
  const t = document.getElementById("toast"); t.replaceChildren(h("div", { class: bad ? "bad" : "ok" }, text));
  clearTimeout(timer); timer = setTimeout(() => t.replaceChildren(), bad ? 8000 : 3500);
}
export const verdict = (v, big) => { const e = h("span.v", { class: v + (big ? " big" : "") }); e.append(v === "WARN" ? h("b", v) : v); return e; };
export const kv = rows => h("dl.kv", rows.filter(Boolean).flatMap(([k, v]) => [h("dt", k), h("dd", { dir: "auto" }, v)]));
export const ms = v => v < 1 ? "<1 ms" : v < 1000 ? `${v.toFixed(v < 10 ? 1 : 0)} ms` : `${(v / 1000).toFixed(2)} s`;
export const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
export const words = t => String(t).replaceAll("_", " ");
export function bar(label, frac, text, { us, hot, ci } = {}) {
  const pct = x => `${Math.max(0, Math.min(1, x)) * 100}%`;
  const track = h("div.track", h("div.fill", { style: `width:${pct(frac)}` }));
  if (ci && ci[0] !== null && ci[0] !== undefined && ci[1] > ci[0]) track.append(h("div.ci", { style: `left:${pct(ci[0])};width:${pct(ci[1] - ci[0])}` }));
  return h("div.bar", { class: [us && "us", hot && "hot"].filter(Boolean).join(" ") || "x", title: `${label}: ${text}${ci && ci[1] !== undefined ? ` (95% interval ${(+ci[0]).toFixed(2)} to ${(+ci[1]).toFixed(2)})` : ""}` }, h("span", label), track, h("span.n", text));
}

/** True when the operation raised an error, so it never had an output to release or withhold. */
export const crashed = (run, op) => (run.trace?.events || []).some(e => e.stage === "execute" && e.operation_id === op && e.status === "failed");
