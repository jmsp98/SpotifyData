"""Exercise the new frontend end-to-end using only synthetic listening."""

import json
import os
import re
from threading import Thread

import pytest
from werkzeug.serving import make_server

from src.dashboard.experience_app import create_experience
from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1", reason="Opt-in Chromium tests"
)

VIEWPORTS = [{"width": 1440, "height": 900}, {"width": 390, "height": 844}]
VIEWPORT_IDS = ["desktop", "phone"]

ROCK_SONG = "Night Drive"
ROCK_ARTIST = "Test Band"
ROCK_ALBUM = "Steady Lights"


@pytest.fixture
def experience_preview(tmp_path):
    """Serve generated listening and local labels through the preview app."""

    def record(timestamp, song, artist, album="Test Album", ms_played=120_000):
        return {
            "ts": timestamp,
            "ms_played": ms_played,
            "conn_country": "GB",
            "master_metadata_track_name": song,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": album,
        }

    records = [
        record("2024-03-03T19:30:00Z", "Moonlight (feat. Guest Artist)", "Host Artist"),
        record("2024-03-04T19:35:00Z", "Moonlight (feat. Guest Artist)", "Host Artist"),
        record("2024-05-05T20:10:00Z", ROCK_SONG, ROCK_ARTIST, ROCK_ALBUM),
        record("2024-07-01T10:00:00Z", "Signal", "Guest Artist"),
        record("2023-08-03T18:32:00Z", "Night Song", "Host Artist"),
        record("2023-08-04T18:32:00Z", "Signal", "Guest Artist"),
        # 2022 coverage journey: 7 minutes in total, 50% genre-tagged, fewer style tags.
        # Kept under 8 minutes so 2024 stays the busiest year.
        record(
            "2022-02-05T10:00:00Z",
            "Harbour Glow",
            "Harbour Lights",
            "Tidal Notes",
            75_000,
        ),
        record(
            "2022-02-06T10:00:00Z",
            "Cedar Bridge",
            "Cedar Choir",
            "Upper Stories",
            60_000,
        ),
        record(
            "2022-02-07T10:00:00Z",
            "Mirror Glass",
            "Mirror Duo",
            "Double Exposure",
            30_000,
        ),
        record(
            "2022-02-08T10:00:00Z",
            "Red Lines Opening",
            "Rock Pair",
            "Red Lines",
            22_500,
        ),
        record(
            "2022-02-09T10:00:00Z", "Second Light", "Rock Pair", "Second Light", 22_500
        ),
        record(
            "2022-02-10T10:00:00Z", "Loose Thread", "Solo Parcel", "Loose Ends", 60_000
        ),
        record(
            "2022-02-11T10:00:00Z", "Blank Page", "Quiet Acre", "Empty Shelf", 75_000
        ),
        record("2022-02-12T10:00:00Z", "Skip Cue", "Quiet Acre", "Empty Shelf", 15_000),
        record(
            "2022-02-13T10:00:00Z", "Side Road", "Rock Pair", "B-Side Sessions", 60_000
        ),
    ]
    (tmp_path / "Streaming_History_Audio_test.json").write_text(json.dumps(records))
    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    data = pipeline.get_all_data()
    labels = {
        "Moonlight": (["Electronic"], []),
        ROCK_SONG: (["Rock"], [*(f"Example style {n}" for n in range(8)), "Pop Rock"]),
    }
    # Exact titles: (genres, styles, matched, ambiguous).
    coverage_tags = {
        # Tagged genre and style.
        "Harbour Glow": (["Electronic"], ["Ambient"], True, False),
        # Tagged genre only, no style.
        "Cedar Bridge": (["Jazz"], [], True, False),
        # Ambiguous master match, still counted as tagged.
        "Mirror Glass": (["Electronic"], ["Techno"], True, True),
        # Two unambiguous Rock albums for the same exact credit "Rock Pair".
        "Red Lines Opening": (["Rock"], ["Indie Rock"], True, False),
        "Second Light": (["Rock"], ["Indie Rock"], True, False),
        # No match in the local Discogs masters lookup.
        "Loose Thread": ([], [], False, False),
        # Matched, but no tags.
        "Blank Page": ([], [], True, False),
        "Skip Cue": ([], [], True, False),
        # Untagged, by the same credit as the Rock albums: an estimate candidate.
        "Side Road": ([], [], False, False),
    }

    def tags(name: str) -> tuple[list[str], list[str], bool, bool]:
        if name in coverage_tags:
            return coverage_tags[name]
        genres, styles = next(
            (
                (genres, styles)
                for title, (genres, styles) in labels.items()
                if title in name
            ),
            ([], []),
        )
        return genres, styles, name == ROCK_SONG, False

    for key in ("records", "expanded_records"):
        names = data[key]["trackName"]
        resolved = [tags(name) for name in names]
        data[key]["genres"] = [row[0] for row in resolved]
        data[key]["styles"] = [row[1] for row in resolved]
        data[key]["discogsMasterYear"] = [
            1994 if name == ROCK_SONG else None for name in names
        ]
        data[key]["matched"] = [row[2] for row in resolved]
        data[key]["ambiguous"] = [row[3] for row in resolved]
    server = make_server("127.0.0.1", 0, lambda environ, start: app(environ, start))

    def classic(authorities):
        dashboard = DashboardApp(data, requests_pathname_prefix="/classic/")
        dashboard._authorities = authorities
        return dashboard.server

    app = create_experience(data, server.server_port, classic)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()


