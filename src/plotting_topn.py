"""Top-N plotting classes (bar chart and heatmap)."""

from pathlib import Path
from typing import Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting_base import GenericPlotter


class BarchartPlotter(GenericPlotter):
    """Plot top N songs or artists with stacked bar charts showing yearly distribution."""

    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_song_year.csv")
    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_year.csv")

    def __init__(
        self,
        metric: str,
        top_n: int,
        start_year: int,
        end_year: int,
        mode: int = 3,
        data_path: Optional[Path] = None,
    ) -> None:
        if metric not in ["song", "artist"]:
            raise ValueError("metric must be 'song' or 'artist'")
        if mode not in [1, 2, 3]:
            raise ValueError("mode must be 1, 2, or 3")

        self.metric = metric
        self.top_n = top_n
        self.start_year = start_year
        self.end_year = end_year
        self.mode = mode

        if data_path is None:
            self.data_path = (
                self.DEFAULT_SONG_DATA_PATH
                if metric == "song"
                else self.DEFAULT_ARTIST_DATA_PATH
            )
        else:
            self.data_path = data_path

        self.df: Optional[pd.DataFrame] = None
        self.df_plot: Optional[pd.DataFrame] = None
        self.pivot_data: Optional[pd.DataFrame] = None
        self.pivot_norm: Optional[pd.DataFrame] = None
        self.year_colors: Optional[dict[int, tuple]] = None
        self.top_items: Optional[pd.Index] = None

    def _load_data(self) -> None:
        self.df = pd.read_csv(self._find_target(self.data_path))

        if self.metric == "song":
            required_cols = ["trackName", "artistName", "year", "plays"]
            self.df["label"] = self.df["trackName"] + "\n" + self.df["artistName"]
        else:
            required_cols = ["artistName", "year", "plays"]
            self.df["label"] = self.df["artistName"]

        assert all(
            c in self.df.columns for c in required_cols
        ), f"Missing required columns: {required_cols}"

    def _setup_colors(self) -> None:
        all_years = sorted(self.df["year"].unique())
        cmap = plt.get_cmap("tab20")

        self.year_colors = {
            year: cmap(i / max(len(all_years) - 1, 1))
            for i, year in enumerate(all_years)
        }

    def _filter_and_select_top(self) -> None:
        df_window = self.df[
            (self.df["year"] >= self.start_year) & (self.df["year"] <= self.end_year)
        ]

        if self.mode == 1:
            self.top_items = (
                self.df.groupby("label")["plays"].sum().nlargest(self.top_n).index
            )
            self.df_plot = self.df[self.df["label"].isin(self.top_items)]

        elif self.mode == 2:
            self.top_items = (
                df_window.groupby("label")["plays"].sum().nlargest(self.top_n).index
            )
            self.df_plot = df_window[df_window["label"].isin(self.top_items)]

        elif self.mode == 3:
            self.top_items = (
                df_window.groupby("label")["plays"].sum().nlargest(self.top_n).index
            )
            self.df_plot = self.df[
                (self.df["label"].isin(self.top_items))
                & (self.df["year"] >= self.start_year)
            ]

    def _create_pivot_tables(self) -> None:
        self.pivot_data = self.df_plot.pivot_table(
            index="label", columns="year", values="plays", aggfunc="sum", fill_value=0
        ).reindex(index=self.top_items, fill_value=0)

        self.pivot_norm = self.pivot_data.div(
            self.pivot_data.sum(axis=1).replace(0, 1), axis=0
        )

    def plot(self, figsize: tuple[int, int] = (14, 8)) -> None:
        self._load_data()
        self._setup_colors()
        self._filter_and_select_top()
        self._create_pivot_tables()

        years = sorted(self.pivot_data.columns)

        fig, axs = plt.subplots(
            2, 1, figsize=figsize, gridspec_kw={"height_ratios": [1, 3]}
        )

        x = np.arange(len(self.pivot_data))

        bottom = np.zeros(len(self.pivot_data))
        for year in years:
            axs[0].bar(
                x, self.pivot_data[year], bottom=bottom, color=self.year_colors[year]
            )
            bottom += self.pivot_data[year].values

        if self.mode == 3 and self.end_year in self.pivot_data.columns:
            end_year_cols = [
                col for col in self.pivot_data.columns if col <= self.end_year
            ]
            end_year_heights = self.pivot_data[end_year_cols].sum(axis=1).values
            for i, height in enumerate(end_year_heights):
                axs[0].plot(
                    [i - 0.4, i + 0.4],
                    [height, height],
                    color="black",
                    linewidth=2.5,
                    linestyle=":",
                )

        axs[0].set_xticks(x)
        axs[0].set_xticklabels([])
        axs[0].set_ylabel("Plays")

        bottom = np.zeros(len(self.pivot_norm))
        for year in years:
            axs[1].bar(
                x, self.pivot_norm[year], bottom=bottom, color=self.year_colors[year]
            )
            bottom += self.pivot_norm[year].values

        axs[1].set_ylim(0, 1)
        axs[1].set_xticks(x)
        axs[1].set_xticklabels(
            self.pivot_data.index, rotation=90, ha="center", multialignment="right"
        )
        axs[1].set_yticks([])
        axs[1].set_ylabel("Normalised Plays")

        handles = [
            plt.Rectangle((0, 0), 1, 1, color=self.year_colors[y]) for y in years
        ]

        axs[1].legend(
            handles[::-1], years[::-1], bbox_to_anchor=(1.02, 1), loc="upper left"
        )

        plt.tight_layout()
        plt.show()


