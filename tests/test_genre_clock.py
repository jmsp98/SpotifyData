"""Synthetic checks for the Genres time-of-day profile."""

import json

import numpy as np
import pandas as pd
import pytest
from dash import Dash, html
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.genre_clock import (
    ALL_CLASSIFIED,
    build_genre_clock,
    label_options,
)
from src.dashboard.tabs.genres import GenresTab


def _records() -> pd.DataFrame:
    """Build unexpanded synthetic records with known UTC hour totals.

    Hour 10 holds 360,000 ms in all: Indie 180,000, Dance 120,000 and 120,000 unclassified.
    Hour 11 holds only an exact one-hour record that ends at 12:00 UTC.
    """
    rows = [
        ("2023-06-01 10:30:00", 60000, ["Indie"], ["Rock"]),
        ("2024-01-01 10:30:00", 60000, ["Indie"], ["Rock"]),
        ("2024-01-01 10:45:00", 60000, ["Indie", "Dance"], []),
        ("2024-01-01 10:50:00", 120000, [], []),
        ("2024-07-02 10:55:00", 60000, ["Dance"], []),
    ]
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([row[0] for row in rows], utc=True),
            "msPlayed": [row[1] for row in rows],
            "styles": [row[2] for row in rows],
            "genres": [row[3] for row in rows],
            "year": [2023, 2024, 2024, 2024, 2024],
        }
    )


def _clock_period(
    records: pd.DataFrame,
    selection: str,
    labels: str = "styles",
    period: str = "all",
    year: int | None = None,
    start: str | None = None,
    end: str | None = None,
    compare_year: int | None = None,
) -> str:
    app = Dash(__name__)
    GenresTab({"records": records}).register_callbacks(app)
    app.layout = html.Div()
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "genres-clock.children",
            "outputs": {"id": "genres-clock", "property": "children"},
            "inputs": [
                {"id": "genres-labels", "property": "value", "value": labels},
                {
                    "id": "genres-clock-label",
                    "property": "value",
                    "value": selection,
                },
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
                {
                    "id": "genres-compare-year",
                    "property": "value",
                    "value": compare_year,
                },
            ],
            "changedPropIds": ["genres-clock-label.value"],
            "state": [],
        },
    )
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _hour(clock_hours: pd.DataFrame, hour: int) -> pd.Series:
    return clock_hours.loc[clock_hours["hour"] == hour].iloc[0]


def test_record_ending_on_the_hour_is_allocated_to_the_previous_hour() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2024-01-01 12:00:00"], utc=True),
            "msPlayed": [3600000],
            "styles": [["Indie"]],
        }
    )
    clock = build_genre_clock(records, "styles", "Indie")
    assert _hour(clock.hours, 11)["selected_minutes"] == pytest.approx(60)
    assert _hour(clock.hours, 12)["selected_minutes"] == 0
    assert clock.included == 1


def test_share_uses_all_listening_including_unclassified_and_absolute_minutes_differ() -> (
    None
):
    clock = build_genre_clock(_records(), "styles", "Indie")
    hour_ten = _hour(clock.hours, 10)
    assert hour_ten["selected_minutes"] == pytest.approx(3)
    assert hour_ten["all_minutes"] == pytest.approx(6)
    assert hour_ten["share"] == pytest.approx(0.5)
    assert hour_ten["unclassified_share"] == pytest.approx(1 / 3)


def test_hours_without_listening_have_no_share() -> None:
    clock = build_genre_clock(_records(), "styles", "Indie")
    empty = _hour(clock.hours, 3)
    assert empty["all_minutes"] == 0
    assert np.isnan(empty["share"])
    assert np.isnan(empty["unclassified_share"])


def test_overlapping_labels_count_fully_for_each_label_once_for_all() -> None:
    records = _records()
    indie = build_genre_clock(records, "styles", "Indie").hours
    dance = build_genre_clock(records, "styles", "Dance").hours
    everything = build_genre_clock(records, "styles", ALL_CLASSIFIED).hours
    assert _hour(indie, 10)["selected_minutes"] + _hour(dance, 10)[
        "selected_minutes"
    ] == pytest.approx(5)
    assert _hour(everything, 10)["selected_minutes"] == pytest.approx(4)
    assert _hour(everything, 10)["share"] == pytest.approx(4 / 6)


def test_exclusions_are_counted_and_overlong_boundary_is_kept() -> None:
    records = _records().iloc[:1].copy()
    extra = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    None,
                    "2024-01-01 09:00:00",
                    "2024-01-01 09:10:00",
                    "2024-01-01 09:20:00",
                ],
                utc=True,
            ),
            "msPlayed": [60000, np.nan, -1, 3600001],
            "styles": [["Indie"]] * 4,
            "genres": [[]] * 4,
            "year": [2024] * 4,
        }
    )
    clock = build_genre_clock(pd.concat([records, extra]), "styles", "Indie")
    assert clock.exclusions.missing_timestamp == 1
    assert clock.exclusions.invalid_duration == 2
    assert clock.exclusions.over_one_hour == 1
    assert clock.included == 1


def test_label_options_order_by_listening_time() -> None:
    assert label_options(_records(), "styles") == ["Indie", "Dance"]


