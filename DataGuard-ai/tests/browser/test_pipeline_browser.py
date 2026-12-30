"""Real-browser tests for the React pipeline strip and the page layout.

The strip is a Streamlit component: its buttons live in an iframe, so these tests look inside that frame.
Skipped with a reason when no local Chrome or Playwright is available (same rules as the other browser tests)."""
import re

import pytest

from . import test_dashboard_browser as _base
from .test_dashboard_browser import go_to, start_run

dash = _base.dash
page = _base.page
pytestmark = pytest.mark.browser

STEPS = ["Input", "Check", "Run", "Decide", "Lineage", "Evidence"]


def _strip(pg, timeout=45):
    """The strip is an iframe that appears after the first render; wait for it, then return its frame."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        for frame in pg.frames:
            if frame != pg.main_frame and "dataguard_pipeline" in frame.url:
                if frame.locator("section.pipeline").count():
                    return frame
        pg.wait_for_timeout(500)
    raise AssertionError("the pipeline component did not appear")


def _sidebar_page(pg):
    return pg.locator('[data-testid="stSidebar"] input[type="radio"]:checked').first.evaluate(
        "e => e.parentElement.parentElement.innerText")


def test_pipeline_shows_the_six_main_steps_and_a_next_line(page, dash):
    page.wait_for_selector("text=Policy bundle", timeout=60000)
    frame = _strip(page)
    frame.locator("section.pipeline").wait_for(timeout=45000)
    for number, label in enumerate(STEPS, start=1):
        assert frame.get_by_role("button", name=re.compile(rf"^{number}\. {label}")).count() == 1
    assert "Next:" in frame.locator(".next").inner_text()


def test_clicking_a_pipeline_step_opens_that_page(page, dash):
    page.wait_for_selector("text=Policy bundle", timeout=60000)
    _strip(page).get_by_role("button", name=re.compile(r"^5\. Lineage")).click()
    page.wait_for_timeout(2500)
    assert "Lineage Explorer" in _sidebar_page(page)


def test_layout_uses_the_dark_theme_and_the_product_name(page, dash):
    page.wait_for_selector("text=Policy bundle", timeout=60000)
    bg = page.evaluate("getComputedStyle(document.querySelector('.stApp')).backgroundColor")
    assert bg == "rgb(5, 7, 9)", "the void black background comes from .streamlit/config.toml"
    assert "DataGuard AI" in page.inner_text("body")
    assert "AI-Powered Purpose-Aware Data Governance Engine" in page.inner_text("body")


def test_after_a_run_the_decide_step_reports_the_counts(page, dash):
    start_run(page, "browser-pipe-0001")
    page.wait_for_selector("text=browser-pipe-0001", timeout=90000)
    go_to(page, "Overview")
    frame = _strip(page)
    decide = frame.get_by_role("button", name=re.compile(r"^4\. Decide"))
    assert re.search(r"\d+ fail · \d+ warn · \d+ pass", decide.inner_text())
    lineage = frame.get_by_role("button", name=re.compile(r"^5\. Lineage"))
    assert "Done" in lineage.inner_text()
