"""Synthetic browser journey for period-aware song loyalty measures."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def identified_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_ids(pipeline):
        for path in pipeline._data_dir.glob("*.json"):
            records = json.loads(path.read_text(encoding="utf-8"))
            for record in records:
                record["spotify_track_uri"] = record["master_metadata_track_name"]
            path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_ids)


@pytest.mark.usefixtures("identified_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_song_measures_follow_shared_period(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Genres", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    page.evaluate(
        """() => {
        window.songSnapshots = [];
        new MutationObserver(() => {
            const result = document.querySelector('#songs-results');
            if (result) window.songSnapshots.push(result.innerText);
        }).observe(document.querySelector('#tab-panel-songs'), {childList: true, subtree: true});
    }"""
    )
    navigation.get_by_role("button", name="Songs", exact=True).click()
    result = page.locator("#song-loyalty")
    expect(result).to_contain_text("1 of 1 qualifying plays have a song ID")
    expect(result).to_contain_text("0 of 1 songs were played at least twice")
    expect(result).to_contain_text("1 of 1 identified qualifying plays")
    assert not any("52 of 52" in text for text in page.evaluate("window.songSnapshots"))
    page.locator("#genres-period").click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(result).to_contain_text("2 of 3 songs were played at least twice")
    expect(result).to_contain_text("52 of 52 identified qualifying plays")
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(result).to_contain_text("0 of 1 songs were played at least twice")
