"""Synthetic requests through the public album profile callbacks."""

import json

import pytest
from dash import Dash

from src.dashboard.tabs.albums import AlbumsTab
from src.pipeline.runner import RunPipeline


@pytest.fixture
def app(pipeline_data):
    app = Dash(__name__)
    tab = AlbumsTab(pipeline_data)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    return app


def profile(app, album, artist, period="all", year=None, start=None, end=None):
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "album-profile-data.data",
            "outputs": {"id": "album-profile-data", "property": "data"},
            "inputs": [
                {
                    "id": "album-search",
                    "property": "value",
                    "value": json.dumps([album, artist]),
                },
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
                {"id": "albums-render-request", "property": "data", "value": "test"},
            ],
            "state": [],
            "changedPropIds": ["album-search.value"],
        },
    )
    assert response.status_code == 200
    payload = response.get_json()["response"]["album-profile-data"]["data"]
    assert payload["selection"] == [
        json.dumps([album, artist]),
        period,
        year,
        start,
        end,
        "test",
    ]
    return json.dumps(payload["children"])


def test_same_title_exact_artist_and_utc_period(app):
    alpha = profile(app, "Shared", "Artist A", "year", 2023)
    beta = profile(app, "Shared", "Artist B", "year", 2024)
    assert "Brief" in alpha and "Duet" in alpha and "Dance" not in alpha
    assert "Dance" in beta and "Brief" not in beta
    assert "2023" in alpha and "2024" in beta
    assert "complete tracklist" in alpha
    assert "No included records" in profile(app, "Shared", "Artist A", "year", 2024)


def test_skip_only_and_invalid_identity(app):
    result = profile(app, "Shared", "Artist A", "year", 2023)
    assert "Brief" in result and "29.999" in result
    assert "1 plays" in result
    assert "Select an observed album" in profile(app, "Shared", "Missing")


def test_skip_only_album_is_searchable_and_has_time(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append({**records[0], "master_metadata_album_album_name": "Skip only"})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    tab = AlbumsTab(pipeline.get_all_data())
    app = Dash(__name__)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    layout = app.server.test_client().get("/_dash-layout").get_data(as_text=True)
    assert "Skip only - Artist A" in layout
    result = profile(app, "Skip only", "Artist A")
    assert "0 plays" in result and "29.999 seconds" in result
    assert "Brief" in result


def test_custom_dates_include_utc_boundary_and_exclude_other_year(app):
    result = profile(
        app, "Shared", "Artist A", "custom", start="2023-12-31", end="2023-12-31"
    )
    assert "1 plays" in result and "59.999 seconds" in result
    assert "December 2023" in result and "January 2024" not in result
    assert "No included records" in profile(
        app, "Shared", "Artist B", "custom", start="2022-01-01", end="2022-12-31"
    )
    assert "Choose a valid date range" in profile(
        app, "Shared", "Artist A", "custom", start="2024-01-02", end="2024-01-01"
    )


def test_search_handles_names_with_delimiters_and_quotes(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "master_metadata_album_album_name": 'Album ||| "A"',
            "master_metadata_album_artist_name": "Artist|",
        }
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    tab = AlbumsTab(pipeline.get_all_data())
    app = Dash(__name__)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    assert "Brief" in profile(app, 'Album ||| "A"', "Artist|")


def test_large_listening_time_is_readable_and_preserves_milliseconds(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T10:00:00Z",
            "ms_played": 1_000_000,
            "master_metadata_album_album_name": "Long",
            "master_metadata_track_name": "Long track",
        }
        for _ in range(1001)
    ]
    records.append({**records[0], "ms_played": 123})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    tab = AlbumsTab(pipeline.get_all_data())
    app = Dash(__name__)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = profile(app, "Long", "Artist A")
    assert result.count("278 hours 3 minutes 20.123 seconds") == 3
    assert "e+" not in result


def test_duration_thresholds_and_fractional_milliseconds(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T10:00:00Z",
            "master_metadata_album_album_name": "Thresholds",
            "master_metadata_track_name": name,
            "ms_played": duration,
        }
        for name, duration in [
            ("Below minute", 59999),
            ("Minute", 60000),
            ("Hour", 3600000),
            ("Fraction", 0.125),
            ("Tiny", 0.000000000000000000000000000001),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    tab = AlbumsTab(pipeline.get_all_data())
    app = Dash(__name__)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = profile(app, "Thresholds", "Artist A")
    assert "59.999 seconds" in result
    assert "1 minute 0 seconds" in result
    assert "1 hour 0 minutes 0 seconds" in result
    assert "0.000125 seconds" in result
    assert "0.000000000000000000000000000000001 seconds" in result
    assert "1 hour 1 minute 59.999125000000000000000000000000001 seconds" in result
