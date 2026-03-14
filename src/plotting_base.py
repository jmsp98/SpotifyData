"""Base and listening-pattern plotting classes."""

from datetime import datetime
from pathlib import Path
from typing import Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


class GenericPlotter:
    """Base class with common utility methods for all plotters."""

    MONTH_NAMES = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    def _find_target(self, target: Path) -> Optional[Path]:
        """Find target file in workspace by searching current directory and parents.

        :param target: Path to target file
        :return: Path if found, None otherwise
        """
        if target.exists():
            return target
        for d in [Path.cwd()] + list(Path.cwd().parents):
            cand = d / target
            if cand.exists():
                return cand
        matches = list(Path.cwd().glob("**/" + target.name))
        return matches[0] if matches else None

    def _get_month_name(self, month_num: int) -> str:
        """Get abbreviated month name from month number (1-12).

        :param month_num: Month number (1=January, 12=December)
        :return: Abbreviated month name
        """
        return self.MONTH_NAMES[month_num - 1]

    def _filter_years_with_bounds(
        self, df: pd.DataFrame, start_year: Optional[int], end_year: Optional[int]
    ) -> tuple[pd.DataFrame, int, int]:
        """Filter DataFrame to year range, using available data bounds when requested years are out of range.

        :param df: DataFrame with 'year' column
        :param start_year: Requested start year (None = use earliest available)
        :param end_year: Requested end year (None = use latest available)
        :return: Tuple of (filtered DataFrame, actual start year used, actual end year used)
        """
        if len(df) == 0:
            raise ValueError("No data found")

        available_min_year = df["year"].min()
        available_max_year = df["year"].max()

        filter_start_year = (
            max(start_year, available_min_year) if start_year else available_min_year
        )
        filter_end_year = (
            min(end_year, available_max_year) if end_year else available_max_year
        )

        df_filtered = df[
            (df["year"] >= filter_start_year) & (df["year"] <= filter_end_year)
        ]

        return df_filtered, filter_start_year, filter_end_year


class ListeningPatternPlotter(GenericPlotter):
    """Base class for plotting listening pattern comparisons with dual subplots."""

    DEFAULT_DATA_PATH: Optional[Path] = None

    def __init__(
        self,
        period_1: str,
        period_2: str,
        normalise: bool = False,
        data_path: Optional[Path] = None,
    ) -> None:
        self.data_path = data_path or self.DEFAULT_DATA_PATH
        if self.data_path is None:
            raise ValueError(
                "data_path must be provided or DEFAULT_DATA_PATH must be set in subclass"
            )
        self.period_1 = period_1
        self.period_2 = period_2
        self.normalise = normalise
        self.df: Optional[pd.DataFrame] = None
        self.data_1: Optional[pd.DataFrame] = None
        self.data_2: Optional[pd.DataFrame] = None
        self.label_1: Optional[str] = None
        self.label_2: Optional[str] = None
        self.delta: Optional[np.ndarray] = None
        self.comparison_type: Optional[str] = None

    def _parse_period(self, period: str) -> str:
        if isinstance(period, int) or (
            isinstance(period, str) and period.isdigit() and len(period) == 4
        ):
            return "year"
        if isinstance(period, str) and len(period) == 7 and period[4] == "-":
            y, m = period.split("-")
            if y.isdigit() and m.isdigit() and 1 <= int(m) <= 12:
                return "month"
        raise ValueError("Expected YYYY or YYYY-MM")

    def _determine_comparison_type(self) -> None:
        mode1 = self._parse_period(self.period_1)
        mode2 = self._parse_period(self.period_2)
        if mode1 != mode2:
            raise ValueError("Both dates must be the same type (years or months)")
        self.comparison_type = mode1

    def _load_data(self) -> None:
        raise NotImplementedError

    def _get_grouping_key(self) -> str:
        raise NotImplementedError

    def _get_complete_range(self) -> range:
        raise NotImplementedError

    def _select_period_data(self) -> None:
        grouping_key = self._get_grouping_key()
        value_col = self._get_value_column()

        if self.comparison_type == "month":
            data_1 = self.df[self.df["month"] == self.period_1].copy()
            data_2 = self.df[self.df["month"] == self.period_2].copy()
        else:
            data_1 = self.df[self.df["year"] == self.period_1].copy()
            data_2 = self.df[self.df["year"] == self.period_2].copy()

        data_1 = data_1.groupby(grouping_key)[value_col].mean().reset_index()
        data_2 = data_2.groupby(grouping_key)[value_col].mean().reset_index()

        complete_range = pd.DataFrame({grouping_key: self._get_complete_range()})
        self.data_1 = complete_range.merge(data_1, on=grouping_key, how="left").fillna(
            0
        )
        self.data_2 = complete_range.merge(data_2, on=grouping_key, how="left").fillna(
            0
        )

    def _get_labels(self) -> None:
        if self.comparison_type == "month":
            self.label_1 = datetime.strptime(self.period_1, "%Y-%m").strftime("%B %Y")
            self.label_2 = datetime.strptime(self.period_2, "%Y-%m").strftime("%B %Y")
        else:
            self.label_1 = self.period_1
            self.label_2 = self.period_2

    def _prepare_data(self) -> None:
        if self.normalise:
            total_1 = self.data_1[self._get_value_column()].sum()
            total_2 = self.data_2[self._get_value_column()].sum()
            if total_1 > 0:
                self.data_1[self._get_value_column()] = (
                    self.data_1[self._get_value_column()] / total_1
                )
            if total_2 > 0:
                self.data_2[self._get_value_column()] = (
                    self.data_2[self._get_value_column()] / total_2
                )

        self.delta = (
            self.data_2[self._get_value_column()].values
            - self.data_1[self._get_value_column()].values
        )

    def _get_value_column(self) -> str:
        raise NotImplementedError

    def _get_x_positions(self) -> np.ndarray:
        raise NotImplementedError

    def _get_x_labels(self) -> list[str]:
        raise NotImplementedError

    def _get_title(self) -> str:
        raise NotImplementedError

    def _get_ylabel(self) -> str:
        return (
            "Normalised Density" if self.normalise else self._get_ylabel_unnormalised()
        )

    def _get_ylabel_unnormalised(self) -> str:
        raise NotImplementedError

    def plot(self, figsize: tuple[int, int] = (16, 10)) -> None:
        self._determine_comparison_type()
        self._load_data()
        self._select_period_data()
        self._get_labels()
        self._prepare_data()

        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=figsize, gridspec_kw={"height_ratios": [3, 1]}
        )

        self._plot_main(ax1)
        self._plot_delta(ax2)

        plt.tight_layout()
        plt.show()

    def _plot_main(self, ax: plt.Axes) -> None:
        bar_width = 0.35
        x = self._get_x_positions()
        value_col = self._get_value_column()

        ax.bar(
            x - bar_width / 2,
            self.data_1[value_col],
            bar_width,
            label=self.label_1,
            alpha=0.8,
            color="#1f77b4",
        )
        ax.bar(
            x + bar_width / 2,
            self.data_2[value_col],
            bar_width,
            label=self.label_2,
            alpha=0.8,
            color="#ff7f0e",
        )

        ax.set_ylabel(self._get_ylabel(), fontsize=14, fontweight="bold")
        ax.set_title(self._get_title(), fontsize=16, fontweight="bold", pad=20)

        ax.set_xticks(x)
        ax.set_xticklabels(self._get_x_labels(), rotation=0, ha="center")
        ax.grid(True, alpha=0.3, linestyle="--", axis="y")
        ax.legend(fontsize=12, loc="upper right", framealpha=0.9)

    def _plot_delta(self, ax: plt.Axes) -> None:
        bar_width = 0.35
        x = self._get_x_positions()

        colors = ["#d62728" if d < 0 else "#2ca02c" for d in self.delta]
        ax.bar(x, self.delta, bar_width * 2, alpha=0.8, color=colors)

        ax.set_ylabel(
            f"Δ ({self.label_2}\n - {self.label_1})", fontsize=12, fontweight="bold"
        )
        ax.axhline(y=0, color="black", linestyle="-", linewidth=0.8)

        ax.set_xticks(x)
        ax.set_xticklabels(self._get_x_labels(), rotation=0, ha="center")
        ylim = np.max(np.abs(self.delta)) * 1.1 if len(self.delta) > 0 else 1
        ax.set_ylim(-ylim, ylim)
        ax.grid(True, alpha=0.3, linestyle="--", axis="y")


