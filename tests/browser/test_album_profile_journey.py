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
        records.extend(
            {**template, "master_metadata_track_name": f"Old observed {i}"}
            for i in range(3)
        )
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
    page.get_by_role("searchbox", name="Search observed albums", exact=True).fill(
        "Tiny Album"
    )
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


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_search_has_accessible_name_and_keyboard_filtering(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    search = page.get_by_role("button", name="Search observed albums", exact=False)
    expect(search).to_be_visible(timeout=5000)
    page.get_by_role("button", name="Optional artist artwork").focus()
    for _ in range(20):
        if search.evaluate("node => node === document.activeElement"):
            break
        page.keyboard.press("Tab")
    expect(search).to_be_focused()
    page.keyboard.press("Enter")
    field = page.get_by_role("searchbox", name="Search observed albums", exact=True)
    expect(field).to_be_visible()
    expect(field).to_be_focused()
    page.keyboard.type("Tiny Album")
    expect(page.get_by_role("option", name="Tiny Album - Artist Two")).to_be_visible()
    expect(page.get_by_role("option")).to_have_count(1)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#album-profile-heading")).to_have_text(
        "Tiny Album - Artist Two"
    )
    expect(search).to_be_visible()


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_keyboard_selects_focused_same_title_artist(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    search = page.get_by_role("button", name="Search observed albums", exact=False)
    expect(search).to_be_visible()
    search.focus()
    page.keyboard.press("Enter")
    field = page.get_by_role("searchbox", name="Search observed albums", exact=True)
    expect(field).to_be_focused()
    page.keyboard.type("Shared Album")
    expect(page.get_by_role("option")).to_have_count(2)
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("radio", name="Shared Album - Artist One")).to_be_focused()
    page.keyboard.press("ArrowDown")
    selected = page.get_by_role("radio", name="Shared Album - Artist Two")
    expect(selected).to_be_focused(timeout=3000)
    page.keyboard.press("ArrowUp")
    expect(page.get_by_role("radio", name="Shared Album - Artist One")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(selected).to_be_focused()
    expect(
        page.get_by_role("radio", name="Shared Album - Artist One")
    ).not_to_be_checked()
    expect(selected).not_to_be_checked()
    expect(page.locator("#album-profile-heading")).to_have_count(0)
    page.keyboard.press("Enter")
    expect(page.locator("#album-profile-heading")).to_have_text(
        "Shared Album - Artist Two"
    )
    expect(search).to_be_focused()
    expect(search).to_have_accessible_name(
        "Search observed albums Shared Album - Artist Two"
    )


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_modified_and_composing_keys_are_not_intercepted(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    search = page.get_by_role("button", name="Search observed albums", exact=False)
    expect(search).to_be_visible()
    search.focus()
    page.keyboard.press("Enter")
    field = page.get_by_role("searchbox", name="Search observed albums", exact=True)
    expect(field).to_be_focused()
    page.keyboard.type("Shared Album")
    expect(page.get_by_role("option")).to_have_count(2)

    def probe(target, key, flags):
        return target.evaluate(
            """(target, {key, flags}) => {
                let reached = false, prevented = null;
                target.addEventListener('keydown', event => {
                    reached = true;
                    prevented = event.defaultPrevented;
                    event.stopImmediatePropagation();
                }, {capture: true, once: true});
                const event = new KeyboardEvent('keydown', {
                    key, bubbles: true, cancelable: true, ...flags
                });
                const accepted = target.dispatchEvent(event);
                return {reached, prevented, accepted, focused: document.activeElement === target};
            }""",
            {"key": key, "flags": flags},
        )

    for key in ("ArrowDown", "ArrowUp", "Enter", " "):
        for flag in ("altKey", "ctrlKey", "metaKey", "shiftKey", "isComposing"):
            assert probe(field, key, {flag: True}) == {
                "reached": True,
                "prevented": False,
                "accepted": True,
                "focused": True,
            }
    page.keyboard.press("ArrowDown")
    first = page.get_by_role("radio", name="Shared Album - Artist One")
    expect(first).to_be_focused()
    for key in ("ArrowDown", "ArrowUp", "Enter", " "):
        for flag in ("altKey", "ctrlKey", "metaKey", "shiftKey", "isComposing"):
            assert probe(first, key, {flag: True}) == {
                "reached": True,
                "prevented": False,
                "accepted": True,
                "focused": True,
            }
    page.keyboard.press("Escape")
    expect(search).to_be_focused()
    period = page.locator("#genres-period")
    period.focus()
    assert probe(period, "ArrowDown", {}) == {
        "reached": True,
        "prevented": False,
        "accepted": True,
        "focused": True,
    }
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_keyboard_filter_no_results_escape_and_other_dropdowns(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    search = page.get_by_role("button", name="Search observed albums", exact=False)
    expect(search).to_be_visible()
    search.focus()
    page.keyboard.press("Enter")
    field = page.get_by_role("searchbox", name="Search observed albums", exact=True)
    expect(field).to_be_focused()
    page.keyboard.type("No matching album")
    expect(page.get_by_role("option")).to_have_count(0)
    page.keyboard.press("ArrowDown")
    expect(field).to_be_focused()
    page.keyboard.press("Escape")
    expect(search).to_be_focused()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_stale_album_payloads_do_not_replace_current_results(page):
    from playwright.sync_api import expect

    payloads = {}

    def capture_payload(response):
        request = response.request
        if request.method != "POST" or response.status != 200:
            return
        body = request.post_data_json or {}
        output = body.get("output")
        if output in ("albums-results-data.data", "album-profile-data.data"):
            payloads[output] = response.json()["response"][output.split(".")[0]]["data"]

    page.on("response", capture_payload)
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Songs", exact=True).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    page.evaluate(
        """() => {
        window.albumSnapshots = [];
        const capture = () => {
            const panel = document.querySelector('#tab-panel-albums');
            if (panel && getComputedStyle(panel).display !== 'none')
                window.albumSnapshots.push({rankings: document.querySelector('#albums-results')?.innerText || '', profile: document.querySelector('#album-profile')?.innerText || ''});
        };
        new MutationObserver(capture).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true});
        window.dash_clientside.set_props('album-profile-handoff', {data: {albumName: 'Shared Album', artistName: 'Artist Two', event: 'race'}});
    }"""
    )
    expect(page.locator("#album-profile")).to_contain_text("5 plays")
    expect(page.locator("#albums-results")).to_contain_text(
        "Top 10 Albums in Selected Period"
    )
    snapshots = page.evaluate("window.albumSnapshots")
    assert snapshots
    assert not any("All-Time Top 10 Albums" in item["rankings"] for item in snapshots)
    assert set(payloads) == {"albums-results-data.data", "album-profile-data.data"}
    for output, current in payloads.items():
        for index in [0, 1, 4] if output.startswith("albums-") else [0, 1, 2, 5]:
            old = {
                **current,
                "selection": list(current["selection"]),
                "children": "STALE PAYLOAD",
            }
            old["selection"][index] = "old-value"
            page.evaluate(
                """async ({id, data}) => {
                window.dash_clientside.set_props(id, {data});
                await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            }""",
                {"id": output.split(".")[0], "data": old},
            )
            expect(page.locator("#albums-results")).to_contain_text(
                "Top 10 Albums in Selected Period"
            )
            expect(page.locator("#album-profile")).to_contain_text("5 plays")
            assert "STALE PAYLOAD" not in page.locator("#tab-panel-albums").inner_text()
    snapshots = page.evaluate("window.albumSnapshots")
    assert not any(
        "STALE PAYLOAD" in item["rankings"] or "STALE PAYLOAD" in item["profile"]
        for item in snapshots
    )
    page.evaluate(
        """() => {
        window.dash_clientside.set_props('genres-dates', {start_date: '2024-12-31', end_date: '2024-01-01'});
        window.dash_clientside.set_props('genres-period', {value: 'custom'});
    }"""
    )
    expect(page.locator("#albums-results")).to_contain_text("Choose a valid date range")
    expect(page.locator("#album-profile")).to_contain_text("Choose a valid date range")


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize("page", [{"width": 1440, "height": 900}], indirect=True)
def test_year_ranking_explains_shared_period_scope(page):
    from playwright.sync_api import expect

    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Albums", exact=True
    ).click()
    ranking = page.locator("#albums-results")
    expect(ranking).to_contain_text("All-Time Top 10 Albums")
    ranking.get_by_role("button", name="2020", exact=True).click()
    row = ranking.locator('[id*="albums-year-panel"]:visible').get_by_role(
        "button",
        name="View album profile for Synthetic Album by Synthetic Artist, from 2020 ranking, using the current shared period",
    )
    expect(row.locator("xpath=ancestor::tr")).to_contain_text("54")
    row.click()
    expect(page.locator("#album-profile")).to_contain_text("55 plays")
    expect(page.locator("#album-profile-context")).to_contain_text("2020 ranking")
    expect(page.locator("#album-profile-context")).to_contain_text(
        "current shared period"
    )
    expect(page.locator("#genres-period")).to_contain_text("All imported history")


@pytest.mark.usefixtures("album_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_cross_tab_handoff_preserves_identity_period_and_focus(page):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Songs", exact=True
    ).click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#songs-results")).to_contain_text(
        "Top 10 Songs in Selected Period"
    )
    page.evaluate(
        """() => {
        const button = document.createElement('button');
        button.textContent = 'Synthetic Library handoff';
        button.className = 'album-profile-handoff-button';
        document.querySelector('#tab-panel-songs').prepend(button);
        button.focus();
        window.dash_clientside.set_props('album-profile-handoff', {data: {
            albumName: 'Shared Album', artistName: 'Artist Two', event: 'first'
        }});
    }"""
    )
    heading = page.locator("#album-profile-heading")
    expect(heading).to_have_text("Shared Album - Artist Two")
    expect(heading).to_be_focused()
    expect(
        page.get_by_role("button", name="Search observed albums", exact=False)
    ).to_be_visible()
    expect(page.locator("#album-profile")).to_contain_text("5 plays")
    expect(page.locator("#album-profile")).not_to_contain_text("Artist One track")
    expect(page.locator("#genres-period")).to_contain_text("Year")
    expect(page.locator("#genres-year")).to_contain_text("2024")
    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    page.evaluate(
        """() => window.dash_clientside.set_props('album-profile-handoff', {data: {
        albumName: 'Shared Album', artistName: 'Missing Artist', event: 'invalid'
    }})"""
    )
    expect(page.locator("#tab-panel-songs")).to_be_visible()
    page.evaluate(
        """() => {
        document.querySelector('.album-profile-handoff-button').focus();
        window.dash_clientside.set_props('album-profile-handoff', {data: {
            albumName: 'Shared Album', artistName: 'Artist Two', event: 'second'
        }});
    }"""
    )
    expect(heading).to_have_text("Shared Album - Artist Two")
    expect(heading).to_be_focused()
    expect(page.locator("#genres-year")).to_contain_text("2024")
