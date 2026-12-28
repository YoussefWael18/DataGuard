// What the page knows, and how it moves between views.
import { api } from "/static/lib.js";

export const S = { state: null, run: null, step: 0, asset: null, playing: null, speed: 1, op: null, evaluation: null };
export const route = () => { const [view, id] = location.hash.replace(/^#\/?/, "").split("/"); return { view: view || "", id: id && decodeURIComponent(id) }; };
export const go = (view, id) => { location.hash = `#/${view}${id ? "/" + encodeURIComponent(id) : ""}`; };
export async function refreshState() { S.state = await api("/api/state"); }
export async function openRun(id) {
  if (S.run?.summary.run_id === id) return;
  S.run = await api(`/api/runs/${encodeURIComponent(id)}`);
  S.step = S.run.trace ? S.run.trace.events.length : 0; S.asset = null; S.op = null; S.phase = null;
}
export function stop() { clearTimeout(S.playing); S.playing = null; }
