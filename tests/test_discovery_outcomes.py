"""Synthetic breakthrough and follow-up checks with source-record identity."""

import json

import pandas as pd
from pandas.testing import assert_frame_equal
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs import artists as artists_module
from src.dashboard.tabs.artists import ArtistsTab
from src.pipeline.aggregations import Aggregator
from src.pipeline.discovery_analytics import (
    calculate_discovery_outcomes,
    prepare_discovery_plays,
)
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


def test_each_source_record_credits_main_featured_and_remix_artists_once() -> None:
    records = pd.DataFrame(
        [_record("2024-01-01T10:00:00Z")] * 4 + [_record("2024-01-02T10:00:00Z")]
    )
    plays = prepare_discovery_plays(records)
    assert plays.groupby("artistName").size().to_dict() == {
        "Guest": 5,
        "Host": 5,
        "Mixer": 5,
    }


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


def test_breakthrough_at_followup_end_counts_on_that_boundary() -> None:
    first = _first("Mixer", "2024-01-01T10:00:00Z")
    for ending in ("2024-01-31T10:00:00Z", "2024-03-31T10:00:00Z"):
        end = pd.Timestamp(ending)
        records = pd.DataFrame(
            [_record((end - pd.Timedelta(days=1)).isoformat())] * 4 + [_record(ending)]
        )
        outcome = calculate_discovery_outcomes(first, records, end).iloc[0]
        assert outcome["breakthrough"] == end
        if end.month == 1:
            assert bool(outcome["return_30"])
            assert pd.isna(outcome["return_90"])
        else:
            assert not bool(outcome["return_30"])
            assert bool(outcome["return_90"])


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
    original = artists_module.prepare_discovery_plays
    prepared = []

    def track_preparation(records):
        result = original(records)
        prepared.append(result)
        return result

    monkeypatch.setattr(artists_module, "prepare_discovery_plays", track_preparation)
    result, _, _ = tab._discovery_results()
    result.loc[:, "artistName"] = "Changed by caller"
    again, _, _ = tab._discovery_results()
    assert len(prepared) == 1
    assert "Changed by caller" not in again["artistName"].tolist()
    pipeline_data["records"].loc[:, "msPlayed"] = 0
    tab._discovery_results()
    assert len(prepared) == 2
    assert prepared[1].empty
    pipeline_data["expanded_records"].loc[:, "artistName"] = "New credit"
    changed, _, _ = tab._discovery_results()
    assert len(prepared) == 3
    assert changed["artistName"].tolist() == ["New credit"]


def test_discovery_cache_observes_replaced_and_in_place_inputs(pipeline_data) -> None:
    tab = ArtistsTab(pipeline_data)
    original, _, original_end = tab._discovery_results()
    assert "Artist A" in original["artistName"].tolist()

    pipeline_data["records"].loc[:, "timestamp"] = pd.Timestamp("2030-01-01")
    _, _, changed_end = tab._discovery_results()
    assert changed_end != original_end
    assert changed_end == pd.Timestamp("2030-01-01", tz="UTC")

    expanded = pipeline_data["expanded_records"].copy()
    expanded.loc[:, "artistName"] = "Replacement"
    pipeline_data["expanded_records"] = expanded
    replaced, _, _ = tab._discovery_results()
    assert replaced["artistName"].tolist() == ["Replacement"]


def test_return_denominators_exclude_incomplete_windows_even_after_return(
    pipeline_data,
) -> None:
    first = pd.Timestamp("2024-01-01T10:00:00Z")
    end = first + pd.Timedelta(days=60)
    firsts = pd.DataFrame(
        [
            ["Early", first],
            ["Recent", first + pd.Timedelta(days=45)],
        ],
        columns=["artistName", "timestamp"],
    )
    records = pd.DataFrame(
        [
            {**_record("2024-01-02T10:00:00Z"), "artistName": "Early"},
            {**_record("2024-02-16T10:00:00Z"), "artistName": "Recent"},
        ]
    )
    outcomes = calculate_discovery_outcomes(firsts, records, end)
    by_artist = outcomes.set_index("artistName")
    assert bool(by_artist.loc["Early", "return_30"])
    assert pd.isna(by_artist.loc["Recent", "return_30"])
    assert by_artist["return_90"].isna().all()
    text = json.dumps(
        ArtistsTab(pipeline_data)._build_discovery_outcomes(
            outcomes, first, end, outcomes.iloc[[1]]
        ),
        cls=PlotlyJSONEncoder,
    )
    assert (
        "0 to 30 days: 1 of 1 eligible artists returned; 1 had insufficient follow-up"
        in text
    )
    assert (
        "30 to 90 days: 0 of 0 eligible artists returned; 2 had insufficient follow-up"
        in text
    )


