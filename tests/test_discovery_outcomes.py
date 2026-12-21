"""Synthetic breakthrough and follow-up checks with source-record identity."""

import json

import pandas as pd
from pandas.testing import assert_frame_equal

from src.dashboard.app import DashboardApp
from src.dashboard.tabs import artists as artists_module
from src.dashboard.tabs.artists import ArtistsTab
from src.pipeline.aggregations import Aggregator
from src.pipeline.discovery_analytics import calculate_discovery_outcomes
from src.pipeline.period import select_period_records
from src.pipeline.runner import RunPipeline


def _record(timestamp: str, *, duration: int = 60000) -> dict:
    time = pd.Timestamp(timestamp)
    return {
        "timestamp": time,
        "date": time.date(),
        "year": time.year,
        "artistName": "Host",
        "trackName": "Song",
        "albumName": "Album",
        "featuredArtist": "Mixer & Guest",
        "remixArtist": "Mixer",
        "msPlayed": duration,
    }


def _first(artist: str, timestamp: str) -> pd.DataFrame:
    return pd.DataFrame([{"artistName": artist, "timestamp": timestamp}])


def _outcome(records: list[dict], end: str) -> pd.Series:
    return calculate_discovery_outcomes(
        _first("Mixer", "2024-01-01T10:00:00Z"),
        pd.DataFrame(records),
        pd.Timestamp(end),
    ).iloc[0]


def test_repeated_credits_do_not_create_breakthrough_or_change_rankings() -> None:
    records = pd.DataFrame(
        [_record("2024-01-01T10:00:00Z")] * 2 + [_record("2024-01-02T10:00:00Z")] * 2
    )
    before = records.copy(deep=True)
    rankings_before = Aggregator(records, records).compute_all().plays_per_artist_df
    assert rankings_before.set_index("artistName").loc["Mixer", "play_count"] == 16

    result = calculate_discovery_outcomes(
        _first("Mixer", "2024-01-01T10:00:00Z"),
        records,
        pd.Timestamp("2024-05-01T10:00:00Z"),
    ).iloc[0]
    assert pd.isna(result["breakthrough"])
    assert bool(result["return_30"])
    assert not bool(result["return_90"])
    assert_frame_equal(records, before)
    assert_frame_equal(
        rankings_before, Aggregator(records, records).compute_all().plays_per_artist_df
    )


def test_independent_identical_time_records_count_as_distinct_plays() -> None:
    records = [_record("2024-01-01T10:00:00Z")] * 4 + [_record("2024-01-02T10:00:00Z")]
    result = _outcome(records, "2024-05-01T10:00:00Z")
    assert result["breakthrough"] == pd.Timestamp("2024-01-02T10:00:00Z")

    same_day = [_record("2024-01-01T10:00:00Z")] * 5
    assert pd.isna(_outcome(same_day, "2024-05-01T10:00:00Z")["breakthrough"])


def test_breakthrough_window_excludes_exactly_thirty_days() -> None:
    first = _first("Mixer", "2024-01-01T10:00:00Z")
    records = pd.DataFrame(
        [_record("2024-01-01T10:00:00Z")] + [_record("2024-01-31T10:00:00Z")] * 4
    )
    result = calculate_discovery_outcomes(
        first, records, pd.Timestamp("2024-05-01T00:00:00Z")
    )
    assert pd.isna(result.iloc[0]["breakthrough"])

    records.loc[0, "timestamp"] = pd.Timestamp("2024-01-01T10:00:01Z")
    result = calculate_discovery_outcomes(
        first, records, pd.Timestamp("2024-05-01T00:00:00Z")
    )
    assert result.iloc[0]["breakthrough"] == pd.Timestamp("2024-01-31T10:00:00Z")


def test_followup_boundaries_and_insufficient_observation() -> None:
    base = _record("2024-01-01T10:00:00Z")
    at_30 = _record("2024-01-31T10:00:00Z")
    after_30 = _record("2024-01-31T10:00:01Z")
    at_90 = _record("2024-03-31T10:00:00Z")
    after_90 = _record("2024-03-31T10:00:01Z")

    result = _outcome([base, at_30, at_90], "2024-03-31T10:00:00Z")
    assert bool(result["return_30"]) and bool(result["return_90"])
    result = _outcome([base, at_30], "2024-03-31T10:00:00Z")
    assert bool(result["return_30"]) and not bool(result["return_90"])
    result = _outcome([base, after_30, after_90], "2024-04-01T10:00:00Z")
    assert not bool(result["return_30"]) and bool(result["return_90"])
    result = _outcome([base, after_90], "2024-04-01T10:00:00Z")
    assert not bool(result["return_30"]) and not bool(result["return_90"])
    result = _outcome([base, at_30], "2024-01-31T09:59:59Z")
    assert pd.isna(result["return_30"]) and pd.isna(result["return_90"])
    result = _outcome([base, at_30], "2024-01-31T10:00:00Z")
    assert bool(result["return_30"]) and pd.isna(result["return_90"])


