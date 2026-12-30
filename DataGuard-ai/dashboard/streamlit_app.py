"""DataGuard AI: AI-Powered Purpose-Aware Data Governance Engine. Run with:  streamlit run dashboard/streamlit_app.py

Pages: Guided Story · Overview · Data Workbench · Policy Studio · AI Decision Center · Lineage Explorer ·
Evidence & Audit · Evaluation Lab · Settings & Model.

Everything runs locally. Every number and chart comes from stored run folders, policy files or the evaluation
result files. Nothing here is hard-coded or simulated. Uploaded data is held in memory for the session.
"""
from __future__ import annotations

import json
import platform
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dashboard import charts as C  # noqa: E402
from dashboard import ui  # noqa: E402
from src.advisor import AdvisorUnavailable  # noqa: E402
from src.ai_model import MODEL_VERSION, ThresholdConfigError, THRESHOLDS_PATH, load_params  # noqa: E402
from src.dashboard_data import (activity_over_time, ai_scores, collect_runs, column_profile, decision_distribution,  # noqa: E402
                                decision_rows, kpis, mode_split, preview_frame, violation_breakdown)
from src.decision_fusion import DEFAULT_OPTIONS, FUSION_VERSION  # noqa: E402
from src.evidence import replay_evidence  # noqa: E402
from src.hybrid import load_hybrid  # noqa: E402
from src.input_loader import DEFAULT_MAX_BYTES, InputFormatError, SUPPORTED_FORMATS, read_bounded_file  # noqa: E402
from src.lineage_view import neighbourhood, summary as lineage_summary  # noqa: E402
from src.manifest import load_bundle  # noqa: E402
from src.review import REVIEWER_ENV, STATUSES, UNCONFIGURED, ReviewError, record_review, reviewer_id  # noqa: E402
from src.run_story import ai_quality, build_story, graph_view, task_view  # noqa: E402
from src.run_workspace import (TamperedRunError, delete_run, execute_run, list_runs, load_run, open_run,  # noqa: E402
                               preflight, preflight_blocked, prepare_input, run_markdown)
from src.runtime_lineage import new_run_id  # noqa: E402
from src.safety import UnsafePathError, validate_id, validate_operations  # noqa: E402
from src.utils import read_json  # noqa: E402

OUT = ROOT / "outputs"
AI_EVAL = ROOT / "results" / "ai_evaluation" / "metrics.json"
RULE_EVAL = ROOT / "results" / "journal_evaluation_gen1.1" / "metrics.json"
PAGES = ["Overview", "Data Workbench", "Policy Studio", "AI Decision Center", "Lineage Explorer",
         "Evidence & Audit", "Evaluation Lab", "Settings & Model"]
LIVE = "Guided Story"
PAGE_OF_STEP = {"input": PAGES[1], "check": PAGES[1], "run": PAGES[1], "decide": PAGES[3],
                "lineage": PAGES[4], "evidence": PAGES[5]}
DECISIONS = ("PASS", "WARN", "FAIL")
TAGLINE = ui.TAGLINE

st.set_page_config(page_title=f"{ui.PRODUCT}", layout="wide")
ui.inject_theme()

# Shipped as built files in dashboard/pipeline_component/dist, so Node is not needed to run the dashboard.
_REACT = components.declare_component("dataguard_pipeline", path=str(ROOT / "dashboard" / "pipeline_component" / "dist"))
pipe_slot = None  # set by the pages that show the progress strip

_click = st.session_state.get("pipeline")
if isinstance(_click, dict) and _click.get("n") != st.session_state.get("_pipe_seen"):
    st.session_state["_pipe_seen"] = _click.get("n")
    if _click.get("page") in [LIVE, *PAGES]:
        st.session_state["page_nav"] = _click["page"]
_open = st.session_state.get("story_player")  # the button on the last step of the Guided Story
if isinstance(_open, dict) and _open.get("n") != st.session_state.get("_story_seen"):
    st.session_state["_story_seen"] = _open.get("n")
    if _open.get("page") in PAGES:
        st.session_state["page_nav"] = _open["page"]
if "pending_page" in st.session_state:  # set by a finished run; applied before the sidebar radio is drawn
    st.session_state["page_nav"] = st.session_state.pop("pending_page")


def _state(key, default):
    if key not in st.session_state:
        st.session_state[key] = default
    return st.session_state[key]


def _json(path, default=None):
    try:
        return read_json(path)
    except (FileNotFoundError, ValueError):
        return default


def _go(target: str) -> None:
    """Callback for quick actions. Runs before the sidebar radio is drawn, so the change is allowed."""
    st.session_state["page_nav"] = target


def _show(chart, title: str, body: str) -> None:
    if chart is None:
        ui.empty_state(title, body)
    else:
        st.altair_chart(chart, width="stretch")


def _reviewer_label() -> str:
    try:
        return reviewer_id()
    except ReviewError:
        return "invalid label in environment (see Settings)"


BUNDLES = ROOT / "config" / "bundles"
BUNDLE_NAMES = sorted(p.name for p in BUNDLES.iterdir() if (p / "manifest.yaml").exists())
ui.brand_sidebar()
bundle_name = st.sidebar.selectbox("Policy bundle", BUNDLE_NAMES, index=BUNDLE_NAMES.index("customer_support"),
                                   help="Each bundle is a manifest, a policy and an operations file. Changing it clears the loaded input.")
if st.session_state.get("bundle_name") != bundle_name:
    st.session_state["bundle_name"] = bundle_name
    for key in ("input_bytes", "input_name", "input_fmt", "prep", "operations", "preflight_ok"):
        st.session_state.pop(key, None)
bundle = load_bundle(BUNDLES / bundle_name)
manifest = bundle["manifest"]
policy = bundle["policy"]
default_ops = bundle["operations"]
history = list_runs(OUT)
_state("page_nav", LIVE if history else PAGES[0])
page = st.sidebar.radio("Navigate", [LIVE, *PAGES], key="page_nav", label_visibility="collapsed")
# Active run selector. Widget values cannot be changed after the widget is drawn in the same run, so the
# start-run and delete actions set "pending_active" and it is applied here, before the selector is created.
run_ids = [h["run_id"] for h in history]
if "pending_active" in st.session_state:
    pending = st.session_state.pop("pending_active")
    st.session_state["run_select"] = pending if pending in run_ids else (run_ids[0] if run_ids else None)
if run_ids:
    newest = max(run_ids, key=lambda r: (OUT / "runs" / r / "run.json").stat().st_mtime)
    if st.session_state.get("run_select") not in run_ids:
        st.session_state["run_select"] = newest
    active = st.sidebar.selectbox("Active run", run_ids, key="run_select",
                                  help="The run shown on the decision, lineage and evidence pages. Newest by default.")
else:
    active = None
run_dir = None
if active:
    try:
        run_dir = open_run(OUT, active)
    except (UnsafePathError, TamperedRunError, FileNotFoundError, ValueError) as exc:
        st.sidebar.error(f"The selected run cannot be opened: {exc}")
run = load_run(run_dir) if run_dir is not None and (run_dir / "run.json").exists() else None

st.sidebar.caption("Research prototype. Not a legal compliance tool. The AI supports the decision and cannot override a policy FAIL.")


def _hybrid_status():
    """Whether the AI decision can be used for this bundle. Returns (ok, message) and never raises."""
    try:
        load_params(THRESHOLDS_PATH, bundle=bundle_name)
    except ThresholdConfigError as exc:
        return False, str(exc)
    return True, "calibrated thresholds found for this bundle"


def _calibration_for_bundle():
    try:
        return load_params(THRESHOLDS_PATH, bundle=bundle_name)
    except ThresholdConfigError:
        return None


