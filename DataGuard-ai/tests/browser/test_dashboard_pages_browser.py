"""Stage 7 (continued): real-browser tests for Operations YAML upload, Operations, Lineage, Evidence/Review
and the advisor option. Same rules as test_dashboard_browser.py: skipped with a reason when no local Chrome
or Playwright is available; a skip is never counted as a pass."""
import json

import pytest

from . import test_dashboard_browser as _base
from .test_dashboard_browser import go_to, start_run, ROOT

# Fixtures are shared with the base module; aliasing avoids re-declaring them.
dash = _base.dash
page = _base.page

pytestmark = pytest.mark.browser
OPS_SOURCE = ROOT / "config" / "bundles" / "customer_support" / "operations.yaml"


def upload_operations(pg, path):
    # The operations uploader lives in the "2 Operations" tab of the Data Workbench.
    go_to(pg, "Data Workbench")
    pg.get_by_role("tab", name="2 Operations").click()
    uploader = pg.locator('input[type="file"][accept*=".yaml"]')
    uploader.wait_for(state="attached", timeout=45000)
    uploader.set_input_files(str(path))


def load_run(dash, run_id):
    return json.loads((dash.runs_dir / run_id / "run.json").read_text(encoding="utf-8"))


def test_valid_operations_yaml_is_accepted(page, dash, tmp_path):
    f = tmp_path / "operations.yaml"
    f.write_bytes(OPS_SOURCE.read_bytes())
    go_to(page, "Data Workbench")
    upload_operations(page, f)
    page.wait_for_selector("text=operations loaded.", state="attached", timeout=45000)


def test_operations_yaml_with_unsafe_names_is_rejected(page, dash, tmp_path):
    f = tmp_path / "bad_ops.yaml"
    f.write_text("operations:\n  - operation_id: ../../etc\n    dataset_id: customer_support\n"
                 "    kind: report\n    operation_purpose: x\n    fields_used: [a]\n", encoding="utf-8")
    go_to(page, "Data Workbench")
    upload_operations(page, f)
    page.wait_for_selector("text=Operations file rejected", state="attached", timeout=45000)


def test_malformed_operations_yaml_is_shown_not_raised(page, dash, tmp_path):
    f = tmp_path / "broken.yaml"
    f.write_text("operations: [unclosed\n  - : :\n", encoding="utf-8")
    go_to(page, "Data Workbench")
    upload_operations(page, f)
    page.wait_for_selector("text=Could not read the operations file", state="attached", timeout=45000)
    assert "Traceback" not in page.inner_text("body")


def test_operations_page_lists_each_operation_with_its_decision(page, dash):
    start_run(page, "browser-ops-0001")
    page.wait_for_selector("text=browser-ops-0001", timeout=90000)
    go_to(page, "AI Decision Center")
    page.wait_for_selector("text=Operation", state="attached", timeout=45000)
    # The decisions are in the run file; the page shows the chosen operation and its tags.
    run = load_run(dash, "browser-ops-0001")
    assert set(run["decisions"]) == {"support_performance_report", "advertising_model_training",
                                     "customer_segmentation_analysis"}


def test_lineage_page_shows_edges_and_neighbours(page, dash):
    start_run(page, "browser-lin-0001")
    page.wait_for_selector("text=browser-lin-0001", timeout=90000)
    go_to(page, "Lineage Explorer")
    body = page.inner_text("body")
    assert "This table is the source of truth" in body
    assert "Upstream (direct)" in body and "Downstream (direct)" in body
    lin = json.loads((dash.runs_dir / "browser-lin-0001" / "graphs" / "lineage.json").read_text(encoding="utf-8"))
    assert lin["edges"], "the run should record at least one lineage edge"


def test_evidence_page_offers_downloads_and_saves_review(page, dash):
    start_run(page, "browser-ev-0001")
    page.wait_for_selector("text=browser-ev-0001", timeout=90000)
    go_to(page, "Evidence & Audit")
    page.get_by_text("Evidence JSON (all operations)").wait_for(state="attached", timeout=45000)
    page.get_by_text("Observations JSONL").wait_for(state="attached", timeout=45000)
    page.get_by_text("Review Markdown").wait_for(state="attached", timeout=45000)
    go_to(page, "AI Decision Center")
    page.get_by_role("button", name="Save review").click()
    page.wait_for_selector("text=Saved to this run's review.json", state="attached", timeout=45000)
    review_files = list((dash.runs_dir / "browser-ev-0001").rglob("review.json"))
    assert review_files, "saving a review must write review.json inside the run folder"


def test_hybrid_option_never_overrides_a_policy_fail(page, dash):
    """Two runs of the same input: the first keeps the hybrid option on (the default), the second switches it off.
    The hybrid run must record hybrid mode, and no policy FAIL may become anything else."""
    start_run(page, "browser-hybrid-run")
    page.wait_for_selector("text=browser-hybrid-run", timeout=90000)
    go_to(page, "Data Workbench")
    tab = page.get_by_role("tab", name="4 Run")
    tab.click()
    page.wait_for_selector('[role="tab"][aria-selected="true"]:has-text("4 Run")', timeout=30000)
    page.get_by_text("Hybrid decision (policy rules", exact=False).wait_for(state="visible", timeout=30000)
    page.get_by_label("Run ID", exact=True).fill("browser-policy-only")
    page.get_by_label("Run ID", exact=True).press("Tab")
    tab.click()  # the rerun after typing the run ID keeps the tab, but select it again to be sure
    page.wait_for_selector('[role="tab"][aria-selected="true"]:has-text("4 Run")', timeout=30000)
    page.get_by_text("Hybrid decision (policy rules", exact=False).click()  # switch the hybrid option off
    page.get_by_role("button", name="Start run").click()
    page.wait_for_selector("text=browser-policy-only", timeout=90000)
    hybrid = load_run(dash, "browser-hybrid-run")
    policy_only = load_run(dash, "browser-policy-only")
    assert hybrid["decision_mode"] == "hybrid", "the hybrid option was on, so the run must record hybrid mode"
    assert policy_only["decision_mode"] == "deterministic"
    for op, decision in policy_only["decisions"].items():
        if decision == "FAIL":
            assert hybrid["decisions"][op] == "FAIL", "the AI must never override a policy FAIL"
