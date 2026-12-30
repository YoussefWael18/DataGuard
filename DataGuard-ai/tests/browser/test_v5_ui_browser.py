"""Real-browser tests for the redesigned pages: interactive lineage, masked dataset preview, active-run selector.
Same fixtures and skip rules as the other browser tests (skipped with a reason when Chrome or Playwright is missing)."""
import pytest

from . import test_dashboard_browser as _base
from .test_dashboard_browser import go_to, start_run

dash = _base.dash
page = _base.page

pytestmark = pytest.mark.browser


def _lineage_frame(pg, timeout_ms=30000):
    """The React lineage graph runs in its own iframe. Find the frame that contains the graph."""
    waited = 0
    while waited < timeout_ms:
        for f in pg.frames:
            try:
                if f.locator("svg[aria-label='Data lineage graph']").count():
                    return f
            except Exception:
                pass
        pg.wait_for_timeout(500)
        waited += 500
    raise AssertionError("the lineage graph did not render")


def test_clicking_a_lineage_node_selects_it_and_shows_its_path(page, dash):
    start_run(page, "browser-click-0001")
    page.wait_for_selector("text=browser-click-0001", timeout=90000)
    go_to(page, "Lineage Explorer")
    frame = _lineage_frame(page)
    frame.locator("g.lnode").filter(has_text="advertising_model").first.click()
    page.wait_for_selector("text=Asset: advertising_model", timeout=30000)
    body = page.inner_text("body")
    assert "Upstream (direct)" in body and "Downstream (direct)" in body
    assert "assets in the path of the selected node" in body


def test_preview_masks_restricted_and_sensitive_columns_until_revealed(page, dash):
    go_to(page, "Data Workbench")
    page.get_by_text("Preview", exact=True).first.wait_for(state="visible", timeout=60000)
    body = page.inner_text("body")
    # The preview table is drawn on a canvas, so its cell text is not in the page. The masking rule itself is
    # tested in tests/test_dashboard_data.py. Here we check the caption and the reveal control.
    assert "Restricted and sensitive columns are masked unless you reveal them" in body
    assert "Reveal restricted and sensitive columns" in body
    page.get_by_text("Reveal restricted and sensitive columns", exact=False).click()
    page.wait_for_selector("text=Restricted and sensitive values are visible", timeout=30000)


def test_active_run_selector_follows_the_newest_run(page, dash):
    start_run(page, "browser-sel-0001")
    page.wait_for_selector("text=browser-sel-0001", timeout=90000)
    go_to(page, "AI Decision Center")
    page.wait_for_selector("text=Run browser-sel-0001", timeout=60000)
    assert "browser-sel-0001" in page.inner_text("body")
