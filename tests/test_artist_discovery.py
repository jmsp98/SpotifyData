"""Synthetic checks for the artist discovery search and filters."""

import pandas as pd
import pytest

from src.dashboard.artist_discovery import MAX_RESULTS, ArtistDiscovery


def _period_summary() -> pd.DataFrame:
    """Build 13 synthetic artists whose plays and time order differently.

    Time ranking: Artist 01 first ... Artist 11 eleventh. Plays ranking places
    Plays Leader first, despite the least listening time.
    """
    rows = []
    for index in range(1, 12):
        rows.append(
            {
                "artistName": f"Artist {index:02d}",
                "total_plays": 100 - index,
                "total_ms": 1_000_000 - index * 1000,
                "unique_songs": index,
            }
        )
    rows.append(
        {
            "artistName": "Plays Leader",
            "total_plays": 500,
            "total_ms": 1_000,
            "unique_songs": 2,
        }
    )
    rows.append(
        {
            "artistName": "band (live) [x.y]*",
            "total_plays": 10,
            "total_ms": 50_000,
            "unique_songs": 3,
        }
    )
    rows.append(
        {
            "artistName": "AC/DC Ångström",
            "total_plays": 10,
            "total_ms": 50_000,
            "unique_songs": 3,
        }
    )
    return pd.DataFrame(rows)


def _all_time_summary() -> pd.DataFrame:
    """Build synthetic all-time first observations with mixed timestamp formats.

    :return: Summary with string timestamps, one aware timestamp and one missing
    """
    return pd.DataFrame(
        {
            "artistName": [
                "Artist 01",
                "Artist 02",
                "Plays Leader",
                "band (live) [x.y]*",
                "AC/DC Ångström",
                "Artist 11",
                "Missing Stamp",
            ],
            "first_observation": [
                "2019-03-01 10:00:00",
                "2019-12-31 23:30:00",
                "2021-06-15T08:00:00Z",
                pd.Timestamp("2021-06-16 09:00:00", tz="UTC"),
                "2023-01-01 00:00:00",
                "2019-07-07 12:00:00",
                None,
            ],
        }
    )


def _expanded_records() -> pd.DataFrame:
    """Build synthetic expanded credit rows with style and genre lists.

    :return: Rows with artistName and styles or genres as lists, tuples, sets or missing
    """
    return pd.DataFrame(
        {
            "artistName": [
                "Artist 01",
                "Artist 02",
                "Artist 11",
                "Plays Leader",
                "band (live) [x.y]*",
                "AC/DC Ångström",
                "Artist 01",
            ],
            "styles": [
                ["Indie", "Dream Pop"],
                ["Techno"],
                ("Indie",),
                {"Ambient"},
                None,
                ["Techno", ""],
                ["Indie"],
            ],
            "genres": [
                ["Rock"],
                [],
                ["Electronic"],
                None,
                ["Electronic"],
                "Electronic",
                None,
            ],
        }
    )


@pytest.fixture
def discovery() -> ArtistDiscovery:
    """Return a discovery index built from the synthetic frames.

    :return: ArtistDiscovery instance
    """
    return ArtistDiscovery(_period_summary(), _all_time_summary(), _expanded_records())


def _names(rows: list[dict]) -> list[str]:
    """Return artist names from search results, in order.

    :param rows: Search result dictionaries
    :return: Names in result order
    """
    return [row["artistName"] for row in rows]


def test_default_search_is_bounded_to_ten_by_time(discovery: ArtistDiscovery) -> None:
    """Rank eleven is absent from an unfiltered search and the bound holds at ten."""
    rows = discovery.search()
    assert len(rows) == MAX_RESULTS
    assert "Artist 11" not in _names(rows)
    assert _names(rows)[0] == "Artist 01"


def test_rank_eleven_is_findable_by_text(discovery: ArtistDiscovery) -> None:
    """A text query finds the artist that the unfiltered list cannot show."""
    rows = discovery.search(query="artist 11")
    assert _names(rows) == ["Artist 11"]
    assert rows[0]["total_ms"] == 1_000_000 - 11 * 1000
    assert rows[0]["total_plays"] == 89
    assert rows[0]["unique_songs"] == 11


def test_rank_eleven_is_findable_by_time_order_with_filter(
    discovery: ArtistDiscovery,
) -> None:
    """Filters apply before the bound, so a narrowed list can reach rank eleven."""
    rows = discovery.search(minimum_songs=11)
    assert _names(rows) == ["Artist 11"]


def test_plays_ordering_differs_from_time(discovery: ArtistDiscovery) -> None:
    """Plays put the most-played artist first; time puts the longest listened first."""
    by_plays = discovery.search(measure="plays")
    by_time = discovery.search(measure="time")
    assert _names(by_plays)[0] == "Plays Leader"
    assert _names(by_time)[0] == "Artist 01"
    assert _names(by_plays) != _names(by_time)


def test_ties_break_by_casefold_then_exact_name() -> None:
    """Equal measures sort by casefolded name, then exact name."""
    period = pd.DataFrame(
        {
            "artistName": ["beta", "Alpha", "alpha"],
            "total_plays": [1, 1, 1],
            "total_ms": [5, 5, 5],
            "unique_songs": [1, 1, 1],
        }
    )
    index = ArtistDiscovery(period, pd.DataFrame(), pd.DataFrame())
    assert _names(index.search(measure="time")) == ["Alpha", "alpha", "beta"]


