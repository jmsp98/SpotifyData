"""Synthetic checks for the optional label scope on the History slice."""

import pandas as pd
import pytest

from src.dashboard.experience_history import history
from src.pipeline.constants import MIN_PLAY_MS

FIVE_MIN = 300_000


def _records() -> pd.DataFrame:
    """Build unexpanded synthetic records with genre and style labels.

    2023 has one Indie play. 2024 has Indie and Dance plays across March and July. 2025
    has only a below-threshold Indie play, so it is dated but never qualifies. 2026 has
    one unclassified play.
    """
    rows = [
        ("2023-06-10 12:00:00+00:00", FIVE_MIN, "A", "Old", ["Indie"], ["Rock"]),
        (
            "2024-03-10 09:00:00+00:00",
            FIVE_MIN,
            "A",
            "Song One",
            ["Indie"],
            ["Shoegaze"],
        ),
        ("2024-03-11 09:00:00+00:00", FIVE_MIN, "B", "Song Two", ["Dance"], ["Techno"]),
        (
            "2024-07-01 12:00:00+00:00",
            FIVE_MIN,
            "C",
            "Song Three",
            ["Indie"],
            ["Shoegaze"],
        ),
        (
            "2025-01-05 12:00:00+00:00",
            MIN_PLAY_MS - 1,
            "A",
            "Short",
            ["Indie"],
            ["Shoegaze"],
        ),
        ("2026-02-01 10:00:00+00:00", FIVE_MIN, "D", "Other", [], []),
    ]
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([row[0] for row in rows], utc=True),
            "msPlayed": [row[1] for row in rows],
            "artistName": [row[2] for row in rows],
            "trackName": [row[3] for row in rows],
            "genres": [row[4] for row in rows],
            "styles": [row[5] for row in rows],
        }
    )


def _history(params: dict | None = None, records: pd.DataFrame | None = None) -> dict:
    """Run the History builder over the synthetic labelled records.

    :param params: Query parameters
    :param records: Records to use, defaulting to the synthetic set
    :return: History response
    """
    data = {"records": _records() if records is None else records}
    return history(data, params or {})


def test_unfiltered_ignores_label_type_alone() -> None:
    assert _history({"labelType": "styles"}) == _history({})
    assert _history({})["scope"] is None


def test_label_filter_narrows_totals_but_keeps_observed_years() -> None:
    result = _history({"year": "2024", "label": "Indie"})
    assert result["years"] == [2023, 2024, 2026]
    assert result["scope"] == {"labelType": "genres", "label": "Indie", "genre": None}
    plays_by_month = {entry["month"]: entry["plays"] for entry in result["months"]}
    assert plays_by_month[3] == 1
    assert plays_by_month[7] == 1
    assert sum(plays_by_month.values()) == 2
    assert result["peakMonth"] == 3
    assert result["month"] == 3
    assert [song["track"] for song in result["songs"]] == ["Song One"]


def test_selected_year_without_scoped_plays_is_a_valid_empty_view() -> None:
    result = _history({"year": "2023", "label": "Dance"})
    assert result["year"] == 2023
    assert result["years"] == [2023, 2024, 2026]
    assert result["peakMonth"] is None
    assert result["month"] is None
    assert result["selectedMonth"] is None
    assert result["songs"] == []
    assert result["weekdays"] == []
    assert all(entry["plays"] == 0 for entry in result["months"])


def test_explicit_year_with_only_short_scoped_plays_is_accepted() -> None:
    unfiltered = _history({})
    assert 2025 not in unfiltered["years"]
    with pytest.raises(ValueError):
        _history({"year": "2025"})
    result = _history({"year": "2025", "label": "Indie"})
    assert result["year"] == 2025
    assert result["years"] == unfiltered["years"]
    assert result["peakMonth"] is None
    assert all(entry["plays"] == 0 for entry in result["months"])


def test_unknown_year_is_rejected_under_a_filter() -> None:
    with pytest.raises(ValueError):
        _history({"year": "2010", "label": "Indie"})


def test_styles_genre_parent_narrows_the_same_records() -> None:
    result = _history(
        {"year": "2024", "labelType": "styles", "label": "Shoegaze", "genre": "Indie"}
    )
    assert result["scope"] == {
        "labelType": "styles",
        "label": "Shoegaze",
        "genre": "Indie",
    }
    assert sum(entry["plays"] for entry in result["months"]) == 2
    assert result["peakMonth"] == 3


def test_styles_genre_parent_can_leave_an_empty_selected_year() -> None:
    result = _history(
        {"year": "2024", "labelType": "styles", "label": "Techno", "genre": "Indie"}
    )
    assert result["year"] == 2024
    assert result["peakMonth"] is None
    assert result["songs"] == []


def test_all_time_filtered_uses_unfiltered_span_and_scoped_minutes() -> None:
    unfiltered = _history({"year": "all"})
    result = _history({"year": "all", "label": "Indie"})
    assert result["allTime"] is True
    assert result["years"] == unfiltered["years"]
    assert [entry["year"] for entry in result["annual"]] == [2023, 2024, 2025, 2026]
    minutes = {entry["year"]: entry["minutes"] for entry in result["annual"]}
    assert minutes == {2023: 5.0, 2024: 10.0, 2025: 0.0, 2026: 0.0}
    assert result["busiestYear"] == 2024
    assert result["scope"]["label"] == "Indie"


def test_genre_is_rejected_without_styles() -> None:
    with pytest.raises(ValueError):
        _history({"label": "Indie", "genre": "Indie"})


@pytest.mark.parametrize(
    "params",
    [
        {"label": "Jazz"},
        {"labelType": "styles", "label": "Shoegaze", "genre": "Jazz"},
        {"labelType": "tags", "label": "Indie"},
    ],
)
def test_unknown_label_genre_or_type_is_rejected(params: dict) -> None:
    with pytest.raises(ValueError):
        _history(params)


def test_scope_does_not_leak_into_later_unfiltered_calls() -> None:
    baseline = _history({"year": "2024"})
    _history({"year": "2024", "label": "Indie"})
    assert _history({"year": "2024"}) == baseline
