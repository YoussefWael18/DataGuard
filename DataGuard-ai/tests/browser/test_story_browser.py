"""Real-browser tests for the Guided Story: a finished run opens there, the story waits at every stop, and it shows
the run's own decisions. Same fixtures and skip rules as the other browser tests."""
import json

import pytest

from . import test_dashboard_browser as _base
from .test_dashboard_browser import start_run

dash = _base.dash
page = _base.page

pytestmark = pytest.mark.browser


def _story(pg, timeout_ms=45000):
    for _ in range(timeout_ms // 500):
        for f in pg.frames:
            try:
                if f != pg.main_frame and f.locator(".story").count():
                    return f
            except Exception:  # a frame of the previous page can detach while it is being checked
                pass
        pg.wait_for_timeout(500)
    raise AssertionError("the story did not appear")


def _open_stop(f, name):
    f.get_by_role("button", name=name, exact=True).click()
    f.locator("section:not([inert])").wait_for(timeout=10000)  # present again once the data has arrived


def test_a_finished_run_opens_the_story_and_shows_its_own_results(page, dash):
    start_run(page, "browser-story-0001")
    page.wait_for_selector("text=browser-story-0001", timeout=90000)
    f = _story(page)
    folder = dash.runs_dir / "browser-story-0001"
    lineage = json.loads((folder / "graphs" / "lineage.json").read_text(encoding="utf-8"))
    decisions = json.loads((folder / "run.json").read_text(encoding="utf-8"))["decisions"]
    _open_stop(f, "Data map")
    f.locator(f"svg[aria-label='Data map: {len(lineage['nodes'])} of {len(lineage['nodes'])} boxes drawn']").wait_for(timeout=20000)
    f.locator("section:not([inert]) g.lnode").first.click()
    assert "Click any box" not in f.locator("section:not([inert])").inner_text(), "a clicked box is explained"
    _open_stop(f, "Decision")
    text = f.locator("section:not([inert])").inner_text()
    words = {"PASS": "Allowed", "WARN": "Needs a person", "FAIL": "Not allowed"}
    assert all(words[d] in text for d in decisions.values())
    _open_stop(f, "Evidence")
    f.get_by_role("button", name="Review the decisions").click()
    page.wait_for_selector("text=Run browser-story-0001", timeout=45000)


def test_the_story_waits_until_the_viewer_continues(page, dash):
    start_run(page, "browser-story-0002")
    page.wait_for_selector("text=browser-story-0002", timeout=90000)
    f = _story(page)
    page.wait_for_timeout(6000)
    assert "Stop 1 of" in f.locator(".stop-count").inner_text(), "the story must not move on by itself"
    f.get_by_role("button", name="Continue to Cleaning").click()
    f.get_by_text("Stop 2 of", exact=False).wait_for(timeout=5000)
    for part in ("What it is", "What happened here", "Why it matters"):
        assert f.get_by_text(part, exact=True).count() == 1
    f.get_by_role("button", name="Play by itself").click()
    f.get_by_text("Stop 3 of", exact=False).wait_for(timeout=25000)
    f.get_by_role("button", name="Stop here").click()
