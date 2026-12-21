"""Synthetic public dashboard requests for song repeat and concentration."""

import json

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def request_songs(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "songs-results.children",
            "outputs": {"id": "songs-results", "property": "children"},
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
    return json.dumps(response.get_json()["response"]["songs-results"]["children"])


def test_song_measures_use_qualifying_uri_plays_and_include_cutoff_ties(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(
        uri, duration=30000, artist="Artist A", date="2024-01-01", skipped=False
    ):
        return {
            **template,
            "ts": f"{date}T12:00:00Z",
            "master_metadata_track_name": "Shared title (feat. Guest)",
            "master_metadata_album_artist_name": artist,
            "spotify_track_uri": uri,
            "ms_played": duration,
            "skipped": skipped,
        }

    records = [
        record("song-a", skipped=True),
        record("song-a", artist="Artist B"),
        record("song-a", 30001),
    ]
    records += [record("song-b"), record("song-b")]
    records += [record(f"song-{i}") for i in range(10)]
    records += [
        record(None),
        record("song-a", 29999),
        record("song-a", 3600001),
        record("song-a", None),
    ]
    records += [record("song-a", date="2023-01-01")]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    selected = request_songs(client, "year", 2024)
    assert "15 of 16 qualifying plays have a song ID" in selected
    assert "2 of 12 songs were played at least twice" in selected
    assert "15 of 15 identified qualifying plays" in selected
    assert "12 songs including ties" in selected
    assert "listening time" in selected.lower()

    old = request_songs(client, "year", 2023)
    assert "1 of 1 qualifying plays have a song ID" in old
    assert "0 of 1 songs were played at least twice" in old
    assert "1 of 1 identified qualifying plays" in old


def test_missing_identifiers_and_empty_period_are_not_zero_percent(history_dir):
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    no_ids = request_songs(client, "year", 2024)
    assert "0 of 2 qualifying plays have a song ID" in no_ids
    assert (
        "No identified qualifying plays in this period; measures are unavailable"
        in no_ids
    )
    assert "Repeat: 0" not in no_ids
    empty = request_songs(client, "custom", start="2022-01-01", end="2022-01-01")
    assert "0 of 0 qualifying plays have a song ID" in empty
    assert "measures are unavailable" in empty


def test_concentration_includes_ties_at_tenth_but_not_lower_counts(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[1]
    records = [
        {**template, "spotify_track_uri": f"song-{number}"}
        for number in range(11)
        for _ in range(2)
    ] + [{**template, "spotify_track_uri": "less-played"}]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    selected = request_songs(
        DashboardApp(pipeline.get_all_data()).server.test_client(), "all"
    )
    assert "11 of 12 songs were played at least twice (91.7%)" in selected
    assert "22 of 23 identified qualifying plays (95.7%)" in selected
    assert "11 songs including ties" in selected


def test_duration_boundaries_and_blank_ids(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[1]
    records = [
        {**template, "spotify_track_uri": uri, "ms_played": duration, "skipped": flag}
        for uri, duration, flag in [
            ("same", 29999, False),
            ("same", 30000, True),
            ("same", 3600000, True),
            ("same", 3600001, False),
            ("same", None, False),
            ("   ", 30000, False),
            (None, 30000, False),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    result = request_songs(
        DashboardApp(pipeline.get_all_data()).server.test_client(), "all"
    )
    assert "2 of 4 qualifying plays have a song ID" in result
    assert "1 of 1 songs were played at least twice (100.0%)" in result
    assert "2 of 2 identified qualifying plays (100.0%)" in result
