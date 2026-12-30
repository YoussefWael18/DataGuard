"""Evaluation of the AI model and the hybrid decision on the held-out TEST phrase set.

Three approaches are compared on the same phrases, with the same truth labels:
  deterministic  the purpose-level policy rules (purpose_detector.detect), no AI
  ai_only        the calibrated AI model alone (COMPATIBLE / INCOMPATIBLE / UNCERTAIN -> UNCLEAR)
  hybrid         src/decision_fusion.fuse applied to the deterministic result and the AI assessment

Leakage controls
  * The thresholds file records the SHA-256 of the calibration file it was fitted on. This module refuses to run
    if that hash no longer matches, so the thresholds cannot have been fitted on different data.
  * The calibration and test files share no phrase text, and each row's split label must match its file.
  * Calibration never opens the test file (see ai_calibration.py).
  * Threshold sensitivity on the test set is reported for information only. It does not choose the thresholds.

Purpose-level scope: a phrase has no lineage, so lineage-based rules (R6, R7, R10 ...) are excluded from the
purpose-level decision. Field-level and restricted-field behaviour is covered by unit tests, not by this set.
"""
from __future__ import annotations

import csv
import json
import resource
import time
from pathlib import Path

import numpy as np

from . import ai_calibration as C
from . import ai_metrics as M
from .ai_model import MODEL_VERSION, AIParams, CompatibilityModel, load_params, THRESHOLDS_PATH, ROOT
from .decision_fusion import FUSION_VERSION, fuse
from .purpose_detector import detect, prepare_policy

OUT_DIR = ROOT / "results" / "ai_evaluation"
PURPOSE_RULE_PREFIXES = ("R0_", "R1_", "R1B_", "R2_", "R3_")
DECISION_TO_LABEL = {"PASS": "COMPATIBLE", "FAIL": "INCOMPATIBLE", "WARN": "UNCLEAR"}


class LeakageError(RuntimeError):
    pass


def _purpose_result(ctx, manifest: dict, purpose: str) -> dict:
    op = {"operation_id": "phrase", "dataset_id": manifest["dataset_id"], "operation_purpose": purpose,
          "fields_used": [], "output_asset": None}
    res = detect(ctx, op, None, [])
    rules = [r for r in res["rules"] if r["rule_id"].startswith(PURPOSE_RULE_PREFIXES)]
    severity = max((r["severity"] for r in rules), key=lambda s: {"PASS": 0, "WARN": 1, "FAIL": 2}[s], default="PASS")
    primary = next((r for r in rules if r["severity"] == severity), None)
    return {"decision": severity, "rules": rules, "classification": res["classification"],
            "reason": primary["message"] if primary else "", "triggered_rule": primary["rule_id"] if primary else None}


def check_leakage(cal_rows: list[dict], test_rows: list[dict], params: AIParams) -> dict:
    cal_text = {r["purpose"].strip().lower() for r in cal_rows}
    test_text = {r["purpose"].strip().lower() for r in test_rows}
    overlap = cal_text & test_text
    if overlap:
        raise LeakageError(f"{len(overlap)} phrase(s) appear in both calibration and test")
    cal_hash = C.sha256_file(C.CAL_PATH)
    if params.calibration_sha256 != cal_hash:
        raise LeakageError("the thresholds file was not fitted on the current calibration file; run ai-calibrate first")
    return {"text_overlap": 0, "calibration_sha256": cal_hash, "test_sha256": C.sha256_file(C.TEST_PATH),
            "calibration_rows": len(cal_rows), "test_rows": len(test_rows)}


