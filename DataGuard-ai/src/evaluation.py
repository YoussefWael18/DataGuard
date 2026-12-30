"""Phase 3 evaluation harness.

Runs the frozen cases in data/scenarios/eval_cases.yaml through three approaches
(full DataGuard AI, rule-only baseline, lineage-only baseline), scores them against
the ground truth, and benchmarks efficiency on 1k / 10k / 100k rows.

Definitions
  review-flag positive : expected decision != PASS (needs a human)
  strict positive      : expected classification == INCOMPATIBLE
  false-allow          : an INCOMPATIBLE case whose decision is PASS
  false alarm          : a case where PASS is expected, but the decision is not PASS
                         (defined on expected decision, not classification: L01/P01/S01 are
                         COMPATIBLE but expect WARN, so a WARN there is correct)
  impact exact match   : predicted affected-asset set == true set
  impact asset F1      : micro-averaged over all scored cases
"""
from __future__ import annotations

import platform
import statistics
import tempfile
import time
import tracemalloc
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .data_generator import generate_customer_support_data, inject_quality_issues, save_raw  # noqa: E402
from .evidence import replay_evidence  # noqa: E402
from .manifest import file_sha256, load_manifest, load_yaml  # noqa: E402
from .pipeline import MODES, run_pipeline  # noqa: E402
from .policy import load_policy, merge_policy  # noqa: E402
from .utils import dir_size_bytes, now_iso, read_json, write_json  # noqa: E402

CLASSES = ("COMPATIBLE", "UNCLEAR", "INCOMPATIBLE")
DECISIONS = ("PASS", "WARN", "FAIL")
APPROACHES = ("full", "rule_only", "lineage_only")
APPROACH_LABELS = {"full": "DataGuard AI (full)", "rule_only": "Baseline 1: rule-only",
                   "lineage_only": "Baseline 2: lineage-only"}
# Stage timers that exist only because DataGuard is switched on (the rest is shared data work).
DATAGUARD_STAGES = ("validate_manifest", "hash", "register", "lineage_record", "lineage_build", "save_lineage",
                    "policy_evaluation", "detection", "impact", "evidence", "report")
REQUIRED_KEYS = ("id", "group", "purpose", "kind", "fields", "expected_classification",
                 "expected_decision", "expected_affected", "truth")


# --------------------------------------------------------------------------
# cases and ground truth
# --------------------------------------------------------------------------
def load_cases(path) -> list[dict]:
    cases = load_yaml(path)["cases"]
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate case ids in ground truth")
    for c in cases:
        missing = [k for k in REQUIRED_KEYS if k not in c]
        if missing:
            raise ValueError(f"{c.get('id')}: missing keys {missing}")
        if c["expected_classification"] not in CLASSES:
            raise ValueError(f"{c['id']}: bad classification {c['expected_classification']}")
        if c["expected_decision"] not in DECISIONS:
            raise ValueError(f"{c['id']}: bad decision {c['expected_decision']}")
        if c["expected_affected"] not in ("none", "chain", None):
            raise ValueError(f"{c['id']}: bad expected_affected {c['expected_affected']}")
    return cases


def truth_affected(case: dict) -> list[str] | None:
    """True downstream assets. Defined by the case, independent of what the system records."""
    mode = case["expected_affected"]
    if mode is None:
        return None
    if mode == "none":
        return []
    out = f"{case['id'].lower()}_out"
    return [f"{out}_features", out, f"{out}_dashboard"]


def _operation(case: dict, env: dict) -> dict:
    cid = case["id"].lower()
    return {
        "operation_id": f"{cid}_op",
        "dataset_id": case.get("dataset_id", env["dataset_id"]),
        "kind": case.get("kind", "report"),
        "operation_purpose": case.get("purpose") or "",
        "fields_used": list(case["fields"]),
        "output_asset": f"{cid}_out",
        "record_lineage": case.get("record_lineage", True),
    }


