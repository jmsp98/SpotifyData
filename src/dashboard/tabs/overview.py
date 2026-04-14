"""Overview tab — all-time summary stats and listening patterns."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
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
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_cards_row,
    create_section_header,
    create_chart_container,
    format_hours,
    format_number,
)


class OverviewTab:
    """Renders the Overview tab with all-time summary statistics and patterns.

    Visualisations:
      - Summary stat cards (total hours, plays, unique artists/songs/albums, streak)
      - Listening over time (area chart)
      - Cumulative listening (line chart)
      - Listening clock (polar bar chart)
      - Day-of-week pattern (bar chart)
      - Calendar heatmap
      - All-time top 5 artists and songs (horizontal bar)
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
        songs = self._data["plays_per_song"]
        albums = self._data.get("plays_per_album", pd.DataFrame())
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
                create_section_header("Cumulative Listening"),
                self._build_cumulative_chart(daily),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                create_section_header("Listening Clock"),
                                self._build_listening_clock(hourly),
                            ],
                            md=6,
                        ),
                        dbc.Col(
                            [
                                create_section_header("Day of Week"),
                                self._build_day_of_week(daily),
                            ],
                            md=6,
                        ),
                    ]
                ),
                create_section_header("Calendar Heatmap"),
                self._build_calendar_heatmap(daily),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                create_section_header("Top 5 Artists"),
                                self._build_top_bar(
                                    artists, "artistName", "play_count", 5
                                ),
                            ],
                            md=6,
                        ),
                        dbc.Col(
                            [
                                create_section_header("Top 5 Songs"),
                                self._build_top_songs_bar(songs, 5),
                            ],
                            md=6,
                        ),
                    ]
                ),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register any interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        # Overview is mostly static — no additional callbacks needed beyond
        # the global date-range filter which triggers a full layout rebuild.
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
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_cumulative_chart(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build a cumulative listening hours line chart.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["cumulative_hours"] = df["hours_listened"].cumsum()

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df["date"],
                y=df["cumulative_hours"],
                line=dict(color=GREEN, width=2),
                hovertemplate="%{x|%b %d, %Y}<br>%{y:,.0f} hours total<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Total Hours"),
            showlegend=False,
            height=300,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_clock(self, hourly: pd.DataFrame) -> dcc.Graph:
        """Build a polar bar chart showing average listening by hour of day.

        :param hourly: Hourly listening pattern DataFrame
        :return: Plotly Graph component
        """
        avg_by_hour = hourly.groupby("time_of_day")["avg_minutes_listened"].mean()
        avg_by_hour = avg_by_hour.reset_index()
        avg_by_hour["hour"] = avg_by_hour["time_of_day"].str[:2].astype(int)
        avg_by_hour = avg_by_hour.sort_values("hour")

        fig = go.Figure()
        fig.add_trace(
            go.Barpolar(
                r=avg_by_hour["avg_minutes_listened"],
                theta=[f"{h}:00" for h in avg_by_hour["hour"]],
                marker_color=GREEN,
                marker_line_color=DARK_SURFACE,
                marker_line_width=1,
                opacity=0.85,
                hovertemplate="%{theta}<br>%{r:.1f} min/day<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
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
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_day_of_week(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build a bar chart of average hours listened per day of week.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["day_name"] = df["date"].dt.day_name()
        df["day_num"] = df["date"].dt.dayofweek

        avg_by_day = (
            df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=avg_by_day["day_name"],
                y=avg_by_day["hours_listened"],
                marker_color=GREEN,
                hovertemplate="%{x}<br>%{y:.2f} hours/day<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Avg Hours"),
            showlegend=False,
            height=380,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_calendar_heatmap(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build a GitHub-style calendar heatmap of daily listening.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["year"] = df["date"].dt.year
        df["week"] = df["date"].dt.isocalendar().week.astype(int)
        df["weekday"] = df["date"].dt.weekday

        years = sorted(df["year"].unique())

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = df[df["year"] == year]
            fig.add_trace(
                go.Heatmap(
                    x=year_data["week"],
                    y=year_data["weekday"],
                    z=year_data["hours_listened"],
                    colorscale=[
                        [0, DARK_SURFACE],
                        [0.5, "rgba(29, 185, 84, 0.5)"],
                        [1, GREEN],
                    ],
                    showscale=i == 0,
                    xaxis=f"x{i + 1}" if i > 0 else "x",
                    yaxis=f"y{i + 1}" if i > 0 else "y",
                    hovertemplate="%{customdata}<br>%{z:.1f} hours<extra></extra>",
                    customdata=year_data["date"].dt.strftime("%b %d, %Y"),
                )
            )

        # Create subplots layout for each year
        n_years = len(years)
        fig.update_layout(
            **PLOTLY_LAYOUT,
            height=max(120 * n_years, 400),
            showlegend=False,
        )

        # Simplified: show a single combined view
        fig = go.Figure()
        df["days_since_start"] = (df["date"] - df["date"].min()).dt.days
        df["week_num"] = df["days_since_start"] // 7
        df["weekday"] = df["date"].dt.weekday

        fig.add_trace(
            go.Heatmap(
                x=df["week_num"],
                y=df["weekday"],
                z=df["hours_listened"],
                colorscale=[
                    [0, "#161b22"],
                    [0.25, "rgba(29, 185, 84, 0.2)"],
                    [0.5, "rgba(29, 185, 84, 0.5)"],
                    [1, GREEN],
                ],
                showscale=False,
                hovertemplate="%{customdata}<br>%{z:.1f} hours<extra></extra>",
                customdata=df["date"].dt.strftime("%b %d, %Y"),
                xgap=2,
                ygap=2,
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(showticklabels=False, showgrid=False),
            yaxis=dict(
                tickvals=[0, 1, 2, 3, 4, 5, 6],
                ticktext=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                showgrid=False,
                autorange="reversed",
            ),
            height=180,
            margin=dict(l=40, r=10, t=10, b=10),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_bar(
        self, df: pd.DataFrame, name_col: str, value_col: str, n: int
    ) -> dcc.Graph:
        """Build a horizontal bar chart for top N items.

        :param df: DataFrame with name and value columns
        :param name_col: Column name for labels
        :param value_col: Column name for values
        :param n: Number of items to show
        :return: Plotly Graph component
        """
        top = df.nlargest(n, value_col).iloc[::-1]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top[value_col],
                y=top[name_col],
                orientation="h",
                marker_color=GREEN,
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=250,
            margin=dict(l=120, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_bar(self, songs: pd.DataFrame, n: int) -> dcc.Graph:
        """Build a horizontal bar chart for top N songs.

        :param songs: Plays-per-song DataFrame
        :param n: Number of songs to show
        :return: Plotly Graph component
        """
        top = songs.nlargest(n, "play_count").iloc[::-1]
        labels = top["trackName"] + " - " + top["artistName"]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top["play_count"],
                y=labels,
                orientation="h",
                marker_color=GREEN,
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=250,
            margin=dict(l=200, r=20, t=10, b=40),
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