def test_short_first_record_does_not_count_as_play_and_sparse_history_is_unknown() -> (
    None
):
    records = [
        _record("2024-01-01T10:00:00Z", duration=1000),
        _record("2024-01-02T10:00:00Z", duration=29999),
    ]
    result = _outcome(records, "2024-01-02T10:00:00Z")
    assert pd.isna(result["breakthrough"])
    assert pd.isna(result["return_30"]) and pd.isna(result["return_90"])
    result = _outcome(records, "2024-04-01T10:00:00Z")
    assert not bool(result["return_30"]) and not bool(result["return_90"])


def test_empty_cohort_and_no_qualifying_plays() -> None:
    records = pd.DataFrame([_record("2024-01-01T10:00:00Z", duration=1000)])
    end = pd.Timestamp("2024-05-01T00:00:00Z")
    first = _first("Mixer", "2024-01-01")
    empty = calculate_discovery_outcomes(first.iloc[0:0], records, end)
    assert empty.empty
    assert {"breakthrough", "return_30", "return_90"}.issubset(empty.columns)
    result = calculate_discovery_outcomes(first, records, end)
    assert pd.isna(result.iloc[0]["breakthrough"])
    assert not bool(result.iloc[0]["return_30"])


def test_missing_first_observation_has_unknown_outcomes() -> None:
    records = pd.DataFrame([_record("2024-01-02T10:00:00Z")])
    first = pd.DataFrame(
        [
            {"artistName": "Mixer", "timestamp": None},
            {"artistName": "Mixer", "timestamp": "not a date"},
            {"artistName": "Mixer", "timestamp": "2024-01-01T10:00:00Z"},
        ]
    )
    result = calculate_discovery_outcomes(
        first, records, pd.Timestamp("2024-05-01T00:00:00Z")
    )
    for column in ("breakthrough", "return_30", "return_90"):
        assert result[column].iloc[:2].isna().all()
    assert bool(result.iloc[2]["return_30"])
    assert not bool(result.iloc[2]["return_90"])


def test_discovery_cache_reuses_and_invalidates_source_snapshot(
    pipeline_data, monkeypatch
) -> None:
    tab = ArtistsTab(pipeline_data)
    first = _first("Artist A", "2023-12-31T23:30:00Z")
    start = pd.Timestamp("2023-12-31T23:30:00Z")
    end = pd.Timestamp("2025-01-01T00:00:00Z")
    original = artists_module.prepare_discovery_plays
    prepared = []

    def track_preparation(records):
        result = original(records)
        prepared.append(result)
        return result

    monkeypatch.setattr(artists_module, "prepare_discovery_plays", track_preparation)
    tab._build_discovery_outcomes(first, start, end)
    tab._build_discovery_outcomes(first, start, end)
    assert len(prepared) == 1
    pipeline_data["records"].loc[:, "msPlayed"] = 0
    tab._build_discovery_outcomes(first, start, end)
    assert len(prepared) == 2
    assert prepared[1].empty


def test_imported_first_observation_and_period_cohort_use_full_history(
    history_dir,
) -> None:
    def record(timestamp: str, artist: str, duration: int, track: str) -> dict:
        return {
            "ts": timestamp,
            "ms_played": duration,
            "conn_country": "GB",
            "master_metadata_track_name": track,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": "Album",
        }

    collaboration = "Song (feat. Mixer & Guest) (Mixer Remix)"
    events = [record("2023-12-01T10:00:00Z", "Mixer", 1000, "Early")]
    events += [record("2024-01-01T10:00:00Z", "Host", 60000, collaboration)] * 4
    events += [
        record("2024-01-02T10:00:00Z", "Host", 60000, collaboration),
        record("2024-05-01T10:00:00Z", "Other", 60000, "Later"),
    ]
    path = history_dir / "Streaming_History_Audio_2024.json"
    path.write_text(json.dumps(events), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    records = data["expanded_records"]
    first = records.groupby("artistName", as_index=False)["timestamp"].min()
    selected_2024 = select_period_records(first, "year", year=2024)
    selected_2023 = select_period_records(first, "year", year=2023)
    assert "Mixer" not in selected_2024["artistName"].tolist()
    assert "Mixer" in selected_2023["artistName"].tolist()
    outcomes = calculate_discovery_outcomes(
        selected_2023, data["records"], data["records"]["timestamp"].max()
    ).set_index("artistName")
    mixer = outcomes.loc["Mixer"]
    assert mixer["timestamp"] == pd.Timestamp("2023-12-01T10:00:00Z")
    assert mixer["breakthrough"] == pd.Timestamp("2024-01-02T10:00:00Z")
    assert not bool(mixer["return_30"]) and bool(mixer["return_90"])

    client = DashboardApp(data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "artist-discoveries.children",
            "outputs": {"id": "artist-discoveries", "property": "children"},
            "inputs": [
                {"id": "genres-period", "property": "value", "value": "year"},
                {"id": "genres-year", "property": "value", "value": 2023},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [],
            "changedPropIds": ["genres-year.value"],
        },
    )
    assert response.status_code == 200
    text = json.dumps(response.get_json()["response"]["artist-discoveries"])
    assert "Mixer" in text and "02 January 2024" in text
    assert "including records after the selected period" in text
    assert "1 of 1 eligible artists returned" in text