def evaluate(embedder, *, params: AIParams | None = None, thresholds_path=THRESHOLDS_PATH, bundle: str = "customer_support",
             out_dir=OUT_DIR, write: bool = True, options: dict | None = None) -> dict:
    params = params or load_params(thresholds_path)
    cal_rows = C.read_split(C.CAL_PATH, "calibration")
    test_rows = C.read_split(C.TEST_PATH, "test")
    leak = check_leakage(cal_rows, test_rows, params)
    manifest, policy = C.bundle_context(bundle)
    ctx = prepare_policy(manifest, policy)
    model = CompatibilityModel(embedder, params, model_name=params.model_name)
    truth = [r["label"] for r in test_rows]
    purposes = [r["purpose"] for r in test_rows]

    # ---- timing and memory (measured here, on this machine) -----------------------------------
    t0 = time.perf_counter()
    raw = C.score_rows(model, test_rows, manifest, policy)
    ai_seconds = time.perf_counter() - t0
    p = [model.probability(r) for r in raw]
    ai_labels = [model.label_for(v) for v in p]
    ai_pred = ["UNCLEAR" if x == "UNCERTAIN" else x for x in ai_labels]

    det_results = [_purpose_result(ctx, manifest, t) for t in purposes]
    det_pred = [DECISION_TO_LABEL[d["decision"]] for d in det_results]

    hybrid_results, hybrid_pred = [], []
    for i, d in enumerate(det_results):
        ai_view = {"status": "scored", "label": ai_labels[i], "compatibility_p": round(p[i], 4)}
        fused = fuse(d, ai_view, options)
        hybrid_results.append(fused)
        hybrid_pred.append(DECISION_TO_LABEL[fused["final_decision"]])

    # Post-hoc variant, reported separately. It was added AFTER the frozen configuration was evaluated and is
    # NOT used to choose anything: it shows the effect of one option (AI INCOMPATIBLE escalates WARN to FAIL).
    post_hoc_pred = []
    for i, d in enumerate(det_results):
        fused_fail = fuse(d, {"status": "scored", "label": ai_labels[i], "compatibility_p": round(p[i], 4)},
                          {"ai_low_compatibility_decision": "FAIL"})
        post_hoc_pred.append(DECISION_TO_LABEL[fused_fail["final_decision"]])
    t1 = time.perf_counter()
    summaries = {"deterministic": M.summarise(truth, det_pred), "ai_only": M.summarise(truth, ai_pred),
                 "hybrid": M.summarise(truth, hybrid_pred)}
    post_hoc = {"hybrid_escalate_fail_post_hoc": M.summarise(truth, post_hoc_pred)}
    group_perf = _by_group(test_rows, truth, {"deterministic": det_pred, "ai_only": ai_pred, "hybrid": hybrid_pred})
    changed = [{"id": r["id"], "purpose": r["purpose"], "truth": t, "deterministic": dp, "hybrid": hp, "ai_label": al}
               for r, t, dp, hp, al in zip(test_rows, truth, det_pred, hybrid_pred, ai_labels)
               if dp != hp]
    y = [1 if t == "COMPATIBLE" else 0 for t in truth]
    calibration_quality = {"brier": M.brier(p, y), "ece": M.expected_calibration_error(p, y),
                           "reliability": _reliability(p, y)}
    sensitivity = _sensitivity(p, truth, det_pred)
    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    result = {
        "schema": "ai-evaluation-1", "model_version": MODEL_VERSION, "fusion_version": FUSION_VERSION,
        "model": params.model_name, "bundle": bundle,
        "thresholds": {"t_low": params.t_low, "t_high": params.t_high},
        "platt": {"a": params.platt_a, "b": params.platt_b},
        "split": {"calibration_file": C.CAL_PATH.name, "test_file": C.TEST_PATH.name, **leak,
                  "calibration_class_counts": _counts(cal_rows), "test_class_counts": _counts(test_rows),
                  "test_used_for_selection": False},
        "summaries": summaries,
        "post_hoc_not_frozen": post_hoc,
        "per_group": group_perf,
        "changed_by_ai": changed,
        "changed_count": len(changed),
        "calibration_quality_test": {"brier": round(calibration_quality["brier"], 6),
                                     "ece": round(calibration_quality["ece"], 6),
                                     "reliability_bins": calibration_quality["reliability"]},
        "threshold_sensitivity_test": sensitivity,
        "runtime": {"ai_scoring_seconds_test_set": round(ai_seconds, 4),
                    "ai_seconds_per_phrase": round(ai_seconds / len(test_rows), 6),
                    "peak_rss_mb_process": round(rss_kb / 1024, 1),
                    "measured_on": "this machine, one process, cold embedding cache"},
        "scope": {"unit": "purpose phrase", "lineage_rules": "excluded at phrase level",
                  "restricted_fields": "not evaluated here (see unit tests)",
                  "independent_validation": False,
                  "note": "Author-written phrases. Not independent of the author or of the rules. Not a real-world accuracy claim."},
        "predictions": [{"id": r["id"], "group": r["group"], "truth": t, "deterministic": dp, "ai_only": ap,
                         "hybrid": hp, "ai_label": al, "compatibility_p": round(v, 4)}
                        for r, t, dp, ap, hp, al, v in zip(test_rows, truth, det_pred, ai_pred, hybrid_pred, ai_labels, p)],
    }
    result["report_seconds"] = round(time.perf_counter() - t1, 4)
    if write:
        _write(result, out_dir)
    return result


