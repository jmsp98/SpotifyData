"""Synthetic tests for UTC record-end hourly listening calculations."""

import json

import pandas as pd
import pytest

from src.pipeline.hourly import allocate_hourly_utc, average_hourly_utc
from src.pipeline.period import select_period
from src.pipeline.runner import RunPipeline
from src.pipeline.time_aggregation import TimeAggregator


def test_record_end_allocation_conserves_time_across_year_and_hour() -> None:
    records = pd.DataFrame(
        {
            "timestamp": ["2024-01-01T00:00:30.500Z", "2024-01-01T01:00:00Z"],
            "msPlayed": [61001.0, 30000.0],
        }
    )
    result = allocate_hourly_utc(records)
    assert result.to_dict("records") == [
        {
            "date": pd.Timestamp("2023-12-31").date(),
            "hour": 23,
            "listening_ms": 30501.0,
        },
        {"date": pd.Timestamp("2024-01-01").date(), "hour": 0, "listening_ms": 60500.0},
    ]
    assert result["listening_ms"].sum() == 91001.0
    averages = average_hourly_utc(result, denominator_days=2)
    assert len(averages) == 24
    assert averages.loc[averages["hour"] == 23, "avg_minutes_listened"].iloc[
        0
    ] == pytest.approx(30501 / 120000)
    assert averages.loc[averages["hour"] == 0, "avg_minutes_listened"].iloc[
        0
    ] == pytest.approx(60500 / 120000)


def test_pipeline_allocates_selected_records_without_clipping(history_dir) -> None:
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2024-01-01T00:00:10Z", "ms_played": 30000},
        {**template, "ts": "2024-01-01T00:00:10Z", "ms_played": 20000},
        {**template, "ts": "2023-12-31T23:59:50Z", "ms_played": 60000},
        {**template, "ts": "2024-01-01T03:00:00Z", "ms_played": 3600001},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    result = select_period(pipeline.get_all_data(), "year", year=2024)
    assert len(result["valid_plays"]) == 1
    assert len(result["skips"]) == 1
    values = result["listeningpattern_hourly"].set_index(["month", "time_of_day"])[
        "avg_minutes_listened"
    ]
    assert values.loc[("2023-12", "23:00")] == pytest.approx(30000 / 60000)
    assert values.loc[("2024-01", "00:00")] == pytest.approx(20000 / 60000)
    assert values.sum() == pytest.approx(50000 / 60000)


def test_offsets_dst_duplicates_and_fractional_milliseconds() -> None:
    records = pd.DataFrame(
        {
            "timestamp": [
                "2024-03-31T01:00:00+00:00",
                "2024-03-31T02:00:00+01:00",
                "2024-10-27T01:00:00+00:00",
                "2024-10-27T01:00:00+01:00",
                "2024-03-31T01:00:00.001Z",
            ],
            "msPlayed": [3600000, 3600000, 30000, 30000, 1.5],
            "country": ["GB", "US", "GB", "GB", "ZZ"],
        },
        index=[1, 1, 2, 2, 3],
    )
    result = allocate_hourly_utc(records)
    values = result.set_index(["date", "hour"])["listening_ms"]
    assert values.loc[(pd.Timestamp("2024-03-31").date(), 0)] == 7200000.5
    assert values.loc[(pd.Timestamp("2024-03-31").date(), 1)] == 1.0
    assert values.loc[(pd.Timestamp("2024-10-27").date(), 0)] == 30000
    assert values.loc[(pd.Timestamp("2024-10-26").date(), 23)] == 30000
    assert result["listening_ms"].sum() == 7260001.5


def test_denominators_are_explicit_and_zero_record_days_are_retained() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2024-02-01 10:00", "2024-02-03 10:00"]),
            "msPlayed": [60000, 0],
            "country": ["ZZ", "ZZ"],
        }
    )
    allocated = allocate_hourly_utc(records)
    assert average_hourly_utc(allocated, denominator_days=3).loc[
        9, "avg_minutes_listened"
    ] == pytest.approx(1 / 3)
    monthly = (
        TimeAggregator(records)
        .compute_listeningpattern_hourly()
        .listeningpattern_hourly
    )
    assert monthly.loc[9, "avg_minutes_listened"] == pytest.approx(0.5)
    only_zero = (
        TimeAggregator(records.iloc[1:])
        .compute_listeningpattern_hourly()
        .listeningpattern_hourly
    )
    assert len(only_zero) == 24
    assert only_zero["avg_minutes_listened"].sum() == 0
    empty = allocate_hourly_utc(pd.DataFrame())
    assert (
        average_hourly_utc(empty, denominator_days=1)["avg_minutes_listened"].sum() == 0
    )
    for denominator in (0, -1, 1.5, True, None):
        with pytest.raises(ValueError):
            average_hourly_utc(empty, denominator_days=denominator)


@pytest.mark.parametrize("duration", [-1, None, float("inf"), 3600001, True])
def test_allocator_rejects_non_included_durations(duration) -> None:
    with pytest.raises(ValueError):
        allocate_hourly_utc(
            pd.DataFrame({"timestamp": ["2024-01-01T10:00Z"], "msPlayed": [duration]})
        )


def test_allocator_rejects_undated_records() -> None:
    with pytest.raises(ValueError):
        allocate_hourly_utc(
            pd.DataFrame({"timestamp": ["invalid"], "msPlayed": [1000]})
        )


def test_leap_day_rollover_and_monthly_weighted_conservation() -> None:
    records = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2024-02-29 23:59:59", "2024-03-01 00:00:30", "2024-03-03 02:00:00"]
            ),
            "msPlayed": [1000, 60000, 120000],
            "country": ["ZZ", "GB", "US"],
        }
    )
    allocated = allocate_hourly_utc(records)
    values = allocated.set_index(["date", "hour"])["listening_ms"]
    assert values.loc[(pd.Timestamp("2024-02-29").date(), 23)] == 31000
    assert values.loc[(pd.Timestamp("2024-03-01").date(), 0)] == 30000
    assert values.loc[(pd.Timestamp("2024-03-03").date(), 1)] == 120000
    monthly = (
        TimeAggregator(records)
        .compute_listeningpattern_hourly()
        .listeningpattern_hourly
    )
    sums = monthly.groupby("month")["avg_minutes_listened"].sum()
    assert sums["2024-02"] * 1 + sums["2024-03"] * 2 == pytest.approx(181000 / 60000)


def test_allocator_checks_epoch_boundary() -> None:
    records = pd.DataFrame(
        {"timestamp": ["1970-01-01T00:00:00.500Z"], "msPlayed": [500.0]}
    )
    result = allocate_hourly_utc(records)
    assert result.iloc[0]["listening_ms"] == 500
    records.loc[0, "msPlayed"] = 501
    with pytest.raises(ValueError):
        allocate_hourly_utc(records)
