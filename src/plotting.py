"""Visualisation classes for plotting Spotify listening patterns and trends.

Provides plotters for:
- Daily and weekly listening patterns with comparison views
- Top N songs/artists with stacked bar charts
- Heatmaps showing listening intensity over time
- Calendar heatmaps showing daily listening by month
"""
from pathlib import Path
from typing import Optional
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from datetime import datetime


class GenericPlotter:
    """Base class with common utility methods for all plotters."""
    
    MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    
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
    
    def _filter_years_with_bounds(self, df: pd.DataFrame, start_year: Optional[int], 
                                   end_year: Optional[int]) -> tuple[pd.DataFrame, int, int]:
        """Filter DataFrame to year range, using available data bounds when requested years are out of range.
        
        :param df: DataFrame with 'year' column
        :param start_year: Requested start year (None = use earliest available)
        :param end_year: Requested end year (None = use latest available)
        :return: Tuple of (filtered DataFrame, actual start year used, actual end year used)
        """
        if len(df) == 0:
            raise ValueError("No data found")
        
        available_min_year = df['year'].min()
        available_max_year = df['year'].max()
        
        # Use available data if requested years are outside range
        filter_start_year = max(start_year, available_min_year) if start_year else available_min_year
        filter_end_year = min(end_year, available_max_year) if end_year else available_max_year
        
        # Filter to year range
        df_filtered = df[(df['year'] >= filter_start_year) & (df['year'] <= filter_end_year)]
        
        return df_filtered, filter_start_year, filter_end_year


