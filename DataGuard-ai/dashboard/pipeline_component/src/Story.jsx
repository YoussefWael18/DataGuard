import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { SCENES } from "./scenes.jsx";
import { Button, Icon } from "./ui.jsx";

// The Guided Story. All stops sit side by side on one long pipe; moving on slides the pipe like a camera following
// the data. The story waits at every stop until the viewer continues.
const TRAVEL = 1100;
const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function cargo(story, to) {  // what is travelling along the pipe towards each stop
  const n = story.tasks.length;
  return { data: story.dataset.label, clean: `${story.clean.rows_in.toLocaleString("en-US")} rows`, tasks: `${story.clean.rows_out.toLocaleString("en-US")} clean rows`,
    map: `${n} tasks`, rules: `${n} tasks`, ai: `${n} purposes`, quality: "The AI's answers", decision: "Both answers", evidence: `${n} decisions` }[to];
}

// A run with many tasks needs a taller picture. It is shrunk until it fits, and scrolls if it would become too small.
function Fit({ children }) {
  const ref = useRef(null);
  const [k, setK] = useState(1);
  useLayoutEffect(() => {
    const h = ref.current.offsetHeight;  // in the picture's own, unscaled pixels
    if (h > 366 / k + 1 && k > 0.62) setK(Math.max(0.6, k - 0.05));
  }, [k]);
  return (
    <div className="flex h-[398px] w-full overflow-y-auto px-10 py-4">
      <div ref={ref} style={{ zoom: k }} className="m-auto flex w-full justify-center">{children}</div>
    </div>
  );
}

