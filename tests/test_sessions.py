"""Synthetic session boundaries and shared-period dashboard requests."""

import json

import pandas as pd
import pytest
from dash import Dash

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.sessions import SessionsTab
from src.pipeline.runner import RunPipeline
from src.pipeline.sessions import calculate_sessions


def _records(*rows):
    return pd.DataFrame(rows, columns=["timestamp", "msPlayed"])


@pytest.mark.parametrize(
    ("gap", "count"), [("29min 59.999s", 1), ("30min", 1), ("30min 0.001s", 2)]
)
def test_inactivity_boundary_uses_start_of_next_record(gap, count):
    end = pd.Timestamp("2024-01-01T10:00:00Z")
    records = _records(
        (end, 60000), (end + pd.Timedelta(gap) + pd.Timedelta(seconds=1), 1000)
    )
    assert len(calculate_sessions(records)) == count


def test_overlaps_use_maximum_end_and_sum_listening_time():
    records = _records(
        ("2024-01-01T10:00:00Z", 3600000),
        ("2024-01-01T09:10:00Z", 300000),
        ("2024-01-01T10:30:01Z", 1000),
        ("2024-01-01T10:30:01Z", 1000),
    )
    sessions = calculate_sessions(records)
    assert len(sessions) == 1
    assert sessions.iloc[0]["elapsed_ms"] == 5401000
    assert sessions.iloc[0]["listening_ms"] == 3902000
    assert sessions.iloc[0]["records"] == 4


def test_invalid_records_are_excluded_and_zero_is_a_point():
    records = _records(
        ("2024-01-01T10:00:00Z", 0),
        ("invalid", 1000),
        (None, 1000),
        ("2024-01-01T10:00:00Z", None),
        ("2024-01-01T10:00:00Z", -1),
        ("2024-01-01T10:00:00Z", float("inf")),
        ("2024-01-01T10:00:00Z", True),
        ("2024-01-01T10:00:00Z", 3600001),
        ("1970-01-01T00:00:00Z", 1),
    )
    result = calculate_sessions(records)
    assert len(result) == 1
    assert result.iloc[0]["elapsed_ms"] == 0
    assert result.iloc[0]["listening_ms"] == 0
    assert calculate_sessions(_records()).empty
    assert calculate_sessions(pd.DataFrame()).empty


def test_overlapping_durations_can_exceed_elapsed_span():
    result = calculate_sessions(
        _records(("2024-01-01T10:00:00Z", 60000), ("2024-01-01T10:00:00Z", 60000))
    )
    assert result.iloc[0]["elapsed_ms"] == 60000
    assert result.iloc[0]["listening_ms"] == 120000


def _request(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "sessions-results.children",
            "outputs": {"id": "sessions-results", "property": "children"},
            "inputs": [
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
            ],
            "state": [],
            "changedPropIds": ["genres-period.value"],
        },
    )
    assert response.status_code == 200
    return json.dumps(response.get_json())


def test_sessions_dashboard_selects_utc_record_end_dates():
    records = _records(
        ("2024-01-01T00:40:00+02:00", 60000),
        ("2024-01-01T00:00:00Z", 3600000),
        ("2024-01-01T00:10:00Z", 1000),
        ("2024-01-02T00:00:00Z", 1000),
    )
    app = Dash(__name__)
    tab = SessionsTab({"records": records})
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    client = app.server.test_client()
    result = _request(client, "custom", start="2024-01-01", end="2024-01-01")
    assert "1 session" in result
    assert "Median elapsed session span: 70.0 minutes" in result
    assert "Longest elapsed session span: 70.0 minutes" in result
    assert "Median recorded listening time per session: 60.0 minutes" in result
    all_time = _request(client, "all")
    assert "2 sessions" in all_time
    assert "Longest elapsed session span: 91.0 minutes" in all_time
    assert "Median elapsed session span: 45.5 minutes" in all_time
    assert "No eligible" in _request(client, "year", 2022)


@pytest.mark.parametrize(
    ("period", "year", "start", "end"),
    [
        ("custom", None, None, None),
        ("custom", None, "2024-02-30", "2024-03-01"),
        ("custom", None, "2024-03-02", "2024-03-01"),
        ("year", True, None, None),
        ("year", None, None, None),
        ("unknown", None, None, None),
    ],
)
def test_invalid_period_replaces_previous_session_results(period, year, start, end):
    app = Dash(__name__)
    tab = SessionsTab({"records": _records(("2024-01-01T00:00:00Z", 60000))})
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    client = app.server.test_client()
    assert "1 session" in _request(client, "all")
    result = _request(client, period, year, start, end)
    assert "Choose a valid date range" in result
    assert "Median elapsed session span" not in result


def test_sessions_registered_with_shared_control(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    client = dashboard.server.test_client()
    assert "session" in _request(client, "all")
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "shared-period-control.style",
            "outputs": {"id": "shared-period-control", "property": "style"},
            "inputs": [{"id": "active-tab", "property": "data", "value": "sessions"}],
            "state": [],
            "changedPropIds": ["active-tab.data"],
        },
    )
    assert response.status_code == 200
    assert (
        response.get_json()["response"]["shared-period-control"]["style"]["display"]
        == "block"
    )


def test_missing_columns_and_no_eligible_records_are_not_reported_as_zero():
    for records, message in [
        (pd.DataFrame({"msPlayed": [1000]}), "unavailable"),
        (_records(("invalid", 1000)), "No eligible"),
        (_records(), "No eligible"),
    ]:
        app = Dash(__name__)
        tab = SessionsTab({"records": records})
        app.layout = tab.get_layout()
        tab.register_callbacks(app)
        assert message in _request(app.server.test_client(), "all")
        assert message in _request(app.server.test_client(), "year", 2024)


def test_pipeline_sessions_include_skips_but_not_unknown_or_overlong(history_dir):
    template = {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 1000,
        "conn_country": "GB",
        "master_metadata_track_name": "Song",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        template,
        {**template, "ts": "2024-01-01T10:30:01Z", "ms_played": 30000},
        {**template, "ts": "2024-01-01T12:00:00Z", "ms_played": 3600001},
        {**template, "ts": "2024-01-01T12:00:00Z", "ms_played": None},
        {**template, "ts": "invalid"},
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    sessions = calculate_sessions(data["records"])
    assert len(sessions) == 1
    assert sessions.iloc[0]["records"] == 2
    assert sessions.iloc[0]["listening_ms"] == 31000
    result = _request(DashboardApp(data).server.test_client(), "all")
    assert "1 session" in result and "unknown or invalid" in result