class ListeningPatternPlotter(GenericPlotter):
    """Base class for plotting listening pattern comparisons with dual subplots.
    
    Creates two-panel plots comparing listening patterns between two time periods,
    showing both absolute values and the delta between periods.
    """
    
    DEFAULT_DATA_PATH: Optional[Path] = None  # Override in subclasses
    
    def __init__(self, period_1: str, period_2: str, normalise: bool = False, data_path: Optional[Path] = None) -> None:
        """Initialise listening pattern plotter.
        
        :param period_1: First period (YYYY or YYYY-MM format)
        :param period_2: Second period (YYYY or YYYY-MM format)
        :param normalise: Whether to normalise values to density
        :param data_path: Path to data file, uses DEFAULT_DATA_PATH if None
        """
        self.data_path = data_path or self.DEFAULT_DATA_PATH
        if self.data_path is None:
            raise ValueError("data_path must be provided or DEFAULT_DATA_PATH must be set in subclass")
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
        """Parse period string to determine if it's a year or month.
        
        :param period: Period string in YYYY or YYYY-MM format
        :return: 'year' or 'month'
        """
        if isinstance(period, int) or (isinstance(period, str) and period.isdigit() and len(period) == 4):
            return "year"
        if isinstance(period, str) and len(period) == 7 and period[4] == "-":
            y, m = period.split("-")
            if y.isdigit() and m.isdigit() and 1 <= int(m) <= 12:
                return "month"
        raise ValueError("Expected YYYY or YYYY-MM")
    
    def _determine_comparison_type(self) -> None:
        """Determine comparison type and validate both periods match."""
        mode1 = self._parse_period(self.period_1)
        mode2 = self._parse_period(self.period_2)
        if mode1 != mode2:
            raise ValueError("Both dates must be the same type (years or months)")
        self.comparison_type = mode1
        
    def _load_data(self) -> None:
        """Load and prepare data - implemented by subclasses."""
        raise NotImplementedError
    
    def _get_grouping_key(self) -> str:
        """Get the column name to group by - implemented by subclasses.
        
        :return: Column name for grouping (e.g. 'hour', 'day_of_week')
        """
        raise NotImplementedError
    
    def _get_complete_range(self) -> range:
        """Get the complete range of grouping values - implemented by subclasses.
        
        :return: Range of all possible grouping values
        """
        raise NotImplementedError
        
    def _select_period_data(self) -> None:
        """Select and aggregate data for the two comparison periods."""
        grouping_key = self._get_grouping_key()
        value_col = self._get_value_column()
        
        # Filter by period
        if self.comparison_type == "month":
            data_1 = self.df[self.df['month'] == self.period_1].copy()
            data_2 = self.df[self.df['month'] == self.period_2].copy()
        else:  # year
            data_1 = self.df[self.df['year'] == self.period_1].copy()
            data_2 = self.df[self.df['year'] == self.period_2].copy()
        
        # Aggregate by grouping key
        data_1 = data_1.groupby(grouping_key)[value_col].mean().reset_index()
        data_2 = data_2.groupby(grouping_key)[value_col].mean().reset_index()
        
        # Ensure all values in range are present
        complete_range = pd.DataFrame({grouping_key: self._get_complete_range()})
        self.data_1 = complete_range.merge(data_1, on=grouping_key, how='left').fillna(0)
        self.data_2 = complete_range.merge(data_2, on=grouping_key, how='left').fillna(0)
        
    def _get_labels(self) -> None:
        """Generate human-readable labels for the two periods."""
        if self.comparison_type == "month":
            self.label_1 = datetime.strptime(self.period_1, "%Y-%m").strftime("%B %Y")
            self.label_2 = datetime.strptime(self.period_2, "%Y-%m").strftime("%B %Y")
        else:
            self.label_1 = self.period_1
            self.label_2 = self.period_2
        
    def _prepare_data(self) -> None:
        """Normalise data if requested and calculate delta between periods."""
        if self.normalise:
            total_1 = self.data_1[self._get_value_column()].sum()
            total_2 = self.data_2[self._get_value_column()].sum()
            if total_1 > 0:
                self.data_1[self._get_value_column()] = self.data_1[self._get_value_column()] / total_1
            if total_2 > 0:
                self.data_2[self._get_value_column()] = self.data_2[self._get_value_column()] / total_2
        
        self.delta = self.data_2[self._get_value_column()].values - self.data_1[self._get_value_column()].values
    
    def _get_value_column(self) -> str:
        """Get the column name for values - implemented by subclasses.
        
        :return: Column name containing the metric values
        """
        raise NotImplementedError
    
    def _get_x_positions(self) -> np.ndarray:
        """Get x positions for bars - implemented by subclasses.
        
        :return: Array of x-axis positions
        """
        raise NotImplementedError
    
    def _get_x_labels(self) -> list[str]:
        """Get x-axis labels - implemented by subclasses.
        
        :return: List of labels for x-axis ticks
        """
        raise NotImplementedError
    
    def _get_title(self) -> str:
        """Get plot title - implemented by subclasses.
        
        :return: Title string for the plot
        """
        raise NotImplementedError
    
    def _get_ylabel(self) -> str:
        """Get y-axis label for main plot, accounting for normalisation.
        
        :return: Y-axis label string
        """
        return 'Normalised Density' if self.normalise else self._get_ylabel_unnormalised()
    
    def _get_ylabel_unnormalised(self) -> str:
        """Get unnormalised y-axis label - implemented by subclasses.
        
        :return: Y-axis label for raw (non-normalised) values
        """
        raise NotImplementedError
        
    def plot(self, figsize: tuple[int, int] = (16, 10)) -> None:
        """Create and display the dual subplot visualisation.
        
        :param figsize: Figure size as (width, height) in inches
        """
        self._determine_comparison_type()
        self._load_data()
        self._select_period_data()
        self._get_labels()
        self._prepare_data()
        
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=figsize, 
                                        gridspec_kw={'height_ratios': [3, 1]})
        
        self._plot_main(ax1)
        self._plot_delta(ax2)
        
        plt.tight_layout()
        plt.show()
        
    def _plot_main(self, ax: plt.Axes) -> None:
        """Plot main comparison subplot with side-by-side bars.
        
        :param ax: Matplotlib axes to plot on
        """
        bar_width = 0.35
        x = self._get_x_positions()
        value_col = self._get_value_column()
        
        bars1 = ax.bar(x - bar_width/2, self.data_1[value_col], bar_width, 
                      label=self.label_1, alpha=0.8, color='#1f77b4')
        bars2 = ax.bar(x + bar_width/2, self.data_2[value_col], bar_width, 
                      label=self.label_2, alpha=0.8, color='#ff7f0e')
        
        ax.set_ylabel(self._get_ylabel(), fontsize=14, fontweight='bold')
        ax.set_title(self._get_title(), fontsize=16, fontweight='bold', pad=20)
        
        ax.set_xticks(x)
        ax.set_xticklabels(self._get_x_labels(), rotation=0, ha='center')
        ax.grid(True, alpha=0.3, linestyle='--', axis='y')
        ax.legend(fontsize=12, loc='upper right', framealpha=0.9)
        
    def _plot_delta(self, ax: plt.Axes) -> None:
        """Plot delta subplot showing difference between periods.
        
        :param ax: Matplotlib axes to plot on
        """
        bar_width = 0.35
        x = self._get_x_positions()
        
        colors = ['#d62728' if d < 0 else '#2ca02c' for d in self.delta]
        bars_delta = ax.bar(x, self.delta, bar_width * 2, alpha=0.8, color=colors)
        
        ax.set_ylabel(f'Δ ({self.label_2}\n - {self.label_1})', fontsize=12, fontweight='bold')
        ax.axhline(y=0, color='black', linestyle='-', linewidth=0.8)
        
        ax.set_xticks(x)
        ax.set_xticklabels(self._get_x_labels(), rotation=0, ha='center')
        ylim = np.max(np.abs(self.delta)) * 1.1 if len(self.delta) > 0 else 1
        ax.set_ylim(-ylim, ylim)
        ax.grid(True, alpha=0.3, linestyle='--', axis='y')