@pytest.fixture
def dashboard_url(experience_preview):
    return experience_preview


@pytest.mark.parametrize("page", VIEWPORTS, indirect=True, ids=VIEWPORT_IDS)
def test_connected_experience(page, browser_route_log):
    from playwright.sync_api import expect

    page.set_default_timeout(5000)
    expect(page.get_by_role("heading", name="Your listening history")).to_be_visible()
    expect(page.get_by_label("Year", exact=True)).to_have_value("all")
    annual = page.get_by_role("group", name="Listening by year, all time")
    busiest = annual.get_by_role("button", name=re.compile(r"^2024:.*busiest year"))
    busiest.press("Enter")
    expect(page.get_by_role("heading", name="Top songs in March 2024")).to_be_visible()
    expect(page.get_by_label("Year", exact=True)).to_be_focused()
    page.get_by_label("Month", exact=True).select_option("7")
    month = page.get_by_role("heading", name="Top songs in July 2024")
    expect(month).to_be_visible()
    song = page.get_by_role("button", name="Signal", exact=False)
    song.scroll_into_view_if_needed()
    song.focus()
    top = page.evaluate("scrollY")
    song.press("Enter")
    expect(page.get_by_role("heading", name="Signal", exact=True)).to_be_focused()
    expect(page.get_by_text("song profile · All loaded history")).to_be_visible()
    expect(page.get_by_text("August 2023", exact=True)).to_be_visible()
    expect(page.get_by_text("From July 2024 in History.")).to_be_visible()
    expect(page.get_by_text("From History", exact=True)).to_be_visible()
    page.get_by_role("button", name="Only this year (2024)").press("Enter")
    toggle = page.get_by_role("button", name="Show all loaded history")
    expect(toggle).to_be_focused()
    expect(page.get_by_text("August 2023", exact=True)).to_have_count(0)
    toggle.press("Enter")
    expect(page.get_by_text("August 2023", exact=True)).to_be_visible()
    page.get_by_role("button", name="Back to where you were").click()
    expect(month).to_be_visible()
    expect(song).to_be_focused()
    assert abs(page.evaluate("scrollY") - top) <= 2
    expect(page.get_by_label("Month", exact=True)).to_have_value("7")
    artist = (
        page.get_by_role("heading", name="Top artists in July 2024")
        .locator("..")
        .get_by_role("button", name=re.compile(r"^Guest Artist"))
    )
    artist.press("Enter")
    expect(page.get_by_text("artist profile · All loaded history")).to_be_visible()
    expect(page.get_by_text("August 2023", exact=True)).to_be_visible()
    page.get_by_role("button", name="Back to where you were").click()
    expect(artist).to_be_focused()
    page.get_by_role("button", name="All time", exact=True).click()
    expect(annual).to_be_visible()

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("link", name="Library").click()
    page.get_by_text("Filters", exact=True).click()
    minimum = page.get_by_label("Minimum distinct songs")
    minimum.fill("2")
    minimum.press("Tab")
    query = page.get_by_role("searchbox", name="Search artists")
    query.fill("guest")
    expect(
        page.get_by_role("heading", name="Matching artists", exact=False)
    ).to_be_visible()
    expect(page.get_by_role("button", name="Host Artist", exact=False)).to_have_count(0)
    result = page.get_by_role("button", name="Guest Artist", exact=False)
    expect(result).to_contain_text("2 songs")
    result.click()
    expect(page.get_by_role("heading", name="Guest Artist", exact=True)).to_be_focused()
    track = page.get_by_role("button", name="Moonlight", exact=False).first
    expect(track).to_contain_text("featured")
    track.click()
    expect(page.get_by_role("heading", name="Moonlight", exact=False)).to_be_focused()
    back = page.get_by_role("button", name="Back to where you were")
    back.click()
    expect(track).to_be_focused()
    back.click()
    expect(result).to_be_focused()
    expect(query).to_have_value("guest")
    expect(minimum).to_have_value("2")

    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not [entry for entry in browser_route_log if entry[2] == "blocked"]


