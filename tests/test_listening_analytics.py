"""Synthetic examples for the reusable listening analytics interfaces."""

import pandas as pd
import pytest

from src.pipeline.listening_analytics import (
    calculate_listening_streak,
    calculate_monthly_average,
    calculate_monthly_listening,
    find_legacy_discoveries,
)
from src.pipeline.lookup_analytics import calculate_lookup_data


def test_streak_uses_active_days_within_the_supplied_period() -> None:
    daily = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2023-12-31", "2024-01-01", "2024-01-02", "2024-01-03"]
            ),
            "hours_listened": [1.0, 0.1, 0.0, 1.0],
        }
    )
    assert calculate_listening_streak(daily) == 2
    assert calculate_listening_streak(daily[daily["date"].dt.year == 2024]) == 1
    assert calculate_listening_streak(daily.iloc[0:0]) == 0


def test_monthly_listening_and_comparison_average() -> None:
    months = pd.date_range("2023-01-01", "2025-01-01", freq="MS")
    records = pd.DataFrame({"timestamp": months, "msPlayed": [86400000] * len(months)})
    records.loc[records["timestamp"] == "2025-01-01", "msPlayed"] = 864000000
    assert (
        calculate_monthly_listening(records.iloc[-1:]).tolist() == [10.0] + [0.0] * 11
    )
    assert calculate_monthly_average(records).tolist() == [1.0] * 12
    incomplete = records[
        records["timestamp"].isin(pd.to_datetime(["2023-01-01", "2024-01-01"]))
    ]
    assert calculate_monthly_average(incomplete).tolist() == [1.0] + [0.0] * 11
    assert calculate_monthly_average(records.iloc[0:0]).tolist() == [0.0] * 12


def test_monthly_average_stops_at_first_incomplete_block() -> None:
    months = pd.date_range("2021-01-01", "2025-01-01", freq="MS")
    records = pd.DataFrame({"timestamp": months, "msPlayed": 86400000})
    records.loc[records["timestamp"].dt.year == 2022, "msPlayed"] = 864000000
    records = records[records["timestamp"] != pd.Timestamp("2022-06-01")]
    assert calculate_monthly_average(records).tolist() == [1.0] * 12


def test_legacy_discoveries_preserve_threshold_and_all_time_ranking() -> None:
    expanded = pd.DataFrame(
        [("Later", 2023)]
        + [("Later", 2024)] * 30
        + [("Steady", 2024)] * 6
        + [("Few", 2024)] * 5,
        columns=["artistName", "year"],
    )
    assert find_legacy_discoveries(expanded, 2024) == ["Later", "Steady"]
    assert find_legacy_discoveries(expanded, 2023) == []
    assert find_legacy_discoveries(expanded.iloc[0:0], 2024) == []


def test_lookup_uses_selected_plays_and_includes_skip_time(pipeline_data: dict) -> None:
    keys = ["valid_plays", "expanded_valid_plays", "records", "expanded_records"]
    selected = {
        key: frame[frame["year"] == 2024].copy()
        for key, frame in pipeline_data.items()
        if key in keys
    }
    result = calculate_lookup_data(selected)
    artist = result["artist_summary"].set_index("artistName")
    assert artist.loc["Mixer", "total_plays"] == 2
    assert artist.loc["Mixer", "total_ms"] == 180000
    assert "total_months" not in result
    assert "global_avg_plays_per_month" not in result
    result = calculate_lookup_data(
        {key: value.iloc[0:0] for key, value in selected.items()}
    )
    assert result["artist_summary"].empty
    assert result["song_summary"].empty


def test_lookup_includes_skip_time_without_creating_skip_only_profiles(
    pipeline_data: dict,
) -> None:
    keys = ["valid_plays", "expanded_valid_plays", "records", "expanded_records"]
    selected = {key: pipeline_data[key].copy() for key in keys}
    for key in ("records", "expanded_records"):
        skip = selected[key][selected[key]["artistName"] == "Artist B"].copy()
        skip["msPlayed"] = 10000
        selected[key] = pd.concat([selected[key], skip], ignore_index=True)
    result = calculate_lookup_data(selected)
    assert (
        result["artist_summary"].set_index("artistName").loc["Artist B", "total_ms"]
        == 70000
    )
    assert (
        result["song_summary"]
        .set_index(["artistName", "trackName"])
        .loc[("Artist B", "Dance (Mixer Remix)"), "total_ms"]
        == 70000
    )
    assert "Brief" not in result["song_summary"]["trackName"].tolist()


@pytest.mark.parametrize("expanded", ["missing", "none", "empty"])
def test_lookup_expanded_plays_fallback(pipeline_data: dict, expanded: str) -> None:
    data = pipeline_data.copy()
    if expanded == "missing":
        del data["expanded_valid_plays"]
    elif expanded == "none":
        data["expanded_valid_plays"] = None
    else:
        data["expanded_valid_plays"] = data["expanded_valid_plays"].iloc[0:0]

    result = calculate_lookup_data(data)
    expected_data = pipeline_data.copy()
    expected_data["expanded_valid_plays"] = (
        data["expanded_valid_plays"] if expanded == "empty" else data["valid_plays"]
    )
    expected = calculate_lookup_data(expected_data)
    for key in (
        "artist_monthly",
        "artist_yearly",
        "artist_summary",
        "artist_hour_day",
        "artist_song_year",
    ):
        pd.testing.assert_frame_equal(result[key], expected[key])