class DailyPatternPlotter(ListeningPatternPlotter):
    """Plot daily listening patterns across 24 hours."""
    
    DEFAULT_DATA_PATH: Path = Path("data/processed/listeningpattern_hourly.csv")
    
    def _load_data(self) -> None:
        """Load hourly listening data and extract hour from time strings."""
        df = pd.read_csv(self._find_target(self.data_path))
        df['year'] = df['month'].str[:4]
        df['hour'] = df['time_of_day'].str[:2].astype(int)
        self.df = df
    
    def _get_grouping_key(self) -> str:
        return 'hour'
    
    def _get_complete_range(self) -> range:
        return range(24)
    
    def _get_value_column(self) -> str:
        return 'avg_minutes_listened'
    
    def _get_x_positions(self) -> np.ndarray:
        return np.arange(24)
    
    def _get_x_labels(self) -> list[str]:
        return [f'{h:02d}:00' for h in range(24)]
    
    def _get_title(self) -> str:
        return f'Daily Listening Pattern: {self.label_1} vs {self.label_2}'
    
    def _get_ylabel_unnormalised(self) -> str:
        return 'Average Minutes Listened Each Hour'


class WeeklyPatternPlotter(ListeningPatternPlotter):
    """Plot weekly listening patterns across 7 days."""
    
    DEFAULT_DATA_PATH: Path = Path("data/processed/listeningpattern_daily.csv")
    
    def _load_data(self) -> None:
        """Load daily listening data and extract day of week."""
        df = pd.read_csv(self._find_target(self.data_path))
        df['date'] = pd.to_datetime(df['date'])
        df['year'] = df['date'].dt.year.astype(str)
        df['month'] = df['date'].dt.strftime('%Y-%m')
        df['day_of_week'] = df['date'].dt.dayofweek  # 0=Monday, 6=Sunday
        self.df = df
    
    def _get_grouping_key(self) -> str:
        return 'day_of_week'
    
    def _get_complete_range(self) -> range:
        return range(7)
    
    def _get_value_column(self) -> str:
        return 'hours_listened'
    
    def _get_x_positions(self) -> np.ndarray:
        return np.arange(7)
    
    def _get_x_labels(self) -> list[str]:
        return ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    
    def _get_title(self) -> str:
        return f'Weekly Listening Pattern: {self.label_1} vs {self.label_2}'
    
    def _get_ylabel_unnormalised(self) -> str:
        return 'Average Hours Listened Each Day'


