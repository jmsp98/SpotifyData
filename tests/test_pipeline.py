"""Characterise observable pipeline results with synthetic history."""

from datetime import date
import json
from pathlib import Path

import pandas as pd

from src.pipeline.runner import RunPipeline


def test_play_threshold_and_album_identity(pipeline_data: dict) -> None:
    """A 30-second record counts, while a shorter record is excluded from rankings."""
    plays = pipeline_data["valid_plays"]
    assert set(plays["trackName"]) == {
        "Duet (feat. Guest)",
        "Dance (Mixer Remix)",
        "Solo",
    }
    assert set(plays["msPlayed"]) == {30000, 60000, 120000}

    albums = pipeline_data["plays_per_album"]
    assert set(
        zip(albums["albumName"], albums["artistName"], albums["play_count"])
    ) == {
        ("Shared", "Artist A", 1),
        ("Shared", "Artist B", 1),
        ("Other", "Mixer", 1),
    }
    assert pipeline_data["play_summary"].iloc[0]["total_time_minutes"] == 4.0


def test_summary_counts_plays_but_retains_skip_time_and_records(
    pipeline_data: dict,
) -> None:
    """Summary counts exclude skips, but listening time and skip history retain them."""
    summary = pipeline_data["play_summary"].iloc[0]
    assert summary["total_plays"] == 3
    assert summary["unique_songs"] == 3
    assert summary["total_time_minutes"] == 4.0
    assert list(pipeline_data["skips"]["trackName"]) == ["Brief"]