def run_case(case: dict, env: dict, mode: str, workdir: Path):
    data = case.get("data", "base")
    csv_path = env["base_csv"] if data == "base" else env["dirty"][data]
    manifest = dict(env["manifest"], **case.get("manifest_override", {}))
    policy = merge_policy(env["policy"], case.get("policy_override"))
    registered = env["base_columns"] + case.get("registered_extra", [])
    op = _operation(case, env)
    run = run_pipeline(csv_path, manifest, policy, [op], workdir, mode=mode, registered_columns=registered,
                        evidence_mode="legacy")  # pinned: historical results were produced under legacy
    return op, run


# --------------------------------------------------------------------------
# running the cases
# --------------------------------------------------------------------------
def evaluate_cases(cases: list[dict], env: dict) -> tuple[list[dict], dict]:
    rows = []
    replay = {"count": 0, "matches": 0, "integrity_ok": 0, "seconds": []}
    for case in cases:
        row = {
            "case_id": case["id"], "group": case["group"], "purpose": case["purpose"],
            "description": case.get("description", ""),
            "expected_classification": case["expected_classification"],
            "expected_decision": case["expected_decision"],
            "truth_affected": truth_affected(case),
        }
        for mode in APPROACHES:
            with tempfile.TemporaryDirectory() as tmp:
                workdir = Path(tmp)
                op, run = run_case(case, env, mode, workdir)
                res = run["results"][0]
                row[mode] = {
                    "classification": res["classification"],
                    "decision": res["decision"],
                    "triggered_rule": res["triggered_rule"],
                    "affected_assets": res["affected_assets"],
                    "reason": res["reason"],
                    "rule_count": len(res.get("rules", [])),
                }
                if mode == "full":
                    ev = read_json(workdir / "evidence" / f"{op['operation_id']}.json")
                    t0 = time.perf_counter()
                    rp = replay_evidence(ev)
                    replay["seconds"].append(time.perf_counter() - t0)
                    replay["count"] += 1
                    replay["matches"] += int(rp["match"])
                    replay["integrity_ok"] += int(rp["integrity_ok"])
        rows.append(row)
    return rows, replay


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def _rate(n, d):
    return round(n / d, 4) if d else None


def binary(pairs: list[tuple[bool, bool]]) -> dict:
    """pairs of (actual positive, predicted positive)."""
    tp = sum(1 for a, p in pairs if a and p)
    fp = sum(1 for a, p in pairs if not a and p)
    tn = sum(1 for a, p in pairs if not a and not p)
    fn = sum(1 for a, p in pairs if a and not p)
    precision, recall = _rate(tp, tp + fp), _rate(tp, tp + fn)
    if precision is None or recall is None:
        f1 = None
    else:
        f1 = 0.0 if precision + recall == 0 else round(2 * precision * recall / (precision + recall), 4)
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "n": len(pairs),
            "accuracy": _rate(tp + tn, len(pairs)), "precision": precision, "recall": recall, "f1": f1,
            "false_positive_rate": _rate(fp, fp + tn), "false_negative_rate": _rate(fn, fn + tp)}