# ============================================================================================
# Guided Story
# ============================================================================================
if page == LIVE:
    if st.session_state.get("run_done"):
        st.success(st.session_state.pop("run_done"))
    lin_path = (run_dir / "graphs" / "lineage.json") if run_dir is not None else None
    if run is None or lin_path is None or not lin_path.exists():
        ui.hero(LIVE, "Follow the data from the moment it arrives to the final decision, one stop at a time.")
        ui.empty_state("No run to show yet", "Start a run in the Data Workbench. The story opens here as soon as it finishes.")
        st.button("Open Data Workbench", on_click=_go, args=(PAGES[1],), type="primary")
    else:
        # The manifest and policy saved with the run, so the story stays true if the bundle is edited later.
        story = build_story(run, read_json(lin_path), _json(run_dir / "config" / "manifest.json", manifest),
                            _json(run_dir / "config" / "policy.json", policy), _json(run_dir / "input_meta.json"), _json(AI_EVAL))
        _REACT(view="story", story=story, openPage=PAGES[3], key="story_player", default=None, height=820)
        real = f" The real run took {story['meta']['real_ms']} ms, so it is replayed slowly here." if story["meta"]["real_ms"] is not None else ""
        st.caption(f"Run {active}. Everything shown was recorded by this run.{real}")

# ============================================================================================
# 1 Overview
# ============================================================================================
elif page == PAGES[0]:
    ui.hero(ui.PRODUCT, TAGLINE + ". It checks whether each use of a dataset matches the reason the data was collected.")
    pipe_slot = st.container()
    runs = collect_runs(OUT)
    df = decision_rows(runs)
    K = kpis(df, len(runs), len({r["input_sha"] for r in runs if r.get("input_sha")}))
    bad_runs = sum(1 for h in history if h["status"] != "ok")
    if run is not None:
        st.button("Play the guided story", on_click=_go, args=(LIVE,), type="primary")
    st.subheader("All decisions so far")
    row = st.columns(4)
    row[0].markdown(ui.kpi("Allowed", K["PASS"], "final result PASS", ui.PASS), unsafe_allow_html=True)
    row[1].markdown(ui.kpi("Needs a person", K["WARN"], "final result WARN", ui.WARN), unsafe_allow_html=True)
    row[2].markdown(ui.kpi("Not allowed", K["FAIL"], "final result FAIL", ui.FAIL), unsafe_allow_html=True)
    row[3].markdown(ui.kpi("Waiting for review", K["pending_reviews"], "no person has looked yet", ui.BLUE), unsafe_allow_html=True)
    st.caption(f"{K['runs']} run(s) on {K['datasets']} dataset(s). The AI read {K['ai_assisted']} of {K['decisions']} task(s) "
               f"and changed {K['ai_changed']} answer(s).")
    ok, msg = _hybrid_status()
    if not ok:
        st.warning(f"AI decision unavailable for this bundle: {msg}")
    if bad_runs:
        st.warning(f"{bad_runs} run folder(s) are failed, unreadable or inconsistent.")
    left, right = st.columns(2)
    with left:
        st.subheader("Decisions over time")
        _show(C.activity_over_time(activity_over_time(df)), "Nothing to plot yet", "Start a run in the Data Workbench.")
    with right:
        st.subheader("What the rules found most often")
        _show(C.violation_breakdown(violation_breakdown(runs)), "No findings yet", "Rules that raise a concern are counted here.")
    with st.expander("More charts and all runs"):
        left, right = st.columns(2)
        with left:
            st.markdown("**Decision distribution**")
            _show(C.decision_distribution(decision_distribution(df)), "No decisions yet", "Start a run in the Data Workbench.")
            st.markdown("**Column-name risk (AI)**")
            _show(C.risk_histogram(ai_scores(runs)["risk"]), "No AI assessments yet", "Risk values come from hybrid runs. They are not calibrated.")
        with right:
            st.markdown("**Rules with AI, and rules only**")
            _show(C.approach_split(mode_split(df)), "No runs yet", "Hybrid runs add the AI decision to the rules.")
            st.markdown("**Recent runs**")
            if history:
                st.dataframe(pd.DataFrame(history[:10]).rename(columns={"run_id": "run", "gate": "output mode"}), hide_index=True, width="stretch")
            else:
                st.caption("No runs yet.")
    st.caption("This dashboard makes no network requests and uploads nothing to any service. Uploaded rows stay in memory "
               "for the session. Run folders hold hashes, schema, counts, lineage and evidence, and no row values unless you tick "
               "Keep rows.")