class BarchartPlotter(GenericPlotter):
    """Plot top N songs or artists with stacked bar charts showing yearly distribution."""
    
    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_song_year.csv")
    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_year.csv")
    
    def __init__(self, metric: str, top_n: int, start_year: int, end_year: int, 
                 mode: int = 3, data_path: Optional[Path] = None) -> None:
        """Initialise the BarchartPlotter.
        
        :param metric: Either "song" or "artist"
        :param top_n: Number of top items to display
        :param start_year: Start year for filtering window
        :param end_year: End year for filtering window
        :param mode: 1 = No filtering, 2 = Fully date-restricted, 3 = Filter by window, show from START_YEAR onwards
        :param data_path: Optional custom data path (uses defaults based on metric if not provided)
        """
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
            self.data_path = self.DEFAULT_SONG_DATA_PATH if metric == "song" else self.DEFAULT_ARTIST_DATA_PATH
        else:
            self.data_path = data_path
        
        self.df: Optional[pd.DataFrame] = None
        self.df_plot: Optional[pd.DataFrame] = None
        self.pivot_data: Optional[pd.DataFrame] = None
        self.pivot_norm: Optional[pd.DataFrame] = None
        self.year_colors: Optional[dict[int, tuple]] = None
        self.top_items: Optional[pd.Index] = None
        
    def _load_data(self) -> None:
        """Load and prepare data with metric-specific label columns."""
        self.df = pd.read_csv(self._find_target(self.data_path))
        
        # Setup metric-specific columns
        if self.metric == "song":
            required_cols = ["trackName", "artistName", "year", "plays"]
            self.df["label"] = self.df["trackName"] + "\n" + self.df["artistName"]
        else:  # artist
            required_cols = ["artistName", "year", "plays"]
            self.df["label"] = self.df["artistName"]
        
        assert all(c in self.df.columns for c in required_cols), f"Missing required columns: {required_cols}"
        
    def _setup_colors(self) -> None:
        """Create colour map for years using matplotlib colourmap."""
        all_years = sorted(self.df["year"].unique())
        cmap = plt.get_cmap("tab20")
        
        self.year_colors = {
            year: cmap(i / max(len(all_years) - 1, 1))
            for i, year in enumerate(all_years)
        }
    
    def _filter_and_select_top(self) -> None:
        """Apply mode logic and select top N items based on filtering strategy."""
        df_window = self.df[(self.df["year"] >= self.start_year) & (self.df["year"] <= self.end_year)]
        
        if self.mode == 1:
            # No filtering at all
            self.top_items = (
                self.df.groupby("label")["plays"]
                .sum()
                .nlargest(self.top_n)
                .index
            )
            self.df_plot = self.df[self.df["label"].isin(self.top_items)]
            
        elif self.mode == 2:
            # Fully date-restricted
            self.top_items = (
                df_window.groupby("label")["plays"]
                .sum()
                .nlargest(self.top_n)
                .index
            )
            self.df_plot = df_window[df_window["label"].isin(self.top_items)]
            
        elif self.mode == 3:
            # Filter by window, show from START_YEAR onwards
            self.top_items = (
                df_window.groupby("label")["plays"]
                .sum()
                .nlargest(self.top_n)
                .index
            )
            self.df_plot = self.df[
                (self.df["label"].isin(self.top_items)) &
                (self.df["year"] >= self.start_year)
            ]
    
    def _create_pivot_tables(self) -> None:
        """Create pivot table of plays by year and normalised version."""
        self.pivot_data = self.df_plot.pivot_table(
            index="label",
            columns="year",
            values="plays",
            aggfunc="sum",
            fill_value=0
        ).reindex(index=self.top_items, fill_value=0)
        
        # Normalise by row total
        self.pivot_norm = self.pivot_data.div(
            self.pivot_data.sum(axis=1).replace(0, 1),
            axis=0
        )
    
    def plot(self, figsize: tuple[int, int] = (14, 8)) -> None:
        """Create and display the stacked bar chart visualisation.
        
        :param figsize: Figure size as (width, height) in inches
        """
        self._load_data()
        self._setup_colors()
        self._filter_and_select_top()
        self._create_pivot_tables()
        
        years = sorted(self.pivot_data.columns)
        
        fig, axs = plt.subplots(
            2, 1,
            figsize=figsize,
            gridspec_kw={"height_ratios": [1, 3]}
        )
        
        x = np.arange(len(self.pivot_data))
        
        # ---- RAW ----
        bottom = np.zeros(len(self.pivot_data))
        for year in years:
            axs[0].bar(x, self.pivot_data[year], bottom=bottom, color=self.year_colors[year])
            bottom += self.pivot_data[year].values
        
        # Add black line at END_YEAR height for MODE 3
        if self.mode == 3 and self.end_year in self.pivot_data.columns:
            end_year_cols = [col for col in self.pivot_data.columns if col <= self.end_year]
            end_year_heights = self.pivot_data[end_year_cols].sum(axis=1).values
            for i, height in enumerate(end_year_heights):
                axs[0].plot([i - 0.4, i + 0.4], [height, height], color='black', linewidth=2.5, linestyle=':')
        
        axs[0].set_xticks(x)
        axs[0].set_xticklabels([])
        axs[0].set_ylabel("Plays")
        
        # ---- NORMALISED ----
        bottom = np.zeros(len(self.pivot_norm))
        for year in years:
            axs[1].bar(x, self.pivot_norm[year], bottom=bottom, color=self.year_colors[year])
            bottom += self.pivot_norm[year].values
        
        axs[1].set_ylim(0, 1)
        axs[1].set_xticks(x)
        axs[1].set_xticklabels(
            self.pivot_data.index,
            rotation=90,
            ha="center",
            multialignment="right"
        )
        axs[1].set_yticks([])
        axs[1].set_ylabel("Normalised Plays")
        
        # ================== LEGEND ==================
        handles = [
            plt.Rectangle((0, 0), 1, 1, color=self.year_colors[y])
            for y in years
        ]
        
        axs[1].legend(
            handles[::-1],
            years[::-1],
            bbox_to_anchor=(1.02, 1),
            loc="upper left"
        )
        
        plt.tight_layout()
        plt.show()


