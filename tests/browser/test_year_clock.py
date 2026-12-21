"""Synthetic browser checks for the independent UTC year clocks."""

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
def test_year_clocks_keep_independent_controls_and_fit(page) -> None:
    from playwright.sync_api import expect

    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Overview", exact=True).click()
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    navigation.get_by_role("button", name="Your Music in Full", exact=True).click()
    content = page.locator("#music-in-full-content")
    expect(content).to_contain_text("silent days")
    expect(content).to_contain_text("UTC is not necessarily your local time")
    compare = page.locator("#music-in-full-compare")
    compare.click()
    page.get_by_text("All-time Average", exact=True).click()
    expect(content).to_contain_text(
        "Observed contribution span: 31 December 2019 to 01 July 2024 UTC"
    )
    page.wait_for_function(
        """() => [...document.querySelectorAll('#music-in-full-content .js-plotly-plot')]
        .filter(node => node.data?.[0]?.type === 'barpolar').length === 2"""
    )
    clocks = content.locator(".js-plotly-plot").evaluate_all(
        "nodes => nodes.filter(node => node.data?.[0]?.type === 'barpolar').map(node => ({title: node.layout.title.text, width: node.getBoundingClientRect().width, parent: node.parentElement.getBoundingClientRect().width}))"
    )
    assert [clock["title"] for clock in clocks] == [
        "2024 (UTC)",
        "All-Time Average (UTC)",
    ]
    assert all(clock["width"] <= clock["parent"] + 1 for clock in clocks)
    assert all(clock["width"] <= page.viewport_size["width"] for clock in clocks)
    compare.click()
    page.get_by_text("2020", exact=True).click()
    expect(content).to_contain_text(
        "Observed contribution span: 31 December 2019 to 25 January 2020 UTC"
    )