def _counts(rows) -> dict:
    out = {c: 0 for c in M.CLASSES}
    for r in rows:
        out[r["label"]] += 1
    return out


def _by_group(rows, truth, preds: dict) -> dict:
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(r["group"], []).append(i)
    out = {}
    for g, idx in sorted(groups.items()):
        out[g] = {"n": len(idx), "truth": truth[idx[0]]}
        for name, pred in preds.items():
            out[g][name] = sum(1 for i in idx if pred[i] == truth[i]) / len(idx)
    return out


def _reliability(p, y, bins: int = 5) -> list[dict]:
    p = np.asarray(p)
    y = np.asarray(y)
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi) if hi < 1 else (p >= lo) & (p <= hi)
        rows.append({"bin": f"[{lo:.1f}, {hi:.1f}{')' if hi < 1 else ']'}", "n": int(mask.sum()),
                     "mean_p": round(float(p[mask].mean()), 4) if mask.any() else None,
                     "observed_compatible_rate": round(float(y[mask].mean()), 4) if mask.any() else None})
    return rows


def _sensitivity(p, truth, det_pred) -> list[dict]:
    rows = []
    for t_low in C.GRID:
        for t_high in C.GRID:
            if t_high - t_low < C.MIN_GAP - 1e-9:
                continue
            ai = C.predict_from_p(p, t_low, t_high)
            ai = ["UNCLEAR" if x == "UNCERTAIN" else x for x in ai]
            s_ai = M.summarise(truth, ai)
            rows.append({"t_low": t_low, "t_high": t_high,
                         "ai_only_macro_f1": round(s_ai["macro_f1"], 4),
                         "ai_only_false_allow": s_ai["false_allow"]["estimate"],
                         "ai_only_false_deny": s_ai["false_deny"]["estimate"],
                         "ai_only_abstention": s_ai["abstention"]["estimate"]})
    return rows


