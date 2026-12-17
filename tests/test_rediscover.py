"""Exercise rediscovery using synthetic listening history only."""

import json
from pathlib import Path

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def test_forgotten_song_journey(history_dir: Path) -> None:
    """A short recent record removes a song; a past favourite remains explorable."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Old favourite",
        "master_metadata_album_artist_name": "Artist A",
        "master_metadata_album_album_name": "Album",
        "spotify_track_uri": "spotify:track:0123456789ABCDEFGHIJKL",
    }
    records = [template.copy() for _ in range(25)]
    records += [
        {**template, "master_metadata_track_name": "Heard recently"} for _ in range(25)
    ]
    records += [
        {
            **template,
            "ts": "2023-12-01T12:00:00Z",
            "ms_played": 1000,
            "master_metadata_track_name": "Heard recently",
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Latest activity",
        },
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..rediscover-rules.children...rediscover-song-list.children..",
            "outputs": [
                {"id": "rediscover-rules", "property": "children"},
                {"id": "rediscover-song-list", "property": "children"},
            ],
            "inputs": [
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-years.value"],
        },
    )
    assert response.status_code == 200
    result = json.dumps(response.get_json())
    assert "Old favourite" in result
    assert "Heard recently" not in result
    assert "2024" in result
    no_matches = client.post(
        "/_dash-update-component",
        json={
            "output": "..rediscover-rules.children...rediscover-song-list.children..",
            "outputs": [
                {"id": "rediscover-rules", "property": "children"},
                {"id": "rediscover-song-list", "property": "children"},
            ],
            "inputs": [
                {"id": "rediscover-min-plays", "property": "value", "value": 26},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-min-plays.value"],
        },
    )
    assert no_matches.status_code == 200
    assert "No songs meet" in json.dumps(no_matches.get_json())
    detail = client.post(
        "/_dash-update-component",
        json={
            "output": "rediscover-detail.children",
            "outputs": {"id": "rediscover-detail", "property": "children"},
            "inputs": [
                {"id": "rediscover-selected", "property": "data", "value": 0},
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-selected.data"],
        },
    )
    assert detail.status_code == 200
    result = json.dumps(detail.get_json())
    assert "Old favourite" in result
    assert "2020" in result
    assert "Peak year: 2020 (25 plays)" in result
    assert "https://open.spotify.com/track/0123456789ABCDEFGHIJKL" in result

    records[0]["spotify_track_uri"] = "spotify:track:ABCDEFGHIJKLMNOPQRSTUV"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    conflict = client.post(
        "/_dash-update-component",
        json={
            "output": "rediscover-detail.children",
            "outputs": {"id": "rediscover-detail", "property": "children"},
            "inputs": [
                {"id": "rediscover-selected", "property": "data", "value": 0},
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-selected.data"],
        },
    )
    assert conflict.status_code == 200
    assert "Spotify link unavailable" in json.dumps(conflict.get_json())


def test_overlapping_files_currently_duplicate_records(history_dir: Path) -> None:
    """Overlapping exports currently count every record, including identical ones."""
    first = history_dir / "Streaming_History_Audio_2024.json"
    second = history_dir / "Streaming_History_Audio_copy.json"
    second.write_text(first.read_text(encoding="utf-8"), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    assert len(pipeline.get_all_data()["records"]) == 8
