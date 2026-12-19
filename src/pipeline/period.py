"""Recompute pipeline results for a UTC record-end date selection."""

from datetime import date, datetime, timezone

import pandas as pd

from src.pipeline.aggregations import Aggregator
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.time_aggregation import TimeAggregator


def get_period_bounds(
    period: str,
    *,
    year: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    today: date | None = None,
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Resolve inclusive UTC calendar dates for a period.

    :param period: One of all, rolling, year or custom
    :param year: Calendar year for the year selection
    :param start_date: Inclusive ISO date for a custom selection
    :param end_date: Inclusive ISO date for a custom selection
    :param today: UTC calendar date override, for reproducible callers
    :return: Inclusive bounds, or None for all time
    :raises ValueError: If the period or its dates are invalid
    """
    if period == "all":
        return None
    try:
        if period == "rolling":
            end = pd.Timestamp(today or datetime.now(timezone.utc).date())
            start = end - pd.DateOffset(months=12) + pd.Timedelta(days=1)
        elif period == "year":
            if isinstance(year, bool) or not isinstance(year, int):
                raise ValueError("Invalid year")
            start = pd.Timestamp(date(year, 1, 1))
            end = pd.Timestamp(date(year, 12, 31))
        elif period == "custom":
            start = pd.Timestamp(date.fromisoformat(start_date))
            end = pd.Timestamp(date.fromisoformat(end_date))
        else:
            raise ValueError("Unknown period")
        if start > end:
            raise ValueError("Invalid range")
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Choose a valid date range") from exc
    return start, end


def select_period_records(
    frame: pd.DataFrame,
    period: str,
    *,
    year: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    today: date | None = None,
) -> pd.DataFrame:
    """Select records using inclusive UTC end dates without modifying input.

    Rolling periods include today and start the day after the corresponding
    date twelve calendar months ago. Undated records appear only in all time.

    :param frame: Records with a timestamp column of strings or datetimes, parsed as UTC; unparseable values are treated as undated
    :param period: One of all, rolling, year or custom
    :param year: Calendar year for the year selection
    :param start_date: Inclusive ISO date for a custom selection
    :param end_date: Inclusive ISO date for a custom selection
    :param today: UTC calendar date override, for reproducible callers
    :return: A copy of the selected records; for period all, a copy of the frame
    :raises ValueError: If the period or its dates are invalid
    """
    bounds = get_period_bounds(
        period, year=year, start_date=start_date, end_date=end_date, today=today
    )
    if bounds is None:
        return frame.copy()
    start, end = bounds

    if frame.empty and "timestamp" not in frame:
        return frame.copy()
    timestamps = pd.to_datetime(
        frame["timestamp"], utc=True, format="mixed", errors="coerce"
    )
    dates = timestamps.dt.tz_localize(None).dt.normalize()
    return frame.loc[(dates >= start) & (dates <= end)].copy()


def select_period(
    data: dict,
    period: str,
    *,
    year: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    today: date | None = None,
) -> dict:
    """Recompute pipeline results for inclusive UTC record-end dates.

    Imported years can be partial. Bounded results exclude undated records;
    ``undated_unknown_durations`` is the all-history count that cannot be
    assigned to a period, not a period count. The summary counts only dated
    unknown durations in the selected period. Overlong review records are
    filtered by the same dates and remain excluded from analytics. Artist
    credits retain the existing all-history expansion, including repeated
    credits when a record has both featured and remix artists.

    :param data: Complete current-schema pipeline results, including cached credits; timestamp columns hold strings or datetimes parsed as UTC
    :param period: One of all, rolling, year or custom
    :param year: Calendar year for the year selection
    :param start_date: Inclusive ISO date for a custom selection
    :param end_date: Inclusive ISO date for a custom selection
    :param today: UTC calendar date override, for reproducible callers
    :return: For period all, a shallow copy of the input dictionary (its DataFrames are shared); otherwise a new dictionary containing period-specific analytical results
    :raises ValueError: If the period or its dates are invalid
    """
    if period == "all":
        return data.copy()
    if period == "rolling" and today is None:
        today = datetime.now(timezone.utc).date()

    def select(frame: pd.DataFrame) -> pd.DataFrame:
        return select_period_records(
            frame,
            period,
            year=year,
            start_date=start_date,
            end_date=end_date,
            today=today,
        )

    records = select(data["records"])
    expanded = select(data["expanded_records"])
    unknown = data["unknown_duration_timestamps"]
    selected_unknown = select(unknown)
    valid = records.loc[records["msPlayed"] >= MIN_PLAY_MS].copy()
    agg = Aggregator(records, valid).compute_all(expanded_records=expanded)
    summary = agg.play_summary_df
    summary.loc[0, "unknown_durations"] = len(selected_unknown)
    result = {
        **data,
        "records": records,
        "overlong_records": select(data["overlong_records"]),
        "expanded_records": expanded,
        "valid_plays": valid,
        "skips": records.loc[records["msPlayed"] < MIN_PLAY_MS].copy(),
        "unknown_duration_timestamps": selected_unknown,
        "undated_unknown_durations": int(
            pd.to_datetime(
                unknown["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            .isna()
            .sum()
        ),
        "expanded_valid_plays": agg.expanded_valid_plays_df,
        "play_summary": summary,
        "plays_per_song": agg.plays_per_song_df,
        "plays_per_year": agg.plays_per_year_df,
        "plays_per_artist": agg.plays_per_artist_df,
        "plays_per_artist_day": agg.plays_per_artist_day_df,
        "plays_per_artist_year": agg.plays_per_artist_year_df,
        "plays_per_album": agg.plays_per_album_df,
        "plays_per_album_year": agg.plays_per_album_year_df,
    }
    for key in (
        "plays_per_artist",
        "plays_per_artist_day",
        "plays_per_artist_year",
        "plays_per_song",
        "plays_per_year",
        "plays_per_album",
        "plays_per_album_year",
    ):
        if result[key].empty:
            result[key] = result[key].reindex(columns=data[key].columns)
    if records.empty:
        result["listeningpattern_hourly"] = pd.DataFrame(
            columns=["month", "time_of_day", "avg_minutes_listened"]
        )
        result["listeningpattern_daily"] = pd.DataFrame(
            columns=["date", "hours_listened"]
        )
    else:
        time = TimeAggregator(records)
        time.compute_listeningpattern_hourly().compute_listeningpattern_daily()
        result["listeningpattern_hourly"] = time.listeningpattern_hourly
        result["listeningpattern_daily"] = time.listeningpattern_daily
    return result