class HeatmapPlotter(GenericPlotter):
    """Plot top N songs or artists as a heatmap showing daily listening intensity over time."""
    
    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_day.csv")
    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_day.csv")
    
    def __init__(self, metric: str, top_n: int, start_date: str, end_date: str,
                 mode: int = 1, rolling_days: int = 30, data_path: Optional[Path] = None) -> None:
        """Initialise the HeatmapPlotter.
        
        :param metric: Either "song" or "artist"
        :param top_n: Number of top items to display
        :param start_date: Start date for filtering window (YYYY-MM-DD)
        :param end_date: End date for filtering window (YYYY-MM-DD)
        :param mode: 1 = No filtering, 2 = Fully date-restricted, 3 = Filter by window, show from START_DATE onwards
        :param rolling_days: Number of days for rolling average (0 or 1 = no smoothing)
        :param data_path: Optional custom data path (uses defaults based on metric if not provided)
        """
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
            self.data_path = self.DEFAULT_ARTIST_DATA_PATH if metric == "artist" else self.DEFAULT_SONG_DATA_PATH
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
        """Load daily play data and create metric-specific labels."""
        self.df = pd.read_csv(self._find_target(self.data_path))
        self.df["date"] = pd.to_datetime(self.df["date"])
        
        # Setup metric-specific columns
        if self.metric == "artist":
            self.df["label"] = self.df["artistName"]
        else:  # song
            self.df["label"] = self.df["trackName"] + "\n" + self.df["artistName"]
    
    def _apply_mode_logic(self) -> None:
        """Apply mode logic to determine top item selection and date display ranges."""
        global_min = self.df["date"].min()
        global_max = self.df["date"].max()
        
        if self.mode == 1:
            # Select: all data, Display: all data
            df_select = self.df
            date_min, date_max = global_min, global_max
            
        elif self.mode == 2:
            # Select: window only, Display: window only
            df_select = self.df[(self.df["date"] >= self.start_date) & (self.df["date"] <= self.end_date)]
            date_min, date_max = self.start_date, self.end_date
            
        elif self.mode == 3:
            # Select: window only, Display: all time
            df_select = self.df[(self.df["date"] >= self.start_date) & (self.df["date"] <= self.end_date)]
            date_min, date_max = global_min, global_max
        
        # Get top items from selected data
        self.top_items = (
            df_select.groupby("label")["plays"]
            .sum()
            .nlargest(self.top_n)
            .index
        )
        
        # Filter for heatmap display
        self.df_plot = self.df[
            (self.df["label"].isin(self.top_items)) &
            (self.df["date"] >= date_min) &
            (self.df["date"] <= date_max)
        ]
        
        self.date_min = date_min
        self.date_max = date_max
    
    def _create_heatmap_data(self) -> None:
        """Create pivot table, apply rolling average, and normalise by row maximum."""
        full_dates = pd.date_range(self.date_min, self.date_max, freq="D")
        
        # Create pivot table
        self.heatmap_data = self.df_plot.pivot_table(
            index="label",
            columns="date",
            values="plays",
            aggfunc="sum",
            fill_value=0
        ).reindex(columns=full_dates, fill_value=0).loc[self.top_items]
        
        # Apply rolling average if requested
        if self.rolling_days and self.rolling_days > 1:
            self.heatmap_data = self.heatmap_data.T.rolling(
                self.rolling_days, min_periods=1
            ).mean().T
        
        # Normalise by row maximum
        self.heatmap_plot_data = self.heatmap_data.div(
            self.heatmap_data.max(axis=1).replace(0, 1),
            axis=0
        )
    
    def plot(self, figsize: Optional[tuple[int, int]] = None) -> None:
        """Create and display the heatmap visualisation.
        
        :param figsize: Figure size as (width, height) in inches, auto-calculated if None
        """
        self._load_data()
        self._apply_mode_logic()
        self._create_heatmap_data()
        
        # Prepare data for plotting (reverse order for display)
        from matplotlib.colors import LinearSegmentedColormap
        
        labels = self.top_items.tolist()
        heatmap_plot = self.heatmap_plot_data.loc[labels[::-1]]
        
        n_items, n_time = heatmap_plot.shape
        
        if figsize is None:
            figsize = (18, 0.45 * n_items + 2)
        
        fig, ax = plt.subplots(figsize=figsize)
        
        # Create colormap
        cmap = LinearSegmentedColormap.from_list(
            "white_blue", ["#ffffff", "#1f77b4"]
        )
        
        # Plot heatmap
        ax.pcolormesh(
            np.arange(n_time + 1),
            np.arange(n_items + 1),
            heatmap_plot.values,
            cmap=cmap,
            vmin=0,
            vmax=1,
            shading="auto"
        )
        
        # Y labels
        ax.set_yticks(np.arange(0.5, n_items + 0.5))
        ax.set_yticklabels(
            [f"{n_items-i}) {name}" for i, name in enumerate(labels[::-1])]
        )
        
        # Horizontal grid lines
        for i in range(n_items + 1):
            ax.axhline(i, color="gray", linewidth=0.5, alpha=0.7)
        
        # X axis (year and month ticks)
        time_idx = heatmap_plot.columns
        date_range_days = (self.date_max - self.date_min).days
        
        # For mode 2 with less than 2 years, show monthly ticks
        if self.mode == 2 and date_range_days < 730:
            # Show all first-of-month dates
            month_mask = (time_idx.day == 1)
            month_indices = np.where(month_mask)[0]
            
            # Create labels: "Jan 2021" for January, "Feb" for other months in same year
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
            
            # Vertical grid lines at each month
            for idx in month_indices:
                ax.axvline(idx, color="gray", linewidth=0.5, alpha=0.5)
        else:
            # Standard year ticks
            year_mask = (time_idx.day == 1) & (time_idx.month == 1)
            year_indices = np.where(year_mask)[0]
            
            month_mask = (time_idx.day == 1) & (time_idx.month != 1)
            month_indices = np.where(month_mask)[0]
            
            ax.set_xticks(year_indices + 0.5)
            ax.set_xticklabels(time_idx[year_indices].year)
            
            # Vertical grid lines
            for idx in year_indices:
                ax.axvline(idx, color="gray", linewidth=1.5)
            
            for idx in month_indices:
                ax.axvline(idx, color="gray", linewidth=0.5, alpha=0.5)
        
        # Title
        metric_label = "artists" if self.metric == "artist" else "songs"
        
        rolling_text = f"{self.rolling_days}-day rolling average" if self.rolling_days and self.rolling_days > 1 else "No smoothing"
        
        # Format dates nicely
        def format_date(date):
            day = date.day
            suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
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