# ============================================================================================
# 2 Data Workbench
# ============================================================================================
elif page == PAGES[1]:
    ui.hero("Data Workbench", "Load a dataset, check it, then start a run.")
    # A fixed slot above the tabs, so they keep their position and Streamlit does not reset the selected tab.
    pipe_slot = st.container()
    step1, step2, step3, step4 = st.tabs(["1 Dataset", "2 Operations", "3 Preflight", "4 Run"])
    with step1:
        source = st.radio("Input", ["Demo dataset (bundle sample)", "Upload CSV, Parquet or JSON"], key="source", horizontal=True)
        if source.startswith("Demo"):
            demo = (ROOT / "data" / "raw" / "customer_support_data.csv" if bundle_name == "customer_support"
                    else ROOT / "data" / "penguins" / "penguins.csv")
            if not demo.exists():
                st.warning("Demo data not found. Run `python app.py generate` first.")
            else:
                st.session_state["input_bytes"] = read_bounded_file(demo)
                st.session_state["input_name"] = demo.name
                st.session_state["input_fmt"] = None
        else:
            up = st.file_uploader("Drop a dataset here, or browse", type=list(SUPPORTED_FORMATS) + ["pq"], accept_multiple_files=False)
            if up is not None and up.size > DEFAULT_MAX_BYTES:
                st.error(f"Input rejected: the file is larger than {DEFAULT_MAX_BYTES // (1024 * 1024)} MB. "
                         "Choose a smaller file or split it.")
                st.session_state.pop("input_bytes", None)
                up = None
            if up is not None:
                st.session_state["input_bytes"] = up.getvalue()
                st.session_state["input_name"] = up.name
                st.session_state["input_fmt"] = None
        data = st.session_state.get("input_bytes")
        if data is None:
            ui.empty_state("No input yet", "Choose the demo dataset or upload a CSV, Parquet or JSON file (50 MB limit).")
        else:
            try:
                prep = prepare_input(data, st.session_state["input_name"], fmt=st.session_state.get("input_fmt"),
                                     sensitive_fields=manifest["sensitive_fields"])
                st.session_state["prep"] = prep
                m = prep["meta"]
                df_in = prep["df"]
                restricted = [c for c in policy["restricted_fields"] if c in df_in.columns]
                sensitive = [c for c in manifest["sensitive_fields"] if c in df_in.columns]
                cells = int(df_in.size)
                missing_cells = int(df_in.isna().sum().sum())
                row = st.columns(4)
                row[0].markdown(ui.kpi("Rows", f"{m['row_count']:,}", m["label"], ui.BLUE), unsafe_allow_html=True)
                row[1].markdown(ui.kpi("Columns", m["column_count"], f"{len(restricted)} restricted · {len(sensitive)} sensitive", ui.BLUE),
                                unsafe_allow_html=True)
                row[2].markdown(ui.kpi("Missing cells", f"{(100.0 * missing_cells / cells) if cells else 0:.1f}%",
                                       f"{missing_cells:,} of {cells:,}", ui.WARN), unsafe_allow_html=True)
                row[3].markdown(ui.kpi("Size", f"{m['size_bytes'] / 1024:.1f} KB", m["format"], ui.PLAIN), unsafe_allow_html=True)
                st.caption(f"Format {m['format']} · SHA-256 `{m['sha256']}` · schema hash `{m['schema_hash'][:16]}…`")
                if m["privacy"]["contains_sensitive_fields"]:
                    st.warning("Sensitive fields flagged (not removed): " + ", ".join(m["privacy"]["contains_sensitive_fields"]))

                st.subheader("Preview")
                reveal = st.toggle("Reveal restricted and sensitive columns for this session", value=False, key="reveal",
                                   help="Off by default. Affects only this preview. Nothing is written to disk.")
                if reveal:
                    st.warning("Restricted and sensitive values are visible on this screen for this session.")
                st.caption("The first 10 rows. Restricted and sensitive columns are masked unless you reveal them. "
                           "The preview is read from memory and is not written to the run folder.")
                st.dataframe(preview_frame(df_in, restricted, sensitive, reveal=reveal), hide_index=True, width="stretch")

                with st.expander("Column details and policy fit"):
                    left, right = st.columns([3, 2])
                    with left:
                        st.subheader("Column schema")
                        prof = column_profile(df_in, restricted, sensitive)
                        prof_show = prof.assign(restricted=prof["restricted"].map({True: "yes", False: ""}),
                                                sensitive=prof["sensitive"].map({True: "yes", False: ""}))
                        st.dataframe(prof_show[["column", "type", "missing_pct", "distinct", "restricted", "sensitive"]],
                                     hide_index=True, width="stretch")
                    with right:
                        st.subheader("Missing values by column")
                        _show(C.missing_bars(prof[["column", "missing_pct", "type"]]), "No columns", "The table has no columns.")
                    st.subheader("Bundle fit")
                    fit = (f"<div class='muted'>Bundle dataset: <b>{ui.esc(manifest['dataset_id'])}</b> · approved purpose: "
                           f"{ui.esc(manifest['approved_purpose'])}</div>"
                           f"<div style='margin-top:8px'>{len(restricted)} of {len(policy['restricted_fields'])} restricted fields "
                           f"from this bundle appear in the input.</div>")
                    st.markdown(ui.card("Does this bundle apply to this data?", fit), unsafe_allow_html=True)
                    if not restricted and bundle_name == "customer_support" and source.startswith("Upload"):
                        st.info("None of this bundle's restricted fields are in your file. The field-level checks cannot apply. "
                                "A dataset with other fields needs its own domain policy bundle. See the user guide.")
            except InputFormatError as exc:
                st.session_state.pop("prep", None)
                st.error(f"Input rejected: {exc}. Check the file format and column names, then upload again.")
        if st.button("Clear input from memory"):
            for key in ("input_bytes", "input_name", "input_fmt", "prep"):
                st.session_state.pop(key, None)
            st.rerun()
    with step2:
        st.caption("Operations come from the bundle. You can replace them with a YAML file. Names are validated.")
        ops_file = st.file_uploader("Optional operations YAML", type=["yaml", "yml"], key="ops_up")
        if ops_file is not None:
            try:
                loaded = yaml.safe_load(ops_file.getvalue()) or {}
                ops_loaded = loaded.get("operations", []) if isinstance(loaded, dict) else None
                if not isinstance(ops_loaded, list):
                    raise ValueError("expected a top-level 'operations' list")
                problems = validate_operations(ops_loaded, manifest.get("dataset_id"))
                if problems:
                    st.session_state.pop("operations", None)
                    st.error("Operations file rejected: " + "; ".join(problems))
                else:
                    st.session_state["operations"] = ops_loaded
                    st.success(f"{len(ops_loaded)} operations loaded.")
            except Exception as exc:  # malformed YAML is shown, not raised
                st.error(f"Could not read the operations file ({type(exc).__name__}). Check the YAML syntax.")
        else:
            st.session_state["operations"] = default_ops
        ops_now = st.session_state.get("operations", default_ops)
        st.dataframe(pd.DataFrame([{"operation": o["operation_id"], "kind": o.get("kind", "report"),
                                    "declared purpose": o.get("operation_purpose") or "(not declared)",
                                    "fields": ", ".join(o.get("fields_used", [])), "target": o.get("target") or "",
                                    "output": o["output_asset"]} for o in ops_now]),
                     hide_index=True, width="stretch")
    with step3:
        prep = st.session_state.get("prep")
        ops = st.session_state.get("operations", default_ops)
        if prep is None:
            ui.empty_state("Load an input first", "Preflight checks run on the dataset loaded in step 1.")
        else:
            checks = preflight(prep, manifest, policy, ops)
            st.session_state["preflight_ok"] = not preflight_blocked(checks)
            st.dataframe(pd.DataFrame(checks), hide_index=True, width="stretch")
            if preflight_blocked(checks):
                failing = [c for c in checks if c.get("status") == "FAIL"]
                st.error("Blocked: " + "; ".join(f"{c['check']}: {c['detail']}" for c in failing)
                         + ". Fix the input or the operations, then check again.")
            else:
                st.success("No blocking problems. Warnings are shown above and do not stop the run.")
    with step4:
        prep = st.session_state.get("prep")
        ops = st.session_state.get("operations", default_ops)
        if prep is None:
            ui.empty_state("Load an input first", "Step 1 loads the dataset that this run will analyse.")
        elif not st.session_state.get("preflight_ok", False):
            st.error("The run is blocked until the preflight checks pass. Open step 3 to see the failing check.")
        else:
            hyb_ok, hyb_msg = _hybrid_status()
            typed = st.text_input("Run ID", value="", key="run_id_input",
                                  placeholder=_state("proposed_run_id", new_run_id()),
                                  help="Leave empty to use the suggested ID. Existing runs are never overwritten.")
            rid = typed.strip() or _state("proposed_run_id", new_run_id())
            mode_hybrid = st.toggle("Hybrid decision (policy rules + calibrated AI model)", value=hyb_ok, disabled=not hyb_ok,
                                    help="The AI can lower a PASS to WARN, or raise a WARN to PASS in one narrow case. It never overrides a policy FAIL.")
            if not hyb_ok:
                st.caption(f"Hybrid decision unavailable: {hyb_msg}. The run uses the deterministic policy rules.")
            keep = st.checkbox("Keep rows for this run (writes the input copy and cleaned table to disk)", value=False,
                               help="Off by default. When off, the run folder holds schema, hashes, aggregates, lineage and evidence, but no row values.")
            gate = st.selectbox("Output mode", ["audit", "gate"],
                                help="audit: findings only, every output is written. gate: a simulated output filter; a FAIL decision does not write that operation's output. This is not access control.")
            if st.button("Start run", disabled=st.session_state.get("running", False), type="primary"):
                try:
                    validate_id(rid, "run ID")
                except UnsafePathError as exc:
                    st.error(f"Invalid run ID: {exc}. Use letters, digits, '-' or '_'.")
                else:
                    if (OUT / "runs" / rid).exists():
                        st.error(f"Run {rid} already exists. Choose a new run ID; existing runs are never overwritten.")
                    else:
                        st.session_state["running"] = True
                        try:
                            hybrid = None
                            if mode_hybrid:
                                try:
                                    hybrid = load_hybrid(bundle_name)
                                except (ThresholdConfigError, AdvisorUnavailable) as exc:
                                    st.warning(f"Hybrid decision not used: {exc}. The run uses the policy rules only.")
                            with st.spinner("Running the pipeline…"):
                                execute_run(prep, manifest, policy, ops, outputs_root=OUT, run_id=rid, gate=gate,
                                                      retain_data=keep, hybrid=hybrid)
                            st.session_state["pending_active"] = rid
                            st.session_state["proposed_run_id"] = new_run_id()
                            st.session_state["run_done"] = f"Run {rid} finished."
                            st.session_state["pending_page"] = LIVE
                            st.rerun()
                        except (FileExistsError, RuntimeError, UnsafePathError) as exc:
                            st.error(f"Run failed: {exc}. The run folder keeps what was written.")
                        finally:
                            st.session_state["running"] = False

