"""Synthetic, offline tests for separately authorised period artwork."""

from concurrent.futures import Future
from threading import Event, Thread

import pandas as pd

from src.artwork import Artwork, ArtworkService
from src.dashboard.app import DashboardApp
from src.dashboard.components import rank_top_artists
from src.pipeline.period import select_period_records


class StubArtwork:
    def __init__(self):
        self.consent = True
        self.consent_recovery_required = False
        self.cache_failed = False
        self.calls = []
        self.future = Future()
        self.consent_generation = 0

    def fetch_artist(self, name):
        self.calls.append(name)
        return self.future

    def set_consent(self, enabled):
        if not enabled:
            self.consent_generation += 1
        self.consent = enabled

    def fetch_artist_for_generation(self, name, generation):
        if not self.consent or generation != self.consent_generation:
            result = Future()
            result.set_result(None)
            return result
        return self.fetch_artist(name)


def _client(dashboard):
    client = dashboard.server.test_client()
    assert (
        client.get("/_dash-layout", headers={"Host": "127.0.0.1:8050"}).status_code
        == 200
    )
    return client


def _update(
    client,
    changed,
    *,
    token=None,
    signature=None,
    last_status=None,
    period="year",
    year=2024,
    start=None,
    end=None,
    active="overview",
    toggle=1,
    preview=1,
    load=1,
    headers=None,
    status=200,
):
    inputs = [
        ("artwork-preview", "n_clicks", preview),
        ("artwork-load-preview", "n_clicks", load),
        ("artwork-poll", "n_intervals", 0),
        ("active-tab", "data", active),
        ("artwork-toggle", "n_clicks", toggle),
        ("artwork-disable", "n_clicks", 0),
        ("genres-period", "value", period),
        ("genres-year", "value", year),
        ("genres-dates", "start_date", start),
        ("genres-dates", "end_date", end),
    ]
    outputs = [
        {"id": "artwork-period-gallery", "property": "children"},
        {"id": "artwork-preview-token", "property": "data"},
        {"id": "artwork-load-preview", "property": "disabled"},
        {"id": "artwork-period-signature", "property": "data"},
        {"id": "artwork-period-status", "property": "children"},
    ]
    response = client.post(
        "/_dash-update-component",
        headers=headers
        or {"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050"},
        json={
            "output": "..artwork-period-gallery.children...artwork-preview-token.data...artwork-load-preview.disabled...artwork-period-signature.data...artwork-period-status.children..",
            "outputs": outputs,
            "inputs": [{"id": i, "property": p, "value": v} for i, p, v in inputs],
            "state": [
                {"id": "artwork-preview-token", "property": "data", "value": token},
                {
                    "id": "artwork-period-signature",
                    "property": "data",
                    "value": signature,
                },
                {
                    "id": "artwork-period-status",
                    "property": "children",
                    "value": last_status,
                },
            ],
            "changedPropIds": changed if isinstance(changed, list) else [changed],
        },
    )
    assert response.status_code == status
    return response.get_json()["response"] if status == 200 else None


def test_preview_requires_separate_consent_and_requests_only_visible_artists(
    pipeline_data,
):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    result = _update(client, "artwork-preview.n_clicks")
    token = result["artwork-preview-token"]["data"]
    assert not service.calls
    names = rank_top_artists(
        select_period_records(pipeline_data["expanded_valid_plays"], "year", year=2024),
        n=10,
    )["artistName"].tolist()
    assert all(name in str(result) for name in names)
    assert result["artwork-load-preview"]["disabled"] is False
    loading = _update(client, "artwork-load-preview.n_clicks", token=token)
    assert service.calls == names
    assert "placeholder" in str(loading).lower()
    assert not service.future.done()
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    loaded = _update(client, "artwork-poll.n_intervals", token=token)
    assert "data:image/png;base64," in str(loaded)
    assert "https://www.theaudiodb.com/" in str(loaded)
    assert service.calls == names