class CalendarPlotter(GenericPlotter):
    """Plot daily listening hours/plays as a calendar heatmap with months as rows and days (1-31) as columns.
    
    Supports three metrics:
    - 'total': Total listening hours per day across all music
    - 'artist': Plays per day for a specific artist (case-insensitive matching)
    - 'song': Plays per day for a specific song (case-insensitive matching, format: 'Song Name - Artist Name')
    
    The calendar displays months as rows (e.g., 'Jan 2020', 'Feb', ...) and days 1-31 as columns.
    Grey cells indicate invalid dates (e.g., Feb 30), white cells indicate 0 plays/hours, and a red
    gradient indicates increasing values. For artist/song metrics, the complete date range is shown
    even for months without plays (filled with 0).
    """
    
    DEFAULT_TOTAL_DATA_PATH: Path = Path("data/processed/listeningpattern_daily.csv")
    DEFAULT_ARTIST_DATA_PATH: Path = Path("data/processed/plays_per_artist_day.csv")
    DEFAULT_SONG_DATA_PATH: Path = Path("data/processed/plays_per_song_day.csv")
    
    def __init__(self, metric: str = "total", name: Optional[str] = None, 
                 start_year: Optional[int] = None, end_year: Optional[int] = None, 
                 data_path: Optional[Path] = None) -> None:
        """Initialise the CalendarPlotter.
        
        :param metric: Type of metric to plot ('total', 'artist', or 'song')
        :param name: Artist name or 'Song Name - Artist Name' to filter by (required if metric='artist' or 'song', ignored if metric='total')
        :param start_year: Starting year for display (None = use earliest available)
        :param end_year: Ending year for display (None = use latest available)
        :param data_path: Path to data file, uses default based on metric if None
        """
        if metric not in ["total", "artist", "song"]:
            raise ValueError("metric must be 'total', 'artist', or 'song'")
        if metric in ["artist", "song"] and not name:
            raise ValueError(f"name is required when metric='{metric}'")
        
        self.metric: str = metric
        self.name: Optional[str] = name
        self.start_year: Optional[int] = start_year
        self.end_year: Optional[int] = end_year
        
        # Set data path based on metric
        if data_path is None:
            if metric == "total":
                self.data_path: Path = self.DEFAULT_TOTAL_DATA_PATH
            elif metric == "artist":
                self.data_path: Path = self.DEFAULT_ARTIST_DATA_PATH
            else:  # song
                self.data_path: Path = self.DEFAULT_SONG_DATA_PATH
        else:
            self.data_path: Path = data_path
        
        self.df: Optional[pd.DataFrame] = None
        self.calendar_pivot: Optional[pd.DataFrame] = None
        self.filter_start_year: Optional[int] = None
        self.filter_end_year: Optional[int] = None
        self.display_name: Optional[str] = None  # Correctly-cased name from data
        
    def _load_data(self) -> None:
        """Load daily data from CSV and prepare temporal columns.
        
        Creates 'year_month', 'day_of_month', and 'year' columns from 'date' for aggregation.
        """
        self.df = pd.read_csv(self._find_target(self.data_path))
        self.df['date'] = pd.to_datetime(self.df['date'])
        
        # Extract year-month and day of month for calendar structure
        self.df['year_month'] = self.df['date'].dt.to_period('M').astype(str)
        self.df['day_of_month'] = self.df['date'].dt.day
        self.df['year'] = self.df['date'].dt.year
        
    def _filter_years(self) -> None:
        """Filter data to requested year range and optionally by artist/song name.
        
        Establishes the year range first, then applies artist/song filtering with case-insensitive
        matching. Stores filter_start_year and filter_end_year as instance variables.
        
        :raises ValueError: If no data exists after filtering
        """
        # Filter by year range
        self.df, self.filter_start_year, self.filter_end_year = self._filter_years_with_bounds(
            self.df, self.start_year, self.end_year
        )
        
        # For artist/song, filter by name after establishing the date range (case insensitive)
        if self.metric == "artist":
            self.df = self.df[self.df['artistName'].str.lower() == self.name.lower()].copy()
            # Store correctly-cased name from data for display
            if len(self.df) > 0:
                self.display_name = self.df['artistName'].iloc[0]
        elif self.metric == "song":
            # Create combined identifier: "Song Name - Artist Name"
            self.df['song_identifier'] = self.df['trackName'] + ' - ' + self.df['artistName']
            self.df = self.df[self.df['song_identifier'].str.lower() == self.name.lower()].copy()
            # Store correctly-cased name from data for display
            if len(self.df) > 0:
                self.display_name = self.df['song_identifier'].iloc[0]
        
        # Validate data exists after filtering (for total or artist/song)
        if len(self.df) == 0:
            year_range = f"{self.filter_start_year}-{self.filter_end_year}" if self.filter_start_year != self.filter_end_year else str(self.filter_start_year)
            if self.metric == "artist":
                raise ValueError(f"No data found for artist '{self.name}' in year range {year_range}")
            elif self.metric == "song":
                raise ValueError(f"No data found for song '{self.name}' in year range {year_range}")
            else:
                raise ValueError(f"No data found in year range {year_range}")
    
    def _get_value_column(self) -> str:
        """Get the appropriate value column based on metric.
        
        :return: Column name for aggregation values
        """
        return 'hours_listened' if self.metric == 'total' else 'plays'
        
    def _create_pivot_table(self) -> None:
        """Create pivot table with months as rows and days (1-31) as columns.
        
        For 'total' metric: Uses existing dates in data, fills missing day/month combinations with NaN.
        For 'artist'/'song' metrics: Creates complete date range from min to max date in filtered years,
        fills missing dates with 0 to show full calendar even for months without plays.
        
        Ensures all days 1-31 are present as columns for consistent calendar layout.
        """
        value_col = self._get_value_column()
        
        if self.metric == 'total':
            # For total metric, use the existing dates in the data
            self.calendar_pivot = self.df.pivot_table(
                index='year_month',
                columns='day_of_month',
                values=value_col,
                aggfunc='sum',
                fill_value=np.nan
            )
        else:
            # For artist/song, get the actual first and last date from the data
            # (after year filtering but before artist/song filtering)
            # We need to reload the data to get the full date range
            df_full = pd.read_csv(self._find_target(self.data_path))
            df_full['date'] = pd.to_datetime(df_full['date'])
            df_full['year'] = df_full['date'].dt.year
            df_full = df_full[(df_full['year'] >= self.filter_start_year) & (df_full['year'] <= self.filter_end_year)]
            
            min_date = df_full['date'].min()
            max_date = df_full['date'].max()
            
            # Create complete date range
            all_dates = pd.date_range(min_date, max_date, freq='D')
            complete_df = pd.DataFrame({'date': all_dates})
            complete_df['year_month'] = complete_df['date'].dt.to_period('M').astype(str)
            complete_df['day_of_month'] = complete_df['date'].dt.day
            
            # Aggregate plays by date first (from filtered artist/song data)
            plays_by_date = self.df.groupby('date')[value_col].sum().reset_index()
            
            # Merge with complete date range, filling missing with 0
            complete_df = complete_df.merge(plays_by_date, on='date', how='left')
            complete_df[value_col] = complete_df[value_col].fillna(0)
            
            # Create pivot table
            self.calendar_pivot = complete_df.pivot_table(
                index='year_month',
                columns='day_of_month',
                values=value_col,
                aggfunc='sum',
                fill_value=np.nan
            )
        
        # Ensure all 31 days are present as columns
        for day in range(1, 32):
            if day not in self.calendar_pivot.columns:
                self.calendar_pivot[day] = np.nan
        
        # Sort columns to ensure days are in order 1-31
        self.calendar_pivot = self.calendar_pivot[sorted(self.calendar_pivot.columns)]
    
    def _get_month_labels(self) -> tuple[list[str], list[int]]:
        """Generate month labels for y-axis and identify year boundaries.
        
        :return: Tuple of (month labels, year boundary indices)
        """
        month_labels = []
        year_boundaries = []
        
        for i, ym in enumerate(self.calendar_pivot.index):
            year, month = ym.split('-')
            month_name = self._get_month_name(int(month))
            
            if month == '01':
                month_labels.append(f'{month_name} {year}')
                if i > 0:  # Don't add line before first year
                    year_boundaries.append(i)
            else:
                month_labels.append(month_name)
        
        return month_labels, year_boundaries
    
    def _setup_heatmap(self, ax: plt.Axes) -> None:
        """Create the calendar heatmap with custom colourmap on the provided axes.
        
        Uses a custom colourmap where 0 values are white and positive values use the standard
        red gradient (light pink to dark red). NaN values (invalid dates like Feb 30) are shown
        with grey background via axes facecolour.
        
        :param ax: Matplotlib axes to plot on
        """
        import seaborn as sns
        from matplotlib.colors import ListedColormap
        import matplotlib.pyplot as plt
        
        # Get the original Reds colormap
        reds_cmap = plt.cm.Reds
        
        # Create a custom colormap: white for 0, then original Reds for values > 0
        colors = ['white'] + [reds_cmap(i) for i in range(1, 256)]
        cmap = ListedColormap(colors)
        
        sns.heatmap(
            self.calendar_pivot,
            cmap=cmap,
            cbar=False,
            linewidths=0,
            ax=ax,
            vmin=0,
            vmax=self.calendar_pivot.max().max(),
            fmt='.1f',
            mask=self.calendar_pivot.isna(),
            annot=False
        )
        
        # Add grey background for NaN values
        ax.set_facecolor('#e0e0e0')
    
    def _format_axes(self, ax: plt.Axes, month_labels: list[str], title: str) -> None:
        """Format axes labels, ticks, and title.
        
        :param ax: Matplotlib axes to format
        :param month_labels: List of month labels for y-axis
        :param title: Plot title
        """
        ax.set_title(title, fontsize=16, fontweight='bold', pad=30)
        ax.set_xlabel('')
        ax.set_ylabel('')
        
        # X-axis: days 1-31 at top
        ax.set_xticklabels(range(1, 32), rotation=0, fontsize=8)
        ax.xaxis.tick_top()
        ax.xaxis.set_label_position('top')
        
        # Y-axis: month labels
        ax.set_yticklabels(month_labels, rotation=0, fontsize=9)
    
    def _add_grid_lines(self, ax: plt.Axes, year_boundaries: list[int]) -> None:
        """Add horizontal grid lines for months and year separators.
        
        :param ax: Matplotlib axes to add lines to
        :param year_boundaries: List of indices where years change
        """
        n_months = len(self.calendar_pivot)
        
        # Add light grey dotted horizontal lines for each month
        for i in range(1, n_months):
            ax.axhline(y=i, color='lightgrey', linewidth=0.5, linestyle=':', alpha=0.5)
        
        # Add black horizontal lines separating years (on top of month lines)
        for boundary in year_boundaries:
            ax.axhline(y=boundary, color='black', linewidth=2, linestyle='-')
    
    def _get_default_title(self) -> str:
        """Generate default title based on metric and selection.
        
        For 'total': Generic title about daily listening.
        For 'artist'/'song': Includes the name and maximum play count in the calendar.
        
        :return: Default plot title
        """
        if self.metric == "total":
            return "Daily Listening Calendar Heatmap"
        else:  # artist or song
            max_plays = int(self.calendar_pivot.max().max())
            display_name = self.display_name if self.display_name else self.name
            return f"Play Calendar (Max Plays = {max_plays})\n{display_name}"
        
    def plot(self, figsize: Optional[tuple[int, int]] = None, title: Optional[str] = None) -> None:
        """Create and display the calendar heatmap visualisation.
        
        :param figsize: Figure size as (width, height) in inches, auto-calculated if None
        :param title: Title for the plot (None = use default based on metric)
        """
        self._load_data()
        self._filter_years()
        self._create_pivot_table()
        
        # Use default title if none provided
        if title is None:
            title = self._get_default_title()
        
        # Calculate figure size based on number of months
        n_months = len(self.calendar_pivot)
        if figsize is None:
            fig_height = max(12, n_months * 0.3)
            figsize = (18, fig_height)
        
        # Create figure and plot
        fig, ax = plt.subplots(figsize=figsize)
        
        month_labels, year_boundaries = self._get_month_labels()
        
        self._setup_heatmap(ax)
        self._format_axes(ax, month_labels, title)
        self._add_grid_lines(ax, year_boundaries)
        
        plt.tight_layout()
        plt.show()