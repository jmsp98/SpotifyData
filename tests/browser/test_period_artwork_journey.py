"""Offline browser journeys for separately authorised period artwork."""

import base64
import io
import json
import os
from concurrent.futures import Future

import pytest
from PIL import Image

from src.artwork import Artwork
from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1",
    reason="Set RUN_BROWSER_TESTS=1 and install the browser group to opt in",
)

_image_buffer = io.BytesIO()
Image.new("RGB", (1, 1), "purple").save(_image_buffer, format="PNG")
_IMAGE = _image_buffer.getvalue()


class _ArtworkService:
    """Record authorised requests without accessing files or the network."""

    def __init__(self) -> None:
        self.consent = False
        self.consent_recovery_required = False
        self.cache_failed = False
        self.consent_generation = 0
        self.calls = []
        self.futures = []

    def set_consent(self, enabled: bool) -> None:
        if not enabled:
            self.consent_generation += 1
        self.consent = enabled

    def fetch_artist(self, name: str) -> Future:
        self.calls.append(f"unexpected all-time request: {name}")
        raise AssertionError(f"Unexpected all-time artwork request: {name}")

    def fetch_artist_for_generation(self, name: str, generation: int) -> Future:
        self.calls.append(name)
        assert self.consent and generation == self.consent_generation
        future = Future()
        self.futures.append(future)
        return future


@pytest.fixture
def artwork_service(monkeypatch: pytest.MonkeyPatch) -> _ArtworkService:
    """Inject a fake service and distinguish artists across the generated years."""
    service = _ArtworkService()
    initialise = DashboardApp.__init__
    run = RunPipeline.run

    def initialise_with_artwork(dashboard, data, artwork_service=None):
        initialise(dashboard, data, artwork_service=service)

    def run_with_artists(pipeline):
        path = pipeline._data_dir / "Streaming_History_Audio_a.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        for record in records:
            if record["ts"].startswith("2024"):
                record["master_metadata_album_artist_name"] = "Synthetic Recent Artist"
        path.write_text(json.dumps(records), encoding="utf-8")
        return run(pipeline)

    monkeypatch.setattr(DashboardApp, "__init__", initialise_with_artwork)
    monkeypatch.setattr(RunPipeline, "run", run_with_artists)
    return service


@pytest.fixture
def artwork_page(artwork_service, page):
    """Ensure the service is installed before the dashboard fixture starts."""
    return page


