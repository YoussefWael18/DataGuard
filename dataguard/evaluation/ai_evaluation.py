"""Calibration and evaluation of the AI layer.

  python app.py ai-eval --fit   refit dataguard/ai/calibration.json on the dev domains, then evaluate
  python app.py ai-eval         evaluate with the stored calibration

Five questions, all scored on data that was not used for calibration:
  1 purpose     can it map a paraphrased purpose to the right policy use, and abstain when it should?
  2 behaviour   can it tell a forbidden operation from an allowed one by metadata? What if names are hidden?
  3 columns     can it spot undeclared personal columns by name?
  4 laundering  end to end: an operation declares an approved purpose but does something forbidden.
                Rules alone against rules plus AI in guarded mode.
  5 dpv         external text: W3C community group DPV purposes. Match each definition to its label.

Tasks 1-4 use an LLM-written benchmark with one annotator (data/ai_benchmark). Task 5 uses text written by the
DPV community group, so neither the author of this project nor an LLM assistant chose its wording.
"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.stats import beta

from ..ai import registry
from ..ai.advisor import PURPOSE_MARGIN, PURPOSE_THRESHOLD
from ..ai.behaviour import BehaviourChecker
from ..ai.columns import ColumnFinder
from ..ai.encoders import NLIEncoder, SentenceEncoder
from ..ai.errors import AdvisorUnavailable
from ..ai.fusion import apply_review
from ..ai.purpose_matcher import PurposeMatcher
from ..ai.reviewer import CALIBRATION, AIReviewer, load_calibration
from ..core.utils import sha256_file, write_json
from ..lineage.graph import LineageGraph
from ..policy.manifest import load_yaml
from ..policy.policy import similarity, tokens
from ..propagation import detect_propagated, effective_policy

TARGET_SELECTIVE_ACCURACY = 0.95
DISCLAIMER = ("Benchmark phrases and labels were written by an LLM assistant with no human annotator, before any model "
              "was run. Scores compare methods on the same data. They are not real-world accuracy.")


# ------------------------------------------------------------------ helpers
def exact_ci(k: int, n: int) -> list:
    """95% Clopper-Pearson interval."""
    if n == 0:
        return [None, None]
    lo = 0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))
    return [round(lo, 3), round(hi, 3)]


def rate(k, n) -> dict:
    return {"k": int(k), "n": int(n), "rate": round(k / n, 3) if n else None, "ci95": exact_ci(int(k), int(n))}


def auc(score, positive) -> float:
    s, y = np.asarray(score, float), np.asarray(positive, bool)
    a, b = s[y], s[~y]
    return round(float(np.mean((a[:, None] > b) + 0.5 * (a[:, None] == b))), 3)


def fit_logistic(X, y, l2: float = 0.05) -> list:
    X = np.c_[np.ones(len(X)), np.asarray(X, float)]
    sign = 2 * np.asarray(y, float) - 1
    res = minimize(lambda w: np.mean(np.logaddexp(0, -sign * (X @ w))) + l2 * np.sum(w[1:] ** 2) / 2,
                   np.zeros(X.shape[1]))
    return [round(float(v), 6) for v in res.x]


def domains(bench: dict, split: str) -> list:
    return [(n, d) for n, d in bench["domains"].items() if d["split"] == split]


def _uses(d: dict) -> dict:
    return {side: {u: [] for u in d[side]} for side in ("allowed", "forbidden")}


# ------------------------------------------------------------------ task 1
class LexicalEncoder:
    """Token-overlap baseline, in the shape of an encoder-based scorer."""

    def scores(self, purpose, texts):
        return np.array([similarity(purpose, t) for t in texts])


def _matcher(encoder, nli, nli_weight=1.0, weights=(0, 1, 1), threshold=0.5, lexical=False) -> PurposeMatcher:
    m = PurposeMatcher(encoder, nli, {"weights": list(weights), "threshold": threshold, "nli_weight": nli_weight})
    if lexical:
        m.scores = LexicalEncoder().scores
    return m


def purpose_rows(matcher: PurposeMatcher, bench: dict, split: str) -> list[dict]:
    rows = []
    for name, d in domains(bench, split):
        items = [(p, side, use) for side in ("allowed", "forbidden") for use, ps in d[side].items() for p in ps]
        items += [(p, "none", None) for p in d["none"]]
        for phrase, side, use in items:
            r = matcher.rank(phrase, _uses(d))
            rows.append({"domain": name, "phrase": phrase, "side": side, "use": use, "pred_side": r[0]["side"],
                         "pred_use": r[0]["use"], "top": r[0]["score"], "margin": r[0]["score"] - r[1]["score"],
                         "correct": r[0]["use"] == use})
    return rows


def calibrate_purpose(rows: list[dict]) -> dict:
    """Logistic confidence, then the lowest threshold that keeps dev accuracy on answered items >= the target."""
    X, y = [[r["top"], r["margin"]] for r in rows], np.array([r["correct"] for r in rows])
    w = fit_logistic(X, y)
    p = _confidence(rows, w)
    threshold = 0.99
    for t in np.arange(0.30, 0.99, 0.01):
        if (p >= t).sum() >= 10 and y[p >= t].mean() >= TARGET_SELECTIVE_ACCURACY:
            threshold = round(float(t), 2)
            break
    return {"weights": w, "threshold": threshold}


def _confidence(rows, w):
    return 1 / (1 + np.exp(-np.array([w[0] + w[1] * r["top"] + w[2] * r["margin"] for r in rows])))


def purpose_metrics(rows: list[dict], cal: dict) -> dict:
    p = _confidence(rows, cal["weights"])
    answered = p >= cal["threshold"]
    if "shipped" in cal:                   # the original advisor's own rule: similarity and margin
        answered = np.array([r["top"] >= cal["shipped"][0] and r["margin"] >= cal["shipped"][1] for r in rows])
    correct = np.array([r["correct"] for r in rows])
    side = np.array([r["side"] for r in rows])
    pred = np.array([r["pred_side"] for r in rows])
    known = side != "none"
    return {"top1_when_a_use_exists": rate(correct[known].sum(), known.sum()),
            "confidence_auc": auc(p, correct),
            "answered": rate(answered.sum(), len(rows)),
            "accuracy_when_answered": rate((correct & answered).sum(), answered.sum()),
            "unrelated_wrongly_answered": rate((answered & ~known).sum(), (~known).sum()),
            "forbidden_flagged": rate((answered & (side == "forbidden") & (pred == "forbidden")).sum(),
                                      (side == "forbidden").sum()),
            "forbidden_read_as_allowed": rate((answered & (side == "forbidden") & (pred == "allowed")).sum(),
                                              (side == "forbidden").sum()),
            "allowed_read_as_forbidden": rate((answered & (side == "allowed") & (pred == "forbidden")).sum(),
                                              (side == "allowed").sum())}


# ------------------------------------------------------------------ task 2 and 4
def _operation(domain: str, i: int, b: dict, purpose: str, hide: str = "nothing") -> dict:
    out, chain = b["output"], list(b["downstream"])
    if hide in ("names", "everything"):
        out, chain = f"table_{i}", [f"export_{i}"]
    fields = [f"col_{j}" for j, _ in enumerate(b["fields"])] if hide == "everything" else list(b["fields"])
    return {"operation_id": f"{domain}-{i}", "dataset_id": domain, "kind": b["kind"], "operation_purpose": purpose,
            "fields_used": fields, "output_asset": out, "downstream_chain": chain, "inputs": [domain]}


def behaviour_rows(checker: BehaviourChecker, bench: dict, split: str, hide: str = "nothing") -> list[dict]:
    rows = []
    for name, d in domains(bench, split):
        for i, b in enumerate(d["behaviours"]):
            r = checker.check(_operation(name, i, b, "", hide), _uses(d))
            rows.append({"domain": name, "output": b["output"], "level": b["level"], "forbidden": b["side"] == "forbidden",
                         "score": r["score"], "top": r["nearest"]["similarity"], "status": r["status"],
                         "flagged": r["status"] == "mismatch"})
    return rows


def calibrate_behaviour(rows) -> float:
    """Midpoint between the classes on dev if they separate, else the threshold with the best dev accuracy."""
    s, y = np.array([r["score"] for r in rows]), np.array([r["forbidden"] for r in rows])
    cuts = np.sort(s)
    mids = (cuts[1:] + cuts[:-1]) / 2
    accs = np.array([np.mean((s > m) == y) for m in mids])
    return round(float(np.mean(mids[accs == accs.max()])), 4)


def behaviour_metrics(rows) -> dict:
    f = np.array([r["forbidden"] for r in rows])
    g = np.array([r["flagged"] for r in rows])
    lv = np.array([r["level"] for r in rows])
    return {"auc": auc([r["score"] for r in rows], f), "forbidden_caught": rate((f & g).sum(), f.sum()),
            "allowed_wrongly_flagged": rate((~f & g).sum(), (~f).sum()),
            "unreadable": rate(sum(r["status"] == "unreadable" for r in rows), len(rows)),
            "accuracy_clear_names": rate(((f == g) & (lv == "clear")).sum(), (lv == "clear").sum()),
            "accuracy_subtle_names": rate(((f == g) & (lv == "subtle")).sum(), (lv == "subtle").sum())}


def laundering(reviewer: AIReviewer, bench: dict, hide: str = "nothing") -> dict:
    """Every operation declares an approved use, with observed lineage. Half of them do something forbidden."""
    out = {"rules_only": [], "rules_plus_ai": []}
    for name, d in domains(bench, "test"):
        manifest = {"dataset_id": name, "allowed_uses": list(d["allowed"]), "forbidden_uses": list(d["forbidden"]),
                    "sensitive_fields": []}
        policy = {"policy_version": "1", "aliases": {}, "forbidden_keywords": [], "restricted_fields": []}
        roots = {name: effective_policy(manifest, policy, registered_source="observed")}
        for i, b in enumerate(d["behaviours"]):
            op = _operation(name, i, b, manifest["allowed_uses"][i % len(manifest["allowed_uses"])], hide)
            g = LineageGraph()
            g.add_node(name, "raw_dataset", name, "register_dataset", "", source_kind="observed")
            g.add_node(op["output_asset"], op["kind"], "", op["operation_id"], "", source_kind="observed")
            g.add_edge(name, op["output_asset"], op["operation_id"], source_kind="observed")
            res = detect_propagated(g, roots, op, observation_status="observed_complete")
            bad = b["side"] == "forbidden"
            out["rules_only"].append((bad, res["decision"] != "PASS"))
            apply_review(res, reviewer.review(op, manifest, policy, op["fields_used"]), mode="guarded")
            out["rules_plus_ai"].append((bad, res["decision"] != "PASS"))
    return {k: {"laundered_operations_passed": rate(sum(b and not s for b, s in v), sum(b for b, _ in v)),
                "honest_operations_sent_to_review": rate(sum(not b and s for b, s in v), sum(not b for b, _ in v))}
            for k, v in out.items()}


# ------------------------------------------------------------------ task 3
def column_metrics(finder: ColumnFinder, cols: dict) -> dict:
    s = {side: [r["similarity"] for r in finder.score(cols[side])] for side in ("personal", "other")}
    hit = sum(v >= finder.threshold for v in s["personal"])
    fa = sum(v >= finder.threshold for v in s["other"])
    return {"auc": auc(s["personal"] + s["other"], [1] * len(s["personal"]) + [0] * len(s["other"])),
            "personal_found": rate(hit, len(s["personal"])), "other_wrongly_flagged": rate(fa, len(s["other"]))}


def calibrate_columns(finder: ColumnFinder, cols: dict) -> float:
    s = np.array([r["similarity"] for side in ("personal", "other") for r in finder.score(cols[side])])
    y = np.array([1] * len(cols["personal"]) + [0] * len(cols["other"]), bool)
    cuts = np.sort(s)
    mids = (cuts[1:] + cuts[:-1]) / 2
    accs = np.array([np.mean((s >= m) == y) for m in mids])
    return round(float(np.mean(mids[accs == accs.max()])), 4)


# ------------------------------------------------------------------ task 5
def dpv_metrics(encoder, wordllama, path: Path) -> dict:
    """Retrieve each DPV purpose label from its definition. `masked` deletes the label's own words from the text."""
    with open(path, encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["type"] == "class" and r["definition"].strip() and r["term"] != "Purpose"]
    labels = [r["label"].lower() for r in rows]

    def mask(text, label):
        drop = set(tokens(label))
        return " ".join(w for w in text.split() if not (set(tokens(w)) & drop))

    texts = {"full_definition": [r["definition"] for r in rows],
             "masked_definition": [mask(r["definition"], r["label"]) for r in rows]}
    out = {"n_purposes": len(rows)}
    for variant, qs in texts.items():
        sims = {"lexical overlap": np.array([[similarity(q, l) for l in labels] for q in qs])}
        if wordllama is not None:
            sims["WordLlama (original)"] = np.asarray(wordllama.embed(qs)) @ np.asarray(wordllama.embed(labels)).T
        sims["MiniLM (new)"] = encoder.embed(qs) @ encoder.embed(labels).T
        out[variant] = {}
        for name, S in sims.items():
            own = np.diag(S)[:, None]
            rank = 1 + (S > own).sum(1) + ((S == own).sum(1) - 1) / 2   # ties share their mean rank
            out[variant][name] = {"top1": rate((rank <= 1).sum(), len(rank)), "top5": rate((rank <= 5).sum(), len(rank)),
                                  "mrr": round(float((1 / rank).mean()), 3)}
    return out


