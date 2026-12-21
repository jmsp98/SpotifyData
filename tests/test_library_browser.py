"""Library browsing uses generated records only."""

import pandas as pd
import pytest

from src.dashboard.tabs.library import browse_library
from src.pipeline.period import select_period_records


def test_browse_all_observed_albums_with_exact_identity_and_skip_time():
    records = pd.DataFrame(
        [
            {
                "artistName": "A",
                "albumName": "Shared",
                "trackName": "One",
                "msPlayed": 30000,
            },
            {
                "artistName": "A",
                "albumName": "Shared",
                "trackName": "One",
                "msPlayed": 10000,
            },
            {
                "artistName": "B",
                "albumName": "Shared",
                "trackName": "Two",
                "msPlayed": 10000,
            },
        ]
    )
    result = browse_library(records, "albums", "shared", "plays", 0)
    assert result.total == 2
    assert [
        (row["artistName"], row["plays"], row["msPlayed"]) for row in result.rows
    ] == [
        ("A", 1, 40000),
        ("B", 0, 10000),
    ]


@pytest.mark.parametrize("kind", ["artists", "songs", "albums"])
def test_pagination_ties_literal_search_and_order(kind):
    records = pd.DataFrame(
        [
            {
                "artistName": f"Artist {i:02}",
                "albumName": f"Album {i:02}",
                "trackName": f"Song {i:02}",
                "msPlayed": 30000,
            }
            for i in range(45)
        ]
        + [
            {
                "artistName": "Artist 44",
                "albumName": "Album 44",
                "trackName": "Song 44",
                "msPlayed": 29000,
            }
        ]
    )
    first = browse_library(records, kind, "", "plays", 0)
    second = browse_library(records, kind, "", "plays", 1)
    last = browse_library(records, kind, "", "plays", 99)
    assert (
        first.total,
        len(first.rows),
        len(second.rows),
        len(last.rows),
        last.page,
    ) == (45, 20, 20, 5, 2)
    assert first.rows[0]["artistName"] == "Artist 00"
    assert second.rows[0]["artistName"] == "Artist 20"
    assert (
        browse_library(records, kind, "ARTIST 44", "time", 0).rows[0]["msPlayed"]
        == 59000
    )
    assert browse_library(records, kind, "[", "name", 0).total == 0
    assert (
        browse_library(records, kind, "", "time", 0).rows[0]["artistName"]
        == "Artist 44"
    )


def test_selected_utc_dates_and_empty(pipeline_data):
    records = select_period_records(pipeline_data["records"], "year", year=2023)
    result = browse_library(records, "albums", "Shared", "name", 0)
    assert result.total == 1
    assert result.rows[0]["artistName"] == "Artist A"
    assert result.rows[0]["plays"] == 1
    assert result.rows[0]["msPlayed"] == 59999
    empty = select_period_records(pipeline_data["records"], "year", year=1900)
    assert browse_library(empty, "songs", "", "plays", 0).total == 0
