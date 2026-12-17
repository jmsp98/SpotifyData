"""Listening calculations shared by dashboard views.

Inputs are already selected pipeline results; callers own date selection. Daily
patterns use the pipeline's local dates, whereas record timestamps are UTC-naive.
"""

import pandas as pd


def calculate_listening_streak(daily: pd.DataFrame) -> int:
    """Find the longest consecutive run of days with positive listening time.

    :param daily: Selected daily pattern with date and hours_listened columns
    :return: Longest streak in days, or zero when no days are active
    """
    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"])
    active_days = (
        df[df["hours_listened"] > 0]["date"].sort_values().reset_index(drop=True)
    )
    if active_days.empty:
        return 0
    diffs = active_days.diff().dt.days
    streak = max_streak = 1
    for difference in diffs.iloc[1:]:
        if difference == 1:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 1
    return max_streak


def calculate_monthly_listening(records: pd.DataFrame) -> pd.Series:
    """Sum listening time by calendar month, including skips.

    :param records: Selected records with timestamp and msPlayed columns
    :return: Days listened, indexed by month number 1 through 12
    """
    months = pd.to_datetime(records["timestamp"]).dt.month
    return (
        records.groupby(months)["msPlayed"].sum().reindex(range(1, 13), fill_value=0)
        / 3600000
        / 24
    )


def calculate_monthly_average(records: pd.DataFrame) -> pd.Series:
    """Calculate the existing complete-block monthly comparison in days.

    Walk backwards from the last completed month in 12-month blocks, stopping
    at the first block with a missing month. If none qualify, average each
    observed calendar month, including the latest incomplete month.

    :param records: Full comparison records with timestamp and msPlayed columns
    :return: Average days listened, indexed by month number 1 through 12
    """
    if records.empty:
        return pd.Series(0.0, index=range(1, 13))
    timestamps = pd.to_datetime(records["timestamp"])
    min_date = timestamps.min()
    last_month_end = timestamps.max().replace(day=1) - pd.Timedelta(days=1)
    df = records.copy()
    df["ym"] = timestamps.dt.to_period("M")
    monthly_totals = df.groupby("ym")["msPlayed"].sum().reset_index()
    monthly_totals["month_num"] = monthly_totals["ym"].dt.month
    monthly_totals["days"] = monthly_totals["msPlayed"] / 3600000 / 24
    period_count = 0
    month_sums = pd.Series(0.0, index=range(1, 13))
    current_end = pd.Period(f"{last_month_end.year}-{last_month_end.month:02d}", "M")
    while True:
        current_start = current_end - 11
        if current_start.start_time < min_date.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        ):
            break
        period_data = monthly_totals[
            monthly_totals["ym"].isin(
                pd.period_range(current_start, current_end, freq="M")
            )
        ]
        if len(period_data) < 12:
            break
        for _, row in period_data.iterrows():
            month_sums[row["month_num"]] += row["days"]
        period_count += 1
        current_end = current_start - 1
    if period_count == 0:
        return (
            monthly_totals.groupby("month_num")["days"]
            .mean()
            .reindex(range(1, 13), fill_value=0)
        )
    return month_sums / period_count


def find_legacy_discoveries(expanded_plays: pd.DataFrame, year: int) -> list[str]:
    """Return the existing year-view discovery ranking, not first appearances.

    This legacy view requires more than five plays in a year and applies its
    historical cumulative threshold. It is not the glossary's discovery date.

    :param expanded_plays: Full expanded valid plays with artistName and year
    :param year: Year to select after calculating against the full history
    :return: Artist names ranked by all-time expanded play count
    """
    plays_per_year = (
        expanded_plays.groupby(["artistName", "year"]).size().reset_index(name="plays")
    )
    plays_per_year = plays_per_year.sort_values(["artistName", "year"])
    above5 = plays_per_year[plays_per_year["plays"] > 5]
    if above5.empty:
        return []
    first_above5 = above5.groupby("artistName")["year"].first()
    ppy = plays_per_year[plays_per_year["artistName"].isin(first_above5.index)].copy()
    totals = ppy.groupby("artistName")["plays"].sum()
    ppy["cumsum"] = ppy.groupby("artistName")["plays"].cumsum()
    ppy["prev_cumsum"] = ppy["cumsum"] - ppy["plays"]
    ppy["total"] = ppy["artistName"].map(totals)
    below_threshold = ppy[ppy["prev_cumsum"] < ppy["total"] * 0.05]
    first_95pct = below_threshold.groupby("artistName")["year"].last()
    discovery = pd.DataFrame({"first_above5": first_above5, "first_95pct": first_95pct})
    discovery["discovery_year"] = discovery.max(axis=1).astype(int)
    names = set(discovery[discovery["discovery_year"] == year].index)
    return (
        expanded_plays[expanded_plays["artistName"].isin(names)]
        .groupby("artistName")
        .size()
        .sort_values(ascending=False)
        .index.tolist()
    )
