"""Offline dashboard artwork tests using a synthetic service."""

from concurrent.futures import Future

import pytest

from src.artwork import Artwork
from src.dashboard.app import DashboardApp


class ArtworkServiceStub:
    def __init__(self):
        self.consent = False
        self.consent_recovery_required = False
        self.cache_failed = False
        self.calls = []
        self.future = Future()

    def set_consent(self, enabled):
        self.consent = enabled
        self.consent_recovery_required = False

    def fetch_artist(self, artist):
        self.calls.append(artist)
        return self.future


def update(
    client,
    changed,
    *,
    active="artists",
    enable=0,
    disable=0,
    is_open=True,
    headers=None,
    status=200,
    signature=None,
    last_status=None,
):
    response = client.post(
        "/_dash-update-component",
        headers=headers
        or {"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050"},
        json={
            "output": "..artwork-status.children...artwork-gallery.children...artwork-gallery-signature.data..",
            "outputs": [
                {"id": "artwork-status", "property": "children"},
                {"id": "artwork-gallery", "property": "children"},
                {"id": "artwork-gallery-signature", "property": "data"},
            ],
            "inputs": [
                {"id": "artwork-enable", "property": "n_clicks", "value": enable},
                {"id": "artwork-disable", "property": "n_clicks", "value": disable},
                {"id": "artwork-poll", "property": "n_intervals", "value": 0},
                {"id": "active-tab", "property": "data", "value": active},
                {
                    "id": "artwork-toggle",
                    "property": "n_clicks",
                    "value": 1 if is_open else 0,
                },
            ],
            "state": [
                {
                    "id": "artwork-gallery-signature",
                    "property": "data",
                    "value": signature,
                },
                {"id": "artwork-status", "property": "children", "value": last_status},
            ],
            "changedPropIds": [changed],
        },
    )
    assert response.status_code == status, response.data
    if status != 200:
        return response
    return response.get_json()["response"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "attacker.test:8050", "Origin": "http://attacker.test:8050"},
        {"Host": "127.0.0.1:8050", "Origin": "http://attacker.test:8050"},
        {"Host": "127.0.0.1:8051", "Origin": "http://127.0.0.1:8051"},
        {"Host": "127.0.0.1:8050"},
        {"Host": "127.0.0.1:8050", "Origin": "null"},
        {"Host": "127.0.0.1:8050", "Origin": "https://127.0.0.1:8050"},
        {"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050.attacker.test"},
        {
            "Host": "attacker.test:8050",
            "Origin": "http://attacker.test:8050",
            "X-Forwarded-Host": "127.0.0.1:8050",
        },
        {
            "Host": "127.0.0.1:8050",
            "Origin": "http://127.0.0.1:8050",
            "Sec-Fetch-Site": "cross-site",
        },
    ],
)
def test_untrusted_requests_cannot_enable_consent_or_fetch(pipeline_data, headers):
    service = ArtworkServiceStub()
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    update(client, "artwork-enable.n_clicks", enable=1, headers=headers, status=403)
    assert not service.consent
    assert not service.calls
    service.consent = True
    update(client, "artwork-poll.n_intervals", headers=headers, status=403)
    assert not service.calls


