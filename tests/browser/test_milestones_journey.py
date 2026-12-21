"""Offline synthetic milestone journeys through the shared period control."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def milestone_history(monkeypatch):
    """Cross the 100-play and one-hour thresholds in 2024."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_milestones(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        recent = next(
            record for record in records if record["ts"].startswith("2024-07")
        )
        records.extend([recent.copy() for _ in range(48)])
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_milestones)


@pytest.mark.usefixtures("milestone_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_milestones_follow_period_without_resetting(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Genres", exact=True).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation.get_by_role("button", name="Overview", exact=True).click()
    milestones = page.locator("#overview-milestones")
    expect(milestones).to_contain_text("100 plays - 01 July 2024 UTC")
    expect(milestones).to_contain_text("1 hour listening time - 01 July 2024 UTC")
    expect(milestones).not_to_contain_text("10 plays -")
    expect(milestones).to_contain_text("do not reset")
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(milestones).to_contain_text("1 play - 01 January 2020 UTC")
    expect(milestones).to_contain_text("10 plays - 05 January 2020 UTC")
    expect(milestones).to_contain_text("100 plays - 01 July 2024 UTC")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(milestones).not_to_contain_text("10 plays -")
    expect(milestones).to_contain_text("100 plays - 01 July 2024 UTC")
