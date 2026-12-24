"""User journeys against generated listening history, not personal data."""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def lookup_observation_history(monkeypatch):
    """Add a short earlier observation of a song with a later qualifying play."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_observation(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        records.append(
            {
                **records[0],
                "ts": "2022-03-01T10:00:00Z",
                "ms_played": 1000,
                "master_metadata_track_name": "Synthetic Recent",
            }
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_observation)


@pytest.mark.usefixtures("lookup_observation_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_lookup_observation_and_play_scopes(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#songs-results")).to_contain_text(
        "Top 10 Songs in Selected Period"
    )
    page.locator("#songs-results").get_by_role(
        "button", name="View Synthetic Recent by Synthetic Artist in Lookup"
    ).click()
    profile = page.locator("#lookup-content")
    expect(profile).to_contain_text("First Observation")
    expect(profile).to_contain_text("First observation in selected period")
    expect(profile).to_contain_text(
        "Earlier observation in imported history: 1 March 2022"
    )
    expect(profile).to_contain_text("First play in selected period")
    expect(profile).not_to_contain_text("Earlier play in imported history")
    page.locator("#genres-period").click()
    page.get_by_text("All imported history", exact=True).click()
    expect(profile).to_contain_text("Earliest observation in included imported history")
    expect(profile).to_contain_text("1 March 2022")
    expect(profile).to_contain_text("1 July 2024")


@pytest.fixture
def returns_history(monkeypatch):
    """Add a short observed return followed by a qualifying play."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_returns(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            [
                {**template, "ts": "2022-01-01T00:00:00Z", "ms_played": 1000},
                {**template, "ts": "2022-01-02T00:00:00Z", "ms_played": 60000},
            ]
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_returns)


@pytest.mark.usefixtures("returns_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_observed_return_selection_and_keyboard_profile(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Observed returns", exact=True
    ).click()
    selector = page.get_by_role("combobox", name="Choose an observed return")
    selector.focus()
    expect(selector).to_be_focused()
    box = selector.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    selector.select_option("0")
    expect(selector).to_have_value("0")
    detail = page.locator("#returns-detail")
    expect(detail).to_contain_text("Synthetic Sunrise")
    expect(detail).to_contain_text("return record was short")
    expect(detail).to_contain_text("later qualifying plays")
    expect(page.locator("#returns-status")).to_contain_text("Return selected")
    expect(page.locator("#returns-status")).to_have_attribute("role", "status")
    expect(detail).not_to_have_attribute("role", "status")
    profile = detail.get_by_role("button", name="View song profile")
    profile.focus()
    expect(profile).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#tab-panel-lookup")).to_contain_text("Synthetic Sunrise")


@pytest.fixture
def ranking_history(monkeypatch):
    """Extend only this journey's generated history with qualifying albums."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_rankings(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            {**template, "master_metadata_track_name": f"Synthetic Old {i}"}
            for i in range(3)
        )
        records.extend(
            {
                **template,
                "ts": "2024-07-01T10:00:00+00:00",
                "master_metadata_album_album_name": "Synthetic Recent Album",
                "master_metadata_track_name": f"Synthetic Ranked {i}",
            }
            for i in [0, 0, 0, 1, 2, 3, 4]
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_rankings)


@pytest.fixture
def duplicate_ranking_history(monkeypatch):
    """Add identical song titles by different artists to the recent period."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_duplicates(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            {
                **template,
                "ts": "2024-07-01T10:00:00+00:00",
                "master_metadata_track_name": "Shared title",
                "master_metadata_album_artist_name": artist,
            }
            for artist in ("Artist One", "Artist Two")
        )
        records.extend(
            {
                **template,
                "master_metadata_track_name": "Shared title",
                "master_metadata_album_artist_name": "Artist Two",
            }
            for _ in range(3)
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_duplicates)


@pytest.fixture
def rolling_ranking_history(monkeypatch):
    """Use current UTC dates for the rolling-window journey."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_recent_songs(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        today = datetime.now(timezone.utc)
        records.extend(
            {
                **template,
                "ts": (today - timedelta(days=age)).isoformat(),
                "master_metadata_track_name": "Rolling shared",
                "master_metadata_album_artist_name": artist,
            }
            for artist, age in (("Rolling One", 5), ("Rolling Two", 2))
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_recent_songs)


@pytest.fixture
def unavailable_ranking_history(monkeypatch):
    """Include a song whose artist cannot be encoded in Lookup's key."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_unavailable_song(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        records.append(
            {
                **records[0],
                "master_metadata_track_name": "Boundary song",
                "master_metadata_album_artist_name": "Artist|",
            }
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_unavailable_song)


