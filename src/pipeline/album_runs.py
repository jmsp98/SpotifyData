"""Detect observed same-album runs without changing session calculations."""

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS


def calculate_album_runs(records: pd.DataFrame) -> pd.DataFrame:
    """Find consecutive qualifying plays of the same album in a selected period.

    Qualifying plays of at least 30 seconds are ordered by UTC end time, with
    input order breaking ties; shorter records are ignored when determining
    adjacency. Invalid or overlong records are excluded upstream and cannot
    establish order; this function also excludes invalid or overlong inputs. A
    play joins the preceding same-album play when the gap from that play's end to
    its own estimated start (end minus duration) is at most 30 minutes. Missing
    album identity breaks a sequence; blank or missing track names do not count
    as distinct. Results are rebuilt at period boundaries and do not infer
    anything about records outside the selection.

    :param records: Unexpanded included records from all albums in the period
    :return: Runs with album identity, UTC end bounds and observed track names
    """
    columns = ["albumName", "artistName", "first_end", "last_end", "tracks"]
    required = {"timestamp", "msPlayed", "albumName", "artistName", "trackName"}
    if records.empty or not required.issubset(records.columns):
        return pd.DataFrame(columns=columns)

    frame = records.reset_index(drop=True).copy()
    ends = pd.to_datetime(frame["timestamp"], format="mixed", utc=True, errors="coerce")
    durations = pd.to_numeric(frame["msPlayed"], errors="coerce")
    durations = durations.where(
        ~frame["msPlayed"].map(lambda value: isinstance(value, (bool, np.bool_)))
    )
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    valid = ends.notna() & durations.between(MIN_PLAY_MS, MAX_PLAY_MS)
    valid &= np.isfinite(durations) & (ends >= epoch)
    valid &= durations <= (ends - epoch).dt.total_seconds() * 1000
    frame = frame.loc[valid, ["albumName", "artistName", "trackName"]].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)
    frame["end"] = ends[valid]
    frame["start"] = ends[valid] - pd.to_timedelta(durations[valid], unit="ms")
    frame = frame.sort_values("end", kind="stable")

    identity_valid = frame["albumName"].map(
        lambda value: isinstance(value, str) and bool(value.strip())
    ) & frame["artistName"].map(
        lambda value: isinstance(value, str) and bool(value.strip())
    )
    same = (
        identity_valid
        & identity_valid.shift(fill_value=False)
        & frame["albumName"].eq(frame["albumName"].shift())
        & frame["artistName"].eq(frame["artistName"].shift())
        & ((frame["start"] - frame["end"].shift()) <= pd.Timedelta(minutes=30))
    )
    groups = (~same).cumsum()
    # Short sequences cannot meet the three-distinct-track threshold.
    candidates = frame.loc[groups.map(groups.value_counts()) >= 3]
    runs = []
    for _, group in candidates.groupby(groups, sort=False):
        first = group.iloc[0]
        if not (
            isinstance(first["albumName"], str)
            and first["albumName"].strip()
            and isinstance(first["artistName"], str)
            and first["artistName"].strip()
        ):
            continue
        tracks = list(
            dict.fromkeys(
                name
                for name in group["trackName"]
                if isinstance(name, str) and name.strip()
            )
        )
        if len(tracks) >= 3:
            runs.append(
                {
                    "albumName": first["albumName"],
                    "artistName": first["artistName"],
                    "first_end": first["end"],
                    "last_end": group.iloc[-1]["end"],
                    "tracks": tracks,
                }
            )
    return pd.DataFrame(runs, columns=columns)
