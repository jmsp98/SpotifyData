"""Synthetic browser journey for the shared-period skip view."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def skip_history(monkeypatch):
    """Set different durations for the old and recent synthetic records."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_skips(pipeline):
        for path in pipeline._data_dir.glob("*.json"):
            records = json.loads(path.read_text(encoding="utf-8"))
            for record in records:
                if record["master_metadata_track_name"] != "Excluded":
                    record["ms_played"] = (
                        29999 if record["ts"].startswith("2024") else 30000
                    )
            path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_skips)


@pytest.mark.usefixtures("skip_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_skips_first_visit_and_shared_period(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Genres", exact=True).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation.get_by_role("button", name="Skips", exact=True).click()
    results = page.locator("#skips-results")
    expect(results).to_contain_text("1 of 1 known-duration records")
    expect(results).to_contain_text("100.0%")
    expect(results).to_contain_text("not a judgement of dislike")
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(results).to_contain_text("1 of 52 known-duration records")
    expect(results).to_contain_text("1.9%")
