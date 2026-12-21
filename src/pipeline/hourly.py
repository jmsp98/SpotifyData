"""UTC record-end interval allocation and explicit hourly averaging."""

from numbers import Integral

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS


def allocate_hourly_utc(records: pd.DataFrame) -> pd.DataFrame:
    """Sum included record durations by UTC date and hour, in milliseconds.

    Each record occupies [end - duration, end). Naive timestamps are UTC;
    aware timestamps are converted to UTC. Input must already be filtered to
    included records with valid timestamps and finite durations from zero to
    MAX_PLAY_MS that do not extend before the Unix epoch. Zero-duration records
    have no allocated interval. Skips are included; records must not be
    artist-expanded. Duplicate records and overlapping intervals are summed
    independently.

    Select records first with select_period_records for UTC end-date selection;
    the entire interval contributes, even outside the selected dates.

    :param records: Frame with timestamp and msPlayed columns
    :return: Sorted date, hour, listening_ms frame, with only non-zero bins
    :raises ValueError: If a record does not meet the input contract
    """
    columns = ["date", "hour", "listening_ms"]
    if records.empty:
        return pd.DataFrame(columns=columns)
    ends = pd.to_datetime(
        records["timestamp"], utc=True, format="mixed", errors="coerce"
    )
    durations = pd.to_numeric(records["msPlayed"], errors="coerce").astype("float64")
    invalid = (
        ends.isna()
        | ~np.isfinite(durations)
        | durations.lt(0)
        | durations.gt(MAX_PLAY_MS)
        | ends.lt(
            pd.Timestamp("1970-01-01", tz="UTC")
            + pd.to_timedelta(
                durations.clip(lower=0, upper=MAX_PLAY_MS).fillna(0), unit="ms"
            )
        )
        | records["msPlayed"].map(lambda value: isinstance(value, (bool, np.bool_)))
    )
    if invalid.any():
        raise ValueError("Hourly allocation requires valid included records")

    hour = ends.dt.floor("h")
    current_ms = np.minimum(durations, (ends - hour).dt.total_seconds() * 1000)
    previous_ms = durations - current_ms
    segments = []
    for hours, milliseconds in (
        (hour, current_ms),
        (hour - pd.Timedelta(hours=1), previous_ms),
    ):
        positive = milliseconds > 0
        segments.append(
            pd.DataFrame(
                {
                    "date": hours[positive].dt.date,
                    "hour": hours[positive].dt.hour,
                    "listening_ms": milliseconds[positive],
                }
            )
        )
    allocated = pd.concat(segments, ignore_index=True)
    if allocated.empty:
        return pd.DataFrame(columns=columns)
    return allocated.groupby(["date", "hour"], as_index=False)["listening_ms"].sum()


def average_hourly_utc(
    allocated: pd.DataFrame, *, denominator_days: int
) -> pd.DataFrame:
    """Calculate 24 UTC hourly averages using the caller's explicit day count.

    The denominator is not inferred, so callers must choose and explain their
    own period and day-count policy. Empty allocations yield 24 zeroes when a
    positive denominator is provided; a zero or invalid denominator is rejected.

    :param allocated: Output of allocate_hourly_utc, optionally filtered by date
    :param denominator_days: Positive integer number of days
    :return: Frame with hour, time_of_day and avg_minutes_listened columns
    :raises ValueError: If denominator_days is not a positive integer
    """
    if (
        isinstance(denominator_days, bool)
        or not isinstance(denominator_days, Integral)
        or denominator_days <= 0
    ):
        raise ValueError("denominator_days must be a positive integer")
    totals = (
        allocated.groupby("hour")["listening_ms"].sum().reindex(range(24), fill_value=0)
    )
    return pd.DataFrame(
        {
            "hour": range(24),
            "time_of_day": [f"{hour:02d}:00" for hour in range(24)],
            "avg_minutes_listened": totals.to_numpy() / (60000 * denominator_days),
        }
    )
