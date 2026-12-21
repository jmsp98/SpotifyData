from typing import Optional

import pandas as pd
import pycountry
import pytz

from src.pipeline.hourly import allocate_hourly_utc, average_hourly_utc


class TimeAggregator:
    """Compute monthly UTC hourly averages and local-date daily totals."""

    def __init__(self, df: pd.DataFrame) -> None:
        """Initialise with included records.

        :param df: DataFrame with timestamp, msPlayed, and country columns
        """
        self.df = df.copy()
        self._listeningpattern_hourly = None
        self._listeningpattern_daily = None

    def _get_main_timezone_for_country(self, code: Optional[str]) -> Optional[str]:
        """Return the first country timezone, or None when unavailable.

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
        """Compute UTC hourly minutes per recorded day in each month.

        Recorded days contain allocated listening or a zero-duration record.
        This retains the monthly recorded-day averaging convention, but places
        intervals on their actual UTC dates and hours, including across months.

        :return: Self for method chaining
        """
        allocated = allocate_hourly_utc(self.df)
        outputs = []
        zero_dates = pd.to_datetime(
            self.df.loc[self.df["msPlayed"] == 0, "timestamp"], utc=True, format="mixed"
        ).dt.date
        dates = pd.Series(
            pd.concat([allocated["date"], zero_dates], ignore_index=True).unique()
        )
        if not dates.empty:
            allocated["month"] = pd.to_datetime(allocated["date"]).dt.strftime("%Y-%m")
            months = pd.to_datetime(dates).dt.strftime("%Y-%m")
            for month in sorted(months.unique()):
                group = allocated.loc[allocated["month"] == month]
                result = average_hourly_utc(
                    group, denominator_days=int((months == month).sum())
                )
                result.insert(0, "month", month)
                outputs.append(result[["month", "time_of_day", "avg_minutes_listened"]])
        self._listeningpattern_hourly = (
            pd.concat(outputs, ignore_index=True)
            if outputs
            else pd.DataFrame(columns=["month", "time_of_day", "avg_minutes_listened"])
        )
        return self

    def compute_listeningpattern_daily(self) -> "TimeAggregator":
        """Compute total hours listened for each local end date.

        :return: Self for method chaining
        """
        df = self._prepare_local_timestamps_for_daily(self.df.copy())
        daily_totals = self._calculate_daily_totals(df)
        self._listeningpattern_daily = self._fill_missing_dates(daily_totals)
        return self

    def _prepare_local_timestamps_for_daily(self, df: pd.DataFrame) -> pd.DataFrame:
        """Prepare timezone-naive local timestamps for daily aggregation.

        :param df: DataFrame with timestamp and country columns
        :return: DataFrame with local_timestamp column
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
        """Calculate total hours listened for each local end date.

        :param df: DataFrame with local_timestamp and msPlayed columns
        :return: DataFrame with date and hours_listened columns
        """
        df["date"] = df["local_timestamp"].dt.date
        df["hours_listened"] = df["msPlayed"] / (1000 * 60 * 60)
        return df.groupby("date")["hours_listened"].sum().reset_index()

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
        return complete_daily.sort_values("date").reset_index(drop=True)

    @property
    def listeningpattern_hourly(self) -> pd.DataFrame | None:
        """Hourly listening pattern output."""
        return self._listeningpattern_hourly

    @property
    def listeningpattern_daily(self) -> pd.DataFrame | None:
        """Daily listening pattern output."""
        return self._listeningpattern_daily
