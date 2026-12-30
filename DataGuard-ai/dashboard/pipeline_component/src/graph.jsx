// The data map: layout and drawing. Layers, decisions and wording are decided in Python (src/lineage_view.py, src/run_story.py).
import React, { useMemo } from "react";
import { VERDICT } from "./ui.jsx";

const W = 186, H = 66, GAP_X = 62, GAP_Y = 30, PAD = 14;

function layoutGraph(nodes, edges) {
  const layers = [];
  nodes.forEach((n) => (layers[n.layer] = layers[n.layer] || []).push(n));
  const rows = Math.max(1, ...layers.map((l) => (l ? l.length : 0)));
  const height = PAD * 2 + rows * (H + GAP_Y) - GAP_Y;
  const pos = {};
  layers.forEach((list, k) => {
    if (!list) return;
    // Order each column by where its inputs sit, so one task stays on one row.
    const rank = (n) => {
      const ys = edges.filter((e) => e.target === n.id && pos[e.source]).map((e) => pos[e.source].y);
      return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0;
    };
    const ordered = list.map((n) => [rank(n), n]).sort((a, b) => a[0] - b[0] || (a[1].id < b[1].id ? -1 : 1));
    const used = ordered.length * (H + GAP_Y) - GAP_Y;
    ordered.forEach(([, n], i) => { pos[n.id] = { x: PAD + k * (W + GAP_X), y: (height - used) / 2 + i * (H + GAP_Y) }; });
  });
  return { pos, width: PAD * 2 + Math.max(1, layers.length) * (W + GAP_X) - GAP_X, height };
}

function wrapName(id, max = 20) {
  const words = id.split("_");
  const lines = [""];
  words.forEach((w) => {
    const cur = lines[lines.length - 1];
    if (cur && (cur + " " + w).length > max) lines.push(w); else lines[lines.length - 1] = cur ? cur + " " + w : w;
  });
  if (lines.length > 2) return [lines[0], lines.slice(1).join(" ").slice(0, max - 1) + "…"];
  return lines.map((l) => (l.length > max + 2 ? l.slice(0, max + 1) + "…" : l));
}

export default function Graph({ nodes, edges, shownNodes, shownEdges, selected, highlight, onSelect, colored = true, transform, label, className = "", ...svg }) {
  const { pos, width, height } = useMemo(() => layoutGraph(nodes, edges), [nodes, edges]);
  const lit = highlight && highlight.nodes.length ? highlight : null;
  const litNodes = lit && new Set(lit.nodes);
  const litEdges = lit && new Set(lit.edges.map(([a, b]) => `${a}->${b}`));
  return (
    <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} className={`block w-full select-none ${className}`} {...svg}>
      <g transform={transform}>
        {edges.map((e) => {
          const key = `${e.source}->${e.target}`;
          const a = pos[e.source], b = pos[e.target];
          if (!a || !b || (shownEdges && !shownEdges.has(key))) return null;
          const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x - 8, y2 = b.y + H / 2, mx = (x1 + x2) / 2;
          const d = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
          const seen = e.source_kind === "observed";
          const color = (colored && e.decision && VERDICT[e.decision].stroke) || "#58A6FF";
          return (
            <g key={key + e.operation} className={`edge transition-opacity ${lit && !litEdges.has(key) ? "opacity-20" : ""}`}>
              <title>{`${e.source} to ${e.target}: ${seen ? "seen happening" : "planned only"}`}</title>
              {seen ? <path d={d} pathLength="1" strokeDasharray="1" stroke={color} strokeWidth="2.2" className="animate-draw" />
                : <path d={d} stroke={color} strokeWidth="2.2" strokeDasharray="5 6" className="animate-rise" />}
              <path d={`M${x2 - 2},${y2 - 5} L${x2 + 7},${y2} L${x2 - 2},${y2 + 5} z`} style={{ fill: color }} />
              {seen && <circle r="4" fill={color}><animateMotion dur="1.8s" repeatCount="indefinite" path={d} /></circle>}
            </g>
          );
        })}
        {nodes.map((n) => {
          if (shownNodes && !shownNodes.has(n.id)) return null;
          const p = pos[n.id];
          const made = edges.find((e) => e.target === n.id);
          const v = colored && made && VERDICT[made.decision];
          const lines = wrapName(n.id);
          const act = onSelect && (() => onSelect(n.id));
          const on = selected === n.id;
          return (
            <g key={n.id} transform={`translate(${p.x} ${p.y})`} role={act ? "button" : undefined} tabIndex={act ? 0 : undefined}
              aria-label={`${n.id}, ${n.role}`} onClick={act} onKeyDown={(ev) => act && ev.key === "Enter" && act()}
              className={`lnode group transition-opacity ${act ? "cursor-pointer" : ""} ${litNodes && !litNodes.has(n.id) ? "opacity-20" : ""}`}>
              <title>{n.id}</title>
              <g className="animate-rise">
                <rect className="nbox group-hover:brightness-150" width={W} height={H} rx="8" fill={v ? v.fill : n.role === "source" ? "#0F2744" : "#141C25"}
                  stroke={on ? "#E9EFF6" : v ? v.stroke : n.role === "source" ? "#58A6FF" : "#3A4B5E"} strokeWidth={on ? 3 : 1.4} />
                <text x="13" y={lines.length > 1 ? 28 : 38} fontSize="15" fontWeight="600" fill="#E9EFF6">
                  {lines.map((l, i) => <tspan key={i} x="13" dy={i ? 18 : 0}>{l}</tspan>)}
                </text>
              </g>
            </g>
          );
        })}
      </g>
    </svg>
  );
}
