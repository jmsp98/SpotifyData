"""Synthetic checks for the History experience slice."""

import pandas as pd
import pytest

from src.dashboard.experience_history import history
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS


def _records() -> pd.DataFrame:
    """Build unexpanded synthetic records with known UTC month totals.

    2023 has one play in December. 2024 has March with two plays and July with
    eleven five-minute plays, plus a below-threshold play that must not count.
    """
    rows = [
        ("2023-12-31 23:30:00+00:00", 600_000, "Artist A", "Late"),
        ("2024-03-10 09:00:00+00:00", 120_000, "Artist A", "Song One"),
        ("2024-03-10 10:00:00+00:00", 120_000, "Artist B", "Song Two"),
        ("2024-07-01 12:00:00+00:00", 300_000, "Artist A", "Song One"),
        ("2024-07-02 12:00:00+00:00", 300_000, "Artist B", "Song Three"),
        ("2024-07-03 12:00:00+00:00", 300_000, "Artist B", "Song Three"),
        ("2024-07-04 12:00:00+00:00", 300_000, "Artist C", "Song Four"),
        ("2024-07-05 12:00:00+00:00", 300_000, "Artist D", "Song Five"),
        ("2024-07-06 12:00:00+00:00", 300_000, "Artist E", "Song Six"),
        ("2024-07-07 12:00:00+00:00", 300_000, "Artist F", "Song Seven"),
        ("2024-07-08 12:00:00+00:00", 300_000, "Artist G", "Song Eight"),
        ("2024-07-09 12:00:00+00:00", 300_000, "Artist H", "Song Nine"),
        ("2024-07-10 12:00:00+00:00", 300_000, "Artist I", "Song Ten"),
        ("2024-07-11 12:00:00+00:00", 300_000, "Artist J", "Song Eleven"),
        ("2024-07-12 12:00:00+00:00", MIN_PLAY_MS - 1, "Artist K", "Skip"),
    ]
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([row[0] for row in rows], utc=True),
            "msPlayed": [row[1] for row in rows],
            "artistName": [row[2] for row in rows],
            "trackName": [row[3] for row in rows],
        }
    )


def _history(params: dict | None = None, records: pd.DataFrame | None = None) -> dict:
    """Run the History builder over the synthetic records.

    :param params: Query parameters
    :param records: Records to use, defaulting to the synthetic set
    :return: History response
    """
    data = {"records": _records() if records is None else records}
    return history(data, params or {})


def test_defaults_to_latest_year_and_peak_month() -> None:
    result = _history()
    assert result["years"] == [2023, 2024]
    assert result["year"] == 2024
    assert result["peakMonth"] == 7
    assert result["month"] == 7


def test_month_entries_cover_twelve_months_with_utc_totals() -> None:
    result = _history({"year": "2024"})
    months = {entry["month"]: entry for entry in result["months"]}
    assert len(result["months"]) == 12
    assert months[3] == {"month": 3, "minutes": 4.0, "plays": 2}
    assert months[7]["plays"] == 11
    assert months[7]["minutes"] == 55.0
    assert months[1] == {"month": 1, "minutes": 0.0, "plays": 0}


def test_below_threshold_plays_are_excluded_from_totals() -> None:
    result = _history({"year": "2024", "month": "7"})
    assert all(song["track"] != "Skip" for song in result["songs"])
    assert all(artist["artist"] != "Artist K" for artist in result["artists"])
    assert result["months"][6]["plays"] == 11


def test_year_boundary_uses_utc_end_date() -> None:
    result = _history({"year": "2023"})
    assert result["peakMonth"] == 12
    assert result["months"][11] == {"month": 12, "minutes": 10.0, "plays": 1}


def test_peak_ties_resolve_to_earliest_month() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2024-02-01 10:00:00+00:00", "2024-05-01 10:00:00+00:00"], utc=True
            ),
            "msPlayed": [60_000, 60_000],
            "artistName": ["A", "B"],
            "trackName": ["X", "Y"],
        }
    )
    result = _history({}, records)
    assert result["peakMonth"] == 2
    assert result["month"] == 2


def test_month_without_listening_has_no_peak_and_empty_drilldown() -> None:
    records = _records().iloc[:1]
    result = _history({"year": "2023"}, records)
    assert result["peakMonth"] == 12
    empty = _history({"year": "2023", "month": "1"}, records)
    assert empty["month"] == 1
    assert empty["songs"] == []
    assert empty["artists"] == []


