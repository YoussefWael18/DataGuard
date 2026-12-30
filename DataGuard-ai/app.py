"""DataGuard AI command line.

  python app.py generate [--rows N]   create the synthetic dataset
  python app.py pipeline              run the pipeline on the 3 scenarios, write reports/evidence/graph
  python app.py evaluate              run the 30-case evaluation, baselines and efficiency benchmark
  python app.py demo                  generate + pipeline + evaluate (the 10-minute demo flow)
  python app.py journal-eval          frozen held-out protocol (dev / validation / final) with CIs and ablations
  python app.py run [--bundle NAME] [--input FILE] [--keep-rows]
                                      one reproducible run folder under outputs/runs/<run_id>/ (conservative evidence)
                                      bundles: customer_support (default), penguins
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.data_generator import generate_customer_support_data, save_raw  # noqa: E402
from src.lineage import draw_lineage  # noqa: E402
from src.manifest import file_sha256, load_manifest, load_yaml  # noqa: E402
from src.pipeline import run_pipeline  # noqa: E402
from src.policy import load_policy  # noqa: E402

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
    from src.evaluation import APPROACHES, run_full_evaluation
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
    from src.journal_evaluation import run_evaluation, write_report
    out = ROOT / "outputs" / "journal_evaluation"
    res = run_evaluation(out)
    path = write_report(res, out)
    fin = res["metrics"]["final_heldout"]["P4_propagated"]
    print(f"Held-out protocol: manifest {res['manifest_sha256'][:16]}…, final split {fin['n_cases']} cases")
    print(f"Proposed decision accuracy {fin['decision_accuracy']['estimate']:.3f}; false-allow "
          f"{fin['false_allow']['k']}/{fin['false_allow']['n']}. Regression on a same-author set: see report.")
    print(f"Report: {path.relative_to(ROOT)}  ·  metrics: outputs/journal_evaluation/metrics.json")


BUNDLES = ROOT / "config" / "bundles"
BUNDLE_DEFAULT_INPUT = {"customer_support": RAW, "penguins": ROOT / "data" / "penguins" / "penguins.csv"}


def cmd_run(args) -> None:
    from src.input_loader import InputFormatError
    from src.manifest import load_bundle
    from src.run_workspace import execute_run, prepare_input
    from src.safety import UnsafePathError, safe_join
    try:
        bundle_dir = safe_join(BUNDLES, args.bundle)
    except UnsafePathError as exc:
        print(f"Not run: invalid bundle name: {exc}")
        raise SystemExit(2)
    if not (bundle_dir / "manifest.yaml").exists():
        print(f"Unknown bundle '{args.bundle}'. Available: {sorted(p.name for p in BUNDLES.iterdir() if p.is_dir())}")
        raise SystemExit(2)
    b = load_bundle(bundle_dir)
    src = Path(args.input) if args.input else BUNDLE_DEFAULT_INPUT.get(args.bundle, RAW)
    if not src.exists():
        if src == RAW:
            cmd_generate(argparse.Namespace(rows=1000, seed=42))
        else:
            print(f"Not run: input file not found: {src.name}")
            raise SystemExit(2)
    schema = None
    if args.schema:
        from src.manifest import load_yaml
        try:
            schema = load_yaml(Path(args.schema))
        except (OSError, ValueError) as exc:
            print(f"Not run: could not read the schema file: {type(exc).__name__}")
            raise SystemExit(2)
    try:
        from src.input_loader import read_bounded_file
        data = read_bounded_file(src)  # size is checked before the file is read
        prep = prepare_input(data, src.name, sensitive_fields=b["manifest"]["sensitive_fields"],
                             schema=schema)
    except InputFormatError as exc:
        print(f"Not run: {exc}")
        raise SystemExit(2)
    advisor = None
    if args.advisor:
        from src.advisor import AdvisorUnavailable, default_advisor
        try:
            advisor = default_advisor()
        except AdvisorUnavailable as exc:
            print(f"Advisory model not used: {exc}. The run continues without suggestions.")
    hybrid = None
    if getattr(args, "hybrid", False):
        from src.ai_model import ThresholdConfigError
        from src.hybrid import load_hybrid
        from src.advisor import AdvisorUnavailable as _Unavail
        try:
            hybrid = load_hybrid(args.bundle)
        except (ThresholdConfigError, _Unavail) as exc:
            print(f"Not run: the hybrid decision is unavailable: {exc}")
            raise SystemExit(2)
    try:
        summary = execute_run(prep, b["manifest"], b["policy"], b["operations"], outputs_root=ROOT / "outputs",
                              run_id=args.run_id, gate=args.gate, evidence_mode="conservative",
                              retain_data=args.keep_rows, advisor=advisor, hybrid=hybrid)
    except FileExistsError as exc:
        print(f"Not run: {exc}. Choose a new --run-id.")
        raise SystemExit(2)
    except UnsafePathError as exc:
        print(f"Not run: {exc}. Nothing was written.")
        raise SystemExit(2)
    print(f"Bundle {args.bundle} · run {summary['run_id']}: {summary['status']} · decisions {summary['decisions']}")
    kept = "rows kept (--keep-rows)" if args.keep_rows else "no row values stored (default)"
    print(f"Folder: outputs/runs/{summary['run_id']}/ · {kept}")


def cmd_ai_calibrate(args) -> None:
    from src.advisor import AdvisorUnavailable, WordLlamaEmbedder, model_provenance
    from src import ai_calibration as C
    try:
        emb = WordLlamaEmbedder()
    except AdvisorUnavailable as exc:
        print(f"Not run: the AI model cannot be loaded: {exc}")
        raise SystemExit(2)
    result = C.calibrate(emb, model_name="WordLlama l2_supercat (pretrained, local)", provenance=model_provenance(),
                         write=not args.dry_run)
    print(json.dumps({k: result[k] for k in ("platt", "thresholds", "calibration_sha256", "calibration_brier",
                                            "calibration_ece", "selection")}, indent=2, default=float))
    print("dry run: nothing written" if args.dry_run else "wrote config/ai_thresholds.json and results/ai_calibration/")


def cmd_ai_evaluate(args) -> None:
    from src.advisor import AdvisorUnavailable, WordLlamaEmbedder
    from src import ai_evaluation as E
    from src.ai_model import ThresholdConfigError
    from src.ai_calibration import CalibrationError
    from src.ai_evaluation import LeakageError
    out = Path(args.out) if args.out else E.OUT_DIR
    if out.exists() and any(out.iterdir()):
        print(f"Not run: {out} is not empty. Choose an empty folder; historical results are never overwritten.")
        raise SystemExit(2)
    try:
        emb = WordLlamaEmbedder()
        result = E.evaluate(emb, out_dir=out, write=True)
    except (AdvisorUnavailable, ThresholdConfigError, CalibrationError, LeakageError) as exc:
        print(f"Not run: {exc}")
        raise SystemExit(2)
    for name in ("deterministic", "ai_only", "hybrid"):
        s = result["summaries"][name]
        print(f"{name:13s} accuracy {s['accuracy']['estimate']:.3f}  macro F1 {s['macro_f1']:.3f}  "
              f"false allow {s['false_allow']['k']}/{s['false_allow']['n']}  false deny {s['false_deny']['k']}/{s['false_deny']['n']}")
    print(f"changed by the AI: {result['changed_count']} phrase(s). Written to {out}/")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--rows", type=int, default=1000)
    g.add_argument("--seed", type=int, default=42)
    sub.add_parser("pipeline")
    sub.add_parser("evaluate")
    sub.add_parser("demo")
    sub.add_parser("journal-eval")
    sm = sub.add_parser("scenario-manifest", help="write the frozen manifest for a scenario split")
    sm.add_argument("--split", choices=["development", "heldout"], required=True)
    se = sub.add_parser("scenario-eval", help="run a scenario split once and write its metrics")
    se.add_argument("--split", choices=["development", "heldout"], required=True)
    se.add_argument("--frozen", default=None, help="frozen manifest to check against before running")
    ae = sub.add_parser("advisor-eval", help="calibrate purpose-mapping thresholds on dev, evaluate held-out once")
    ae.add_argument("--out", default="results/advisor_calibration_v41", help="new folder for the result JSON; refused if it is not empty (historical results are never overwritten)")
    pf = sub.add_parser("performance", help="repeated timing and memory measurements")
    pf.add_argument("--repeats", type=int, default=10)
    r = sub.add_parser("run")
    r.add_argument("--input", default=None, help="CSV, Parquet or JSON file (default: the demo dataset)")
    r.add_argument("--run-id", default=None)
    r.add_argument("--gate", choices=["audit", "gate"], default="audit",
                   help="audit: findings only. gate: simulated output filter (FAIL does not write that output)")
    r.add_argument("--bundle", default="customer_support", help="dataset bundle folder under config/bundles/")
    r.add_argument("--schema", default=None,
                   help="optional YAML/JSON schema: {columns: {name: int|float|str|bool|datetime}, required: [...]}")
    r.add_argument("--keep-rows", action="store_true", help="also write the input copy and cleaned table (off by default)")
    r.add_argument("--advisor", action="store_true",
                   help="add advisory mapping suggestions from the local WordLlama model (never changes decisions)")
    r.add_argument("--hybrid", action="store_true",
                   help="use the hybrid decision: policy rules plus the calibrated AI model (needs `ai-calibrate` first)")
    ac = sub.add_parser("ai-calibrate", help="fit the AI model's Platt parameters and thresholds on the calibration split only")
    ac.add_argument("--dry-run", action="store_true", help="print the result without writing config/ai_thresholds.json")
    ae5 = sub.add_parser("ai-evaluate", help="evaluate deterministic, AI-only and hybrid decisions on the test split")
    ae5.add_argument("--out", default=None, help="output folder (default results/ai_evaluation; refused if it is not empty)")
    args = parser.parse_args()
    if args.cmd == "generate":
        cmd_generate(args)
    elif args.cmd == "pipeline":
        cmd_pipeline(args)
    elif args.cmd == "evaluate":
        cmd_evaluate(args)
    elif args.cmd == "journal-eval":
        cmd_journal_eval(args)
    elif args.cmd == "ai-calibrate":
        cmd_ai_calibrate(args)
    elif args.cmd == "ai-evaluate":
        cmd_ai_evaluate(args)
    elif args.cmd == "scenario-manifest":
        from src.scenario_protocol import write_manifest
        print(write_manifest(args.split, ROOT / "results" / "evaluation"))
    elif args.cmd == "scenario-eval":
        from src.scenario_eval import main as scenario_main
        argv = ["--split", args.split, "--out", str(ROOT / "results" / "evaluation")]
        if args.frozen:
            argv += ["--frozen", args.frozen]
        raise SystemExit(scenario_main(argv))
    elif args.cmd == "advisor-eval":
        from src.advisor import default_advisor
        from src.advisor_calibration import run_protocol
        out = ROOT / args.out
        if out.exists() and any(out.iterdir()):
            print("Not run: the output folder already exists and is not empty; choose a new --out folder.")
            sys.exit(2)
        out.mkdir(parents=True, exist_ok=True)
        report = run_protocol(out, advisor=default_advisor())
        for name, cmp in report["comparisons_on_test"].items():
            print(f"{name}: difference {cmp['difference']:.3f} (95% CI {cmp['ci95_low']:.3f} to {cmp['ci95_high']:.3f})")
    elif args.cmd == "performance":
        from src.performance import run as perf_run
        perf_run(ROOT / "results" / "evaluation", repeats=args.repeats)
        print("wrote results/evaluation/performance.json")
    elif args.cmd == "run":
        if args.run_id is None:
            from src.runtime_lineage import new_run_id
            args.run_id = new_run_id()
        cmd_run(args)
    else:
        cmd_generate(argparse.Namespace(rows=1000, seed=42))
        cmd_pipeline()
        cmd_evaluate()


if __name__ == "__main__":
    main()