@pytest.mark.parametrize("page", VIEWPORTS, indirect=True, ids=VIEWPORT_IDS)
def test_genre_style_journey(page, browser_route_log):
    """Rock -> Pop Rock -> song -> profile -> Back keeps the style context."""
    from playwright.sync_api import expect

    page.set_default_timeout(5000)
    page.get_by_role("link", name="Taste", exact=True).click()
    # Latest-year ranked landing: 2024 is the newest year in the synthetic history.
    expect(page.get_by_role("heading", name="Your top genres in 2024")).to_be_visible()
    # No giant initial style controls: styles appear only after a genre is chosen.
    expect(page.get_by_role("button", name=re.compile(r"^Pop Rock"))).to_have_count(0)
    expect(page.get_by_role("searchbox", name="Search styles")).to_have_count(0)

    page.get_by_role("button", name=re.compile(r"^Rock")).first.click()
    expect(
        page.get_by_role("heading", name="Styles found in your Rock listening")
    ).to_be_visible()

    pop_rock = page.get_by_role("button", name=re.compile(r"^Pop Rock"))
    expect(pop_rock).to_have_count(0)
    page.get_by_role("searchbox", name="Search styles").fill("pop rock")
    pop_rock.click()
    style_heading = page.get_by_role("heading", name="Pop Rock in your Rock listening")
    expect(style_heading).to_be_visible()
    expect(
        page.get_by_role("heading", name="Songs behind this listening")
    ).to_be_visible()
    page.get_by_text("Songs behind this listening", exact=True).click()
    song = page.get_by_role("button", name=re.compile(rf"^{ROCK_SONG}")).first
    expect(song).to_be_visible()
    song.focus()

    song.click()
    expect(page.get_by_role("heading", name=ROCK_SONG, exact=True)).to_be_focused()
    back = page.get_by_role("button", name="Back to where you were")
    back.click()

    # Style context survives the round trip, and focus returns to the song.
    expect(style_heading).to_be_visible()
    expect(
        page.get_by_role("heading", name="Songs behind this listening")
    ).to_be_visible()
    expect(song).to_be_focused()

    expect(page.get_by_role("heading", name="How it changed")).to_be_visible()
    page.get_by_role("combobox", name="Days").select_option("weekend")
    page.get_by_role("button", name=re.compile(r"^20:00 UTC")).click()
    expect(page.get_by_role("heading", name="20:00 UTC in 2024")).to_be_visible()
    hour_song = page.locator(".taste-hour-detail").get_by_role(
        "button", name=re.compile(rf"^{ROCK_SONG}")
    )
    hour_song.press("Enter")
    why = page.get_by_text("Why is this here?", exact=True)
    expect(why).to_be_visible()
    evidence = page.get_by_role("heading", name=re.compile(rf"^{ROCK_ALBUM}"))
    expect(evidence).not_to_be_visible()
    why.press("Enter")
    expect(evidence).to_be_visible()
    expect(page.get_by_text("Matched to a local Discogs master")).to_be_visible()
    expect(page.get_by_text("Carries the tags selected in Taste")).to_be_visible()
    expect(page.get_by_text("1994 (not an original recording date)")).to_be_visible()
    back.click()
    expect(hour_song).to_be_focused()
    page.get_by_role("button", name="All genres").click()
    page.get_by_role("combobox", name="Year").select_option("2023")
    expect(
        page.get_by_text("No genres are available for your listening in 2023.")
    ).to_be_visible()

    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not [entry for entry in browser_route_log if entry[2] == "blocked"]