def test_no_listening_returns_empty_shape() -> None:
    result = _history({}, _records().iloc[0:0])
    assert result["years"] == []
    assert result["year"] is None
    assert result["month"] is None
    assert result["peakMonth"] is None
    assert len(result["months"]) == 12
    assert result["songs"] == []
    assert result["artists"] == []


def test_missing_records_key_returns_empty_shape() -> None:
    result = history({}, {})
    assert result["years"] == []


def test_songs_and_artists_use_shared_shape_for_selected_month() -> None:
    result = _history({"year": "2024", "month": "7"})
    assert result["songs"][0] == {
        "kind": "song",
        "artist": "Artist B",
        "track": "Song Three",
        "minutes": 10.0,
        "plays": 2,
    }
    assert set(result["songs"][1]) == {"kind", "artist", "track", "minutes", "plays"}
    assert result["artists"][0] == {
        "kind": "artist",
        "artist": "Artist B",
        "minutes": 10.0,
        "plays": 2,
    }
    assert "track" not in result["artists"][0]


def test_drilldown_is_limited_and_ordered_deterministically() -> None:
    result = _history({"year": "2024", "month": "7"})
    assert len(result["songs"]) == 10
    assert len(result["artists"]) == 10
    tail = [(song["artist"], song["track"]) for song in result["songs"][1:4]]
    assert tail == [
        ("Artist A", "Song One"),
        ("Artist C", "Song Four"),
        ("Artist D", "Song Five"),
    ]


def test_month_param_overrides_peak_and_is_returned() -> None:
    result = _history({"year": "2024", "month": "3"})
    assert result["month"] == 3
    assert result["peakMonth"] == 7
    assert [song["track"] for song in result["songs"]] == ["Song One", "Song Two"]


def test_blank_params_are_treated_as_omitted() -> None:
    result = _history({"year": " ", "month": ""})
    assert result["year"] == 2024
    assert result["month"] == 7


@pytest.mark.parametrize(
    "params",
    [
        {"year": "twenty"},
        {"year": "2024.0"},
        {"year": "-2024"},
        {"year": "1999"},
        {"month": "0"},
        {"month": "13"},
        {"month": "july"},
        {"year": "2024", "month": "1.5"},
    ],
)
def test_invalid_params_raise_value_error(params: dict) -> None:
    with pytest.raises(ValueError):
        _history(params)


def test_year_without_listening_raises_value_error() -> None:
    with pytest.raises(ValueError):
        history({"records": _records().iloc[0:0]}, {"year": "2024"})


def test_invalid_timestamps_are_ignored() -> None:
    records = _records()
    records.loc[0, "timestamp"] = pd.NaT  # 2023 play loses its date
    result = _history({}, records)
    assert result["years"] == [2024]
    assert result["year"] == 2024


def test_plays_above_max_are_excluded_and_rules_are_reported() -> None:
    records = pd.concat(
        [
            _records(),
            pd.DataFrame(
                {
                    "timestamp": pd.to_datetime(
                        ["2024-05-01 10:00:00+00:00", "2024-05-02 10:00:00+00:00"],
                        utc=True,
                    ),
                    "msPlayed": [MAX_PLAY_MS + 1, MAX_PLAY_MS],
                    "artistName": ["Long", "Edge"],
                    "trackName": ["Too Long", "Exactly Max"],
                }
            ),
        ],
        ignore_index=True,
    )
    result = _history({"year": "2024"}, records)
    months = {entry["month"]: entry for entry in result["months"]}
    assert months[5] == {"month": 5, "minutes": 60.0, "plays": 1}
    assert result["rules"] == {"minPlaySeconds": 30, "maxPlayMinutes": 60}


def test_weekdays_summarise_selected_month_in_utc_monday_first() -> None:
    result = _history({"year": "2024", "month": "7"})
    weekdays = result["weekdays"]
    assert [entry["weekday"] for entry in weekdays] == list(range(7))
    # 1 and 8 July 2024 were Mondays and 7 July was a Sunday; the 12 July play is below the threshold.
    assert weekdays[0] == {"weekday": 0, "minutes": 10.0, "plays": 2}
    assert weekdays[6] == {"weekday": 6, "minutes": 5.0, "plays": 1}
    assert sum(entry["plays"] for entry in weekdays) == 11