def test_breakthrough_observation_labels_respect_exact_boundary(pipeline_data) -> None:
    tab = ArtistsTab(pipeline_data)
    first = pd.Timestamp("2024-01-01T10:00:00Z")
    outcomes = pd.DataFrame(
        [
            ["Early breakthrough", first, first + pd.Timedelta(days=1), None, None],
            ["No breakthrough", first, pd.NaT, None, None],
        ],
        columns=["artistName", "timestamp", "breakthrough", "return_30", "return_90"],
    )
    before = json.dumps(
        tab._build_discovery_outcomes(
            outcomes, first, first + pd.Timedelta(days=30) - pd.Timedelta(seconds=1)
        ),
        cls=PlotlyJSONEncoder,
    )
    assert "02 January 2024" in before
    assert "Insufficient observation" in before
    at_boundary = json.dumps(
        tab._build_discovery_outcomes(outcomes, first, first + pd.Timedelta(days=30)),
        cls=PlotlyJSONEncoder,
    )
    assert "Not observed" in at_boundary
    assert "Insufficient observation" not in at_boundary


def test_discovery_tables_are_bounded_but_summaries_cover_full_cohort(
    pipeline_data,
) -> None:
    data = pipeline_data.copy()
    source = data["records"].iloc[[0]].copy()
    source["timestamp"] = pd.Timestamp("2024-01-01T00:00:00Z")
    source["msPlayed"] = 60000
    source["featuredArtist"] = None
    source["remixArtist"] = None
    data["records"] = pd.concat(
        [source.assign(artistName=f"Artist {i:03d}") for i in range(105)],
        ignore_index=True,
    )
    last = source.assign(
        artistName="Later", timestamp=pd.Timestamp("2024-05-01T00:00:00Z")
    )
    data["records"] = pd.concat([data["records"], last], ignore_index=True)
    data["expanded_records"] = data["records"].copy()
    client = DashboardApp(data).server.test_client()

    callback = "..artist-discoveries.children...artist-discovery-page.value.."

    def search(query, page=1, *, period="all", year=None):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": callback,
                "outputs": [
                    {"id": "artist-discoveries", "property": "children"},
                    {"id": "artist-discovery-page", "property": "value"},
                ],
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": period},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                    {
                        "id": "artist-discovery-search",
                        "property": "value",
                        "value": query,
                    },
                    {"id": "artist-discovery-page", "property": "value", "value": page},
                ],
                "state": [],
                "changedPropIds": ["artist-discovery-search.value"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"]
        return result["artist-discoveries"], result["artist-discovery-page"]["value"]

    content, page = search("")
    assert page == 1
    text = json.dumps(content)
    assert text.count("Showing 100 of 106 matching artists") == 2
    assert "Artist 099" in text and "Artist 100" not in text
    assert "0 of 105 eligible artists returned; 1 had insufficient follow-up" in text

    def table_rows(node):
        if isinstance(node, dict):
            if node.get("type") == "Tr":
                cells = node["props"]["children"]
                if isinstance(cells, list) and all(
                    c.get("type") == "Td" for c in cells
                ):
                    yield cells
            for value in node.values():
                yield from table_rows(value)
        elif isinstance(node, list):
            for value in node:
                yield from table_rows(value)

    rows = list(table_rows(content))
    assert sum(len(row) == 3 for row in rows) == 100
    assert sum(len(row) == 5 for row in rows) == 100
    second, page = search("", 2.0)
    assert page == 2
    text = json.dumps(second)
    assert text.count("Showing 6 of 106 matching artists") == 2
    assert text.count("Page 2 of 2") == 2
    assert "Artist 100" in text and "Artist 099" not in text
    assert "0 of 105 eligible artists returned; 1 had insufficient follow-up" in text
    assert sum(len(row) == 3 for row in table_rows(second)) == 6
    assert sum(len(row) == 5 for row in table_rows(second)) == 6
    for query, requested, expected in (
        ("", 999, 2),
        ("artist 104", 2, 1),
        ("[", 2, 1),
        ("", None, 1),
        ("", 1.5, 1),
        ("", -2, 1),
        ("", float("inf"), 1),
        ("", float("nan"), 1),
        ("", "2", 1),
        ("", True, 1),
    ):
        result, actual = search(query, requested)
        assert actual == expected
        assert f"Page {expected} of" in json.dumps(result)
    filtered, page = search("", 2, period="year", year=2025)
    assert page == 1
    assert "Page 1 of 1" in json.dumps(filtered)
    invalid, page = search("", 2, period="custom")
    assert page == 1
    assert "Choose a valid date range" in json.dumps(invalid)
    searched, page = search("  artist 104  ")
    text = json.dumps(searched)
    assert text.count("Showing 1 of 1 matching artists (106 in the cohort)") == 2
    assert "Artist 104" in text and "Artist 099" not in text
    assert "0 of 105 eligible artists returned; 1 had insufficient follow-up" in text
    assert [len(row) for row in table_rows(searched)] == [3, 5]
    assert "No artist names match this search" in json.dumps(search("[")[0])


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
            "output": "..artist-discoveries.children...artist-discovery-page.value..",
            "outputs": [
                {"id": "artist-discoveries", "property": "children"},
                {"id": "artist-discovery-page", "property": "value"},
            ],
            "inputs": [
                {"id": "genres-period", "property": "value", "value": "year"},
                {"id": "genres-year", "property": "value", "value": 2023},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
                {"id": "artist-discovery-search", "property": "value", "value": ""},
                {"id": "artist-discovery-page", "property": "value", "value": 1},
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