# ============================================================================================
# 3 Policy Studio
# ============================================================================================
elif page == PAGES[2]:
    ui.hero("Policy Studio", "What this data may be used for, and how sure the AI must be. People write the rules; the AI limits were set from examples.")
    cal = _calibration_for_bundle()
    left, right = st.columns(2)
    with left:
        st.markdown("<div class='muted'>Policy rules</div>", unsafe_allow_html=True)
        allowed = "".join(f"<span class='badge pass'>{ui.esc(u)}</span>" for u in manifest["allowed_uses"])
        forbidden = "".join(f"<span class='badge fail'>{ui.esc(u)}</span>" for u in manifest["forbidden_uses"])
        restricted = "".join(f"<span class='badge warn'>{ui.esc(u)}</span>" for u in policy["restricted_fields"]) or "none"
        sensitive = "".join(f"<span class='badge neutral'>{ui.esc(u)}</span>" for u in manifest["sensitive_fields"]) or "none"
        body = (f"<div class='muted'>Dataset {ui.esc(manifest['dataset_id'])} · version {ui.esc(manifest['version'])} · "
                f"policy {ui.esc(policy.get('policy_version'))}</div>"
                f"<div class='muted' style='margin-top:10px'>Approved purpose</div><div>{ui.esc(manifest['approved_purpose'])}</div>"
                f"<div class='muted' style='margin-top:10px'>Allowed uses</div><div>{allowed}</div>"
                f"<div class='muted' style='margin-top:10px'>Forbidden uses</div><div>{forbidden}</div>"
                f"<div class='muted' style='margin-top:10px'>Restricted fields</div><div>{restricted}</div>"
                f"<div class='muted' style='margin-top:10px'>Sensitive fields</div><div>{sensitive}</div>"
                f"<div class='muted' style='margin-top:10px'>Decision behaviour</div>"
                f"<div>A restricted field in use gives {ui.decision_badge(policy['field_violation_decision'])}. "
                "A forbidden use or keyword gives FAIL. Missing lineage gives WARN.</div>")
        st.markdown(ui.card("Rules written for this bundle", body), unsafe_allow_html=True)
    with right:
        st.markdown("<div class='muted'>AI thresholds</div>", unsafe_allow_html=True)
        if cal is None:
            body = ("<div>No calibrated AI thresholds exist for this bundle.</div>"
                    "<div class='muted' style='margin-top:8px'>The hybrid decision is unavailable here, so the deterministic "
                    "policy rules decide. Thresholds from another bundle are never reused.</div>")
            st.markdown(ui.card("Calibration", body), unsafe_allow_html=True)
        else:
            body = (f"<div>{ui.ai_badge('calibrated for this bundle')}</div>"
                    f"<div style='margin-top:10px'>Reject at or below <b>{cal.t_low:.2f}</b> · "
                    f"accept at or above <b>{cal.t_high:.2f}</b> · review in between</div>"
                    f"<div class='muted' style='margin-top:8px'>Calibration file SHA-256 {ui.esc((cal.calibration_sha256 or 'n/a')[:16])}…"
                    f" · Platt slope {cal.platt_a:.2f}</div>")
            st.markdown(ui.card("Calibration", body), unsafe_allow_html=True)
            _show(C.score_gauge(0.5, cal.t_low, cal.t_high), "", "")
            st.caption("The marker is a fixed example at 0.50 for the scale. It is not a decision.")
    st.subheader("How the rules combine with the AI")
    st.markdown("""
- **FAIL is final.** A forbidden use or keyword, or a restricted field with a FAIL setting. The AI cannot change it.
- **WARN** when the purpose is not recognised, missing, or a field is unknown, lineage is missing, or provenance is unknown.
- **PASS** only when the purpose matches an approved use and nothing else is flagged.
- **The AI** can lower a PASS to WARN on a conflict, and raise a WARN to PASS only when the purpose-wording rule is the only finding.
""")
    st.subheader("Check an edited policy file")
    st.caption("Saving policy changes from this screen is planned for a later release (see the remaining-work list). "
               "Here you can validate a file and download it.")
    up = st.file_uploader("Policy YAML", type=["yaml", "yml"], key="policy_check")
    if up is not None:
        problems = []
        try:
            raw = yaml.safe_load(up.getvalue()) or {}
        except yaml.YAMLError as exc:
            raw, problems = None, [f"the file is not valid YAML ({type(exc).__name__})"]
        if raw is not None:
            if not isinstance(raw, dict):
                problems.append("the top level must be a mapping")
            else:
                known = {"policy_version", "allowed_uses_extra", "forbidden_uses_extra", "removed_allowed_uses", "aliases",
                         "forbidden_keywords", "restricted_fields", "field_violation_decision"}
                unknown = sorted(set(raw) - known)
                if unknown:
                    problems.append(f"unknown keys: {unknown}")
                if raw.get("field_violation_decision", "WARN") not in ("WARN", "FAIL"):
                    problems.append("field_violation_decision must be WARN or FAIL")
                for key in ("restricted_fields", "forbidden_keywords"):
                    if key in raw and not (isinstance(raw[key], list) and all(isinstance(x, str) for x in raw[key])):
                        problems.append(f"{key} must be a list of text values")
                uses_allowed = set(manifest["allowed_uses"]) | set(raw.get("allowed_uses_extra") or [])
                uses_forbidden = set(manifest["forbidden_uses"]) | set(raw.get("forbidden_uses_extra") or [])
                aliases = raw.get("aliases") or {}
                for side, valid in (("allowed", uses_allowed), ("forbidden", uses_forbidden)):
                    for use in (aliases.get(side) or {}):
                        if use not in valid:
                            problems.append(f"alias for an unknown {side} use: '{use}'")
        if problems:
            st.error("Not valid: " + "; ".join(problems))
        else:
            st.success("Valid. It is not saved into the project. Download it and replace the bundle file yourself if you want to use it.")
            st.download_button("Download the checked file", up.getvalue(), file_name=up.name)

