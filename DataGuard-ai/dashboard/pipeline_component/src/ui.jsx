import React from "react";

const PATHS = {
  check: "M4 12.5 9.5 18 20 6.5", cross: "M6 6l12 12M18 6 6 18",
  person: "M12 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20.5c.6-4 3.6-6 7.5-6s6.900 2 7.500 6",
  lock: "M7 11V8a5 5 0 0 1 10 0v3M5.500 11h13v9.500h-13z",
  play: "M7 4.500v15l12-7.500z", pause: "M8 5v14M16 5v14", full: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  next: "M5 12h14M13 6l6 6-6 6", back: "M19 12H5M11 6l-6 6 6 6", file: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7",
};
export function Icon({ name, size = 18, className = "" }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" className={`shrink-0 ${className}`}
      fill="none" stroke="currentColor" strokeWidth="2.200" strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name]} /></svg>
  );
}

export const VERDICT = {
  PASS: { words: "Allowed", icon: "check", text: "text-green", box: "border-green/50 bg-pine text-green", stroke: "#35D392", fill: "#0B3325" },
  WARN: { words: "Needs a person", icon: "person", text: "text-amber", box: "border-amber/50 bg-umber text-amber", stroke: "#F5BE55", fill: "#3A2A0A" },
  FAIL: { words: "Not allowed", icon: "cross", text: "text-red", box: "border-red/50 bg-wine text-red", stroke: "#FF7A7A", fill: "#401518" },
};
export function Verdict({ value, big, className = "", style }) {
  const v = VERDICT[value];
  if (!v) return null;
  return (
    <span style={style} className={`inline-flex items-center gap-2 rounded-md border font-semibold whitespace-nowrap ${v.box} ${big ? "px-4 py-2 text-lg" : "px-2.5 py-1 text-[15px]"} ${className}`}>
      <Icon name={v.icon} size={big ? 21 : 16} />{v.words}
    </span>
  );
}

const AI_TONE = { COMPATIBLE: "border-green/50 text-green", UNCERTAIN: "border-amber/50 text-amber", INCOMPATIBLE: "border-red/50 text-red" };
export function AiVerdict({ ai, className = "" }) {
  const tone = (ai && AI_TONE[ai.label]) || "border-line text-soft";
  return <span className={`inline-flex items-center rounded-md border bg-void px-2.5 py-1 text-[15px] font-semibold whitespace-nowrap ${tone} ${className}`}>{ai ? ai.words : "Switched off"}</span>;
}

export function Button({ primary, icon, iconAfter, className = "", children, ...props }) {
  return (
    <button type="button" {...props}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-4 text-[15px] font-semibold transition-colors disabled:opacity-35 ${primary
        ? "border-green bg-green text-void enabled:hover:bg-[#5BE3AB]" : "border-line bg-raised text-ink enabled:hover:border-blue enabled:hover:bg-navy"} ${className}`}>
      {icon && <Icon name={icon} />}{children}{iconAfter && <Icon name={iconAfter} />}
    </button>
  );
}

export function Column({ name, restricted, className = "", style }) {
  return (
    <span style={style} className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[13.5px] ${restricted ? "border-amber/50 bg-umber text-amber" : "border-line bg-void text-ink"} ${className}`}>
      {restricted && <Icon name="lock" size={13} />}{name}
    </span>
  );
}

export const delay = (ms) => ({ animationDelay: `${ms}ms` });

// The AI's answer as a position between "does not fit" and "fits". The zone borders are the calibrated thresholds.
export function FitScale({ ai, start = 0, labels = true }) {
  const pct = (x) => `${Math.max(0, Math.min(1, x)) * 100}%`;
  return (
    <div>
      <div className="relative h-4 rounded-sm" style={{ background: `linear-gradient(90deg, #7A2A2E ${pct(ai.t_low)}, #6B5118 ${pct(ai.t_low)} ${pct(ai.t_high)}, #17704E ${pct(ai.t_high)})` }}>
        <span className="absolute -top-1.5 h-7 w-2 -translate-x-1/2 rounded-sm border-2 border-void bg-ink transition-[left] animate-pop"
          style={{ left: `clamp(4px, ${pct(ai.p)}, calc(100% - 4px))`, ...delay(start) }} />
      </div>
      {labels && (
        <div className="relative mt-1.5 h-5 text-sm text-soft">
          <span className="absolute left-0">Does not fit</span>
          <span className="absolute -translate-x-1/2" style={{ left: pct((ai.t_low + ai.t_high) / 2) }}>Not sure</span>
          <span className="absolute right-0">Fits</span>
        </div>
      )}
    </div>
  );
}

// Counts drawn as one square per example, so "9 of 20" can be seen and not only read.
export function Squares({ total, filled, tone = "bg-green", start = 0 }) {
  return (
    <div className="flex flex-wrap gap-1" aria-hidden="true">
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={`size-4 rounded-[3px] animate-pop ${i < filled ? tone : "border border-line bg-raised"}`} style={delay(start + i * 18)} />
      ))}
    </div>
  );
}
