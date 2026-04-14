"""Overview tab — all-time summary stats and listening patterns.

Implements Items 5-11 from Round 2 feedback:
  5. Cumulative listening per year as separate coloured lines
  6. Listening clock: L12M + all-time side by side
  7. Day of week: L12M + all-time, above and below
  8. Calendar heatmap: larger, month-row format (like original CalendarPlotter)
  9. Top 10 artists/songs/albums with year-stacked bars
 10. Across-years stacked bars (moved from Wrapped) with "Other"
 11. Monthly breakdown as stacked artist bars
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import html, dcc, Input, Output
import dash_bootstrap_components as dbc

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    DEFAULT_MARGIN,
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_cards_row,
    create_section_header,
    format_hours,
    format_number,
    format_song_label,
    generate_bar_colours,
)


class OverviewTab:
    """Renders the Overview tab with all-time summary statistics and patterns.

    Visualisations:
      - Summary stat cards (total hours, plays, unique artists/songs/albums, streak)
      - Listening over time (area chart)
      - Cumulative listening per year (multi-line, one per year)
      - Listening clock: L12M + all-time polar plots side by side
      - Day-of-week: L12M + all-time bar charts
      - Calendar heatmap (month-row format, larger cells)
      - Top 10 artists, songs, albums with year-stacked bars
      - Across-years stacked bars (artists/albums/songs) with "Other"
      - Monthly breakdown as stacked artist bars
    """

    def __init__(self, data: dict) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        """
        self._data = data

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the complete Overview tab layout.

        :param start_date: Optional global date-range start
        :param end_date: Optional global date-range end
        :return: Div containing all overview components
        """
        summary = self._data["play_summary"]
        daily = self._data["listeningpattern_daily"]
        hourly = self._data["listeningpattern_hourly"]
        artists = self._data["plays_per_artist"]
        artists_year = self._data["plays_per_artist_year"]
        songs = self._data["plays_per_song"]
        songs_year = self._data["plays_per_year"]
        albums = self._data.get("plays_per_album", pd.DataFrame())
        albums_year = self._data.get("plays_per_album_year", pd.DataFrame())
        all_plays = self._data["valid_plays"]

        daily = self._apply_date_filter(daily, start_date, end_date)

        total_hours = float(summary.iloc[0]["total_time_hours"])
        total_plays = int(summary.iloc[0]["total_plays"])
        unique_artists = int(summary.iloc[0]["unique_artists"])
        unique_songs = int(summary.iloc[0]["unique_songs"])
        unique_albums = self._count_unique_albums(all_plays)
        streak = self._calculate_listening_streak(daily)

        stat_cards = create_stat_cards_row(
            [
                create_stat_card(
                    "Total Listening", format_hours(total_hours), highlight=True
                ),
                create_stat_card("Total Plays", format_number(total_plays)),
                create_stat_card("Unique Artists", format_number(unique_artists)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Unique Albums", format_number(unique_albums)),
                create_stat_card("Longest Streak", f"{streak} days"),
            ]
        )

        return html.Div(
            [
                html.H2(
                    "Overview",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                stat_cards,
                create_section_header("Listening Over Time"),
                self._build_listening_over_time(daily),
                create_section_header("Cumulative Listening by Year"),
                self._build_cumulative_by_year(daily),
                # Listening clock: L12M + all-time side by side
                create_section_header("Listening Clock"),
                self._build_listening_clock_dual(hourly, daily),
                # Day of week: L12M + all-time
                create_section_header("Day of Week"),
                self._build_day_of_week_dual(daily),
                create_section_header("Calendar Heatmap"),
                self._build_calendar_heatmap(daily),
                # Top 10 with year-stacked bars
                create_section_header("Top 10 Artists"),
                self._build_top_stacked(
                    artists, artists_year, "artistName", "play_count", 10
                ),
                create_section_header("Top 10 Songs"),
                self._build_top_songs_stacked(songs, songs_year, 10),
                create_section_header("Top 10 Albums"),
                self._build_top_stacked(
                    albums, albums_year, "albumName", "play_count", 10
                ),
                # Across-years stacked bars (moved from Wrapped)
                create_section_header("Listening Across Years — Artists"),
                self._build_across_years_stacked(artists_year, "artistName", "plays"),
                create_section_header("Listening Across Years — Albums"),
                self._build_across_years_stacked(albums_year, "albumName", "plays"),
                create_section_header("Listening Across Years — Songs"),
                self._build_across_years_stacked_songs(songs_year),
                # Monthly breakdown as stacked artist bars
                create_section_header("Monthly Breakdown"),
                self._build_monthly_stacked(all_plays),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register any interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        pass

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_listening_over_time(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build an area chart of hours listened per week.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        weekly = df.resample("W", on="date")["hours_listened"].sum().reset_index()

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=weekly["date"],
                y=weekly["hours_listened"],
                fill="tozeroy",
                line=dict(color=GREEN, width=1),
                fillcolor="rgba(29, 185, 84, 0.3)",
                hovertemplate="%{x|%b %d, %Y}<br>%{y:.1f} hours<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
            showlegend=False,
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_cumulative_by_year(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build cumulative listening lines — one per year, x-axis = day of year.

        Item 5: Each year shown as a separate coloured line so you can compare
        year-over-year listening pace.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["year"] = df["date"].dt.year
        df["day_of_year"] = df["date"].dt.dayofyear

        years = sorted(df["year"].unique())

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = df[df["year"] == year].sort_values("day_of_year")
            year_data["cumulative"] = year_data["hours_listened"].cumsum()
            colour = CHART_COLOURS[i % len(CHART_COLOURS)]

            fig.add_trace(
                go.Scatter(
                    x=year_data["day_of_year"],
                    y=year_data["cumulative"],
                    name=str(year),
                    line=dict(color=colour, width=2),
                    hovertemplate=(
                        f"{year}<br>" "Day %{x}<br>" "%{y:,.0f} hours<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(
                **AXIS_STYLE,
                title="Day of Year",
                tickvals=[1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335],
                ticktext=[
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
                ],
            ),
            yaxis=dict(**AXIS_STYLE, title="Cumulative Hours"),
            legend=dict(font=dict(size=11)),
            height=380,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_clock_dual(
        self, hourly: pd.DataFrame, daily: pd.DataFrame
    ) -> html.Div:
        """Build two polar charts side by side: last 12 months + all-time.

        Item 6: Show BOTH L12M and all-time listening clocks.

        :param hourly: Hourly listening pattern DataFrame
        :param daily: Daily listening DataFrame (for date range)
        :return: Div with two charts side by side
        """
        # All-time data
        all_time_avg = hourly.groupby("time_of_day")["avg_minutes_listened"].mean()
        all_time_avg = all_time_avg.reset_index()
        all_time_avg["hour"] = all_time_avg["time_of_day"].str[:2].astype(int)
        all_time_avg = all_time_avg.sort_values("hour")

        # Last 12 months data
        cutoff = datetime.now() - timedelta(days=365)
        valid_plays = self._data["valid_plays"]
        l12m_plays = valid_plays[
            pd.to_datetime(valid_plays["timestamp"]) >= cutoff
        ].copy()
        l12m_plays["hour"] = pd.to_datetime(l12m_plays["timestamp"]).dt.hour
        l12m_by_hour = (
            l12m_plays.groupby("hour")["msPlayed"]
            .sum()
            .reindex(range(24), fill_value=0)
        )
        # Convert to avg minutes per day
        n_days_l12m = max((datetime.now() - cutoff).days, 1)
        l12m_avg = (l12m_by_hour / 60000 / n_days_l12m).reset_index()
        l12m_avg.columns = ["hour", "avg_minutes"]

        def _make_polar(data_df: pd.DataFrame, r_col: str, title: str) -> dcc.Graph:
            fig = go.Figure()
            fig.add_trace(
                go.Barpolar(
                    r=data_df[r_col],
                    theta=[f"{h}:00" for h in data_df["hour"]],
                    marker_color=GREEN,
                    marker_line_color=DARK_SURFACE,
                    marker_line_width=1,
                    opacity=0.85,
                    hovertemplate="%{theta}<br>%{r:.1f} min/day<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                title=dict(text=title, font=dict(size=14, color=WHITE), x=0.5),
                polar=dict(
                    bgcolor=DARK_SURFACE,
                    radialaxis=dict(
                        showticklabels=True,
                        tickfont=dict(color=TEXT_SECONDARY, size=9),
                        gridcolor="#333333",
                    ),
                    angularaxis=dict(
                        tickfont=dict(color=WHITE, size=10),
                        gridcolor="#333333",
                        direction="clockwise",
                        period=24,
                    ),
                ),
                showlegend=False,
                height=380,
                margin=dict(l=40, r=40, t=60, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        return dbc.Row(
            [
                dbc.Col(
                    _make_polar(l12m_avg, "avg_minutes", "Last 12 Months"),
                    md=6,
                ),
                dbc.Col(
                    _make_polar(all_time_avg, "avg_minutes_listened", "All Time"),
                    md=6,
                ),
            ]
        )

    def _build_day_of_week_dual(self, daily: pd.DataFrame) -> html.Div:
        """Build two day-of-week charts: last 12 months (top) + all-time (bottom).

        Item 7: Show BOTH L12M and all-time day-of-week patterns.

        :param daily: Daily listening DataFrame
        :return: Div with two bar charts stacked
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["day_name"] = df["date"].dt.day_name()
        df["day_num"] = df["date"].dt.dayofweek

        # All-time
        all_avg = (
            df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        # Last 12 months
        cutoff = datetime.now() - timedelta(days=365)
        l12m_df = df[df["date"] >= cutoff]
        l12m_avg = (
            l12m_df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        def _make_dow_chart(data: pd.DataFrame, title: str, colour: str) -> dcc.Graph:
            colours = generate_bar_colours(len(data))
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=data["day_name"],
                    y=data["hours_listened"],
                    marker_color=colours,
                    hovertemplate="%{x}<br>%{y:.2f} hours/day<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                title=dict(text=title, font=dict(size=14, color=WHITE), x=0.5),
                xaxis=dict(**AXIS_STYLE, title=None),
                yaxis=dict(**AXIS_STYLE, title="Avg Hours"),
                showlegend=False,
                height=280,
                margin=dict(l=50, r=20, t=50, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        return html.Div(
            [
                _make_dow_chart(l12m_avg, "Last 12 Months", GREEN),
                _make_dow_chart(all_avg, "All Time", GREEN),
            ]
        )

    def _build_calendar_heatmap(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build a month-row calendar heatmap with larger, more visible cells.

        Item 8: Larger cells in a month×day grid (like the original
        CalendarPlotter), not the tiny GitHub-style grid.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["year"] = df["date"].dt.year
        df["month"] = df["date"].dt.month
        df["day"] = df["date"].dt.day
        df["year_month"] = df["date"].dt.to_period("M").astype(str)

        # Build matrix: rows = year-months, columns = days 1-31
        year_months = sorted(df["year_month"].unique())
        z_matrix = []
        y_labels = []

        for ym in year_months:
            month_data = df[df["year_month"] == ym]
            row = [np.nan] * 31
            for _, r in month_data.iterrows():
                day_idx = int(r["day"]) - 1
                row[day_idx] = float(r["hours_listened"])
            z_matrix.append(row)

            # Format label: "Jan 2023" for January, "Mar" for others
            dt = pd.Timestamp(ym)
            if dt.month == 1:
                y_labels.append(dt.strftime("%b %Y"))
            else:
                y_labels.append(dt.strftime("%b"))

        z_arr = np.array(z_matrix)

        fig = go.Figure()
        fig.add_trace(
            go.Heatmap(
                z=z_arr,
                x=list(range(1, 32)),
                y=y_labels,
                colorscale=[
                    [0, "#161b22"],
                    [0.01, "rgba(29, 185, 84, 0.15)"],
                    [0.3, "rgba(29, 185, 84, 0.4)"],
                    [0.6, "rgba(29, 185, 84, 0.7)"],
                    [1, GREEN],
                ],
                showscale=True,
                colorbar=dict(
                    title=dict(
                        text="Hours",
                        font=dict(color=WHITE, size=11),
                    ),
                    tickfont=dict(color=TEXT_SECONDARY, size=10),
                    len=0.5,
                ),
                hovertemplate="Day %{x}<br>%{y}<br>%{z:.1f} hours<extra></extra>",
                xgap=1,
                ygap=1,
                zmin=0,
            )
        )

        n_months = len(year_months)
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(
                title="Day of Month",
                tickvals=list(range(1, 32)),
                side="top",
                showgrid=False,
            ),
            yaxis=dict(
                showgrid=False,
                title=None,
                autorange="reversed",
                tickfont=dict(size=10),
            ),
            height=max(n_months * 18, 400),
            margin=dict(l=70, r=60, t=40, b=20),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_stacked(
        self,
        totals_df: pd.DataFrame,
        yearly_df: pd.DataFrame,
        name_col: str,
        value_col: str,
        n: int,
    ) -> dcc.Graph:
        """Build horizontal bar chart for top N items with year-stacked bars.

        Item 9: Top 10 with stacked year breakdown instead of single-colour bars.

        :param totals_df: All-time totals DataFrame
        :param yearly_df: Yearly breakdown DataFrame
        :param name_col: Column name for item labels
        :param value_col: Column name for total counts
        :param n: Number of items to show
        :return: Plotly Graph component
        """
        if totals_df.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        top = totals_df.nlargest(n, value_col)
        top_names = top[name_col].tolist()

        if yearly_df.empty:
            # Fallback to simple bars
            top_rev = top.iloc[::-1]
            fig = go.Figure()
            colours = generate_bar_colours(len(top_rev))
            fig.add_trace(
                go.Bar(
                    x=top_rev[value_col],
                    y=top_rev[name_col],
                    orientation="h",
                    marker_color=colours,
                    hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                xaxis=dict(**AXIS_STYLE, title="Plays"),
                yaxis=dict(showgrid=False, title=None),
                showlegend=False,
                height=max(40 * n, 250),
                margin=dict(l=150, r=20, t=10, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        # Year-stacked bars
        years = sorted(yearly_df["year"].unique())
        # Determine the yearly plays column name
        plays_col = "plays" if "plays" in yearly_df.columns else value_col

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = yearly_df[
                (yearly_df["year"] == year) & (yearly_df[name_col].isin(top_names))
            ]
            # Reindex to match top_names order (reversed for horizontal bar)
            year_values = []
            for name in reversed(top_names):
                match = year_data[year_data[name_col] == name]
                year_values.append(
                    int(match[plays_col].iloc[0]) if not match.empty else 0
                )

            fig.add_trace(
                go.Bar(
                    x=year_values,
                    y=list(reversed(top_names)),
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{year}<br>" "%{y}<br>" "%{x:,} plays<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            legend=dict(font=dict(size=10), orientation="h", y=-0.15),
            height=max(40 * n, 350),
            margin=dict(l=150, r=20, t=10, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_stacked(
        self,
        songs_df: pd.DataFrame,
        songs_year: pd.DataFrame,
        n: int,
    ) -> dcc.Graph:
        """Build top N songs with year-stacked bars and multi-line labels.

        Items 3 + 9: Multi-line song labels with year-stacked bars.

        :param songs_df: All-time song totals
        :param songs_year: Yearly song breakdown
        :param n: Number of items
        :return: Plotly Graph component
        """
        if songs_df.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        top = songs_df.nlargest(n, "play_count")
        top_keys = list(zip(top["artistName"], top["trackName"]))

        # Build multi-line labels
        labels = [format_song_label(track, artist) for artist, track in top_keys]

        if songs_year.empty:
            # Fallback
            top_rev = top.iloc[::-1]
            labels_rev = list(reversed(labels))
            colours = generate_bar_colours(len(top_rev))
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=top_rev["play_count"].tolist(),
                    y=labels_rev,
                    orientation="h",
                    marker_color=colours,
                    hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                xaxis=dict(**AXIS_STYLE, title="Plays"),
                yaxis=dict(showgrid=False, title=None),
                showlegend=False,
                height=max(50 * n, 300),
                margin=dict(l=200, r=20, t=10, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        years = sorted(songs_year["year"].unique())
        fig = go.Figure()

        for i, year in enumerate(years):
            year_data = songs_year[songs_year["year"] == year]
            year_values = []
            for artist, track in reversed(top_keys):
                match = year_data[
                    (year_data["artistName"] == artist)
                    & (year_data["trackName"] == track)
                ]
                year_values.append(
                    int(match["plays"].iloc[0]) if not match.empty else 0
                )

            fig.add_trace(
                go.Bar(
                    x=year_values,
                    y=list(reversed(labels)),
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{year}<br>" "%{y}<br>" "%{x:,} plays<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            legend=dict(font=dict(size=10), orientation="h", y=-0.15),
            height=max(55 * n, 400),
            margin=dict(l=200, r=20, t=10, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_across_years_stacked(
        self,
        yearly_df: pd.DataFrame,
        name_col: str,
        plays_col: str,
        top_n: int = 10,
    ) -> dcc.Graph:
        """Build stacked bar chart showing all plays across years with "Other".

        Item 10: Moved from Wrapped. X-axis = year, stacked by top items
        with an "Other" category for everything else.

        :param yearly_df: Yearly breakdown DataFrame
        :param name_col: Column for item names
        :param plays_col: Column for play counts
        :param top_n: Number of top items before "Other"
        :return: Plotly Graph component
        """
        if yearly_df.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Find top N all-time
        all_time_top = (
            yearly_df.groupby(name_col)[plays_col].sum().nlargest(top_n).index.tolist()
        )

        years = sorted(yearly_df["year"].unique())
        fig = go.Figure()

        for i, name in enumerate(all_time_top):
            name_data = yearly_df[yearly_df[name_col] == name].sort_values("year")
            year_map = dict(zip(name_data["year"], name_data[plays_col]))
            values = [year_map.get(y, 0) for y in years]

            fig.add_trace(
                go.Bar(
                    x=[str(y) for y in years],
                    y=values,
                    name=name[:30],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=f"{name}<br>%{{x}}: %{{y:,}} plays<extra></extra>",
                )
            )

        # "Other" bar
        total_per_year = yearly_df.groupby("year")[plays_col].sum()
        top_per_year = (
            yearly_df[yearly_df[name_col].isin(all_time_top)]
            .groupby("year")[plays_col]
            .sum()
        )
        other_per_year = total_per_year.subtract(top_per_year, fill_value=0)
        other_values = [int(other_per_year.get(y, 0)) for y in years]

        fig.add_trace(
            go.Bar(
                x=[str(y) for y in years],
                y=other_values,
                name="Other",
                marker_color="#555555",
                hovertemplate="Other<br>%{x}: %{y:,} plays<extra></extra>",
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=420,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_across_years_stacked_songs(
        self, songs_year: pd.DataFrame, top_n: int = 10
    ) -> dcc.Graph:
        """Build stacked bar chart for songs across years with "Other".

        Like _build_across_years_stacked but with multi-line song labels.

        :param songs_year: Yearly song breakdown
        :param top_n: Number of top songs before "Other"
        :return: Plotly Graph component
        """
        if songs_year.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Top N songs all-time
        totals = (
            songs_year.groupby(["artistName", "trackName"])["plays"]
            .sum()
            .nlargest(top_n)
        )
        top_keys = totals.index.tolist()

        years = sorted(songs_year["year"].unique())
        fig = go.Figure()

        for i, (artist, track) in enumerate(top_keys):
            song_data = songs_year[
                (songs_year["artistName"] == artist)
                & (songs_year["trackName"] == track)
            ].sort_values("year")
            year_map = dict(zip(song_data["year"], song_data["plays"]))
            values = [year_map.get(y, 0) for y in years]
            label = f"{track[:25]} - {artist[:20]}"

            fig.add_trace(
                go.Bar(
                    x=[str(y) for y in years],
                    y=values,
                    name=label,
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{track} - {artist}<br>" "%{x}: %{y:,} plays<extra></extra>"
                    ),
                )
            )

        # "Other"
        total_per_year = songs_year.groupby("year")["plays"].sum()
        top_mask = songs_year.apply(
            lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1
        )
        top_per_year = songs_year[top_mask].groupby("year")["plays"].sum()
        other_per_year = total_per_year.subtract(top_per_year, fill_value=0)
        other_values = [int(other_per_year.get(y, 0)) for y in years]

        fig.add_trace(
            go.Bar(
                x=[str(y) for y in years],
                y=other_values,
                name="Other",
                marker_color="#555555",
                hovertemplate="Other<br>%{x}: %{y:,} plays<extra></extra>",
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=420,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_stacked(self, all_plays: pd.DataFrame) -> dcc.Graph:
        """Build monthly listening as stacked bars coloured by top artists.

        Item 11: Stacked bars with top artists as segments, + "Other".

        :param all_plays: Full valid plays DataFrame
        :return: Plotly Graph component
        """
        df = all_plays.copy()
        df["month"] = pd.to_datetime(df["timestamp"]).dt.to_period("M").astype(str)

        # Find top 10 all-time artists
        top_artists = df.groupby("artistName").size().nlargest(10).index.tolist()

        months = sorted(df["month"].unique())
        fig = go.Figure()

        for i, artist in enumerate(top_artists):
            artist_monthly = df[df["artistName"] == artist].groupby("month").size()
            values = [int(artist_monthly.get(m, 0)) for m in months]

            fig.add_trace(
                go.Bar(
                    x=months,
                    y=values,
                    name=artist[:25],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=f"{artist}<br>%{{x}}: %{{y:,}}<extra></extra>",
                )
            )

        # "Other"
        total_monthly = df.groupby("month").size()
        top_monthly = df[df["artistName"].isin(top_artists)].groupby("month").size()
        other_monthly = total_monthly.subtract(top_monthly, fill_value=0)
        other_values = [int(other_monthly.get(m, 0)) for m in months]

        fig.add_trace(
            go.Bar(
                x=months,
                y=other_values,
                name="Other",
                marker_color="#555555",
                hovertemplate="Other<br>%{x}: %{y:,}<extra></extra>",
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=420,
            margin=dict(l=50, r=20, t=10, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    # ── Helpers ──────────────────────────────────────────────────────────

    def _apply_date_filter(
        self, daily: pd.DataFrame, start_date: str, end_date: str
    ) -> pd.DataFrame:
        """Filter daily DataFrame by the global date range.

        :param daily: Daily listening DataFrame
        :param start_date: Start date string or None
        :param end_date: End date string or None
        :return: Filtered DataFrame
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        if start_date:
            df = df[df["date"] >= pd.to_datetime(start_date)]
        if end_date:
            df = df[df["date"] <= pd.to_datetime(end_date)]
        return df

    def _count_unique_albums(self, valid_plays: pd.DataFrame) -> int:
        """Count unique albums from the valid plays data.

        :param valid_plays: Valid plays DataFrame
        :return: Number of unique albums
        """
        if "albumName" not in valid_plays.columns:
            return 0
        albums = valid_plays["albumName"].dropna()
        albums = albums[albums != ""]
        return albums.nunique()

    def _calculate_listening_streak(self, daily: pd.DataFrame) -> int:
        """Calculate longest consecutive days with listening activity.

        :param daily: Daily listening DataFrame
        :return: Longest streak in days
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        active_days = (
            df[df["hours_listened"] > 0]["date"].sort_values().reset_index(drop=True)
        )

        if active_days.empty:
            return 0

        diffs = active_days.diff().dt.days
        streak = 1
        max_streak = 1
        for d in diffs.iloc[1:]:
            if d == 1:
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 1

        return max_streak