# ============================================================================================
# 4 AI Decision Center
# ============================================================================================
elif page == PAGES[3]:
    ui.hero("AI Decision Center", "Pick a task to see what the rules said, what the AI said, and the final answer. Then record your own review.")
    flash = st.session_state.pop("review_flash", None)
    if flash:
        st.success(flash)
    if run is None:
        ui.empty_state("No run selected", "Start a run in the Data Workbench. Its decisions appear here.")
    elif not run["results"]:
        ui.empty_state("No decisions in this run", "The run finished without operation results.")
    else:
        results = run["results"]
        mode = run["summary"].get("decision_mode") or ("hybrid" if run["summary"].get("hybrid") else "deterministic")
        st.markdown(f"Run `{run['summary']['run_id']}` · {ui.ai_badge('hybrid decision') if mode == 'hybrid' else ui.badge('deterministic only', 'neutral')}",
                    unsafe_allow_html=True)
        if mode != "hybrid":
            st.info("This run used the policy rules only. Start a run with the hybrid decision on to see the AI assessment.")
        choice = st.selectbox("Operation", [r["operation_id"] for r in results], key="ai_op")
        r = next(x for x in results if x["operation_id"] == choice)
        ev = run["evidence"].get(choice, {})
        hyb = ev.get("hybrid") or {}
        ai = hyb.get("ai") or {}
        fusion = hyb.get("fusion") or {}
        automated = r.get("automated_decision", r["decision"])
        ai_p = ai.get("compatibility_p")
        changed = automated != r["decision"]
        run_policy = _json(run_dir / "config" / "policy.json", policy)
        _REACT(view="decision", task=task_view(r, ev, run_policy.get("restricted_fields", [])), key="decision_view", default=None, height=330)
        with st.expander("Technical details"):
            left, right = st.columns([3, 2])
            with left:
                st.subheader("AI compatibility score")
                if ai_p is not None:
                    th = ai.get("thresholds") or {}
                    t_low, t_high = float(th.get("t_low", 0.05)), float(th.get("t_high", 0.75))
                    st.altair_chart(C.score_gauge(float(ai_p), t_low, t_high), width="stretch")
                    st.caption("Calibrated on the calibration split only. It is not a validated probability for other data. "
                               "Reject at or below the lower threshold, accept at or above the upper, review in between.")
                    m1, m2 = st.columns(2)
                    m1.markdown(ui.kpi("Compatibility (raw margin)", f"{ai.get('compatibility_raw', 0):+.3f}",
                                       "best allowed similarity minus best forbidden", ui.AI), unsafe_allow_html=True)
                    risk = ai.get("risk") or {}
                    m2.markdown(ui.kpi("Column-name risk (raw)", "n/a" if risk.get("value") is None else f"{risk['value']:.2f}",
                                       "uncalibrated similarity to restricted fields", ui.AI), unsafe_allow_html=True)
                    st.write(ai.get("explanation", ""))
                    st.caption(f"Model {ai.get('model_version')} · method {ai.get('method')} · evaluated: "
                               f"{(ai.get('evaluated') or {}).get('purpose') or 'no purpose declared'}")
                else:
                    ui.empty_state("No AI score for this operation", f"Status: {ai.get('status', 'not run')}. {ai.get('explanation', '')}")
            with right:
                st.subheader("Final decision")
                review_needed = r["decision"] != "PASS"
                body = (f"<div>{ui.decision_badge(r['decision'])} {ui.badge('changed by AI' if changed else 'policy decision stands', 'ai' if changed else 'neutral')}</div>"
                        f"<div style='margin-top:10px'>{ui.esc(r['reason'])}</div>"
                        f"<div style='margin-top:10px'>{ui.badge('human review required', 'warn') if review_needed else ui.badge('no review required', 'pass')}</div>")
                st.markdown(ui.card("Result and reason", body), unsafe_allow_html=True)
                st.subheader("Policy findings")
                for rule in r.get("rules", []):
                    sev = rule.get("severity", "")
                    kind = {"PASS": "pass", "WARN": "warn", "FAIL": "fail"}.get(sev, "neutral")
                    st.markdown(f"<div class='card slim'>{ui.badge(sev or 'n/a', kind)}"
                                f"<b>{ui.esc(rule['rule_id'])}</b><div class='muted' style='margin-top:4px'>{ui.esc(rule.get('message', ''))}</div></div>",
                                unsafe_allow_html=True)
            st.subheader("Why the final decision was made")
            contributions = fusion.get("contributions") or []
            if contributions:
                st.dataframe(pd.DataFrame([{"step": i + 1, "source": c_["source"], "rule": c_["rule"],
                                            "before": c_["before"], "after": c_["after"], "effect": c_["effect"]}
                                           for i, c_ in enumerate(contributions)]), hide_index=True, width="stretch")
            else:
                st.caption("No fusion record: the policy decision stands.")
            st.subheader("Decision history for this operation")
            hist = decision_rows(collect_runs(OUT))
            hist = hist[hist["operation"] == choice][["run_id", "date", "mode", "automated", "decision", "review_status"]] if not hist.empty else hist
            if hist.empty:
                st.caption("No other stored runs contain this operation.")
            else:
                st.dataframe(hist, hide_index=True, width="stretch")
        st.subheader("Human review")
        current = run["review"].get(choice, {})
        if current:
            st.caption(f"Recorded: status {current.get('status')} · action {current.get('action') or 'none'} · "
                       f"reviewer {current.get('reviewer_id')} · source {current.get('source')}")
        with st.form(f"review_{choice}"):
            status = st.selectbox("Review status", list(STATUSES), index=list(STATUSES).index(current.get("status", "pending")))
            action = st.selectbox("Reviewer action", ["no action (confirm the automated decision)", "accept", "reject"],
                                  help="accept or reject records the reviewer's own outcome. A reason is required. FAIL cannot be accepted.")
            reason = st.text_area("Reason (required for accept or reject)", value=current.get("reason", ""))
            note = st.text_input("Note", value=current.get("note", ""))
            reviewer_label = st.text_input("Reviewer label", value=current.get("reviewer_id", _reviewer_label()),
                                           help=f"A label, not a login. Set it with the {REVIEWER_ENV} environment variable.")
            if st.form_submit_button("Save review"):
                act = None if action.startswith("no action") else action
                try:
                    record_review(run_dir, choice, status=status, note=note, action=act, reason=reason,
                                  reviewer=reviewer_label, automated_decision=automated, final_decision=r["decision"])
                    st.session_state["review_flash"] = "Saved to this run's review.json. The automated decision is unchanged."
                    st.rerun()
                except ReviewError as exc:
                    st.error(f"Not saved: {exc}")

# ============================================================================================
# 5 Lineage Explorer
# ============================================================================================
elif page == PAGES[4]:
    ui.hero("Lineage Explorer", "Where the data came from and where it went, drawn only from what the run recorded.")
    lin_path = (run_dir / "graphs" / "lineage.json") if run_dir is not None else None
    if run is None or lin_path is None or not lin_path.exists():
        ui.empty_state("No lineage for this run", "Start a run in the Data Workbench. Lineage is recorded during the run.")
    else:
        lin = read_json(lin_path)
        decisions = {r["operation_id"]: r["decision"] for r in run["results"]}
        view = graph_view(lin, decisions)
        if not view["nodes"]:
            ui.empty_state("No recorded lineage", "This run recorded no assets. Nothing is drawn.")
        else:
            node_ids = {n["id"] for n in view["nodes"]}
            sel = st.session_state.get("lineage_sel")
            clicked = st.session_state.get("lineage_graph")
            if isinstance(clicked, dict) and clicked.get("n") != st.session_state.get("_lin_seen"):
                st.session_state["_lin_seen"] = clicked.get("n")
                sel = clicked.get("node")
                st.session_state["lineage_sel"] = sel
            if sel not in node_ids:
                sel = None
            nb = neighbourhood(view, sel) if sel else {"nodes": [], "edges": [], "upstream": [], "downstream": []}
            sm = lineage_summary(view)
            row = st.columns(4)
            row[0].markdown(ui.kpi("Assets", sm["nodes"], f"{sm['roles']['source']} source · {sm['roles']['output']} output", ui.BLUE), unsafe_allow_html=True)
            row[1].markdown(ui.kpi("Transformations", sm["edges"], f"{sm['observed_edges']} observed · {sm['declared_edges']} declared", ui.BLUE), unsafe_allow_html=True)
            row[2].markdown(ui.kpi("Layers", sm["layers"], "left to right along the data flow", ui.PLAIN), unsafe_allow_html=True)
            row[3].markdown(ui.kpi("Selected path", len(nb["nodes"]), "assets in the path of the selected node", ui.AI), unsafe_allow_html=True)
            ui.legend([("PASS", ui.PASS), ("WARN", ui.WARN), ("FAIL", ui.FAIL), ("no decision", ui.PLAIN)])
            if view["has_cycle"]:
                st.warning("The recorded lineage contains a cycle. It is shown as recorded, not corrected.")
            _REACT(view="lineage", nodes=view["nodes"], edges=view["edges"], selected=sel,
                     highlightNodes=nb["nodes"], highlightEdges=nb["edges"], height=470, key="lineage_graph", default=None)
            left, right = st.columns([2, 3])
            with left:
                if sel is None:
                    ui.empty_state("No node selected", "Click an asset in the graph to inspect it. Its upstream and downstream paths are highlighted.")
                else:
                    node = next(n for n in view["nodes"] if n["id"] == sel)
                    ev_op = node.get("operation_id")
                    ev_rec = run["evidence"].get(ev_op) if ev_op else None
                    rp = replay_evidence(ev_rec) if ev_rec is not None else None
                    integrity = "missing" if rp is None else ("verified" if rp["integrity_ok"] and rp["match"] else "invalid")
                    body = (f"<div>{ui.badge(node['role'], 'info')} {ui.badge(node['type'], 'neutral')}</div>"
                            f"<div class='muted' style='margin-top:10px'>Status {ui.esc(node['status'])} · source {ui.esc(node['source_kind'])} · "
                            f"evidence strength {ui.esc(node['evidence_strength'])}</div>"
                            f"<div style='margin-top:10px'>{ui.esc(node.get('description') or 'no description recorded')}</div>"
                            f"<div class='muted' style='margin-top:10px'>Produced by operation: {ui.esc(ev_op or 'n/a')} · "
                            f"decision {ui.decision_badge(decisions.get(ev_op)) if ev_op in decisions else 'n/a'} · evidence {ui.esc(integrity)}</div>")
                    st.markdown(ui.card(f"Asset: {sel}", body), unsafe_allow_html=True)
            with right:
                st.markdown("**Upstream (direct)**")
                st.write(", ".join(node["upstream"]) if sel and node["upstream"] else ("none" if sel else "select a node"))
                st.markdown("**Downstream (direct)**")
                st.write(", ".join(node["downstream"]) if sel and node["downstream"] else ("none" if sel else "select a node"))
                if sel:
                    st.caption(f"Whole path: {len(nb['upstream'])} upstream and {len(nb['downstream'])} downstream asset(s).")
            st.caption("This table is the source of truth. Declared edges come from the scenario definition; "
                       "observed edges were recorded at an instrumented boundary.")
            with st.expander("All recorded edges"):
                edges_df = pd.DataFrame([{"source": e["source"], "target": e["target"], "operation": e["operation"],
                                          "source kind": e["source_kind"], "status": e["status"],
                                          "evidence": e["evidence_strength"], "decision": e["decision"] or "n/a"}
                                         for e in view["edges"]])
                st.dataframe(edges_df, hide_index=True, width="stretch")
            png = run_dir / "graphs" / "lineage.png"
            if png.exists():
                with st.expander("Static image saved by the run"):
                    st.image(str(png))