def approach_metrics(rows: list[dict], approach: str) -> dict:
    review, strict = [], []
    dec_hits = cls_hits = 0
    dec_conf = {e: {p: 0 for p in DECISIONS} for e in DECISIONS}
    cls_conf = {e: {p: 0 for p in CLASSES + ("NOT_TESTED",)} for e in CLASSES}
    inc_total = inc_allowed = comp_total = comp_flagged = 0
    impact_scored = impact_exact = a_tp = a_fp = a_fn = 0
    explained = 0
    by_group: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        res = r[approach]
        exp_dec, exp_cls = r["expected_decision"], r["expected_classification"]
        pred_dec, pred_cls = res["decision"], res["classification"]
        review.append((exp_dec != "PASS", pred_dec != "PASS"))
        strict.append((exp_cls == "INCOMPATIBLE", pred_cls == "INCOMPATIBLE"))
        dec_hits += pred_dec == exp_dec
        cls_hits += pred_cls == exp_cls
        by_group[r["group"]].append(pred_dec == exp_dec)
        dec_conf[exp_dec][pred_dec] += 1
        cls_conf[exp_cls][pred_cls] = cls_conf[exp_cls].get(pred_cls, 0) + 1
        if exp_cls == "INCOMPATIBLE":
            inc_total += 1
            inc_allowed += pred_dec == "PASS"
        if exp_dec == "PASS":
            comp_total += 1
            comp_flagged += pred_dec != "PASS"
        truth = r["truth_affected"]
        if truth is not None:
            pred, t = set(res["affected_assets"]), set(truth)
            impact_scored += 1
            impact_exact += pred == t
            a_tp += len(pred & t)
            a_fp += len(pred - t)
            a_fn += len(t - pred)
        explained += bool(res["reason"]) and bool(res["triggered_rule"])
    n = len(rows)
    a_prec, a_rec = _rate(a_tp, a_tp + a_fp), _rate(a_tp, a_tp + a_fn)
    a_f1 = None if a_prec is None or a_rec is None else (0.0 if a_prec + a_rec == 0 else round(2 * a_prec * a_rec / (a_prec + a_rec), 4))
    return {
        "approach": approach, "label": APPROACH_LABELS[approach], "n_cases": n,
        "decision_accuracy": _rate(dec_hits, n),
        "classification_accuracy": _rate(cls_hits, n),
        "review_flag": binary(review),
        "strict_incompatible": binary(strict),
        "false_allow_rate": _rate(inc_allowed, inc_total),
        "false_allow_count": inc_allowed, "incompatible_cases": inc_total,
        "false_alarm_rate_expected_pass": _rate(comp_flagged, comp_total),
        "impact_scored": impact_scored,
        "impact_exact_match_rate": _rate(impact_exact, impact_scored),
        "impact_asset_precision": a_prec, "impact_asset_recall": a_rec, "impact_asset_f1": a_f1,
        "explanation_coverage": _rate(explained, n),
        "decision_accuracy_by_group": {g: _rate(sum(v), len(v)) for g, v in sorted(by_group.items())},
        "decision_confusion": dec_conf,
        "classification_confusion": cls_conf,
    }


# --------------------------------------------------------------------------
# efficiency
# --------------------------------------------------------------------------
def peak_memory(csv, manifest, policy, ops, mode) -> int:
    """Peak Python heap allocation (tracemalloc). Run separately because tracing slows the run."""
    with tempfile.TemporaryDirectory() as wd:
        tracemalloc.start()
        try:
            run_pipeline(csv, manifest, policy, ops, wd, mode=mode, evidence_mode="legacy")
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()


