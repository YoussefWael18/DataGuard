"""DataGuard AI command line.

  python app.py generate [--rows N]   create the synthetic dataset
  python app.py pipeline              run the pipeline on the 3 scenarios, write reports/evidence/graph
  python app.py evaluate              run the 30-case evaluation, baselines and efficiency benchmark
  python app.py demo                  generate + pipeline + evaluate (the 10-minute demo flow)
  python app.py journal-eval          frozen held-out protocol (dev / validation / final) with CIs and ablations
  python app.py run [--bundle NAME] [--input FILE] [--keep-rows]
                                      one reproducible run folder under outputs/runs/<run_id>/ (conservative evidence)
                                      bundles: customer_support (default), penguins, support_ai_demo
                                      --ai advisory|guarded adds the local AI review (see docs/AI_LAYER.md)
  python app.py gui [--port N]        local web interface: DAG, step-by-step workflow, findings, AI review
  python app.py models [status|pull]  check or download the pinned AI models (the only command that uses the network)
  python app.py ai-eval [--fit]       evaluate the AI layer (and refit its calibration on the dev domains)
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from .ingestion.data_generator import generate_customer_support_data, save_raw
from .lineage.render import draw_lineage
from .policy.manifest import file_sha256, load_manifest, load_yaml
from .core.env import load_env
from .pipeline import run_pipeline
from .policy.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "customer_support_data.csv"


def cmd_generate(args) -> None:
    df = generate_customer_support_data(args.rows, seed=args.seed)
    save_raw(df, RAW)
    print(f"Wrote {len(df)} synthetic rows to {RAW.relative_to(ROOT)}")
    print(f"SHA-256: {file_sha256(RAW)}")


def cmd_pipeline(args=None) -> dict:
    if not RAW.exists():
        cmd_generate(argparse.Namespace(rows=1000, seed=42))
    manifest = load_manifest(ROOT / "config" / "bundles" / "customer_support" / "manifest.yaml")
    policy = load_policy(ROOT / "config" / "bundles" / "customer_support" / "policy.yaml")
    operations = load_yaml(ROOT / "config" / "bundles" / "customer_support" / "operations.yaml")["operations"]
    run = run_pipeline(RAW, manifest, policy, operations, ROOT / "outputs", mode="full",
                       processed_dir=ROOT / "outputs" / "processed")
    decisions = {r["operation_id"]: r["decision"] for r in run["results"]}
    draw_lineage(run["graph"], ROOT / "outputs" / "graphs" / "lineage.png", decisions,
                 title="DataGuard AI lineage (colour is paired with a [PASS]/[WARN]/[FAIL] tag)")
    print(f"\nDataset: {manifest['dataset_id']}   approved purpose: {manifest['approved_purpose']}\n")
    print(f"{'OPERATION':<32}{'PURPOSE':<24}{'CLASS':<14}{'DECISION':<9}RULE")
    for r in run["results"]:
        print(f"{r['operation_id']:<32}{(r['operation_purpose'] or '(not declared)'):<24}"
              f"{r['classification']:<14}{r['decision']:<9}{r['triggered_rule']}")
    for r in run["results"]:
        if r["affected_assets"]:
            print(f"\n{r['operation_id']} -> affected assets: {', '.join(r['affected_assets'])}")
            print(f"  reason: {r['reason']}")
    print(f"\nPipeline time: {run['total_seconds'] * 1000:.1f} ms. Reports: outputs/reports, evidence: outputs/evidence, "
          "graph: outputs/graphs/lineage.png")
    return run


def cmd_evaluate(args=None) -> None:
    from .evaluation.regression import APPROACHES, run_full_evaluation
    res = run_full_evaluation(ROOT)
    m = res["metrics"]
    print(f"\nEvaluation: {res['meta']['n_cases']} frozen cases, ground truth SHA-256 {res['meta']['ground_truth_sha256'][:16]}...")
    print(f"{'approach':<26}{'decision acc':>13}{'review F1':>11}{'false-allow':>13}{'impact F1':>11}")
    for a in APPROACHES:
        v = m[a]
        print(f"{v['label']:<26}{v['decision_accuracy']:>13.1%}{v['review_flag']['f1']:>11.3f}"
              f"{v['false_allow_rate']:>13.1%}{v['impact_asset_f1']:>11.3f}")
    for n, block in res["efficiency"].items():
        f = block["modes"]["full"]
        print(f"Overhead at {int(n):,} rows: {f['attributed_overhead_pct']}% attributed to DataGuard "
              f"({f['dataguard_stage_median_s'] * 1000:.1f} ms of DataGuard work). "
              f"Whole-run difference {f['overhead_pct']}% is within noise on this machine.")
    print(f"Replays matching: {res['replay']['matches']}/{res['replay']['count']}")
    print("Full report: outputs/evaluation/evaluation_report.md")


def cmd_journal_eval(args=None) -> None:
    from .evaluation.heldout import run_evaluation, write_report
    out = ROOT / "outputs" / "journal_evaluation"
    res = run_evaluation(out)
    path = write_report(res, out)
    fin = res["metrics"]["final_heldout"]["P4_propagated"]
    print(f"Held-out protocol: manifest {res['manifest_sha256'][:16]}…, final split {fin['n_cases']} cases")
    print(f"Proposed decision accuracy {fin['decision_accuracy']['estimate']:.3f}; false-allow "
          f"{fin['false_allow']['k']}/{fin['false_allow']['n']}. Regression on a same-author set: see report.")
    print(f"Report: {path.relative_to(ROOT)}  ·  metrics: outputs/journal_evaluation/metrics.json")


BUNDLES = ROOT / "config" / "bundles"


def cmd_models(args) -> None:
    from .ai import registry
    if args.action == "pull":
        print("Downloading pinned model files (about 420 MB, once)...")
        registry.pull()
    for m in registry.status():
        state = "verified" if m["verified"] else "HASH MISMATCH" if m["present"] else "missing (python app.py models pull)"
        print(f"{m['name']:<24}{m['licence']:<12}{state:<14} {m['role']}")


def cmd_ai_eval(args) -> None:
    from .evaluation.ai_evaluation import run_ai_evaluation
    out = ROOT / "outputs" / "ai_evaluation"
    res = run_ai_evaluation(ROOT, out, fit=args.fit)
    print((out / "report.md").read_text(encoding="utf-8"))
    print(f"Finished in {res['seconds']} s. Report: {out.relative_to(ROOT)}/report.md")


def cmd_gui(args) -> None:
    from .gui.server import serve
    serve(ROOT, host=args.host, port=args.port)


def load_reviewer():
    """The AI reviewer, or None with a message. A missing model never stops a run."""
    from .ai.errors import AdvisorUnavailable
    from .ai.reviewer import default_reviewer
    try:
        return default_reviewer()
    except AdvisorUnavailable as exc:
        print(f"AI review not used: {exc}. The rule engine continues without it.")
        return None


def cmd_run(args) -> None:
    from .policy.manifest import load_bundle
    from .workspace.bundles import default_input
    from .workspace.runs import execute_run, prepare_input
    bundle_dir = BUNDLES / args.bundle
    if not (bundle_dir / "manifest.yaml").exists():
        print(f"Unknown bundle '{args.bundle}'. Available: {sorted(p.name for p in BUNDLES.iterdir() if p.is_dir())}")
        raise SystemExit(2)
    b = load_bundle(bundle_dir)
    src = Path(args.input) if args.input else default_input(ROOT, args.bundle)
    if not src.exists():
        if src == RAW:
            cmd_generate(argparse.Namespace(rows=1000, seed=42))
        else:
            print(f"Input not found: {src}")
            raise SystemExit(2)
    prep = prepare_input(src.read_bytes(), src.name, sensitive_fields=b["manifest"]["sensitive_fields"])
    advisor = None
    if args.advisor:
        from .ai.errors import AdvisorUnavailable
        from .ai.wordllama_backend import default_advisor
        try:
            advisor = default_advisor()
        except AdvisorUnavailable as exc:
            print(f"Advisory model not used: {exc}. The run continues without suggestions.")
    reviewer = load_reviewer() if args.ai != "off" else None
    try:
        summary = execute_run(prep, b["manifest"], b["policy"], b["operations"], outputs_root=ROOT / "outputs",
                              run_id=args.run_id, gate=args.gate, evidence_mode="conservative",
                              retain_data=args.keep_rows, advisor=advisor, reviewer=reviewer,
                              ai_mode="guarded" if args.ai == "guarded" else "advisory")
    except FileExistsError as exc:
        print(f"Not run: {exc}. Choose a new --run-id.")
        raise SystemExit(2)
    print(f"Bundle {args.bundle} · run {summary['run_id']}: {summary['status']} · decisions {summary['decisions']}")
    if reviewer is not None:
        print(f"AI review: {args.ai} · decisions made stricter by the AI: {summary['ai_changed'] or 'none'}")
    kept = "rows kept (--keep-rows)" if args.keep_rows else "no row values stored (default)"
    print(f"Folder: outputs/runs/{summary['run_id']}/ · {kept}")


def main() -> None:
    load_env(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--rows", type=int, default=1000)
    g.add_argument("--seed", type=int, default=42)
    sub.add_parser("pipeline")
    sub.add_parser("evaluate")
    sub.add_parser("demo")
    sub.add_parser("journal-eval")
    r = sub.add_parser("run")
    r.add_argument("--input", default=None, help="CSV, Parquet or JSON file (default: the demo dataset)")
    r.add_argument("--run-id", default=None)
    r.add_argument("--gate", choices=["audit", "gate"], default="audit",
                   help="audit: findings only. gate: simulated output filter (FAIL does not write that output)")
    r.add_argument("--bundle", default="customer_support", help="dataset bundle folder under config/bundles/")
    r.add_argument("--keep-rows", action="store_true", help="also write the input copy and cleaned table (off by default)")
    r.add_argument("--advisor", action="store_true",
                   help="add advisory mapping suggestions from the local WordLlama model (never changes decisions)")
    r.add_argument("--ai", choices=["off", "advisory", "guarded"], default=os.environ.get("DATAGUARD_AI_MODE", "off"),
                   help="advisory: AI findings beside the decision. guarded: AI may also raise PASS to WARN, never relax")
    u = sub.add_parser("gui")
    u.add_argument("--host", default=os.environ.get("DATAGUARD_HOST", "127.0.0.1"))
    u.add_argument("--port", type=int, default=int(os.environ.get("DATAGUARD_PORT", "8600")))
    m = sub.add_parser("models")
    m.add_argument("action", nargs="?", choices=["status", "pull"], default="status")
    e = sub.add_parser("ai-eval")
    e.add_argument("--fit", action="store_true")
    args = parser.parse_args()
    if args.cmd == "generate":
        cmd_generate(args)
    elif args.cmd == "pipeline":
        cmd_pipeline(args)
    elif args.cmd == "evaluate":
        cmd_evaluate(args)
    elif args.cmd == "journal-eval":
        cmd_journal_eval(args)
    elif args.cmd == "gui":
        cmd_gui(args)
    elif args.cmd == "models":
        cmd_models(args)
    elif args.cmd == "ai-eval":
        cmd_ai_eval(args)
    elif args.cmd == "run":
        if args.run_id is None:
            from .lineage import new_run_id
            args.run_id = new_run_id()
        cmd_run(args)
    else:
        cmd_generate(argparse.Namespace(rows=1000, seed=42))
        cmd_pipeline()
        cmd_evaluate()


if __name__ == "__main__":
    main()