@pytest.mark.usefixtures("unavailable_ranking_history")
@pytest.mark.parametrize("page", [{"width": 1440, "height": 900}], indirect=True)
def test_unavailable_ranking_explanation_is_keyboard_reachable(page) -> None:
    from playwright.sync_api import expect

    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Songs", exact=True
    ).click()
    row = page.locator("#songs-results tbody tr").filter(has_text="Boundary song").first
    expect(
        row.get_by_role(
            "button", name="Lookup unavailable for Boundary song by Artist|"
        )
    ).to_be_disabled()
    explanation = row.get_by_text(
        "Lookup unavailable: this name cannot be represented safely."
    )
    expect(explanation).to_be_visible()
    page.get_by_role("button", name="Optional artist artwork").focus()
    # Navigate in document order until the explanation, without activating the disabled button.
    for _ in range(20):
        if explanation.evaluate("node => node === document.activeElement"):
            break
        page.keyboard.press("Tab")
    expect(explanation).to_be_focused()


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_artist_discovery_returns_to_filtered_results(page) -> None:
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Lookup", exact=True
    ).click()
    expect(
        page.get_by_role("heading", name="Top 10 artists by minutes")
    ).to_be_visible()
    expect(page.locator("#lookup-search")).to_be_hidden()
    query = page.get_by_role("searchbox", name="Search artists")
    query.fill("not in this export")
    expect(page.get_by_text("No artists match.", exact=False)).to_be_visible()
    query.fill("synthetic")
    page.get_by_text("Filters", exact=True).click()
    minimum = page.get_by_role("spinbutton", name="Minimum distinct songs")
    minimum.fill("2")
    minimum.press("Tab")
    expect(
        page.get_by_text("No genre or style labels are available for this period.")
    ).to_be_visible()
    measure = page.get_by_label("Rank by")
    measure.select_option("plays")
    result = page.locator("#lookup-artist-results").get_by_role(
        "button", name="Synthetic Artist", exact=False
    )
    expect(result).to_be_visible()
    result.scroll_into_view_if_needed()
    result.focus()
    scroll = page.evaluate("window.scrollY")
    page.keyboard.press("Enter")
    expect(
        page.locator("#lookup-content").get_by_role(
            "heading", name="Synthetic Artist", exact=True
        )
    ).to_be_visible()
    back = page.get_by_role("button", name="Back to artist results")
    expect(back).to_be_focused()
    back.press("Enter")
    expect(result).to_be_focused()
    expect(query).to_have_value("synthetic")
    expect(minimum).to_have_value("2")
    expect(measure).to_have_value("plays")
    assert abs(page.evaluate("window.scrollY") - scroll) <= 2
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    expect(page.get_by_text("No artists match.", exact=False)).to_be_visible()
    minimum.fill("1")
    minimum.press("Tab")
    expect(result).to_contain_text("1.0 min")
    result.click()
    expect(back).to_be_focused()
    back.click()
    expect(result).to_be_focused()
    expect(page.locator("#genres-year")).to_contain_text("2024")