def test_custom_range_requires_new_preview_after_change(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    options = dict(period="custom", start="2024-07-01", end="2024-07-01")
    preview = _update(client, "artwork-preview.n_clicks", **options)
    token = preview["artwork-preview-token"]["data"]
    assert "Mixer" in str(preview)
    assert "Artist B" not in str(preview)
    _update(client, "artwork-load-preview.n_clicks", token=token, **options)
    assert service.calls == ["Mixer"]
    _update(client, "genres-dates.start_date", token=token, **options)
    _update(client, "artwork-load-preview.n_clicks", token=token, **options)
    assert service.calls == ["Mixer"]


def test_off_hidden_invalid_and_untrusted_never_queue(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    service.consent = False
    _update(client, "artwork-preview.n_clicks")
    service.consent = True
    _update(client, "artwork-preview.n_clicks", active="artists")
    _update(client, "artwork-preview.n_clicks", toggle=0)
    _update(client, "artwork-preview.n_clicks", period="custom", start="bad", end="bad")
    _update(client, "artwork-load-preview.n_clicks", token="forged")
    _update(
        client,
        "artwork-preview.n_clicks",
        headers={"Host": "127.0.0.1:8050", "Origin": "http://attacker.test"},
        status=403,
    )
    assert not service.calls


def test_failed_future_and_revocation_clear_preview(pipeline_data):
    service = StubArtwork()
    service.future.set_exception(RuntimeError("offline"))
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    preview = _update(client, "artwork-preview.n_clicks")
    token = preview["artwork-preview-token"]["data"]
    result = _update(client, "artwork-load-preview.n_clicks", token=token)
    assert "placeholder" in str(result).lower()
    assert "offline" in str(result).lower()
    _update(client, "artwork-disable.n_clicks", token=token)
    calls = len(service.calls)
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert len(service.calls) == calls
    assert client.get("/_dash-layout").status_code == 200


def test_real_service_direct_revoke_and_reenable_cannot_reuse_preview(
    pipeline_data, tmp_path, monkeypatch
):
    service = ArtworkService(tmp_path / "artwork")
    try:
        service.set_consent(True)
        client = _client(DashboardApp(pipeline_data, artwork_service=service))
        token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"][
            "data"
        ]
        service.set_consent(False)
        service.set_consent(True)
        calls = []
        monkeypatch.setattr(
            service, "fetch_artist_for_generation", lambda *args: calls.append(args)
        )
        result = _update(client, "artwork-load-preview.n_clicks", token=token)
        assert result["artwork-load-preview"]["disabled"] is True
        assert not calls
    finally:
        service.close()


def test_preview_is_bound_to_browser_session(pipeline_data):
    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first, second = _client(dashboard), _client(dashboard)
    preview = _update(first, "artwork-preview.n_clicks")
    token = preview["artwork-preview-token"]["data"]
    rejected = _update(second, "artwork-load-preview.n_clicks", token=token)
    assert rejected["artwork-load-preview"]["disabled"] is True
    assert not service.calls
    _update(first, "artwork-load-preview.n_clicks", token=token)
    assert service.calls


def test_year_change_invalidates_preview(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    result = _update(client, "artwork-load-preview.n_clicks", token=token, year=2023)
    assert result["artwork-load-preview"]["disabled"] is True
    assert not service.calls
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert not service.calls


def test_direct_revocation_and_reenable_invalidates_preview(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    service.set_consent(False)
    service.set_consent(True)
    result = _update(client, "artwork-load-preview.n_clicks", token=token)
    assert result["artwork-load-preview"]["disabled"] is True
    assert not service.calls


def test_recovery_required_invalidates_preview(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    service.consent_recovery_required = True
    result = _update(client, "artwork-load-preview.n_clicks", token=token)
    assert "recovery" in str(result).lower()
    service.consent_recovery_required = False
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert not service.calls


def test_real_service_revocation_rejects_old_generation(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path / "artwork")
    try:
        service.set_consent(True)
        old = service.consent_generation
        service.set_consent(False)
        service.set_consent(True)
        monkeypatch.setattr(
            service,
            "_lookup",
            lambda *args: (_ for _ in ()).throw(AssertionError("unexpected lookup")),
        )
        assert (
            service.fetch_artist_for_generation("Synthetic artist", old).result()
            is None
        )
    finally:
        service.close()


def test_actual_dashboard_revocation_invalidates_other_session(
    pipeline_data, tmp_path, monkeypatch
):
    service = ArtworkService(tmp_path / "artwork")
    service.set_consent(True)
    try:
        dashboard = DashboardApp(pipeline_data, artwork_service=service)
        first, second = _client(dashboard), _client(dashboard)
        token = _update(first, "artwork-preview.n_clicks")["artwork-preview-token"][
            "data"
        ]
        response = second.post(
            "/_dash-update-component",
            headers={"Host": "127.0.0.1:8050", "Origin": "http://127.0.0.1:8050"},
            json={
                "output": "..artwork-status.children...artwork-gallery.children...artwork-gallery-signature.data..",
                "outputs": [
                    {"id": "artwork-status", "property": "children"},
                    {"id": "artwork-gallery", "property": "children"},
                    {"id": "artwork-gallery-signature", "property": "data"},
                ],
                "inputs": [
                    {"id": "artwork-enable", "property": "n_clicks", "value": 0},
                    {"id": "artwork-disable", "property": "n_clicks", "value": 1},
                    {"id": "artwork-poll", "property": "n_intervals", "value": 0},
                    {"id": "active-tab", "property": "data", "value": "home"},
                    {"id": "artwork-toggle", "property": "n_clicks", "value": 0},
                ],
                "state": [
                    {
                        "id": "artwork-gallery-signature",
                        "property": "data",
                        "value": None,
                    },
                    {"id": "artwork-status", "property": "children", "value": None},
                ],
                "changedPropIds": ["artwork-disable.n_clicks"],
            },
        )
        assert response.status_code == 200
        assert not service.consent
        service.set_consent(True)
        calls = []
        monkeypatch.setattr(
            service, "fetch_artist_for_generation", lambda *args: calls.append(args)
        )
        result = _update(first, "artwork-load-preview.n_clicks", token=token)
        assert result["artwork-load-preview"]["disabled"] is True
        assert not calls
    finally:
        service.close()


def test_consent_descriptions_are_attached_without_live_gallery(pipeline_data):
    client = _client(DashboardApp(pipeline_data, artwork_service=StubArtwork()))
    layout = client.get("/_dash-layout").get_data(as_text=True)
    assert '"aria-describedby":"artwork-consent-description"' in layout
    assert (
        '"aria-describedby":"artwork-period-description artwork-period-gallery"'
        in layout
    )
    assert '"id":"artwork-period-gallery","role":"status"' not in layout
    assert '"id":"artwork-period-status","role":"status"' in layout


def test_period_status_announces_changes_without_images(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    preview = _update(client, "artwork-preview.n_clicks")
    token = preview["artwork-preview-token"]["data"]
    preview_status = preview["artwork-period-status"]["children"]
    assert "No names have been sent" in preview_status
    loading = _update(
        client, "artwork-load-preview.n_clicks", token=token, last_status=preview_status
    )
    loading_status = loading["artwork-period-status"]["children"]
    assert "loading or unavailable" in loading_status
    signature = loading["artwork-period-signature"]["data"]
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    loaded = _update(
        client,
        "artwork-poll.n_intervals",
        token=token,
        signature=signature,
        last_status=loading_status,
    )
    assert "data:image/png;base64," in str(loaded["artwork-period-gallery"])
    assert "artwork-period-status" not in loaded
    signature = loaded["artwork-period-signature"]["data"]
    assert (
        _update(
            client,
            "artwork-poll.n_intervals",
            token=token,
            signature=signature,
            last_status=loading_status,
        )
        == {}
    )
    service.set_consent(False)
    off = _update(
        client,
        "artwork-poll.n_intervals",
        token=token,
        signature=signature,
        last_status=loading_status,
    )
    assert "off" in off["artwork-period-status"]["children"].lower()
    assert "data:image" not in str(off["artwork-period-status"])


def test_missing_session_cannot_use_preview_callback(pipeline_data):
    service = StubArtwork()
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    _update(client, "artwork-preview.n_clicks", status=403)
    assert not service.calls


def test_stale_confirmation_can_arrive_before_year_change(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    _update(client, "artwork-load-preview.n_clicks", token=token)
    sent = service.calls.copy()
    assert sent
    _update(client, "genres-year.value", token=token, year=2023)
    _update(client, "artwork-load-preview.n_clicks", token=token, year=2024)
    assert service.calls == sent


def test_revocation_during_queueing_does_not_authorise_remaining_names(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    attempts = []

    def revoke_after_first(name, generation):
        attempts.append((name, generation))
        service.set_consent(False)
        service.set_consent(True)
        return service.future

    service.fetch_artist_for_generation = revoke_after_first
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert len(attempts) == 1


def test_period_change_during_preview_discards_stale_computation(
    pipeline_data, monkeypatch
):
    import src.dashboard.app as app_module

    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first = _client(dashboard)
    second = dashboard.server.test_client()
    cookie = first.get_cookie("session", domain="127.0.0.1")
    second.set_cookie("session", cookie.value, domain="127.0.0.1")
    entered, release = Event(), Event()
    select = app_module.select_period_records

    def paused_select(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return select(*args, **kwargs)

    monkeypatch.setattr(app_module, "select_period_records", paused_select)
    results = []
    thread = Thread(
        target=lambda: results.append(_update(first, "artwork-preview.n_clicks"))
    )
    thread.start()
    try:
        assert entered.wait(5)
        _update(second, "genres-year.value", year=2023)
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert results[0]["artwork-preview-token"]["data"] is None
    assert not service.calls


def test_period_change_interrupts_slow_confirmation_and_prevents_duplicate(
    pipeline_data,
):
    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first = _client(dashboard)
    second = dashboard.server.test_client()
    second.set_cookie(
        "session",
        first.get_cookie("session", domain="127.0.0.1").value,
        domain="127.0.0.1",
    )
    token = _update(first, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    entered, release = Event(), Event()
    fetch = service.fetch_artist_for_generation
    attempts = []
    expected = rank_top_artists(
        select_period_records(pipeline_data["expanded_valid_plays"], "year", year=2024),
        n=10,
    )["artistName"].tolist()
    assert len(expected) > 1

    def slow_fetch(*args):
        attempts.append(args[0])
        entered.set()
        assert release.wait(5)
        return fetch(*args)

    service.fetch_artist_for_generation = slow_fetch
    result = []
    worker = Thread(
        target=lambda: result.append(
            _update(first, "artwork-load-preview.n_clicks", token=token)
        )
    )
    worker.start()
    try:
        assert entered.wait(5)
        # A concurrent confirmation must not submit another batch, and a period
        # change must be able to invalidate the preview while storage is slow.
        duplicate = _update(second, "artwork-load-preview.n_clicks", token=token)
        assert duplicate["artwork-load-preview"]["disabled"] is True
        assert duplicate["artwork-preview-token"]["data"] == token
        assert attempts == expected[:1]
        placeholders = list(dashboard._artwork_previews.values())[0][5][:]
        _update(second, "genres-year.value", token=token, year=2023)
        assert all(future.cancelled() for future in placeholders)
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert attempts == expected[:1]
    assert service.calls == expected[:1]
    assert not service.future.cancelled()
    assert result[0]["artwork-preview-token"]["data"] is None


def test_confirmation_with_simultaneous_period_change_is_rejected(pipeline_data):
    service = StubArtwork()
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    result = _update(
        client,
        ["artwork-load-preview.n_clicks", "genres-year.value"],
        token=token,
    )
    assert result["artwork-preview-token"]["data"] is None
    assert not service.calls


def test_slow_revocation_does_not_hold_preview_lock(pipeline_data):
    from test_dashboard_artwork import update

    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first = _client(dashboard)
    second = dashboard.server.test_client()
    second.set_cookie(
        "session",
        first.get_cookie("session", domain="127.0.0.1").value,
        domain="127.0.0.1",
    )
    token = _update(first, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    entered, release = Event(), Event()
    set_consent = service.set_consent

    def slow_revoke(enabled):
        entered.set()
        assert release.wait(5)
        set_consent(enabled)

    service.set_consent = slow_revoke
    worker = Thread(
        target=lambda: update(
            second, "artwork-disable.n_clicks", active="home", disable=1
        )
    )
    worker.start()
    try:
        assert entered.wait(5)
        result = _update(first, "artwork-load-preview.n_clicks", token=token)
        assert result["artwork-preview-token"]["data"] is None
        fresh = _update(first, "artwork-preview.n_clicks")
        assert fresh["artwork-preview-token"]["data"] is None
        assert not service.calls
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()


def test_revocation_during_slow_submission_rejects_remaining_names(pipeline_data):
    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    client = _client(dashboard)
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    entered, release = Event(), Event()
    attempts = []
    expected = rank_top_artists(
        select_period_records(pipeline_data["expanded_valid_plays"], "year", year=2024),
        n=10,
    )["artistName"].tolist()
    assert len(expected) > 1

    def slow_fetch(name, generation):
        attempts.append((name, generation))
        entered.set()
        assert release.wait(5)
        return service.future

    service.fetch_artist_for_generation = slow_fetch
    result = []
    worker = Thread(
        target=lambda: result.append(
            _update(client, "artwork-load-preview.n_clicks", token=token)
        )
    )
    worker.start()
    try:
        assert entered.wait(5)
        service.set_consent(False)
        service.set_consent(True)
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert attempts == [(expected[0], 0)]
    assert result[0]["artwork-preview-token"]["data"] is None


def test_poll_sends_only_changed_future_states_and_clears_on_revocation(pipeline_data):
    pipeline_data = pipeline_data.copy()
    expanded = pipeline_data["expanded_valid_plays"]
    extra = expanded.iloc[[0]].assign(
        artistName="Synthetic Extra Artist",
        timestamp=pd.Timestamp("2024-07-01 12:00:00"),
        year=2024,
    )
    pipeline_data["expanded_valid_plays"] = pd.concat(
        [expanded, extra], ignore_index=True
    )
    service = StubArtwork()
    futures = {}

    def fetch(name):
        return futures.setdefault(name, Future())

    service.fetch_artist = fetch
    client = _client(DashboardApp(pipeline_data, artwork_service=service))
    preview = _update(client, "artwork-preview.n_clicks")
    token = preview["artwork-preview-token"]["data"]
    initial = _update(client, "artwork-load-preview.n_clicks", token=token)
    signature = initial["artwork-period-signature"]["data"]
    assert (
        _update(client, "artwork-poll.n_intervals", token=token, signature=signature)
        == {}
    )
    names = list(futures)
    assert len(names) >= 3
    futures[names[0]].set_result(Artwork(b"first", "image/png"))
    partial = _update(
        client, "artwork-poll.n_intervals", token=token, signature=signature
    )
    assert "data:image/png;base64," in str(partial)
    signature = partial["artwork-period-signature"]["data"]
    assert (
        _update(client, "artwork-poll.n_intervals", token=token, signature=signature)
        == {}
    )
    futures[names[1]].set_exception(RuntimeError("offline"))
    failed = _update(
        client, "artwork-poll.n_intervals", token=token, signature=signature
    )
    signature = failed["artwork-period-signature"]["data"]
    assert (
        _update(client, "artwork-poll.n_intervals", token=token, signature=signature)
        == {}
    )
    assert any(not future.done() for future in futures.values())
    for future in futures.values():
        if not future.done():
            future.set_result(None)
    completed = _update(
        client, "artwork-poll.n_intervals", token=token, signature=signature
    )
    completed_signature = completed["artwork-period-signature"]["data"]
    assert completed_signature != signature
    assert all(completed_signature[1])
    assert "data:image/png;base64," in str(completed["artwork-period-gallery"])
    signature = completed_signature
    assert (
        _update(client, "artwork-poll.n_intervals", token=token, signature=signature)
        == {}
    )
    service.set_consent(False)
    cleared = _update(
        client, "artwork-poll.n_intervals", token=token, signature=signature
    )
    assert cleared["artwork-preview-token"]["data"] is None
    assert "data:image" not in str(cleared)


def test_poll_signature_is_scoped_to_preview_and_browser(pipeline_data):
    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first, second = _client(dashboard), _client(dashboard)
    first_preview = _update(first, "artwork-preview.n_clicks")
    first_token = first_preview["artwork-preview-token"]["data"]
    first_signature = first_preview["artwork-period-signature"]["data"]
    second_preview = _update(second, "artwork-preview.n_clicks")
    second_token = second_preview["artwork-preview-token"]["data"]
    assert first_token != second_token
    updated = _update(
        second,
        "artwork-poll.n_intervals",
        token=second_token,
        signature=first_signature,
    )
    assert updated["artwork-preview-token"]["data"] == second_token
    assert (
        _update(
            first,
            "artwork-poll.n_intervals",
            token=first_token,
            signature=first_signature,
        )
        == {}
    )
    rejected = _update(
        second, "artwork-poll.n_intervals", token=first_token, signature=first_signature
    )
    assert rejected["artwork-preview-token"]["data"] is None


def test_preview_expiry_releases_futures_and_requires_new_confirmation(
    pipeline_data, monkeypatch
):
    import src.dashboard.app as app_module

    clock = [1000.0]
    timers = []

    class FakeTimer:
        def __init__(self, delay, callback, args):
            self.delay, self.callback, self.args = delay, callback, args
            self.cancelled = False
            timers.append(self)

        def start(self):
            pass

        def cancel(self):
            self.cancelled = True

    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(app_module, "Timer", FakeTimer)
    service = StubArtwork()
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    client = _client(dashboard)
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert dashboard._artwork_previews
    assert timers[-1].delay == app_module._ARTWORK_PREVIEW_TTL
    clock[0] += app_module._ARTWORK_PREVIEW_TTL
    timers[-1].callback(*timers[-1].args)
    assert not dashboard._artwork_previews
    assert not dashboard._artwork_preview_timers
    calls = len(service.calls)
    result = _update(client, "artwork-load-preview.n_clicks", token=token)
    assert result["artwork-preview-token"]["data"] is None
    assert len(service.calls) == calls
    fresh = _update(client, "artwork-preview.n_clicks")
    assert fresh["artwork-load-preview"]["disabled"] is False
    assert len(service.calls) == calls


def test_expiry_cancels_placeholders_but_not_shared_service_futures(
    pipeline_data, monkeypatch
):
    import src.dashboard.app as app_module

    clock = [1000.0]
    timers = []

    class FakeTimer:
        def __init__(self, delay, callback, args):
            self.callback, self.args = callback, args
            timers.append(self)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(app_module, "Timer", FakeTimer)
    service = StubArtwork()
    entered, release = Event(), Event()
    attempts = []

    def fetch(name, generation):
        attempts.append(name)
        if len(attempts) == 2:
            entered.set()
            assert release.wait(5)
        return service.future

    service.fetch_artist_for_generation = fetch
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    client = _client(dashboard)
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    results = []
    worker = Thread(
        target=lambda: results.append(
            _update(client, "artwork-load-preview.n_clicks", token=token)
        )
    )
    worker.start()
    try:
        assert entered.wait(5)
        futures = list(dashboard._artwork_previews.values())[0][5][:]
        assert futures[0] is service.future
        assert len(futures) > 1
        clock[0] += app_module._ARTWORK_PREVIEW_TTL
        timers[-1].callback(*timers[-1].args)
        assert all(future.cancelled() for future in futures[1:])
        assert not service.future.cancelled()
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(attempts) == 2
    assert results[0]["artwork-preview-token"]["data"] is None


def test_cached_image_expiry_shortens_preview_lifetime(pipeline_data, monkeypatch):
    import src.dashboard.app as app_module

    timers = []

    class FakeTimer:
        def __init__(self, delay, callback, args):
            self.delay, self.callback, self.args = delay, callback, args
            timers.append(self)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(app_module, "Timer", FakeTimer)
    monkeypatch.setattr(app_module.time, "time", lambda: 1000.0)
    monkeypatch.setattr(app_module.time, "monotonic", lambda: 500.0)
    service = StubArtwork()
    service.future.set_result(Artwork(b"image bytes", "image/png"))
    service.future.cache_ttl_remaining = 10.0
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    client = _client(dashboard)
    token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"]["data"]
    _update(client, "artwork-load-preview.n_clicks", token=token)
    assert timers[-1].delay == 10.0


def test_inactive_poll_does_not_invalidate_previews(pipeline_data):
    service = StubArtwork()
    dashboard = DashboardApp(pipeline_data, artwork_service=service)
    first, second = _client(dashboard), _client(dashboard)
    preview = _update(first, "artwork-preview.n_clicks")
    token = preview["artwork-preview-token"]["data"]
    revisions = dashboard._artwork_browser_revisions.copy()
    assert _update(second, "artwork-poll.n_intervals", active="artists") == {}
    assert dashboard._artwork_browser_revisions == revisions
    _update(first, "artwork-load-preview.n_clicks", token=token)
    assert service.calls


def test_direct_real_revocation_immediately_releases_preview_futures(
    pipeline_data, tmp_path, monkeypatch
):
    service = ArtworkService(tmp_path / "artwork")
    try:
        service.set_consent(True)
        future = Future()
        future.set_result(Artwork(b"image bytes", "image/png"))
        monkeypatch.setattr(service, "fetch_artist_for_generation", lambda *_: future)
        dashboard = DashboardApp(pipeline_data, artwork_service=service)
        client = _client(dashboard)
        token = _update(client, "artwork-preview.n_clicks")["artwork-preview-token"][
            "data"
        ]
        _update(client, "artwork-load-preview.n_clicks", token=token)
        assert dashboard._artwork_previews
        service.set_consent(False)
        assert not dashboard._artwork_previews
        assert not dashboard._artwork_preview_timers
    finally:
        service.close()


def test_real_cached_future_reports_remaining_lifetime(tmp_path):
    import hashlib
    import json
    import time

    service = ArtworkService(tmp_path / "artwork")
    try:
        service.set_consent(True)
        key = hashlib.sha256(
            json.dumps(["artist", "synthetic", ""], ensure_ascii=False).encode()
        ).hexdigest()
        with service._db:
            service._db.execute(
                "INSERT INTO artwork VALUES (?, ?, ?, ?)",
                (key, time.time() + 10, b"image bytes", "image/png"),
            )
        future = service.fetch_artist_for_generation(
            "Synthetic", service.consent_generation
        )
        assert future.result().data == b"image bytes"
        assert 0 < future.cache_ttl_remaining <= 10
    finally:
        service.close()
