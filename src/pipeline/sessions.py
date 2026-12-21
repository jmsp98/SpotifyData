"""Derive estimated sessions from selected, unexpanded listening records."""

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS


def calculate_sessions(records: pd.DataFrame) -> pd.DataFrame:
    """Group eligible records into sessions using a 30-minute inactivity gap.

    Records require a UTC-parseable end and a finite duration from zero through
    one hour, with a start no earlier than the Unix epoch. A record starting
    exactly 30 minutes after the latest end remains in the same session. Starts
    are inferred by subtracting duration from end, at nanosecond resolution.
    Listening time sums durations, including overlapping ones; elapsed time
    spans the earliest inferred start to the latest end, including gaps.

    :param records: Selected, unexpanded included records
    :return: Sessions with UTC start/end, elapsed_ms, listening_ms and records
    """
    columns = ["start", "end", "elapsed_ms", "listening_ms", "records"]
    if records.empty or not {"timestamp", "msPlayed"}.issubset(records.columns):
        return pd.DataFrame(columns=columns)

    ends = pd.to_datetime(
        records["timestamp"], format="mixed", utc=True, errors="coerce"
    )
    durations = pd.to_numeric(records["msPlayed"], errors="coerce")
    durations = durations.where(
        ~records["msPlayed"].map(lambda v: isinstance(v, (bool, np.bool_)))
    )
    valid = ends.notna() & durations.between(0, MAX_PLAY_MS) & np.isfinite(durations)
    valid &= ends >= pd.Timestamp("1970-01-01", tz="UTC")
    valid &= (
        durations
        <= (ends - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds() * 1000
    )
    ends, durations = ends[valid], durations[valid].astype(float)
    if ends.empty:
        return pd.DataFrame(columns=columns)
    intervals = pd.DataFrame(
        {
            "end": ends,
            "duration": durations,
            "start": ends - pd.to_timedelta(durations, unit="ms"),
        }
    ).sort_values(["start", "end"], kind="stable")
    previous_end = intervals["end"].cummax().shift()
    groups = (intervals["start"] - previous_end > pd.Timedelta(minutes=30)).cumsum()
    grouped = intervals.groupby(groups, sort=False).agg(
        start=("start", "min"),
        end=("end", "max"),
        listening_ms=("duration", "sum"),
        records=("end", "size"),
    )
    grouped["elapsed_ms"] = (
        grouped["end"] - grouped["start"]
    ).dt.total_seconds() * 1000
    return grouped.reset_index(drop=True)[columns]