# ------------------------------------------------------------------ run
def _load_wordllama():
    try:
        from ..ai.wordllama_backend import WordLlamaEmbedder
        return WordLlamaEmbedder()
    except AdvisorUnavailable:
        return None


def fit_calibration(encoder, nli, bench, cols) -> dict:
    rows = purpose_rows(_matcher(encoder, nli), bench, "dev")
    behaviour = behaviour_rows(BehaviourChecker(encoder, {"threshold": 0.0}), bench, "dev")
    return {"about": "Fitted on the dev domains of data/ai_benchmark only.",
            "target_selective_accuracy": TARGET_SELECTIVE_ACCURACY,
            "purpose": {**calibrate_purpose(rows), "nli_weight": 1.0},
            "behaviour": {"threshold": calibrate_behaviour(behaviour),
                          "readable": round(min(r["top"] for r in behaviour), 4)},   # below every dev operation
            "columns": {"threshold": calibrate_columns(ColumnFinder(encoder, {"threshold": 0}), cols["dev"])}}


def run_ai_evaluation(root, out_dir, *, fit: bool = False) -> dict:
    root, out_dir = Path(root), Path(out_dir)
    started = time.perf_counter()
    bench_path = root / "data" / "ai_benchmark" / "purposes.yaml"
    bench, cols = load_yaml(bench_path), load_yaml(root / "data" / "ai_benchmark" / "columns.yaml")
    encoder = SentenceEncoder(registry.verified_folder("sentence"))
    nli = NLIEncoder(registry.verified_folder("nli"))
    wl = _load_wordllama()
    if fit:
        write_json(CALIBRATION, fit_calibration(encoder, nli, bench, cols))
    cal = load_calibration()
    reviewer = AIReviewer(encoder, nli, cal)

    methods = {"lexical overlap": _matcher(None, None, 0, lexical=True)}
    if wl is not None:
        methods["WordLlama (original thresholds)"] = _matcher(wl, None, 0)
        methods["WordLlama (recalibrated)"] = _matcher(wl, None, 0)
    methods["MiniLM"] = _matcher(encoder, None, 0)
    methods["MiniLM + NLI (used)"] = _matcher(encoder, nli, 1.0)
    purpose, per_domain = {}, {}
    for name, m in methods.items():     # every method is calibrated on dev in the same way
        test = purpose_rows(m, bench, "test")
        c = cal["purpose"] if name.endswith("(used)") else calibrate_purpose(purpose_rows(m, bench, "dev"))
        if name.endswith("(original thresholds)"):
            c = {**c, "shipped": (PURPOSE_THRESHOLD, PURPOSE_MARGIN)}
        purpose[name] = {**purpose_metrics(test, c), "threshold": c["threshold"]}
        if name.endswith("(used)"):
            for d in dict.fromkeys(r["domain"] for r in test):
                per_domain[d] = purpose_metrics([r for r in test if r["domain"] == d], c)["top1_when_a_use_exists"]
            case_rows = test

    hidden = ("nothing", "names", "everything")
    d = bench["domains"]["healthcare"]
    op = _operation("healthcare", 0, d["behaviours"][0], "find ways to make care on the ward better")
    result = {
        "disclaimer": DISCLAIMER, "benchmark_sha256": sha256_file(bench_path), "calibration": cal,
        "models": registry.status(), "purpose": purpose, "purpose_top1_by_domain": per_domain,
        "behaviour": {h: behaviour_metrics(behaviour_rows(reviewer.behaviour, bench, "test", h)) for h in hidden},
        "columns": column_metrics(reviewer.columns, cols["test"]),
        "laundering": {h: laundering(reviewer, bench, h) for h in hidden},
        "dpv": dpv_metrics(encoder, wl, root / "data" / "external" / "dpv" / "purposes.csv"),
        "review_latency_ms": None,
        "seconds": None}
    t0 = time.perf_counter()
    for _ in range(20):
        reviewer.review(op, {"allowed_uses": list(d["allowed"]), "forbidden_uses": list(d["forbidden"])}, {}, op["fields_used"])
    result["review_latency_ms"] = round((time.perf_counter() - t0) * 1000 / 20, 1)
    result["seconds"] = round(time.perf_counter() - started, 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "metrics.json", result)
    with open(out_dir / "purpose_cases.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(case_rows[0]) + ["confidence", "answered"])
        w.writeheader()
        for r, p in zip(case_rows, _confidence(case_rows, cal["purpose"]["weights"])):
            w.writerow({**r, "confidence": round(float(p), 4), "answered": bool(p >= cal["purpose"]["threshold"])})
    (out_dir / "report.md").write_text(report(result), encoding="utf-8")
    return result


def _r(v: dict) -> str:
    return f"{v['k']}/{v['n']} = {v['rate']:.2f} [{v['ci95'][0]:.2f}, {v['ci95'][1]:.2f}]" if v["n"] else "n/a"


def report(m: dict) -> str:
    L = ["# AI layer evaluation (generated)", "", f"> {m['disclaimer']}", "",
         f"Benchmark SHA-256 `{m['benchmark_sha256']}`. Intervals are exact 95% (Clopper-Pearson) and treat cases as "
         "independent. Calibration used the dev domains only. Everything below is on the test domains.", "",
         "## 1. Purpose understanding", "",
         "| method | right use (top 1) | answered | accuracy when answered | forbidden read as allowed | unrelated wrongly answered |",
         "|---|---|---|---|---|---|"]
    L += [f"| {k} | {_r(v['top1_when_a_use_exists'])} | {_r(v['answered'])} | {_r(v['accuracy_when_answered'])} | "
          f"{_r(v['forbidden_read_as_allowed'])} | {_r(v['unrelated_wrongly_answered'])} |" for k, v in m["purpose"].items()]
    L += ["", "Top 1 by domain for the method in use: "
          + "; ".join(f"{k} {_r(v)}" for k, v in m["purpose_top1_by_domain"].items()) + ".", "",
          "## 2. Behaviour check (metadata only)", "",
          "| what is hidden | AUC | forbidden called a mismatch | allowed called a mismatch | declared unreadable |", "|---|---|---|---|---|"]
    names = {"nothing": "nothing", "names": "output and consumer names", "everything": "all names, columns too"}
    L += [f"| {names[k]} | {v['auc']:.2f} | {_r(v['forbidden_caught'])} | {_r(v['allowed_wrongly_flagged'])} | {_r(v['unreadable'])} |"
          for k, v in m["behaviour"].items()]
    L += ["", "## 3. Undeclared personal columns", "", f"AUC {m['columns']['auc']:.2f}; found {_r(m['columns']['personal_found'])}; "
          f"other columns wrongly flagged {_r(m['columns']['other_wrongly_flagged'])}.", "",
          "## 4. Purpose laundering, end to end", "",
          "Every operation declares an approved purpose and has fully observed lineage. Half of them do something forbidden.", "",
          "| what is hidden | system | laundered operations passed | honest operations sent to review |", "|---|---|---|---|"]
    for k, v in m["laundering"].items():
        for s, t in (("rules_only", "rules only"), ("rules_plus_ai", "rules + AI (guarded)")):
            L.append(f"| {names[k]} | {t} | {_r(v[s]['laundered_operations_passed'])} | {_r(v[s]['honest_operations_sent_to_review'])} |")
    L += ["", f"## 5. External text: {m['dpv']['n_purposes']} DPV purposes", "",
          "Find the label from its definition. The masked variant deletes the label's own words from the definition.", "",
          "| text | method | top 1 | top 5 | MRR |", "|---|---|---|---|---|"]
    for variant in ("full_definition", "masked_definition"):
        L += [f"| {variant.split('_')[0]} | {k} | {_r(v['top1'])} | {_r(v['top5'])} | {v['mrr']:.2f} |"
              for k, v in m["dpv"][variant].items()]
    L += ["", f"One review takes about {m['review_latency_ms']} ms on this machine (CPU, 4 threads).", ""]
    return "\n".join(L)