def test_weekday_uses_utc_end_timestamp_across_year_boundary() -> None:
    result = _history({"year": "2023", "month": "12"})
    assert result["weekdays"][6] == {"weekday": 6, "minutes": 10.0, "plays": 1}


def test_days_cover_every_calendar_day_with_zero_fill() -> None:
    result = _history({"year": "2024", "month": "7"})
    days = result["days"]
    assert len(days) == 31
    assert days[0] == {"day": 1, "date": "2024-07-01", "minutes": 5.0, "plays": 1}
    assert days[1]["date"] == "2024-07-02"
    assert days[11] == {"day": 12, "date": "2024-07-12", "minutes": 0.0, "plays": 0}
    assert days[30]["date"] == "2024-07-31"
    assert sum(entry["plays"] for entry in days) == 11


def test_february_day_count_follows_leap_years() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2024-02-10 10:00:00+00:00"], utc=True),
            "msPlayed": [60_000],
            "artistName": ["A"],
            "trackName": ["X"],
        }
    )
    result = _history({"year": "2024", "month": "2"}, records)
    assert len(result["days"]) == 29
    assert result["days"][-1]["date"] == "2024-02-29"


def test_month_breakdown_is_empty_when_no_listening_exists() -> None:
    result = _history({}, _records().iloc[0:0])
    assert result["weekdays"] == []
    assert result["days"] == []
    assert result["rules"] == {"minPlaySeconds": 30, "maxPlayMinutes": 60}


def test_all_time_returns_annual_series_with_empty_years_and_busiest() -> None:
    records = _records()
    # 2023 has one 10-minute play; 2024 has 55 minutes. Add a 2026 play so 2025 is an empty year.
    extra = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2026-01-05 10:00:00+00:00"], utc=True),
            "msPlayed": [60_000],
            "artistName": ["Artist Z"],
            "trackName": ["Later"],
        }
    )
    result = _history({"year": "all"}, pd.concat([records, extra], ignore_index=True))
    assert result["allTime"] is True
    assert result["years"] == [2023, 2024, 2026]
    assert result["year"] is None
    assert result["month"] is None
    assert result["selectedMonth"] is None
    assert result["months"] == []
    assert result["busiestYear"] == 2024
    annual = {entry["year"]: entry for entry in result["annual"]}
    assert [entry["year"] for entry in result["annual"]] == [2023, 2024, 2025, 2026]
    assert annual[2023] == {"year": 2023, "minutes": 10.0, "plays": 1, "busiest": False}
    assert annual[2024]["minutes"] == 59.0
    assert annual[2024]["plays"] == 13
    assert annual[2024]["busiest"] is True
    assert annual[2025] == {"year": 2025, "minutes": 0.0, "plays": 0, "busiest": False}
    assert sum(entry["busiest"] for entry in result["annual"]) == 1


def test_all_time_is_case_insensitive_and_ignores_month() -> None:
    result = _history({"year": " ALL ", "month": "7"})
    assert result["allTime"] is True
    assert result["month"] is None
    assert result["songs"] == []


def test_all_time_busiest_tie_resolves_to_earliest_year() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2022-06-01 10:00:00+00:00", "2024-06-01 10:00:00+00:00"], utc=True
            ),
            "msPlayed": [60_000, 60_000],
            "artistName": ["A", "B"],
            "trackName": ["X", "Y"],
        }
    )
    result = _history({"year": "all"}, records)
    assert [entry["year"] for entry in result["annual"]] == [2022, 2023, 2024]
    assert result["busiestYear"] == 2022
    assert result["annual"][1]["plays"] == 0


def test_all_time_without_listening_returns_empty_shape() -> None:
    result = _history({"year": "all"}, _records().iloc[0:0])
    assert result["years"] == []
    assert result["allTime"] is False
    assert result["annual"] == []
    assert result["busiestYear"] is None


def test_blank_year_keeps_latest_year_behaviour_and_reports_selected_month() -> None:
    result = _history({})
    assert result["allTime"] is False
    assert result["year"] == 2024
    assert result["selectedMonth"] == "2024-07"
    assert result["annual"] == []
    assert result["busiestYear"] is None


def test_selected_month_is_none_when_no_month_is_chosen() -> None:
    records = _records().iloc[0:1]
    result = _history({"year": "2023"}, records)
    assert result["month"] == 12
    assert result["selectedMonth"] == "2023-12"
    empty = _history({"year": "2023", "month": "1"}, records)
    assert empty["selectedMonth"] == "2023-01"
