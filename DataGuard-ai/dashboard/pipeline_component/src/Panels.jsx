// Smaller React views used on the working pages: run progress, one decision, the AI report card, the data map.
import React, { useRef, useState } from "react";
import Graph from "./graph.jsx";
import { DecisionRow, QualityCards } from "./scenes.jsx";
import { Button, FitScale, Icon } from "./ui.jsx";

const BADGE = { todo: ["Not yet", "text-soft"], ready: ["Ready", "text-blue"], done: ["Done", "text-green"], warn: ["Review", "text-amber"], fail: ["Attention", "text-red"] };

export function Strip({ steps, next, onSelect }) {
  return (
    <section className="pipeline" aria-label="Main pipeline">
      <ol className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line min-[720px]:grid-cols-6">
        {steps.map((s, i) => (
          <li key={s.id} className="min-w-0">
            <button type="button" onClick={() => onSelect(s.page)} aria-label={`${i + 1}. ${s.label}: ${BADGE[s.status][0]}. ${s.detail}`}
              className="flex h-full w-full flex-col bg-panel px-4 py-3 text-left transition-colors hover:bg-navy focus-visible:-outline-offset-2">
              <span className="block text-[17px] font-semibold">{s.label}</span>
              <span className={`block text-[15px] font-semibold ${BADGE[s.status][1]}`}>{BADGE[s.status][0]}</span>
              <span className="mt-0.5 block text-sm leading-snug wrap-anywhere text-soft">{s.detail}</span>
            </button>
          </li>
        ))}
      </ol>
      <p className="next mt-3 text-soft"><b className="text-green">Next:</b> {next}</p>
    </section>
  );
}

export function DecisionView({ task }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-panel px-6">
      <div className="min-w-[860px]"><DecisionRow task={task} showName={false} /></div>
      <div className="grid grid-cols-1 gap-8 border-t border-line py-5 min-[760px]:grid-cols-2">
        <div>
          <h3 className="mb-3 font-semibold text-blue">What the rules found</h3>
          <ul className="grid gap-2.5">
            {task.rules.map((r) => (
              <li key={r.id} className="flex gap-2.5 leading-snug">
                <Icon name={r.severity === "PASS" ? "check" : r.severity === "FAIL" ? "cross" : "person"} className={r.severity === "PASS" ? "text-green" : r.severity === "FAIL" ? "text-red" : "text-amber"} />
                <span>{r.plain}</span>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h3 className="mb-3 font-semibold text-blue">What the AI thought</h3>
          {task.ai && task.ai.p !== null
            ? <><p className="mb-3 leading-snug">The purpose is closest to the {task.ai.near_side} use <b>{task.ai.near}</b>.</p><FitScale ai={task.ai} /></>
            : <p className="text-soft">{task.ai ? "It had nothing to read, so it gave no opinion." : "The AI was switched off for this run."}</p>}
        </div>
      </div>
    </div>
  );
}

export const QualityView = ({ quality }) => <QualityCards quality={quality} />;

export function MapView({ nodes, edges, selected, highlightNodes, highlightEdges, onSelect }) {
  const [scale, setScale] = useState(1);
  const [off, setOff] = useState({ x: 0, y: 0 });
  const drag = useRef(null);
  const zoomBy = (f) => setScale((s) => Math.min(2.5, Math.max(0.5, s * f)));
  if (!nodes.length) return <p className="rounded-xl border border-dashed border-line p-5 text-soft">No recorded lineage in this run.</p>;
  return (
    <div className="rounded-xl border border-line bg-panel p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => zoomBy(1.2)} aria-label="Zoom in">+</Button>
        <Button onClick={() => zoomBy(1 / 1.2)} aria-label="Zoom out">−</Button>
        <Button onClick={() => { setScale(1); setOff({ x: 0, y: 0 }); }}>Reset</Button>
        <span className="ml-2 text-[15px] text-soft">Click a box to follow its path. Drag to move. Dashed arrows were planned, not seen happening.</span>
      </div>
      <Graph nodes={nodes} edges={edges} selected={selected} highlight={{ nodes: highlightNodes, edges: highlightEdges }} onSelect={onSelect}
        label="Data lineage graph" className="cursor-grab active:cursor-grabbing" transform={`translate(${off.x} ${off.y}) scale(${scale})`}
        onMouseDown={(e) => { if (!e.target.closest(".lnode")) drag.current = { x: e.clientX - off.x, y: e.clientY - off.y }; }}
        onMouseMove={(e) => drag.current && setOff({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y })}
        onMouseUp={() => { drag.current = null; }} onMouseLeave={() => { drag.current = null; }} />
    </div>
  );
}
