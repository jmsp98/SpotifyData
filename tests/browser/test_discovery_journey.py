"""Synthetic desktop and mobile journey through artist first appearances."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def discovery_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_discoveries(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            [
                {
                    **template,
                    "ts": "2024-01-01T00:00:00Z",
                    "ms_played": 1000,
                    "master_metadata_album_artist_name": "Synthetic Short",
                },
                {
                    **template,
                    "ts": "2024-01-02T00:00:00Z",
                    "master_metadata_album_artist_name": "Synthetic Later",
                },
            ]
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_discoveries)


@pytest.mark.usefixtures("discovery_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_period_discoveries_and_year_comparison(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Artists", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    discoveries = page.locator("#artist-discoveries")
    expect(discoveries).to_contain_text("First appearances across all imported history")
    expect(discoveries).to_contain_text("Synthetic Artist")
    expect(discoveries).to_contain_text("Synthetic Short")
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(discoveries).to_contain_text("First appearances in selected period")
    expect(discoveries).to_contain_text("Synthetic Short")
    expect(discoveries).to_contain_text("Synthetic Later")
    expect(discoveries).not_to_contain_text("Synthetic Artist")
    expect(discoveries).to_contain_text("unknown duration")
    expect(discoveries).to_contain_text("group names may be split")
    expect(discoveries).to_contain_text("remix artists are only recognised")
    box = discoveries.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    navigation.get_by_role("button", name="Your Music in Full", exact=True).click()
    content = page.locator("#music-in-full-content")
    expect(content).to_contain_text("year-view threshold")
    page.locator("#music-in-full-compare").click()
    page.get_by_text("All-time Average", exact=True).click()
    expect(content).to_contain_text("All-Time Average (UTC)")
    page.locator("#music-in-full-year").click()
    page.get_by_text("2020", exact=True).click()
    expect(content).to_contain_text("year-view threshold")
    expect(content).to_contain_text("2020 (UTC)")