@pytest.mark.parametrize("page", VIEWPORTS, indirect=True, ids=VIEWPORT_IDS)
def test_tagged_coverage_journey(page, browser_route_log):
    """2022 coverage: 50% genre tags, lower style tags, estimate toggle, Back to the panel."""
    from playwright.sync_api import expect

    page.set_default_timeout(5000)
    page.get_by_role("link", name="Taste", exact=True).click()
    expect(page.get_by_role("heading", name="Your top genres in 2024")).to_be_visible()
    page.get_by_label("Year", exact=True).select_option("2022")
    expect(page.get_by_role("heading", name="Your top genres in 2022")).to_be_visible()

    page.get_by_text("How much of my music is tagged?", exact=True).click()
    expect(
        page.get_by_text(re.compile(r"50% of time tagged: 3\.5 min of 7 min\."))
    ).to_be_visible()
    expect(
        page.get_by_text(re.compile(r"35\.7% of time tagged: 2\.5 min of 7 min\."))
    ).to_be_visible()
    genres = page.get_by_role("region", name="Genres", exact=True)
    expect(
        genres.get_by_text(
            re.compile(r"No match in the local Discogs masters lookup\s+2 min, 28\.6%")
        )
    ).to_be_visible()
    expect(
        page.get_by_text(
            "0.5 min had multiple possible master matches. That time still counts as tagged if it has tags."
        )
    ).to_be_visible()
    gaps = page.get_by_text("Largest gaps in genre tags", exact=True)
    gaps.click()
    expect(
        gaps.locator("..").get_by_text("Ranked by untagged listening time.")
    ).to_be_visible()

    estimate_heading = page.get_by_role(
        "heading", name="Broad artist estimates (not Discogs)"
    )
    toggle = page.get_by_label("Show broad artist genre estimates")
    expect(toggle).not_to_be_checked()
    expect(estimate_heading).to_be_hidden()
    toggle.check()
    expect(estimate_heading).to_be_visible()

    rock = page.get_by_text("Rock: 1 min, 1 play", exact=False)
    expect(rock).to_be_visible()
    rock.click()
    song = page.get_by_role("button", name=re.compile(r"^Side Road")).first
    expect(song).to_be_visible()
    song.click()
    expect(page.get_by_role("heading", name="Side Road", exact=True)).to_be_focused()
    page.get_by_role("button", name="Back to where you were").click()

    # The estimate panel and its song are restored, with focus back on the song.
    expect(toggle).to_be_checked()
    expect(estimate_heading).to_be_visible()
    expect(rock).to_be_visible()
    expect(song).to_be_focused()

    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not [entry for entry in browser_route_log if entry[2] == "blocked"]


