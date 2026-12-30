"""Stage 5 protocol: calibrate purpose-mapping thresholds on a development set, freeze them, then
evaluate once on a held-out set. Three methods are compared on the same phrases:

  exact      normalised equality with a policy use or alias (no thresholds)
  token      best token-overlap (Jaccard) with a use or alias; threshold and margin calibrated
  wordllama  the advisor's embedding ranking; threshold and margin calibrated

Labels are the policy use a purpose should map to, or NONE when no policy use applies.
The phrase sets are author-written for this prototype. They are not independent of the author and
are not an accuracy claim beyond these phrases. Calibration never reads the held-out file.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from .advisor import Advisor
from .manifest import load_bundle

NONE = "NONE"
TOKEN_STOP = {"the", "a", "an", "of", "to", "for", "by", "and", "in", "on", "with", "each", "how", "what",
              "is", "are", "our", "we", "me", "do", "that", "at", "who", "its", "their", "from"}
THRESHOLDS = {"token": [round(x, 2) for x in np.arange(0.05, 0.81, 0.05)],
              "wordllama": [round(x, 2) for x in np.arange(0.20, 0.91, 0.05)]}
MARGINS = [0.0, 0.05, 0.10, 0.15, 0.20]
BOOTSTRAP_SEED = 20261223
BOOTSTRAP_RESAMPLES = 2000
ROOT = Path(__file__).resolve().parent.parent


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(text).lower())).strip()


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", str(text).lower()) if t not in TOKEN_STOP}


def bundle_uses(bundle_name: str) -> dict:
    """{"allowed": {use: [aliases]}, "forbidden": {...}} for one shipped bundle."""
    b = load_bundle(ROOT / "config" / "bundles" / bundle_name)
    aliases = b["policy"].get("aliases") or {}
    return {
        "allowed": {u: list((aliases.get("allowed") or {}).get(u, [])) for u in b["manifest"]["allowed_uses"]},
        "forbidden": {u: list((aliases.get("forbidden") or {}).get(u, [])) for u in b["manifest"]["forbidden_uses"]},
    }


def load_phrases(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _kind_of(use: str, uses: dict) -> str | None:
    for kind in ("allowed", "forbidden"):
        if use in uses[kind]:
            return kind
    return None


def predict_exact(phrase: str, uses: dict) -> tuple[str, str | None]:
    p = _norm(phrase)
    for kind in ("allowed", "forbidden"):
        for use, aliases in uses[kind].items():
            if p in {_norm(x) for x in [use, *aliases]}:
                return use, kind
    return NONE, None


def _ranked_token(phrase: str, uses: dict) -> list[tuple[float, str, str]]:
    q = _tokens(phrase)
    scored = []
    for kind in ("allowed", "forbidden"):
        for use, aliases in uses[kind].items():
            best = 0.0
            for text in [use, *aliases]:
                t = _tokens(text)
                if q and t:
                    best = max(best, len(q & t) / len(q | t))
            scored.append((best, kind, use))
    return sorted(scored, key=lambda x: x[0], reverse=True)


def predict_token(phrase: str, uses: dict, threshold: float, margin: float) -> tuple[str, str | None]:
    ranked = _ranked_token(phrase, uses)
    top, kind, use = ranked[0]
    runner = ranked[1][0] if len(ranked) > 1 else None
    if top < threshold or (runner is not None and top - runner < margin):
        return NONE, None
    return use, kind


class CachedEmbedder:
    """Caches vectors by text, so a grid search embeds each phrase once."""

    def __init__(self, embedder):
        self.embedder = embedder
        self.cache: dict[str, np.ndarray] = {}

    def embed(self, texts):
        missing = [t for t in texts if t not in self.cache]
        if missing:
            vecs = np.asarray(self.embedder.embed(missing), dtype=float)
            for t, v in zip(missing, vecs):
                self.cache[t] = v
        return np.vstack([self.cache[t] for t in texts])


def predict_wordllama(advisor: Advisor, phrase: str, uses: dict, threshold: float, margin: float):
    advisor.purpose_threshold = threshold
    advisor.purpose_margin = margin
    advice = advisor.suggest_purpose(phrase, uses)
    if advice.status == "suggested":
        return advice.suggestion, advice.kind
    if advice.status == "unavailable":
        raise RuntimeError(advice.reason)
    return NONE, None


def score(rows: list[dict], predictions: list[tuple[str, str | None]], uses_by_bundle: dict) -> dict:
    """Metrics on one set. A critical error is a forbidden-purpose phrase mapped to an allowed use."""
    n = len(rows)
    correct = suggested = correct_suggestions = true_use = recalled = 0
    critical = false_on_none = wrong_use = 0
    for row, (pred, pkind) in zip(rows, predictions):
        truth = row["label"]
        tkind = _kind_of(truth, uses_by_bundle[row["bundle"]]) if truth != NONE else None
        if truth != NONE:
            true_use += 1
        if pred != NONE:
            suggested += 1
        if pred == truth:
            correct += 1
            if truth != NONE:
                recalled += 1
            if pred != NONE:
                correct_suggestions += 1
        else:
            if pred != NONE and truth == NONE:
                false_on_none += 1
            elif pred != NONE:
                wrong_use += 1
            if tkind == "forbidden" and pkind == "allowed":
                critical += 1
    return {"n": n, "accuracy": correct / n,
            "suggestion_rate": suggested / n, "abstention_rate": 1 - suggested / n,
            "precision_of_suggestions": (correct_suggestions / suggested) if suggested else None,
            "recall_of_true_uses": (recalled / true_use) if true_use else None,
            "critical_forbidden_to_allowed": critical, "false_suggestions_on_NONE": false_on_none,
            "wrong_use_suggestions": wrong_use}


def _objective(metrics: dict, threshold: float) -> tuple:
    # Primary: fewest critical errors. Then accuracy. Tie-break: higher threshold (more abstention).
    return (-metrics["critical_forbidden_to_allowed"], round(metrics["accuracy"], 6), threshold)


def calibrate(method: str, dev_rows: list[dict], uses_by_bundle: dict, advisor: Advisor | None = None) -> dict:
    """Grid search on the development set only. Returns the chosen parameters and the grid."""
    if method == "exact":
        preds = [predict_exact(r["phrase"], uses_by_bundle[r["bundle"]]) for r in dev_rows]
        return {"method": "exact", "params": {}, "dev": score(dev_rows, preds, uses_by_bundle), "grid": []}
    grid = []
    best = None
    for thr in THRESHOLDS[method]:
        for mar in MARGINS:
            if method == "token":
                preds = [predict_token(r["phrase"], uses_by_bundle[r["bundle"]], thr, mar) for r in dev_rows]
            else:
                preds = [predict_wordllama(advisor, r["phrase"], uses_by_bundle[r["bundle"]], thr, mar)
                         for r in dev_rows]
            m = score(dev_rows, preds, uses_by_bundle)
            row = {"threshold": thr, "margin": mar, **{k: m[k] for k in (
                "accuracy", "critical_forbidden_to_allowed", "false_suggestions_on_NONE",
                "wrong_use_suggestions", "abstention_rate")}}
            grid.append(row)
            obj = _objective(m, thr)
            if best is None or obj > best[0]:
                best = (obj, thr, mar, m)
    _, thr, mar, m = best
    return {"method": method, "params": {"threshold": thr, "margin": mar}, "dev": m, "grid": grid}


def evaluate(method: str, params: dict, rows: list[dict], uses_by_bundle: dict,
             advisor: Advisor | None = None) -> tuple[dict, list]:
    if method == "exact":
        preds = [predict_exact(r["phrase"], uses_by_bundle[r["bundle"]]) for r in rows]
    elif method == "token":
        preds = [predict_token(r["phrase"], uses_by_bundle[r["bundle"]], params["threshold"], params["margin"])
                 for r in rows]
    else:
        preds = [predict_wordllama(advisor, r["phrase"], uses_by_bundle[r["bundle"]], params["threshold"],
                                   params["margin"]) for r in rows]
    return score(rows, preds, uses_by_bundle), preds


def paired_bootstrap_difference(rows, preds_a, preds_b) -> dict:
    """Cluster-free paired bootstrap of the accuracy difference A - B over phrases (2000 resamples,
    fixed seed). Phrases are the unit; they are not independent of the author, so treat the interval as
    descriptive of these phrases only."""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    a = np.array([pred[0] == r["label"] for pred, r in zip(preds_a, rows)], dtype=float)
    b = np.array([pred[0] == r["label"] for pred, r in zip(preds_b, rows)], dtype=float)
    n = len(rows)
    diffs = np.empty(BOOTSTRAP_RESAMPLES)
    for i in range(BOOTSTRAP_RESAMPLES):
        idx = rng.integers(0, n, n)
        diffs[i] = a[idx].mean() - b[idx].mean()
    return {"difference": float(a.mean() - b.mean()),
            "ci95_low": float(np.percentile(diffs, 2.5)), "ci95_high": float(np.percentile(diffs, 97.5)),
            "resamples": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED}


def run_protocol(out_dir, advisor: Advisor | None = None) -> dict:
    """Dev calibration -> freeze -> one held-out evaluation. Writes JSON to out_dir."""
    from .advisor import model_provenance
    phrases_dir = ROOT / "data" / "advisor_phrases"
    dev_path, test_path = phrases_dir / "phrases_dev.csv", phrases_dir / "phrases_test.csv"
    dev, test = load_phrases(dev_path), load_phrases(test_path)
    uses = {b: bundle_uses(b) for b in ("customer_support", "penguins")}
    methods = ["exact", "token"] + (["wordllama"] if advisor is not None else [])
    if advisor is not None:
        advisor.embedder = CachedEmbedder(advisor.embedder)
    calibrations = {m: calibrate(m, dev, uses, advisor) for m in methods}
    frozen = {m: calibrations[m]["params"] for m in methods}  # frozen before the held-out file is read
    results, preds_by_method = {}, {}
    for m in methods:
        metrics, preds = evaluate(m, frozen[m], test, uses, advisor)
        preds_by_method[m] = preds
        results[m] = {"params": frozen[m], "dev": calibrations[m]["dev"], "test": metrics}
    comparisons = {}
    if "token" in methods:
        comparisons["token_minus_exact"] = paired_bootstrap_difference(test, preds_by_method["token"],
                                                                       preds_by_method["exact"])
    if "wordllama" in methods:
        comparisons["wordllama_minus_token"] = paired_bootstrap_difference(test, preds_by_method["wordllama"],
                                                                           preds_by_method["token"])
    if "wordllama" in methods:
        comparisons["wordllama_minus_exact"] = paired_bootstrap_difference(test, preds_by_method["wordllama"],
                                                                           preds_by_method["exact"])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "protocol": "advisor-calibration/1.0",
        "phrase_files": {"dev": {"file": dev_path.name, "sha256": file_sha256(dev_path), "rows": len(dev)},
                         "test": {"file": test_path.name, "sha256": file_sha256(test_path), "rows": len(test)}},
        "note": "Author-written phrases, not independent evaluation data. Calibration used only the dev file.",
        "model": model_provenance() if advisor is not None else None,
        "methods": results,
        "grid": {m: calibrations[m]["grid"] for m in methods},
        "comparisons_on_test": comparisons,
    }
    (out_dir / "advisor_calibration.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    return report
