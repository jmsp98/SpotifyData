"""Local-only period artwork preview, using synthetic history and a fake service."""

import json
import socket
import urllib.request

import pandas as pd
import pytest

from src.dashboard.app import DashboardApp


class ForbiddenArtworkService:
    def __init__(self, consent):
        object.__setattr__(self, "_consent", consent)
        object.__setattr__(self, "_accesses", [])

    def __getattribute__(self, name):
        object.__getattribute__(self, "_accesses").append(name)
        raise AssertionError(f"Preview accessed artwork service: {name}")

    def __setattr__(self, name, value):
        object.__getattribute__(self, "_accesses").append(name)
        raise AssertionError(f"Preview changed artwork service: {name}")


@pytest.fixture
def network_attempts(monkeypatch):
    attempts = []

    def reject(*args, **kwargs):
        attempts.append((args, kwargs))
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(socket.socket, "connect", reject)
    monkeypatch.setattr(socket.socket, "connect_ex", reject)
    monkeypatch.setattr(socket, "create_connection", reject)
    monkeypatch.setattr(socket, "getaddrinfo", reject)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", reject)
    return attempts


def _preview(
    client,
    *,
    active="overview",
    clicks=1,
    period="year",
    year=2023,
    start=None,
    end=None,
    changed="genres-period.value",
):
    inputs = [
        {"id": "active-tab", "property": "data", "value": active},
        {
            "id": "period-artwork-preview-toggle",
            "property": "n_clicks",
            "value": clicks,
        },
        {"id": "genres-period", "property": "value", "value": period},
        {"id": "genres-year", "property": "value", "value": year},
        {"id": "genres-dates", "property": "start_date", "value": start},
        {"id": "genres-dates", "property": "end_date", "value": end},
    ]
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..period-artwork-preview-section.style...period-artwork-preview-toggle.aria-expanded...period-artwork-preview.children..",
            "outputs": [
                {"id": "period-artwork-preview-section", "property": "style"},
                {"id": "period-artwork-preview-toggle", "property": "aria-expanded"},
                {"id": "period-artwork-preview", "property": "children"},
            ],
            "inputs": inputs,
            "state": [],
            "changedPropIds": [changed],
        },
    )
    assert response.status_code == 200, response.data
    return response.get_json()["response"]


def _content(response):
    return response["period-artwork-preview"]["children"]


@pytest.mark.parametrize("consent", [False, True])
def test_preview_is_local_independent_of_remembered_permission(
    pipeline_data, consent, network_attempts
):
    service = ForbiddenArtworkService(consent)
    client = DashboardApp(pipeline_data, artwork_service=service).server.test_client()
    result = json.dumps(_content(_preview(client)))
    assert "2023-01-01 to 2023-12-31" in result
    assert "Artist A" in result and "Guest" in result
    assert "Mixer" not in result

    custom = json.dumps(
        _content(
            _preview(client, period="custom", start="2024-07-01", end="2024-07-01")
        )
    )
    assert "2024-07-01 to 2024-07-01" in custom
    assert "Mixer" in custom and "Artist A" not in custom
    _preview(client, clicks=2, changed="period-artwork-preview-toggle.n_clicks")
    _preview(client, active="artists", clicks=1, changed="active-tab.data")
    _preview(client, active="overview", clicks=1, changed="active-tab.data")
    assert object.__getattribute__(service, "_consent") is consent
    assert object.__getattribute__(service, "_accesses") == []
    assert network_attempts == []


def test_preview_rejects_invalid_or_unsupported_periods_and_clears(pipeline_data):
    client = DashboardApp(
        pipeline_data, artwork_service=ForbiddenArtworkService(False)
    ).server.test_client()
    assert "valid" in json.dumps(_content(_preview(client, year=None)))
    assert "valid" in json.dumps(
        _content(
            _preview(client, period="custom", start="2024-02-02", end="2024-02-01")
        )
    )
    assert "Choose a year" in json.dumps(_content(_preview(client, period="all")))
    assert "Choose a year" in json.dumps(_content(_preview(client, period="rolling")))
    assert "No qualifying" in json.dumps(_content(_preview(client, year=2022)))
    assert _content(_preview(client, clicks=0)) is None
    assert _content(_preview(client, clicks=2)) is None
    assert _content(_preview(client, active="artists")) is None


def test_preview_caps_ranking_and_preserves_exact_names(pipeline_data):
    data = dict(pipeline_data)
    names = [f"Artist {i:02}" for i in range(12)]
    original = pipeline_data["expanded_valid_plays"].iloc[[0]]
    data["expanded_valid_plays"] = pd.concat(
        [
            original.assign(artistName=name, timestamp="2024-01-01T00:00:00", year=2024)
            for name in names
        ],
        ignore_index=True,
    )
    client = DashboardApp(
        data, artwork_service=ForbiddenArtworkService(True)
    ).server.test_client()
    result = _content(_preview(client, year=2024))
    items = result[2]["props"]["children"]
    assert [item["props"]["children"] for item in items] == names[:10]


def test_toggle_accessibility_and_tab_switching(pipeline_data, network_attempts):
    client = DashboardApp(pipeline_data).server.test_client()
    layout = client.get("/_dash-layout").get_data(as_text=True)
    assert '"aria-controls":"period-artwork-preview"' in layout
    assert '"aria-expanded":"false"' in layout
    closed = _preview(client, clicks=0)
    assert closed["period-artwork-preview-toggle"]["aria-expanded"] == "false"
    assert _content(closed) is None
    opened = _preview(
        client, clicks=1, changed="period-artwork-preview-toggle.n_clicks"
    )
    assert opened["period-artwork-preview-toggle"]["aria-expanded"] == "true"
    assert "not available yet" in json.dumps(_content(opened))
    assert "no permission is changed" in json.dumps(_content(opened))
    hidden = _preview(client, active="artists", clicks=1, changed="active-tab.data")
    assert hidden["period-artwork-preview-section"]["style"]["display"] == "none"
    assert hidden["period-artwork-preview-toggle"]["aria-expanded"] == "false"
    assert _content(hidden) is None
    returned = _preview(client, clicks=1, year=2024, changed="active-tab.data")
    assert "Mixer" in json.dumps(_content(returned))
    assert "Artist A" not in json.dumps(_content(returned))
    assert network_attempts == []
