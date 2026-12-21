"""Synthetic album profile journeys and ranking hand-offs."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def album_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def add_albums(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        for artist in ("Artist One", "Artist Two"):
            for i in range(5):
                records.append(
                    {
                        **template,
                        "ts": "2024-07-01T10:00:00Z",
                        "master_metadata_album_album_name": "Shared Album",
                        "master_metadata_album_artist_name": artist,
                        "master_metadata_track_name": f"{artist} track {i}",
                    }
                )
        records.append(
            {
                **template,
                "ts": "2020-01-03T10:00:00Z",
                "master_metadata_album_album_name": "Tiny Album",
                "master_metadata_album_artist_name": "Artist Two",
                "master_metadata_track_name": "Only observed track",
                "ms_played": 12000,
            }
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", add_albums)


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_album_search_ranking_and_period(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    ranking = page.locator("#albums-results")
    expect(ranking).to_contain_text("Top 10 Albums in Selected Period")
    button = ranking.get_by_role(
        "button", name="View album profile for Shared Album by Artist Two"
    ).first
    expect(button).to_be_visible()
    button.focus()
    page.keyboard.press("Enter")
    heading = page.locator("#album-profile-heading")
    expect(heading).to_have_text("Shared Album - Artist Two")
    expect(heading).to_be_focused()
    profile = page.locator("#album-profile")
    expect(profile).to_contain_text("5 plays")
    expect(profile).to_contain_text("Artist Two track 0")
    expect(profile).not_to_contain_text("Artist One track 0")
    expect(profile).to_contain_text("not a complete tracklist")
    expect(period).to_contain_text("Year")
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(ranking).to_contain_text("All-Time Top 10 Albums")
    search = page.locator("#album-search")
    search.click()
    page.get_by_placeholder("Search", exact=True).fill("Tiny Album")
    page.get_by_text("Tiny Album - Artist Two", exact=True).click()
    expect(profile).to_contain_text("0 plays")
    expect(profile).to_contain_text("12 seconds")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(profile).to_contain_text("No included records for this album")
    assert (
        page.locator("#album-search").bounding_box()["width"]
        <= page.viewport_size["width"]
    )
