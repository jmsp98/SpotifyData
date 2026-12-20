"""Day timeline journeys using synthetic exports only."""

import json

import pandas as pd

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.day import DayTab
from src.pipeline.runner import RunPipeline


def _update(client, date):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "day-timeline-content.children",
            "outputs": {"id": "day-timeline-content", "property": "children"},
            "inputs": [{"id": "day-date", "property": "value", "value": date}],
            "state": [],
            "changedPropIds": ["day-date.value"],
        },
    )
    assert response.status_code == 200
    return json.dumps(response.get_json())


def test_day_timeline_pipeline_and_callback(history_dir):
    template = {
        "ts": "2024-01-01T00:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "First",
        "master_metadata_album_artist_name": "Artist A",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        {
            **template,
            "ts": "2023-12-31T23:59:59Z",
            "master_metadata_track_name": "Previous",
        },
        template,
        {**template, "ms_played": 1000, "master_metadata_track_name": "Second"},
        {
            **template,
            "ts": "2024-01-02T00:00:00+01:00",
            "master_metadata_track_name": "Late",
            "master_metadata_album_artist_name": "Artist B",
        },
        {
            **template,
            "ts": "2024-01-02T00:00:00Z",
            "master_metadata_track_name": "Next",
        },
        {
            **template,
            "ms_played": None,
            "master_metadata_track_name": "Unknown duration",
        },
        {**template, "ts": "invalid", "master_metadata_track_name": "Unknown date"},
        {**template, "ts": "invalid", "ms_played": 3600001},
        {**template, "ms_played": 3600001, "master_metadata_track_name": "Overlong"},
        {**template, "master_metadata_track_name": None},
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["records"]["trackName"].tolist() == [
        "Previous",
        "First",
        "Second",
        "Late",
        "Next",
    ]
    assert data["unknown_duration_timestamps"]["timestamp"].isna().sum() == 2
    assert data["overlong_records"]["timestamp"].notna().all()
    client = DashboardApp(data).server.test_client()
    result = _update(client, "2024-01-01")
    assert "1 January 2024" in result and "UTC" in result
    assert "1 minute 1 second" in result
    assert "2 qualifying plays" in result
    assert "2 artists" in result and "3 songs" in result
    assert result.index("First") < result.index("Second") < result.index("Late")
    assert "Previous" not in result and "Next" not in result
    assert "1 record with unknown or invalid duration" in result
    assert "1 overlong record" in result
    assert "2 undated records" in result
    assert "does not prove" in result
    empty = _update(client, "2024-01-03")
    assert "No included records" in empty
    assert "does not prove" in empty
    assert "Select a date" in _update(client, None)
    assert "Select a date" in _update(client, "not-a-date")
    selected = client.post(
        "/_dash-update-component",
        json={
            "output": "..day-date.value...day-observed.value..",
            "outputs": [
                {"id": "day-date", "property": "value"},
                {"id": "day-observed", "property": "value"},
            ],
            "inputs": [
                {"id": "day-observed", "property": "value", "value": "2023-12-31"},
                {"id": "day-date", "property": "value", "value": "2024-01-02"},
            ],
            "state": [],
            "changedPropIds": ["day-observed.value"],
        },
    )
    assert selected.status_code == 200
    assert selected.get_json()["response"]["day-date"]["value"] == "2023-12-31"
    assert "Previous" in _update(client, "2023-12-31")


def test_timeline_without_dated_records(pipeline_data):
    data = dict(pipeline_data)
    data["records"] = data["records"].iloc[:0]
    dashboard = DashboardApp(data)
    client = dashboard.server.test_client()
    assert "No included records" in _update(client, "2024-01-01")
    layout = dashboard._tabs["day"].get_layout()
    assert "No dated included records" in str(layout)


def test_blank_identifiers_are_included_but_null_identifiers_are_excluded(history_dir):
    template = {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Known song",
        "master_metadata_album_artist_name": "Known artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        template,
        {**template, "master_metadata_track_name": "   "},
        {**template, "master_metadata_album_artist_name": "\t "},
        {**template, "master_metadata_track_name": ""},
        {**template, "master_metadata_track_name": None},
        {**template, "master_metadata_album_artist_name": None},
        {**template, "master_metadata_track_name": " ", "episode_name": "Podcast"},
        {**template, "ts": "invalid", "master_metadata_track_name": " "},
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert len(data["records"]) == 4
    result = _update(DashboardApp(data).server.test_client(), "2024-01-01")
    assert "4 qualifying plays" in result
    assert "1 artist;" in result and "1 song " in result
    assert result.count("Unknown song by Known artist") == 2
    assert "Known song by Unknown artist" in result
    assert "null song or artist" in result
    assert "blank" in result
    assert "1 undated record" in result


def test_ties_and_duration_boundaries(history_dir):
    template = {
        "ts": "2024-01-01T10:00:00.123Z",
        "ms_played": 0,
        "conn_country": "GB",
        "master_metadata_track_name": "Zero",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        {**template, "master_metadata_track_name": f"Track {i}"} for i in range(25)
    ]
    records += [
        {**template, "ms_played": 3600000, "master_metadata_track_name": "One hour"},
        {**template, "ms_played": 0.5, "master_metadata_track_name": "Fraction"},
        {**template, "ms_played": -1, "master_metadata_track_name": "Negative"},
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["records"]["trackName"].tolist() == [
        *(f"Track {i}" for i in range(25)),
        "One hour",
        "Fraction",
    ]
    result = _update(DashboardApp(data).server.test_client(), "2024-01-01")
    assert "1 hour 0.0005 seconds" in result
    assert "1 qualifying play" in result
    assert "10:00:00.123 UTC" in result
    assert "1 record with unknown or invalid duration" in result
    assert "Negative by" not in result


def test_non_string_names_are_displayed_and_counted_consistently():
    data = {
        "records": pd.DataFrame(
            [
                {
                    "timestamp": "2024-01-01",
                    "artistName": 7,
                    "trackName": 42,
                    "msPlayed": 30000,
                },
                {
                    "timestamp": "2024-01-01",
                    "artistName": "7",
                    "trackName": "42",
                    "msPlayed": 30000,
                },
                {
                    "timestamp": "2024-01-01",
                    "artistName": None,
                    "trackName": 0,
                    "msPlayed": 30000,
                },
                {
                    "timestamp": "2024-01-01",
                    "artistName": 7,
                    "trackName": " ",
                    "msPlayed": 30000,
                },
            ]
        ),
        "unknown_duration_timestamps": pd.DataFrame({"timestamp": []}),
        "overlong_records": pd.DataFrame({"timestamp": []}),
    }
    result = str(DayTab(data)._build_day("2024-01-01"))
    assert result.count("42 by 7") == 2
    assert "0 by Unknown artist" in result
    assert "Unknown song by 7" in result
    assert "1 artist; 1 song " in result


def test_undated_rows_are_reported_by_source_without_double_counting():
    data = {
        "records": pd.DataFrame(
            [
                {
                    "timestamp": "2024-01-01",
                    "artistName": "Artist",
                    "trackName": "Song",
                    "msPlayed": 30000,
                },
                {
                    "timestamp": None,
                    "artistName": "Artist",
                    "trackName": "Song",
                    "msPlayed": 30000,
                },
                {
                    "timestamp": "invalid",
                    "artistName": "Artist",
                    "trackName": "Song",
                    "msPlayed": 30000,
                },
            ]
        ),
        "unknown_duration_timestamps": pd.DataFrame(
            {"timestamp": [None, "2024-01-01"]}
        ),
        "overlong_records": pd.DataFrame(
            {"timestamp": [None, "invalid", None, "2024-01-01"]}
        ),
    }
    tab = DayTab(data)
    for selected in (None, "2024-01-01", "2024-01-02"):
        result = str(tab._build_day(selected))
        assert "2 undated included records" in result
        assert "1 undated record with unknown or invalid duration" in result
        assert "3 undated overlong records" in result
        assert "cannot be assigned to a day" in result
    result = str(tab._build_day("2024-01-01"))
    assert "1 record with unknown or invalid duration" in result
    assert "1 overlong record" in result