def test_duration_boundaries_flags_and_invalid_values(history_dir: Path) -> None:
    """Only trustworthy durations determine plays, skips and listening time."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = []
    for index, (duration, flag) in enumerate(
        [
            (29999, False),
            (30000, True),
            (30001, True),
            (0, False),
            (-1, True),
            (None, False),
            ("bad", False),
            (-100, False),
            (60000, False),
        ]
    ):
        records.append(
            {
                "ts": f"2024-01-01T00:{index:02d}:00Z",
                "ms_played": duration,
                "skipped": flag,
                "ip_addr": "192.0.2.1",
                "incognito_mode": True,
                "conn_country": "ZZ",
                "master_metadata_track_name": f"Track {index}",
                "master_metadata_album_artist_name": "Artist",
                "master_metadata_album_album_name": "Album",
            }
        )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert set(data["valid_plays"]["trackName"]) == {"Track 1", "Track 2", "Track 8"}
    assert set(data["skips"]["trackName"]) == {"Track 0", "Track 3"}
    assert not {"ipAddress", "incognitoMode", "skipped"} & set(data["skips"].columns)
    assert not {"ipAddress", "incognitoMode"} & set(data["valid_plays"].columns)
    assert data["play_summary"].iloc[0]["total_plays"] == 3
    assert data["play_summary"].iloc[0]["unknown_durations"] == 4
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 2.5


def test_long_records_are_plays_and_retain_listening_time(history_dir: Path) -> None:
    """An hour-plus duration is not repaired using a nearby record's timestamp."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(ms_played=3600001, ts="2024-01-01T10:00:00Z", conn_country="ZZ")
    records[1].update(ms_played=29999, ts="2024-01-01T10:00:01Z", conn_country="ZZ")
    path.write_text(json.dumps(records[:2]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["valid_plays"]["msPlayed"].tolist() == [3600001]
    assert data["play_summary"].iloc[0]["total_plays"] == 1
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 60.5
    assert data["listeningpattern_daily"]["hours_listened"].sum() == 3630000 / 3600000
    assert data["listeningpattern_hourly"]["avg_minutes_listened"].sum() == 60.5


def test_extremely_long_duration_does_not_expand_per_hour(history_dir: Path) -> None:
    """Large epoch-bounded durations do not create one record per hour."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(ms_played=10**12, ts="2024-01-01T10:00:00Z", conn_country="ZZ")
    path.write_text(json.dumps(records[:1]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["valid_plays"]["msPlayed"].tolist() == [10**12]
    assert data["play_summary"].iloc[0]["total_plays"] == 1
    assert len(data["listeningpattern_hourly"]) == 24
    assert (
        abs(
            data["listeningpattern_hourly"]["avg_minutes_listened"].sum()
            - 10**12 / 60000
        )
        < 0.001
    )


def test_unsigned_overflow_durations_are_unknown(history_dir: Path) -> None:
    """Unsigned maximum values cannot wrap aggregate listening time."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ms_played": value} for value in [2**64 - 1, 2**64 - 1, 60000]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["unknown_durations"] == 2
    assert data["play_summary"].iloc[0]["total_plays"] == 1
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 1.0
    assert data["valid_plays"]["msPlayed"].dtype == "float64"


def test_epoch_bound_and_invalid_timestamps(history_dir: Path) -> None:
    """Only durations that fit after the epoch can be classified."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": ts,
            "ms_played": duration,
            "master_metadata_track_name": name,
        }
        for ts, duration, name in [
            ("1970-01-01T04:00:00Z", 14400000, "At bound"),
            ("1970-01-01T04:00:00Z", 14400001, "Above bound"),
            ("1970-01-01T00:00:00Z", 0, "Epoch zero"),
            ("1970-01-01T00:00:00.000500Z", 0.5, "Fractional bound"),
            ("1970-01-01T00:00:00.000500Z", 0.6, "Above fractional bound"),
            ("1969-12-31T23:59:59Z", 0, "Before epoch"),
            ("not a timestamp", 60000, "Invalid timestamp"),
            (None, 60000, "Missing timestamp"),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert set(data["valid_plays"]["trackName"]) == {"At bound"}
    assert set(data["skips"]["trackName"]) == {"Epoch zero", "Fractional bound"}
    assert data["play_summary"].iloc[0]["unknown_durations"] == 5
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 240


def test_massive_floats_do_not_overflow_listening_totals(history_dir: Path) -> None:
    """Multiple huge finite numbers are unknown rather than summing to infinity."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [{**template, "ms_played": value} for value in [1e308, 1e308, 7200000]]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["unknown_durations"] == 2
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 120
    assert data["plays_per_artist"].iloc[0]["time_played_mins"] == 120


def test_unrepresentable_integer_duration_is_unknown(history_dir: Path) -> None:
    """Integer conversion must not crash on values outside float64 range."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))[:1]
    records[0]["ms_played"] = 10**400
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    assert pipeline.get_all_data()["play_summary"].iloc[0]["unknown_durations"] == 1


def test_missing_timestamp_column_makes_durations_unknown(history_dir: Path) -> None:
    """A history with no timestamps is not classified or counted as time."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        del record["ts"]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["unknown_durations"] == 4
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 0


def test_far_future_timestamp_does_not_overflow_epoch_bound(history_dir: Path) -> None:
    """The epoch calculation supports parsed dates outside nanosecond range."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))[:1]
    records[0].update(ts="2500-01-01T00:00:00Z", ms_played=7200000)
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 120


def test_artist_and_album_time_includes_skips_without_inflating_rankings(
    pipeline_data: dict,
) -> None:
    """The same artist and album receive skip time but not an extra play."""
    artist = pipeline_data["plays_per_artist"].set_index("artistName").loc["Artist A"]
    album = (
        pipeline_data["plays_per_album"]
        .set_index(["albumName", "artistName"])
        .loc[("Shared", "Artist A")]
    )
    assert artist["play_count"] == 1
    assert artist["time_played_mins"] == 1.0
    assert album["play_count"] == 1
    assert album["time_played_mins"] == 1.0


def test_history_with_no_known_durations_is_not_classified(history_dir: Path) -> None:
    """A missing duration column does not create plays, skips or listening time."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        del record["ms_played"]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["valid_plays"].empty
    assert data["skips"].empty
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    assert data["play_summary"].iloc[0]["unknown_durations"] == 4
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 0


def test_featured_and_remix_artists_are_expanded(pipeline_data: dict) -> None:
    """Artist rankings credit the main, featured and remix roles."""
    expanded = pipeline_data["expanded_valid_plays"]
    roles = set(
        zip(expanded["artistName"], expanded["artist_role"], expanded["trackName"])
    )
    assert ("Artist A", "main", "Duet (feat. Guest)") in roles
    assert ("Guest", "featured", "Duet (feat. Guest)") in roles
    assert ("Artist B", "main", "Dance (Mixer Remix)") in roles
    assert ("Mixer", "remix", "Dance (Mixer Remix)") in roles


def test_featured_artist_resolution_uses_same_context_for_plays_and_time(
    history_dir: Path,
) -> None:
    """A skip-only main artist can also be the featured artist on a play."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(
        master_metadata_album_artist_name="A and B",
        master_metadata_track_name="Brief",
    )
    records[1].update(master_metadata_track_name="Duet (feat. A and B)")
    path.write_text(json.dumps(records[:2]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    artist = data["plays_per_artist"].set_index("artistName").loc["A and B"]
    assert artist["play_count"] == 1
    assert artist["time_played_mins"] == 1.0
    assert set(data["expanded_valid_plays"]["artistName"]) == {"Artist A", "A and B"}
    assert (
        data["plays_per_artist_year"]
        .set_index("artistName")
        .loc["A and B", "time_played_mins"]
        == 1.0
    )
    assert (
        data["plays_per_artist_day"]
        .set_index("artistName")
        .loc["A and B", "time_played_mins"]
        == 1.0
    )


def test_offset_timestamp_is_normalised_to_utc(pipeline_data: dict) -> None:
    """An offset timestamp near midnight belongs to the previous UTC year."""
    play = pipeline_data["valid_plays"].set_index("trackName").loc["Duet (feat. Guest)"]
    assert play["timestamp"] == pd.Timestamp("2023-12-31 23:15:00")
    assert play["date"] == date(2023, 12, 31)
    assert play["year"] == 2023
    years = pipeline_data["plays_per_year"].set_index("trackName")
    assert years.loc["Duet (feat. Guest)", "year"] == 2023


def test_daily_listening_uses_country_timezone(pipeline_data: dict) -> None:
    """A summer GB record near midnight contributes to the next local date."""
    daily = pipeline_data["listeningpattern_daily"].set_index("date")
    assert daily.loc[date(2024, 7, 1), "hours_listened"] == 0
    assert daily.loc[date(2024, 7, 2), "hours_listened"] == 120000 / 3600000
    assert daily.loc[date(2024, 1, 1), "hours_listened"] == 60000 / 3600000
