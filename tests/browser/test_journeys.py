"""User journeys against generated listening history, not personal data."""

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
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
    page.get_by_text("All time", exact=True).click()
    expect(note).to_be_empty()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    expect(page.locator("#shared-period-control")).not_to_be_visible()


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
    for song, count in [
        ("Synthetic Sunrise", 26),
        ("Synthetic Sunrise", 26),
        ("Synthetic Moonlight", 25),
        ("Synthetic Sunrise", 26),
    ]:
        songs.get_by_role("button", name=song, exact=False).click()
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
