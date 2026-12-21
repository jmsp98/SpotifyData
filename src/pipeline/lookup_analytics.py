"""Pre-compute lookup profiles from consistently selected pipeline results."""

import pandas as pd


def calculate_lookup_data(data: dict[str, pd.DataFrame]) -> dict:
    """Calculate artist and song lookup tables.

    Input frames must cover the same selected period. Artist counts use expanded
    valid plays, falling back to valid plays if absent or None; song counts use
    unexpanded valid plays. Listening time includes skips from the corresponding
    expanded or unexpanded records. First observations use dated included records,
    including skips, not unknown-duration or overlong records. Only items with
    plays appear in the results.

    :param data: Pipeline frames valid_plays, expanded_valid_plays, records and
        expanded_records, with their original columns and UTC-naive timestamps
    :return: Monthly, yearly, summary and hour/day tables
    """
    expanded = data.get("expanded_valid_plays")
    if expanded is None:
        expanded = data["valid_plays"]
    artist_df = expanded.copy()
    song_df = data["valid_plays"].copy()
    for frame in (artist_df, song_df):
        timestamps = pd.to_datetime(frame["timestamp"])
        frame["_month_period"] = timestamps.dt.to_period("M")
        frame["_hour"] = timestamps.dt.hour
        frame["_day_num"] = timestamps.dt.day_of_week

    result = {}
    for prefix, frame, source, keys in (
        ("artist", artist_df, data["expanded_records"], ["artistName"]),
        ("song", song_df, data["records"], ["artistName", "trackName"]),
    ):
        monthly = (
            frame.groupby(keys + ["_month_period"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
            .rename(columns={"_month_period": "month"})
        )
        monthly["month_str"] = monthly["month"].astype(str)
        yearly = (
            frame.groupby(keys + ["year"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
        )
        summary_fields = {
            "total_plays": ("msPlayed", "size"),
            "total_ms": ("msPlayed", "sum"),
            "first_listen": ("timestamp", "min"),
            "last_listen": ("timestamp", "max"),
        }
        if prefix == "artist":
            summary_fields["unique_songs"] = ("trackName", "nunique")
        summary = frame.groupby(keys).agg(**summary_fields).reset_index()
        if prefix == "artist":
            summary = summary[
                [
                    "artistName",
                    "total_plays",
                    "total_ms",
                    "unique_songs",
                    "first_listen",
                    "last_listen",
                ]
            ]
        observations = source.copy()
        observations["timestamp"] = pd.to_datetime(
            observations["timestamp"], utc=True, format="mixed", errors="coerce"
        ).dt.tz_localize(None)
        first_observations = (
            observations.groupby(keys)["timestamp"].min().rename("first_observation")
        )
        summary = summary.merge(first_observations, on=keys, how="left")
        time_source = source.copy()
        time_source["month"] = pd.to_datetime(time_source["timestamp"]).dt.to_period(
            "M"
        )
        for table, group_keys in (
            (monthly, keys + ["month"]),
            (yearly, keys + ["year"]),
            (summary, keys),
        ):
            totals = time_source.groupby(group_keys)["msPlayed"].sum()
            table["total_ms"] = (
                pd.MultiIndex.from_frame(table[group_keys]).map(totals)
                if len(group_keys) > 1
                else table[group_keys[0]].map(totals)
            )
        hour_day = (
            frame.groupby(keys + ["_hour", "_day_num"])
            .size()
            .reset_index(name="plays")
            .rename(columns={"_hour": "hour", "_day_num": "day_num"})
        )
        result.update(
            {
                f"{prefix}_monthly": monthly,
                f"{prefix}_yearly": yearly,
                f"{prefix}_summary": summary,
                f"{prefix}_hour_day": hour_day,
            }
        )

    result["artist_song_year"] = (
        artist_df.groupby(["artistName", "trackName", "year"])
        .size()
        .reset_index(name="plays")
    )
    return result