class HeatmapPlotter(GenericPlotter):
    """Plot top N songs or artists as a heatmap showing daily listening intensity over time."""

    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_day.csv")
    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_day.csv")

    def __init__(
        self,
        metric: str,
        top_n: int,
        start_date: str,
        end_date: str,
        mode: int = 1,
        rolling_days: int = 30,
        data_path: Optional[Path] = None,
    ) -> None:
        if metric not in ["song", "artist"]:
            raise ValueError("metric must be 'song' or 'artist'")
        if mode not in [1, 2, 3]:
            raise ValueError("mode must be 1, 2, or 3")

        self.metric = metric
        self.top_n = top_n
        self.start_date = pd.Timestamp(start_date)
        self.end_date = pd.Timestamp(end_date)
        self.mode = mode
        self.rolling_days = rolling_days

        if data_path is None:
            self.data_path = (
                self.DEFAULT_ARTIST_DATA_PATH
                if metric == "artist"
                else self.DEFAULT_SONG_DATA_PATH
            )
        else:
            self.data_path = data_path

        self.df: Optional[pd.DataFrame] = None
        self.df_plot: Optional[pd.DataFrame] = None
        self.heatmap_data: Optional[pd.DataFrame] = None
        self.heatmap_plot_data: Optional[pd.DataFrame] = None
        self.top_items: Optional[pd.Index] = None
        self.date_min: Optional[pd.Timestamp] = None
        self.date_max: Optional[pd.Timestamp] = None

    def _load_data(self) -> None:
        self.df = pd.read_csv(self._find_target(self.data_path))
        self.df["date"] = pd.to_datetime(self.df["date"])

        if self.metric == "artist":
            self.df["label"] = self.df["artistName"]
        else:
            self.df["label"] = self.df["trackName"] + "\n" + self.df["artistName"]

    def _apply_mode_logic(self) -> None:
        global_min = self.df["date"].min()
        global_max = self.df["date"].max()

        if self.mode == 1:
            df_select = self.df
            date_min, date_max = global_min, global_max

        elif self.mode == 2:
            df_select = self.df[
                (self.df["date"] >= self.start_date)
                & (self.df["date"] <= self.end_date)
            ]
            date_min, date_max = self.start_date, self.end_date

        elif self.mode == 3:
            df_select = self.df[
                (self.df["date"] >= self.start_date)
                & (self.df["date"] <= self.end_date)
            ]
            date_min, date_max = global_min, global_max

        self.top_items = (
            df_select.groupby("label")["plays"].sum().nlargest(self.top_n).index
        )

        self.df_plot = self.df[
            (self.df["label"].isin(self.top_items))
            & (self.df["date"] >= date_min)
            & (self.df["date"] <= date_max)
        ]

        self.date_min = date_min
        self.date_max = date_max

    def _create_heatmap_data(self) -> None:
        full_dates = pd.date_range(self.date_min, self.date_max, freq="D")

        self.heatmap_data = (
            self.df_plot.pivot_table(
                index="label",
                columns="date",
                values="plays",
                aggfunc="sum",
                fill_value=0,
            )
            .reindex(columns=full_dates, fill_value=0)
            .loc[self.top_items]
        )

        if self.rolling_days and self.rolling_days > 1:
            self.heatmap_data = (
                self.heatmap_data.T.rolling(self.rolling_days, min_periods=1).mean().T
            )

        self.heatmap_plot_data = self.heatmap_data.div(
            self.heatmap_data.max(axis=1).replace(0, 1), axis=0
        )

    def plot(self, figsize: Optional[tuple[int, int]] = None) -> None:
        self._load_data()
        self._apply_mode_logic()
        self._create_heatmap_data()

        from matplotlib.colors import LinearSegmentedColormap

        labels = self.top_items.tolist()
        heatmap_plot = self.heatmap_plot_data.loc[labels[::-1]]

        n_items, n_time = heatmap_plot.shape

        if figsize is None:
            figsize = (18, 0.45 * n_items + 2)

        fig, ax = plt.subplots(figsize=figsize)

        cmap = LinearSegmentedColormap.from_list("white_blue", ["#ffffff", "#1f77b4"])

        ax.pcolormesh(
            np.arange(n_time + 1),
            np.arange(n_items + 1),
            heatmap_plot.values,
            cmap=cmap,
            vmin=0,
            vmax=1,
            shading="auto",
        )

        ax.set_yticks(np.arange(0.5, n_items + 0.5))
        ax.set_yticklabels(
            [f"{n_items-i}) {name}" for i, name in enumerate(labels[::-1])]
        )

        for i in range(n_items + 1):
            ax.axhline(i, color="gray", linewidth=0.5, alpha=0.7)

        time_idx = heatmap_plot.columns
        date_range_days = (self.date_max - self.date_min).days

        if self.mode == 2 and date_range_days < 730:
            month_mask = time_idx.day == 1
            month_indices = np.where(month_mask)[0]

            labels = []
            prev_year = None
            for idx in month_indices:
                date = time_idx[idx]
                if date.year != prev_year:
                    labels.append(date.strftime("%b %Y"))
                    prev_year = date.year
                else:
                    labels.append(date.strftime("%b"))

            ax.set_xticks(month_indices + 0.5)
            ax.set_xticklabels(labels)

            for idx in month_indices:
                ax.axvline(idx, color="gray", linewidth=0.5, alpha=0.5)
        else:
            year_mask = (time_idx.day == 1) & (time_idx.month == 1)
            year_indices = np.where(year_mask)[0]

            month_mask = (time_idx.day == 1) & (time_idx.month != 1)
            month_indices = np.where(month_mask)[0]

            ax.set_xticks(year_indices + 0.5)
            ax.set_xticklabels(time_idx[year_indices].year)

            for idx in year_indices:
                ax.axvline(idx, color="gray", linewidth=1.5)

            for idx in month_indices:
                ax.axvline(idx, color="gray", linewidth=0.5, alpha=0.5)

        metric_label = "artists" if self.metric == "artist" else "songs"

        rolling_text = (
            f"{self.rolling_days}-day rolling average"
            if self.rolling_days and self.rolling_days > 1
            else "No smoothing"
        )

        def format_date(date):
            day = date.day
            suffix = (
                "th"
                if 11 <= day <= 13
                else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
            )
            return date.strftime(f"%B {day}{suffix}, %Y")

        if self.mode == 1:
            title = f"Most played {metric_label} of all time. {rolling_text}."
        elif self.mode == 2:
            title = f"Most played {metric_label} between {format_date(self.start_date)} and {format_date(self.end_date)}. {rolling_text}."
        elif self.mode == 3:
            title = f"All-time listening for most played {metric_label} between {format_date(self.start_date)} and {format_date(self.end_date)}. {rolling_text}."
        else:
            title = f"Mode {self.mode}"

        ax.set_title(title, fontsize=12, pad=15)

        plt.tight_layout()
        plt.show()
