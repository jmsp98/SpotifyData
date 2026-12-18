"""Characterise observable pipeline results with synthetic history."""

from datetime import date
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from src.pipeline.runner import RunPipeline
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.period import select_period


def test_period_recomputes_cached_pipeline_results_without_double_counting(
    pipeline_data: dict, history_dir: Path, tmp_path: Path
) -> None:
    """A UTC day keeps skips in time and preserves resolved artist credits."""
    from src.dashboard.cache import compute_raw_data_hash, load_cache, save_cache

    cache_dir = tmp_path / "period-cache"
    save_cache(
        pipeline_data,
        history_dir,
        cache_dir,
        source_hash=compute_raw_data_hash(history_dir),
    )
    cached = load_cache(cache_dir)
    result = select_period(
        cached, "custom", start_date="2023-12-31", end_date="2023-12-31"
    )
    assert result["play_summary"].iloc[0]["total_plays"] == 1
    assert result["records"]["msPlayed"].sum() == 59999
    assert result["listeningpattern_daily"]["hours_listened"].sum() == pytest.approx(
        59999 / 3600000
    )
    assert result["skips"]["msPlayed"].tolist() == [29999]
    assert set(result["plays_per_artist"]["artistName"]) == {"Artist A", "Guest"}
    assert result["plays_per_song"]["play_count"].sum() == 1
    assert result["plays_per_album"]["time_played_mins"].iloc[0] == 1.0
    assert len(cached["records"]) == 4


def test_period_year_rolling_and_empty_results(pipeline_data: dict) -> None:
    """Year and rolling ranges use inclusive UTC calendar dates, including leap days."""
    year = select_period(pipeline_data, "year", year=2024)
    assert year["play_summary"].iloc[0]["total_plays"] == 2
    assert year["records"]["msPlayed"].sum() == 180000
    rolling = select_period(pipeline_data, "rolling", today=date(2024, 12, 31))
    assert rolling["play_summary"].iloc[0]["total_plays"] == 2
    empty = select_period(pipeline_data, "year", year=2022)
    assert empty["play_summary"].iloc[0]["total_plays"] == 0
    assert empty["records"].empty
    assert empty["listeningpattern_daily"].empty
    assert empty["plays_per_artist"].empty
    for key in (
        "plays_per_artist",
        "plays_per_artist_day",
        "plays_per_artist_year",
        "plays_per_song",
        "plays_per_year",
        "plays_per_album",
        "plays_per_album_year",
    ):
        assert empty[key].columns.tolist() == pipeline_data[key].columns.tolist()
    assert select_period(pipeline_data, "all")["play_summary"].equals(
        pipeline_data["play_summary"]
    )


@pytest.mark.parametrize(
    "arguments",
    [
        {"period": "unknown"},
        {"period": "year", "year": None},
        {"period": "custom", "start_date": "2024-01-02", "end_date": "2024-01-01"},
        {
            "period": "custom",
            "start_date": "2024-01-01T00:00:00",
            "end_date": "2024-01-02",
        },
    ],
)
def test_period_rejects_invalid_selection(pipeline_data: dict, arguments: dict) -> None:
    with pytest.raises(ValueError, match="valid date range"):
        select_period(pipeline_data, **arguments)