@pytest.mark.usefixtures("rolling_ranking_history")
@pytest.mark.parametrize("page", [{"width": 1440, "height": 900}], indirect=True)
def test_ranking_lookup_preserves_rolling_period(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Last 12 months", exact=True).click()
    songs = page.locator("#songs-results")
    expect(songs).to_contain_text("Top 10 Songs in Selected Period")
    button = songs.get_by_role(
        "button", name="View Rolling shared by Rolling Two in Lookup"
    )
    expect(button).to_be_visible()
    button.focus()
    page.keyboard.press("Space")
    expect(page.locator("#ranking-lookup-heading")).to_be_focused()
    profile = page.locator("#lookup-content")
    expect(profile.get_by_role("heading", name="Rolling shared")).to_be_visible()
    expect(profile).to_contain_text("Rolling Two")
    expect(profile.get_by_text("Total Plays").locator("..")).to_contain_text("1")
    expect(page.locator("#lookup-search")).to_contain_text(
        "Rolling shared - Rolling Two"
    )
    expect(page.locator("#genres-period")).to_contain_text("Last 12 months")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    expect(songs).to_contain_text("Rolling Two")


@pytest.mark.usefixtures("duplicate_ranking_history")
@pytest.mark.parametrize("page", [{"width": 1440, "height": 900}], indirect=True)
def test_ranking_lookup_preserves_custom_dates(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Custom dates", exact=True).click()
    start = page.locator("#genres-date-control input").nth(0)
    end = page.locator("#genres-date-control input").nth(1)
    start.fill("30 June 2024")
    start.press("Tab")
    end.fill("1 July 2024")
    end.press("Tab")
    songs = page.locator("#songs-results")
    expect(songs).to_contain_text("Top 10 Songs in Selected Period")
    button = songs.get_by_role(
        "button", name="View Shared title by Artist Two in Lookup"
    )
    expect(button).to_be_visible()
    button.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#ranking-lookup-heading")).to_be_focused()
    profile = page.locator("#lookup-content")
    expect(profile.get_by_role("heading", name="Shared title")).to_be_visible()
    expect(profile).to_contain_text("Artist Two")
    expect(profile.get_by_text("Total Plays").locator("..")).to_contain_text("1")
    expect(page.locator("#lookup-search")).to_contain_text("Shared title - Artist Two")
    expect(page.locator("#genres-period")).to_contain_text("Custom dates")
    expect(start).to_have_value("30 June 2024")
    expect(end).to_have_value("1 July 2024")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    expect(songs).to_contain_text("Artist Two")


@pytest.mark.usefixtures("duplicate_ranking_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_rankings_open_exact_profiles_and_return(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    songs = page.locator("#songs-results")
    expect(songs).to_contain_text("Top 10 Songs in Selected Period")
    button = songs.get_by_role(
        "button", name="View Shared title by Artist Two in Lookup"
    )
    expect(button).to_be_visible()
    button.focus()
    page.keyboard.press("Enter")
    profile = page.locator("#lookup-content")
    expect(profile.get_by_role("heading", name="Shared title")).to_be_visible()
    expect(profile).to_contain_text("Artist Two")
    expect(page.locator("#ranking-lookup-heading")).to_be_focused()
    page.locator("#lookup-compare").click()
    page.get_by_text("Shared title - Artist One", exact=True).click()
    expect(page.locator("#lookup-compare")).to_contain_text("Artist One")
    expect(profile.get_by_role("heading", name="Shared title")).to_be_visible()
    expect(page.locator("#genres-period")).to_contain_text("Year")
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    expect(songs).to_contain_text("Top 10 Songs in Selected Period")
    lookup_nav = navigation.get_by_role("button", name="Lookup", exact=True)
    lookup_nav.click()
    expect(lookup_nav).to_be_focused()
    navigation.get_by_role("button", name="Songs", exact=True).click()
    button.click()
    expect(profile).to_contain_text("Artist Two")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    navigation.get_by_role("button", name="Artists", exact=True).click()
    artist_button = page.locator("#artists-results").get_by_role(
        "button", name="View Artist One in Lookup"
    )
    artist_button.click()
    expect(profile.get_by_role("heading", name="Artist One")).to_be_visible()
    expect(page.locator("#ranking-lookup-heading")).to_be_focused()
    expect(page.locator("#genres-period")).to_contain_text("Year")
    navigation.get_by_role("button", name="Artists", exact=True).click()
    expect(page.locator("#artists-results")).to_contain_text(
        "Top 10 Artists in Selected Period"
    )


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_day_timeline_navigation_and_empty_date(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    button = navigation.get_by_role("button", name="Day timeline", exact=True)
    button.focus()
    page.keyboard.press("Enter")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    expect(button).to_have_attribute("aria-current", "page")
    content = page.locator("#day-timeline-content")
    expect(content).to_contain_text("1 July 2024")
    expect(content).to_contain_text("Synthetic Recent")
    expect(content).to_contain_text("does not prove complete coverage")
    status = page.locator("#day-timeline-status")
    expect(status).to_have_attribute("role", "status")
    expect(status).to_contain_text("1 July 2024")
    expect(status).to_contain_text("1 included record.")
    expect(status.locator("ol")).to_have_count(0)
    expect(content).not_to_have_attribute("role", "status")
    expect(content).not_to_have_attribute("aria-live", "polite")
    expect(content.locator('[role="status"], [aria-live]')).to_have_count(0)
    observed = page.get_by_role("combobox", name="Choose an observed date")
    observed.focus()
    expect(observed).to_be_focused()
    box = observed.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    observed.select_option("2020-01-01")
    expect(observed).to_have_value("2020-01-01")
    expect(page.get_by_label("Record-end date (UTC)")).to_have_value("2020-01-01")
    expect(content).to_contain_text("Synthetic Sunrise")
    expect(status).to_contain_text("1 January 2020")
    date_input = page.get_by_label("Record-end date (UTC)")
    date_input.fill("2024-06-01")
    expect(content).to_contain_text("No included records")
    expect(content).to_contain_text("1 overlong record")
    expect(status).to_contain_text("1 June 2024: 0 included records.")
    observed.select_option("2020-01-01")
    expect(date_input).to_have_value("2020-01-01")
    expect(content).to_contain_text("Synthetic Sunrise")
    box = content.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_sessions_shared_period_and_invalid_dates(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    sessions = navigation.get_by_role("button", name="Sessions", exact=True)
    sessions.click()
    expect(sessions).to_have_attribute("aria-current", "page")
    results = page.locator("#sessions-results")
    expect(results.get_by_role("heading", name="26 sessions")).to_be_visible()
    expect(results).to_contain_text("Longest elapsed session span: 1.0 minutes")
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(results.get_by_role("heading", name="1 session", exact=True)).to_be_visible()
    expect(results).to_contain_text(
        "Median recorded listening time per session: 1.0 minutes"
    )
    navigation.get_by_role("button", name="Genres", exact=True).click()
    sessions.click()
    expect(results.get_by_role("heading", name="1 session", exact=True)).to_be_visible()
    period.click()
    page.get_by_text("Custom dates", exact=True).click()
    expect(results).to_contain_text("Choose a valid date range")
    expect(results).not_to_contain_text("Median elapsed session span")
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(results.get_by_role("heading", name="26 sessions")).to_be_visible()
    box = results.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop-1440x900", "mobile-390x844"],
)
def test_shared_period_note_follows_selection_and_navigation(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Genres", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
        expect(page.get_by_role("button", name="Expand sidebar")).to_have_attribute(
            "aria-expanded", "false"
        )
    note = page.locator("#genres-period-coverage")
    expect(note).to_be_empty()
    expect(note).to_have_attribute("role", "status")
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(note).to_contain_text("after 1 July 2024")
    expect(note).to_be_visible()
    box = note.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    navigation.get_by_role("button", name="Lookup", exact=True).click()
    expect(note).to_contain_text("after 1 July 2024")
    expect(note).to_be_visible()
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(note).to_be_empty()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    expect(page.locator("#shared-period-control")).to_be_visible()


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_overview_period_and_details_survive_navigation(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    content = page.locator("#overview-content")
    expect(content).to_contain_text("Synthetic Sunrise")
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(content).to_contain_text("Selected period")
    expect(content).to_contain_text("Synthetic Recent")
    expect(content).not_to_contain_text("Synthetic Sunrise")
    expect(content).to_contain_text("average minutes per UTC hour per calendar day")
    expect(content).to_contain_text("2024-06-30 to 2024-07-01 (2 days)")
    expect(content).to_contain_text("2019-12-31 to 2024-07-01 (1645 days)")
    page.wait_for_function(
        """() => ['Selected period (UTC)', 'All Time (UTC)'].every(name =>
        [...document.querySelectorAll('#overview-content .js-plotly-plot')]
        .some(node => node.data?.[0]?.name === name))"""
    )
    clock_values = content.locator(".js-plotly-plot").evaluate_all(
        """nodes => ['Selected period (UTC)', 'All Time (UTC)'].map(name =>
        nodes.find(node => node.data?.[0]?.name === name).data[0].r[23])"""
    )
    assert clock_values == pytest.approx([0.5, 52 / 1645])
    page.wait_for_function(
        """() => [...document.querySelectorAll('#overview-content .js-plotly-plot')]
        .some(node => node.data?.[0]?.name === 'Selected period' && node.data?.[1]?.name === 'All time')"""
    )
    values = page.locator("#overview-content .js-plotly-plot").evaluate_all(
        "nodes => nodes.find(node => node.data?.[0]?.name === 'Selected period' && node.data?.[1]?.name === 'All time').data.map(trace => trace.y[0])"
    )
    assert values == pytest.approx([1 / 60, 7 / 60 / 235])
    song_button = content.get_by_role("group", name="Top 20 Songs").get_by_role(
        "button", name="Synthetic Recent - Synthetic Artist", exact=True
    )
    expect(song_button).to_have_attribute("aria-pressed", "false")
    song_button.focus()
    expect(song_button).to_be_focused()
    page.keyboard.press("Enter")
    detail = page.locator("#overview-song-detail")
    expect(detail).to_contain_text("1 plays in selected period")
    expect(song_button).to_have_attribute("aria-pressed", "true")
    artist_button = content.get_by_role("group", name="Top 20 Artists").get_by_role(
        "button", name="Synthetic Artist", exact=True
    )
    artist_detail = page.locator("#overview-artist-detail")
    artist_button.focus()
    expect(artist_button).to_be_focused()
    page.keyboard.press("Space")
    expect(artist_detail).to_contain_text("Top songs for Synthetic Artist")
    expect(artist_button).to_have_attribute("aria-pressed", "true")
    navigation.get_by_role("button", name="Lookup", exact=True).click()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    expect(content).to_contain_text("Synthetic Recent")
    expect(content).not_to_contain_text("Synthetic Sunrise")
    expect(detail).to_contain_text("1 plays in selected period")
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(content).to_contain_text("Synthetic Sunrise")
    expect(detail).to_contain_text("1 plays all-time")
    expect(artist_detail).to_contain_text("Top songs for Synthetic Artist")
    expect(artist_button).to_have_attribute("aria-pressed", "true")
    expect(song_button).to_have_attribute("aria-pressed", "true")
    close_artist = content.get_by_role("button", name="Close artist details")
    close_artist.focus()
    expect(close_artist).to_be_focused()
    page.keyboard.press("Enter")
    expect(artist_detail).to_have_text("")
    expect(artist_button).to_have_attribute("aria-pressed", "false")
    close_song = content.get_by_role("button", name="Close song details")
    close_song.focus()
    expect(close_song).to_be_focused()
    page.keyboard.press("Space")
    expect(detail).to_have_text("")
    expect(song_button).to_have_attribute("aria-pressed", "false")
    content.get_by_role("group", name="Top 20 Songs").get_by_role(
        "button", name="Synthetic Sunrise - Synthetic Artist", exact=True
    ).click()
    expect(detail).to_contain_text("26 plays all-time")


@pytest.mark.usefixtures("ranking_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_ranked_year_controls_switch_and_reset(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    for tab, old, recent in [
        ("Artists", "Synthetic Sunrise", "Synthetic Ranked 0"),
        ("Songs", "Synthetic Sunrise", "Synthetic Ranked 0"),
        ("Albums", "Synthetic Album", "Synthetic Recent Album"),
    ]:
        navigation.get_by_role("button", name=tab, exact=True).click()
        results = page.locator(f"#{tab.lower()}-results")
        panels = results.locator(f"#{tab.lower()}-year-container")
        visible_panels = panels.locator(":scope > div:visible")
        visible_rows = panels.locator("tbody tr:visible")
        expect(visible_panels).to_have_count(0)
        controls = results.get_by_role("group", name=f"{tab} rankings by year")
        old_button = controls.get_by_role("button", name="2020", exact=True)
        recent_button = controls.get_by_role("button", name="2024", exact=True)
        expect(old_button).to_have_attribute("aria-pressed", "false")
        expect(recent_button).to_have_attribute("aria-pressed", "false")
        old_button.focus()
        expect(old_button).to_be_focused()
        page.keyboard.press("Enter")
        expect(visible_panels).to_have_count(1)
        expect(visible_rows.first).to_contain_text(old)
        expect(old_button).to_have_attribute("aria-pressed", "true")
        expect(recent_button).to_have_attribute("aria-pressed", "false")
        page.keyboard.press("Tab")
        expect(recent_button).to_be_focused()
        page.keyboard.press("Space")
        expect(visible_rows.first).to_contain_text(recent)
        expect(visible_panels).to_have_count(1)
        expect(old_button).to_have_attribute("aria-pressed", "false")
        expect(recent_button).to_have_attribute("aria-pressed", "true")
        page.keyboard.press("Enter")
        expect(visible_rows.first).to_contain_text(recent)
        expect(visible_panels).to_have_count(1)
        expect(recent_button).to_have_attribute("aria-pressed", "true")
        old_button.click()
        expect(visible_rows.first).to_contain_text(old)
        expect(visible_panels).to_have_count(1)
        expect(old_button).to_have_attribute("aria-pressed", "true")
        expect(recent_button).to_have_attribute("aria-pressed", "false")

        period = page.locator("#genres-period")
        period.click()
        page.get_by_text("Year", exact=True).click()
        expect(results).to_contain_text(f"Top 10 {tab} in Selected Period")
        expect(visible_panels).to_have_count(0)
        expect(results.get_by_role("button", name="2020", exact=True)).to_have_count(0)
        expect(recent_button).to_have_attribute("aria-pressed", "false")
        results.get_by_role("button", name="2024", exact=True).click()
        expect(visible_rows.first).to_contain_text(recent)
        expect(visible_panels).to_have_count(1)
        expect(recent_button).to_have_attribute("aria-pressed", "true")
        period.click()
        page.locator("#shared-period-control").get_by_text(
            "All imported history", exact=True
        ).click()
        expect(results).to_contain_text(f"All-Time Top 10 {tab}")
        expect(visible_panels).to_have_count(0)
        expect(old_button).to_have_attribute("aria-pressed", "false")
        expect(recent_button).to_have_attribute("aria-pressed", "false")


@pytest.mark.usefixtures("ranking_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_overview_album_detail_follows_period_change(page) -> None:
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Overview", exact=True
    ).click()
    content = page.locator("#overview-content")
    album_button = content.get_by_role("group", name="Top 20 Albums").get_by_role(
        "button", name="Synthetic Recent Album - Synthetic Artist", exact=True
    )
    detail = page.locator("#overview-album-detail")
    album_button.click()
    expect(detail).to_contain_text("Top songs from Synthetic Recent Album")
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(content).to_contain_text("Selected period")
    expect(detail).to_contain_text("Top songs from Synthetic Recent Album")
    expect(album_button).to_have_attribute("aria-pressed", "true")
    close = content.get_by_role("button", name="Close album details")
    close.focus()
    expect(close).to_be_focused()
    page.keyboard.press("Enter")
    expect(detail).to_have_text("")
    expect(album_button).to_have_attribute("aria-pressed", "false")
    album_button.click()
    expect(detail).to_contain_text("Top songs from Synthetic Recent Album")


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_artists_period_before_first_visit_and_after_return(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Genres", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation.get_by_role("button", name="Artists", exact=True).click()
    expect(page.locator("#shared-period-control")).to_be_visible()
    results = page.locator("#artists-results")
    expect(results).to_contain_text("Top 10 Artists in Selected Period")
    expect(results.locator("tbody tr").first).to_contain_text("Synthetic Recent")
    expect(results.get_by_role("button", name="2024")).to_be_visible()
    expect(results.get_by_role("button", name="2020")).to_have_count(0)
    results.get_by_role("button", name="2024").click()
    expect(results.locator("#artists-year-container")).to_contain_text(
        "Synthetic Recent"
    )
    expect(results.locator("#artists-year-container tbody tr").first).to_be_visible()
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(results).to_contain_text("All-Time Top 10 Artists")
    expect(results.locator("tbody tr").first).to_contain_text("Synthetic Sunrise")
    results.get_by_role("button", name="2020").click()
    expect(results.locator("#artists-year-container tbody tr").first).to_be_visible()
    navigation.get_by_role("button", name="Lookup", exact=True).click()
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation.get_by_role("button", name="Artists", exact=True).click()
    expect(results).to_contain_text("Top 10 Artists in Selected Period")
    expect(results.locator("tbody tr").first).to_contain_text("Synthetic Recent")
    expect(results.get_by_role("button", name="2020")).to_have_count(0)
    results.get_by_role("button", name="2024").click()
    expect(results.locator("#artists-year-container tbody tr").first).to_be_visible()
    box = page.locator("#shared-period-control").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]


@pytest.mark.usefixtures("ranking_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_songs_and_albums_periods_and_session_isolation(page, dashboard_url) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Genres", exact=True).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    for tab, top in [
        ("Songs", "Synthetic Ranked 0"),
        ("Albums", "Synthetic Recent Album"),
    ]:
        navigation.get_by_role("button", name=tab, exact=True).click()
        results = page.locator(f"#{tab.lower()}-results")
        expect(results).to_contain_text(f"Top 10 {tab} in Selected Period")
        expect(results.locator("tbody tr").first).to_contain_text(top)
        expect(results.get_by_role("button", name="2024")).to_be_visible()
        expect(results.get_by_role("button", name="2020")).to_have_count(0)
        results.get_by_role("button", name="2024").click()
        expect(
            results.locator(f"#{tab.lower()}-year-container tbody tr").first
        ).to_be_visible()

    other_context = page.context.browser.new_context(
        viewport=page.viewport_size, service_workers="block"
    )
    try:
        other_context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(dashboard_url + "/")
                else route.abort()
            ),
        )
        other_context.route_web_socket("**/*", lambda ws: ws.close())
        other = other_context.new_page()
        other_errors = []
        other.on("pageerror", lambda error: other_errors.append(str(error)))
        other.goto(dashboard_url, wait_until="domcontentloaded")
        other_nav = other.get_by_role("navigation", name="Main navigation")
        if page.viewport_size["width"] == 390:
            other.get_by_role("button", name="Collapse sidebar").click()
        other_nav.get_by_role("button", name="Songs", exact=True).click()
        expect(other.locator("#songs-results")).to_contain_text("All-Time Top 10 Songs")
        expect(other.locator("#songs-results tbody tr").first).to_contain_text(
            "Synthetic Sunrise"
        )

        period.click()
        page.locator("#shared-period-control").get_by_text(
            "All imported history", exact=True
        ).click()
        expect(page.locator("#albums-results")).to_contain_text(
            "All-Time Top 10 Albums"
        )
        expect(page.locator("#albums-results tbody tr").first).to_contain_text(
            "Synthetic Album"
        )
        for tab, top in [("Albums", "Synthetic Album"), ("Songs", "Synthetic Sunrise")]:
            navigation.get_by_role("button", name=tab, exact=True).click()
            results = page.locator(f"#{tab.lower()}-results")
            expect(results).to_contain_text(f"All-Time Top 10 {tab}")
            expect(results.locator("tbody tr").first).to_contain_text(top)
            panels = results.locator(f"#{tab.lower()}-year-container")
            expect(panels.locator("tbody tr:visible")).to_have_count(0)
            results.get_by_role("button", name="2020").click()
            expect(panels.locator("tbody tr").first).to_be_visible()
            expect(panels.locator("tbody tr").first).to_contain_text(top)
        other.locator("#genres-period").click()
        other.get_by_text("Year", exact=True).click()
        expect(other.locator("#songs-results tbody tr").first).to_contain_text(
            "Synthetic Ranked 0"
        )
        expect(page.locator("#songs-results tbody tr").first).to_contain_text(
            "Synthetic Sunrise"
        )
        navigation.get_by_role("button", name="Albums", exact=True).click()
        period.click()
        page.get_by_text("Year", exact=True).click()
        expect(page.locator("#albums-results tbody tr").first).to_contain_text(
            "Synthetic Recent Album"
        )
        for tab, top in [
            ("Albums", "Synthetic Recent Album"),
            ("Songs", "Synthetic Ranked 0"),
        ]:
            navigation.get_by_role("button", name=tab, exact=True).click()
            results = page.locator(f"#{tab.lower()}-results")
            expect(results).to_contain_text(f"Top 10 {tab} in Selected Period")
            expect(results.locator("tbody tr").first).to_contain_text(top)
            panels = results.locator(f"#{tab.lower()}-year-container")
            expect(panels.locator("tbody tr:visible")).to_have_count(0)
            results.get_by_role("button", name="2024").click()
            expect(panels.locator("tbody tr").first).to_be_visible()
            expect(panels.locator("tbody tr").first).to_contain_text(top)
        box = page.locator("#shared-period-control").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
        assert not other_errors
    finally:
        other_context.close()


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop-1440x900", "mobile-390x844"],
)
def test_home_and_rediscover_lookup_journey(page) -> None:
    from playwright.sync_api import expect

    assert page.evaluate("[innerWidth, innerHeight]") == list(
        page.viewport_size.values()
    )
    expect(page.get_by_role("heading", name="Your Music in Full")).to_be_visible()
    disclosure = page.locator("#imported-history")
    expect(disclosure).not_to_have_attribute("open", "")
    warning = page.locator("#import-overlap-warning")
    expect(warning).not_to_be_visible()
    expect(page.locator("#identical-files-notice")).to_have_count(0)
    summary = disclosure.locator(":scope > summary")
    summary.focus()
    expect(summary).to_be_focused()
    page.keyboard.press("Enter")
    expect(disclosure).to_have_attribute("open", "")
    expect(warning).to_be_visible()
    expect(warning).to_contain_text("Overlapping date ranges")
    expect(warning).to_contain_text("1 record with matching details")
    coverage = page.locator("#history-coverage")
    expect(coverage).to_be_visible()
    expect(coverage).to_contain_text("1 January 2020 to 1 July 2024")
    expect(coverage).to_contain_text("52 included records; 52 plays")
    expect(coverage).to_contain_text("1 overlong record")
    review = disclosure.locator("details")
    review.locator("summary").focus()
    page.keyboard.press("Space")
    row = review.locator("tbody tr")
    expect(row).to_have_count(1)
    expect(row).to_be_visible()
    expect(row.locator("td")).to_have_text(
        [
            "2024-06-01 00:00:00",
            "Excluded",
            "Synthetic Artist",
            "Synthetic Album",
            "1 hour 0 minutes 0.001 seconds",
        ]
    )

    sidebar = page.locator("#sidebar")
    navigation = page.get_by_role("navigation", name="Main navigation")
    home = navigation.get_by_role("button", name="Home", exact=True)
    rediscover = navigation.get_by_role("button", name="Rediscover", exact=True)
    lookup = navigation.get_by_role("button", name="Lookup", exact=True)
    expect(home).to_have_attribute("aria-current", "page")
    expect(navigation.locator('[aria-current="page"]')).to_have_count(1)
    toggle = page.get_by_role("button", name="Collapse sidebar")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    toggle.focus()
    expect(toggle).to_be_focused()
    page.keyboard.press("Enter")
    expect(sidebar).to_have_class("sidebar sidebar--collapsed")
    expect(sidebar).to_have_css("width", "60px")
    toggle = page.get_by_role("button", name="Expand sidebar")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    for label, indicator in [
        ("Home", "H"),
        ("Overview", "O"),
        ("Your Music in Full", "MF"),
        ("Artists", "Ar"),
        ("Songs", "S"),
        ("Rediscover", "R"),
        ("Albums", "Al"),
        ("Genres", "G"),
        ("Lookup", "L"),
    ]:
        control = navigation.get_by_role("button", name=label, exact=True)
        expect(control).to_be_visible()
        visual_label = control.get_by_text(indicator, exact=True)
        expect(visual_label).to_be_visible()
        box = visual_label.bounding_box()
        sidebar_box = sidebar.bounding_box()
        assert box["width"] > 1 and box["height"] > 1
        assert box["x"] >= sidebar_box["x"]
        assert box["x"] + box["width"] <= sidebar_box["x"] + sidebar_box["width"]
    if page.viewport_size["width"] == 390:
        expect(page.locator("#page-content")).to_have_css("margin-left", "60px")
    toggle.focus()
    page.keyboard.press("Space")
    expect(sidebar).to_have_class("sidebar")
    toggle = page.get_by_role("button", name="Collapse sidebar")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    toggle.focus()
    page.keyboard.press("Enter")
    expect(sidebar).to_have_class("sidebar sidebar--collapsed")

    rediscover.focus()
    expect(rediscover).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#tab-panel-rediscover")).to_be_visible()
    expect(warning).not_to_be_visible()
    expect(rediscover).to_have_attribute("aria-current", "page")
    expect(home).not_to_have_attribute("aria-current", "page")
    expect(navigation.locator('[aria-current="page"]')).to_have_count(1)
    expect(page.locator("#rediscover-rules")).to_contain_text(
        "Your imported history may not include your latest listening."
    )
    expect(page.locator("#lookup-search")).to_have_count(0)
    songs = page.locator("#rediscover-song-list")
    expect(
        songs.get_by_role("button", name="Synthetic Sunrise", exact=False)
    ).to_be_visible()
    expect(
        songs.get_by_role("button", name="Synthetic Moonlight", exact=False)
    ).to_be_visible()
    # The consecutive identical handoff checks a repeated request with unchanged data.
    for song, count, selection_status in [
        ("Synthetic Sunrise", 26, 200),
        ("Synthetic Sunrise", 26, 204),
        ("Synthetic Moonlight", 25, 200),
        ("Synthetic Sunrise", 26, 200),
    ]:
        with page.expect_response(
            lambda response: (
                response.url.split("?", 1)[0].endswith("/_dash-update-component")
                and response.request.post_data_json.get("output")
                == "rediscover-selected.data"
            )
        ) as selection:
            songs.get_by_role("button", name=song, exact=False).click()
        assert selection.value.status == selection_status
        detail = page.locator("#rediscover-detail")
        expect(detail.get_by_role("heading", name=song)).to_be_visible()
        expect(detail).to_contain_text(f"Total qualifying plays: {count}")
        button = page.get_by_role("button", name="View song profile")
        expect(button).to_be_enabled()
        button.click()
        expect(page.locator("#tab-panel-lookup")).to_be_visible()
        expect(lookup).to_have_attribute("aria-current", "page")
        expect(rediscover).not_to_have_attribute("aria-current", "page")
        expect(navigation.locator('[aria-current="page"]')).to_have_count(1)
        expect(page.locator("#lookup-type")).to_contain_text("Song")
        expect(page.locator("#lookup-search")).to_contain_text(
            f"{song} - Synthetic Artist"
        )
        expect(
            page.locator("#lookup-content").get_by_role("heading", name=song)
        ).to_be_visible()
        expect(page.locator("#lookup-content")).to_contain_text("Total Plays")
        expect(page.locator("#lookup-content")).to_contain_text(str(count))
        rediscover.click()
        expect(page.locator("#tab-panel-rediscover")).to_be_visible()
        expect(rediscover).to_have_attribute("aria-current", "page")


@pytest.mark.parametrize("dashboard_url", ["identical"], indirect=True)
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop-1440x900", "mobile-390x844"],
)
def test_identical_files_notice_and_optional_details(page) -> None:
    from playwright.sync_api import expect

    notice = page.locator("#identical-files-notice")
    expect(notice).to_be_visible()
    expect(notice).to_contain_text("files are identical")
    expect(notice).to_contain_text("nothing has been removed")
    disclosure = page.locator("#imported-history")
    expect(disclosure).not_to_have_attribute("open", "")
    expect(page.locator("#history-coverage")).not_to_be_visible()
    disclosure.locator(":scope > summary").focus()
    page.keyboard.press("Space")
    expect(disclosure).to_have_attribute("open", "")
    expect(page.locator("#import-overlap-warning")).to_contain_text("File 2, File 3")
    expect(page.locator("#import-overlap-warning")).to_contain_text(
        "numbers alone cannot safely identify a file"
    )
    expect(page.locator("#history-coverage")).to_contain_text(
        "53 included records; 53 plays"
    )
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Overview", exact=True
    ).click()
    expect(page.locator("#tab-panel-overview")).to_be_visible()
    expect(notice).not_to_be_visible()
    expect(page.locator("#import-overlap-warning")).not_to_be_visible()
