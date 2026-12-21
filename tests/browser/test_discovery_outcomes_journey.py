"""Synthetic browser journey for artist breakthrough and return outcomes."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def outcome_history(monkeypatch):
    """Add first appearances with observed and censored follow-up."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_outcomes(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]

        def record(artist, timestamp, duration=60000):
            return {
                **template,
                "ts": timestamp,
                "ms_played": duration,
                "master_metadata_album_artist_name": artist,
            }

        records.extend(
            [
                record("Synthetic Breakthrough", "2023-12-20T10:00:00Z", 1000),
                *[
                    record("Synthetic Breakthrough", f"2023-12-21T10:0{i}:00Z")
                    for i in range(4)
                ],
                record("Synthetic Breakthrough", "2024-01-02T10:00:00Z"),
                record("Synthetic Breakthrough", "2024-02-10T10:00:00Z"),
                record("Synthetic No Return", "2023-12-22T10:00:00Z"),
                record("Synthetic Partial Follow-up", "2024-05-15T10:00:00Z"),
                record("Synthetic Partial Follow-up", "2024-06-20T10:00:00Z"),
                record("Synthetic Recent Follow-up", "2024-06-20T11:00:00Z"),
                record("Synthetic Recent Follow-up", "2024-06-21T11:00:00Z"),
            ]
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_outcomes)


