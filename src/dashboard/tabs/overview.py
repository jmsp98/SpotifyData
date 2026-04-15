"""Overview tab — all-time summary stats and listening patterns.

Feedback round fixes:
  1. Listening Over Time: 3-month rolling avg, no legend, purple behind green.
  2. Listening Clock & Day of Week: separate titles, legend top right,
     polar bars visually separated, green LEFT / purple RIGHT on bar chart.
  3. Top 20 Artists: uses expanded_valid_plays, 20 distinct colours,
     gradient shades for songs, no "Other", no legend, hover = song + plays.
  4. Top 20 Songs: 2-line labels (brackets stay with name), hover = year + plays,
     no legend.
  5. Top 20 Albums: 5+ unique tracks filter, no "Other", hover = song + per-song
     artists, no legend.
  6. All charts: transparency, y-label ticksuffix="  ", no legends on bar charts.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc
import dash_bootstrap_components as dbc

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    PURPLE,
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
    generate_gradient_colours,
)

_TOP_N = 20
_MIN_ALBUM_TRACKS = 5


class OverviewTab:
    """Renders the Overview tab with all-time summary statistics and patterns.

    Visualisations (top to bottom):
      - Summary stat cards (6)
      - Highlight cards: top artist / song / album (3)
      - Highlight cards: most listened day / most played in a day (2)
      - Listening over time (weekly area + 3-month rolling average)
      - Cumulative listening by year (multi-line)
      - Listening Clock (separate section)
      - Day of Week (separate section)
      - Top 20 artists (per-artist colours, gradient shades for songs)
      - Top 20 songs (horizontal stacked by year)
      - Top 20 albums (horizontal stacked by songs)
    """

    def __init__(self, data: dict) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        """
        self._data = data

    def get_layout(self) -> html.Div:
        """Build the complete Overview tab layout.

        :return: Div containing all overview components
        """
        summary = self._data["play_summary"]
        daily = self._data["listeningpattern_daily"]
        hourly = self._data["listeningpattern_hourly"]
        artists = self._data["plays_per_artist"]
        songs = self._data["plays_per_song"]
        albums = self._data.get("plays_per_album", pd.DataFrame())
        all_plays = self._data["valid_plays"]
        expanded = self._data["expanded_valid_plays"]

        total_hours = float(summary.iloc[0]["total_time_hours"])
        total_plays = int(summary.iloc[0]["total_plays"])
        unique_artists = int(summary.iloc[0]["unique_artists"])
        unique_songs = int(summary.iloc[0]["unique_songs"])
        unique_albums = self._count_unique_albums(all_plays)
        streak = self._calculate_listening_streak(daily)

        # Row 1 — stat cards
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

        # Row 2 — top highlights
        top_artist_name, top_artist_plays = self._get_top_item(
            artists, "artistName", "play_count"
        )
        top_song_track, top_song_artist, top_song_plays = self._get_top_song(songs)
        top_album_name, top_album_plays = self._get_top_album(albums)

        highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Artist",
                    top_artist_name,
                    subtitle=f"{format_number(top_artist_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Song",
                    top_song_track,
                    subtitle=f"{top_song_artist} - {format_number(top_song_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Album",
                    top_album_name,
                    subtitle=f"{format_number(top_album_plays)} plays",
                ),
            ]
        )

        # Row 3 — day highlights
        most_day_date, most_day_hours = self._get_most_listened_day(daily)
        most_played_song, most_played_artist, most_played_count = (
            self._get_most_played_in_a_day(all_plays)
        )

        day_highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Day",
                    most_day_date,
                    subtitle=f"{most_day_hours:.1f} hours",
                ),
                create_stat_card(
                    "Most Played In A Day",
                    most_played_song,
                    subtitle=f"{most_played_artist} - {most_played_count} plays",
                ),
            ]
        )

        return html.Div(
            [
                html.H2(
                    "Overview",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                stat_cards,
                highlight_row,
                day_highlight_row,
                create_section_header("Listening Over Time"),
                self._build_listening_over_time(daily),
                create_section_header("Cumulative Listening by Year"),
                self._build_cumulative_by_year(daily),
                create_section_header("Listening Clock"),
                self._build_listening_clock(hourly, all_plays),
                create_section_header("Day of Week"),
                self._build_day_of_week(daily, all_plays),
                create_section_header("Top 20 Artists"),
                self._build_top_artists(expanded),
                create_section_header("Top 20 Songs"),
                self._build_top_songs(songs),
                create_section_header("Top 20 Albums"),
                self._build_top_albums(albums, all_plays),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register any interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        pass

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_listening_over_time(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build weekly area chart (green) with 3-month rolling average (purple behind).

        No legend. Purple line renders behind the green area.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        weekly = df.resample("W", on="date")["hours_listened"].sum().reset_index()

        # 3-month (90-day) rolling average on daily data, scaled to weekly equiv
        df_sorted = df.sort_values("date").set_index("date")
        rolling = df_sorted["hours_listened"].rolling("90D").mean() * 7
        rolling = rolling.reset_index()
        rolling.columns = ["date", "rolling_avg"]

        fig = go.Figure()
        # Purple line BEHIND (added first)
        fig.add_trace(
            go.Scatter(
                x=rolling["date"],
                y=rolling["rolling_avg"],
                line=dict(color=PURPLE, width=2.5),
                name="3-Month Average",
                showlegend=False,
                hovertemplate="%{x|%b %d, %Y}<br>%{y:.1f} hours (avg)<extra></extra>",
            )
        )
        # Green area on top
        fig.add_trace(
            go.Scatter(
                x=weekly["date"],
                y=weekly["hours_listened"],
                fill="tozeroy",
                line=dict(color=GREEN, width=1),
                fillcolor="rgba(29, 185, 84, 0.3)",
                name="Weekly",
                showlegend=False,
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
        """Build cumulative listening lines per year, x-axis = month names.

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
                        f"{year}<br>Day %{{x}}<br>%{{y:,.0f}} hours<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(
                **AXIS_STYLE,
                title=None,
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

    def _build_listening_clock(
        self, hourly: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build listening clock as polar chart with visually separated bars.

        All Time (purple) and Last 12 Months (green) shown with offset/opacity.
        Legend in top right.

        :param hourly: Hourly listening pattern DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        # All-time hourly data
        all_time_avg = hourly.groupby("time_of_day")["avg_minutes_listened"].mean()
        all_time_avg = all_time_avg.reset_index()
        all_time_avg["hour"] = all_time_avg["time_of_day"].str[:2].astype(int)
        all_time_avg = all_time_avg.sort_values("hour")

        # L12M hourly data
        cutoff = datetime.now() - timedelta(days=365)
        l12m_plays = all_plays[pd.to_datetime(all_plays["timestamp"]) >= cutoff].copy()
        l12m_plays["hour"] = pd.to_datetime(l12m_plays["timestamp"]).dt.hour
        l12m_by_hour = (
            l12m_plays.groupby("hour")["msPlayed"]
            .sum()
            .reindex(range(24), fill_value=0)
        )
        n_days_l12m = max((datetime.now() - cutoff).days, 1)
        l12m_avg = (l12m_by_hour / 60000 / n_days_l12m).reset_index()
        l12m_avg.columns = ["hour", "avg_minutes"]

        # Use offset angles to visually separate the two bar sets
        # All Time: shifted slightly left; L12M: shifted slightly right
        all_time_theta = [h * 15 - 3 for h in range(24)]  # -3 degree offset
        l12m_theta = [h * 15 + 3 for h in range(24)]  # +3 degree offset
        hours_labels = [f"{h}:00" for h in range(24)]

        fig = go.Figure()
        # All Time behind (purple, lower opacity)
        fig.add_trace(
            go.Barpolar(
                r=all_time_avg["avg_minutes_listened"].tolist(),
                theta=all_time_theta,
                width=[5] * 24,
                name="All Time",
                marker_color=PURPLE,
                opacity=0.5,
                hovertemplate=(
                    "%{customdata}<br>" "%{r:.1f} min/day<extra>All Time</extra>"
                ),
                customdata=hours_labels,
            )
        )
        # L12M front (green, higher opacity)
        fig.add_trace(
            go.Barpolar(
                r=l12m_avg["avg_minutes"].tolist(),
                theta=l12m_theta,
                width=[5] * 24,
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.75,
                hovertemplate=(
                    "%{customdata}<br>" "%{r:.1f} min/day<extra>Last 12 Months</extra>"
                ),
                customdata=hours_labels,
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
                    period=360,
                    tickmode="array",
                    tickvals=[h * 15 for h in range(24)],
                    ticktext=hours_labels,
                ),
            ),
            legend=dict(
                font=dict(size=11),
                orientation="v",
                yanchor="top",
                y=1.0,
                xanchor="right",
                x=1.0,
            ),
            barmode="overlay",
            height=420,
            margin=dict(l=40, r=40, t=30, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_day_of_week(
        self, daily: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build day of week clustered bar chart.

        Green on LEFT, purple on RIGHT. Legend in top right.

        :param daily: Daily listening DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        cutoff = datetime.now() - timedelta(days=365)

        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["day_name"] = df["date"].dt.day_name()
        df["day_num"] = df["date"].dt.dayofweek

        day_order = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]

        all_avg = (
            df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        l12m_df = df[df["date"] >= cutoff]
        l12m_avg = (
            l12m_df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        fig = go.Figure()
        # Green LEFT (L12M first in trace order = left position)
        fig.add_trace(
            go.Bar(
                x=l12m_avg["day_name"],
                y=l12m_avg["hours_listened"],
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=(
                    "%{x}<br>%{y:.2f} hours/day<extra>Last 12 Months</extra>"
                ),
            )
        )
        # Purple RIGHT (All Time second = right position)
        fig.add_trace(
            go.Bar(
                x=all_avg["day_name"],
                y=all_avg["hours_listened"],
                name="All Time",
                marker_color=PURPLE,
                opacity=0.7,
                hovertemplate="%{x}<br>%{y:.2f} hours/day<extra>All Time</extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(
                **AXIS_STYLE,
                title=None,
                categoryorder="array",
                categoryarray=day_order,
            ),
            yaxis=dict(**AXIS_STYLE, title="Avg Hours / Day"),
            legend=dict(
                font=dict(size=11),
                orientation="v",
                yanchor="top",
                y=1.0,
                xanchor="right",
                x=1.0,
            ),
            height=380,
            margin=dict(l=50, r=20, t=30, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_artists(self, expanded: pd.DataFrame) -> dcc.Graph:
        """Build top 20 artists using expanded_valid_plays.

        Each artist gets a unique colour from the 20-colour palette.
        Songs within an artist are gradient shades of that colour.
        No "Other" grouping, no legend. Hover shows song name + plays only.

        :param expanded: expanded_valid_plays DataFrame
        :return: Plotly Graph component
        """
        if expanded.empty:
            return self._empty_chart()

        # Get top 20 artists by total plays from expanded DF
        artist_counts = (
            expanded.groupby("artistName").size().reset_index(name="play_count")
        )
        top = artist_counts.nlargest(_TOP_N, "play_count")
        top_names = top["artistName"].tolist()

        # Get per-artist per-song play counts
        artist_songs = (
            expanded[expanded["artistName"].isin(top_names)]
            .groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        # Assign a unique colour to each artist
        artist_colours = {
            name: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, name in enumerate(top_names)
        }

        # Build song segments per artist — ALL songs, no "Other"
        reversed_names = list(reversed(top_names))
        fig = go.Figure()

        for artist in reversed_names:
            a_songs = artist_songs[artist_songs["artistName"] == artist].sort_values(
                "plays", ascending=False
            )

            if a_songs.empty:
                continue

            base_colour = artist_colours[artist]
            n_songs = len(a_songs)
            shades = generate_gradient_colours(base_colour, n_songs)

            for j, (_, song_row) in enumerate(a_songs.iterrows()):
                track = str(song_row["trackName"])
                plays = int(song_row["plays"])

                fig.add_trace(
                    go.Bar(
                        x=[plays],
                        y=[artist],
                        orientation="h",
                        marker_color=shades[j],
                        opacity=0.85,
                        showlegend=False,
                        hovertemplate=(f"{track}<br>" f"%{{x:,}} plays<extra></extra>"),
                    )
                )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            showlegend=False,
            height=max(45 * _TOP_N, 500),
            margin=dict(l=160, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs(self, songs: pd.DataFrame) -> dcc.Graph:
        """Build top 20 songs as horizontal stacked bars by year.

        Labels: "Song Name (Remix Info)<br>Artist Name" — two lines only.
        Hover: "2017\\n44 plays" — no song/artist in hover.
        No legend.

        :param songs: Plays per song DataFrame
        :return: Plotly Graph component
        """
        if songs.empty:
            return self._empty_chart()

        top = songs.nlargest(_TOP_N, "play_count")
        top_keys = list(zip(top["artistName"], top["trackName"]))
        labels = [format_song_label(track, artist) for artist, track in top_keys]

        songs_year = self._data.get("plays_per_year", pd.DataFrame())

        if songs_year.empty:
            reversed_labels = list(reversed(labels))
            top_rev = top.iloc[::-1]
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=top_rev["play_count"].tolist(),
                    y=reversed_labels,
                    orientation="h",
                    marker_color=GREEN,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate="%{x:,} plays<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                xaxis=dict(**AXIS_STYLE, title="Plays"),
                yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
                showlegend=False,
                height=max(55 * _TOP_N, 500),
                margin=dict(l=220, r=20, t=10, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        years = sorted(songs_year["year"].unique())
        reversed_labels = list(reversed(labels))
        reversed_keys = list(reversed(top_keys))

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = songs_year[songs_year["year"] == year]
            year_values = []
            for artist, track in reversed_keys:
                match = year_data[
                    (year_data["artistName"] == artist)
                    & (year_data["trackName"] == track)
                ]
                year_values.append(
                    int(match["plays"].iloc[0]) if not match.empty else 0
                )

            if sum(year_values) == 0:
                continue

            fig.add_trace(
                go.Bar(
                    x=year_values,
                    y=reversed_labels,
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate=(f"{year}<br>%{{x:,}} plays<extra></extra>"),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            showlegend=False,
            height=max(55 * _TOP_N, 500),
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_albums(
        self, albums: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build top 20 albums as horizontal stacked bars subdivided by ALL songs.

        Albums must have 5+ unique tracks. No "Other" grouping.
        Hover shows song name + per-song artists (not all album artists).
        No legend.

        :param albums: Plays per album DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        if albums.empty:
            return self._empty_chart()

        # Filter albums with 5+ unique tracks
        filtered = albums[albums["unique_tracks"] >= _MIN_ALBUM_TRACKS]
        if filtered.empty:
            return self._empty_chart()

        top = filtered.nlargest(_TOP_N, "play_count")

        # Build labels — album + main artist
        labels = []
        top_album_names = []
        for _, row in top.iterrows():
            album = row["albumName"]
            top_album_names.append(album)
            album_plays = all_plays[all_plays["albumName"] == album]
            artists = album_plays["artistName"].unique()
            if len(artists) == 1:
                labels.append(f"{album}<br>{artists[0]}")
            elif len(artists) <= 3:
                labels.append(f"{album}<br>{', '.join(artists[:3])}")
            else:
                labels.append(f"{album}<br>Multiple Artists")

        # Get per-album per-song play counts + per-song artists
        album_song_data = (
            all_plays[all_plays["albumName"].isin(top_album_names)]
            .groupby(["albumName", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )

        # Aggregate plays per album+song, keeping artists per song
        song_plays = (
            album_song_data.groupby(["albumName", "trackName"])
            .agg(
                plays=("plays", "sum"),
                artists=("artistName", lambda x: ", ".join(x.unique())),
            )
            .reset_index()
        )

        reversed_albums = list(reversed(top_album_names))
        reversed_labels = list(reversed(labels))

        fig = go.Figure()

        # For each album, add ALL songs as separate traces
        for album_idx, album in enumerate(reversed_albums):
            a_songs = song_plays[song_plays["albumName"] == album].sort_values(
                "plays", ascending=False
            )

            if a_songs.empty:
                continue

            base_colour = CHART_COLOURS[album_idx % len(CHART_COLOURS)]
            n_songs = len(a_songs)
            shades = generate_gradient_colours(base_colour, n_songs)

            for j, (_, song_row) in enumerate(a_songs.iterrows()):
                track = str(song_row["trackName"])
                plays = int(song_row["plays"])
                song_artists = str(song_row["artists"])

                # Build y-values: only this album has a value
                y_values = [reversed_labels[album_idx]]
                x_values = [plays]

                fig.add_trace(
                    go.Bar(
                        x=x_values,
                        y=y_values,
                        orientation="h",
                        marker_color=shades[j],
                        opacity=0.85,
                        showlegend=False,
                        hovertemplate=(
                            f"{track}<br>"
                            f"{song_artists}<br>"
                            f"%{{x:,}} plays<extra></extra>"
                        ),
                    )
                )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            showlegend=False,
            height=max(55 * _TOP_N, 500),
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _empty_chart() -> dcc.Graph:
        """Return an empty chart placeholder.

        :return: Empty Plotly Graph
        """
        return dcc.Graph(
            figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
            config={"displayModeBar": False},
        )

    @staticmethod
    def _get_top_item(
        df: pd.DataFrame, name_col: str, value_col: str
    ) -> tuple[str, int]:
        """Get the name and play count of the top item.

        :param df: DataFrame with name and value columns
        :param name_col: Column name for item name
        :param value_col: Column name for play count
        :return: Tuple of (name, play_count)
        """
        if df.empty:
            return ("N/A", 0)
        row = df.nlargest(1, value_col).iloc[0]
        return (str(row[name_col]), int(row[value_col]))

    @staticmethod
    def _get_top_song(songs: pd.DataFrame) -> tuple[str, str, int]:
        """Get top song name, artist, and play count.

        :param songs: Plays per song DataFrame
        :return: Tuple of (track_name, artist_name, play_count)
        """
        if songs.empty:
            return ("N/A", "N/A", 0)
        row = songs.nlargest(1, "play_count").iloc[0]
        return (str(row["trackName"]), str(row["artistName"]), int(row["play_count"]))

    @staticmethod
    def _get_top_album(albums: pd.DataFrame) -> tuple[str, int]:
        """Get the top album with 5+ unique tracks.

        :param albums: Plays per album DataFrame
        :return: Tuple of (album_name, play_count)
        """
        if albums.empty:
            return ("N/A", 0)
        filtered = albums[albums["unique_tracks"] >= _MIN_ALBUM_TRACKS]
        if filtered.empty:
            return ("N/A", 0)
        row = filtered.nlargest(1, "play_count").iloc[0]
        return (str(row["albumName"]), int(row["play_count"]))

    @staticmethod
    def _get_most_listened_day(daily: pd.DataFrame) -> tuple[str, float]:
        """Find the day with the most listening hours.

        :param daily: Daily listening DataFrame
        :return: Tuple of (formatted_date, hours)
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        if df.empty:
            return ("N/A", 0.0)
        idx = df["hours_listened"].idxmax()
        row = df.loc[idx]
        date_str = row["date"].strftime("%A %d %b %Y")
        return (date_str, float(row["hours_listened"]))

    @staticmethod
    def _get_most_played_in_a_day(all_plays: pd.DataFrame) -> tuple[str, str, int]:
        """Find the song with the most plays in a single day.

        :param all_plays: Valid plays DataFrame
        :return: Tuple of (track_name, artist_name, count)
        """
        df = all_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_song = (
            df.groupby(["date", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if day_song.empty:
            return ("N/A", "N/A", 0)
        idx = day_song["plays"].idxmax()
        row = day_song.loc[idx]
        return (str(row["trackName"]), str(row["artistName"]), int(row["plays"]))

    @staticmethod
    def _count_unique_albums(valid_plays: pd.DataFrame) -> int:
        """Count unique albums from the valid plays data.

        :param valid_plays: Valid plays DataFrame
        :return: Number of unique albums
        """
        if "albumName" not in valid_plays.columns:
            return 0
        albums = valid_plays["albumName"].dropna()
        albums = albums[albums != ""]
        return albums.nunique()

    @staticmethod
    def _calculate_listening_streak(daily: pd.DataFrame) -> int:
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
