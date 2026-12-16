from typing import Optional

import numpy as np
import pandas as pd
import pycountry
import pytz


class TimeAggregator:
    """Compute average daily listening time by hour for each month using local time.

    Calculates how many minutes per day on average are spent listening during each
    hour of the day, broken down by month.

    Attributes after calling compute methods:
      - _listeningpattern_hourly: DataFrame with hourly listening patterns
      - _listeningpattern_daily: DataFrame with daily listening totals
    """

    def __init__(self, df: pd.DataFrame) -> None:
        """Initialise time aggregator with listening data.

        :param df: DataFrame with timestamp, msPlayed, and country columns
        """
        self.df = df.copy()

        # Single output aggregation
        self._listeningpattern_hourly = None
        self._listeningpattern_daily = None

    def _get_main_timezone_for_country(self, code: Optional[str]) -> Optional[str]:
        """Return representative timezone for given ISO Alpha-2 country code.

        - Handles Spotify special cases: "ZZ", "Unknown", None → None
        - Falls back to None if country is not found or has no timezones.
        - For multi-timezone countries, returns the first timezone from pytz.

        :param code: ISO Alpha-2 country code or None
        :return: Timezone string or None
        """
        if code in ("ZZ", "Unknown", None):
            return None

        try:
            country = pycountry.countries.get(alpha_2=code)
            if not country:
                return None
        except Exception:
            return None

        tz_list = pytz.country_timezones.get(code.lower(), [])
        return tz_list[0] if tz_list else None

    def compute_listeningpattern_hourly(self) -> "TimeAggregator":
        """Compute average daily listening minutes per hour for each month.

        For each play:
        1. Optionally convert to local time based on country timezone (if adjust_timezone=1)
        2. Calculate minutes listened during each hour
        3. Aggregate by (month, date, hour) to get daily totals
        4. Average across all days in each month

        :return: Self for method chaining
        """
        df = self.df.copy()

        df = self._prepare_local_timestamps(df)
        listening_records = self._build_hourly_listening_records(df)
        listening_df = pd.DataFrame(listening_records)

        complete_grid = self._create_hourly_complete_grid(df)
        distribution = self._aggregate_and_average_hourly(listening_df, complete_grid)

        self._listeningpattern_hourly = distribution
        return self

    def _prepare_local_timestamps(self, df: pd.DataFrame) -> pd.DataFrame:
        """Prepare timestamps with optional timezone conversion.

        :param df: DataFrame with timestamp and country columns
        :return: DataFrame with local_timestamp column
        """
        ts_utc = df["timestamp"].dt.tz_localize("UTC")

        df["country_tz"] = df["country"].map(self._get_main_timezone_for_country)
        local_times = self._convert_to_local_times(ts_utc, df["country_tz"])
        df["local_timestamp"] = pd.Series(local_times, index=df.index)

        return df

    def _convert_to_local_times(self, ts_utc: pd.Series, country_tz: pd.Series) -> list:
        """Convert UTC timestamps to local times based on country timezones.

        :param ts_utc: Series of UTC timestamps
        :param country_tz: Series of timezone strings
        :return: List of localised timestamps
        """
        local_times = []
        for ts, tz in zip(ts_utc, country_tz):
            try:
                if pd.isna(tz):
                    local_dt = ts
                else:
                    local_dt = ts.tz_convert(tz)
            except Exception:
                local_dt = ts
            local_times.append(local_dt)
        return local_times

    def _build_hourly_listening_records(self, df: pd.DataFrame) -> list[dict]:
        """Build records of minutes listened per hour (vectorized).

        Most plays fit within a single hour. This method handles the common
        single-hour case with pure vectorized pandas operations and only falls
        back to a per-row loop for the small minority of plays that cross hour
        boundaries.

        :param df: DataFrame with local_timestamp and msPlayed columns
        :return: List of listening record dictionaries
        """
        # Ensure local_timestamp is proper datetime (may be object dtype
        # when adjust_timezone produces mixed-tz timestamps).
        ts = pd.to_datetime(df["local_timestamp"], utc=True)
        duration_min = df["msPlayed"].values / 60_000.0
        minute_vals = ts.dt.minute.values
        second_vals = ts.dt.second.values
        minutes_into_hour = minute_vals + second_vals / 60.0
        minutes_left_in_hour = 60.0 - minutes_into_hour

        # Single-hour plays: duration fits within the starting hour
        single_mask = duration_min <= minutes_left_in_hour

        # ── Fast path: vectorized single-hour records ──
        single_ts = ts[single_mask]
        records_df = pd.DataFrame(
            {
                "month": (
                    single_ts.dt.year.astype(str).str.zfill(4)
                    + "-"
                    + single_ts.dt.month.astype(str).str.zfill(2)
                ),
                "date": single_ts.dt.date,
                "hour": single_ts.dt.hour,
                "minutes_listened": duration_min[single_mask],
            }
        )
        listening_records = records_df.to_dict("records")

        # ── Slow path: plays spanning multiple hours ──
        multi_idx = np.where(~single_mask)[0]
        for i in multi_idx:
            start_time = df.iloc[i]["local_timestamp"]
            dur_min = duration_min[i]
            records = self._split_play_across_hours(start_time, dur_min)
            listening_records.extend(records)

        return listening_records

    def _split_play_across_hours(
        self, start_time, duration_minutes: float
    ) -> list[dict]:
        """Split single play across hour boundaries.

        :param start_time: Start timestamp of play
        :param duration_minutes: Duration in minutes
        :return: List of records for each hour segment
        """
        records = []
        month_str = f"{start_time.year:04d}-{start_time.month:02d}"
        date = start_time.date()

        remaining_minutes = duration_minutes
        current_hour = start_time.hour
        minutes_into_hour = (
            start_time.minute
            + start_time.second / 60
            + start_time.microsecond / 60000000
        )

        first_minutes = min(remaining_minutes, 60 - minutes_into_hour)
        if first_minutes:
            records.append(
                {
                    "month": month_str,
                    "date": date,
                    "hour": current_hour,
                    "minutes_listened": first_minutes,
                }
            )
        remaining_minutes -= first_minutes
        # Fold complete days into 24 bins instead of allocating one row per hour.
        full_days, remaining_minutes = divmod(remaining_minutes, 1440)
        for offset in range(1, 25):
            extra = min(max(remaining_minutes - (offset - 1) * 60, 0), 60)
            minutes = full_days * 60 + extra
            if minutes:
                records.append(
                    {
                        "month": month_str,
                        "date": date,
                        "hour": (current_hour + offset) % 24,
                        "minutes_listened": minutes,
                    }
                )

        return records

    def _create_hourly_complete_grid(self, df: pd.DataFrame) -> pd.DataFrame:
        """Create complete grid of all months and hours.

        :param df: DataFrame with local_timestamp column
        :return: DataFrame with month, hour, time_of_day columns
        """
        all_months = sorted(
            df["local_timestamp"]
            .apply(lambda ts: f"{ts.year:04d}-{ts.month:02d}")
            .unique()
        )

        complete_grid = []
        for month in all_months:
            for hour in range(24):
                complete_grid.append(
                    {"month": month, "hour": hour, "time_of_day": f"{hour:02d}:00"}
                )

        complete_df = pd.DataFrame(complete_grid)
        return complete_df

    def _aggregate_and_average_hourly(
        self, listening_df: pd.DataFrame, complete_grid: pd.DataFrame
    ) -> pd.DataFrame:
        """Aggregate listening records and calculate averages.

        :param listening_df: DataFrame with listening records
        :param complete_grid: DataFrame with complete month/hour grid
        :return: DataFrame with averaged listening patterns
        """
        daily_totals = self._sum_daily_totals(listening_df)
        days_per_month = self._count_days_per_month(daily_totals)
        distribution = self._average_by_month_and_hour(daily_totals, days_per_month)
        complete_distribution = self._merge_with_complete_grid(
            distribution, complete_grid
        )
        final_distribution = self._format_hourly_output(complete_distribution)

        return final_distribution

    def _sum_daily_totals(self, listening_df: pd.DataFrame) -> pd.DataFrame:
        """Sum listening minutes by month, date, and hour.

        :param listening_df: DataFrame with listening records
        :return: DataFrame with daily totals
        """
        daily_totals = (
            listening_df.groupby(["month", "date", "hour"])["minutes_listened"]
            .sum()
            .reset_index()
        )
        return daily_totals

    def _count_days_per_month(self, daily_totals: pd.DataFrame) -> dict[str, int]:
        """Count number of unique days in each month.

        :param daily_totals: DataFrame with month and date columns
        :return: Dictionary mapping month to day count
        """
        days_per_month = daily_totals.groupby("month")["date"].nunique().to_dict()
        return days_per_month

    def _average_by_month_and_hour(
        self, daily_totals: pd.DataFrame, days_per_month: dict[str, int]
    ) -> pd.DataFrame:
        """Calculate average minutes per day for each month and hour.

        :param daily_totals: DataFrame with daily totals
        :param days_per_month: Dictionary of day counts per month
        :return: DataFrame with averaged values
        """
        distribution = (
            daily_totals.groupby(["month", "hour"])["minutes_listened"]
            .sum()
            .reset_index()
        )

        distribution["avg_minutes_listened"] = distribution.apply(
            lambda row: row["minutes_listened"] / days_per_month[row["month"]], axis=1
        )

        return distribution

    def _merge_with_complete_grid(
        self, distribution: pd.DataFrame, complete_grid: pd.DataFrame
    ) -> pd.DataFrame:
        """Merge distribution with complete grid and fill missing values.

        :param distribution: DataFrame with calculated averages
        :param complete_grid: DataFrame with all months and hours
        :return: Complete DataFrame with zeros for missing values
        """
        complete_distribution = complete_grid.merge(
            distribution[["month", "hour", "avg_minutes_listened"]],
            on=["month", "hour"],
            how="left",
        )

        complete_distribution["avg_minutes_listened"] = complete_distribution[
            "avg_minutes_listened"
        ].fillna(0)

        return complete_distribution

    def _format_hourly_output(
        self, complete_distribution: pd.DataFrame
    ) -> pd.DataFrame:
        """Format and sort final hourly output.

        :param complete_distribution: Complete distribution DataFrame
        :return: Formatted and sorted DataFrame
        """
        final_distribution = complete_distribution[
            ["month", "time_of_day", "avg_minutes_listened"]
        ]
        sorted_distribution = final_distribution.sort_values(
            ["month", "time_of_day"]
        ).reset_index(drop=True)
        return sorted_distribution

    def compute_listeningpattern_daily(self) -> "TimeAggregator":
        """Compute total hours listened for each day.

        For each play:
        1. Optionally convert to local time based on country timezone (if adjust_timezone=1)
        2. Calculate total time listened on each date
        3. Fill in missing dates with 0

        :return: Self for method chaining
        """
        df = self.df.copy()

        df = self._prepare_local_timestamps_for_daily(df)
        daily_totals = self._calculate_daily_totals(df)
        complete_daily = self._fill_missing_dates(daily_totals)

        self._listeningpattern_daily = complete_daily
        return self

    def _prepare_local_timestamps_for_daily(self, df: pd.DataFrame) -> pd.DataFrame:
        """Prepare timestamps for daily aggregation with timezone conversion.

        :param df: DataFrame with timestamp and country columns
        :return: DataFrame with local_timestamp column (timezone-naive)
        """
        ts_utc = df["timestamp"].dt.tz_localize("UTC")

        df["country_tz"] = df["country"].map(self._get_main_timezone_for_country)
        local_times = self._convert_to_naive_local_times(ts_utc, df["country_tz"])
        df["local_timestamp"] = pd.DatetimeIndex(local_times)

        return df

    def _convert_to_naive_local_times(
        self, ts_utc: pd.Series, country_tz: pd.Series
    ) -> list:
        """Convert UTC timestamps to timezone-naive local times.

        :param ts_utc: Series of UTC timestamps
        :param country_tz: Series of timezone strings
        :return: List of timezone-naive local timestamps
        """
        local_times = []
        for ts, tz in zip(ts_utc, country_tz):
            try:
                if pd.isna(tz):
                    local_dt = ts.tz_localize(None)
                else:
                    local_dt = ts.tz_convert(tz).tz_localize(None)
            except Exception:
                local_dt = ts.tz_localize(None) if hasattr(ts, "tz_localize") else ts
            local_times.append(local_dt)
        return local_times

    def _calculate_daily_totals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate total hours listened for each date.

        :param df: DataFrame with local_timestamp and msPlayed columns
        :return: DataFrame with date and hours_listened columns
        """
        df["date"] = df["local_timestamp"].dt.date
        df["hours_listened"] = df["msPlayed"] / (1000 * 60 * 60)

        daily_totals = df.groupby("date")["hours_listened"].sum().reset_index()

        return daily_totals

    def _fill_missing_dates(self, daily_totals: pd.DataFrame) -> pd.DataFrame:
        """Fill in missing dates with zero hours listened.

        :param daily_totals: DataFrame with date and hours_listened columns
        :return: Complete DataFrame with all dates filled
        """
        min_date = daily_totals["date"].min()
        max_date = daily_totals["date"].max()

        all_dates = pd.date_range(start=min_date, end=max_date, freq="D").date
        complete_dates = pd.DataFrame({"date": all_dates})

        complete_daily = complete_dates.merge(daily_totals, on="date", how="left")

        complete_daily["hours_listened"] = complete_daily["hours_listened"].fillna(0)
        complete_daily = complete_daily.sort_values("date").reset_index(drop=True)

        return complete_daily

    @property
    def listeningpattern_hourly(self) -> pd.DataFrame | None:
        """Hourly listening pattern output."""
        return self._listeningpattern_hourly

    @property
    def listeningpattern_daily(self) -> pd.DataFrame | None:
        """Daily listening pattern output."""
        return self._listeningpattern_daily