@pytest.fixture
def pagination_history(monkeypatch):
    """Add enough synthetic first appearances to span multiple pages."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_pagination(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            {
                **template,
                "ts": "2024-01-01T00:00:00Z",
                "master_metadata_album_artist_name": f"Synthetic Cohort {i:03d}",
            }
            for i in range(105)
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_pagination)


@pytest.mark.usefixtures("pagination_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_discovery_pagination_clamps_after_search(page):
    from playwright.sync_api import expect

    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Artists", exact=True
    ).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()

    discoveries = page.locator("#artist-discoveries")
    first = discoveries.get_by_role("region", name="Artist first appearances")
    outcomes = discoveries.get_by_role(
        "region", name="Artist breakthrough and return outcomes"
    )
    page_input = page.get_by_label("Results page")
    expect(page_input).to_be_visible()
    expect(page_input).to_have_value("1")
    expect(first.locator("tbody tr")).to_have_count(100)
    expect(outcomes.locator("tbody tr")).to_have_count(100)
    expect(discoveries.get_by_text("Page 1 of 2", exact=False)).to_have_count(2)

    page_input.fill("2.0")
    page_input.press("Enter")
    expect(page_input).to_have_value("2.0")
    expect(discoveries.get_by_text("Page 2 of 2", exact=False)).to_have_count(2)
    expect(
        discoveries.get_by_text("Showing 6 of 106 matching artists", exact=False)
    ).to_have_count(2)
    expect(first.locator("tbody tr")).to_have_count(6)
    expect(outcomes.locator("tbody tr")).to_have_count(6)
    expect(first).to_contain_text("Synthetic Cohort 104")
    expect(outcomes).to_contain_text("Synthetic Cohort 104")
    expect(first).not_to_contain_text("Synthetic Cohort 000")

    search = page.get_by_label("Search first appearances by artist")
    search.fill("Synthetic Cohort 104")
    search.press("Enter")
    expect(page_input).to_have_value("1")
    expect(discoveries.get_by_text("Page 1 of 1", exact=False)).to_have_count(2)
    expect(
        discoveries.get_by_text("Showing 1 of 1 matching artists", exact=False)
    ).to_have_count(2)
    expect(first.locator("tbody tr")).to_have_count(1)
    expect(outcomes.locator("tbody tr")).to_have_count(1)
    expect(first).to_contain_text("Synthetic Cohort 104")
    expect(outcomes).to_contain_text("Synthetic Cohort 104")


@pytest.mark.usefixtures("outcome_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_breakthrough_and_return_follow_selected_cohort(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Artists", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()

    discoveries = page.locator("#artist-discoveries")
    outcomes = discoveries.get_by_role(
        "region", name="Artist breakthrough and return outcomes"
    )
    expect(discoveries).to_contain_text("Artist breakthrough and return")
    expect(discoveries).to_contain_text(
        "Included record observation window: 01 January 2020 00:00:00 to "
        "01 July 2024 00:00:00 UTC"
    )
    expect(discoveries).to_contain_text("not first-ever listening")
    expect(discoveries).to_contain_text("at least 30 seconds")
    expect(discoveries).to_contain_text(
        "Each included source record counts once per artist"
    )
    expect(discoveries).to_contain_text("on at least two UTC dates")
    expect(discoveries).to_contain_text(
        "The window excludes its start and includes its end"
    )
    expect(discoveries).to_contain_text("The appearance itself does not count")
    expect(discoveries).to_contain_text("even if a return has already been seen")
    expect(discoveries).to_contain_text("not proof of continuous coverage")
    expect(discoveries).to_contain_text("including records after the selected period")
    expect(discoveries).to_contain_text(
        "overlapping imports can still increase play counts"
    )
    expect(outcomes.locator("thead th")).to_have_text(
        [
            "Artist",
            "First appearance (UTC)",
            "Breakthrough (UTC)",
            "Return 0-30 days",
            "Return 30-90 days",
        ]
    )

    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    page.locator("#genres-year").click()
    page.get_by_text("2023", exact=True).click()
    expect(discoveries).to_contain_text("First appearances in selected period")
    expect(outcomes.locator("tbody tr")).to_have_count(2)
    expect(
        outcomes.locator("tbody tr")
        .filter(has_text="Synthetic Breakthrough")
        .locator("td")
    ).to_have_text(
        ["Synthetic Breakthrough", "20 December 2023", "02 January 2024", "Yes", "Yes"]
    )
    expect(
        outcomes.locator("tbody tr")
        .filter(has_text="Synthetic No Return")
        .locator("td")
    ).to_have_text(
        ["Synthetic No Return", "22 December 2023", "Not observed", "No", "No"]
    )
    expect(discoveries).to_contain_text(
        "0 to 30 days: 1 of 2 eligible artists returned; 0 had insufficient follow-up."
    )
    expect(discoveries).to_contain_text(
        "30 to 90 days: 1 of 2 eligible artists returned; 0 had insufficient follow-up."
    )
    search = page.get_by_label("Search first appearances by artist")
    search.fill("no return")
    search.press("Enter")
    expect(outcomes.locator("tbody tr")).to_have_count(1)
    expect(outcomes).to_contain_text("Synthetic No Return")
    expect(discoveries).to_contain_text(
        "0 to 30 days: 1 of 2 eligible artists returned; 0 had insufficient follow-up."
    )
    search.fill("")
    search.press("Enter")
    expect(outcomes.locator("tbody tr")).to_have_count(2)

    page.locator("#genres-year").click()
    page.get_by_text("2024", exact=True).click()
    expect(outcomes.locator("tbody tr")).to_have_count(2)
    expect(
        outcomes.locator("tbody tr")
        .filter(has_text="Synthetic Partial Follow-up")
        .locator("td")
    ).to_have_text(
        [
            "Synthetic Partial Follow-up",
            "15 May 2024",
            "Not observed",
            "No",
            "Insufficient follow-up",
        ]
    )
    expect(
        outcomes.locator("tbody tr")
        .filter(has_text="Synthetic Recent Follow-up")
        .locator("td")
    ).to_have_text(
        [
            "Synthetic Recent Follow-up",
            "20 June 2024",
            "Insufficient observation",
            "Insufficient follow-up",
            "Insufficient follow-up",
        ]
    )
    expect(discoveries).to_contain_text(
        "0 to 30 days: 0 of 1 eligible artists returned; 1 had insufficient follow-up."
    )
    expect(discoveries).to_contain_text(
        "30 to 90 days: 0 of 0 eligible artists returned; 2 had insufficient follow-up."
    )
    expect(outcomes).not_to_contain_text("Synthetic Breakthrough")
    box = outcomes.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
