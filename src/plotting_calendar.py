"""Calendar heatmap plotting class."""

from pathlib import Path
from typing import Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting_base import GenericPlotter


class CalendarPlotter(GenericPlotter):
    """Plot daily listening hours/plays as a calendar heatmap with months as rows and days (1-31) as columns."""

    DEFAULT_TOTAL_DATA_PATH: Path = Path("data/processed/listeningpattern_daily.csv")
    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_day.csv")
    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_song_day.csv")

    def __init__(
        self,
        metric: str = "total",
        name: Optional[str] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        data_path: Optional[Path] = None,
    ) -> None:
        if metric not in ["total", "artist", "song"]:
            raise ValueError("metric must be 'total', 'artist', or 'song'")
        if metric in ["artist", "song"] and not name:
            raise ValueError(f"name is required when metric='{metric}'")

        self.metric: str = metric
        self.name: Optional[str] = name
        self.start_year: Optional[int] = start_year
        self.end_year: Optional[int] = end_year

        if data_path is None:
            if metric == "total":
                self.data_path: Path = self.DEFAULT_TOTAL_DATA_PATH
            elif metric == "artist":
                self.data_path: Path = self.DEFAULT_ARTIST_DATA_PATH
            else:
                self.data_path: Path = self.DEFAULT_SONG_DATA_PATH
        else:
            self.data_path: Path = data_path

        self.df: Optional[pd.DataFrame] = None
        self.calendar_pivot: Optional[pd.DataFrame] = None
        self.filter_start_year: Optional[int] = None
        self.filter_end_year: Optional[int] = None
        self.display_name: Optional[str] = None

    def _load_data(self) -> None:
        self.df = pd.read_csv(self._find_target(self.data_path))
        self.df["date"] = pd.to_datetime(self.df["date"])

        self.df["year_month"] = self.df["date"].dt.to_period("M").astype(str)
        self.df["day_of_month"] = self.df["date"].dt.day
        self.df["year"] = self.df["date"].dt.year

    def _filter_years(self) -> None:
        self.df, self.filter_start_year, self.filter_end_year = (
            self._filter_years_with_bounds(self.df, self.start_year, self.end_year)
        )

        if self.metric == "artist":
            self.df = self.df[
                self.df["artistName"].str.lower() == self.name.lower()
            ].copy()
            if len(self.df) > 0:
                self.display_name = self.df["artistName"].iloc[0]
        elif self.metric == "song":
            self.df["song_identifier"] = (
                self.df["trackName"] + " - " + self.df["artistName"]
            )
            self.df = self.df[
                self.df["song_identifier"].str.lower() == self.name.lower()
            ].copy()
            if len(self.df) > 0:
                self.display_name = self.df["song_identifier"].iloc[0]

        if len(self.df) == 0:
            year_range = (
                f"{self.filter_start_year}-{self.filter_end_year}"
                if self.filter_start_year != self.filter_end_year
                else str(self.filter_start_year)
            )
            if self.metric == "artist":
                raise ValueError(
                    f"No data found for artist '{self.name}' in year range {year_range}"
                )
            elif self.metric == "song":
                raise ValueError(
                    f"No data found for song '{self.name}' in year range {year_range}"
                )
            else:
                raise ValueError(f"No data found in year range {year_range}")

    def _get_value_column(self) -> str:
        return "hours_listened" if self.metric == "total" else "plays"

    def _create_pivot_table(self) -> None:
        value_col = self._get_value_column()

        if self.metric == "total":
            self.calendar_pivot = self.df.pivot_table(
                index="year_month",
                columns="day_of_month",
                values=value_col,
                aggfunc="sum",
                fill_value=np.nan,
            )
        else:
            df_full = pd.read_csv(self._find_target(self.data_path))
            df_full["date"] = pd.to_datetime(df_full["date"])
            df_full["year"] = df_full["date"].dt.year
            df_full = df_full[
                (df_full["year"] >= self.filter_start_year)
                & (df_full["year"] <= self.filter_end_year)
            ]

            min_date = df_full["date"].min()
            max_date = df_full["date"].max()

            all_dates = pd.date_range(min_date, max_date, freq="D")
            complete_df = pd.DataFrame({"date": all_dates})
            complete_df["year_month"] = (
                complete_df["date"].dt.to_period("M").astype(str)
            )
            complete_df["day_of_month"] = complete_df["date"].dt.day

            plays_by_date = self.df.groupby("date")[value_col].sum().reset_index()

            complete_df = complete_df.merge(plays_by_date, on="date", how="left")
            complete_df[value_col] = complete_df[value_col].fillna(0)

            self.calendar_pivot = complete_df.pivot_table(
                index="year_month",
                columns="day_of_month",
                values=value_col,
                aggfunc="sum",
                fill_value=np.nan,
            )

        for day in range(1, 32):
            if day not in self.calendar_pivot.columns:
                self.calendar_pivot[day] = np.nan

        self.calendar_pivot = self.calendar_pivot[sorted(self.calendar_pivot.columns)]

    def _get_month_labels(self) -> tuple[list[str], list[int]]:
        month_labels = []
        year_boundaries = []

        for i, ym in enumerate(self.calendar_pivot.index):
            year, month = ym.split("-")
            month_name = self._get_month_name(int(month))

            if month == "01":
                month_labels.append(f"{month_name} {year}")
                if i > 0:
                    year_boundaries.append(i)
            else:
                month_labels.append(month_name)

        return month_labels, year_boundaries

    def _setup_heatmap(self, ax: plt.Axes) -> None:
        import matplotlib.pyplot as plt
        import seaborn as sns
        from matplotlib.colors import ListedColormap

        reds_cmap = plt.cm.Reds

        colors = ["white"] + [reds_cmap(i) for i in range(1, 256)]
        cmap = ListedColormap(colors)

        sns.heatmap(
            self.calendar_pivot,
            cmap=cmap,
            cbar=False,
            linewidths=0,
            ax=ax,
            vmin=0,
            vmax=self.calendar_pivot.max().max(),
            fmt=".1f",
            mask=self.calendar_pivot.isna(),
            annot=False,
        )

        ax.set_facecolor("#e0e0e0")

    def _format_axes(self, ax: plt.Axes, month_labels: list[str], title: str) -> None:
        ax.set_title(title, fontsize=16, fontweight="bold", pad=30)
        ax.set_xlabel("")
        ax.set_ylabel("")

        ax.set_xticklabels(range(1, 32), rotation=0, fontsize=8)
        ax.xaxis.tick_top()
        ax.xaxis.set_label_position("top")

        ax.set_yticklabels(month_labels, rotation=0, fontsize=9)

    def _add_grid_lines(self, ax: plt.Axes, year_boundaries: list[int]) -> None:
        n_months = len(self.calendar_pivot)

        for i in range(1, n_months):
            ax.axhline(y=i, color="lightgrey", linewidth=0.5, linestyle=":", alpha=0.5)

        for boundary in year_boundaries:
            ax.axhline(y=boundary, color="black", linewidth=2, linestyle="-")

    def _get_default_title(self) -> str:
        if self.metric == "total":
            return "Daily Listening Calendar Heatmap"
        else:
            max_plays = int(self.calendar_pivot.max().max())
            display_name = self.display_name if self.display_name else self.name
            return f"Play Calendar (Max Plays = {max_plays})\n{display_name}"

    def plot(
        self, figsize: Optional[tuple[int, int]] = None, title: Optional[str] = None
    ) -> None:
        self._load_data()
        self._filter_years()
        self._create_pivot_table()

        if title is None:
            title = self._get_default_title()

        n_months = len(self.calendar_pivot)
        if figsize is None:
            fig_height = max(12, n_months * 0.3)
            figsize = (18, fig_height)

        fig, ax = plt.subplots(figsize=figsize)

        month_labels, year_boundaries = self._get_month_labels()

        self._setup_heatmap(ax)
        self._format_axes(ax, month_labels, title)
        self._add_grid_lines(ax, year_boundaries)

        plt.tight_layout()
        plt.show()
