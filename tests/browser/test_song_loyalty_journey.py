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
                record["spotify_track_uri"] = (
                    "spotify:track:synthetic-" + record["master_metadata_track_name"]
                )
            if any(
                record["master_metadata_track_name"] == "Synthetic Recent"
                for record in records
            ):
                recent = next(
                    record
                    for record in records
                    if record["master_metadata_track_name"] == "Synthetic Recent"
                )
                records.append({**recent, "ms_played": 29999})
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
def test_direct_first_songs_visit_loads_all_history(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Songs", exact=True
    ).click()
    result = page.locator("#songs-results")
    expect(result).to_contain_text("All-Time Top 10 Songs")
    expect(result).to_contain_text("52 of 52 qualifying plays have a song ID")
    expect(result).to_contain_text("2 of 3 songs were played at least twice")
    expect(result).to_contain_text("52 of 52 identified qualifying plays")
    expect(result).to_contain_text("rankings group by processed song and artist names")
    expect(result).to_contain_text("releases of the same song may have different IDs")
    expect(result).not_to_contain_text("Loading listening data")
    expect(result).not_to_contain_text("spotify:track:synthetic-")
    table = page.locator("#song-loyalty table")
    expect(table.get_by_role("columnheader", name="Listening minutes")).to_be_visible()
    recent = table.get_by_role("row").filter(has_text="Synthetic Recent")
    expect(recent.locator("td")).to_have_text(
        [
            "Synthetic Recent",
            "Synthetic Artist",
            "1",
            "1.50",
            "1",
            "1",
            "July 2024: 1 play",
        ]
    )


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
    with page.expect_response(
        lambda response: (
            response.url.split("?", 1)[0].endswith("/_dash-update-component")
            and response.request.post_data_json.get("output")
            == "songs-results.children"
        )
    ) as selected_response:
        navigation.get_by_role("button", name="Songs", exact=True).click()
    result = page.locator("#song-loyalty")
    expect(result).to_contain_text("1 of 1 qualifying plays have a song ID")
    expect(result).to_contain_text("0 of 1 songs were played at least twice")
    expect(result).to_contain_text("1 of 1 identified qualifying plays")
    expect(result).not_to_contain_text("spotify:track:synthetic-")
    table = result.locator("table")
    expect(table.locator("tbody tr")).to_have_count(1)
    expect(table.locator("tbody tr td")).to_have_text(
        [
            "Synthetic Recent",
            "Synthetic Artist",
            "1",
            "1.50",
            "1",
            "1",
            "July 2024: 1 play",
        ]
    )
    snapshots = page.evaluate("window.songSnapshots")
    assert not any(
        "52 of 52" in text or "All-Time Top 10" in text for text in snapshots
    )
    payload = json.dumps(selected_response.value.json())
    assert "52 of 52" not in payload
    assert "spotify:track:synthetic-" not in payload
    page.locator("#genres-period").click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(result).to_contain_text("2 of 3 songs were played at least twice")
    expect(result).to_contain_text("52 of 52 identified qualifying plays")
    expect(table.locator("tbody tr")).to_have_count(3)
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(result).to_contain_text("0 of 1 songs were played at least twice")
    expect(table.locator("tbody tr")).to_have_count(1)