# ============================================================================================
# 6 Evidence & Audit
# ============================================================================================
elif page == PAGES[5]:
    ui.hero("Evidence & Audit", "Proof for every decision. Each record is checked again when you open this page.")
    if run is None:
        ui.empty_state("No run selected", "Start a run in the Data Workbench to create evidence.")
    else:
        rows, counts = [], {"verified": 0, "declared": 0, "missing": 0, "invalid": 0}
        for r in run["results"]:
            ev = run["evidence"].get(r["operation_id"])
            rp = replay_evidence(ev) if ev is not None else None
            if rp is None:
                cls = "missing"
            elif not rp["integrity_ok"] or not rp["match"]:
                cls = "invalid"
            else:
                cls = "verified"
            counts[cls] += 1
            declared = bool(r.get("operation_purpose")) or bool(r.get("fields_used"))
            rows.append({"operation": r["operation_id"], "decision": r["decision"],
                         "evidence class": cls, "integrity": "OK" if rp and rp["integrity_ok"] else ("missing" if rp is None else "FAILED"),
                         "replay": "matches" if rp and rp["match"] else ("n/a" if rp is None else "differs"),
                         "declared purpose": r.get("operation_purpose") or "(not declared)",
                         "declared inputs": "yes (not verified)" if declared else "no",
                         "lineage": r.get("lineage_source", "n/a")})
        row = st.columns(4)
        row[0].markdown(ui.kpi("Verified evidence", counts["verified"], "integrity and replay match", ui.PASS), unsafe_allow_html=True)
        row[1].markdown(ui.kpi("Untrusted declarations", sum(1 for x in rows if x["declared inputs"].startswith("yes")),
                               "purpose or fields supplied by the user", ui.AI), unsafe_allow_html=True)
        row[2].markdown(ui.kpi("Missing evidence", counts["missing"], "no evidence file", ui.WARN), unsafe_allow_html=True)
        row[3].markdown(ui.kpi("Invalid evidence", counts["invalid"], "integrity or replay failed", ui.FAIL), unsafe_allow_html=True)
        st.caption("Hashes are unkeyed integrity checks. They detect changes after writing. They do not authenticate who "
                   "wrote the file or when.")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.subheader("Human review records")
        if run["review"]:
            st.dataframe(pd.DataFrame([{"operation": k, "status": v.get("status"), "action": v.get("action") or "none",
                                        "source": v.get("source"), "reviewer": v.get("reviewer_id"),
                                        "automated": v.get("automated_decision"), "final": v.get("final_decision"),
                                        "reviewed at": v.get("reviewed_at")} for k, v in run["review"].items()]),
                         hide_index=True, width="stretch")
            st.caption("Reviewer labels are configured labels, not authenticated identities. There is no login or roles.")
        else:
            st.caption("No review records for this run yet.")
        with st.expander("Run metadata"):
            s = run["summary"]
            st.json({"run_id": s["run_id"], "status": s["status"], "decision_mode": s.get("decision_mode"),
                     "gate": s["gate"], "evidence_mode": s["evidence_mode"], "software": s["software"],
                     "config_sha256": s["config_sha256"], "hybrid": s.get("hybrid"),
                     "input": {k: s["input"][k] for k in ("label", "format", "sha256", "row_count", "raw_rows_stored")}})
        st.subheader("Downloads")
        dl = st.columns(3)
        dl[0].download_button("Evidence JSON (all operations)", json.dumps(run["evidence"], indent=2, sort_keys=True),
                              file_name=f"{active}_evidence.json")
        dl[1].download_button("Observations JSONL", "\n".join(json.dumps(o, sort_keys=True) for o in run["observations"]) + "\n",
                              file_name=f"{active}_observations.jsonl")
        dl[2].download_button("Review Markdown", run_markdown(run), file_name=f"{active}_review.md")
        st.caption(f"Run folder: outputs/runs/{active}/ · observation integrity warnings: {len(run['observation_warnings'])}")
        st.subheader("Delete a run")
        st.caption("Deletion removes this run folder from the workspace. It does not claim secure erasure of the disk.")
        if history and st.button("Delete the selected run folder"):
            try:
                delete_run(OUT, active)
                st.session_state["pending_active"] = None
                st.rerun()
            except (ValueError, FileNotFoundError) as exc:
                st.error(f"Could not delete: {exc}")