def _write(result: dict, out_dir) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(result, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with open(out / "predictions.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(result["predictions"][0].keys()))
        w.writeheader()
        w.writerows(result["predictions"])
    with open(out / "threshold_sensitivity_test.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(result["threshold_sensitivity_test"][0].keys()))
        w.writeheader()
        w.writerows(result["threshold_sensitivity_test"])
    (out / "report.md").write_text(report_markdown(result), encoding="utf-8")


def report_markdown(r: dict) -> str:
    S = r["summaries"]
    lines = ["# AI model and hybrid decision: evaluation on the test phrase set", "",
             f"Model: {r['model']} · model version {r['model_version']} · fusion {r['fusion_version']} · bundle {r['bundle']}", "",
             "**Scope.** Author-written phrases, not independent validation. Thresholds were fitted on the calibration split only "
             "(see `config/ai_thresholds.json`). The test split was not used to choose anything.", "",
             f"Test cases: {r['split']['test_rows']} ({r['split']['test_class_counts']}). "
             f"Calibration cases: {r['split']['calibration_rows']}. Leakage check: no shared phrase text.", "",
             "## Headline results (test split)", "",
             "| approach | accuracy | macro F1 | COMPATIBLE precision | COMPATIBLE recall | false allow (non-compatible predicted PASS) | false deny (compatible not PASS) | abstention (UNCLEAR) | review burden |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name in ("deterministic", "ai_only", "hybrid"):
        s = S[name]
        f = lambda v: "n/a" if v is None else f"{v:.3f}"
        lines.append(f"| {name} | {s['accuracy']['estimate']:.3f} | {f(s['macro_f1'])} | {f(s['compatible_precision'])} | "
                     f"{f(s['compatible_recall'])} | {M.fmt_rate(s['false_allow'])} | {M.fmt_rate(s['false_deny'])} | "
                     f"{M.fmt_rate(s['abstention'])} | {M.fmt_rate(s['review_burden'])} |")
    lines += ["", "Counts use exact Clopper-Pearson 95% intervals. With 20 cases per class, these intervals are wide.", ""]
    for name in ("deterministic", "ai_only", "hybrid"):
        lines += [f"## Confusion matrix: {name}", "", "| truth \\ predicted | COMPATIBLE | INCOMPATIBLE | UNCLEAR |", "|---|---|---|---|"]
        for c, row in zip(M.CLASSES, S[name]["confusion_matrix"]["counts"]):
            lines.append(f"| {c} | " + " | ".join(str(x) for x in row) + " |")
        lines.append("")
    lines += ["## Changes made by the AI (hybrid vs deterministic)", "",
              f"{r['changed_count']} phrase(s) changed decision.", ""]
    for c in r["changed_by_ai"]:
        lines.append(f"- {c['id']}: truth {c['truth']}, deterministic {c['deterministic']}, hybrid {c['hybrid']} (AI label {c['ai_label']})")
    lines += ["", "## Post-hoc variant (not the frozen configuration)", "",
              "Added after the frozen configuration had been evaluated. It is reported for transparency and was not used "
              "to choose any setting.", "",
              "| approach | accuracy | macro F1 | false allow | false deny | abstention |", "|---|---|---|---|---|---|"]
    for name, s2 in r["post_hoc_not_frozen"].items():
        lines.append(f"| {name} | {s2['accuracy']['estimate']:.3f} | {s2['macro_f1']:.3f} | {M.fmt_rate(s2['false_allow'])} | "
                     f"{M.fmt_rate(s2['false_deny'])} | {M.fmt_rate(s2['abstention'])} |")
    lines += ["", "## Per-group accuracy (paraphrase families)", "",
              "| group | n | truth | deterministic | ai_only | hybrid |", "|---|---|---|---|---|---|"]
    for g, v in r["per_group"].items():
        lines.append(f"| {g} | {v['n']} | {v['truth']} | {v['deterministic']:.2f} | {v['ai_only']:.2f} | {v['hybrid']:.2f} |")
    cq = r["calibration_quality_test"]
    lines += ["", "## Calibration quality (test split, descriptive)", "",
              f"Brier score {cq['brier']:.4f}; expected calibration error (5 equal-width bins) {cq['ece']:.4f}.",
              "Calibrated on the calibration split only; these numbers describe how well that calibration transferred.", "",
              "| bin | n | mean p | observed compatible rate |", "|---|---|---|---|"]
    for b in cq["reliability_bins"]:
        lines.append(f"| {b['bin']} | {b['n']} | {b['mean_p']} | {b['observed_compatible_rate']} |")
    rt = r["runtime"]
    lines += ["", "## Runtime (measured)", "",
              f"AI scoring of {r['split']['test_rows']} phrases: {rt['ai_scoring_seconds_test_set']} s "
              f"({rt['ai_seconds_per_phrase']} s per phrase, {rt['measured_on']}). Process peak RSS {rt['peak_rss_mb_process']} MB.", "",
              "## Limitations", "",
              "- The phrase set is author-written and the policy rules were written by the same author.",
              "- Phrase level only: lineage, restricted fields and provenance are not part of this metric.",
              "- Probabilities are calibrated on one split; they are not validated probabilities for other data.",
              "- The low threshold sits at the lower edge of the search grid (0.05); see docs/AI_MODEL_AND_THRESHOLDS.md.", ""]
    return "\n".join(lines)
