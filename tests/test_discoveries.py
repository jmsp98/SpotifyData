"""Synthetic public Dash behaviour for first artist appearances."""

import json

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def test_discoveries_use_complete_history_before_selecting_period(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(timestamp, artist, duration, song="Song"):
        return {
            **template,
            "ts": timestamp,
            "ms_played": duration,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": song,
        }

    path.write_text(
        json.dumps(
            [
                record("2023-12-31T23:59:59Z", "Earlier", 0),
                record("2024-01-02T00:00:00Z", "Earlier", 60000),
                record("2024-01-01T00:15:00+01:00", "Offset", 60000),
                record("2024-01-01T00:00:00Z", "Short", 1000),
                record("2024-01-02T23:59:59Z", "Main", 60000, "Duet (feat. Guest)"),
                record("2024-01-02T14:00:00Z", "Main", 60000, "Dance - Mixer Remix"),
                record("2024-02-01T14:00:00Z", "Mixer", 60000),
                record("2023-01-01T00:00:00Z", "Uncertain", None),
                record("2024-01-02T13:00:00Z", "Uncertain", 60000),
                record("2023-01-01T00:00:00Z", "Case", 60000),
                record("2024-01-02T13:00:00Z", "case", 60000),
                record("2024-01-01T12:00:00Z", "Unknown", None),
                record("2024-01-01T12:00:00Z", "Overlong", 3600001),
                record(None, "Undated", 60000),
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    def discoveries(period, start=None, end=None, year=None):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "artist-discoveries.children",
                "outputs": {"id": "artist-discoveries", "property": "children"},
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
        return json.dumps(response.get_json()["response"]["artist-discoveries"])

    selected = discoveries("custom", "2024-01-01", "2024-01-02")
    assert all(
        name in selected
        for name in ("Short", "Main", "Guest", "Mixer", "Uncertain", '"case"')
    )
    assert all(
        name not in selected
        for name in ("Earlier", "Offset", "Unknown", "Overlong", "Undated")
    )
    assert "01 January 2024" in selected and "02 January 2024" in selected
    assert "unknown duration" in selected and "incomplete" in selected
    assert "exact credited name" in selected
    assert "Short" in discoveries("custom", "2024-01-01", "2024-01-01")
    assert "Earlier" not in discoveries("year", year=2024)
    all_time = discoveries("all")
    assert all(name in all_time for name in ("Earlier", "Offset", "Short", "Guest"))
    assert "Undated" not in all_time
    assert "No artist first appearances" in discoveries(
        "custom", "2025-01-01", "2025-01-02"
    )
    assert "Choose a valid date range" in discoveries("custom")