class DailyPatternPlotter(ListeningPatternPlotter):
    """Plot daily listening patterns across 24 hours."""

    DEFAULT_DATA_PATH: Path = Path("data/processed/listeningpattern_hourly.csv")

    def _load_data(self) -> None:
        df = pd.read_csv(self._find_target(self.data_path))
        df["year"] = df["month"].str[:4]
        df["hour"] = df["time_of_day"].str[:2].astype(int)
        self.df = df

    def _get_grouping_key(self) -> str:
        return "hour"

    def _get_complete_range(self) -> range:
        return range(24)

    def _get_value_column(self) -> str:
        return "avg_minutes_listened"

    def _get_x_positions(self) -> np.ndarray:
        return np.arange(24)

    def _get_x_labels(self) -> list[str]:
        return [f"{h:02d}:00" for h in range(24)]

    def _get_title(self) -> str:
        return f"Daily Listening Pattern: {self.label_1} vs {self.label_2}"

    def _get_ylabel_unnormalised(self) -> str:
        return "Average Minutes Listened Each Hour"


class WeeklyPatternPlotter(ListeningPatternPlotter):
    """Plot weekly listening patterns across 7 days."""

    DEFAULT_DATA_PATH: Path = Path("data/processed/listeningpattern_daily.csv")

    def _load_data(self) -> None:
        df = pd.read_csv(self._find_target(self.data_path))
        df["date"] = pd.to_datetime(df["date"])
        df["year"] = df["date"].dt.year.astype(str)
        df["month"] = df["date"].dt.strftime("%Y-%m")
        df["day_of_week"] = df["date"].dt.dayofweek
        self.df = df

    def _get_grouping_key(self) -> str:
        return "day_of_week"

    def _get_complete_range(self) -> range:
        return range(7)

    def _get_value_column(self) -> str:
        return "hours_listened"

    def _get_x_positions(self) -> np.ndarray:
        return np.arange(7)

    def _get_x_labels(self) -> list[str]:
        return [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]

    def _get_title(self) -> str:
        return f"Weekly Listening Pattern: {self.label_1} vs {self.label_2}"

    def _get_ylabel_unnormalised(self) -> str:
        return "Average Hours Listened Each Day"
