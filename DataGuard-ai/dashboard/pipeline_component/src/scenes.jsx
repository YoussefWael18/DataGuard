// One picture per stop of the Guided Story. Each scene only draws recorded values passed from Python.
import React, { useEffect, useState } from "react";
import Graph from "./graph.jsx";
import { AiVerdict, Button, Column, FitScale, Icon, Squares, Verdict, delay } from "./ui.jsx";

const Card = ({ className = "", ...p }) => <div {...p} className={`rounded-xl border border-line bg-panel ${className}`} />;
const Purpose = ({ task, className = "" }) => (
  <p className={`${task.purpose ? "text-ink" : "text-amber"} ${className}`}>{task.purpose ? `“${task.purpose}”` : "No purpose given"}</p>
);
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function useCount(target, on) {
  const [n, setN] = useState(target);
  useEffect(() => {
    if (!on || reduced) { setN(target); return undefined; }
    const t0 = performance.now();
    let id;
    const tick = (t) => {
      const k = Math.max(0, Math.min(1, (t - t0 - 500) / 900));
      setN(Math.round(target * (1 - (1 - k) ** 3)));
      if (k < 1) id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [target, on]);
  return n.toLocaleString("en-US");
}

function Data({ story, on }) {
  const { dataset } = story;
  return (
    <Card className="w-[min(700px,86%)] overflow-hidden">
      <div className="flex items-baseline justify-between gap-4 border-b border-line bg-navy px-5 py-3">
        <span className="font-semibold">{dataset.label}</span>
        <span><b className="text-2xl tabular-nums">{useCount(dataset.rows, on)}</b> rows</span>
      </div>
      <div className="p-5">
        <p className="mb-3 text-soft">Columns in the table</p>
        <div className="flex flex-wrap gap-2">
          {dataset.columns.map((c, i) => <Column key={c.name} {...c} className="animate-rise" style={delay(400 + i * 80)} />)}
        </div>
        <p className="mt-4 flex items-center gap-2 text-[15px] text-amber"><Icon name="lock" size={15} /> Protected column: sensitive, use with care</p>
      </div>
    </Card>
  );
}

function Clean({ story, on }) {
  const c = story.clean;
  const out = useCount(c.rows_out, on);
  const Side = ({ value, label, tone }) => (
    <Card className="w-52 px-5 py-6 text-center"><b className={`block text-5xl tabular-nums ${tone}`}>{value}</b><span className="text-soft">{label}</span></Card>
  );
  return (
    <div className="flex w-full items-center justify-evenly">
      <Side value={c.rows_in.toLocaleString("en-US")} label="rows in" tone="text-blue" />
      <Card className="w-64 border-blue/50 p-6">
        <p className="mb-4 text-center text-lg font-semibold">Filter</p>
        {["Remove repeated rows", "Fill in the blanks"].map((t, i) => (
          <p key={t} className="flex items-center gap-2.5 py-1.5 animate-rise" style={delay(600 + i * 400)}><Icon name="check" className="text-green" />{t}</p>
        ))}
      </Card>
      <Side value={out} label="rows out" tone="text-green" />
    </div>
  );
}

const TaskGrid = ({ tasks, children }) => (
  <div className={`grid w-full ${tasks.length >= 4 ? "grid-cols-4 gap-4" : tasks.length === 3 ? "grid-cols-3 gap-6" : tasks.length === 2 ? "grid-cols-2 gap-6" : "max-w-md grid-cols-1"}`}>
    {tasks.map((t, i) => (
      <Card key={t.id} className="flex min-w-0 flex-col p-5 animate-rise" style={delay(300 + i * 250)}>
        <h3 className="text-[17px] leading-snug font-semibold">{t.name}</h3>
        {children(t, i)}
      </Card>
    ))}
  </div>
);

function Tasks({ story }) {
  return (
    <TaskGrid tasks={story.tasks}>
      {(t) => (
        <>
          <p className="mt-3 text-sm text-soft">Its purpose</p><Purpose task={t} />
          <p className="mt-3 mb-1.5 text-sm text-soft">Columns it wants</p>
          <div className="flex flex-wrap gap-1.5">{t.fields.map((f) => <Column key={f.name} {...f} />)}</div>
          {t.failed && <p className="mt-3 text-red">This task stopped with an error.</p>}
        </>
      )}
    </TaskGrid>
  );
}

function DataMap({ story, on }) {
  const steps = story.map;
  const [n, setN] = useState(on && !reduced ? 0 : steps.length);
  const [picked, setPicked] = useState(null);
  useEffect(() => {
    if (!on || n >= steps.length) return undefined;
    const id = setTimeout(() => setN(n + 1), n === 0 ? 700 : 650);
    return () => clearTimeout(id);
  }, [on, n, steps.length]);
  const nodes = new Set(steps.slice(0, n).flatMap((s) => s.nodes));
  const edges = new Set(steps.slice(0, n).flatMap((s) => s.edges.map(([a, b]) => `${a}->${b}`)));
  const node = story.nodes.find((x) => x.id === picked);
  return (
    <Card className="w-full p-4">
      <Graph nodes={story.nodes} edges={story.edges} shownNodes={nodes} shownEdges={edges} selected={picked} colored={false}
        onSelect={setPicked} label={`Data map: ${nodes.size} of ${story.nodes.length} boxes drawn`} className="max-h-[300px]" />
      <div className="mt-3 flex min-h-11 items-center justify-between gap-4 text-[15px] text-soft">
        <span aria-live="polite">{node ? <><b className="text-ink">{node.id.replace(/_/g, " ")}:</b> {node.plain}</> : "Click any box to see what it is. A dashed arrow was planned, not seen happening."}</span>
        <Button onClick={() => { setPicked(null); setN(0); }} disabled={n < steps.length}>Draw it again</Button>
      </div>
    </Card>
  );
}

function Rules({ story }) {
  return (
    <TaskGrid tasks={story.tasks}>
      {(t, i) => (
        <>
          <ul className="my-4 grid gap-3">
            {t.rules.map((r, k) => (
              <li key={r.id} className="flex gap-2.5 leading-snug animate-rise" style={delay(900 + i * 350 + k * 250)}>
                <Icon name={r.severity === "PASS" ? "check" : r.severity === "FAIL" ? "cross" : "person"}
                  className={`mt-0.5 ${r.severity === "PASS" ? "text-green" : r.severity === "FAIL" ? "text-red" : "text-amber"}`} />{r.plain}
              </li>
            ))}
          </ul>
          <Verdict value={t.policy} className="mt-auto self-start animate-pop" style={delay(1500 + i * 350)} />
        </>
      )}
    </TaskGrid>
  );
}

function Ai({ story }) {
  if (!story.meta.hybrid) return <Card className="p-8 text-lg">The AI was switched off for this run.</Card>;
  return (
    <Card className="w-full divide-y divide-line px-6">
      {story.tasks.map((t, i) => (
        <div key={t.id} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_130px] items-center gap-8 py-4 animate-rise" style={delay(300 + i * 350)}>
          <div><p className="text-sm text-soft">{t.name}</p><Purpose task={t} className="text-[17px] font-semibold" /></div>
          {t.ai && t.ai.p !== null ? (
            <div>
              <p className="mb-2.5 text-[15px] text-soft">Closest to the {t.ai.near_side} use <b className="text-ink">{t.ai.near}</b></p>
              <FitScale ai={t.ai} start={900 + i * 350} />
            </div>
          ) : <p className="text-soft">There is no text to compare, so the AI gives no opinion.</p>}
          <AiVerdict ai={t.ai} className="justify-self-end" />
        </div>
      ))}
    </Card>
  );
}

export function QualityCards({ quality, stack = true }) {
  const q = quality.together, r = quality.rules_only;
  const items = [
    { n: q.wrong_approvals, of: q.not_valid, title: "Wrong approvals", tone: "bg-red", num: q.wrong_approvals ? "text-red" : "text-green",
      text: `Out of ${q.not_valid} purposes that should not be approved, it approved ${q.wrong_approvals || "none"}. This matters most.${r.wrong_approvals ? "" : " The rules alone made no such mistake either."}` },
    { n: q.valid_approved, of: q.valid, title: "Good uses approved", tone: "bg-green", num: "text-green",
      text: `The rules alone approved ${r.valid_approved || "none"}. The other ${q.valid - q.valid_approved} went to a person instead of being refused.` },
    { n: q.as_expected, of: q.total, title: "Answers as expected", tone: "bg-blue", num: "text-blue",
      text: `The rules alone got ${r.as_expected}. ${q.misses_to_person === q.total - q.as_expected ? "Every miss was a cautious one: it asked a person." : `${q.misses_to_person} of the misses were sent to a person.`}` },
  ];
  return (
    <div className={`grid w-full gap-6 ${stack ? "grid-cols-1 min-[700px]:grid-cols-3" : "grid-cols-3"}`}>
      {items.map((x, i) => (
        <Card key={x.title} className="p-5 animate-rise" style={delay(200 + i * 250)}>
          <h3 className="text-[17px] font-semibold">{x.title}</h3>
          <p className="my-2"><b className={`text-5xl tabular-nums ${x.num}`}>{x.n}</b><span className="ml-2 text-lg text-soft">of {x.of}</span></p>
          <Squares total={x.of} filled={x.n} tone={x.tone} start={500 + i * 250} />
          <p className="mt-3.5 leading-snug text-soft">{x.text}</p>
        </Card>
      ))}
    </div>
  );
}

export function DecisionRow({ task: t, start = 0, showName = true }) {
  return (
    <div className="grid grid-cols-[minmax(0,1.1fr)_152px_132px_24px_188px_minmax(0,1.3fr)] items-center gap-x-4 py-4">
      <div>{showName ? <p className="text-[17px] leading-snug font-semibold">{t.name}</p> : <><p className="text-sm text-soft">Purpose</p><Purpose task={t} className="font-semibold" /></>}</div>
      <div className="animate-rise" style={delay(start + 200)}><p className="mb-1 text-sm text-soft">Rules said</p><Verdict value={t.policy} /></div>
      <div className="animate-rise" style={delay(start + 450)}><p className="mb-1 text-sm text-soft">AI said</p><AiVerdict ai={t.ai} /></div>
      <Icon name="next" size={24} className="text-blue" />
      <Verdict value={t.final} big className="animate-pop" style={delay(start + 800)} />
      <p className="text-[15px] leading-snug text-soft animate-rise" style={delay(start + 950)}>{t.because}</p>
    </div>
  );
}

const Decision = ({ story }) => (
  <Card className="w-full divide-y divide-line px-6">{story.tasks.map((t, i) => <DecisionRow key={t.id} task={t} start={200 + i * 500} />)}</Card>
);

function Evidence({ story }) {
  return (
    <TaskGrid tasks={story.tasks}>
      {(t, i) => (
        <>
          <div className="my-4 flex items-center gap-3 text-blue"><Icon name="file" size={40} />
            <div className="text-[15px] text-ink">
              {["What was checked", "What was found", "The reason"].map((x, k) => <p key={x} className="flex items-center gap-2 animate-rise" style={delay(600 + i * 250 + k * 150)}><Icon name="check" size={15} className="text-green" />{x}</p>)}
            </div>
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-3"><Verdict value={t.final} /></div>
        </>
      )}
    </TaskGrid>
  );
}

const Quality = ({ story }) => <QualityCards quality={story.quality} stack={false} />;
export const SCENES = { data: Data, clean: Clean, tasks: Tasks, map: DataMap, rules: Rules, ai: Ai, quality: Quality, decision: Decision, evidence: Evidence };
