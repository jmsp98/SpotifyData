"""Synthetic, network-isolated library browsing journeys."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1", reason="Browser tests are opt-in"
)


@pytest.fixture
def library_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_library(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            {
                **template,
                "ts": "2024-07-01T10:00:00Z",
                "master_metadata_track_name": f"Library Song {i:02}",
                "master_metadata_album_artist_name": f"Library Artist {i:02}",
                "master_metadata_album_album_name": "Shared Library Album",
            }
            for i in range(25)
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_library)


@pytest.mark.usefixtures("library_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_library_pagination_search_profiles_and_period(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Library", exact=True).click()
    status = page.locator("#library-status")
    results = page.locator("#library-results")
    expect(status).to_contain_text("Showing 1-20 of 26")
    expect(results.locator("li")).to_have_count(20)
    page.get_by_role("radio", name="Name A to Z").check()
    expect(results.locator("li").first).to_contain_text("Library Artist 00")
    page.get_by_role("button", name="Next page").click()
    expect(status).to_contain_text("Showing 21-26 of 26")
    expect(results).to_contain_text("Library Artist 24")
    search = page.get_by_label("Search library")
    search.fill("Library Artist 24")
    search.press("Enter")
    expect(status).to_contain_text("Showing 1-1 of 1")
    button = results.get_by_role("button", name="View Library Artist 24 in Lookup")
    button.focus()
    page.keyboard.press("Enter")
    expect(
        page.locator("#lookup-content").get_by_role("heading", name="Library Artist 24")
    ).to_be_visible()
    expect(page.locator("#ranking-lookup-heading")).to_be_focused()
    navigation.get_by_role("button", name="Library", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search.fill("Shared Library Album")
    search.press("Enter")
    expect(status).to_contain_text("Showing 1-20 of 25")
    expect(results).to_contain_text("Artist: Library Artist 00")
    expect(results).to_contain_text("Artist: Library Artist 01")
    expect(results.get_by_role("button")).to_have_count(20)
    page.get_by_role("radio", name="Songs").check()
    search.fill("Library Song 24")
    search.press("Enter")
    expect(status).to_contain_text("Showing 1-1 of 1")
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(status).to_contain_text("UTC 2024-01-01 to 2024-12-31")
    results.get_by_role(
        "button", name="View Library Song 24 by Library Artist 24 in Lookup"
    ).click()
    expect(
        page.locator("#lookup-content").get_by_role("heading", name="Library Song 24")
    ).to_be_visible()
    expect(page.locator("#genres-period")).to_contain_text("Year")
    navigation.get_by_role("button", name="Library", exact=True).click()
    search.fill("nothing matches")
    search.press("Enter")
    expect(status).to_contain_text("No matching observed items")
    box = page.locator("#tab-panel-library").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]


@pytest.fixture
def short_album_history(monkeypatch):
    """Add same-title and short-only records without reading local history."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def add_records(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        for artist, track, duration in [
            ("Artist One", "Track One", 60000),
            ("Artist Two", "Track Two", 12000),
        ]:
            records.append(
                {
                    **template,
                    "ts": "2024-07-01T10:00:00Z",
                    "master_metadata_album_album_name": 'Shared "Album" |||',
                    "master_metadata_album_artist_name": artist,
                    "master_metadata_track_name": track,
                    "ms_played": duration,
                }
            )
        records.append(
            {
                **template,
                "ts": "2020-07-01T10:00:00Z",
                "master_metadata_album_album_name": 'Shared "Album" |||',
                "master_metadata_album_artist_name": "Artist One",
                "master_metadata_track_name": "Outside selected year",
                "ms_played": 60000,
            }
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", add_records)


@pytest.fixture
def ranking_handoff_history(monkeypatch):
    """Make the same eligible album's all-time and yearly totals differ."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def add_records(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        for year in (2020, 2024):
            for index in range(5):
                records.append(
                    {
                        **template,
                        "ts": f"{year}-07-01T10:00:00Z",
                        "master_metadata_album_album_name": "Boundary Album",
                        "master_metadata_album_artist_name": "Boundary Artist",
                        "master_metadata_track_name": f"Boundary Track {index}",
                    }
                )
        records.extend(
            {
                **template,
                "ts": "2020-07-02T10:00:00Z",
                "master_metadata_album_album_name": "Boundary Album",
                "master_metadata_album_artist_name": "Boundary Artist",
                "master_metadata_track_name": "Boundary Track 0",
            }
            for _ in range(3)
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", add_records)


@pytest.mark.usefixtures("ranking_handoff_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
@pytest.mark.parametrize(
    "change_during_handoff", [False, True], ids=["selected", "changed"]
)
def test_handoff_never_displays_all_time_rankings_for_year(page, change_during_handoff):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    nav.get_by_role("button", name="Library", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search = page.get_by_label("Search library")
    search.fill("Boundary Album")
    search.press("Enter")
    expect(page.locator("#library-status")).to_contain_text("Showing 1-1 of 1")
    page.evaluate(
        """() => {
            window.albumSnapshots = [];
            const capture = () => {
                const panel = document.querySelector('#tab-panel-albums');
                if (!panel || getComputedStyle(panel).display === 'none') return;
                window.albumSnapshots.push({
                    profile: document.querySelector('#album-profile')?.innerText || '',
                    rankings: document.querySelector('#albums-results')?.innerText || '',
                    year: document.querySelector('#genres-year')?.innerText || ''
                });
            };
            new MutationObserver(capture).observe(document.body, {
                subtree: true, childList: true, attributes: true, characterData: true
            });
        }""",
    )
    changed = []
    if change_during_handoff:

        def change_period(route):
            body = json.loads(route.request.post_data or "{}")
            if any(
                isinstance(item, dict) and item.get("id") == "album-profile-handoff"
                for item in body.get("inputs", [])
            ):
                page.evaluate(
                    "() => window.dash_clientside.set_props('genres-year', {value: 2020})"
                )
                expect(page.locator("#genres-year")).to_contain_text("2020")
                changed.append(True)
            route.continue_()

        page.route("**/_dash-update-component**", change_period)
    page.get_by_role(
        "button", name="View album profile for Boundary Album by Boundary Artist"
    ).click()
    plays = "8" if change_during_handoff else "5"
    expect(page.locator("#album-profile")).to_contain_text(f"{plays} plays")
    expect(page.locator("#albums-results")).to_contain_text(
        "Top 10 Albums in Selected Period"
    )
    expect(page.locator("#albums-results")).to_contain_text("Boundary Album")
    expect(page.locator("#albums-results").locator("tbody tr").first).to_contain_text(
        plays
    )
    assert changed == ([True] if change_during_handoff else [])
    snapshots = page.evaluate("() => window.albumSnapshots")
    assert snapshots
    assert not any(
        "All-Time Top 10 Albums" in item["rankings"] for item in snapshots
    ), snapshots
    assert not any("13 plays" in item["profile"] for item in snapshots), snapshots
    if change_during_handoff:
        assert not any(
            "Boundary Album\tBoundary Artist\t5\t" in item["rankings"]
            for item in snapshots
            if "2020" in item["year"]
        ), snapshots
        assert not any(
            "5 plays" in item["profile"] for item in snapshots if "2020" in item["year"]
        ), snapshots


@pytest.mark.usefixtures("ranking_handoff_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
@pytest.mark.parametrize(
    "delayed_output", ["albums-results-data.data", "album-profile-data.data"]
)
def test_delayed_album_response_does_not_replace_new_period(page, delayed_output):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    nav.get_by_role("button", name="Library", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search = page.get_by_label("Search library")
    search.fill("Boundary Album")
    search.press("Enter")
    expect(page.locator("#library-status")).to_contain_text("Showing 1-1 of 1")
    delayed = []

    def delay_old_ranking(route):
        body = json.loads(route.request.post_data or "{}")
        if body.get("output") == delayed_output and any(
            item.get("id") == "genres-year" and item.get("value") == 2024
            for item in body.get("inputs", [])
            if isinstance(item, dict)
        ):
            response = route.fetch()
            page.evaluate(
                "() => window.dash_clientside.set_props('genres-year', {value: 2020})"
            )
            expect(page.locator("#genres-year")).to_contain_text("2020")
            expect(page.locator("#albums-results")).to_contain_text(
                "Top 10 Albums in Selected Period"
            )
            expect(
                page.locator("#albums-results").locator("tbody tr").first
            ).to_contain_text("8")
            if delayed_output == "album-profile-data.data":
                expect(page.locator("#album-profile")).to_contain_text("8 plays")
            delayed.append(
                response.json()["response"][delayed_output.split(".")[0]]["data"]
            )
            route.fulfill(response=response)
        else:
            route.continue_()

    page.route("**/_dash-update-component**", delay_old_ranking)
    with page.expect_response(
        lambda response: (
            response.request.method == "POST"
            and (response.request.post_data_json or {}).get("output") == delayed_output
            and any(
                isinstance(item, dict)
                and item.get("id") == "genres-year"
                and item.get("value") == 2024
                for item in (response.request.post_data_json or {}).get("inputs", [])
            )
        )
    ):
        page.get_by_role(
            "button", name="View album profile for Boundary Album by Boundary Artist"
        ).click()
    expect(page.locator("#album-profile")).to_contain_text("8 plays")
    expect(page.locator("#albums-results")).to_contain_text(
        "Top 10 Albums in Selected Period"
    )
    expect(page.locator("#albums-results").locator("tbody tr").first).to_contain_text(
        "8"
    )
    assert len(delayed) == 1 and 2024 in delayed[0]["selection"]
    # Dash may discard the old response itself; also deliver the captured payload
    # to the store to exercise the client-side stale-result guard directly.
    page.evaluate(
        """async ({id, data}) => {
            window.dash_clientside.set_props(id, {data});
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }""",
        {"id": delayed_output.split(".")[0], "data": delayed[0]},
    )
    expect(page.locator("#album-profile")).to_contain_text("8 plays")
    expect(page.locator("#albums-results").locator("tbody tr").first).to_contain_text(
        "8"
    )

    page.evaluate(
        """() => {
            window.dash_clientside.set_props('genres-dates', {start_date: '2024-12-31', end_date: '2024-01-01'});
            window.dash_clientside.set_props('genres-period', {value: 'custom'});
        }""",
    )
    expect(page.locator("#albums-results")).to_contain_text("Choose a valid date range")
    expect(page.locator("#album-profile")).to_contain_text("Choose a valid date range")
    expect(page.locator("#albums-results")).not_to_contain_text("Boundary Album")


@pytest.mark.usefixtures("short_album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_library_album_contract_with_preselected_period(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    expect(page.locator("#songs-results")).to_contain_text("Selected Period")

    nav.get_by_role("button", name="Library", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search = page.get_by_label("Search library")
    search.fill('Shared "Album" |||')
    search.press("Enter")
    status = page.locator("#library-status")
    expect(status).to_contain_text("UTC 2024-01-01 to 2024-12-31")
    expect(status).to_contain_text("Showing 1-2 of 2")
    results = page.locator("#library-results")
    heading = page.locator("#album-profile-heading")
    profile = page.locator("#album-profile")

    for artist, track, other in [
        ("Artist One", "Track One", "Track Two"),
        ("Artist Two", "Track Two", "Track One"),
    ]:
        button = results.get_by_role(
            "button", name=f'View album profile for Shared "Album" ||| by {artist}'
        )
        button.focus()
        page.keyboard.press("Enter")
        expect(heading).to_have_text(f'Shared "Album" ||| - {artist}')
        expect(heading).to_be_focused()
        assert page.evaluate(
            "document.activeElement === document.getElementById('album-profile-heading')"
        )
        expect(profile).to_contain_text(track)
        expect(profile).not_to_contain_text(other)
        expect(profile).not_to_contain_text("Outside selected year")
        expect(page.locator("#genres-period")).to_contain_text("Year")
        expect(page.locator("#genres-year")).to_contain_text("2024")
        if artist == "Artist Two":
            expect(profile).to_contain_text("0 plays")
            expect(profile).to_contain_text("12 seconds")
        nav.get_by_role("button", name="Library", exact=True).click()
        expect(status).to_contain_text("Showing 1-2 of 2")

    with page.expect_response(
        lambda response: (
            response.request.method == "POST"
            and any(
                isinstance(item, dict) and item.get("id") == "album-profile-handoff"
                for item in (response.request.post_data_json or {}).get("inputs", [])
            )
        )
    ) as rejected:
        page.evaluate(
            """() => window.dash_clientside.set_props('album-profile-handoff', {data: {
                albumName: 'Shared "Album" |||', artistName: 'Missing Artist', event: 'invalid'
            }})"""
        )
    assert rejected.value.status == 204
    expect(page.locator("#tab-panel-library")).to_be_visible()
    expect(page.locator("#genres-year")).to_contain_text("2024")

    button = results.get_by_role(
        "button", name='View album profile for Shared "Album" ||| by Artist Two'
    )
    button.focus()
    page.keyboard.press("Enter")
    expect(heading).to_have_text('Shared "Album" ||| - Artist Two')
    expect(heading).to_be_focused()
    page.locator("#genres-year").click()
    page.get_by_text("2020", exact=True).click()
    expect(profile).to_contain_text(
        "No included records for this album in the selected period."
    )
    expect(heading).to_have_text('Shared "Album" ||| - Artist Two')
    expect(page.locator("#genres-year")).to_contain_text("2020")


@pytest.mark.usefixtures("short_album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_library_album_handoff_and_short_only_unavailable_profiles(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Library", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    status = page.locator("#library-status")
    expect(status).to_contain_text("UTC 2024-01-01 to 2024-12-31")
    search = page.get_by_label("Search library")
    search.fill("Artist Two")
    search.press("Enter")
    results = page.locator("#library-results")
    expect(results).to_contain_text("Lookup profile unavailable")
    expect(results.get_by_role("button")).to_have_count(0)
    page.get_by_role("radio", name="Songs").check()
    expect(results).to_contain_text("Track Two")
    expect(results).to_contain_text("Lookup profile unavailable")
    expect(results.get_by_role("button")).to_have_count(0)
    page.get_by_role("radio", name="Albums").check()
    expect(results).to_contain_text('Shared "Album" |||')
    button = results.get_by_role(
        "button", name='View album profile for Shared "Album" ||| by Artist Two'
    )
    button.focus()
    page.keyboard.press("Enter")
    heading = page.locator("#album-profile-heading")
    expect(heading).to_have_text('Shared "Album" ||| - Artist Two')
    expect(heading).to_be_focused()
    profile = page.locator("#album-profile")
    expect(profile).to_contain_text("0 plays")
    expect(profile).to_contain_text("12 seconds")
    expect(profile).to_contain_text("Track Two")
    expect(profile).not_to_contain_text("Track One")
    expect(page.locator("#genres-period")).to_contain_text("Year")
    nav.get_by_role("button", name="Library", exact=True).click()
    search.fill('Shared "Album" |||')
    search.press("Enter")
    expect(status).to_contain_text("Showing 1-2 of 2")
    results.get_by_role(
        "button", name='View album profile for Shared "Album" ||| by Artist One'
    ).click()
    expect(heading).to_have_text('Shared "Album" ||| - Artist One')
    expect(heading).to_be_focused()
    assert page.evaluate(
        "document.activeElement === document.getElementById('album-profile-heading')"
    )
    expect(profile).to_contain_text("Track One")
    expect(profile).not_to_contain_text("Track Two")
    assert heading.bounding_box()["x"] >= 0


@pytest.mark.usefixtures("short_album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
@pytest.mark.parametrize("activation", ["keyboard", "pointer"])
def test_album_handoff_does_not_steal_focus_after_user_moves(page, activation):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Library", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search = page.get_by_label("Search library")
    search.fill('Shared "Album" |||')
    search.press("Enter")
    expect(page.locator("#library-status")).to_contain_text("Showing 1-2 of 2")
    button = page.get_by_role(
        "button", name='View album profile for Shared "Album" ||| by Artist One'
    )
    page.route(
        "**/_dash-update-component**",
        lambda route: (
            (page.wait_for_timeout(300), route.continue_())
            if "library-album-open" in (route.request.post_data or "")
            else route.continue_()
        ),
    )
    if activation == "keyboard":
        button.focus()
        page.keyboard.press("Enter")
    else:
        button.click()
    nav.get_by_role("button", name="Library", exact=True).focus()
    heading = page.locator("#album-profile-heading")
    expect(heading).to_be_visible()
    expect(nav.get_by_role("button", name="Library", exact=True)).to_be_focused()
    assert page.evaluate(
        "document.activeElement === document.getElementById('nav-library')"
    )


@pytest.mark.usefixtures("short_album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
@pytest.mark.parametrize("activation", ["keyboard", "pointer"])
def test_library_handoff_uses_period_at_delivery(page, activation):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Library", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    page.get_by_role("radio", name="Albums").check()
    search = page.get_by_label("Search library")
    search.fill('Shared "Album" |||')
    search.press("Enter")
    expect(page.locator("#library-status")).to_contain_text("Showing 1-2 of 2")

    changed = []

    def change_period_before_delivery(route):
        body = json.loads(route.request.post_data or "{}")
        if any(
            isinstance(item, dict) and item.get("id") == "album-profile-handoff"
            for item in body.get("inputs", [])
        ):
            page.evaluate(
                "() => window.dash_clientside.set_props('genres-year', {value: 2020})"
            )
            expect(page.locator("#genres-year")).to_contain_text("2020")
            changed.append(True)
        route.continue_()

    page.route("**/_dash-update-component**", change_period_before_delivery)
    button = page.get_by_role(
        "button", name='View album profile for Shared "Album" ||| by Artist Two'
    )
    if activation == "keyboard":
        button.focus()
        page.keyboard.press("Enter")
    else:
        button.click()
    heading = page.locator("#album-profile-heading")
    expect(heading).to_have_text('Shared "Album" ||| - Artist Two')
    expect(heading).to_be_focused()
    assert page.evaluate(
        "document.activeElement === document.getElementById('album-profile-heading')"
    )
    expect(page.locator("#album-profile")).to_contain_text(
        "No included records for this album in the selected period."
    )
    expect(page.locator("#genres-year")).to_contain_text("2020")
    assert changed == [True]
