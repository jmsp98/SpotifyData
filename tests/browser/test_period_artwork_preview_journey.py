"""Opt-in synthetic browser journey for the local artwork preview."""

import json
import os

import dash_bootstrap_components as dbc
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)


@pytest.fixture
def preview_history_and_service(monkeypatch):
    """Use distinct synthetic artists and forbid artwork fetches or consent changes."""
    from src.dashboard.app import DashboardApp
    from src.pipeline.runner import RunPipeline

    run = RunPipeline.run

    def run_with_artists(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        for record in records:
            if record["ts"].startswith("2024"):
                record["master_metadata_album_artist_name"] = "Synthetic Recent Artist"
        long_name_record = dict(
            next(record for record in records if record["ts"].startswith("2024-07-01"))
        )
        long_name_record["master_metadata_album_artist_name"] = (
            "Synthetic" + "LongName" * 40
        )
        records.append(long_name_record)
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    class Service:
        consent = False
        consent_recovery_required = False
        cache_failed = False

        def __init__(self):
            self.attempts = []

        def fetch_artist(self, name):
            self.attempts.append(("fetch", name))
            raise AssertionError("Unexpected artwork fetch")

        def set_consent(self, enabled):
            self.attempts.append(("consent", enabled))
            raise AssertionError("Unexpected consent change")

    service = Service()
    initialise = DashboardApp.__init__

    def init_with_service(dashboard, data, artwork_service=None):
        assert (
            artwork_service is None
        ), "Browser fixture unexpectedly supplied a service"
        initialise(dashboard, data, artwork_service=service)

    monkeypatch.setattr(RunPipeline, "run", run_with_artists)
    monkeypatch.setattr(DashboardApp, "__init__", init_with_service)
    return service


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_period_preview_toggle_and_selection(
    preview_history_and_service,
    page,
    dashboard_url,
    browser_route_log,
    browser_request_log,
):
    from playwright.sync_api import expect

    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation = page.get_by_role("navigation", name="Main navigation")
    navigation.get_by_role("button", name="Overview", exact=True).click()
    button = page.get_by_role("button", name="Preview artists for period artwork")
    expect(button).to_have_attribute("aria-expanded", "false")
    button.focus()
    page.keyboard.press("Enter")
    expect(button).to_have_attribute("aria-expanded", "true")
    preview = page.locator("#period-artwork-preview")
    expect(preview).to_contain_text("Choose a year or custom dates")
    expect(preview).to_contain_text("no permission is changed")
    page.locator("#genres-period").click()
    page.get_by_text("Year", exact=True).click()
    expect(preview).to_contain_text("2024-01-01 to 2024-12-31")
    expect(preview).to_contain_text("Synthetic Recent Artist")
    expect(preview).to_contain_text("Up to 10 top artists")
    expect(preview).to_contain_text("artists tied at the cutoff may be omitted")
    page.locator("#genres-year").click()
    page.get_by_text("2020", exact=True).click()
    expect(preview).to_contain_text("2020-01-01 to 2020-12-31")
    expect(preview).to_contain_text("Synthetic Artist")
    expect(preview).not_to_contain_text("Synthetic Recent Artist")
    page.locator("#genres-period").click()
    page.get_by_text("Custom dates", exact=True).click()
    page.evaluate(
        """() => window.dash_clientside.set_props('genres-dates', {
            start_date: '2024-07-01', end_date: '2024-07-01'
        })"""
    )
    expect(preview).to_contain_text("2024-07-01 to 2024-07-01")
    expect(preview).to_contain_text("Synthetic Recent Artist")
    long_name = preview.get_by_text("Synthetic" + "LongName" * 40, exact=True)
    expect(long_name).to_be_visible()
    assert long_name.evaluate(
        "element => element.getBoundingClientRect().right <= document.documentElement.clientWidth"
    )
    assert long_name.evaluate("element => element.scrollWidth <= element.clientWidth")
    if page.viewport_size["width"] == 390:
        for container in (preview, page.locator("#period-artwork-preview-section")):
            assert container.evaluate(
                "element => element.scrollWidth <= element.clientWidth"
            )
            assert container.evaluate(
                """element => {
                    const bounds = element.getBoundingClientRect();
                    return bounds.left >= 0 &&
                        bounds.right <= document.documentElement.clientWidth;
                }"""
            )
    button.click()
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(preview).to_be_empty()
    button.click()
    expect(preview).to_contain_text("Synthetic Recent Artist")
    navigation.get_by_role("button", name="Songs", exact=True).click()
    expect(button).to_be_hidden()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(preview).to_contain_text("Synthetic Recent Artist")
    assert preview_history_and_service.attempts == []
    expected_static = {dbc.themes.DARKLY, dbc.icons.BOOTSTRAP}
    assert browser_route_log
    assert browser_request_log
    assert expected_static <= {
        url
        for url, kind, decision in browser_route_log
        if kind == "stylesheet" and decision == "blocked"
    }
    for url, kind, decision in browser_route_log:
        if url.startswith(f"{dashboard_url}/"):
            assert decision == "continued", url
        else:
            assert (url, kind, decision) in {
                (static, "stylesheet", "blocked") for static in expected_static
            }, (url, kind, decision)
    for url, kind in browser_request_log:
        if not url.startswith(f"{dashboard_url}/"):
            assert (url, kind, "blocked") in browser_route_log, (url, kind)
