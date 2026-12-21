"""Synthetic first-visit checks for the platform and shuffle view."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def platform_history(monkeypatch):
    """Give old and recent synthetic records distinct platform and shuffle values."""
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_platforms(pipeline):
        for path in pipeline._data_dir.glob("*.json"):
            records = json.loads(path.read_text(encoding="utf-8"))
            for record in records:
                recent = record["ts"].startswith("2024")
                record["platform"] = "Recent device" if recent else "Old device"
                record["shuffle"] = "false" if recent else True
            path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_platforms)


@pytest.mark.usefixtures("platform_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_platform_first_visit_uses_selected_period(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Genres", exact=True).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    observer = """() => {
        window.platformSnapshots = [];
        new MutationObserver(() => {
            const result = document.querySelector('#platform-results');
            if (result) window.platformSnapshots.push(result.innerText);
        }).observe(document.querySelector('#tab-panel-platform'), {childList: true, subtree: true});
    }"""
    page.evaluate(observer)
    with page.expect_response(
        lambda response: (
            response.url.split("?", 1)[0].endswith("/_dash-update-component")
            and "tab-panel-platform.children"
            in response.request.post_data_json.get("output", "")
        )
    ) as lazy:
        navigation.get_by_role(
            "button", name="Platform and shuffle", exact=True
        ).click()
    results = page.locator("#platform-results")
    expect(results).to_be_visible()
    expect(results.locator("table").nth(0).locator("tbody tr")).to_have_count(1)
    expect(results.locator("table").nth(0).locator("tbody tr td")).to_have_text(
        ["Reported: Recent device", "1", "60"]
    )
    expect(
        results.locator("table").nth(1).locator("tbody tr").nth(2).locator("td")
    ).to_have_text(["Unknown", "1", "60"])
    assert not any(
        "Old device" in snapshot
        for snapshot in page.evaluate("window.platformSnapshots")
    ), page.evaluate("window.platformSnapshots")
    assert "Old device" not in json.dumps(lazy.value.json())
    period.click()
    page.locator("#shared-period-control").get_by_text(
        "All imported history", exact=True
    ).click()
    expect(
        results.locator("table").nth(0).locator("tbody tr").first.locator("td")
    ).to_have_text(["Reported: Old device", "51", "3060"])
    expect(
        results.locator("table").nth(1).locator("tbody tr").first.locator("td")
    ).to_have_text(["On", "51", "3060"])
    navigation.get_by_role("button", name="Lookup", exact=True).click()
    period.click()
    page.get_by_text("Year", exact=True).click()
    navigation.get_by_role("button", name="Platform and shuffle", exact=True).click()
    expect(results.locator("table").nth(0).locator("tbody tr td")).to_have_text(
        ["Reported: Recent device", "1", "60"]
    )
    expect(
        results.locator("table").nth(1).locator("tbody tr").nth(2).locator("td")
    ).to_have_text(["Unknown", "1", "60"])