def test_render_seam_shows_selected_period_share_and_exact_values() -> None:
    text = _clock_period(_records(), "Indie", period="year", year=2024)
    assert "40.0%" in text
    assert "2 min 0 sec" in text
    assert "No listening" in text
    assert '"type":"bar"' in text and '"type":"scatter"' in text


def test_render_seam_selected_period_excludes_other_years() -> None:
    text = _clock_period(_records(), "Indie", period="year", year=2023)
    assert "100.0%" in text
    assert "1 min 0 sec" in text


def test_render_seam_no_records_in_period_is_explicit() -> None:
    text = _clock_period(_records(), "Indie", period="year", year=2022)
    assert "No included listening in this period." in text


def test_render_seam_all_classified_option_shows_overlap_and_unclassified() -> None:
    text = _clock_period(_records(), ALL_CLASSIFIED)
    assert "All classified listening is 66.7%" in text
    assert "33.3%" in text


def test_render_seam_names_missing_timestamps_and_invalid_durations() -> None:
    records = _records().copy()
    records.loc[0, "timestamp"] = pd.NaT
    records.loc[1, "msPlayed"] = np.nan
    text = _clock_period(records, "Indie")
    assert "1 without a usable timestamp" in text
    assert "1 with a missing or invalid duration" in text


def test_render_seam_no_classification_is_explicit() -> None:
    records = _records().assign(styles=None)
    text = _clock_period(records, ALL_CLASSIFIED)
    assert "No classified listening in this period" in text


def test_render_seam_no_data_is_explicit() -> None:
    empty = _records().iloc[0:0]
    text = _clock_period(empty, ALL_CLASSIFIED)
    assert "No included listening in this period." in text


def test_render_seam_invalid_date_range_uses_existing_message() -> None:
    text = _clock_period(
        _records(), "Indie", period="custom", start="2024-02-02", end="2024-01-01"
    )
    assert "Choose a valid date range." in text


def test_initial_layout_defaults_to_most_listened_label() -> None:
    layout = json.dumps(
        GenresTab({"records": _records()}).get_layout(), cls=PlotlyJSONEncoder
    )
    assert '"id": "genres-clock-label"' in layout
    assert '"value": "Indie"' in layout


def _schedule_mix_records() -> pd.DataFrame:
    """Hour 10 doubles in volume between years while Indie's share stays 50%.

    2023: 2 minutes in hour 10, 1 minute Indie. 2024: 6 minutes, 3 minutes Indie.
    """
    rows = [
        ("2023-03-01 10:30:00", ["Indie"]),
        ("2023-03-01 10:45:00", []),
        ("2024-03-01 10:10:00", ["Indie"]),
        ("2024-03-01 10:20:00", ["Indie"]),
        ("2024-03-01 10:30:00", ["Indie"]),
        ("2024-03-01 10:40:00", []),
        ("2024-03-01 10:50:00", []),
        ("2024-03-01 10:55:00", []),
    ]
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([row[0] for row in rows], utc=True),
            "msPlayed": [60000] * len(rows),
            "styles": [row[1] for row in rows],
            "genres": [[] for _ in rows],
            "year": [int(row[0][:4]) for row in rows],
        }
    )


def test_schedule_mix_keeps_volume_and_share_distinct_in_each_year() -> None:
    records = _schedule_mix_records()
    earlier = build_genre_clock(records[records["year"] == 2023], "styles", "Indie")
    later = build_genre_clock(records[records["year"] == 2024], "styles", "Indie")
    assert _hour(earlier.hours, 10)["all_minutes"] == pytest.approx(2)
    assert _hour(later.hours, 10)["all_minutes"] == pytest.approx(6)
    assert _hour(earlier.hours, 10)["share"] == pytest.approx(0.5)
    assert _hour(later.hours, 10)["share"] == pytest.approx(0.5)


def test_paired_year_shows_both_volumes_and_shares_on_the_same_hours() -> None:
    text = _clock_period(
        _schedule_mix_records(), "Indie", period="year", year=2024, compare_year=2023
    )
    assert "2023: all listening in hour" in text
    assert "2 min 0 sec" in text and "6 min 0 sec" in text
    assert "1 min 0 sec" in text and "3 min 0 sec" in text
    assert text.count("50.0%") >= 2
    assert '"name":"2023"' in text and '"name":"2024"' in text
    assert '"range":[0,100]' in text


def test_paired_year_reports_label_coverage_and_no_sleep_inference() -> None:
    text = _clock_period(
        _schedule_mix_records(), "Indie", period="year", year=2024, compare_year=2023
    )
    assert "2024: 50.0% of listening is classified" in text
    assert "2023: 50.0% of listening is classified" in text
    assert "no sleep or waking hours are inferred" in text


def test_compare_year_without_listening_is_explicit_and_main_still_shows() -> None:
    text = _clock_period(
        _schedule_mix_records(), "Indie", period="year", year=2024, compare_year=2022
    )
    assert "No dated included listening in 2022, so it is not compared." in text
    assert "3 min 0 sec" in text


def test_compare_is_ignored_outside_year_period_and_for_same_year() -> None:
    text = _clock_period(
        _schedule_mix_records(), "Indie", period="all", compare_year=2023
    )
    assert "2023" not in text
    text = _clock_period(
        _schedule_mix_records(), "Indie", period="year", year=2024, compare_year=2024
    )
    assert "2023" not in text and "not compared" not in text