def test_period_counts_only_dated_unknown_durations(history_dir: Path) -> None:
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend(
        [
            {**records[0], "ms_played": None},
            {**records[0], "ts": "2024-01-02T00:00:00Z", "ms_played": None},
            {**records[0], "ts": "invalid", "ms_played": 1000},
        ]
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["unknown_durations"] == 3
    result = select_period(data, "year", year=2023)
    assert result["play_summary"].iloc[0]["unknown_durations"] == 1
    assert result["undated_unknown_durations"] == 1
    assert set(result["unknown_duration_timestamps"].columns) == {"timestamp"}


@pytest.mark.parametrize("today", [date(2024, 2, 29), date(2025, 2, 28)])
def test_period_rolling_leap_day_boundaries(pipeline_data: dict, today: date) -> None:
    end = pd.Timestamp(today)
    start = end - pd.DateOffset(months=12) + pd.Timedelta(days=1)
    data = {**pipeline_data}
    for key in ("records", "expanded_records"):
        frame = pd.concat([pipeline_data[key].iloc[[0]]] * 4, ignore_index=True)
        frame["timestamp"] = [
            start - pd.Timedelta(seconds=1),
            start,
            end + pd.Timedelta(hours=23, minutes=59),
            end + pd.Timedelta(days=1),
        ]
        data[key] = frame
    result = select_period(data, "rolling", today=today)
    assert len(result["records"]) == 2
    assert result["records"]["timestamp"].tolist() == [
        start,
        end + pd.Timedelta(hours=23, minutes=59),
    ]


def test_period_preserves_existing_repeated_artist_credits(history_dir: Path) -> None:
    """Featured plus remix credits retain the existing all-time multiplicity."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "ts": "2024-01-01T10:00:00Z",
            "ms_played": 60000,
            "master_metadata_track_name": "Song (feat. Mixer) (Mixer Remix)",
        }
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    result = select_period(
        data,
        "custom",
        start_date="2024-01-01",
        end_date="2024-01-01",
    )
    credits = result["expanded_records"]
    credits = credits[credits["trackName"].str.startswith("Song")]
    assert credits.loc[credits["artistName"] == "Mixer", "artist_role"].tolist() == [
        "featured",
        "remix",
        "remix",
    ]
    assert (
        data["plays_per_artist"].set_index("artistName").loc["Mixer", "play_count"] == 5
    )
    assert (
        result["plays_per_artist"].set_index("artistName").loc["Mixer", "play_count"]
        == 4
    )


def test_period_filters_overlong_review_records(history_dir: Path) -> None:
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend(
        [
            {**records[0], "ts": "2023-12-31T23:59:59Z", "ms_played": 3600001},
            {**records[0], "ts": "2024-01-01T00:00:00Z", "ms_played": 3600002},
        ]
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["overlong_records"]["msPlayed"].tolist() == [3600001, 3600002]
    result = select_period(data, "year", year=2024)
    assert result["overlong_records"]["msPlayed"].tolist() == [3600002]
    assert len(data["overlong_records"]) == 2


def test_period_handles_zero_duration_only(history_dir: Path) -> None:
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append({**records[0], "ts": "2022-01-01T10:00:00Z", "ms_played": 0})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    result = select_period(pipeline.get_all_data(), "year", year=2022)
    assert len(result["records"]) == 1
    assert result["play_summary"].iloc[0]["total_plays"] == 0
    assert result["listeningpattern_daily"]["hours_listened"].sum() == 0


def test_pipeline_excludes_non_music_from_mixed_history(history_dir: Path) -> None:
    """Podcast and audiobook audio rows and video files cannot affect statistics."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    music = {**json.loads(path.read_text(encoding="utf-8"))[2], "episode_name": ""}
    podcast = {
        **music,
        "master_metadata_track_name": None,
        "episode_name": "Episode",
        "ms_played": 90000,
    }
    audiobook = {
        **music,
        "master_metadata_track_name": None,
        "audiobook_title": "Book",
        "ms_played": 90000,
    }
    path.write_text(json.dumps([music, podcast, audiobook]), encoding="utf-8")
    (history_dir / "Streaming_History_Video_2024.json").write_text(
        json.dumps([{**music, "master_metadata_track_name": "Video"}]),
        encoding="utf-8",
    )
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["total_plays"] == 1
    assert data["records"]["trackName"].tolist() == ["Dance (Mixer Remix)"]
    assert data["records"]["msPlayed"].sum() == 60000


@pytest.mark.parametrize(
    "field",
    [
        "episode_name",
        "episode_show_name",
        "spotify_episode_uri",
        "audiobook_title",
        "audiobook_uri",
        "audiobook_chapter_uri",
        "audiobook_chapter_title",
    ],
)
def test_pipeline_preserves_music_with_non_music_identifiers(
    history_dir: Path, field: str
) -> None:
    """Extraneous non-music metadata cannot discard an identifiable song."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    music = json.loads(path.read_text(encoding="utf-8"))[2]
    path.write_text(
        json.dumps([music, {**music, field: "synthetic"}]), encoding="utf-8"
    )
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["total_plays"] == 2
    assert data["records"]["msPlayed"].sum() == 120000


@pytest.mark.parametrize("value", ["", " ", "\t\n", None])
def test_pipeline_preserves_music_with_blank_non_music_metadata(
    history_dir: Path, value: str | None
) -> None:
    """Empty and whitespace-only episode and audiobook values are not identifiers."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    music = json.loads(path.read_text(encoding="utf-8"))[2]
    music.update(episode_name=value, audiobook_title=value)
    path.write_text(json.dumps([music]), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    assert pipeline.get_all_data()["records"]["trackName"].tolist() == [
        "Dance (Mixer Remix)"
    ]


@pytest.mark.parametrize("track", [None, "", " \t"])
@pytest.mark.parametrize(
    ("field", "normalised"),
    [
        ("episode_name", "episodeName"),
        ("episode_show_name", "episodeShowName"),
        ("spotify_episode_uri", "spotifyEpisodeURI"),
        ("audiobook_title", "audiobookTitle"),
        ("audiobook_uri", "audiobookURI"),
        ("audiobook_chapter_uri", "audiobookChapterURI"),
        ("audiobook_chapter_title", "audiobookChapterTitle"),
    ],
)
def test_non_music_filter_requires_absent_track_and_nonblank_identifier(
    track: str | None, field: str, normalised: str
) -> None:
    """Exclude actual non-music, not rows whose non-music fields are blank."""
    rows = pd.DataFrame(
        [
            {
                "master_metadata_track_name": track,
                "master_metadata_album_artist_name": "Artist",
                field: value,
            }
            for value in ("  content  ", " \t ")
        ]
    )
    result = DataPreprocessor()._normalise_columns(rows)
    if track is None:
        # The existing missing-track rule subsequently removes this row.
        assert result.empty
    else:
        assert result[normalised].tolist() == [" \t "]


def test_pipeline_handles_non_music_only_audio_export(history_dir: Path) -> None:
    """An audio export with no music metadata yields no music records."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    path.write_text(
        json.dumps(
            [
                {
                    "ts": "2024-01-01T01:00:00Z",
                    "ms_played": 60000,
                    "episode_name": "Episode",
                }
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    assert pipeline.get_all_data()["records"].empty


def test_album_enrichment_precedes_artist_expansion(history_dir: Path) -> None:
    """Album labels follow their original artist onto featured and remix rows."""

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        assert set(zip(albums["albumName"], albums["artistName"])) == {
            ("Shared", "Artist A"),
            ("Shared", "Artist B"),
            ("Other", "Mixer"),
        }
        return albums.assign(
            label=albums["artistName"].map(
                {"Artist A": "A label", "Artist B": "B label", "Mixer": "M label"}
            )
        )

    pipeline = RunPipeline(data_dir=history_dir, album_enricher=enrich)
    pipeline.run()
    data = pipeline.get_all_data()
    expanded = data["expanded_records"]
    assert set(
        zip(expanded["artistName"], expanded["artist_role"], expanded["label"])
    ) >= {
        ("Guest", "featured", "A label"),
        ("Mixer", "remix", "B label"),
    }
    assert data["skips"]["label"].tolist() == ["A label"]
    assert set(data["valid_plays"]["label"]) == {"A label", "B label", "M label"}
    assert (
        "B label"
        in data["expanded_valid_plays"]
        .loc[data["expanded_valid_plays"]["artist_role"] == "remix", "label"]
        .tolist()
    )
    assert data["play_summary"].iloc[0]["total_plays"] == 3
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 4.0


def test_enrichment_rejects_duplicate_album_keys(history_dir: Path) -> None:
    """An accidental many-to-many join cannot inflate plays or listening time."""

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        return pd.concat([albums, albums]).assign(label="synthetic")

    pipeline = RunPipeline(data_dir=history_dir, album_enricher=enrich)
    with pytest.raises(ValueError, match="unique"):
        pipeline.run()


def test_enrichment_does_not_match_missing_album_keys(history_dir: Path) -> None:
    """Records without an album remain unlabelled even if the adapter returns one."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["master_metadata_album_album_name"] = None
    path.write_text(json.dumps(records), encoding="utf-8")

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        return pd.concat(
            [
                albums.assign(label="matched"),
                pd.DataFrame(
                    [{"albumName": None, "artistName": "Artist A", "label": "wrong"}]
                ),
            ],
            ignore_index=True,
        )

    pipeline = RunPipeline(data_dir=history_dir, album_enricher=enrich)
    pipeline.run()
    assert pd.isna(pipeline.get_all_data()["skips"].iloc[0]["label"])


def test_enrichment_requires_album_and_artist_keys(history_dir: Path) -> None:
    """An adapter omitting key columns fails with a clear ValueError, not a KeyError."""
    pipeline = RunPipeline(
        data_dir=history_dir,
        album_enricher=lambda albums: albums[["albumName"]].assign(label="x"),
    )
    with pytest.raises(ValueError, match="artistName"):
        pipeline.run()


def test_noop_enrichment_preserves_results(history_dir: Path) -> None:
    """An enricher adding no columns leaves every pipeline result unchanged."""
    baseline = RunPipeline(data_dir=history_dir)
    baseline.run()
    enriched = RunPipeline(data_dir=history_dir, album_enricher=lambda albums: albums)
    enriched.run()
    for name, frame in baseline.get_all_data().items():
        if isinstance(frame, pd.DataFrame):
            pd.testing.assert_frame_equal(frame, enriched.get_all_data()[name])
        else:
            assert frame == enriched.get_all_data()[name]


def test_pipeline_reads_explicit_history_path(
    history_dir: Path, tmp_path: Path
) -> None:
    """The pipeline uses the supplied path rather than its default data directory."""
    isolated_history = tmp_path / "isolated-history"
    history_dir.rename(isolated_history)
    pipeline = RunPipeline(data_dir=isolated_history)
    pipeline.run()
    assert pipeline.get_all_data()["play_summary"].iloc[0]["total_plays"] == 3


def test_enrichment_cannot_add_ip_columns(history_dir: Path) -> None:
    """A metadata adapter cannot reintroduce a dropped IP field."""
    pipeline = RunPipeline(
        data_dir=history_dir,
        album_enricher=lambda albums: albums.assign(ip_addr="192.0.2.1"),
    )
    with pytest.raises(ValueError, match="non-private"):
        pipeline.run()


def test_pipeline_import_does_not_configure_root_logging(tmp_path: Path) -> None:
    """A fresh process can import the runner without installing root handlers."""
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import logging, sys; "
            f"sys.path.insert(0, {str(root)!r}); "
            "assert not logging.root.handlers; "
            "import src.pipeline.runner; "
            "assert not logging.root.handlers",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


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


def test_overlong_records_are_separate_from_all_listening(history_dir: Path) -> None:
    """The one-hour boundary is included; longer valid records are reviewable only."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T10:00:00Z",
            "ms_played": duration,
            "master_metadata_track_name": name,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": album,
            "ip_addr": "192.0.2.1",
        }
        for duration, name, artist, album in [
            (3600000, "Boundary", "Included", "Kept"),
            (3600001, "Long", "Excluded", "Hidden"),
            (29999, "Skip", "Included", "Kept"),
            (None, "Unknown", "Unknown", "Unknown"),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    requested = []

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        requested.extend(zip(albums["albumName"], albums["artistName"]))
        return albums

    pipeline = RunPipeline(data_dir=history_dir, album_enricher=enrich)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["valid_plays"]["trackName"].tolist() == ["Boundary"]
    assert data["skips"]["trackName"].tolist() == ["Skip"]
    assert set(data["records"]["trackName"]) == {"Boundary", "Skip"}
    assert "Excluded" not in set(data["expanded_records"]["artistName"])
    assert ("Hidden", "Excluded") not in requested
    assert data["plays_per_song"]["trackName"].tolist() == ["Boundary"]
    assert data["plays_per_artist"]["artistName"].tolist() == ["Included"]
    assert data["plays_per_album"]["albumName"].tolist() == ["Kept"]
    assert data["play_summary"].iloc[0]["unknown_durations"] == 1
    assert data["play_summary"].iloc[0]["total_plays"] == 1
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 60.5
    assert data["listeningpattern_daily"]["hours_listened"].sum() == 3629999 / 3600000
    excluded = data["overlong_records"]
    assert excluded["trackName"].tolist() == ["Long"]
    assert excluded["msPlayed"].tolist() == [3600001]
    assert not {"ip_addr", "ipAddress", "incognitoMode"} & set(excluded.columns)


def test_overlong_records_are_returned_in_chronological_order(
    history_dir: Path,
) -> None:
    """Flagged records are reviewed oldest first, whatever the file order."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": ts,
            "ms_played": 3600001 + index,
            "master_metadata_track_name": name,
            "conn_country": "ZZ",
        }
        for index, (ts, name) in enumerate(
            [
                ("2024-03-01T10:00:00Z", "Newest"),
                ("2024-01-01T10:00:00Z", "Oldest"),
                ("2024-02-01T10:00:00Z", "Middle"),
            ]
        )
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    excluded = pipeline.get_all_data()["overlong_records"]
    assert excluded["trackName"].tolist() == ["Oldest", "Middle", "Newest"]
    assert excluded["timestamp"].is_monotonic_increasing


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


def test_long_records_are_not_repaired_using_nearby_timestamps(
    history_dir: Path,
) -> None:
    """An hour-plus duration remains unchanged for review, not counted as listening."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(ms_played=3600001, ts="2024-01-01T10:00:00Z", conn_country="ZZ")
    records[1].update(ms_played=29999, ts="2024-01-01T10:00:01Z", conn_country="ZZ")
    path.write_text(json.dumps(records[:2]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["overlong_records"]["msPlayed"].tolist() == [3600001]
    assert data["valid_plays"].empty
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 0.5
    assert data["listeningpattern_daily"]["hours_listened"].sum() == 29999 / 3600000
    assert (
        data["listeningpattern_hourly"]["avg_minutes_listened"].sum() == 29999 / 60000
    )


def test_extremely_long_duration_does_not_expand_per_hour(history_dir: Path) -> None:
    """Large epoch-bounded durations do not create one record per hour."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(ms_played=10**12, ts="2024-01-01T10:00:00Z", conn_country="ZZ")
    path.write_text(json.dumps(records[:1]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["overlong_records"]["msPlayed"].tolist() == [10**12]
    assert data["valid_plays"].empty
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    assert data["listeningpattern_hourly"].empty
    assert data["listeningpattern_daily"].empty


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
    assert data["valid_plays"].empty
    assert data["overlong_records"]["trackName"].tolist() == ["At bound"]
    assert set(data["skips"]["trackName"]) == {"Epoch zero", "Fractional bound"}
    assert data["play_summary"].iloc[0]["unknown_durations"] == 5
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 0


def test_massive_floats_do_not_overflow_listening_totals(history_dir: Path) -> None:
    """Multiple huge finite numbers are unknown rather than summing to infinity."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [{**template, "ms_played": value} for value in [1e308, 1e308, 3600000]]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["unknown_durations"] == 2
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 60
    assert data["plays_per_artist"].iloc[0]["time_played_mins"] == 60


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
    records[0].update(ts="2500-01-01T00:00:00Z", ms_played=3600000)
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 60


def test_overlong_records_do_not_change_remix_artist_discovery(
    history_dir: Path,
) -> None:
    """An excluded-only artist cannot change the interpretation of a real play."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[2].update(master_metadata_track_name="Dance - Mixer Remix")
    records[3].update(ms_played=3600001)
    path.write_text(json.dumps(records[2:4]), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    expanded = pipeline.get_all_data()["expanded_records"]
    assert "Mixer" not in set(expanded["artistName"])


def test_overlong_records_do_not_change_canonical_song_names(history_dir: Path) -> None:
    """Excluded spellings cannot rename the song displayed in rankings."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ms_played": 60000, "master_metadata_track_name": "SONG"},
        *[{**template, "ms_played": 3600001, "master_metadata_track_name": "song"}] * 2,
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["plays_per_song"]["trackName"].tolist() == ["SONG"]
    assert data["overlong_records"]["trackName"].tolist() == ["song", "song"]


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
