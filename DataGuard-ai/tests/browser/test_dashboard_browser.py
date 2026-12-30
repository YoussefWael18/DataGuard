"""Stage 7: real-browser tests of the DataGuard dashboard (Google Chrome through Playwright).

These run only when Playwright and a local Chrome/Chromium are available. Otherwise every test in this
file is SKIPPED with the reason shown, and skipped tests are never counted as passed.
Each test runs against a fresh throwaway copy of the project; the repository's outputs/ is never written.
"""
import json
from pathlib import Path

import pytest

from .harness import Dashboard, chrome_path

pw = pytest.importorskip("playwright.sync_api", reason="playwright is not installed (requirements-browser)")
pytestmark = pytest.mark.browser
if chrome_path() is None:
    pytest.skip("no local Chrome or Chromium found; browser tests not executed", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def dash():
    with Dashboard() as d:
        yield d


@pytest.fixture()
def page(dash):
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path(), args=["--no-sandbox"])
        pg = browser.new_page(viewport={"width": 1400, "height": 1000})
        pg.set_default_timeout(45000)
        pg.goto(dash.url)
        pg.wait_for_selector("text=Policy bundle")
        yield pg
        browser.close()


def go_to(pg, label):
    pg.get_by_text(label, exact=True).first.click()
    pg.wait_for_timeout(800)


def run_names(dash):
    return sorted(p.name for p in dash.runs_dir.iterdir()) if dash.runs_dir.exists() else []


def upload_dataset(pg, path):
    """Select the upload source, wait for the dataset uploader (identified by its .csv accept list), then
    set the file. Setting the file before the uploader renders silently does nothing."""
    pg.get_by_text("Upload CSV, Parquet or JSON").click()
    uploader = pg.locator('input[type="file"][accept*=".csv"]')
    uploader.wait_for(state="attached", timeout=45000)
    uploader.set_input_files(str(path))


def start_run(pg, run_id, keep=False):
    go_to(pg, "Data Workbench")
    pg.get_by_role("tab", name="4 Run").click()
    # Streamlit draws a tab's contents only while it is selected, and returns to "1 Dataset" after each run.
    # So wait for this tab's own controls before filling them in.
    rid = pg.get_by_label("Run ID", exact=True)
    rid.wait_for(state="visible", timeout=30000)
    rid.fill(run_id)
    rid.press("Tab")
    if keep:
        pg.get_by_text("Keep rows for this run", exact=False).click()
    start = pg.get_by_role("button", name="Start run")
    start.wait_for(state="visible", timeout=30000)
    pg.wait_for_timeout(500)
    start.click()


def test_start_page_states_privacy_controls(page):
    body = page.inner_text("body")
    assert "This dashboard makes no network requests and uploads nothing" in body
    assert "Research prototype. Not a legal compliance tool." in body


def test_demo_run_completes_and_stores_no_rows_by_default(page, dash):
    start_run(page, "browser-demo-0001")
    page.wait_for_selector("text=browser-demo-0001", timeout=90000)
    run_dir = dash.runs_dir / "browser-demo-0001"
    assert run_dir.is_dir()
    assert not (run_dir / "input").exists(), "rows must not be stored unless 'Keep rows' is ticked"
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert run["input"]["raw_rows_stored"] is False


def test_keep_rows_stores_the_input_copy_only_when_ticked(page, dash):
    start_run(page, "browser-keep-0001", keep=True)
    page.wait_for_selector("text=browser-keep-0001", timeout=90000)
    assert (dash.runs_dir / "browser-keep-0001" / "input" / "input.csv").exists()


@pytest.mark.parametrize("bad", ["../escape", "a/b", "x" * 80])
def test_invalid_run_id_is_refused_and_nothing_is_created(page, dash, bad):
    before = set(run_names(dash))
    go_to(page, "Data Workbench")
    page.get_by_role("tab", name="4 Run").click()
    page.get_by_label("Run ID", exact=True).fill(bad)
    page.get_by_label("Run ID", exact=True).press("Tab")
    page.get_by_role("button", name="Start run").click()
    page.wait_for_selector("text=Invalid run ID", timeout=45000)
    assert set(run_names(dash)) == before
    assert not (dash.project / "escape").exists()


def test_unsupported_type_is_refused_by_the_uploader(page, dash, tmp_path):
    """The browser-side file-type filter (Streamlit) rejects an .xlsx before the app sees it."""
    go_to(page, "Data Workbench")
    f = tmp_path / "notes.xlsx"
    f.write_bytes(b"PK\x03\x04 not a workbook")
    upload_dataset(page, f)
    page.wait_for_selector("text=files are not allowed", state="attached", timeout=45000)
    assert "Format xlsx" not in page.inner_text("body")  # the refused file was never loaded as a dataset


def test_mislabelled_file_is_refused_by_the_app_validator(page, dash, tmp_path):
    """A file that passes the browser filter (named .json) but is not JSON must be refused by the app's
    own validator, with a clear message and no run."""
    go_to(page, "Data Workbench")
    f = tmp_path / "fake.json"
    f.write_bytes(b"\x00\x01 this is not json")
    upload_dataset(page, f)
    page.wait_for_selector("text=Input rejected: Malformed JSON", state="attached", timeout=45000)


def test_json_upload_is_accepted_and_runs(page, dash, tmp_path):
    import pandas as pd
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(100)
    f = tmp_path / "upload.json"
    f.write_text(df.to_json(orient="records"), encoding="utf-8")
    go_to(page, "Data Workbench")
    upload_dataset(page, f)
    page.wait_for_selector("text=upload.json", state="attached", timeout=45000)
    # Wait until the app has processed the upload (its summary line names the format) before running.
    page.wait_for_selector("text=Format json", state="attached", timeout=45000)
    start_run(page, "browser-json-0001")
    page.wait_for_selector("text=browser-json-0001", timeout=90000)
    run = json.loads((dash.runs_dir / "browser-json-0001" / "run.json").read_text(encoding="utf-8"))
    assert run["input"]["format"] == "json"


def test_oversized_upload_is_rejected_by_the_server(page, dash, tmp_path):
    f = tmp_path / "big.csv"
    with open(f, "wb") as fh:
        fh.write(b"a,b\n")
        fh.truncate(51 * 1024 * 1024)  # sparse file, larger than the 50 MB limit
    go_to(page, "Data Workbench")
    upload_dataset(page, f)
    # Streamlit enforces maxUploadSize (config.toml) before the app runs; the message names the limit.
    page.wait_for_selector("text=File must be 50.0MB or smaller", state="attached", timeout=45000)
    # The name appears once, in the uploader's own chip; it is not shown as a loaded dataset.
    assert page.inner_text("body").count("big.csv") <= 1


def test_run_can_be_deleted_and_nothing_else_is_removed(page, dash):
    start_run(page, "browser-del-0001")
    page.wait_for_selector("text=browser-del-0001", timeout=90000)
    start_run(page, "browser-del-0002")
    page.wait_for_selector("text=browser-del-0002", timeout=90000)
    go_to(page, "Evidence & Audit")
    page.wait_for_selector("button:has-text('Delete the selected run folder')", state="attached", timeout=45000)
    before = set(run_names(dash))
    btn = page.get_by_role("button", name="Delete the selected run folder")
    btn.scroll_into_view_if_needed()
    page.wait_for_timeout(1500)  # let the page finish rendering so the button is stable
    btn.click()
    page.wait_for_timeout(2000)
    after = set(run_names(dash))
    removed = before - after
    assert len(removed) == 1, f"exactly one run should be removed, removed {sorted(removed)}"
    assert after == before - removed  # every other run folder is untouched
