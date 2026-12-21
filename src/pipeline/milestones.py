"""Cumulative thresholds reached in dated, included imported history."""

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS


def calculate_milestones(records: pd.DataFrame) -> pd.DataFrame:
    """Find powers-of-ten play and listening-hour crossings by UTC end time.

    Records at the same timestamp are accumulated together, without assigning an
    arbitrary order to them. Unknown durations and undated records cannot be
    placed in the cumulative sequence.

    :param records: Unexpanded included music records
    :return: Crossing timestamp, measure (plays or hours), and threshold
    """
    columns = ["timestamp", "measure", "threshold"]
    if records.empty or not {"timestamp", "msPlayed"}.issubset(records.columns):
        return pd.DataFrame(columns=columns)
    ends = pd.to_datetime(
        records["timestamp"], format="mixed", utc=True, errors="coerce"
    )
    durations = pd.to_numeric(records["msPlayed"], errors="coerce")
    durations = durations.where(
        ~records["msPlayed"].map(lambda value: isinstance(value, (bool, np.bool_)))
    )
    eligible = ends.notna() & durations.between(0, MAX_PLAY_MS) & np.isfinite(durations)
    frame = pd.DataFrame({"timestamp": ends[eligible], "duration": durations[eligible]})
    if frame.empty:
        return pd.DataFrame(columns=columns)
    frame["plays"] = (frame["duration"] >= MIN_PLAY_MS).astype(int)
    grouped = (
        frame.groupby("timestamp", sort=True)[["duration", "plays"]].sum().cumsum()
    )
    crossings = []
    for measure, column, unit in (
        ("plays", "plays", 1),
        ("hours", "duration", 3600000),
    ):
        cumulative = grouped[column].to_numpy()
        threshold = 1
        while threshold * unit <= cumulative[-1]:
            index = cumulative.searchsorted(threshold * unit, side="left")
            crossings.append((grouped.index[index], measure, threshold))
            threshold *= 10
    result = pd.DataFrame(crossings, columns=columns)
    if not result.empty:
        result = result.sort_values(
            ["timestamp", "measure"], ascending=[True, False], kind="stable"
        ).reset_index(drop=True)
    return result
