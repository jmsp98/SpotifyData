"""Synthetic browser journey for the independent year-on-year panel."""

import json
import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def comparison_history(monkeypatch):
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_comparison_history(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        template = records[0]
        records.extend(
            [
                {
                    **template,
                    "ts": date,
                    "master_metadata_track_name": song,
                }
                for date, song in (
                    ("2023-02-01T12:00:00Z", "Synthetic Recent"),
                    ("2023-02-02T12:00:00Z", "Synthetic Recent"),
                    ("2023-02-03T12:00:00Z", "Synthetic Other"),
                )
            ]
        )
        records.extend(
            {
                **template,
                "ts": "2021-06-01T12:00:00Z",
                "master_metadata_track_name": f"ZZZ Synthetic {number:03d}",
            }
            for number in range(60)
        )
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(RunPipeline, "run", run_with_comparison_history)


@pytest.mark.usefixtures("comparison_history")
@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_year_comparison_is_independent_of_legacy_compare(page):
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Your Music in Full", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()

    kind = page.locator("#year-comparison-kind")
    item = page.locator("#year-comparison-item")
    result = page.locator("#year-comparison-result")
    expect(result).to_have_text(
        "Select an artist or song to compare consecutive years."
    )
    item.click()
    page.get_by_role("option", name="Synthetic Artist", exact=True).click()
    rows = result.locator("tbody tr")
    expect(rows.nth(0).locator("td")).to_have_text(
        ["Selected: 2024 (partial observed span)", "1", "1", "100.0%", "#1"]
    )
    expect(rows.nth(1).locator("td")).to_have_text(
        ["Previous: 2023 (within observed span)", "3", "3", "100.0%", "#1"]
    )
    expect(result).to_contain_text("all artist credits on qualifying plays")

    kind.click()
    page.get_by_role("option", name="Song", exact=True).click()
    expect(result).to_have_text(
        "Select an artist or song to compare consecutive years."
    )
    item.click()
    page.get_by_role(
        "option", name="Synthetic Recent - Synthetic Artist", exact=True
    ).click()
    expect(rows.nth(0).locator("td")).to_have_text(
        ["Selected: 2024 (partial observed span)", "1", "1", "100.0%", "#1"]
    )
    expect(rows.nth(1).locator("td")).to_have_text(
        ["Previous: 2023 (within observed span)", "2", "3", "66.7%", "#1"]
    )
    expect(result).to_contain_text("all qualifying song plays")
    expect(result).to_contain_text(
        "First observation in imported history (UTC): 1 February 2023"
    )
    expect(result).to_contain_text(
        "Observed rank movement: Unchanged (#1 to #1) "
        "(observed imported-history ranks; coverage not verified)."
    )
    expect(result).to_contain_text(
        "Movement compares observed ranks, not verified complete years"
    )
    expect(result).to_contain_text(
        "matching the boundary dates does not prove complete coverage or rule out gaps"
    )

    comparison_text = result.inner_text()
    compare = page.locator("#music-in-full-compare")
    content = page.locator("#music-in-full-content")
    compare.click()
    page.get_by_role("option", name="2020", exact=True).click()
    expect(content).to_contain_text("2020 (UTC)")
    expect(result).to_have_text(comparison_text, use_inner_text=True)
    compare.click()
    page.get_by_role("option", name="All-time Average", exact=True).click()
    expect(content).to_contain_text("All-Time Average (UTC)")
    expect(result).to_have_text(comparison_text, use_inner_text=True)

    page.locator("#music-in-full-year").click()
    page.get_by_role("option", name="2023", exact=True).click()
    expect(rows.nth(0).locator("td")).to_have_text(
        ["Selected: 2023 (within observed span)", "2", "3", "66.7%", "#1"]
    )
    expect(rows.nth(1).locator("td")).to_have_text(
        [
            "Previous: 2022 (within observed span)",
            "0",
            "0",
            "Unavailable (no plays)",
            "Not ranked in imported history",
        ]
    )
    expect(result).to_contain_text("Observed rank movement: Unavailable")
    item.click()
    page.get_by_role("dialog").get_by_role("searchbox").fill("059")
    page.get_by_role(
        "option", name="ZZZ Synthetic 059 - Synthetic Artist", exact=True
    ).click()
    expect(result).to_contain_text(
        "First observation in imported history (UTC): 1 June 2021"
    )