def test_text_search_is_literal_and_case_insensitive(
    discovery: ArtistDiscovery,
) -> None:
    """Regex metacharacters match literally, and case is ignored."""
    assert _names(discovery.search(query="(LIVE)")) == ["band (live) [x.y]*"]
    assert _names(discovery.search(query="[x.y]*")) == ["band (live) [x.y]*"]
    assert _names(discovery.search(query=".*")) == []
    assert _names(discovery.search(query="x.y")) == ["band (live) [x.y]*"]
    assert _names(discovery.search(query="xy")) == []


def test_text_search_handles_unicode_and_slashes(discovery: ArtistDiscovery) -> None:
    """Accented letters and slashes are matched as ordinary text."""
    assert _names(discovery.search(query="ångström")) == ["AC/DC Ångström"]
    assert _names(discovery.search(query="c/d")) == ["AC/DC Ångström"]


def test_blank_and_none_queries_mean_no_text_filter(
    discovery: ArtistDiscovery,
) -> None:
    """Blank and missing text queries do not restrict results."""
    assert discovery.search(query="   ") == discovery.search()
    assert discovery.search(query=None) == discovery.search()


def test_first_year_uses_all_time_first_observation(discovery: ArtistDiscovery) -> None:
    """First year matches the all-time timestamp, including aware and string forms."""
    assert set(_names(discovery.search(first_year=2019))) == {
        "Artist 01",
        "Artist 02",
        "Artist 11",
    }
    assert set(_names(discovery.search(first_year=2021))) == {
        "Plays Leader",
        "band (live) [x.y]*",
    }
    assert _names(discovery.search(first_year=1999)) == []


def test_first_years_are_sorted_descending(discovery: ArtistDiscovery) -> None:
    """The first_years property lists distinct years, newest first, skipping missing stamps."""
    assert discovery.first_years == [2023, 2021, 2019]


def test_labels_collect_styles_and_genres_sorted(discovery: ArtistDiscovery) -> None:
    """Labels are unique, sorted, and come from list, tuple and set cells."""
    assert discovery.labels == [
        "Ambient",
        "Dream Pop",
        "Electronic",
        "Indie",
        "Rock",
        "Techno",
    ]


def test_label_filter_matches_any_credited_row(discovery: ArtistDiscovery) -> None:
    """A label matches artists credited with it in either styles or genres."""
    assert set(_names(discovery.search(label="Indie"))) == {"Artist 01", "Artist 11"}
    assert set(_names(discovery.search(label="Electronic"))) == {
        "Artist 11",
        "band (live) [x.y]*",
    }
    assert _names(discovery.search(label="Ambient")) == ["Plays Leader"]


def test_unknown_or_blank_label_behaviour(discovery: ArtistDiscovery) -> None:
    """An unknown label gives no rows; a blank label means no filter."""
    assert discovery.search(label="Polka") == []
    assert discovery.search(label="   ") == discovery.search()


def test_label_filter_keeps_period_numbers(discovery: ArtistDiscovery) -> None:
    """Numbers come from the period summary, not from label-filtered records."""
    rows = {row["artistName"]: row for row in discovery.search(label="Indie")}
    assert rows["Artist 01"]["total_plays"] == 99
    assert rows["Artist 01"]["total_ms"] == 1_000_000 - 1000


def test_filter_combinations(discovery: ArtistDiscovery) -> None:
    """Text, year, song count and label filters combine with AND logic."""
    rows = discovery.search(
        query="artist",
        first_year=2019,
        minimum_songs=2,
        label="Indie",
        measure="plays",
    )
    assert _names(rows) == ["Artist 11"]


def test_combination_with_no_match_is_empty(discovery: ArtistDiscovery) -> None:
    """A combination no artist satisfies returns an empty list."""
    assert discovery.search(query="plays", label="Techno") == []


def test_invalid_ui_inputs_are_safe(discovery: ArtistDiscovery) -> None:
    """Unreadable years and song counts are ignored; unknown measures use time."""
    baseline = discovery.search()
    assert discovery.search(first_year="not a year") == baseline
    assert discovery.search(minimum_songs="lots") == baseline
    assert discovery.search(first_year=True) == baseline
    assert discovery.search(measure="bogus") == baseline
    assert discovery.search(first_year="2019") == discovery.search(first_year=2019)
    assert discovery.search(minimum_songs=10**9) == []


def test_missing_columns_do_not_crash() -> None:
    """Missing optional columns produce usable, empty-safe results."""
    period = pd.DataFrame({"artistName": ["Solo"], "total_plays": [3]})
    index = ArtistDiscovery(period, pd.DataFrame(), pd.DataFrame())
    rows = index.search()
    assert rows[0]["artistName"] == "Solo"
    assert rows[0]["total_plays"] == 3
    assert index.labels == []
    assert index.first_years == []
    assert index.search(label="Indie") == []
    assert index.search(first_year=2020) == []
    assert index.search(minimum_songs=1) == []


def test_empty_inputs_return_empty() -> None:
    """Entirely empty frames give no results and no labels."""
    index = ArtistDiscovery(pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    assert index.search() == []
    assert index.labels == []
    assert index.first_years == []