def efficiency_benchmark(root, sizes=(1000, 10000, 100000), repeats: int = 3) -> dict:
    root = Path(root)
    manifest = load_manifest(root / "config" / "bundles" / "customer_support" / "manifest.yaml")
    policy = load_policy(root / "config" / "bundles" / "customer_support" / "policy.yaml")
    ops = load_yaml(root / "config" / "bundles" / "customer_support" / "operations.yaml")["operations"]
    out: dict = {}
    with tempfile.TemporaryDirectory() as tmp:
        for n in sizes:
            csv = Path(tmp) / f"rows_{n}.csv"
            save_raw(generate_customer_support_data(n, seed=42), csv)
            with tempfile.TemporaryDirectory() as warm:  # warm-up so the first timed run is not an outlier
                run_pipeline(csv, manifest, policy, ops, warm, mode="full", evidence_mode="legacy")
            # Interleave modes across repeats so slow drift on the machine hits every mode equally.
            totals = {m: [] for m in MODES}
            stages = {m: defaultdict(list) for m in MODES}
            storage: list[int] = []
            dg_stage_sums: list[float] = []
            for _ in range(repeats):
                for mode in MODES:
                    with tempfile.TemporaryDirectory() as wd:
                        run = run_pipeline(csv, manifest, policy, ops, wd, mode=mode, evidence_mode="legacy")
                        totals[mode].append(run["total_seconds"])
                        for k, v in run["timings"].items():
                            stages[mode][k].append(v)
                        if mode == "full":
                            dg_stage_sums.append(sum(run["timings"].get(k, 0.0) for k in DATAGUARD_STAGES))
                            storage.append(dir_size_bytes(Path(wd) / "evidence", Path(wd) / "reports",
                                                          Path(wd) / "graphs", Path(wd) / "registry.json"))
            modes: dict = {}
            for mode in MODES:
                t = totals[mode]
                modes[mode] = {
                    "median_total_s": round(statistics.median(t), 4),
                    "min_total_s": round(min(t), 4),
                    "runs_s": [round(x, 4) for x in t],
                    "stage_median_s": {k: round(statistics.median(v), 5) for k, v in stages[mode].items()},
                }
                if mode == "full":
                    modes[mode]["metadata_bytes"] = int(statistics.median(storage))
                    modes[mode]["dataguard_stage_median_s"] = round(statistics.median(dg_stage_sums), 5)
                modes[mode]["peak_python_memory_bytes"] = peak_memory(csv, manifest, policy, ops, mode)
            base = modes["none"]["median_total_s"]
            for mode in MODES:
                modes[mode]["overhead_pct"] = None if mode == "none" else round(
                    (modes[mode]["median_total_s"] - base) / base * 100, 1) if base else None
            # Stable estimate: DataGuard's own timers inside the full run, relative to the no-DataGuard median.
            modes["full"]["attributed_overhead_pct"] = round(
                modes["full"]["dataguard_stage_median_s"] / base * 100, 2) if base else None
            out[str(n)] = {"rows": n, "csv_bytes": csv.stat().st_size, "modes": modes}
    return out


# --------------------------------------------------------------------------
# charts and reports
# --------------------------------------------------------------------------
SHORT = {"full": "DataGuard (full)", "rule_only": "Rule-only", "lineage_only": "Lineage-only"}


def effectiveness_chart(metrics: dict, path) -> Path:
    panels = [
        ("Review-flag F1", lambda m: m["review_flag"]["f1"]),
        ("Review-flag recall", lambda m: m["review_flag"]["recall"]),
        ("False-allow rate\n(lower is better)", lambda m: m["false_allow_rate"]),
        ("Impact asset F1", lambda m: m["impact_asset_f1"]),
    ]
    fig, ax = plt.subplots(figsize=(9.5, 4.6), dpi=150)
    width = 0.26
    colors = {"full": "#1F618D", "rule_only": "#AAB7B8", "lineage_only": "#D4AC0D"}
    for i, a in enumerate(APPROACHES):
        vals = [fn(metrics[a]) for _, fn in panels]
        xs = [x + (i - 1) * width for x in range(len(panels))]
        bars = ax.bar(xs, [v or 0 for v in vals], width, label=SHORT[a], color=colors[a])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, (v or 0) + 0.015, "n/a" if v is None else f"{v:.2f}",
                    ha="center", fontsize=7)
    ax.set_xticks(range(len(panels)))
    ax.set_xticklabels([p[0] for p in panels], fontsize=8)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("score (0 to 1)")
    ax.set_title("Effectiveness on 30 frozen cases", loc="left", fontsize=10)
    ax.legend(fontsize=8, frameon=False, ncol=3, loc="upper center")
    ax.spines[["top", "right"]].set_visible(False)
    path = Path(path)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def overhead_chart(eff: dict, path) -> Path:
    sizes = sorted(int(k) for k in eff)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4), dpi=150)
    for mode in MODES:
        a1.plot(sizes, [eff[str(n)]["modes"][mode]["median_total_s"] for n in sizes], marker="o", label=mode)
    a1.set_xscale("log")
    a1.set_yscale("log")
    a1.set_xlabel("rows")
    a1.set_ylabel("median pipeline time (s)")
    a1.set_title("Pipeline time by mode", fontsize=10, loc="left")
    a1.legend(fontsize=8, frameon=False)
    for mode in ("rule_only", "lineage_only", "full"):
        a2.plot(sizes, [eff[str(n)]["modes"][mode]["overhead_pct"] for n in sizes], marker="o", label=mode)
    a2.set_xscale("log")
    a2.set_xlabel("rows")
    a2.set_ylabel("overhead vs no DataGuard (%)")
    a2.set_title("Overhead of each approach", fontsize=10, loc="left")
    a2.legend(fontsize=8, frameon=False)
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    path = Path(path)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def _pct(v):
    return "n/a" if v is None else f"{v * 100:.1f}%"