export default function Story({ story, onOpen }) {
  const { stops } = story;
  const [at, setAt] = useState(0);
  const [moving, setMoving] = useState(null);
  const [auto, setAuto] = useState(false);
  const [zoom, setZoom] = useState(null);
  const [fit, setFit] = useState(1);
  const stage = useRef(null);
  const box = useRef(null);
  const last = stops.length - 1;
  const stop = stops[at];

  const go = useCallback((i) => {
    if (i < 0 || i > last || i === at || moving) return;
    setMoving(stops[i].id);
    setAt(i);
  }, [at, last, moving, stops]);
  useEffect(() => {
    if (!moving) return undefined;
    const id = setTimeout(() => setMoving(null), reduced ? 0 : TRAVEL);
    return () => clearTimeout(id);
  }, [moving]);
  useEffect(() => {
    if (!auto || moving) return undefined;
    if (at === last) { setAuto(false); return undefined; }
    const words = `${stop.what} ${stop.here} ${stop.why}`.split(" ").length;
    const id = setTimeout(() => go(at + 1), 3000 + words * 260);
    return () => clearTimeout(id);
  }, [auto, at, moving, go, last, stop]);

  // On a narrow window the pictures are scaled down as a whole, so nothing is cut off.
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setFit(Math.min(1, e.contentRect.width / 960)));
    ro.observe(stage.current);
    return () => ro.disconnect();
  }, []);

  // Full screen: scale the whole story to the screen, so it can be read from the back of a room.
  useEffect(() => {
    const fit = () => setZoom(document.fullscreenElement ? Math.min(window.innerWidth / 1200, window.innerHeight / 810) : null);
    document.addEventListener("fullscreenchange", fit);
    window.addEventListener("resize", fit);
    return () => { document.removeEventListener("fullscreenchange", fit); window.removeEventListener("resize", fit); };
  }, []);
  const present = () => (document.fullscreenElement ? document.exitFullscreen() : box.current.requestFullscreen());

  const onKey = (e) => {
    if (e.target.closest("svg [role=button]")) return;
    if (e.key === "ArrowRight") { setAuto(false); go(at + 1); }
    if (e.key === "ArrowLeft") { setAuto(false); go(at - 1); }
  };
  const parts = [["What it is", stop.what, "text-blue"], ["What happened here", stop.here, "text-green"], ["Why it matters", stop.why, "text-blue"]];

  return (
    <div ref={box} tabIndex={-1} onKeyDown={onKey} className={`story bg-void outline-none ${zoom ? "flex h-screen items-center justify-center" : ""}`}>
      <div style={zoom ? { zoom, width: 1160 } : undefined}>
        <ol className="flex gap-1" aria-label="Stops">
          {stops.map((s, i) => (
            <li key={s.id} className="min-w-0 flex-1">
              <button type="button" onClick={() => { setAuto(false); go(i); }} aria-current={i === at ? "step" : undefined} title={s.name}
                className={`w-full border-t-4 pt-2 text-left text-[15px] leading-tight font-semibold transition-colors ${i < at ? "border-blue text-soft hover:text-ink" : i === at ? "border-green text-ink" : "border-line text-soft hover:border-blue hover:text-ink"}`}>
                <span className="hidden min-[860px]:inline">{s.name}</span><span className="min-[860px]:hidden">{i + 1}</span>
              </button>
            </li>
          ))}
        </ol>

        <div className="mt-5 flex items-center justify-between gap-4">
          <h1 className="text-[clamp(24px,3.2vw,36px)] leading-tight font-extrabold tracking-tight text-balance" aria-live="polite">{stop.title}</h1>
          <div className="flex shrink-0 gap-2">
            <Button onClick={() => (at === last ? go(0) : setAuto(!auto))} icon={auto ? "pause" : "play"}>{at === last ? "Start again" : auto ? "Stop here" : "Play by itself"}</Button>
            {document.fullscreenEnabled && <Button onClick={present} icon="full">{zoom ? "Exit" : "Full screen"}</Button>}
          </div>
        </div>

        <div ref={stage} style={{ height: 400 * fit }} className={`relative mt-4 overflow-hidden rounded-xl border border-line bg-[#070A0E] ${moving ? "moving" : ""}`}>
          <div className="flex h-full ease-in-out" style={{ width: `${stops.length * 100}%`, transform: `translateX(-${(at * 100) / stops.length}%)`, transition: `transform ${TRAVEL}ms cubic-bezier(.65,0,.35,1)`, position: "relative" }}>
            <div className="pipe" />
            {stops.map((s, i) => {
              const Scene = SCENES[s.id];
              const on = i === at && !moving;
              return (
                <section key={s.id} inert={on ? undefined : ""} aria-hidden={!on}
                  className={`relative flex h-full items-center justify-center transition-opacity duration-300 ${on ? "" : "still opacity-0"}`} style={{ width: `${100 / stops.length}%` }}>
                  <div style={{ zoom: fit }} className="w-full">
                    {Math.abs(i - at) <= 1 && <Fit><Scene key={on ? "on" : "off"} story={story} on={on} /></Fit>}
                  </div>
                </section>
              );
            })}
          </div>
          {moving && (
            <div className="absolute top-1/2 left-1/2 rounded-lg border-2 border-green bg-pine px-5 py-3 text-lg font-semibold whitespace-nowrap animate-ride">{cargo(story, moving)}</div>
          )}
        </div>

        <div key={stop.id} className="mt-5 grid grid-cols-1 gap-x-8 gap-y-4 min-[760px]:min-h-[148px] min-[760px]:grid-cols-3">
          {parts.map(([k, text, tone], i) => (
            <div key={k} className="animate-rise" style={{ animationDelay: `${(moving ? 700 : 0) + i * 180}ms` }}>
              <h2 className={`mb-1 font-semibold ${tone}`}>{k}</h2><p className="text-[17px] leading-normal">{text}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 flex items-center justify-between gap-4 border-t border-line pt-4">
          <Button onClick={() => { setAuto(false); go(at - 1); }} disabled={at === 0} icon="back">Back</Button>
          <span className="stop-count text-[15px] text-soft">Stop {at + 1} of {stops.length}</span>
          {at < last
            ? <Button primary onClick={() => { setAuto(false); go(at + 1); }} iconAfter="next" className="min-w-52">Continue to {stops[at + 1].name}</Button>
            : <Button primary onClick={onOpen} iconAfter="next">Review the decisions</Button>}
        </div>
      </div>
    </div>
  );
}