@pytest.mark.parametrize("page", VIEWPORTS, indirect=True, ids=VIEWPORT_IDS)
def test_taste_pop_rock_history_filter_journey(page, browser_route_log):
    """Taste style -> 2024 History filtered by Pop Rock -> song profile -> Back to Taste."""
    from playwright.sync_api import expect

    page.set_default_timeout(5000)
    page.get_by_role("link", name="Taste", exact=True).click()
    expect(page.get_by_role("heading", name="Your top genres in 2024")).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^Rock")).first.click()
    expect(
        page.get_by_role("heading", name="Styles found in your Rock listening")
    ).to_be_visible()
    page.get_by_role("searchbox", name="Search styles").fill("pop rock")
    page.get_by_role("button", name=re.compile(r"^Pop Rock")).click()
    expect(
        page.get_by_role("heading", name="Pop Rock in your Rock listening")
    ).to_be_visible()

    explore = page.get_by_role("button", name="Explore 2024 in History", exact=True)
    expect(page.get_by_role("button", name="Explore 2023 in History")).to_have_count(0)
    explore.press("Enter")

    # History opens for 2024 with the Pop Rock filter visible and clearable.
    scope = page.get_by_text("Filtered by Pop Rock (Rock)", exact=True)
    expect(scope).to_be_visible()
    expect(page.get_by_label("Year", exact=True)).to_have_value("2024")
    page.get_by_label("Month", exact=True).select_option("7")
    expect(page.get_by_text("No qualifying plays in July 2024.")).to_be_visible()
    page.get_by_label("Month", exact=True).select_option("5")
    expect(page.get_by_role("heading", name="Top songs in May 2024")).to_be_visible()

    song = page.get_by_role("button", name=re.compile(rf"^{ROCK_SONG}")).first
    song.focus()
    song.press("Enter")
    expect(page.get_by_role("heading", name=ROCK_SONG, exact=True)).to_be_focused()
    expect(page.get_by_text("song profile · All loaded history")).to_be_visible()

    page.get_by_role("button", name="Back to where you were").click()
    expect(scope).to_be_visible()
    expect(page.get_by_label("Month", exact=True)).to_have_value("5")
    expect(song).to_be_focused()

    page.get_by_role("button", name="Back to Taste").click()
    expect(
        page.get_by_role("heading", name="Pop Rock in your Rock listening")
    ).to_be_visible()
    expect(explore).to_be_focused()

    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not [entry for entry in browser_route_log if entry[2] == "blocked"]


@pytest.mark.parametrize("page", [VIEWPORTS[0]], indirect=True, ids=VIEWPORT_IDS[:1])
def test_pop_rock_history_filter_clears(page):
    """Clear filter removes the Pop Rock constraint and shows the whole 2024 History again."""
    from playwright.sync_api import expect

    page.set_default_timeout(5000)
    page.get_by_role("link", name="Taste", exact=True).click()
    page.get_by_role("button", name=re.compile(r"^Rock")).first.click()
    page.get_by_role("searchbox", name="Search styles").fill("pop rock")
    page.get_by_role("button", name=re.compile(r"^Pop Rock")).click()
    page.get_by_role("button", name="Explore 2024 in History", exact=True).click()
    scope = page.get_by_text("Filtered by Pop Rock (Rock)", exact=True)
    expect(scope).to_be_visible()

    page.get_by_label("Month", exact=True).select_option("7")
    expect(page.get_by_text("No qualifying plays in July 2024.")).to_be_visible()
    page.get_by_role("button", name="Clear filter", exact=True).click()
    expect(scope).to_have_count(0)
    expect(page.get_by_label("Year", exact=True)).to_have_value("2024")
    expect(page.get_by_role("button", name=re.compile(r"^Signal"))).to_be_visible()


@pytest.mark.parametrize("page", [VIEWPORTS[0]], indirect=True, ids=VIEWPORT_IDS[:1])
def test_album_profile_shows_release_era(page):
    from playwright.sync_api import expect

    page.get_by_role("link", name="Library", exact=True).click()
    page.get_by_role("button", name="Albums", exact=True).click()
    page.get_by_role("button", name=re.compile(rf"^{ROCK_ALBUM}")).click()
    expect(
        page.get_by_role("term").filter(has_text="Discogs master year")
    ).to_be_visible()
    expect(page.get_by_text(re.compile(r"1994.*1990s"))).to_be_visible()


@pytest.mark.parametrize("page", [VIEWPORTS[0]], indirect=True, ids=VIEWPORT_IDS[:1])
def test_classic_link_uses_same_local_server(page):
    from playwright.sync_api import expect

    page.get_by_role("link", name="Classic dashboard").click()
    expect(page.get_by_role("navigation", name="Main navigation")).to_be_visible()
    page.get_by_role("button", name="Lookup", exact=True).click()
    expect(page.get_by_role("heading", name="Find an artist")).to_be_visible()
    assert page.url.endswith("/classic/")
    page.go_back()
    expect(page.get_by_role("heading", name="Your listening history")).to_be_visible()
