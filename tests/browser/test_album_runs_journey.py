"""Synthetic browser journey for period-bounded observed album runs."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def album_run_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_album_run(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        for timestamp, track in (
            ("2023-12-31T23:59:00Z", "Run First"),
            ("2024-01-01T00:00:00Z", "Run Second"),
            ("2024-01-01T00:01:00Z", "Run Third"),
        ):
            records.append(
                {
                    **template,
                    "ts": timestamp,
                    "master_metadata_album_album_name": "Run Album",
                    "master_metadata_album_artist_name": "Run Artist",
                    "master_metadata_track_name": track,
                }
            )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_album_run)


@pytest.mark.usefixtures("album_run_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_album_run_recalculated_for_selected_year(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    page.locator("#album-search").click()
    page.get_by_role("searchbox", name="Search observed albums", exact=True).fill(
        "Run Album"
    )
    page.get_by_role("option", name="Run Album - Run Artist").click()

    profile = page.locator("#album-profile")
    expect(page.locator("#album-profile-heading")).to_have_text(
        "Run Album - Run Artist"
    )
    expect(profile).to_contain_text(
        "1 observed run (0 returns after the first in this period)"
    )
    expect(profile).to_contain_text(
        "not necessarily complete or in-order album listens"
    )
    row = profile.get_by_role("row").filter(has_text="Run First, Run Second, Run Third")
    expect(row).to_contain_text("31 December 2023 23:59:00 UTC")
    expect(row).to_contain_text("01 January 2024 00:01:00 UTC")
    expect(row.get_by_role("cell").nth(3)).to_have_text("3")

    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    expect(profile).to_contain_text("2 plays")
    expect(profile).to_contain_text("0 observed runs")
    expect(profile).to_contain_text("No observed album runs in this period")
    expect(profile).to_contain_text("truncated at its edges")
    expect(row).to_have_count(0)

    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(profile).to_contain_text(
        "1 observed run (0 returns after the first in this period)"
    )
    expect(row).to_have_count(1)