# ============================================================================================
# 7 Evaluation Lab
# ============================================================================================
elif page == PAGES[6]:
    ui.hero("Evaluation Lab", "How well does the AI do on examples where the right answer is already known?")
    ai_eval, rule = _json(AI_EVAL), _json(RULE_EVAL)
    if not ai_eval:
        ui.empty_state("No AI evaluation results", "Run `python app.py ai-calibrate` and then `python app.py ai-evaluate` to produce them.")
        t_early = st.container()
    else:
        names = ["deterministic", "ai_only", "hybrid"]
        S = ai_eval["summaries"]
        th = ai_eval["thresholds"]
        t_plain, t_compare, t_errors, t_limits, t_trust, t_early = st.tabs(
            ["In plain words", "Compare", "Mistakes", "Thresholds", "Calibration and speed", "Earlier tests"])
        with t_plain:
            _REACT(view="quality", quality=ai_quality(ai_eval), key="quality_view", default=None, height=330)
            st.markdown("**How to read this.** Each square is one example purpose. The rules and the AI answered together, "
                        "exactly as they do in a run. A careful system should approve nothing wrong, even if it asks a person too often.")
            st.warning("The project's author wrote these examples. The AI's limits were set on a separate set of examples. "
                       "This is not independent validation and not a real-world accuracy claim.")
        with t_compare:
            st.subheader("Model comparison on the test split")
            table = pd.DataFrame([{"approach": n, "accuracy": S[n]["accuracy"]["estimate"],
                                   "ci_low": S[n]["accuracy"]["ci95_low"], "ci_high": S[n]["accuracy"]["ci95_high"],
                                   "macro_f1": S[n]["macro_f1"],
                                   "false_allow": f"{S[n]['false_allow']['k']}/{S[n]['false_allow']['n']}",
                                   "false_deny": f"{S[n]['false_deny']['k']}/{S[n]['false_deny']['n']}",
                                   "abstention": f"{S[n]['abstention']['k']}/{S[n]['abstention']['n']}",
                                   "review_burden": f"{S[n]['review_burden']['estimate']:.2f}"} for n in names])
            left, right = st.columns([3, 2])
            with left:
                st.altair_chart(C.model_comparison(table), width="stretch")
                st.caption("Bars: accuracy and macro F1. Whiskers: 95% Clopper-Pearson interval for accuracy, 60 phrases.")
            with right:
                st.dataframe(table.assign(accuracy=table["accuracy"].round(3), macro_f1=table["macro_f1"].round(3))
                             [["approach", "accuracy", "macro_f1", "false_allow", "false_deny", "abstention", "review_burden"]],
                             hide_index=True, width="stretch")
                st.caption("False allow: a non-compatible phrase predicted COMPATIBLE. False deny: a compatible phrase predicted otherwise. "
                           "Review burden: share of phrases routed to review (UNCLEAR).")

            st.subheader("Precision and recall by class")
            pr_rows = []
            for n in names:
                for cls, v in S[n]["per_class"].items():
                    pr_rows.append({"class": cls, "approach": n, "metric": "precision", "value": v["precision"]})
                    pr_rows.append({"class": cls, "approach": n, "metric": "recall", "value": v["recall"]})
            st.altair_chart(C.precision_recall(pd.DataFrame(pr_rows)), width="stretch")
        with t_errors:
            st.subheader("Confusion matrices (test split)")
            cm = st.columns(3)
            for col, n in zip(cm, names):
                with col:
                    conf = S[n]["confusion_matrix"]
                    st.altair_chart(C.confusion_heatmap(conf["counts"], conf["classes"], title=n), width="stretch")
            st.subheader("Results by paraphrase family")
            fam = pd.DataFrame([{"family": g, "n": v["n"], "deterministic": v["deterministic"], "ai_only": v["ai_only"],
                                 "hybrid": v["hybrid"]} for g, v in ai_eval["per_group"].items()])
            st.altair_chart(C.family_bars(fam), width="stretch")
            st.caption("Each family is a set of paraphrases of one underlying use, grouped by the author. Accuracy within the family.")
            if ai_eval["changed_by_ai"]:
                st.subheader("Decisions the AI changed")
                st.dataframe(pd.DataFrame(ai_eval["changed_by_ai"]), hide_index=True, width="stretch")
        with t_limits:
            st.subheader("False allow versus false deny (threshold pairs, information only)")
            sens = pd.DataFrame(ai_eval["threshold_sensitivity_test"])
            st.altair_chart(C.tradeoff_scatter(sens.rename(columns={"ai_only_false_allow": "false_allow",
                                                                    "ai_only_false_deny": "false_deny",
                                                                    "ai_only_macro_f1": "macro_f1"})), width="stretch")
            st.caption("Each point is one (t_low, t_high) pair evaluated on the test split. The chosen pair was fitted on the "
                       "calibration split, and this plot is not used to choose it.")
            t_lows = sorted(sens["t_low"].unique())
            t_low = st.select_slider("Reject threshold t_low", options=t_lows, value=min(t_lows, key=lambda x: abs(x - th["t_low"])))
            view = sens[sens["t_low"] == t_low].sort_values("t_high")
            c1, c2 = st.columns(2)
            with c1:
                st.altair_chart(C.threshold_curve(view.rename(columns={"ai_only_macro_f1": "macro_f1"}), "macro_f1", "macro F1"), width="stretch")
            with c2:
                st.altair_chart(C.threshold_curve(view.rename(columns={"ai_only_false_allow": "false_allow"}), "false_allow", "false allow rate"),
                                width="stretch")
        with t_trust:
            st.subheader("Calibration on the test split")
            cq = ai_eval["calibration_quality_test"]
            c1, c2 = st.columns([2, 1])
            with c1:
                st.altair_chart(C.reliability(pd.DataFrame(cq["reliability_bins"])), width="stretch")
            with c2:
                st.markdown(ui.kpi("Brier score", f"{cq['brier']:.4f}", "lower is better; descriptive", ui.AI), unsafe_allow_html=True)
                st.write("")
                st.markdown(ui.kpi("Expected calibration error", f"{cq['ece']:.4f}", "5 bins; descriptive", ui.AI), unsafe_allow_html=True)

            st.subheader("Runtime and memory (measured on this machine)")
            rt = ai_eval["runtime"]
            row = st.columns(3)
            row[0].markdown(ui.kpi("AI scoring, test split", f"{rt['ai_scoring_seconds_test_set']} s",
                                   f"{rt['ai_seconds_per_phrase']} s per phrase · cold cache", ui.BLUE), unsafe_allow_html=True)
            row[1].markdown(ui.kpi("Peak process memory", f"{rt['peak_rss_mb_process']} MB", "one process, includes the embedding model", ui.BLUE),
                            unsafe_allow_html=True)
            row[2].markdown(ui.kpi("Phrases scored", ai_eval["split"]["test_rows"], "test split", ui.PLAIN), unsafe_allow_html=True)
            exp_id = f"{ai_eval['split']['calibration_sha256'][:10]}-{ai_eval['split']['test_sha256'][:8]}"
            written = datetime.fromtimestamp(AI_EVAL.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            meta = (f"<div class='muted'>Bundle <b>{ui.esc(ai_eval['bundle'])}</b> · model {ui.esc(ai_eval['model'])} · "
                    f"model version {ui.esc(ai_eval['model_version'])}</div>"
                    f"<div style='margin-top:8px'>Scenarios: <b>{ai_eval['split']['test_rows']}</b> test phrases, "
                    f"<b>{ai_eval['split']['calibration_rows']}</b> calibration phrases · unit: {ui.esc(ai_eval['scope']['unit'])}</div>"
                    f"<div style='margin-top:8px'>Thresholds: reject ≤ <b>{th['t_low']:.2f}</b> · accept ≥ <b>{th['t_high']:.2f}</b></div>"
                    f"<div class='muted' style='margin-top:8px'>Experiment ID {ui.esc(exp_id)} · metrics file written {written} · "
                    f"independent validation: {'yes' if ai_eval['scope']['independent_validation'] else 'no'}</div>")
            st.markdown(ui.card("Experiment", meta), unsafe_allow_html=True)
    with t_early:
        if ai_eval:
            st.subheader("Post-hoc variant (not the frozen configuration)")
            for k, v in ai_eval.get("post_hoc_not_frozen", {}).items():
                st.write(f"{k}: accuracy {v['accuracy']['estimate']:.3f}, macro F1 {v['macro_f1']:.3f}. "
                         "Added after the frozen configuration was evaluated. Not used to choose anything.")
        if rule:
            st.subheader("Earlier rule-level evaluation (synthetic cases, same author)")
            fin = rule["metrics"]["final_heldout"]
            rows = []
            for name in ["B1_immediate_rule", "B2_lineage_only", "B3_nearest_nonprop", "P4_propagated"]:
                m = fin[name]
                acc = m["decision_accuracy"]
                rows.append({"approach": name, "decision accuracy": f"{acc['estimate']:.3f} [{acc['ci95_low']:.3f}, {acc['ci95_high']:.3f}]",
                             "false-allow": f"{m['false_allow']['k']}/{m['false_allow']['n']}",
                             "FAIL recall": f"{m['fail_recall']['estimate']:.3f}"})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("Historical result from an earlier release. Kept unchanged.")

# ============================================================================================
# 8 Settings & Model
# ============================================================================================
elif page == PAGES[7]:
    ui.hero("Settings & Model", "The AI model, its limits, and what this release cannot do.")
    try:
        params = load_params(THRESHOLDS_PATH)
        thresholds = _json(THRESHOLDS_PATH, {}) or {}
        emb = thresholds.get("embedder") or {}
        files = emb.get("files") or {}
        c1, c2 = st.columns(2)
        with c1:
            body = (f"<div>{ui.ai_badge(params.model_name)} {ui.badge('model ' + MODEL_VERSION, 'neutral')}</div>"
                    f"<div class='muted' style='margin-top:8px'>Package {ui.esc(emb.get('package'))} {ui.esc(emb.get('package_version'))}</div>"
                    f"<div class='muted'>Weights SHA-256 {ui.esc(((files.get('weights') or {}).get('sha256') or 'n/a')[:16])}…</div>"
                    f"<div class='muted'>Fusion {ui.esc(FUSION_VERSION)} · bundle calibration: {ui.esc(thresholds.get('bundle', 'not named'))}</div>")
            st.markdown(ui.card("Active AI model", body), unsafe_allow_html=True)
        with c2:
            body = (f"<div>Reject at or below <b>{params.t_low:.2f}</b></div><div>Accept at or above <b>{params.t_high:.2f}</b></div>"
                    f"<div class='muted' style='margin-top:8px'>Platt slope {params.platt_a:.6f} · intercept {params.platt_b:.6f}</div>"
                    f"<div class='muted'>Calibration file SHA-256 {ui.esc((params.calibration_sha256 or 'n/a')[:16])}…</div>"
                    f"<div class='muted'>Target met on calibration split: {ui.esc((thresholds.get('selection') or {}).get('constraint_met'))}</div>")
            st.markdown(ui.card("Thresholds and calibration", body), unsafe_allow_html=True)
    except ThresholdConfigError as exc:
        st.error(f"The AI model is not configured: {exc}")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Fusion options (defaults)")
        st.dataframe(pd.DataFrame([{"option": k, "value": str(v)} for k, v in DEFAULT_OPTIONS.items()]),
                     hide_index=True, width="stretch")
        st.subheader("Bundle policy settings")
        st.write(f"Field violation decision: {policy['field_violation_decision']} · restricted fields: "
                 f"{len(policy['restricted_fields'])} · forbidden keywords: {len(policy['forbidden_keywords'])}")
    with c2:
        st.subheader("Runtime environment")
        st.json({"python": sys.version.split()[0], "platform": platform.platform(), "streamlit": st.__version__,
                 "pandas": pd.__version__, "numpy": np.__version__})
        st.subheader("Review identity")
        st.write(f"Reviewer label in use: `{_reviewer_label()}`")
        st.caption(f"Set with the {REVIEWER_ENV} environment variable. Default: {UNCONFIGURED}. "
                   "This is a label, not an authenticated identity.")
    st.subheader("Limitations")
    st.markdown("""
- Research prototype. Not a legal compliance tool and not validated for real-world use.
- The AI thresholds were chosen on an author-written calibration split. The test split is also author-written.
- The AI model scores purpose wording and column names only. It does not read row values or lineage.
- Lineage-based rules are not evaluated by the phrase-level AI evaluation.
- The reviewer label is not authentication, and there are no roles or access control.
""")
    st.subheader("Not yet in this release")
    st.caption("Saving policy changes from the UI, a dedicated human-review queue, light theme, and AI context beyond purpose "
               "wording. These are listed in docs/REMEDIATION_LEDGER.md.")

# ---- pipeline strip -----------------------------------------------------------------------
def _pipeline_state(prep, run_, run_dir_):
    steps = []
    ops = st.session_state.get("operations", default_ops)
    if prep is None and run_ is not None:
        inp = run_["summary"]["input"]
        steps.append({"id": "input", "label": "Input", "page": PAGE_OF_STEP["input"], "status": "done",
                      "detail": f"{inp['row_count']:,} rows (saved)"})
        checks_status, check_detail, blocked = "done", "checked before the run", False
    elif prep is None:
        steps.append({"id": "input", "label": "Input", "page": PAGE_OF_STEP["input"], "status": "todo", "detail": "load a dataset"})
        checks_status, check_detail, blocked = "todo", "after input", True
    else:
        steps.append({"id": "input", "label": "Input", "page": PAGE_OF_STEP["input"], "status": "done",
                      "detail": f"{prep['meta']['row_count']:,} rows"})
        checks = preflight(prep, manifest, policy, ops)
        blocked = preflight_blocked(checks)
        statuses = [c.get("status") for c in checks]
        if blocked:
            checks_status, check_detail = "fail", f"{statuses.count('FAIL')} blocking"
        elif "WARN" in statuses:
            checks_status, check_detail = "warn", f"{statuses.count('WARN')} warning(s), not blocking"
        else:
            checks_status, check_detail = "done", "all checks pass"
    steps.append({"id": "check", "label": "Check", "page": PAGE_OF_STEP["check"], "status": checks_status, "detail": check_detail})
    if run_ is not None:
        run_status, run_detail = "done", "play the story"
    elif prep is not None and not blocked:
        run_status, run_detail = "ready", "start a run"
    else:
        run_status, run_detail = "todo", "after checks"
    steps.append({"id": "run", "label": "Run", "page": LIVE if run_ is not None else PAGE_OF_STEP["run"], "status": run_status, "detail": run_detail})
    if run_ is not None and run_.get("results"):
        decisions = [r["decision"] for r in run_["results"]]
        counts = {d: decisions.count(d) for d in DECISIONS}
        status = "fail" if counts["FAIL"] else "warn" if counts["WARN"] else "done"
        detail = f"{counts['FAIL']} fail · {counts['WARN']} warn · {counts['PASS']} pass"
    else:
        status, detail = "todo", "after the run"
    steps.append({"id": "decide", "label": "Decide", "page": PAGE_OF_STEP["decide"], "status": status, "detail": detail})
    steps.append({"id": "lineage", "label": "Lineage", "page": PAGE_OF_STEP["lineage"],
                  "status": "done" if run_dir_ is not None and (run_dir_ / "graphs" / "lineage.json").exists() else "todo",
                  "detail": "where data went" if run_dir_ is not None else "after the run"})
    if run_ is not None:
        reviewed = sum(1 for v in run_.get("review", {}).values() if v.get("status") != "pending")
        ev_status, ev_detail = "done", f"{reviewed} of {len(run_['results'])} reviewed"
    else:
        ev_status, ev_detail = "todo", "after the run"
    steps.append({"id": "evidence", "label": "Evidence", "page": PAGE_OF_STEP["evidence"], "status": ev_status, "detail": ev_detail})
    if run_ is not None:
        nxt = "review the decisions in the AI Decision Center, then record your review in Evidence & Audit."
    elif prep is None:
        nxt = "load a dataset in the Data Workbench."
    elif blocked:
        nxt = "fix the blocking check in the Data Workbench."
    else:
        nxt = "start a run in the Data Workbench."
    return steps, nxt


if pipe_slot is not None:  # only the pages where a run is prepared show the progress strip
    _steps, _next = _pipeline_state(st.session_state.get("prep"), run, run_dir)
    with pipe_slot:
        _REACT(steps=_steps, next=_next, key="pipeline", default=None, height=150)