@pytest.mark.parametrize(
    "page",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    indirect=True,
    ids=["desktop", "mobile"],
)
def test_period_artwork_requires_fresh_preview_consent(
    artwork_service, artwork_page, dashboard_url
) -> None:
    from playwright.sync_api import expect

    page = artwork_page
    navigation = page.get_by_role("navigation", name="Main navigation")
    if page.viewport_size["width"] == 390:
        page.get_by_role("button", name="Collapse sidebar").click()
    navigation.get_by_role("button", name="Overview", exact=True).click()
    period = page.locator("#genres-period")
    period.click()
    page.get_by_text("Year", exact=True).click()
    expect(page.locator("#genres-year")).to_contain_text("2024")
    expect(page.locator("#overview-content")).to_contain_text("Synthetic Recent")

    toggle = page.get_by_role("button", name="Optional artist artwork")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    load = page.get_by_role("button", name="Send these artist names and load artwork")
    preview = page.get_by_role("button", name="Preview selected period")
    gallery = page.locator("#artwork-period-gallery")
    expect(load).to_be_disabled()
    preview.click()
    expect(gallery).to_contain_text("Artwork is off")
    assert not artwork_service.calls

    page.get_by_role("button", name="Allow artist artwork").click()
    expect(page.locator("#artwork-status")).to_contain_text("Artwork is on")
    assert not artwork_service.calls
    preview.click()
    expect(gallery).to_contain_text("Overview top artists: Year 2024")
    expect(gallery).to_contain_text("Synthetic Recent Artist")
    expect(gallery).not_to_contain_text("Synthetic Artist")
    expect(gallery).to_contain_text("No names have been sent for this preview")
    expect(load).to_be_enabled()
    assert not artwork_service.calls

    load.click()
    expect(load).to_be_disabled()
    expect(gallery).to_contain_text("Artwork placeholder")
    assert artwork_service.calls == ["Synthetic Recent Artist"]
    artwork_service.futures[0].set_result(Artwork(_IMAGE, "image/png"))
    image = gallery.get_by_role("img", name="Artwork for Synthetic Recent Artist")
    expect(image).to_be_visible(timeout=10000)
    expect(image).to_have_attribute(
        "src", "data:image/png;base64," + base64.b64encode(_IMAGE).decode()
    )
    expect(
        gallery.get_by_role("link", name="Artwork from TheAudioDB")
    ).to_have_attribute("href", "https://www.theaudiodb.com/")

    # A new context has its own cookies and memory stores, despite shared consent.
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
        if page.viewport_size["width"] == 390:
            other.get_by_role("button", name="Collapse sidebar").click()
        other.get_by_role("navigation", name="Main navigation").get_by_role(
            "button", name="Overview", exact=True
        ).click()
        other.locator("#genres-period").click()
        other.get_by_text("Year", exact=True).click()
        expect(other.locator("#overview-content")).to_contain_text("Synthetic Recent")
        other.get_by_role("button", name="Optional artist artwork").click()
        expect(other.locator("#artwork-load-preview")).to_be_disabled()
        expect(other.locator("#artwork-period-gallery img")).to_have_count(0)
        expect(other.locator("#artwork-period-gallery")).not_to_contain_text(
            "Synthetic Recent Artist"
        )
        other.get_by_role("button", name="Preview selected period").click()
        expect(other.locator("#artwork-period-gallery")).to_contain_text(
            "No names have been sent for this preview"
        )
        expect(other.locator("#artwork-period-gallery")).to_contain_text(
            "Synthetic Recent Artist"
        )
        expect(other.locator("#artwork-load-preview")).to_be_enabled()
        expect(image).to_be_visible()
        assert artwork_service.calls == ["Synthetic Recent Artist"]
        assert not other_errors
    finally:
        other_context.close()

    page.locator("#genres-year").click()
    page.get_by_text("2020", exact=True).click()
    expect(page.locator("#overview-content")).to_contain_text("Synthetic Sunrise")
    expect(gallery).not_to_contain_text("Synthetic Recent Artist")
    expect(gallery.locator("img")).to_have_count(0)
    expect(load).to_be_disabled()
    assert artwork_service.calls == ["Synthetic Recent Artist"]
    preview.click()
    expect(gallery).to_contain_text("Overview top artists: Year 2020")
    expect(gallery).to_contain_text("Synthetic Artist")
    expect(gallery).to_contain_text("No names have been sent for this preview")
    expect(load).to_be_enabled()
    assert artwork_service.calls == ["Synthetic Recent Artist"]
    load.click()
    expect(load).to_be_disabled()
    expect(gallery).to_contain_text("Artwork placeholder")
    assert artwork_service.calls == ["Synthetic Recent Artist", "Synthetic Artist"]
    artwork_service.futures[1].set_result(Artwork(_IMAGE, "image/png"))
    expect(
        gallery.get_by_role("img", name="Artwork for Synthetic Artist")
    ).to_be_visible(timeout=10000)

    page.get_by_role("button", name="Turn off and delete artwork").click()
    expect(page.locator("#artwork-status")).to_contain_text("Artwork is off")
    expect(gallery.locator("img")).to_have_count(0)
    expect(load).to_be_disabled()
    assert not artwork_service.consent
    page.get_by_role("button", name="Allow artist artwork").click()
    expect(page.locator("#artwork-status")).to_contain_text("Artwork is on")
    expect(load).to_be_disabled()
    assert artwork_service.calls == ["Synthetic Recent Artist", "Synthetic Artist"]
    preview.click()
    expect(gallery).to_contain_text("No names have been sent for this preview")
    expect(load).to_be_enabled()
    assert artwork_service.calls == ["Synthetic Recent Artist", "Synthetic Artist"]
    load.click()
    expect(load).to_be_disabled()
    expect(gallery).to_contain_text("Artwork placeholder")
    assert artwork_service.calls == [
        "Synthetic Recent Artist",
        "Synthetic Artist",
        "Synthetic Artist",
    ]
