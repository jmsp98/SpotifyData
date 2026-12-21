"""Synthetic characterisation and policy comparisons for artist credits."""

import json
from pathlib import Path

import pandas as pd
import pytest

from src.pipeline.aggregations import Aggregator
from src.pipeline.lookup_analytics import calculate_lookup_data
from src.pipeline.period import select_period
from src.pipeline.runner import RunPipeline


def test_credit_policies_count_records_and_roles_differently() -> None:
    """Two identical listens stay distinct; repeated credits within each do not."""
    shared = {
        "timestamp": pd.Timestamp("2024-01-01 10:00:00"),
        "date": pd.Timestamp("2024-01-01").date(),
        "year": 2024,
        "artistName": "A",
        "trackName": "Collaboration",
        "albumName": "Album",
        "featuredArtist": "B & C",
        "remixArtist": "B",
        "msPlayed": 60000,
    }
    records = pd.DataFrame(
        [
            {**shared, "fixture_id": 0},
            {**shared, "fixture_id": 1},
            {**shared, "fixture_id": 2, "msPlayed": 15000},
            {
                **shared,
                "fixture_id": 3,
                "artistName": "D",
                "trackName": "Solo",
                "featuredArtist": "",
                "remixArtist": None,
                "msPlayed": 30000,
            },
        ]
    )
    plays = records[records["msPlayed"] >= 30000]
    result = Aggregator(records, plays).compute_all()
    credits = result.expanded_records_df
    play_credits = result.expanded_valid_plays_df

    # Current expansion copies the remix credit once per main/featured row.
    current = result.plays_per_artist_df.set_index("artistName")
    assert current["play_count"].to_dict() == {"B": 8, "A": 2, "C": 2, "D": 1}
    assert current["time_played_mins"].to_dict() == {
        "B": 9.0,
        "A": 2.25,
        "C": 2.25,
        "D": 0.5,
    }
    assert current.loc["B", "featured_artist_plays"] == 2
    assert current.loc["B", "remix_artist_plays"] == 6

    # These are test-only alternative calculations, not production behaviour.
    roles = play_credits.drop_duplicates(["fixture_id", "artistName", "artist_role"])
    distinct = roles.drop_duplicates(["fixture_id", "artistName"])
    primary = roles[roles["artist_role"] == "main"]
    assert primary.groupby("artistName").size().to_dict() == {"A": 2, "D": 1}
    assert distinct.groupby("artistName").size().to_dict() == {
        "A": 2,
        "B": 2,
        "C": 2,
        "D": 1,
    }
    assert roles.groupby(["artistName", "artist_role"]).size().to_dict() == {
        ("A", "main"): 2,
        ("B", "featured"): 2,
        ("B", "remix"): 2,
        ("C", "featured"): 2,
        ("D", "main"): 1,
    }
    distinct_records = credits.drop_duplicates(["fixture_id", "artistName"])
    assert distinct_records.groupby("artistName")["msPlayed"].sum().to_dict() == {
        "A": 135000,
        "B": 135000,
        "C": 135000,
        "D": 30000,
    }
    assert len(plays) == 3
    assert records["msPlayed"].sum() == 165000
    assert len(distinct) == 7  # Artist reach sums to 7 / 3, not 100%.
    assert len(roles[roles["artist_role"] == "featured"]) == 4
    assert (
        len(roles[(roles["artistName"] == "B") & (roles["artist_role"] == "featured")])
        / len(roles[roles["artist_role"] == "featured"])
        == 0.5
    )
    assert len(distinct[distinct["artistName"] == "B"]) / len(plays) == pytest.approx(
        2 / 3
    )


def test_import_and_period_keep_identical_records_and_existing_credit_counts(
    history_dir: Path,
) -> None:
    """Real pipeline projections and lookup retain today's duplicate attribution."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    collaboration = {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 60000,
        "conn_country": "GB",
        "master_metadata_track_name": "Song (feat. Mixer & Guest) (Mixer Remix)",
        "master_metadata_album_artist_name": "Artist A",
        "master_metadata_album_album_name": "Album",
    }
    path.write_text(
        json.dumps(
            [
                collaboration,
                collaboration.copy(),
                {**collaboration, "ms_played": 15000},
                {
                    **collaboration,
                    "ts": "2023-01-01T10:00:00Z",
                    "master_metadata_track_name": "Solo",
                    "master_metadata_album_artist_name": "Mixer",
                },
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    selected = select_period(data, "year", year=2024)
    assert len(selected["records"]) == 3
    assert len(selected["valid_plays"]) == 2
    assert selected["records"].iloc[0].equals(selected["records"].iloc[1])
    assert len(selected["expanded_records"]) == 18
    mixer = selected["plays_per_artist"].set_index("artistName").loc["Mixer"]
    assert mixer["play_count"] == 8
    assert mixer["featured_artist_plays"] == 2
    assert mixer["remix_artist_plays"] == 6
    assert mixer["time_played_mins"] == 9.0
    assert (
        selected["plays_per_artist_day"].set_index("artistName").loc["Mixer", "plays"]
        == 8
    )
    assert (
        selected["plays_per_artist_year"].set_index("artistName").loc["Mixer", "plays"]
        == 8
    )
    assert selected["play_summary"].loc[0, "total_plays"] == 2
    assert (
        data["plays_per_artist"].set_index("artistName").loc["Mixer", "play_count"] == 9
    )
    lookup = calculate_lookup_data(selected)
    mixer_lookup = lookup["artist_summary"].set_index("artistName").loc["Mixer"]
    assert mixer_lookup["total_plays"] == 8
    assert mixer_lookup["total_ms"] == 540000


def test_same_artist_in_primary_and_repeated_featured_roles() -> None:
    """Deduplication within a role differs from deduplication across roles."""
    records = pd.DataFrame(
        [
            {
                "fixture_id": 0,
                "timestamp": pd.Timestamp("2024-01-01"),
                "date": pd.Timestamp("2024-01-01").date(),
                "year": 2024,
                "artistName": "A",
                "trackName": "Song",
                "albumName": "Album",
                "featuredArtist": "A, A",
                "remixArtist": None,
                "msPlayed": 60000,
            }
        ]
    )
    result = Aggregator(records, records).compute_all()
    credits = result.expanded_valid_plays_df
    assert credits["artist_role"].tolist() == ["main", "featured", "featured"]
    assert result.plays_per_artist_df.iloc[0]["play_count"] == 3
    roles = credits.drop_duplicates(["fixture_id", "artistName", "artist_role"])
    assert roles["artist_role"].tolist() == ["main", "featured"]
    assert len(roles.drop_duplicates(["fixture_id", "artistName"])) == 1