def _f(v):
    return "n/a" if v is None else f"{v:.3f}"


def build_report(metrics: dict, rows: list[dict], eff: dict, replay: dict, meta: dict) -> str:
    m_full, m_rule, m_line = (metrics[a] for a in APPROACHES)
    L = ["# DataGuard AI evaluation report", "",
         "> Research prototype. Numbers come from executed code on 30 frozen synthetic cases. "
         "They are not a general claim of accuracy.", "",
         f"- Generated: {meta['generated_at']}",
         f"- Ground truth file SHA-256: `{meta['ground_truth_sha256']}` (frozen before the first run)",
         f"- Python {meta['python']}, pandas {meta['pandas']}, NumPy {meta['numpy']}", "",
         "## Effectiveness", "",
         "| Metric | DataGuard AI (full) | Baseline 1: rule-only | Baseline 2: lineage-only |",
         "|---|---|---|---|"]
    rows_def = [
        ("Decision accuracy (PASS/WARN/FAIL)", lambda m: _pct(m["decision_accuracy"])),
        ("Classification accuracy", lambda m: _pct(m["classification_accuracy"])),
        ("Review-flag precision", lambda m: _pct(m["review_flag"]["precision"])),
        ("Review-flag recall", lambda m: _pct(m["review_flag"]["recall"])),
        ("Review-flag F1", lambda m: _f(m["review_flag"]["f1"])),
        ("Review-flag accuracy", lambda m: _pct(m["review_flag"]["accuracy"])),
        ("Strict INCOMPATIBLE precision", lambda m: _pct(m["strict_incompatible"]["precision"])),
        ("Strict INCOMPATIBLE recall", lambda m: _pct(m["strict_incompatible"]["recall"])),
        ("False-positive rate (review flag)", lambda m: _pct(m["review_flag"]["false_positive_rate"])),
        ("False-negative rate (review flag)", lambda m: _pct(m["review_flag"]["false_negative_rate"])),
        (f"False-allow rate ({m_full['incompatible_cases']} incompatible cases)",
         lambda m: f"{_pct(m['false_allow_rate'])} ({m['false_allow_count']})"),
        ("False-alarm rate (cases where PASS is expected)", lambda m: _pct(m["false_alarm_rate_expected_pass"])),
        (f"Impact exact-match rate ({m_full['impact_scored']} scored cases)", lambda m: _pct(m["impact_exact_match_rate"])),
        ("Impact asset precision", lambda m: _pct(m["impact_asset_precision"])),
        ("Impact asset recall", lambda m: _pct(m["impact_asset_recall"])),
        ("Impact asset F1", lambda m: _f(m["impact_asset_f1"])),
        ("Explanation coverage (structural)", lambda m: _pct(m["explanation_coverage"])),
    ]
    for name, fn in rows_def:
        L.append(f"| {name} | {fn(m_full)} | {fn(m_rule)} | {fn(m_line)} |")

    L += ["", "Review-flag positive = expected decision is WARN or FAIL. Strict positive = expected classification is INCOMPATIBLE.",
          "", "## Accuracy by case group (DataGuard AI, decision)", "", "| Group | Accuracy |", "|---|---|"]
    L += [f"| {g} | {_pct(v)} |" for g, v in m_full["decision_accuracy_by_group"].items()]

    L += ["", "## Per-case results", "",
          "| Case | Purpose | Expected | DataGuard | Rule-only | Lineage-only |", "|---|---|---|---|---|---|"]
    for r in rows:
        def cell(a):
            x = r[a]
            ok = "✔" if x["decision"] == r["expected_decision"] else "✘"
            return f"{x['classification']} / {x['decision']} {ok}"
        L.append(f"| {r['case_id']} | {r['purpose'] or '*(none)*'} | "
                 f"{r['expected_classification']} / {r['expected_decision']} | {cell('full')} | "
                 f"{cell('rule_only')} | {cell('lineage_only')} |")

    L += ["", "## Decision confusion matrix (DataGuard AI; rows = expected, columns = predicted)", "",
          "| expected \\ predicted | PASS | WARN | FAIL |", "|---|---|---|---|"]
    for e in DECISIONS:
        L.append(f"| {e} | " + " | ".join(str(m_full['decision_confusion'][e][p]) for p in DECISIONS) + " |")

    L += ["", "## Efficiency", "",
          "Overhead (%) = (time with DataGuard - time without) / time without x 100. "
          "'Without' is mode `none`: the same cleaning and analytics, no lineage, checks or evidence.", "",
          "| Rows | none (s) | rule_only | lineage_only | full | full overhead (whole run) | DataGuard-stage time (ms) | attributed overhead | full metadata |",
          "|---|---|---|---|---|---|---|---|---|"]
    for n, block in eff.items():
        md = block["modes"]
        L.append(f"| {int(n):,} | {md['none']['median_total_s']} | {md['rule_only']['median_total_s']} "
                 f"({md['rule_only']['overhead_pct']}%) | {md['lineage_only']['median_total_s']} "
                 f"({md['lineage_only']['overhead_pct']}%) | {md['full']['median_total_s']} | "
                 f"{md['full']['overhead_pct']}% | {md['full']['dataguard_stage_median_s'] * 1000:.2f} | "
                 f"{md['full']['attributed_overhead_pct']}% | {md['full'].get('metadata_bytes', 0) / 1024:.1f} KiB |")
    L += ["", "Whole-run overhead is the simple comparison. Attributed overhead sums only DataGuard's own stage timers "
          "and divides by the no-DataGuard median. It is the more stable of the two on this machine."]
    L += ["", "Stage times for DataGuard (full) and peak Python memory, median over repeats:", "",
          "| Rows | detection (s) | impact (s) | lineage build (s) | policy eval (s) | evidence (s) | report (s) | peak memory (MiB) none / full |",
          "|---|---|---|---|---|---|---|---|"]
    for n, block in eff.items():
        s = block["modes"]["full"]["stage_median_s"]
        mem = lambda mode: block["modes"][mode]["peak_python_memory_bytes"] / 2**20  # noqa: E731
        L.append(f"| {int(n):,} | {s.get('detection', 0)} | {s.get('impact', 0)} | {s.get('lineage_build', 0)} | "
                 f"{s.get('policy_evaluation', 0)} | {s.get('evidence', 0)} | {s.get('report', 0)} | "
                 f"{mem('none'):.1f} / {mem('full'):.1f} |")

    L += ["", "## Replay", "",
          f"- Evidence records replayed: {replay['count']}",
          f"- Replays that reproduced the same decision: {replay['matches']} / {replay['count']}",
          f"- Integrity checks passed: {replay['integrity_ok']} / {replay['count']}",
          f"- Mean replay time: {statistics.mean(replay['seconds']) * 1000:.2f} ms per record", "",
          "## Limitations of this evaluation", "",
          "- 30 cases were written by the same author who wrote the rules, so results are optimistic for the rule-based approach.",
          "- Human reviewer evaluation was not run. It is future work and no usability results are reported.",
          "- Efficiency numbers depend on the machine. Read the ratios, not the absolute seconds.",
          "- Whole-run timings are noisy on this machine. Between separate benchmark runs the same mode moved by "
          "20–35%, and some whole-run overheads are negative. Use the attributed overhead for conclusions.",
          "- Memory is Python heap only (tracemalloc), not process RSS.", ""]
    return "\n".join(L)