def test_real_toggle_callback_opens_and_closes_gallery(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    layout = client.get("/_dash-layout")
    assert layout.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in layout.headers["Content-Security-Policy"]
    assert '"id":"artwork-toggle"' in layout.get_data(as_text=True)

    def toggle(clicks):
        result = client.post(
            "/_dash-update-component",
            json={
                "output": "..artwork-controls.style...artwork-toggle.aria-expanded..",
                "outputs": [
                    {"id": "artwork-controls", "property": "style"},
                    {"id": "artwork-toggle", "property": "aria-expanded"},
                ],
                "inputs": [
                    {"id": "artwork-toggle", "property": "n_clicks", "value": clicks}
                ],
                "state": [],
                "changedPropIds": ["artwork-toggle.n_clicks"],
            },
        )
        assert result.status_code == 200
        return result.get_json()["response"]

    assert toggle(1)["artwork-controls"]["style"]["display"] == "block"
    assert "placeholder" in str(update(client, "artwork-toggle.n_clicks")).lower()
    assert service.calls
    assert toggle(2)["artwork-controls"]["style"]["display"] == "none"
    before = len(service.calls)
    update(client, "artwork-toggle.n_clicks", is_open=False)
    assert len(service.calls) == before


def test_real_service_consent_only_changes_for_trusted_callback(
    pipeline_data, tmp_path
):
    from src.artwork import ArtworkService

    service = ArtworkService(tmp_path / "artwork")
    try:
        client = DashboardApp(
            pipeline_data, artwork_service=service
        ).server.test_client()
        update(
            client,
            "artwork-enable.n_clicks",
            active="home",
            enable=1,
            headers={
                "Host": "attacker.test:8050",
                "Origin": "http://attacker.test:8050",
            },
            status=403,
        )
        assert not service.consent
        assert not (tmp_path / "artwork" / "consent.json").exists()
        update(client, "artwork-enable.n_clicks", active="home", enable=1)
        assert service.consent
        assert (tmp_path / "artwork" / "consent.json").read_text() == "true"
        update(client, "artwork-disable.n_clicks", active="home", enable=1, disable=1)
        assert not service.consent
    finally:
        service.close()


@pytest.mark.parametrize(
    "host,allowed",
    [("192.0.2.4", "192.0.2.4"), ("127.0.0.1", "127.0.0.1"), ("::1", "[::1]")],
)
def test_explicit_bind_sets_artwork_authority(
    pipeline_data, monkeypatch, host, allowed
):
    service = ArtworkServiceStub()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    monkeypatch.setattr(dashboard._app, "run", lambda **kwargs: None)
    dashboard.run(host=host, port=8051)
    client = dashboard.server.test_client()
    update(
        client,
        "artwork-enable.n_clicks",
        enable=1,
        headers={"Host": f"{allowed}:8051", "Origin": f"http://{allowed}:8051"},
    )
    assert service.consent
    service.consent = False
    update(
        client,
        "artwork-enable.n_clicks",
        enable=1,
        headers={"Host": "attacker.test:8051", "Origin": "http://attacker.test:8051"},
        status=403,
    )
    assert not service.consent


def test_opt_in_background_display_and_revocation(pipeline_data):
    service = ArtworkServiceStub()
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    layout = client.get("/_dash-layout").get_data(as_text=True)
    assert "TheAudioDB" in layout
    assert "IP address" in layout
    assert "artist names" in layout
    assert "remembered" in layout

    off = update(client, "active-tab.data")
    assert service.calls == []
    assert "off" in str(off).lower()
    loading = update(client, "artwork-enable.n_clicks", enable=1)
    assert service.consent and service.calls
    assert "placeholder" in str(loading).lower()
    assert not service.future.done()

    service.future.set_result(Artwork(b"image bytes", "image/png"))
    loaded = update(client, "artwork-poll.n_intervals", enable=1)
    assert "data:image/png;base64,aW1hZ2UgYnl0ZXM=" in str(loaded)
    assert "https://www.theaudiodb.com/" in str(loaded)
    revoked = update(client, "artwork-disable.n_clicks", enable=1, disable=1)
    assert not service.consent
    assert "data:image" not in str(revoked)
    calls = len(service.calls)
    update(client, "artwork-poll.n_intervals", enable=1, disable=1)
    assert len(service.calls) == calls


def test_hidden_artwork_does_not_queue_requests(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    update(client, "active-tab.data", active="home")
    update(client, "artwork-toggle.n_clicks", is_open=False)
    assert service.calls == []


def test_recovery_and_failures_are_visible(pipeline_data):
    service = ArtworkServiceStub()
    service.consent_recovery_required = True
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    recovery = update(client, "active-tab.data")
    assert "retry" in str(recovery).lower()
    update(client, "artwork-enable.n_clicks", enable=1)
    assert not service.consent and not service.calls
    update(client, "artwork-disable.n_clicks", enable=1, disable=1)
    assert not service.consent_recovery_required
    service.cache_failed = True
    response = update(client, "artwork-enable.n_clicks", enable=2, disable=1)
    assert "storage" in str(response).lower()


def test_unavailable_service_does_not_break_dashboard(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    assert client.get("/_dash-layout").status_code == 200
    result = update(client, "artwork-disable.n_clicks", disable=1)
    assert "retry" in str(result).lower()
    assert "may" in str(result).lower()


def test_failed_revocation_is_not_reported_as_success(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True

    def fail(_enabled):
        service.consent = False
        service.consent_recovery_required = True
        raise OSError("storage failed")

    service.set_consent = fail
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    result = update(client, "artwork-disable.n_clicks", disable=1)
    assert "may not" in str(result).lower()
    assert "retry" in str(result).lower()
    assert not service.calls


def test_failed_future_keeps_placeholder_and_dashboard_usable(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    service.future.set_exception(RuntimeError("offline"))
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    result = update(client, "active-tab.data")
    assert "placeholder" in str(result).lower()
    assert "offline" in str(result).lower()
    assert client.get("/_dash-layout").status_code == 200


def test_revocation_removes_completed_image_with_real_consent_service(
    pipeline_data, tmp_path, monkeypatch
):
    from src.artwork import ArtworkService

    service = ArtworkService(tmp_path / "artwork")
    service.set_consent(True)
    future = Future()
    future.set_result(Artwork(b"image bytes", "image/png"))
    monkeypatch.setattr(service, "fetch_artist", lambda _name: future)
    try:
        client = DashboardApp(
            pipeline_data, artwork_service=service
        ).server.test_client()
        assert "data:image" in str(update(client, "active-tab.data"))
        result = update(client, "artwork-disable.n_clicks", disable=1)
        assert "data:image" not in str(result)
        assert not service.consent
    finally:
        service.close()


def test_all_time_poll_sends_images_only_when_changed(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    loading = update(client, "active-tab.data")
    signature = loading["artwork-gallery-signature"]["data"]
    assert update(client, "artwork-poll.n_intervals", signature=signature) == {}
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    loaded = update(client, "artwork-poll.n_intervals", signature=signature)
    assert "data:image/png;base64," in str(loaded)
    signature = loaded["artwork-gallery-signature"]["data"]
    assert update(client, "artwork-poll.n_intervals", signature=signature) == {}
    service.future = Future()
    service.future.set_result(Artwork(b"replacement", "image/png"))
    replaced = update(client, "artwork-poll.n_intervals", signature=signature)
    assert "cmVwbGFjZW1lbnQ=" in str(replaced)
    signature = replaced["artwork-gallery-signature"]["data"]
    service.consent = False
    cleared = update(client, "artwork-poll.n_intervals", signature=signature)
    assert "data:image" not in str(cleared)
    assert cleared["artwork-gallery-signature"]["data"] is None
    repeated = update(
        client,
        "artwork-poll.n_intervals",
        last_status=cleared["artwork-status"]["children"],
    )
    assert "artwork-status" not in repeated


def test_all_time_poll_signature_does_not_affect_another_browser(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first = dashboard.server.test_client()
    second = dashboard.server.test_client()
    first_result = update(first, "active-tab.data")
    signature = first_result["artwork-gallery-signature"]["data"]
    assert update(first, "artwork-poll.n_intervals", signature=signature) == {}
    second_result = update(second, "artwork-poll.n_intervals")
    assert "data:image/png;base64," in str(second_result)


def test_text_status_is_live_but_image_updates_do_not_repeat_it(pipeline_data):
    service = ArtworkServiceStub()
    service.consent = True
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    layout = client.get("/_dash-layout").get_data(as_text=True)
    assert '"id":"artwork-status","role":"status"' in layout
    initial = update(client, "active-tab.data")
    status = initial["artwork-status"]["children"]
    signature = initial["artwork-gallery-signature"]["data"]
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    changed = update(
        client, "artwork-poll.n_intervals", signature=signature, last_status=status
    )
    assert "data:image/png;base64," in str(changed["artwork-gallery"])
    assert "artwork-status" not in changed
    service.consent = False
    off = update(client, "artwork-poll.n_intervals", last_status=status)
    assert "off" in off["artwork-status"]["children"].lower()
