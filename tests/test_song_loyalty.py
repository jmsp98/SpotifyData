"""Synthetic public dashboard requests for song repeat and concentration."""

import json

import pandas as pd
from dash import html

from src.dashboard.app import DashboardApp
from src.dashboard.song_loyalty import build_song_loyalty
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
        {
            **template,
            "ts": "2024-06-01T12:00:00Z",
            "spotify_track_uri": f"song-{number}",
        }
        for number in range(11)
        for _ in range(2)
    ] + [
        {
            **template,
            "ts": f"{year}-06-01T12:00:00Z",
            "spotify_track_uri": "less-played",
        }
        for year in (2024, 2023, 2023, 2023)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    selected = request_songs(client, "year", 2024)
    assert "11 of 12 songs were played at least twice (91.7%)" in selected
    assert "22 of 23 identified qualifying plays (95.7%)" in selected
    assert "11 songs including ties" in selected
    all_history = request_songs(client, "all")
    assert "12 of 12 songs were played at least twice (100.0%)" in all_history
    assert "26 of 26 identified qualifying plays (100.0%)" in all_history
    assert "12 songs including ties" in all_history


def test_tied_artists_do_not_duplicate_or_split_song_id_measures(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[1]
    records = [
        {
            **template,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": title,
            "spotify_track_uri": song,
        }
        for artist, song, title in [
            ("Artist A", "shared", "Duet (feat. Artist B)"),
            ("Artist A", "a-only", "Solo A"),
            ("Artist B", "shared", "Duet"),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    artists = data["plays_per_artist"].set_index("artistName")
    assert artists.loc["Artist A", "play_count"] == 2
    assert artists.loc["Artist B", "play_count"] == 2
    expanded = data["expanded_valid_plays"]
    duet = expanded.loc[expanded["trackName"] == "Duet (feat. Artist B)"]
    assert set(zip(duet["artistName"], duet["artist_role"])) == {
        ("Artist A", "main"),
        ("Artist B", "featured"),
    }
    assert len(duet) == 2
    assert len(data["records"]) == 3
    result = request_songs(DashboardApp(data).server.test_client(), "all")
    assert "3 of 3 qualifying plays have a song ID" in result
    assert "1 of 2 songs were played at least twice (50.0%)" in result
    assert "3 of 3 identified qualifying plays (100.0%)" in result
    assert "2 songs including ties" in result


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


def test_returning_and_peak_listening_follow_selected_period(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(song, timestamp, duration=30000):
        return {
            **template,
            "ts": timestamp,
            "master_metadata_track_name": song,
            "spotify_track_uri": song,
            "ms_played": duration,
        }

    records = [
        record("Sustained", "2024-01-31T23:30:00Z"),
        record("Sustained", "2024-02-01T01:00:00+01:00"),
        record("Sustained", "2024-03-01T00:00:00Z"),
        record("Sustained", "2024-04-01T00:00:00Z"),
        record("Burst", "2024-02-10T00:00:00Z"),
        record("Burst", "2024-02-10T01:00:00Z"),
        record("Burst", "2024-02-10T02:00:00Z"),
        record("Burst", "2024-02-11T00:00:00Z"),
        record("Sustained", "2024-05-01T00:00:00Z", 29999),
        record("Burst", "2024-06-01T00:00:00Z", 3600001),
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    result = json.loads(request_songs(client, "all"))
    section = result[0]["props"]["children"]
    text = json.dumps(section)
    assert "31 January 2024 to 01 May 2024" in text
    assert "Observation span of all included records" in text
    assert (
        "including records for other songs and below the qualifying-play threshold"
        in text
    )
    assert "earliest month is shown when tied" in text
    table = next(item for item in section if item.get("type") == "Div")
    rows = table["props"]["children"]["props"]["children"][1]["props"]["children"]
    values = [
        [cell["props"]["children"] for cell in row["props"]["children"]] for row in rows
    ]
    assert values == [
        ["Burst", "Artist A", "4", "2.00", "2", "1", "February 2024: 4 plays"],
        ["Sustained", "Artist A", "4", "2.50", "4", "4", "January 2024: 1 play"],
    ]

    february = request_songs(client, "custom", start="2024-02-01", end="2024-02-29")
    assert "01 February 2024 to 11 February 2024" in february
    assert "February 2024: 4 plays" in february
    assert "January 2024: 1 play" not in february
    section = json.loads(february)[0]["props"]["children"]
    table = next(item for item in section if item.get("type") == "Div")
    rows = table["props"]["children"]["props"]["children"][1]["props"]["children"]
    values = [
        [cell["props"]["children"] for cell in row["props"]["children"]] for row in rows
    ]
    assert values == [
        ["Burst", "Artist A", "4", "2.00", "2", "1", "February 2024: 4 plays"],
        ["Sustained", "Artist A", "1", "0.50", "1", "1", "February 2024: 1 play"],
    ]


def test_listening_minutes_include_only_valid_durations_for_the_same_song_id():
    records = pd.DataFrame(
        {
            "msPlayed": [30000, 3600000, 29999, 0, 3600001, -1, None, 60000],
            "spotifyTrackURI": [" song-a "] * 7 + ["song-b"],
            "timestamp": ["2024-01-01T00:00:00Z"] * 8,
            "trackName": ["A"] * 7 + ["B"],
            "artistName": ["Artist"] * 8,
        }
    )
    section = build_song_loyalty(records)
    table = next(child for child in section.children if isinstance(child, html.Div))
    rows = table.children.children[1].children
    values = [[cell.children for cell in row.children] for row in rows]
    assert values[0] == ["A", "Artist", "2", "61.00", "1", "1", "January 2024: 2 plays"]
    assert values[1] == ["B", "Artist", "1", "1.00", "1", "1", "January 2024: 1 play"]


def test_returning_measures_handle_missing_dates_and_song_names():
    records = pd.DataFrame(
        {
            "msPlayed": [30000, 3600000, 30000],
            "spotifyTrackURI": ["song-a", "song-a", "song-b"],
            "timestamp": ["2024-01-01T00:00:00Z", None, None],
            "trackName": ["A", "A", None],
            "artistName": ["Artist", "Artist", None],
        }
    )
    result = json.dumps(
        build_song_loyalty(records), default=lambda value: value.to_plotly_json()
    )
    assert "01 January 2024 to 01 January 2024" in result
    assert "Undated plays are included in totals" in result
    assert "Unknown song" in result
    assert "Unknown artist" in result
    assert "Unavailable" in result

    records["timestamp"] = None
    result = json.dumps(
        build_song_loyalty(records), default=lambda value: value.to_plotly_json()
    )
    assert "no dated records in this period" in result
    assert "Unavailable" in result


def test_returning_table_uses_first_nonblank_name_and_artist_per_id():
    records = pd.DataFrame(
        {
            "msPlayed": [30000, 30000, 30000, 30000, 29999, 30000],
            "spotifyTrackURI": ["song-a"] * 5 + ["song-b"],
            "timestamp": ["2024-01-01T00:00:00Z"] * 6,
            "trackName": [" ", "First title", "Later title", None, "Skip", None],
            "artistName": [None, " ", "First artist", "Later artist", "Skip", " "],
        }
    )
    section = build_song_loyalty(records)
    table = next(child for child in section.children if isinstance(child, html.Div))
    rows = table.children.children[1].children
    values = [[cell.children for cell in row.children] for row in rows]
    assert values[0] == [
        "First title",
        "First artist",
        "4",
        "2.50",
        "1",
        "1",
        "January 2024: 4 plays",
    ]
    assert values[1] == [
        "Unknown song",
        "Unknown artist",
        "1",
        "0.50",
        "1",
        "1",
        "January 2024: 1 play",
    ]


def test_returning_table_breaks_ties_at_ten_by_song_id():
    records = pd.DataFrame(
        {
            "msPlayed": [30000] * 11,
            "spotifyTrackURI": [f"song-{number:02}" for number in range(10, -1, -1)],
            "timestamp": ["2024-01-01T00:00:00Z"] * 11,
            "trackName": [f"Track {number:02}" for number in range(10, -1, -1)],
            "artistName": ["Artist"] * 11,
        }
    )
    result = json.dumps(
        build_song_loyalty(records), default=lambda value: value.to_plotly_json()
    )
    assert "11 songs including ties" in result
    assert "Track 00" in result and "Track 09" in result
    assert "Track 10" not in result