def write_case_csv(rows: list[dict], path) -> Path:
    lines = ["case_id,group,purpose,expected_classification,expected_decision,"
             "full_classification,full_decision,rule_only_decision,lineage_only_decision,full_impact_exact"]
    for r in rows:
        exact = "" if r["truth_affected"] is None else int(set(r["full"]["affected_assets"]) == set(r["truth_affected"]))
        purpose = (r["purpose"] or "").replace(",", ";")
        lines.append(",".join(str(x) for x in [
            r["case_id"], r["group"], purpose, r["expected_classification"], r["expected_decision"],
            r["full"]["classification"], r["full"]["decision"], r["rule_only"]["decision"],
            r["lineage_only"]["decision"], exact]))
    path = Path(path)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def run_full_evaluation(root, repeats: int = 7, sizes=(1000, 10000, 100000)) -> dict:
    root = Path(root)
    out = root / "outputs" / "evaluation"
    inputs = out / "inputs"
    out.mkdir(parents=True, exist_ok=True)
    inputs.mkdir(parents=True, exist_ok=True)
    cases_path = root / "data" / "scenarios" / "eval_cases.yaml"
    base_csv = root / "data" / "raw" / "customer_support_data.csv"
    if not base_csv.exists():
        save_raw(generate_customer_support_data(1000, seed=42), base_csv)
    base_df = pd.read_csv(base_csv)
    dirty = {}
    for kind in ("duplicates", "missing_values"):
        p = inputs / f"{kind}.csv"
        save_raw(inject_quality_issues(base_df, kind), p)
        dirty[kind] = p
    env = {
        "base_csv": base_csv, "dirty": dirty, "base_columns": list(base_df.columns),
        "manifest": load_manifest(root / "config" / "bundles" / "customer_support" / "manifest.yaml", columns=list(base_df.columns)),
        "policy": load_policy(root / "config" / "bundles" / "customer_support" / "policy.yaml"),
        "dataset_id": load_manifest(root / "config" / "bundles" / "customer_support" / "manifest.yaml", validate=False)["dataset_id"],
    }
    cases = load_cases(cases_path)

    t0 = time.perf_counter()
    rows, replay = evaluate_cases(cases, env)
    metrics = {a: approach_metrics(rows, a) for a in APPROACHES}
    eval_seconds = time.perf_counter() - t0
    eff = efficiency_benchmark(root, sizes=sizes, repeats=repeats)

    import numpy as np
    meta = {"generated_at": now_iso(), "ground_truth_file": str(cases_path.relative_to(root)),
            "ground_truth_sha256": file_sha256(cases_path), "n_cases": len(cases),
            "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
            "evaluation_seconds": round(eval_seconds, 3), "repeats": repeats, "sizes": list(sizes)}
    write_json(out / "metrics.json", {"meta": meta, "effectiveness": metrics, "replay": {
        "count": replay["count"], "matches": replay["matches"], "integrity_ok": replay["integrity_ok"],
        "mean_seconds": round(statistics.mean(replay["seconds"]), 6)}, "cases": rows})
    write_json(out / "efficiency.json", {"meta": meta, "benchmark": eff})
    write_case_csv(rows, out / "case_results.csv")
    (out / "evaluation_report.md").write_text(build_report(metrics, rows, eff, replay, meta), encoding="utf-8")
    effectiveness_chart(metrics, out / "effectiveness_chart.png")
    overhead_chart(eff, out / "overhead_chart.png")
    return {"metrics": metrics, "rows": rows, "efficiency": eff, "replay": replay, "meta": meta}
